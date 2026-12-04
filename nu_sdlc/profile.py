"""Repo profile: the commands and branch rules of one product repo.

The profile lives in nu-sdlc/config.json, next to the keys `nu-sdlc init` writes:

    base_branch        branch a story starts from and returns to
    branch_pattern     name of a story branch, default feature/{id}-{slug}
    integration        pr | local
    commands.test, commands.lint, commands.format, commands.typecheck
                       one shell command each; exit 0 means pass

A command key that is absent is "not configured". A command key set to JSON null is switched
off, and only a human can do that. `detect` reads the repo's manifests and fills the keys that
are not set; it never runs a command it finds. `set_key` is human-only: an agent that could
change `commands.test` could switch a check off.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import adopt, human, locks, memory
from .artifacts import state_root

COMMANDS = ("test", "lint", "format", "typecheck")
KEYS = ("base_branch", "branch_pattern", "integration") + tuple(f"commands.{c}" for c in COMMANDS)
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
    if key.startswith("commands."):
        return (cfg.get("commands") or {}).get(key.split(".", 1)[1], _ABSENT)
    return cfg.get(key, _ABSENT)


def _with(cfg: dict[str, Any], key: str, value: Any) -> dict[str, Any]:
    if key.startswith("commands."):
        return {**cfg, "commands": {**(cfg.get("commands") or {}), key.split(".", 1)[1]: value}}
    return {**cfg, key: value}


# ---------- detection: read manifests, never run anything ----------

def _read(path: Path) -> str:
    try:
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


def _package_json(root: Path) -> Found:
    try:
        scripts = json.loads(_read(root / "package.json") or "{}").get("scripts") or {}
    except (json.JSONDecodeError, AttributeError):
        return {}
    if not isinstance(scripts, dict):
        return {}
    found: Found = {}
    if "test" in scripts and "no test specified" not in str(scripts["test"]):
        found["commands.test"] = ("npm test", "package.json")
    for key, script in (("lint", "lint"), ("format", "format:check"), ("typecheck", "typecheck")):
        if script in scripts:
            found[f"commands.{key}"] = (f"npm run {script}", "package.json")
    return found


def _makefile(root: Path) -> Found:
    targets = set(re.findall(r"^([A-Za-z0-9_-]+):", _read(root / "Makefile"), re.M))
    found: Found = {}
    for key, names in (("test", ("test",)), ("lint", ("lint",)),
                       ("format", ("format-check", "fmt-check")), ("typecheck", ("typecheck",))):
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
_SOURCES = (_test_fallback, _cargo, _go, _pyproject, _package_json, _makefile, _git_facts)


def _detected(root: Path) -> Found:
    found: Found = {}
    for source in _SOURCES:
        found.update(source(root))
    return found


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
    return rows


def _default_row(root: Path, key: str) -> dict[str, str]:
    if key == "branch_pattern":
        return _row(key, DEFAULT_BRANCH_PATTERN, "default")
    if key == "integration":      # the same answer `effective` gives the delivery commands
        return _row(key, "pr", "default (git remote)") if _github_remote(root) else _row(key, "local", "default")
    if key == "base_branch" and adopt._default_branch(root):
        return _row(key, adopt._default_branch(root), "default (git)")
    return _row(key, None, "not configured")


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
            raise SystemExit("only a commands.* key can be switched off with null")
        stored = None
    elif not value.strip():
        raise SystemExit("the value is empty; use null to switch a check off")
    elif key == "integration" and value not in INTEGRATIONS:
        raise SystemExit(f"integration is one of: {', '.join(INTEGRATIONS)}")
    elif key == "branch_pattern" and "{id}" not in value:
        raise SystemExit("branch_pattern must contain {id}")
    scope = f"{key}={json.dumps(stored)}"
    by = human.default_name(root, by)
    nonce = human.authorize(root, "profile-set", scope, by,
                            detail=f"set the profile key {key} to {human.show(json.dumps(stored), 200)}")
    with locks.locked(root, "config"):                     # re-read inside: an enrollment may have written meanwhile
        _save(root, _with(_load(root), key, stored))
    memory.log_event(root, "profile", by, "", "info", note=f"profile set {scope} {human.cite(nonce)}")
    return {"key": key, "value": stored}
