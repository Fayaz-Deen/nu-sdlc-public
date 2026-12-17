"""Blast-radius tiers: autonomous < async-review < hard-gate. Tier only tightens.

A ledger under nu-sdlc/.ledger/ remembers the tightest tier ever seen per story; a story whose
Tier: line is now looser is a violation. `record` writes the entry when a CLI call raises a tier
(`nu-sdlc tier`, the verify floor's test guard); a passing check records the tier of every story.
That file sits outside the hash chain, so `check` also takes the tightest tier the chained ledger holds
for the story (its creation and every raise): deleting or editing tier-ledger.json does not lower it. A
story created before creations were recorded has only its raises there.
A story of an `Origin: quick` or `Origin: hotfix` epic is never autonomous.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import locks
from .artifacts import SHORT_PATH_ORIGINS, TIERS, load_all, load_config, state_root

ORDER = {t: i for i, t in enumerate(TIERS)}


def _ledger_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "tier-ledger.json"


def load_ledger(root: Path) -> dict[str, str]:
    p = _ledger_path(root)
    return json.loads(p.read_text()) if p.exists() else {}


def _tighten(root: Path, updates: dict[str, str]) -> None:
    """Merges `updates` into the ledger, keeping the tighter tier of each story. Read and write under
    one lock, so a check that read the ledger earlier never writes a looser tier over a raise."""
    with locks.locked(root, "tier-ledger"):
        ledger = load_ledger(root)
        merged = {**ledger, **{k: v for k, v in updates.items() if ORDER.get(v, -1) > ORDER.get(ledger.get(k), -1)}}
        if merged == ledger:
            return
        p = _ledger_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n")
        tmp.replace(p)


def record(root: Path, story_id: str, tier: str) -> None:
    """The story's tier was raised to `tier`: remember it now, not at the next passing gate."""
    _tighten(root, {story_id: tier})


def _chained_tiers(root: Path) -> dict[str, str]:
    """Story id -> the tightest tier the hash-chained events record (`gate.record_created`, the floor's
    raises, `nu-sdlc tier`). tier-ledger.json sits outside the chain, so a script could delete or edit it; the
    events cannot be cut without breaking the chain. A forged raise only tightens."""
    from . import memory
    out: dict[str, str] = {}
    for e in memory.read_events(root):
        m = _TIER_NOTE.match(e.get("note") or "")
        if m and e.get("artifact_id") and ORDER[m[1]] > ORDER.get(out.get(e["artifact_id"]), -1):
            out[e["artifact_id"]] = m[1]
    return out


_TIER_NOTE = re.compile(r"^(?:created )?tier=(" + "|".join(map(re.escape, TIERS)) + r")(?::| radius=|$)")


def check(root: Path, *, write_ledger: bool = True) -> list[str]:
    cfg = load_config(root)
    ledger = load_ledger(root)
    chained = _chained_tiers(root)
    origins = {e.id: e.fields.get("Origin") for e in load_all(root, "epic")}
    updates: dict[str, str] = {}
    errs: list[str] = []
    for s in load_all(root, "story"):
        t = s.tier or cfg["tier_default"]
        if t not in TIERS:
            errs.append(f"{s.id}: Tier {t!r} not in {TIERS}")
            continue
        rec = ledger.get(s.id)
        if chained.get(s.id) and ORDER[chained[s.id]] > ORDER.get(rec, -1):
            rec = chained[s.id]
        if rec and ORDER[t] < ORDER.get(rec, -1):
            errs.append(f"{s.id}: Tier loosened from {rec} to {t} - tier may only tighten")
            continue
        origin = origins.get(s.fields.get("Epic"))
        if origin in SHORT_PATH_ORIGINS and t == "autonomous":
            errs.append(f"{s.id}: a story of a {origin} epic is never autonomous - no threat model stands behind it")
            continue
        if rec != t:
            updates[s.id] = t
    if not errs and write_ledger and updates:
        _tighten(root, updates)
    return errs
