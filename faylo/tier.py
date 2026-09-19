"""Blast-radius tiers: autonomous < async-review < hard-gate. Tier only tightens.

A ledger under faylo-sdlc/.ledger/ remembers the tightest tier ever seen per story; a story whose
Tier: line is now looser is a violation. The ledger is written only on a passing run.
"""

from __future__ import annotations

import json
from pathlib import Path

from .artifacts import TIERS, load_all, load_config, state_root

ORDER = {t: i for i, t in enumerate(TIERS)}


def _ledger_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "tier-ledger.json"


def load_ledger(root: Path) -> dict[str, str]:
    p = _ledger_path(root)
    return json.loads(p.read_text()) if p.exists() else {}


def check(root: Path, *, write_ledger: bool = True) -> list[str]:
    cfg = load_config(root)
    ledger = load_ledger(root)
    updates: dict[str, str] = {}
    errs: list[str] = []
    for s in load_all(root, "story"):
        t = s.tier or cfg["tier_default"]
        if t not in TIERS:
            errs.append(f"{s.id}: Tier {t!r} not in {TIERS}")
            continue
        rec = ledger.get(s.id)
        if rec and ORDER[t] < ORDER[rec]:
            errs.append(f"{s.id}: Tier loosened from {rec} to {t} - tier may only tighten")
            continue
        if rec != t:
            updates[s.id] = t
    if not errs and write_ledger and updates:
        ledger.update(updates)
        p = _ledger_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n")
        tmp.replace(p)
    return errs
