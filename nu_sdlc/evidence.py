"""Evidence provenance: what exactly a verification ran on, as one hashable record.

A pass means something only when the inputs are known. `manifest` describes one verification run:
the commit and its tree, the check commands, the dependency lock files at that commit (by blob id),
the files git ignores that were present in the checkout (they can change a result and are in no
commit), and the tool versions. `digest` hashes the canonical JSON of it. The verify floor logs the
manifest's short form with the result (`evidence ...` event), and the release check compares it with
what the commands and lock files are now, so a change of either makes the old pass stale.

`isolated_run` runs the checks in a fresh detached git worktree of the commit, where no untracked or
ignored file of the developer's checkout exists: `nu-sdlc verify floor --clean`, or
`verify_isolated: true` in config.json. A project whose checks need installed dependencies in ignored
folders (node_modules, .venv) must install them in its test command for a clean run to pass.

Environment variables are not recorded by value (they may hold secrets); only the names of a fixed
list that change how common tools behave, when set.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from . import gitio

LOCK_FILES = re.compile(
    r"(?:^|/)(?:package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb|poetry\.lock|"
    r"Pipfile\.lock|uv\.lock|requirements[\w.-]*\.txt|go\.sum|Cargo\.lock|Gemfile\.lock|composer\.lock|"
    r"pyproject\.toml|package\.json|go\.mod|Cargo\.toml)$"
)
ENV_NAMES = ("CI", "NODE_ENV", "PYTHONPATH", "VIRTUAL_ENV", "JAVA_HOME", "GOFLAGS", "RAILS_ENV", "DJANGO_SETTINGS_MODULE")
_EVIDENCE_NOTE = re.compile(r"^evidence (?P<kind>\S+) commit=(?P<commit>[0-9a-f]+) .*?commands=(?P<commands>[0-9a-f]{12}) "
                            r"locks=(?P<locks>[0-9a-f]{12}) ignored=(?P<ignored>\d+) isolated=(?P<isolated>yes|no) "
                            r"sha256=(?P<sha>[0-9a-f]{64})$")


def _sha(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def commands_hash(commands: dict[str, Any]) -> str:
    return _sha(commands)[:12]


def locks_at(root: Path, commit: str) -> dict[str, str]:
    """{path: blob id} of the dependency files at `commit`, from git, not the working tree."""
    raw = gitio.out(root, "ls-tree", "-r", "-z", commit) or ""
    out = {}
    for entry in raw.split("\0"):
        meta, _, path = entry.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob" and LOCK_FILES.search(path):
            out[path] = parts[2]
    return out


def locks_hash(root: Path, commit: str) -> str:
    return _sha(locks_at(root, commit))[:12]


def ignored_present(root: Path) -> list[str]:
    """Ignored files and folders present in the checkout (git's own summary: a whole ignored folder
    is one entry)."""
    raw = gitio.out(root, "status", "--ignored", "--porcelain=v1", "-z") or ""
    return sorted(e[3:] for e in raw.split("\0") if e.startswith("!! "))


def environment() -> dict[str, Any]:
    import os
    git = (gitio.out(Path("."), "--version") or "").strip()
    return {"python": sys.version.split()[0], "platform": platform.platform(terse=True), "git": git,
            "env_set": sorted(n for n in ENV_NAMES if os.environ.get(n))}


def manifest(root: Path, *, kind: str, story: str, commit: str, base: str | None, commands: dict[str, Any],
             changed: list[str] | None, result: str, isolated: bool) -> dict[str, Any]:
    ignored = [] if isolated else ignored_present(root)
    return {
        "kind": kind, "story": story, "commit": commit, "base": base,
        "tree": gitio.out(root, "rev-parse", f"{commit}^{{tree}}"),
        "commands": commands, "commands_hash": commands_hash(commands),
        "locks": locks_at(root, commit), "changed": sorted(changed or []),
        "ignored_present": ignored, "isolated": isolated, "environment": environment(), "result": result,
    }


def digest(m: dict[str, Any]) -> str:
    return _sha(m)


def note(m: dict[str, Any]) -> str:
    """The ledger line: short, parseable, ends with the digest of the whole manifest."""
    return (f"evidence {m['kind']} commit={m['commit']} tree={(m['tree'] or '-')[:12]} "
            f"commands={m['commands_hash']} locks={_sha(m['locks'])[:12]} ignored={len(m['ignored_present'])} "
            f"isolated={'yes' if m['isolated'] else 'no'} sha256={digest(m)}")


def parse(text: str) -> dict[str, str] | None:
    m = _EVIDENCE_NOTE.match(text or "")
    return m.groupdict() if m else None


def stale_reasons(root: Path, recorded: dict[str, str], commands: dict[str, Any]) -> list[str]:
    """Why evidence recorded for a commit no longer describes what a run would use now."""
    out = []
    if recorded["commands"] != commands_hash(commands):
        out.append("the check commands changed after it ran")
    if recorded["locks"] != locks_hash(root, recorded["commit"]):     # same commit: only a rewritten history moves it
        out.append("the dependency files at its commit differ from what it recorded")
    return out


def isolated_run(root: Path, commit: str, run: Callable[[Path], Any]) -> Any:
    """`run(path)` in a fresh detached worktree of `commit`; the worktree is removed afterwards."""
    tmp = Path(tempfile.mkdtemp(prefix="nu-sdlc-verify-"))
    wt = tmp / "wt"
    rc, _, err = gitio.run(root, "worktree", "add", "--detach", "-q", str(wt), commit)
    if rc != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit(f"cannot make a clean worktree of {commit[:7]}: {err.strip()[:200]}")
    try:
        return run(wt)
    finally:
        gitio.run(root, "worktree", "remove", "--force", str(wt))
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.run(["git", "-C", str(root), "worktree", "prune"], capture_output=True)
