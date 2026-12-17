"""Stage 00 -- adopt an existing application.

The pipeline is otherwise greenfield: a one-line request with no code behind
it. A brownfield repo needs an as-is baseline first, and whatever is already
in flight must take precedence over new requests. The deterministic half of
that is here; the prose half (as-is documents) is the agents' job, driven by
stages/00-adopt.md.

`nu-sdlc adopt`:
  1. inventories the repo into nu-sdlc/baseline.json (CLI-owned):
     stack from manifests, a test command guess, docs/ADRs/CI present,
     source file counts, TODO/FIXME count, and git state -- current branch,
     commits ahead of the default branch, uncommitted changes, every other
     local branch with unmerged commits.
  2. opens the adoption epic (once; re-runs refresh the baseline only).
  3. creates one in-flight story per unmerged branch and one for a dirty
     working tree, Draft, tier from config, `Origin: in-flight`. Created
     before anything else, so their time-sortable ids put them first in
     `nu-sdlc next`. Their single AC is manual: a human decides whether the
     change ships, is re-scoped, or is dropped -- the agents describe it,
     they don't decide it.
Everything it reads is read-only on the repo; it never runs the test
command it guesses.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from . import artifacts, index, memory

BASELINE = "baseline.json"
ADOPT_STAGE = "00-adopt"

_MANIFESTS = {
    "package.json": "node", "pnpm-lock.yaml": "node", "yarn.lock": "node", "tsconfig.json": "typescript",
    "pyproject.toml": "python", "requirements.txt": "python", "setup.py": "python", "Pipfile": "python",
    "go.mod": "go", "Cargo.toml": "rust", "pom.xml": "java-maven", "build.gradle": "java-gradle",
    "build.gradle.kts": "kotlin-gradle", "Gemfile": "ruby", "composer.json": "php", "mix.exs": "elixir",
    "Package.swift": "swift", "pubspec.yaml": "dart-flutter", "Dockerfile": "docker", "docker-compose.yml": "docker",
    "serverless.yml": "serverless", "terraform": "terraform", "next.config.js": "nextjs", "next.config.mjs": "nextjs",
    "nuxt.config.ts": "nuxt", "angular.json": "angular", "vite.config.ts": "vite",
}
_TEST_CMDS = [
    ("package.json", "npm test"), ("pyproject.toml", "python3 -m pytest -q"), ("pytest.ini", "python3 -m pytest -q"),
    ("setup.py", "python3 -m pytest -q"), ("go.mod", "go test ./..."), ("Cargo.toml", "cargo test"),
    ("pom.xml", "mvn -q test"), ("build.gradle", "./gradlew test"), ("build.gradle.kts", "./gradlew test"),
    ("Gemfile", "bundle exec rspec"), ("composer.json", "composer test"), ("mix.exs", "mix test"),
]
_DOC_HINTS = ["README.md", "README.rst", "README", "CHANGELOG.md", "CONTRIBUTING.md", "ARCHITECTURE.md",
              "docs", "doc", "adr", "docs/adr", "docs/decisions", "decisions", "openapi.yaml", "openapi.json", "swagger.json"]
_CI_HINTS = [".github/workflows", ".gitlab-ci.yml", ".circleci", "Jenkinsfile", "azure-pipelines.yml", "bitbucket-pipelines.yml"]
_TEXT_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs", ".swift", ".dart",
             ".c", ".cc", ".cpp", ".h", ".hpp", ".scala", ".ex", ".exs", ".sql", ".sh", ".yml", ".yaml", ".toml", ".md"}


def _git(root: Path, *args: str, timeout: int = 30) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _default_branch(root: Path) -> str | None:
    ref = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if ref:
        return ref.split("/", 1)[-1]
    for cand in ("main", "master", "develop"):
        if _git(root, "rev-parse", "--verify", "--quiet", cand) is not None:
            return cand
    return None


def git_state(root: Path) -> dict[str, Any]:
    if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return {"is_repo": False}
    current = _git(root, "rev-parse", "--abbrev-ref", "HEAD") or ""
    default = _default_branch(root)
    # the pipeline's own files (state root, installed .claude/) are not the user's in-flight work
    _own = ("nu-sdlc/", "nu-sdlc", ".claude/", ".claude")
    dirty = [ln for ln in (_git(root, "status", "--porcelain") or "").splitlines()
             if ln.strip() and not ln[3:].strip().strip('"').startswith(_own)]
    ahead = 0
    if default and current and current != default:
        ahead = int(_git(root, "rev-list", "--count", f"{default}..HEAD") or 0)
    recent = (_git(root, "log", "--no-merges", "-15", "--pretty=%h %ad %s", "--date=short") or "").splitlines()
    unmerged: list[dict[str, Any]] = []
    if default:
        for b in (_git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/") or "").splitlines():
            if b in (default, current) or not b:
                continue
            n = int(_git(root, "rev-list", "--count", f"{default}..{b}") or 0)
            if n:
                last = _git(root, "log", "-1", "--pretty=%ad %s", "--date=short", b) or ""
                unmerged.append({"branch": b, "commits_ahead": n, "last": last})
    return {
        "is_repo": True, "current_branch": current, "default_branch": default,
        "ahead_of_default": ahead, "uncommitted": len(dirty), "uncommitted_sample": dirty[:20],
        "recent_commits": recent, "unmerged_branches": unmerged,
    }


def _tracked_files(root: Path) -> list[Path]:
    out = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", timeout=60)
    if out is None:
        return [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts][:20000]
    return [root / x for x in out.split("\0") if x]


def inventory(root: Path) -> dict[str, Any]:
    root = Path(root)
    files = _tracked_files(root)
    names = {p.name for p in files}
    rel_dirs = {str(p.relative_to(root).parent) for p in files}
    stack = sorted({v for k, v in _MANIFESTS.items() if k in names or k in rel_dirs or any(str(p.relative_to(root)).startswith(k + "/") for p in files[:2000])})
    test_cmd = next((cmd for f, cmd in _TEST_CMDS if f in names), None)
    by_ext: dict[str, int] = {}
    for p in files:
        if p.suffix:
            by_ext[p.suffix] = by_ext.get(p.suffix, 0) + 1
    top_ext = dict(sorted(by_ext.items(), key=lambda kv: -kv[1])[:12])
    docs = [d for d in _DOC_HINTS if (root / d).exists()]
    ci = [c for c in _CI_HINTS if (root / c).exists()]
    todo = 0
    for p in files:
        if p.suffix in _TEXT_EXT and p.stat().st_size < 512_000:
            try:
                todo += len(re.findall(r"\b(TODO|FIXME|HACK|XXX)\b", p.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                pass
    top_dirs = sorted({str(p.relative_to(root)).split("/", 1)[0] for p in files if "/" in str(p.relative_to(root))})[:40]
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "root": str(root.resolve()), "files": len(files), "top_level_dirs": top_dirs,
        "stack": stack, "test_command_guess": test_cmd, "files_by_extension": top_ext,
        "docs_present": docs, "ci_present": ci, "todo_fixme_count": todo,
        "existing_state": {"has_nu_sdlc": (artifacts.state_root(root) / "config.json").is_file()},
        "git": git_state(root),
    }


def baseline_path(root: Path) -> Path:
    return artifacts.state_root(root) / BASELINE


# U1: one verdict per `init` and `adopt` run under the reserved name, read again from what the run left
REGISTER_VERDICT_STAGE = "register"           # not a numbered stage: init runs before any stage starts
REGISTER_VERDICT_NOTE = "register verdict "
REGISTER_VERDICT_OK = REGISTER_VERDICT_NOTE + "ok "
REGISTER_VERDICT_FAILED = REGISTER_VERDICT_NOTE + "failed "
_INIT_DIRS = ("epics", "stories", "reviews", ".ledger")
_BASELINE_KEYS = ("stack", "test_command_guess", "docs_present", "ci_present", "git")


def init_problems(root: Path) -> list[str]:
    """What `init` must leave, read again from disk: the state folders and a config.json with this
    project's own `ledger_id` (the chain's genesis)."""
    sr = artifacts.state_root(root)
    why = []
    if not all((sr / d).is_dir() for d in _INIT_DIRS):
        why.append("no-dirs")
    try:
        cfg = json.loads((sr / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [*why, "no-config"]
    if not (isinstance(cfg, dict) and isinstance(cfg.get("ledger_id"), str) and cfg["ledger_id"]):
        why.append("no-ledger-id")
    return why


def adopt_problems(root: Path) -> list[str]:
    """What `adopt` must leave, read again from disk: a baseline.json naming the stack, the test command
    guess, the docs and the CI it found, and the git state."""
    try:
        inv = json.loads(baseline_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["no-baseline"]
    if not (isinstance(inv, dict) and all(k in inv for k in _BASELINE_KEYS)):
        return ["incomplete-baseline"]
    return []


def log_register_verdict(root: Path, cmd: str, step: str, raised: bool) -> str | None:
    """U1: the verdict on one `init` or `adopt` run. Best effort and bounded (memory.log_refusal): it never
    changes the run, and a run that left no config.json has no ledger to take it. The note written, or None."""
    try:
        try:
            why = (["raised"] if raised else []) + (init_problems(root) if cmd == "init" else adopt_problems(root))
        except (Exception, SystemExit):
            why = ["unchecked"]
        if why:
            note = f"{REGISTER_VERDICT_FAILED}cmd={cmd} why={','.join(why)} step={step}"
        elif cmd == "init":
            note = f"{REGISTER_VERDICT_OK}cmd=init step={step}"
        else:
            inv = json.loads(baseline_path(root).read_text(encoding="utf-8"))
            note = (f"{REGISTER_VERDICT_OK}cmd=adopt stack={len(inv['stack'])} "
                    f"tests={'yes' if inv['test_command_guess'] else 'no'} docs={len(inv['docs_present'])} "
                    f"ci={len(inv['ci_present'])} git={'yes' if (inv['git'] or {}).get('is_repo') else 'no'} step={step}")
        return note if memory.log_refusal(root, REGISTER_VERDICT_STAGE, "", note) else None
    except (Exception, SystemExit):
        return None


def adopt(root: Path, product: str | None = None) -> dict[str, Any]:
    """`_adopt`, then its U1 verdict: ok, or failed with the reason, whether it returned or raised."""
    root = Path(root)
    try:
        out = _adopt(root, product)
    except (Exception, SystemExit):
        log_register_verdict(root, "adopt", "adopt", raised=True)
        raise
    log_register_verdict(root, "adopt", "adopt", raised=False)
    return out


def _adopt(root: Path, product: str | None = None) -> dict[str, Any]:
    root = Path(root)
    if not (artifacts.state_root(root) / "config.json").is_file():
        raise SystemExit("run `nu-sdlc init` first")
    inv = inventory(root)
    bp = baseline_path(root)
    first_time = not bp.exists()
    tmp = bp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(inv, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(bp)

    name = product or root.resolve().name
    epics = [e for e in artifacts.load_all(root, "epic") if e.fields.get("Origin") == "adopt"]
    if epics:
        epic = epics[0]
    else:
        epic = artifacts.new_artifact(root, "epic", f"Adopt existing application: {name}",
                                      fields={"Origin": "adopt"},
                                      body=f"As-is baseline for {name}. Inventory: nu-sdlc/{BASELINE}. "
                                           "Documents: artifacts/00-adopt/ in the engagement folder.")
        memory.log_event(root, ADOPT_STAGE, "nu-sdlc", epic.id, "started", note="adopt: baseline written")

    cfg = artifacts.load_config(root)
    existing = {s.fields.get("Branch") for s in artifacts.load_all(root, "story") if s.fields.get("Origin") == "in-flight"}
    created: list[str] = []
    g = inv["git"]
    candidates: list[tuple[str, str]] = []
    if g.get("is_repo"):
        if g.get("uncommitted"):
            candidates.append(("<working-tree>", f"In-flight: {g['uncommitted']} uncommitted change(s) on {g['current_branch']}"))
        if g.get("ahead_of_default"):
            candidates.append((g["current_branch"], f"In-flight: branch {g['current_branch']} ({g['ahead_of_default']} commit(s) ahead of {g['default_branch']})"))
        for b in g.get("unmerged_branches", []):
            candidates.append((b["branch"], f"In-flight: branch {b['branch']} ({b['commits_ahead']} commit(s) ahead of {g['default_branch']})"))
    from . import gate                           # gate imports this module through profile
    for branch, title in candidates:
        if branch in existing:
            continue
        s = artifacts.new_artifact(
            root, "story", title,
            fields={"Epic": epic.id, "Tier": cfg["tier_default"]}, owned={"Origin": "in-flight", "Branch": branch},
            acs=[("A human has decided this in-flight change ships as-is, is re-scoped into new stories, or is dropped", "manual")],
            body="**As a** maintainer\n**I want** the work already in flight understood and decided on before new work starts\n"
                 "**So that** the pipeline continues from where the codebase actually is\n\n"
                 f"Stage 00 describes what this change does (artifacts/00-adopt/in-flight.md); Stage 10 finishes or "
                 f"re-scopes it per the human's decision on AC1.",
        )
        memory.log_event(root, ADOPT_STAGE, "nu-sdlc", s.id, "started", note=f"in-flight: {branch}")
        gate.record_created(root, s)
        created.append(s.id)
    index.write(root)
    from . import codemap                        # codemap imports this module
    cm = codemap.write(root)
    return {"baseline": str(bp), "first_time": first_time, "epic": epic.id, "in_flight_stories": created,
            "codemap": {"files": cm["files"], "importing_files": len(cm["imports"])},
            "stack": inv["stack"], "test_command_guess": inv["test_command_guess"],
            "git": {k: g.get(k) for k in ("current_branch", "default_branch", "ahead_of_default", "uncommitted")} if g.get("is_repo") else None,
            "unmerged_branches": [b["branch"] for b in g.get("unmerged_branches", [])]}
