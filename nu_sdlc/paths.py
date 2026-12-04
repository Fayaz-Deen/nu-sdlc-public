"""Path entries of a story, compared one way: what `Blast-Radius` declares and what git measures.

An entry is a file, a folder (`src/` or `src`: every path under it), or a glob (`src/*.py`,
fnmatch, so `*` also crosses `/`); `*` alone is every path. Entries are repo-relative: `normalise`
strips `./` and refuses an absolute path, a `..` segment and a control character.

`overlap` is for scheduling and is conservative: case is ignored, a glob overlaps any entry that
shares its text up to the first wildcard, and when unsure two lists overlap. `covers` is for the
Done check: a measured path is covered when it equals a file entry, lies under a folder entry or
matches a glob entry. `release_covers` is for `release_paths` and is narrower: a glob's `*` never
crosses `/`, so an exemption never reaches deeper than it says.
"""

from __future__ import annotations

import fnmatch
import posixpath
import re

EVERYTHING = "*"
_WILDCARD = re.compile(r"[*?\[]")
_DRIVE = re.compile(r"^[A-Za-z]:")


def normalise(entry: str) -> str:
    """The entry as the comparison reads it; ValueError says why it cannot be one."""
    e = entry.strip()
    if not e:
        raise ValueError("an empty entry")
    if any(ord(c) < 32 for c in e) or "\\" in e:
        raise ValueError(f"{entry!r} holds a backslash or a control character")
    if e.startswith("/") or _DRIVE.match(e):
        raise ValueError(f"{entry!r} is an absolute path; an entry is relative to the repo root")
    if ".." in e.split("/"):
        raise ValueError(f"{entry!r} holds `..`; an entry stays inside the repo")
    folder = e.endswith("/")
    n = posixpath.normpath(e)
    if n == ".":
        return EVERYTHING
    return n + "/" if folder else n


def too_wide(entry: str) -> bool:
    """An entry a story may not declare: the whole repository (`*`, `.`) or no literal first segment
    (`**`, `*/x`, `*.py`). An older story file that holds one is still read: it overlaps everything."""
    n = normalise(entry)
    return n == EVERYTHING or bool(_WILDCARD.search(n.split("/", 1)[0]))


def _literal(entry: str) -> str:
    m = _WILDCARD.search(entry)
    return entry[: m.start()] if m else entry


def covers(entry: str, path: str, fold: bool = False) -> bool:
    if fold:
        entry, path = entry.lower(), path.lower()
    if entry == EVERYTHING:
        return True
    if _WILDCARD.search(entry):
        return fnmatch.fnmatchcase(path, entry) or fnmatch.fnmatchcase(path, entry.rstrip("/") + "/*")
    base = entry.rstrip("/")
    return path == base or path.startswith(base + "/")


def overlap(a: list[str], b: list[str]) -> bool:
    for x in a:
        for y in b:
            x, y = x.lower(), y.lower()
            if EVERYTHING in (x, y):
                return True
            if _WILDCARD.search(x) or _WILDCARD.search(y):
                lx, ly = _literal(x), _literal(y)
                if lx.startswith(ly) or ly.startswith(lx):
                    return True
            elif covers(x, y) or covers(y, x):
                return True
    return False


def release_covers(entry: str, path: str) -> bool:
    """For `release_paths` only, narrower than `covers`: an entry ending in `/` is a folder (every path
    under it); any other entry is a glob matched against the whole path, in which `*`, `?` and `[..]`
    stay inside one segment. So `*.md` is a top-level markdown file and `CHANGELOG*` a top-level file."""
    if entry.endswith("/"):
        return path == entry[:-1] or path.startswith(entry)
    pattern, parts = entry.split("/"), path.split("/")
    return len(pattern) == len(parts) and all(fnmatch.fnmatchcase(p, e) for p, e in zip(parts, pattern))


def uncovered(declared: list[str], measured: set[str], fold: bool = False) -> list[str]:
    return sorted(p for p in measured if not any(covers(e, p, fold) for e in declared))


# ---------- a story's effective paths, for scheduling and the floor ----------

RUNNING = ("In Progress", "Verified")


def declared(story) -> list[str]:
    """The story's `Blast-Radius` field as written: the files, folders and globs it may change."""
    return [x.strip() for x in story.fields.get("Blast-Radius", "").replace(";", ",").split(",") if x.strip()]


def effective(root, story, cache: dict) -> tuple[list[str] | None, str]:
    """(entries, why alone): declared plus measured paths, or None and why the story runs alone: no
    Blast-Radius, paths that cannot be measured, or a declared or measured path matching
    `not_quick_paths` (shared interfaces, schema, infrastructure). Derived on every call."""
    from . import gitio
    from .artifacts import load_config
    from .floor import matching
    memo = cache.setdefault("radius", {})
    if story.id in memo:
        return memo[story.id]
    raw = declared(story)
    result: tuple[list[str] | None, str] = (None, f"{story.id} has no Blast-Radius")
    try:
        entries = [normalise(e) for e in raw]
    except ValueError as e:
        entries, result = [], (None, f"{story.id}: its Blast-Radius cannot be compared ({e})")
    if entries:
        found, why, _ = gitio.measure(root, story, cache)
        if found is None:
            result = (None, f"the paths of {story.id} cannot be measured: {why}")
        else:
            entries += sorted(found)
            if "not_quick" not in cache:
                cache["not_quick"] = load_config(root)["not_quick_paths"]
            shared = matching([e.rstrip("/") for e in entries], cache["not_quick"])
            result = (None, f"{story.id} changes a shared path ({shared[0]})") if shared else (entries, "")
    memo[story.id] = result
    return result


def late_overlaps(root, story, stories, cache: dict) -> list[str]:
    """The running stories whose branch started before this running story's and whose effective
    paths overlap it (an unmeasurable or undeclared side overlaps everything): this one waits."""
    from . import branch
    if "order" not in cache:
        cache["order"] = branch.started_first(root)
    order = cache["order"]
    if story.status not in RUNNING or story.id not in order:
        return []
    mine, _ = effective(root, story, cache)
    out = []
    for o in stories:
        if o.id == story.id or o.status not in RUNNING or order.get(o.id, order[story.id]) >= order[story.id]:
            continue
        theirs, _ = effective(root, o, cache)
        if mine is None or theirs is None or overlap(mine, theirs):
            out.append(o.id)
    return out


def unrebased_overlaps(root, story, stories, cache: dict) -> list[str]:
    """Done stories merged into the base branch whose branch tip this story's tip does not hold and
    whose paths overlap it: the story is rebased on the base branch first."""
    from . import branch, gitio, profile
    if "starts" not in cache:
        cache["starts"] = branch.recorded_starts(root)
    if "base" not in cache:
        cache["base"] = profile.effective(root)["base_branch"]
    starts, base = cache["starts"], cache["base"]
    mine_start = starts.get(story.id)
    my_tip = gitio.branch_tip(root, mine_start[0]) if mine_start else None
    if not my_tip or not base:
        return []
    mine, _ = effective(root, story, cache)
    out = []
    for o in stories:
        if o.status != "Done" or o.id not in starts:
            continue
        o_tip = gitio.branch_tip(root, starts[o.id][0])
        if not o_tip or gitio.is_ancestor(root, o_tip, my_tip) or not gitio.is_ancestor(root, o_tip, f"refs/heads/{base}"):
            continue
        theirs, _ = effective(root, o, cache)
        if mine is None or theirs is None or overlap(mine, theirs):
            out.append(o.id)
    return out
