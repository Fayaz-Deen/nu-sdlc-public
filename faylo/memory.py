"""faylo memory: append-only event log, the deterministic substrate for
'audit trail' claims made by faylo-engineering-manager.md and
faylo-qa-reviewer.md, and the persistence layer session hooks read/write.

One JSON object per line at <state_root>/.ledger/events.jsonl. Never
rewritten in place -- append only, so a partially-written line from a
crashed process can't corrupt history before it (the reader skips any
line that fails to parse, rather than raising).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import artifacts

OUTCOMES = ("started", "ok", "fail", "deferred")


def _events_path(root: Path) -> Path:
    p = artifacts.state_root(root) / ".ledger" / "events.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def log_event(
    root: Path,
    stage: str,
    agent: str,
    artifact_id: str | None,
    outcome: str,
    note: str = "",
) -> dict[str, Any]:
    """Appends one event. outcome should be one of OUTCOMES."""
    if outcome not in OUTCOMES:
        raise SystemExit(f"outcome {outcome!r} not in {OUTCOMES}")
    event = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stage": stage,
        "agent": agent,
        "artifact_id": artifact_id or "",
        "outcome": outcome,
        "note": note,
    }
    with _events_path(root).open("a") as f:
        f.write(json.dumps(event, sort_keys=True) + "\n")
    return event


def read_events(
    root: Path,
    stage: str | None = None,
    agent: str | None = None,
    artifact_id: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    p = _events_path(root)
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    with p.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if stage and e.get("stage") != stage:
                continue
            if agent and e.get("agent") != agent:
                continue
            if artifact_id and e.get("artifact_id") != artifact_id:
                continue
            out.append(e)
    if limit:
        out = out[-limit:]
    return out


def cycle_time_by_stage(root: Path) -> dict[str, float]:
    """Seconds between the first 'started' and first terminal (ok/fail) event
    per (stage, artifact_id) pair, averaged per stage. Pairs that never
    reached a terminal outcome are excluded, not counted as zero.
    """
    events = read_events(root)
    starts: dict[tuple[str, str], float] = {}
    durations: dict[str, list[float]] = {}
    for e in events:
        key = (e["stage"], e["artifact_id"])
        ts = time.mktime(time.strptime(e["ts"], "%Y-%m-%dT%H:%M:%SZ"))
        if e["outcome"] == "started" and key not in starts:
            starts[key] = ts
        elif e["outcome"] in ("ok", "fail") and key in starts:
            durations.setdefault(e["stage"], []).append(ts - starts.pop(key))
    return {stage: sum(vals) / len(vals) for stage, vals in durations.items() if vals}


def rework_rate_by_stage(root: Path) -> dict[str, float]:
    """Fraction of terminal events for a stage that were 'fail', per stage."""
    events = read_events(root)
    totals: dict[str, int] = {}
    fails: dict[str, int] = {}
    for e in events:
        if e["outcome"] not in ("ok", "fail"):
            continue
        totals[e["stage"]] = totals.get(e["stage"], 0) + 1
        if e["outcome"] == "fail":
            fails[e["stage"]] = fails.get(e["stage"], 0) + 1
    return {s: fails.get(s, 0) / n for s, n in totals.items()}
