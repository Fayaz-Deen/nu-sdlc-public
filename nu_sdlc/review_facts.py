"""What the review checks read, once per call: the ledger, git, the review files, the seats. One
call shares one cache dict, so the ledger is read once and each git question asked once whatever the
number of stories (reviews.py judges; this module only reads)."""

from __future__ import annotations

import calendar
import hashlib
import re
import time
from pathlib import Path

from . import branch, gitio, memory, release
from .artifacts import Artifact, load_all, load_config

AGENT = "nu-sdlc"                  # reserved: `nu-sdlc log` refuses it, so only the CLI writes these records
REQUEST = re.compile(r"^review requested kind=(?P<kind>code|security) id=(?P<id>[0-9a-f]{16}) by=(?P<by>\S+) "
                     r"commit=(?P<commit>[0-9a-f]{40,64}|none) paths=(?P<paths>[0-9a-f]{40}|none|design)"
                     r"(?: patches=(?P<patches>none|[0-9a-f]{16}(?:,[0-9a-f]{16})*))?$")
FILE = re.compile(r"^review file (?P<id>RV-[0-9A-Z]{12}) sha256=(?P<sha>[0-9a-f]{64})$")
# a human's repair (reviews.restamp): the file's hash now, or the review withdrawn when its file is gone
RESTAMP = re.compile(r"^review (?:restamped (?P<id>RV-[0-9A-Z]{12}) sha256=(?P<sha>[0-9a-f]{64})"
                     r"|withdrawn (?P<wid>RV-[0-9A-Z]{12})) by=(?P<by>\S+) auth=(?P<nonce>[0-9a-f]{16})$")
_FLOOR = re.compile(r"^floor (ok|fail) commit=([0-9a-f]+)")


def _once(cache: dict, key: str, make):
    if key not in cache:
        cache[key] = make()
    return cache[key]


def _events(root: Path, cache: dict) -> list[dict]:
    return _once(cache, "events", lambda: memory.read_events(root))


def _mine(root: Path, cache: dict) -> list[dict]:
    """The reserved-name events: what the CLI wrote itself."""
    return _once(cache, "mine", lambda: [e for e in _events(root, cache) if e["agent"] == AGENT])


def _in_git(root: Path, cache: dict | None = None) -> bool:
    return _once({} if cache is None else cache, "git", lambda: gitio.head(root) is not None)


def _cfg(root: Path, cache: dict) -> dict:
    return _once(cache, "cfg", lambda: load_config(root))


def _usable(root: Path, cache: dict) -> list[str]:
    return _once(cache, "usable", lambda: release.release_paths(root)[0])


def _seat_table(root: Path, cache: dict) -> dict:
    return _once(cache, "seats", lambda: _seats()[0](root))


def _git(root: Path, cache: dict, *args: str) -> tuple[int, str]:
    """(return code, stdout) of a git question, asked once per call."""
    memo = cache.setdefault("gitmemo", {})
    if args not in memo:
        rc, out, _ = gitio.run(root, *args)
        memo[args] = (rc, out.rstrip("\n"))
    return memo[args]


def _ancestor(root: Path, cache: dict, a: str, b: str) -> bool:
    return _git(root, cache, "merge-base", "--is-ancestor", a, b)[0] == 0


def _resolve(root: Path, cache: dict, sha: str) -> str | None:
    rc, out = _git(root, cache, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
    return out if rc == 0 else None


def _found(root: Path, story: Artifact, cache: dict) -> set[str] | None:
    """The story's measured paths (gitio.measure keeps one measurement per story in the same cache)."""
    return gitio.measure(root, story, cache)[0]


def _heads(root: Path, cache: dict) -> dict[str, str]:
    """Every local branch and its tip, from one git call."""
    def make() -> dict[str, str]:
        rc, out = _git(root, cache, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")
        return {ref[len("refs/heads/"):]: sha for sha, ref in (ln.split(" ", 1) for ln in out.splitlines() if " " in ln)}
    return _once(cache, "heads", make)


def own_commits(root: Path, story: Artifact, tip: str | None, cache: dict) -> dict[str, dict] | None:
    """The story's own commits, from its fork point to `tip`, each with its parents, its committer
    time and the paths it changed (renames as two paths), from one `git log`; None when the fork
    point cannot be found (the story not started, a shallow clone)."""
    memo = cache.setdefault("own", {})
    if story.id in memo:
        return memo[story.id]
    known = cache.get("forks", {}).get(story.id)
    fork = known[1] if known and known[0] == tip else None
    start = _once(cache, "starts", lambda: branch.recorded_starts(root)).get(story.id)
    if fork is None and start and tip:
        from . import profile
        base = _once(cache, "base", lambda: profile.effective(root)["base_branch"])
        fork = gitio.fork_point(root, f"refs/heads/{base}", tip, start[1]) if base else None
    out = None
    if fork and tip:
        rc, log = _git(root, cache, "log", "--topo-order", "--no-renames", "--name-only", "--format=@@%H %ct %P",
                       f"{fork}..{tip}")
        if rc == 0:
            out = {}
            cur = None
            for ln in log.splitlines():
                if ln.startswith("@@"):
                    sha, ct, *parents = ln[2:].split()
                    cur = out[sha] = {"time": float(ct), "parents": parents, "paths": []}
                elif ln.strip() and cur is not None and not ln.strip().startswith(gitio.OWN_PATHS):
                    cur["paths"].append(ln.strip())            # the pipeline's own paths, as gitio.measure
            out = {"fork": fork, "commits": out}
    memo[story.id] = out
    return out


def reaches(own: dict[str, dict], descendant: str, ancestor: str) -> bool:
    """`ancestor` is `descendant` or lies behind it, walking parents inside the story's own commits."""
    seen, stack = set(), [descendant]
    while stack:
        c = stack.pop()
        if c == ancestor:
            return True
        if c in seen or c not in own:
            continue
        seen.add(c)
        stack.extend(own[c]["parents"])
    return False


def _all_reviews(root: Path, cache: dict) -> dict[str, Artifact]:
    return _once(cache, "reviews", lambda: {r.id: r for r in load_all(root, "review")})


def normalised_sha256(data: bytes) -> str:
    """The SHA-256 of a review file as text: line endings as `\n`, trailing spaces and tabs of each
    line and trailing blank lines left out, so a formatter's change of that kind is no change."""
    text = data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip(" \t") for ln in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _file_sha(r: Artifact, cache: dict) -> str | None:
    memo = cache.setdefault("filesha", {})
    if r.id not in memo:
        try:
            memo[r.id] = normalised_sha256(r.path.read_bytes())
        except OSError:
            memo[r.id] = None
    return memo[r.id]


def _files(root: Path, cache: dict) -> dict[str, dict]:
    """The latest file record of each review the CLI wrote: {id: {sha, subject, ts, withdrawn}}. A
    human's restamp or withdrawal counts only when the authorization it cites is in the ledger."""
    def make() -> dict[str, dict]:
        from . import human
        out: dict[str, dict] = {}
        for e in _mine(root, cache):
            if (m := FILE.match(e["note"])):
                out[m["id"]] = {"sha": m["sha"], "subject": e["artifact_id"], "ts": e["ts"], "withdrawn": False}
            elif (m := RESTAMP.match(e["note"])) and (rid := m["id"] or m["wid"]) in out:
                scope = f"{rid}@{m['sha'] or 'withdrawn'}"
                if human.cited_problem(root, m["nonce"], "review-restamp", scope) is None:
                    out[rid] = {**out[rid], "sha": m["sha"] or "", "withdrawn": m["sha"] is None}
        return out
    return _once(cache, "files", make)


def _epoch(ts: str) -> float | None:
    try:
        return calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return None


def subject_tip(root: Path, subj: Artifact, cache: dict | None = None) -> str | None:
    """A started story's branch tip; when that branch is gone (deleted after its merge), the commit
    the verify floor last passed on, else None. A story not started, or an epic: the base branch's
    tip, the commit the story will start from, or the checkout's."""
    cache = {} if cache is None else cache
    if subj.kind == "story" and (start := _once(cache, "starts", lambda: branch.recorded_starts(root)).get(subj.id)):
        tip = _heads(root, cache).get(start[0])
        if tip:
            return tip
        last = _floor_results(root, cache).get(subj.id)
        return last[1] if last and last[0] == "ok" else None
    return _once(cache, "base_tip", lambda: release.base_tip(root)[1] or gitio.head(root))


def _floor_results(root: Path, cache: dict) -> dict[str, tuple[str, str]]:
    """The last floor result of each story (floor.last_result, from the one ledger read)."""
    def make() -> dict[str, tuple[str, str]]:
        out: dict[str, tuple[str, str]] = {}
        for e in _mine(root, cache):
            if e["stage"] == "11-verification" and e["outcome"] == "info" and (m := _FLOOR.match(e["note"])):
                out[e["artifact_id"]] = (m.group(1), m.group(2))
        return out
    return _once(cache, "floors", make)


def requests(root: Path, aid: str, cache: dict | None = None) -> dict[str, dict]:
    """The requests the CLI logged for `aid`, by id, with the time of each. A look-alike logged under
    another name is not one."""
    cache = {} if cache is None else cache

    def make() -> dict[str, dict[str, dict]]:
        out: dict[str, dict[str, dict]] = {}
        for e in _mine(root, cache):
            if (m := REQUEST.match(e["note"])):
                out.setdefault(e["artifact_id"], {})[m["id"]] = {**m.groupdict(), "ts": e["ts"]}
        return out
    return _once(cache, "requests", make).get(aid, {})


def stage10_agents(root: Path, story_id: str, cache: dict | None = None) -> list[str]:
    cache = {} if cache is None else cache

    def make() -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for e in _events(root, cache):
            if e["stage"] == "10-implementation" and e["agent"] != AGENT:
                out.setdefault(e["artifact_id"], set()).add(e["agent"])
        return out
    return sorted(_once(cache, "stage10", make).get(story_id, set()))


def _seats() -> tuple:
    from .loop import load_seats, seat_key    # loop imports status, which imports this module
    return load_seats, seat_key


def authors(root: Path, story: Artifact | None, cache: dict | None = None) -> tuple[dict[str, list[str]], str | None]:
    """(seat -> its agents with Stage 10 work on record for the story, why unknown or None)."""
    if story is None or story.kind != "story":
        return {}, None
    cache = {} if cache is None else cache
    seat_key = _seats()[1]
    seats = _seat_table(root, cache)
    by_seat: dict[str, list[str]] = {}
    unknown = []
    for a in stage10_agents(root, story.id, cache):
        k = seat_key(seats, a)
        if k.startswith("name:"):
            unknown.append(a)
        else:
            by_seat.setdefault(k[len("seat:"):], []).append(a)
    if unknown:
        return by_seat, (f"Stage 10 work on {story.id} is on record by {', '.join(unknown)}, whom no seat in the "
                         "registry holds: the author's seat is unknown, and unknown is unsafe")
    if not by_seat:
        return by_seat, (f"no Stage 10 work on {story.id} is on record: the author's seat is unknown, and unknown is "
                         "unsafe - the agents that wrote the code log `nu-sdlc log 10-implementation <agent> "
                         f"{story.id} ok`")
    return by_seat, None


def patch_ids(root: Path, story: Artifact, tip: str | None, cache: dict) -> dict[str, str] | None:
    """{commit: the first 16 hex of its `git patch-id --stable`} for the story's own commits up to
    `tip`: the same change keeps its patch id through a rebase or a message-only amend. None when the
    story's own commits cannot be read."""
    memo = cache.setdefault("patchids", {})
    key = (story.id, tip)
    if key not in memo:
        own = own_commits(root, story, tip, cache)
        out = None
        if own is not None:
            out = {}
            if own["commits"]:
                # -U0: no context lines, so a base change next to the story's lines keeps the same patch id
                rc, log = _git(root, cache, "log", "-p", "-U0", "--no-renames", "--no-color", "--format=commit %H",
                               f"{own['fork']}..{tip}")
                if rc == 0:
                    prc, pids, _ = gitio.run(root, "patch-id", "--stable", input=log + "\n")
                    out = {c: p[:16] for p, c in (ln.split() for ln in pids.splitlines() if len(ln.split()) == 2)} \
                        if prc == 0 else None
                else:
                    out = None
        memo[key] = out
    return memo[key]
