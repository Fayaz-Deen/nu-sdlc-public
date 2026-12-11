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


def run(root: Path, *args: str, timeout: int = 120, input: str | None = None) -> tuple[int, str, str]:
    """Return code, stdout and stderr of `git -C <root> <args>`, with `input` on stdin. Never raises
    on a git error."""
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout,
                           input=input)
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


def fork_point(root: Path, base_ref: str, tip: str, start: str | None) -> str | None:
    """The commit the story's own changes are measured from: the merge base of the base branch and
    the tip, so a rebase or a merge of the base never counts other stories' work. When the tip is
    already in the base branch: if it came in on the second-parent side of a merge, the merge base
    of the tip and the base as it was before that merge (the merge's first parent); if it is on the
    base branch's first-parent line (a fast-forward, whatever was merged after it), the recorded
    start when it is behind the tip. None when none can be found (a shallow clone)."""
    if not is_ancestor(root, tip, base_ref):
        return out(root, "merge-base", base_ref, tip)
    # the base branch's first-parent commits that hold the tip, oldest first: the oldest one either
    # has the tip as its first parent (the tip is on that line) or is the merge that brought it in
    chain = (out(root, "rev-list", "--first-parent", "--ancestry-path", "--reverse", f"{tip}..{base_ref}") or "").split()
    if chain:
        parents = (out(root, "rev-list", "--parents", "-n", "1", chain[0]) or "").split()
        if len(parents) >= 3 and parents[1] != tip:
            return out(root, "merge-base", parents[1], tip)
    return start if start and is_ancestor(root, start, tip) else None


def _name_status(raw: str) -> list[tuple[str, list[str]]]:
    """(status letter, paths) from `diff -z --name-status`: a rename or copy has two paths."""
    parts, rows, i = raw.split("\0"), [], 0
    while i < len(parts) - 1:
        st = parts[i]
        n = 2 if st[:1] in ("R", "C") else 1
        rows.append((st[:1], parts[i + 1: i + 1 + n]))
        i += 1 + n
    return rows


def _porcelain(raw: str) -> list[tuple[str, list[str]]]:
    """(XY, paths) from `status --porcelain=v1 -z`: a rename or copy is `XY new\\0old`."""
    parts, rows, i = raw.split("\0"), [], 0
    while i < len(parts):
        entry = parts[i]
        if len(entry) < 4:
            i += 1
            continue
        xy, names = entry[:2], [entry[3:]]
        if "R" in xy or "C" in xy:
            names.append(parts[i + 1] if i + 1 < len(parts) else "")
            i += 1
        rows.append((xy, names))
        i += 1
    return rows


def worktrees(root: Path) -> list[dict[str, str | None]]:
    """Every worktree of the repository: path, HEAD and branch (None when detached)."""
    rows: list[dict[str, str | None]] = []
    for block in (out(root, "worktree", "list", "--porcelain") or "").split("\n\n"):
        fields = dict((ln.split(" ", 1) + [""])[:2] for ln in block.splitlines() if ln)
        if "worktree" in fields and "prunable" not in fields:   # prunable: its folder is gone, nothing uncommitted
            rows.append({"path": fields["worktree"], "head": fields.get("HEAD") or None,
                         "branch": fields.get("branch") or None})
    return rows


def measure(root: Path, story, cache: dict | None = None) -> tuple[set[str] | None, str, set[str]]:
    """(paths, why not, added): the story's changed paths, or None and why they cannot be measured,
    and the paths among them that are new. Committed changes from `fork_point` to the story's tip,
    renames with both names and deletions, plus the staged, unstaged and untracked files of the
    worktree whose HEAD is the story's branch. The pipeline's own paths are left out. Without a
    recorded `branch start`, a story In Progress, Verified or Done cannot be measured; any other
    has changed nothing yet."""
    from . import branch, paths as entries, profile      # these import this module
    cache = {} if cache is None else cache
    memo = cache.setdefault("measured", {})            # one measurement per story and call, whoever asks
    if (story.id, story.status) not in memo:
        memo[(story.id, story.status)] = _measure(root, story, cache, branch, entries, profile)
    return memo[(story.id, story.status)]


AGENT_CONFIG = ".claude/"      # hooks, agent definitions, skills, the installed principles


def agent_config_changes(root: Path, story) -> list[str]:
    """The paths under `.claude/` the story's branch changes. `measure` leaves them out (they are the
    pipeline's own, not product work), so this asks separately: a story never changes the guard, the
    agents or the skills; `nu-sdlc install`, run by a human on the base branch, does. Only the branch's
    commits count: right after `init` the install sits untracked in the worktree, and is not the story's."""
    from . import branch, paths as entries, profile
    # no worktrees in the cache: `_measure` then reads the committed diff only, not worktree status
    found, _, _ = _measure(root, story, {"worktrees": []}, branch, entries, profile, skip=("nu-sdlc/",))
    return sorted(p for p in (found or ()) if p.startswith(AGENT_CONFIG))


def _measure(root: Path, story, cache: dict, branch, entries, profile,
             skip: tuple[str, ...] = OWN_PATHS) -> tuple[set[str] | None, str, set[str]]:
    if "starts" not in cache:
        cache["starts"] = branch.recorded_starts(root)
    start = cache["starts"].get(story.id)
    if start is None:
        if story.status in ("In Progress", "Verified", "Done"):
            return None, "no `nu-sdlc branch start` is on record", set()
        return set(), "", set()               # not started (or held before it started): nothing changed
    name, start_sha = start
    if "base" not in cache:
        cache["base"] = profile.effective(root)["base_branch"]
    base = cache["base"]
    if not base or not branch_exists(root, base):
        return None, "no base branch", set()
    tip = branch_tip(root, name)
    if tip is None:
        return None, f"its branch {name} is gone", set()
    if not is_ancestor(root, start_sha, tip):
        return None, f"its start commit is not behind {name}", set()
    merged = is_ancestor(root, tip, f"refs/heads/{base}")
    fork = fork_point(root, f"refs/heads/{base}", tip, start_sha)
    cache.setdefault("forks", {})[story.id] = (tip, fork)   # the review checks read the story's own commits from it
    if not fork:
        return None, f"no merge base of {base} and {name} (a shallow clone?)", set()
    raw = out(root, "diff", "-z", "--name-status", "-M", fork, tip)
    if raw is None:
        return None, f"the diff of {name} cannot be read", set()
    rows = _name_status(raw)
    if "worktrees" not in cache:
        cache["worktrees"] = worktrees(root)
    for wt in cache["worktrees"]:
        if wt["branch"] == f"refs/heads/{name}":
            status = out(Path(wt["path"] or ""), "status", "--porcelain=v1", "-z", "--untracked-files=all")
            if status is None:
                return None, f"the worktree {wt['path']} cannot be read", set()
            rows += [("A" if xy in ("??", "A ") else xy.strip()[:1], names) for xy, names in _porcelain(status)]
        elif not merged and wt["branch"] is None and wt["head"] and is_ancestor(root, tip, wt["head"]):
            return None, f"the worktree {wt['path']} holds the story's commit on a detached HEAD", set()
    found: set[str] = set()
    added: set[str] = set()
    for st, names in rows:
        for p in names:
            if not p or p.startswith(skip):
                continue
            try:
                n = entries.normalise(p)
            except ValueError as e:
                return None, f"a changed path cannot be compared: {e}", set()
            found.add(n)
            if st == "A":
                added.add(n)
    return found, "", added


def measured_paths(root: Path, story, cache: dict | None = None) -> set[str] | None:
    """The story's changed paths (see `measure`), or None when they cannot be measured."""
    return measure(root, story, cache)[0]


def ignorecase(root: Path) -> bool:
    return out(root, "config", "--bool", "core.ignorecase") == "true"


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
