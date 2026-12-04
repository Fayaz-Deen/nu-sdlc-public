"""nu-sdlc memory: append-only event log, the deterministic substrate for
'audit trail' claims made by nu-engineering-manager.md and
nu-qa-reviewer.md, and the persistence layer session hooks read/write.

One JSON object per line at <state_root>/.ledger/events.jsonl. Never
rewritten in place -- append only, so a partially-written line from a
crashed process can't corrupt history before it. The reader skips any
line that isn't a well-formed event (bad JSON, or missing required keys)
rather than raising, so one bad line never takes down `nu-sdlc history`.

Timestamps are UTC (RFC 3339, second precision). Durations are computed
with calendar.timegm, never time.mktime, so a DST boundary between two
events does not shift the result.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

from . import artifacts, locks

# `info` records a fact (a floor result, a branch, a pull request) without moving the stage:
# the loop ignores it when it works out where a story resumes, and `route` does not count it.
OUTCOMES = ("started", "ok", "fail", "deferred", "info")
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
_REQUIRED = ("ts", "stage", "agent", "outcome")
_TERMINAL = ("ok", "fail")

Event = dict[str, Any]


def _events_path(root: Path) -> Path:
    return artifacts.state_root(root) / ".ledger" / "events.jsonl"


def log_event(
    root: Path,
    stage: str,
    agent: str,
    artifact_id: str | None,
    outcome: str,
    note: str = "",
    seal: Callable[[str, str], str] | None = None,
) -> Event:
    """Appends one event. Refuses if `nu-sdlc init` has not created the state
    root: logging is never allowed to create delivery state on its own.

    `seal(ts, prefix)` builds the note from the event's time and the sha256 of the ledger file
    before this event, read under the same lock as the append (human.authorize uses it)."""
    if outcome not in OUTCOMES:
        raise SystemExit(f"outcome {outcome!r} not in {OUTCOMES}")
    if not (artifacts.state_root(root) / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {Path(root).resolve()} -- run `nu-sdlc init` first")
    event: Event = {
        "ts": time.strftime(_TS_FMT, time.gmtime()),
        "stage": stage,
        "agent": agent,
        "artifact_id": artifact_id or "",
        "outcome": outcome,
        "note": note or "",
    }
    p = _events_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    # the fresh-line check and the append are one step: two writers must not interleave
    with locks.locked(root, "events"), p.open("a+b") as f:
        # A crashed writer can leave a partial last line with no newline; gluing
        # this event onto it would lose both. Start on a fresh line.
        f.seek(0, 2)
        if f.tell() > 0:
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")
        if seal is not None:
            f.seek(0)
            event["note"] = seal(event["ts"], hashlib.sha256(f.read()).hexdigest())
        f.write((json.dumps(event, sort_keys=True) + "\n").encode("utf-8"))
    return event


def _well_formed(obj: Any) -> Event | None:
    if not isinstance(obj, dict):
        return None
    if any(not isinstance(obj.get(k), str) for k in _REQUIRED):
        return None
    if obj["outcome"] not in OUTCOMES:
        return None
    try:
        time.strptime(obj["ts"], _TS_FMT)
    except ValueError:
        return None
    obj.setdefault("artifact_id", "")
    obj.setdefault("note", "")
    return obj


def read_events(
    root: Path,
    stage: str | None = None,
    agent: str | None = None,
    artifact_id: str | None = None,
    limit: int | None = None,
) -> list[Event]:
    p = _events_path(root)
    if not p.exists():
        return []
    out: list[Event] = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = _well_formed(json.loads(line))
            except json.JSONDecodeError:
                continue
            if e is None:
                continue
            if stage and e["stage"] != stage:
                continue
            if agent and e["agent"] != agent:
                continue
            if artifact_id and e["artifact_id"] != artifact_id:
                continue
            out.append(e)
    if limit:
        out = out[-limit:]
    return out


def _epoch(ts: str) -> float:
    return float(calendar.timegm(time.strptime(ts, _TS_FMT)))


def cycle_time_by_stage(root: Path, events: list[Event] | None = None) -> dict[str, float]:
    """Mean seconds from the first 'started' to the first terminal (ok/fail)
    event per (stage, artifact_id) pair. Pairs that never reached a terminal
    outcome are excluded, not counted as zero. Pass `events` to reuse one
    read across several summaries."""
    if events is None:
        events = read_events(root)
    starts: dict[tuple[str, str], float] = {}
    durations: dict[str, list[float]] = {}
    for e in events:
        key = (e["stage"], e["artifact_id"])
        if e["outcome"] == "started":
            starts.setdefault(key, _epoch(e["ts"]))
        elif e["outcome"] in _TERMINAL and key in starts:
            durations.setdefault(e["stage"], []).append(_epoch(e["ts"]) - starts.pop(key))
    return {s: sum(v) / len(v) for s, v in durations.items() if v}


def rework_rate_by_stage(root: Path, events: list[Event] | None = None) -> dict[str, float]:
    """Fraction of terminal events per stage whose outcome was 'fail'."""
    if events is None:
        events = read_events(root)
    totals: dict[str, int] = {}
    fails: dict[str, int] = {}
    for e in events:
        if e["outcome"] not in _TERMINAL:
            continue
        totals[e["stage"]] = totals.get(e["stage"], 0) + 1
        if e["outcome"] == "fail":
            fails[e["stage"]] = fails.get(e["stage"], 0) + 1
    return {s: fails.get(s, 0) / n for s, n in totals.items()}


def summary(root: Path) -> dict[str, Any]:
    """One read, both metrics."""
    events = read_events(root)
    return {
        "events": len(events),
        "cycle_time_seconds_by_stage": cycle_time_by_stage(root, events),
        "rework_rate_by_stage": rework_rate_by_stage(root, events),
    }
