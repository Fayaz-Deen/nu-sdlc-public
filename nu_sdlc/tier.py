"""Blast-radius tiers: autonomous < async-review < hard-gate. Tier only tightens.

A ledger under nu-sdlc/.ledger/ remembers the tightest tier ever seen per story; a story whose
Tier: line is now looser is a violation. `record` writes the entry when a CLI call raises a tier
(`nu-sdlc tier`, the verify floor's test guard); a passing check records the tier of every story.
A story of an `Origin: quick` or `Origin: hotfix` epic is never autonomous.
"""

from __future__ import annotations

import json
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


def check(root: Path, *, write_ledger: bool = True) -> list[str]:
    cfg = load_config(root)
    ledger = load_ledger(root)
    origins = {e.id: e.fields.get("Origin") for e in load_all(root, "epic")}
    updates: dict[str, str] = {}
    errs: list[str] = []
    for s in load_all(root, "story"):
        t = s.tier or cfg["tier_default"]
        if t not in TIERS:
            errs.append(f"{s.id}: Tier {t!r} not in {TIERS}")
            continue
        rec = ledger.get(s.id)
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
