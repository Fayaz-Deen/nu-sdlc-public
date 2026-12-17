"""Repo profile: the commands and branch rules of one product repo.

The profile lives in nu-sdlc/config.json, next to the keys `nu-sdlc init` writes:

    base_branch        branch a story starts from and returns to
    branch_pattern     name of a story branch, default feature/{id}-{slug}
    integration        pr | local
    commands.test, commands.lint, commands.format, commands.typecheck, commands.build,
    commands.sast, commands.deps, commands.license
                       one shell command each; exit 0 means pass. sast is a static security
                       scan, deps a dependency-vulnerability scan, license a licence-policy
                       check; `detect` never guesses these three, and the floor requires those
                       config `security_checks` names from its tier up
    budget.usd_total, budget.usd_per_story
                       US dollars of recorded model spend at which `next` stops (usage.py)
    models.light, models.standard, models.strong
                       the provider's model id for each class of story (models.py); unmapped,
                       a session runs on the runner's default
    release.smoke      the post-deploy check `nu-sdlc release smoke` runs against a named
                       environment after a human deploys; never guessed, never part of the floor
    release.environments
                       a JSON object, environment name -> class (local-sim, test, staging or
                       production): `release smoke --env` refuses a name it does not list. Unset,
                       every name is accepted as `unclassified`, which is never verified evidence
    release.version_probe
                       a command that prints the deployed commit (and optionally `sha256:<hex>`, the
                       sha256 of the release's SBOM as the deployment carries it); `release smoke`
                       records `deployed=` and fails a mismatch as `wrong-commit` / `wrong-artifact`
    release.health     a command whose exit status `release smoke` records apart as `health=ok|failed`
    release.max_age_hours
                       how old a passing post-deploy record may be and still verify a deployment
                       (default 24)
    release.sbom       a command that prints the release's SBOM (CycloneDX or SPDX JSON) to stdout;
                       `nu-sdlc release sbom` runs it for a recorded release and keeps its sha256 in the
                       ledger. Never guessed; `show` suggests a recipe for the stack
    evals.min_pass_rate
                       a rate from 0 to 1: `release record` refuses a tip whose eval run on record
                       (`evals/run.py --record-in`) is missing or under it; unset, no check

`detect` knows Make, npm/pnpm/yarn/bun, Python (pyproject), Go, Cargo, Maven, Gradle (Android
included), .NET, Terraform, Flutter/Dart and SwiftPM. A stack it does not know gets no guess; a human
sets the commands.

A command key that is absent is "not configured". A command key set to JSON null is switched
off, and only a human can do that. `detect` reads the repo's manifests and fills the keys that
are not set; it never runs a command it finds. `set_key` is human-only: an agent that could
change `commands.test` could switch a check off.

The whole file is policy, apart from `humans` (enrollment writes it, under its own check). `init`
records the policy, with the keys it detects, in the ledger, a later `detect` records each key it fills
(a record without a secret, so the gate counts it only for a key and value `detect` could have written:
`_producible`), `set_key` and `accept` (both human-only) record each change, and `policy_problems`
(part of the gate) fails when the file is not the policy last recorded: a script that edits the file to
weaken a check or switch a safety key off is seen. A forged record fails the gate (no authorization) or,
with a forged authorization too, `nu-sdlc human audit`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from . import adopt, human, locks, memory
from .artifacts import state_root

COMMANDS = ("test", "lint", "format", "typecheck", "build", "sast", "deps", "license")
BUDGETS = ("usd_total", "usd_per_story")       # usage.py: where `next` stops for a human
RELEASE = ("smoke", "sbom", "environments", "version_probe", "health", "max_age_hours")  # `release smoke` / `release sbom`, never the floor
MODELS = ("light", "standard", "strong")       # models.py: a provider's model id per class
EVALS = ("min_pass_rate",)                     # release.evals_problem: read by `release record` only
KEYS = (("base_branch", "branch_pattern", "integration") + tuple(f"commands.{c}" for c in COMMANDS)
        + tuple(f"budget.{b}" for b in BUDGETS) + tuple(f"release.{r}" for r in RELEASE)
        + tuple(f"models.{m}" for m in MODELS) + tuple(f"evals.{e}" for e in EVALS))
_GROUPS = ("commands.", "budget.", "release.", "models.", "evals.")
DEFAULT_BRANCH_PATTERN = "feature/{id}-{slug}"
INTEGRATIONS = ("pr", "local")
_ABSENT = object()

Found = dict[str, tuple[str, str]]   # key -> (value, the file it was read from)


def _config_path(root: Path) -> Path:
    return state_root(root) / "config.json"


def _load(root: Path) -> dict[str, Any]:
    p = _config_path(root)
    if not p.is_file():
        raise SystemExit("run `nu-sdlc init` first")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(root: Path, cfg: dict[str, Any]) -> None:
    p = _config_path(root)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def _get(cfg: dict[str, Any], key: str) -> Any:
    if key.startswith(_GROUPS):
        group, name = key.split(".", 1)
        return (cfg.get(group) or {}).get(name, _ABSENT)
    return cfg.get(key, _ABSENT)


def _with(cfg: dict[str, Any], key: str, value: Any) -> dict[str, Any]:
    if key.startswith(_GROUPS):
        group, name = key.split(".", 1)
        return {**cfg, group: {**(cfg.get(group) or {}), name: value}}
    return {**cfg, key: value}


# ---------- detection: read manifests, never run anything ----------

def _read(path: Path) -> str:
    """A manifest's text, only when it is a regular file of its own: a FIFO would block detection (and the
    gate, which detects again), and a symlink could put a file that is not committed behind the repo's
    policy. Anything else reads as empty, so it gives no guess."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return ""
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _test_fallback(root: Path) -> Found:
    for name, cmd in adopt._TEST_CMDS:
        if (root / name).is_file():
            return {"commands.test": (cmd, name)}
    return {}


def _cargo(root: Path) -> Found:
    if not (root / "Cargo.toml").is_file():
        return {}
    return {"commands.lint": ("cargo clippy -- -D warnings", "Cargo.toml"),
            "commands.format": ("cargo fmt --check", "Cargo.toml")}


def _go(root: Path) -> Found:
    if not (root / "go.mod").is_file():
        return {}
    return {"commands.lint": ("go vet ./...", "go.mod"),
            "commands.format": ('test -z "$(gofmt -l .)"', "go.mod")}


def _gradle_cmd(root: Path) -> str:
    return "./gradlew" if (root / "gradlew").is_file() else "gradle"


def _maven(root: Path) -> Found:
    text = _read(root / "pom.xml")
    if not text:
        return {}
    mvn = "./mvnw" if (root / "mvnw").is_file() else "mvn"
    found: Found = {"commands.test": (f"{mvn} -q test", "pom.xml")}
    if "maven-checkstyle-plugin" in text:
        found["commands.lint"] = (f"{mvn} -q checkstyle:check", "pom.xml")
    if "spotless-maven-plugin" in text:
        found["commands.format"] = (f"{mvn} -q spotless:check", "pom.xml")
    return found


def _gradle_text(root: Path, name: str) -> str:
    # an Android app keeps its plugin in a module's build file, so read the module files too
    return _read(root / name) + "".join(_read(p) for p in sorted(root.glob("*/build.gradle*"))[:20])


def _is_android(text: str) -> bool:
    return "com.android.application" in text or "com.android.library" in text


def _gradle(root: Path) -> Found:
    name = next((n for n in ("build.gradle.kts", "build.gradle") if (root / n).is_file()), None)
    if name is None:
        return {}
    gw = _gradle_cmd(root)
    text = _gradle_text(root, name)
    android = _is_android(text)
    found: Found = {"commands.test": (f"{gw} testDebugUnitTest" if android else f"{gw} test", name)}
    if android:
        found["commands.lint"] = (f"{gw} lint", name)
    elif "checkstyle" in text:
        found["commands.lint"] = (f"{gw} checkstyleMain", name)
    if "spotless" in text:
        found["commands.format"] = (f"{gw} spotlessCheck", name)
    return found


def _dotnet(root: Path) -> Found:
    hit = next(iter(sorted(root.glob("*.sln")) + sorted(root.glob("*.csproj")) + sorted(root.glob("*/*.csproj"))), None)
    if hit is None:
        return {}
    src = hit.relative_to(root).as_posix()
    return {"commands.test": ("dotnet test --nologo", src), "commands.build": ("dotnet build --nologo", src),
            "commands.format": ("dotnet format --verify-no-changes", src)}


def _terraform(root: Path) -> Found:
    # validate needs `terraform init`, which downloads providers: only the offline checks are guessed
    if not any(root.glob("*.tf")) and not any(root.glob("*/*.tf")):
        return {}
    found: Found = {"commands.format": ("terraform fmt -check -recursive", "*.tf")}
    if (root / ".tflint.hcl").is_file():
        found["commands.lint"] = ("tflint --recursive", ".tflint.hcl")
    return found


def _flutter_tool(text: str) -> str:
    return "flutter" if re.search(r"^\s*flutter\s*:", text, re.M) else "dart"


def _flutter(root: Path) -> Found:
    text = _read(root / "pubspec.yaml")
    if not text:
        return {}
    tool = _flutter_tool(text)
    return {"commands.test": (f"{tool} test", "pubspec.yaml"), "commands.lint": (f"{tool} analyze", "pubspec.yaml"),
            "commands.format": ("dart format --output=none --set-exit-if-changed .", "pubspec.yaml")}


def _swift(root: Path) -> Found:
    if not (root / "Package.swift").is_file():
        return {}
    return {"commands.test": ("swift test", "Package.swift"), "commands.build": ("swift build", "Package.swift")}


def _pyproject(root: Path) -> Found:
    text = _read(root / "pyproject.toml")   # text search: tomllib needs Python 3.11
    found: Found = {}
    if "[tool.pytest" in text:
        found["commands.test"] = ("python3 -m pytest -q", "pyproject.toml")
    if "[tool.ruff" in text:
        found["commands.lint"] = ("ruff check .", "pyproject.toml")
        found["commands.format"] = ("ruff format --check .", "pyproject.toml")
    if "[tool.mypy" in text:
        found["commands.typecheck"] = ("mypy .", "pyproject.toml")
    return found


def _pm(root: Path) -> str:
    """The lock file names the package manager the project uses."""
    return next((t for f, t in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"),
                                ("bun.lock", "bun")) if (root / f).is_file()), "npm")


def _package_json(root: Path) -> Found:
    try:
        scripts = json.loads(_read(root / "package.json") or "{}").get("scripts") or {}
    except (json.JSONDecodeError, AttributeError):
        return {}
    if not isinstance(scripts, dict):
        return {}
    pm = _pm(root)
    found: Found = {}
    if "test" in scripts and "no test specified" not in str(scripts["test"]):
        found["commands.test"] = (f"{pm} test", "package.json")
    for key, script in (("lint", "lint"), ("format", "format:check"), ("typecheck", "typecheck"), ("build", "build")):
        if script in scripts:
            found[f"commands.{key}"] = (f"{pm} run {script}", "package.json")
    return found


def _makefile(root: Path) -> Found:
    targets = set(re.findall(r"^([A-Za-z0-9_-]+):", _read(root / "Makefile"), re.M))
    found: Found = {}
    for key, names in (("test", ("test",)), ("lint", ("lint",)),
                       ("format", ("format-check", "fmt-check")), ("typecheck", ("typecheck",)),
                       ("build", ("build",))):
        hit = next((n for n in names if n in targets), None)
        if hit:
            found[f"commands.{key}"] = (f"make {hit}", "Makefile")
    return found


def _github_remote(root: Path) -> bool:
    return "github.com" in (adopt._git(root, "remote", "-v") or "")


def _git_facts(root: Path) -> Found:
    found: Found = {}
    base = adopt._default_branch(root)
    if base:
        found["base_branch"] = (base, "git")
    if _github_remote(root):
        found["integration"] = ("pr", "git remote")
    return found


# later sources win: a Makefile target is the project's own word for the check
_SOURCES = (_test_fallback, _cargo, _go, _maven, _gradle, _dotnet, _terraform, _flutter, _swift,
            _pyproject, _package_json, _makefile, _git_facts)


def _detected(root: Path) -> Found:
    found: Found = {}
    for source in _SOURCES:
        found.update(source(root))
    return found


# ---------- U2/U4 evidence: what a detection found, judged at the first floor run after it ----------

DETECT_VERDICT_NOTE = "detect verdict "    # U2/U4: `detect_verdict_note`, written by `detect` under the reserved name
# the ecosystems beyond Make, npm, Python, Go and Cargo (U4)
EXTENDED = ("maven", "gradle", "android", "dotnet", "terraform", "flutter", "dart", "swiftpm", "pnpm", "yarn", "bun")
_FILE_ECO = {"pyproject.toml": "python", "pytest.ini": "python", "setup.py": "python", "go.mod": "go",
             "Cargo.toml": "cargo", "pom.xml": "maven", "Package.swift": "swiftpm", "Gemfile": "ruby",
             "composer.json": "php", "mix.exs": "elixir", "*.tf": "terraform", ".tflint.hcl": "terraform",
             "Makefile": "make"}
# a manifest whose presence names an ecosystem (Make is a task runner: it counts only for a target it offers)
_MANIFESTS = ("package.json", "pyproject.toml", "pytest.ini", "setup.py", "go.mod", "Cargo.toml", "pom.xml",
              "build.gradle", "build.gradle.kts", "pubspec.yaml", "Package.swift", "Gemfile", "composer.json", "mix.exs")


def _eco_of(root: Path, source: str) -> str | None:
    """The ecosystem a detected value was read from (`Found`'s second field); None for git facts."""
    if source == "package.json":
        return _pm(root)
    if source in ("build.gradle", "build.gradle.kts"):
        return "android" if _is_android(_gradle_text(root, source)) else "gradle"
    if source == "pubspec.yaml":
        return _flutter_tool(_read(root / source))
    if source.endswith((".sln", ".csproj")):
        return "dotnet"
    return _FILE_ECO.get(source)


def ecosystems(root: Path) -> dict[str, set[str]]:
    """Each ecosystem the repo's manifests name -> the command keys `detect` offers for it (empty when it
    offers none: the manifest was seen and no command came of it). Reads files only, never runs one."""
    root = Path(root)
    out: dict[str, set[str]] = {}
    for source in _SOURCES:
        for key, (_, src) in source(root).items():
            if key.startswith("commands.") and (eco := _eco_of(root, src)):
                out.setdefault(eco, set()).add(key)
    present = [n for n in _MANIFESTS if (root / n).is_file() or (root / n).is_symlink()]
    dotnet = sorted(root.glob("*.sln")) + sorted(root.glob("*.csproj")) + sorted(root.glob("*/*.csproj"))
    present += [p.relative_to(root).as_posix() for p in dotnet[:1]]
    present += ["*.tf"] if any(root.glob("*.tf")) or any(root.glob("*/*.tf")) else []
    for name in present:
        if (eco := _eco_of(root, name)):
            out.setdefault(eco, set())
    return out


def detect_verdict_note(root: Path, found: Found, filled: dict[str, Any]) -> str | None:
    """U2/U4: `detect verdict ecosystem=<e> ... filled=<check>:<ecosystem>:<fingerprint>,...|- empty=<e,...>|-`:
    the ecosystems the manifests name, each command key this detection filled (with the ecosystem it was read
    from and a fingerprint of the value, never the value) and the ecosystems that offered no command. None
    when it filled no command and no ecosystem came out empty: nothing for the floor to judge."""
    ecos = ecosystems(root)
    empty = sorted(e for e, keys in ecos.items() if not keys)
    cmds = {k: v for k, v in filled.items() if k.startswith("commands.") and k in found}
    if not ecos or not (cmds or empty):
        return None
    shown = ",".join(f"{k.split('.', 1)[1]}:{_eco_of(root, found[k][1]) or 'other'}:{_short(v)}"
                     for k, v in sorted(cmds.items()))
    return (DETECT_VERDICT_NOTE + "".join(f"ecosystem={e} " for e in sorted(ecos))
            + f"filled={shown or '-'} empty={','.join(empty) or '-'}")


def _log_detect_verdict(root: Path, found: Found, filled: dict[str, Any]) -> None:
    """Best effort: a verdict that cannot be read or written never changes what `detect` did."""
    try:
        note = detect_verdict_note(root, found, filled)
    except Exception:
        return
    if note:
        memory.log_refusal(root, "profile", "", note)


def _row(key: str, value: Any, source: str) -> dict[str, str]:
    return {"key": key, "value": "" if value is None else str(value), "source": source}


def detect(root: Path) -> list[dict[str, str]]:
    """Fill the keys that are not set. A key that is set, also to null, is never overwritten.
    The file is read and written under the config lock `human.enroll` takes, so an enrollment
    that lands while the repo is scanned is not lost."""
    root = Path(root)
    found = _detected(root)
    rows: list[dict[str, str]] = []
    with locks.locked(root, "config"):
        cfg = _load(root)
        new = cfg
        for key in KEYS:
            current = _get(cfg, key)
            if current is not _ABSENT:
                rows.append(_row(key, current, "off (human)" if current is None else "set"))
            elif key in found:
                value, source = found[key]
                new = _with(new, key, value)
                rows.append(_row(key, value, f"detected ({source})"))
            else:
                rows.append(_default_row(root, key))
        if new != cfg:
            _save(root, new)
            _record_detected(root, new, [r["key"] for r in rows if r["source"].startswith("detected")])
    _log_detect_verdict(root, found, {r["key"]: r["value"] for r in rows if r["source"].startswith("detected")})
    return rows


def _record_detected(root: Path, cfg: dict[str, Any], keys: list[str]) -> None:
    """Put the keys `detect` just filled on record, so a clone that detects other values (another git
    remote, another default branch) still passes `policy_problems`. Only these keys: a hand edit made
    before `detect` ran stays off the record. Only once a policy is on record: `init` puts what it
    detected in the baseline itself."""
    flat = _flat(cfg)
    added = {k: flat[k] for k in keys if k in flat}
    if added and _recorded(root)[0] is not None:
        memory.log_event(root, "profile", human.AGENT, "", "info",
                         note=DETECT_NOTE + ",".join(f"{k}:{v}" for k, v in sorted(added.items())))


def _default_row(root: Path, key: str) -> dict[str, str]:
    if key == "branch_pattern":
        return _row(key, DEFAULT_BRANCH_PATTERN, "default")
    if key == "integration":      # the same answer `effective` gives the delivery commands
        return _row(key, "pr", "default (git remote)") if _github_remote(root) else _row(key, "local", "default")
    if key == "base_branch" and adopt._default_branch(root):
        return _row(key, adopt._default_branch(root), "default (git)")
    if key == "release.sbom":
        return _row(key, None, f"not configured; suggested: {sbom_recipe(root)}")
    return _row(key, None, "not configured")


def sbom_recipe(root: Path) -> str:
    """A command that prints a CycloneDX SBOM to stdout for the repo's stack. Only a suggestion for a human
    to set; the tool it names is not installed or run by nu-sdlc."""
    if (root / "package-lock.json").is_file():
        return "npm sbom --sbom-format cyclonedx"
    if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file():
        return "cyclonedx-py environment"
    if (root / "go.mod").is_file():
        return "cyclonedx-gomod mod -json"
    return "syft dir:. -o cyclonedx-json"


def show(root: Path) -> list[dict[str, str]]:
    root = Path(root)
    cfg = _load(root)
    rows: list[dict[str, str]] = []
    for key in KEYS:
        current = _get(cfg, key)
        if current is _ABSENT:
            rows.append(_default_row(root, key))
        else:
            rows.append(_row(key, current, "off (human)" if current is None else "set"))
    return rows


def effective(root: Path) -> dict[str, Any]:
    """The profile the delivery commands act on: what is set, and for a key that is not set,
    what the repo says today. `commands` holds only the keys that are present."""
    root = Path(root)
    cfg = _load(root)
    integration = cfg.get("integration") or ("pr" if _github_remote(root) else "local")
    return {
        "base_branch": cfg.get("base_branch") or adopt._default_branch(root),
        "branch_pattern": cfg.get("branch_pattern") or DEFAULT_BRANCH_PATTERN,
        "integration": integration,
        "commands": dict(cfg.get("commands") or {}),
        "release_smoke": (cfg.get("release") or {}).get("smoke"),
        "release_sbom": (cfg.get("release") or {}).get("sbom"),
        "release_environments": (cfg.get("release") or {}).get("environments"),
        "release_version_probe": (cfg.get("release") or {}).get("version_probe"),
        "release_health": (cfg.get("release") or {}).get("health"),
        "release_max_age_hours": (cfg.get("release") or {}).get("max_age_hours"),
        "evals_min_pass_rate": (cfg.get("evals") or {}).get("min_pass_rate"),
    }


def set_key(root: Path, key: str, value: str, by: str | None = None) -> dict[str, Any]:
    """A human sets one key, after the passphrase at a terminal; the event cites the authorization,
    whose scope is the key and the stored value."""
    root = Path(root)
    if key not in KEYS:
        raise SystemExit(f"unknown profile key {key!r}; one of: {', '.join(KEYS)}")
    stored: Any = value
    if value == "null":
        if not key.startswith("commands."):
            raise SystemExit("only a commands.* key can be switched off with null; a budget.* key is removed by setting it very high")
        stored = None
    elif not value.strip():
        raise SystemExit("the value is empty; use null to switch a check off")
    elif key == "integration" and value not in INTEGRATIONS:
        raise SystemExit(f"integration is one of: {', '.join(INTEGRATIONS)}")
    elif key == "branch_pattern" and "{id}" not in value:
        raise SystemExit("branch_pattern must contain {id}")
    elif key.startswith("budget."):
        try:
            stored = float(value)
        except ValueError:
            raise SystemExit(f"{key} is an amount in US dollars, such as 25 or 2.5") from None
        if not stored >= 0:                              # also refuses nan
            raise SystemExit(f"{key} cannot be negative")
    elif key == "evals.min_pass_rate":
        try:
            stored = float(value)
        except ValueError:
            stored = float("nan")
        if not 0.0 <= stored <= 1.0:                     # also refuses nan
            raise SystemExit(f"{key} is a pass rate between 0 and 1, such as 0.9")
    elif key == "release.environments":
        stored = environments(value)
    elif key == "release.max_age_hours":
        try:
            stored = float(value)
        except ValueError:
            stored = float("nan")
        if not stored > 0:                               # also refuses nan
            raise SystemExit(f"{key} is a number of hours above 0, such as 24")
    scope = f"{key}={json.dumps(stored)}"
    by = human.default_name(root, by)
    nonce = human.authorize(root, "profile-set", scope, by,
                            detail=f"set the profile key {key} to {human.show(json.dumps(stored), 200)}")
    with locks.locked(root, "config"):                     # re-read inside: an enrollment may have written meanwhile
        cfg = _with(_load(root), key, stored)
        _save(root, cfg)
    memory.log_event(root, "profile", by, "", "info",
                     note=f"profile set {scope} policy={policy_map(cfg)} {human.cite(nonce)}")
    return {"key": key, "value": stored}


ENV_CLASSES = ("local-sim", "test", "staging", "production")
_ENV_NAME = re.compile(r"[A-Za-z0-9_.-]{1,40}")


def environments(value: str) -> dict[str, str]:
    """`release.environments` as a human types it: a JSON object of environment name -> class."""
    try:
        envs = json.loads(value)
    except ValueError:
        envs = None
    if not isinstance(envs, dict) or not envs:
        raise SystemExit('release.environments is a JSON object, name -> class, such as '
                         '\'{"staging": "staging", "prod": "production"}\'')
    for name, cls in envs.items():
        if not _ENV_NAME.fullmatch(name):
            raise SystemExit(f"environment name {name!r}: letters, digits, '.', '_' or '-' (at most 40)")
        if cls not in ENV_CLASSES:
            raise SystemExit(f"environment {name}: class {cls!r} is not one of {', '.join(ENV_CLASSES)}")
    return envs


# ---------- the policy on record ----------

POLICY_CHANGED = "config.json is not the policy nu-sdlc last recorded"
_MAP = r"[A-Za-z0-9_.?-]+:[0-9a-f]{8}(?:,[A-Za-z0-9_.?-]+:[0-9a-f]{8})*"
_RECORDS = re.compile(r"^(?:policy (?P<baseline>baseline)|profile (?:set .*|accept)) policy=(?P<map>" + _MAP + ")"
                      r"(?: auth=[0-9a-f]{16})?$")
DETECT_NOTE = "profile detect added="       # `detect` writes it as the CLI's own agent, which `nu-sdlc log` refuses
_DETECTED = re.compile("^" + re.escape(DETECT_NOTE) + "(?P<map>" + _MAP + ")$")
_NAME = re.compile(r"[A-Za-z0-9_.-]+")


def _short(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:8]


def _flat(cfg: dict[str, Any]) -> dict[str, str]:
    """key -> fingerprint of its value, for every key but `humans` (enrollment writes it, under its own
    check); `commands.*` and `budget.*` one by one, so a key `detect` fills later is told apart."""
    out: dict[str, str] = {}
    for k, v in cfg.items():
        if k == "humans":
            continue
        items = ([(f"{k}.{kk}", vv) for kk, vv in v.items()] if k + "." in _GROUPS and isinstance(v, dict)
                 else [(k, v)])
        for name, value in items:
            out[name if _NAME.fullmatch(name) else "?" + _short(name)] = _short(value)
    return out


def policy_map(cfg: dict[str, Any]) -> str:
    """The policy as a ledger note carries it: `key:fingerprint` pairs in a fixed order."""
    return ",".join(f"{k}:{v}" for k, v in sorted(_flat(cfg).items()))


def map_sha(policy: str) -> str:
    """One line for the passphrase prompt's scope: the sha of a policy map."""
    return hashlib.sha256(policy.encode("utf-8")).hexdigest()[:16]


def baseline_note(cfg: dict[str, Any]) -> str:
    """What `init` logs when it writes config.json; `nu-sdlc log` refuses to write one."""
    return f"policy baseline policy={policy_map(cfg)}"


def _pairs(policy: str) -> dict[str, str]:
    return dict(pair.split(":") for pair in policy.split(","))


# the keys a `detect` source can fill (`_SOURCES`); never sast, deps or license, never a safety key
DETECTABLE = ("base_branch", "integration") + tuple(f"commands.{c}" for c in ("test", "lint", "format", "typecheck",
                                                                                "build"))


def _producible(root: Path, detected: dict[str, str]) -> dict[str, set[str]]:
    """key -> the fingerprints a detect record may put on record in this checkout. A detect record carries
    no secret, so a script can append one: it counts only for a value `detect` could have written. A
    command is the repo's own detection today (manifests travel with the commit). `integration` is `pr`,
    the only value `detect` writes. `base_branch` is today's detection, or `main`, `master` or `develop`
    where that branch exists here: the values `adopt._default_branch` can return in the origin."""
    out = {k: {v} for k, v in detected.items() if k in DETECTABLE}
    out.setdefault("integration", set()).add(_short("pr"))
    for b in ("main", "master", "develop"):
        if any(adopt._git(root, "rev-parse", "--verify", "--quiet", ref) is not None
               for ref in (f"refs/heads/{b}", f"refs/remotes/origin/{b}")):
            out.setdefault("base_branch", set()).add(_short(b))
    return out


def _recorded(root: Path, producible=None):
    """(the policy on record, key -> fingerprint, or None when none is; problems). The policy is the last
    baseline, `set` or `accept`, plus what later detect records add: a key only, never a change to one,
    each entry only when `producible()` allows it (else it counts for nothing, and the key is held to the
    rule for an unrecorded key). A detect record not written as the CLI's agent (`nu-sdlc log` refuses
    that name), or naming a key `detect` never fills, is reported: no CLI run writes one."""
    recorded: dict[str, str] | None = None
    allowed: dict[str, set[str]] | None = None        # read git only when a detect record is there
    out: list[str] = []
    for e in memory.read_events(root, stage="profile"):
        note = e.get("note") or ""
        if (m := _RECORDS.match(note)):
            if m["baseline"] and recorded is not None:
                out.append("the ledger holds a second policy baseline: only `nu-sdlc init` writes one, when it "
                           "makes config.json; a human looks at nu-sdlc/.ledger/events.jsonl")
            recorded = _pairs(m["map"])
        elif note.startswith("profile detect"):
            m = _DETECTED.match(note)
            pairs = _pairs(m["map"]) if m else {}
            if not m or e.get("agent") != human.AGENT or any(k not in DETECTABLE for k in pairs):
                out.append(f"the ledger holds a detect record nu-sdlc did not write ({note[:60]!r}): a human "
                           "looks at nu-sdlc/.ledger/events.jsonl")
            elif recorded is not None and producible is not None:
                allowed = producible() if allowed is None else allowed
                recorded = {**{k: v for k, v in pairs.items() if v in allowed.get(k, ())}, **recorded}
    return recorded, out


def policy_problems(root: Path) -> list[str]:
    """Part of the gate: config.json is the policy on record (`_recorded`), apart from keys filled since
    without a record (a hand edit, or a repo older than detect records), each still what the repo shows
    today. A repository with no policy on record (made before this check) has none."""
    seen: dict[str, dict[str, str]] = {}

    def detected() -> dict[str, str]:              # read the repo once, and only when a check needs it
        if "d" not in seen:
            seen["d"] = {k: _short(v) for k, (v, _) in _detected(root).items()}
        return seen["d"]
    recorded, out = _recorded(root, lambda: _producible(root, detected()))
    if recorded is None:
        return out
    try:
        now = _flat(_load(root))
    except ValueError:
        return out + [f"{POLICY_CHANGED}: it cannot be read as JSON. A human restores it"]
    changed = sorted(k for k in recorded if now.get(k) != recorded[k])
    added = sorted(k for k in now if k not in recorded and detected().get(k) != now[k])
    if changed or added:
        what = "; ".join(x for x in (f"changed or removed: {', '.join(changed)}" if changed else "",
                                     f"added: {', '.join(added)}" if added else "") if x)
        out.append(f"{POLICY_CHANGED} ({what}): it was changed outside `nu-sdlc profile set`. A human checks the "
                   "file and runs `nu-sdlc profile accept`, or restores it")
    return out


def accept(root: Path, by: str | None = None) -> dict[str, Any]:
    """A human accepts config.json as it is now, after a hand edit, with the passphrase at a terminal."""
    root = Path(root)
    cfg = _load(root)
    policy = policy_map(cfg)
    by = human.default_name(root, by)
    shown = json.dumps({k: v for k, v in cfg.items() if k != "humans"}, indent=1, sort_keys=True)
    nonce = human.authorize(root, "profile-accept", f"config sha={map_sha(policy)}", by,
                            detail="accept nu-sdlc/config.json as it is now; a check it switches off stays off:\n" + shown)
    if policy_map(_load(root)) != policy:
        raise SystemExit("config.json changed while the passphrase was asked; nothing was recorded, run it again")
    memory.log_event(root, "profile", by, "", "info", note=f"profile accept policy={policy} {human.cite(nonce)}")
    return {"accepted": map_sha(policy)}
