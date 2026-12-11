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
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import locks
from .artifacts import load_config, state_root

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
            raise SystemExit(f"{story_id} is claimed by {holder}, not {claimant}; only the claimant frees it")
        _write(_path(root), {k: v for k, v in held.items() if k != story_id})
        return True


def heartbeat(root: Path, story_id: str, claimant: str, now: float | None = None) -> str | None:
    """A worker's write about a story it claimed: renews its lease, or says why it may not write. A
    worker whose lease expired or was taken over is fenced off, so its late writes do not mix with the
    work of the claimant that holds the story now."""
    now = time.time() if now is None else now
    with locked(root):
        lease = active(root, now).get(story_id)
        if lease is None:
            return f"{claimant} holds no live claim on {story_id} (it expired or was released); run `nu-sdlc next --parallel` again"
        if lease.get("claimant") != claimant:
            return f"{story_id} is claimed by {lease.get('claimant')}, not {claimant}; this worker stops writing about it"
        add(root, [story_id], claimant, now)
    return None


# ---------- merge lock ----------

def _merge_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "merge-lock.json"


def _merge_try(root: Path, by: str, now: float | None = None) -> tuple[bool, Lease]:
    """(taken, lease): the new lease, or the live lease of the other holder."""
    now = time.time() if now is None else now
    with locks.locked(root, "merge"):
        held = _read(_merge_path(root))
        if _live(held, now) and held.get("by") != by:
            return False, held
        lease = {"by": by, "acquired": _ts(now), "expires": _ts(now + MERGE_LOCK_TTL_MINUTES * 60)}
        _write(_merge_path(root), lease)
        return True, lease


def merge_lock_acquire(root: Path, by: str, now: float | None = None) -> Lease:
    """Takes the merge lock for `by`, or renews it. Refuses while another holder's lease is live."""
    if not by.strip():
        raise SystemExit("merge-lock needs a name in --by")
    ok, lease = _merge_try(root, by, now)
    if not ok:
        raise SystemExit(f"merge lock held by {lease['by']} until {lease['expires']} -- wait for that merge to end")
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
        return True


@contextlib.contextmanager
def merge_lock(root: Path, by: str, wait_sec: float = 600.0) -> Iterator[Lease]:
    """Serialises local merges inside one process: waits up to `wait_sec` for the lease, frees it on exit."""
    deadline = time.monotonic() + wait_sec
    while True:
        ok, lease = _merge_try(root, by)
        if ok:
            break
        if time.monotonic() >= deadline:
            raise SystemExit(f"merge lock still held by {lease['by']} after {wait_sec:g}s")
        time.sleep(0.1)
    try:
        yield lease
    finally:
        merge_lock_release(root, by)
