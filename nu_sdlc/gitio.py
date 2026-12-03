"""Git calls shared by the verify floor, `branch start` and the pull request commands.

`adopt.py` keeps its own read-only helper. This module adds what the delivery commands need:
the return code and stderr of a call that changes something, and a dirty-tree check that leaves
out the pipeline's own paths.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

# the state root and the installed agents, skills and hooks are not the product's own work
OWN_PATHS = ("nu-sdlc/", ".claude/")


def run(root: Path, *args: str, timeout: int = 120) -> tuple[int, str, str]:
    """Return code, stdout and stderr of `git -C <root> <args>`. Never raises on a git error."""
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)
    return r.returncode, r.stdout, r.stderr


def out(root: Path, *args: str) -> str | None:
    """stdout without the trailing newline, or None when git fails."""
    rc, stdout, _ = run(root, *args)
    return stdout.rstrip("\n") if rc == 0 else None


def head(root: Path) -> str | None:
    """The current commit id, or None outside a repository or before the first commit."""
    return out(root, "rev-parse", "--verify", "--quiet", "HEAD")


def branch_exists(root: Path, name: str) -> bool:
    return out(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}") is not None


def dirty(root: Path) -> list[str]:
    """Paths with uncommitted changes, the pipeline's own paths left out."""
    paths: list[str] = []
    for line in (out(root, "status", "--porcelain") or "").splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        if path and not path.startswith(OWN_PATHS):
            paths.append(path)
    return paths


def current_branch(root: Path) -> str | None:
    """The branch HEAD is on, or None when HEAD is detached."""
    return out(root, "symbolic-ref", "--quiet", "--short", "HEAD")


def branch_tip(root: Path, name: str) -> str | None:
    return out(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}")


def is_ancestor(root: Path, commit: str, of: str = "HEAD") -> bool:
    """True when `commit` is `of` or lies behind it."""
    return run(root, "merge-base", "--is-ancestor", commit, of)[0] == 0


def changed_files(root: Path, base: str) -> list[tuple[str, str]] | None:
    """(status letter, path) for every file that differs between `base` and HEAD. None when git
    cannot read the diff. `-z` keeps a name with a space or a non-ASCII letter as it is."""
    raw = out(root, "diff", "-z", "--name-status", "--no-renames", base, "HEAD")
    if raw is None:
        return None
    parts = raw.split("\0")
    return [(status[:1], path) for status, path in zip(parts[0::2], parts[1::2]) if path]


def renamed_from(root: Path, base: str) -> set[str]:
    """The old paths of the files git pairs as a rename between `base` and HEAD."""
    parts = (out(root, "diff", "-z", "--name-status", "-M", base, "HEAD") or "").split("\0")
    old: set[str] = set()
    i = 0
    while i < len(parts) - 1:
        renamed = parts[i].startswith("R")       # R<score>, old path, new path
        if renamed:
            old.add(parts[i + 1])
        i += 3 if renamed else 2
    return old


def added_lines(root: Path, base: str, path: str) -> list[str]:
    """The lines `path` gained between `base` and HEAD."""
    diff = out(root, "diff", "-U0", "--no-renames", base, "HEAD", "--", path) or ""
    lines: list[str] = []
    in_hunk = False                              # the header ends at the first @@; a content line may start with ++
    for ln in diff.splitlines():
        if ln.startswith("@@"):
            in_hunk = True
        elif in_hunk and ln.startswith("+"):
            lines.append(ln[1:])
    return lines
