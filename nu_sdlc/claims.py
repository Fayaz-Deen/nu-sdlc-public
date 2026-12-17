"""Leases for the parallel run: story claims and the merge lock.

`nu-sdlc next --parallel N` claims each story it returns in
<state_root>/.ledger/claims.json: story id -> claimant and expiry. A claimed
story is not handed out again by `next --parallel` to another claimant until the lease expires or
`nu-sdlc release-claim <US-id> --claimant <name>` runs. The lease is `claim_ttl_minutes` in
config.json, 2 hours by default, so a crashed worker frees its story on its own. Each
`nu-sdlc log` event on the story that does not end a stage (started, deferred, info) renews the lease
for a full TTL (the heartbeat), so a long stage keeps its claim while its run is alive.

The merge lock is a lease file too (.ledger/merge-lock.json), because the
integrator holds it across several CLI calls and an flock ends with the
process. Every read-modify-write of either file is done under a file lock.
"""

from __future__ import annotations

import calendar
import contextlib
import hashlib
import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import locks, memory
from .artifacts import load_all, load_config, state_root

DEFAULT_CLAIM_TTL_MINUTES = 120
MERGE_LOCK_TTL_MINUTES = 30
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"

Lease = dict[str, str]


def _ts(epoch: float) -> str:
    return time.strftime(_TS_FMT, time.gmtime(epoch))


def _live(lease: Any, now: float) -> bool:
    """A lease that cannot be read counts as expired: it must not hold a story for ever."""
    try:
        return calendar.timegm(time.strptime(lease["expires"], _TS_FMT)) > now
    except (KeyError, TypeError, ValueError):
        return False


def _read(p: Path) -> Any:
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise SystemExit(f"{p.name} is not valid JSON -- a human fixes or removes {p}")


def _write(p: Path, data: dict[str, Any]) -> None:
    """Atomic: a crash mid-write must not leave half a file."""
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


# ---------- evidence (E2): each claim decision, in the ledger, under the reserved name ----------
#   claim granted by=<claimant> until=<expiry>              a lease the claimant did not hold before
#   claim refused reason=<fenced|not-holder> by=<claimant> holder=<holder|none>
#                                                           a write or a release refused for want of the lease
#   claim conflict by=<claimant> holder=<other> until=<their expiry>
#                                                           a grant while the ledger shows another live grant
#   claim released by=<claimant|human> holder=<holder>      a lease freed by `release-claim`
# The conflict check reads the ledger, not the claims file: the ledger's own lock orders two grants, so the
# later of two double claims sees the earlier even if the claims lock failed. `nu-sdlc log` refuses the
# prefixes under any name. A claimant name that is not a plain word is written as its hash.
STAGE = "loop"
AGENT = "nu-sdlc"
GRANT_NOTE = "claim granted"
REFUSED_NOTE = "claim refused"
CONFLICT_NOTE = "claim conflict"
RELEASED_NOTE = "claim released"
_GRANT = re.compile(r"^claim granted by=(?P<by>\S+) until=(?P<until>\S+)$")
_WHO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")


def who(claimant: str | None) -> str:
    if claimant is None:
        return "human"
    return claimant if _WHO.fullmatch(claimant) else "h-" + hashlib.sha256(claimant.encode("utf-8")).hexdigest()[:12]


def record_grants(root: Path, leases: dict[str, Lease], claimant: str) -> list[str]:
    """After `add`: one `claim granted` per new lease, then the double-claim check. Returns the stories
    whose grant met another live grant in the ledger. Best effort: a write that fails changes no claim."""
    conflicts = []
    for sid, lease in leases.items():
        try:
            mine = memory.log_event(root, STAGE, AGENT, sid, "info",
                                    note=f"{GRANT_NOTE} by={who(claimant)} until={lease['expires']}")
            holder = None
            for e in memory.read_events(root, stage=STAGE, artifact_id=sid):
                if e.get("prev") == mine.get("prev") and e["note"] == mine["note"] and e["ts"] == mine["ts"]:
                    break                                   # only what came before this grant
                if e["agent"] != AGENT:
                    continue
                if (m := _GRANT.match(e["note"])):
                    holder = (m["by"], m["until"])
                elif e["note"].startswith(RELEASED_NOTE + " "):
                    holder = None
            if holder and holder[0] != who(claimant) and holder[1] > mine["ts"]:
                memory.log_event(root, STAGE, AGENT, sid, "info",
                                 note=f"{CONFLICT_NOTE} by={who(claimant)} holder={holder[0]} until={holder[1]}")
                conflicts.append(sid)
        except (Exception, SystemExit):
            continue
    return conflicts


def _refused(root: Path, story_id: str, reason: str, claimant: str | None, holder: str | None) -> None:
    """Bounded (memory.log_refusal): one refusal of a kind a minute, whatever the names, so a caller that
    retries under many claimant names cannot flood the ledger."""
    memory.log_refusal(root, STAGE, story_id,
                       f"{REFUSED_NOTE} reason={reason} by={who(claimant)} holder={who(holder) if holder else 'none'}",
                       key=f"{REFUSED_NOTE} reason={reason} ")


# ---------- evidence (E5): each `log --claimant` write, held to the lease, in the ledger ----------
#   fenced write allowed by=<claimant>                      the worker held the live lease; its event was written
#   fenced write refused by=<claimant> holder=<holder|none> a late write fenced off (IG2; bounded, best effort)
#   fenced write leaked by=<claimant> holder=<other|released|none>
#                                                           a write allowed while the ledger's last claim record on
#                                                           the story is another's grant, a release, or nothing
# Separate from E2's `claim refused reason=fenced` (the lease decision itself): these count the writes.
FENCE_OK_NOTE = "fenced write allowed"
FENCE_REFUSED_NOTE = "fenced write refused"
FENCE_LEAK_NOTE = "fenced write leaked"


def fence_refused(root: Path, story_id: str, claimant: str, problem: str) -> None:
    """A late write refused: on record (bounded, best effort), then the refusal stands."""
    holder = None
    with contextlib.suppress(Exception, SystemExit):           # an unreadable claims file still refuses
        lease = active(root).get(story_id)
        holder = lease.get("claimant") if isinstance(lease, dict) else None
    memory.refuse(root, STAGE, story_id,
                  f"{FENCE_REFUSED_NOTE} by={who(claimant)} holder={who(holder) if holder else 'none'}", problem)


def fence_allowed(root: Path, story_id: str, claimant: str) -> None:
    """After a `log --claimant` write the lease allowed: the write on record, held to the ledger's own claim
    records. The ledger's last grant or release on the story must be this claimant's grant; its expiry is not
    checked, since a heartbeat renews a lease without an event. Best effort: never undoes the write."""
    with contextlib.suppress(Exception, SystemExit):
        holder = "none"
        for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id):
            if (m := _GRANT.match(e["note"])):
                holder = m["by"]
            elif e["note"].startswith(RELEASED_NOTE + " "):
                holder = "released"
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"{FENCE_OK_NOTE} by={who(claimant)}")
        if holder != who(claimant):
            memory.log_event(root, STAGE, AGENT, story_id, "info",
                             note=f"{FENCE_LEAK_NOTE} by={who(claimant)} holder={holder}")


# ---------- story claims ----------

def _path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "claims.json"


def locked(root: Path) -> contextlib.AbstractContextManager[None]:
    """The claims file lock. `loop.next_stories` holds it from the read to the claim."""
    return locks.locked(root, "claims")


def active(root: Path, now: float | None = None) -> dict[str, Lease]:
    """The leases that have not expired, by story id. A read; takes no lock."""
    now = time.time() if now is None else now
    data = _read(_path(root))
    return {k: v for k, v in data.items() if _live(v, now)} if isinstance(data, dict) else {}


def add(root: Path, story_ids: list[str], claimant: str, now: float | None = None) -> dict[str, Lease]:
    """Claims the stories for `claimant` and drops expired leases. The caller holds `locked(root)`
    when it chose the stories from a read of the claims (as `loop.next_stories` does)."""
    now = time.time() if now is None else now
    ttl = _ttl_minutes(root)
    new = {i: {"claimant": claimant, "claimed": _ts(now), "expires": _ts(now + ttl * 60)} for i in story_ids}
    _write(_path(root), {**active(root), **new})
    return new


def _ttl_minutes(root: Path) -> int:
    raw = load_config(root).get("claim_ttl_minutes", DEFAULT_CLAIM_TTL_MINUTES)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:   # 0 or less would free the story at once
        raise SystemExit(f"claim_ttl_minutes in config.json must be a whole number of minutes, 1 or more; found {raw!r}")
    return raw


def expired(root: Path, now: float | None = None) -> dict[str, Any]:
    """The leases still in the file that have run out, by story id: the claims a dead run left.
    A read; `next --parallel` reads them under `locked(root)` before `add` drops them."""
    now = time.time() if now is None else now
    data = _read(_path(root))
    return {k: v for k, v in data.items() if not _live(v, now)} if isinstance(data, dict) else {}


def renew(root: Path, story_id: str, now: float | None = None) -> Lease | None:
    """The heartbeat: a live lease on the story gets a full TTL again from `now`, same claimant.
    None, and no write, when nobody holds a live claim on the story (an expired lease stays expired:
    a dead run's late event must not take the story back from whoever reclaimed it)."""
    now = time.time() if now is None else now
    with locked(root):
        held = active(root, now)
        if story_id not in held:
            return None
        lease = {**held[story_id], "expires": _ts(now + _ttl_minutes(root) * 60)}
        _write(_path(root), {**held, story_id: lease})
        return lease


def release(root: Path, story_id: str, claimant: str | None) -> bool:
    """Frees the story. True if a live lease was removed. Refuses a lease another claimant holds;
    `claimant=None` frees it whoever holds it (a human clearing the claim of a crashed worker)."""
    with locked(root):
        held = active(root)
        if story_id not in held:
            return False
        holder = held[story_id].get("claimant")
        if claimant is not None and holder != claimant:
            _refused(root, story_id, "not-holder", claimant, holder)
            raise SystemExit(f"{story_id} is claimed by {holder}, not {claimant}; only the claimant frees it")
        _write(_path(root), {k: v for k, v in held.items() if k != story_id})
    with contextlib.suppress(Exception, SystemExit):           # evidence: the conflict check reads it
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"{RELEASED_NOTE} by={who(claimant)} holder={who(holder)}")
    return True


def heartbeat(root: Path, story_id: str, claimant: str, now: float | None = None) -> str | None:
    """A worker's write about a story it claimed: renews its lease, or says why it may not write. A
    worker whose lease expired or was taken over is fenced off, so its late writes do not mix with the
    work of the claimant that holds the story now."""
    now = time.time() if now is None else now
    with locked(root):
        lease = active(root, now).get(story_id)
        if lease is None:
            _refused(root, story_id, "fenced", claimant, None)
            return f"{claimant} holds no live claim on {story_id} (it expired or was released); run `nu-sdlc next --parallel` again"
        if lease.get("claimant") != claimant:
            _refused(root, story_id, "fenced", claimant, lease.get("claimant"))
            return f"{story_id} is claimed by {lease.get('claimant')}, not {claimant}; this worker stops writing about it"
        add(root, [story_id], claimant, now)
    return None


# ---------- merge lock ----------

def _merge_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "merge-lock.json"


# ---------- evidence (E3): each merge lease taken, held to the ledger's own lease records ----------
#   merge lease held by=<by> until=<expiry>                 a merge lease taken (not a renewal by its holder)
#   merge lease overlap by=<by> holder=<other|unchecked> until=<their expiry|->
#                                                           taken while the ledger shows another holder's lease
#                                                           that no release ended and whose expiry had not passed
#                                                           (merges not serialised), or a check that raised
#   merge lease released by=<by>                            a lease freed; ends the holder in the ledger, not counted
# Separate from E2 and E5 (story claims, fenced writes): these name the merge lock only. Best effort: a
# failed write never changes the lease. `nu-sdlc log` refuses the prefixes under any name.
MERGE_HELD_NOTE = "merge lease held"
MERGE_OVERLAP_NOTE = "merge lease overlap"
MERGE_RELEASED_NOTE = "merge lease released"
_MERGE_HELD = re.compile(r"^merge lease held by=(?P<by>\S+) until=(?P<until>\S+)$")


def _merged_story(root: Path, by: str) -> str:
    """The story a merge lease is for: the id in its holder's name (`nu-integrator-<US-id>`), when it exists."""
    m = re.search(r"US-[0-9A-Z]{12}(?![0-9A-Z])", by)
    try:
        return m.group(0) if m and any(s.id == m.group(0) for s in load_all(root, "story")) else ""
    except (Exception, SystemExit):                             # an unreadable story must not cost the lease its record
        return ""


def record_merge_lease(root: Path, by: str, lease: Lease) -> None:
    """After a merge lease was taken: `merge lease held`, then the overlap check against the ledger's last
    merge lease record before it. A check that raises reads as an overlap (`holder=unchecked`)."""
    with contextlib.suppress(Exception, SystemExit):
        story = _merged_story(root, by)
        mine = memory.log_event(root, STAGE, AGENT, story, "info",
                                note=f"{MERGE_HELD_NOTE} by={who(by)} until={lease['expires']}")
        try:
            holder = None
            for e in memory.read_events(root, stage=STAGE, agent=AGENT):
                if e.get("prev") == mine.get("prev") and e["note"] == mine["note"] and e["ts"] == mine["ts"]:
                    break                                   # only what came before this lease
                if (m := _MERGE_HELD.match(e["note"])):
                    holder = (m["by"], m["until"])
                elif e["note"].startswith(MERGE_RELEASED_NOTE + " "):
                    holder = None
            overlap = holder if holder and holder[0] != who(by) and holder[1] > mine["ts"] else None
        except (Exception, SystemExit):
            overlap = ("unchecked", "-")
        if overlap:
            memory.log_event(root, STAGE, AGENT, None, "info",
                             note=f"{MERGE_OVERLAP_NOTE} by={who(by)} holder={overlap[0]} until={overlap[1]}")


def _record_merge_release(root: Path, by: str) -> None:
    with contextlib.suppress(Exception, SystemExit):
        memory.log_event(root, STAGE, AGENT, None, "info", note=f"{MERGE_RELEASED_NOTE} by={who(by)}")


def _merge_try(root: Path, by: str, now: float | None = None) -> tuple[bool, Lease, bool]:
    """(taken, lease, renewed): the new lease, or the live lease of the other holder; `renewed` when `by`
    already held a live lease."""
    now = time.time() if now is None else now
    with locks.locked(root, "merge"):
        held = _read(_merge_path(root))
        live = _live(held, now)
        if live and held.get("by") != by:
            return False, held, False
        lease = {"by": by, "acquired": _ts(now), "expires": _ts(now + MERGE_LOCK_TTL_MINUTES * 60)}
        _write(_merge_path(root), lease)
        return True, lease, live


def merge_lock_acquire(root: Path, by: str, now: float | None = None) -> Lease:
    """Takes the merge lock for `by`, or renews it. Refuses while another holder's lease is live."""
    if not by.strip():
        raise SystemExit("merge-lock needs a name in --by")
    ok, lease, renewed = _merge_try(root, by, now)
    if not ok:
        raise SystemExit(f"merge lock held by {lease['by']} until {lease['expires']} -- wait for that merge to end")
    if not renewed:
        record_merge_lease(root, by, lease)                  # E3
    return lease


def merge_lock_release(root: Path, by: str) -> bool:
    """True if `by` held the lock and it is now free. Refuses to release another holder's lock."""
    with locks.locked(root, "merge"):
        p = _merge_path(root)
        held = _read(p)
        if not _live(held, time.time()):
            return False
        if held.get("by") != by:
            raise SystemExit(f"merge lock is held by {held['by']}, not {by}")
        p.unlink()
    _record_merge_release(root, by)                          # E3
    return True


@contextlib.contextmanager
def merge_lock(root: Path, by: str, wait_sec: float = 600.0) -> Iterator[Lease]:
    """Serialises local merges inside one process: waits up to `wait_sec` for the lease, frees it on exit."""
    deadline = time.monotonic() + wait_sec
    while True:
        ok, lease, renewed = _merge_try(root, by)
        if ok:
            if not renewed:
                record_merge_lease(root, by, lease)          # E3
            break
        if time.monotonic() >= deadline:
            raise SystemExit(f"merge lock still held by {lease['by']} after {wait_sec:g}s")
        time.sleep(0.1)
    try:
        yield lease
    finally:
        merge_lock_release(root, by)
