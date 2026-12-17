#!/usr/bin/env python3
"""Level-5 evidence progress, one markdown row per criterion. A progress report, never a score.

Reads the readiness matrix and its contracts: the proposed ones
(docs/audit-100-readiness/level5-contracts.proposed.json, the default) or the active ones in readiness.json
(`--contracts active`). It reads the ledgers of every registered project, as `evidence_snapshot.build` does
(and prints that snapshot's sha256), or of one repo (`--repo`). Per criterion: opportunities the evaluator
counts (no repeat of one action, no refusal) and failures in the declared window, days covered against the
days required, and how many events the selectors match in the whole ledger (a selector check, not evidence).

The verdict is `insufficient evidence` until every threshold holds, and then only says the thresholds
hold: level 5 is awarded by scripts/readiness.py --evidence with an anchored snapshot, never here.

Usage: python3 scripts/evidence_report.py [--contracts proposed|active|FILE] [--repo PATH] [--end YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import evidence_snapshot as es  # noqa: E402

MATRIX = ROOT / "docs/platform/readiness.json"
PROPOSED = ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json"
SELECTORS = ("opportunity", "observation", "failure")


def load_contracts(which: str, matrix: dict) -> dict[str, dict]:
    if which == "active":
        return es.contracts(matrix)
    return json.loads((PROPOSED if which == "proposed" else Path(which)).read_text())["contracts"]


def events_of(repo: Path | None) -> tuple[list[dict], list[tuple[str, dict]]]:
    """(repos read, events): one repo, or every registered project."""
    if repo is not None:
        entries = {repo.name: {"path": str(repo), "ledger_id": es.projects._ledger_id(repo)}}
    else:
        entries = dict(sorted(es.projects._load().items()))
    recs, events = [], []
    for name, entry in entries.items():
        rec, evs = es._repo(name, entry, None)
        recs.append(rec)
        events += evs
    return recs, events


def _verdict(c: dict, got: dict, days: int) -> str:
    if not c.get("measurable", all(k in c for k in SELECTORS)):
        return "not measurable: " + c.get("gap", "no selectors").split(";")[0].split(". ")[0]
    base, failed = got["counted"], got["counts"]["failed"]
    short = []
    if days < c["min_period_days"]:
        short.append(f"window {days} of {c['min_period_days']} days")
    if base < max(1, c["min_opportunities"]):
        short.append(f"{base} of {c['min_opportunities']} opportunities")
    if base and failed / base > c["max_failure_rate"]:
        short.append(f"failure rate {failed}/{base} over {c['max_failure_rate']}")
    if short:
        return "insufficient evidence: " + "; ".join(short)
    return (f"thresholds met (contract {c.get('status')}); level 5 needs an active contract, an anchored "
            "snapshot and scripts/readiness.py --evidence")


def rows(matrix: dict, cmap: dict, events: list, end: str) -> list[str]:
    out = ["| Criterion | Class | Opportunities | Failures | Days covered / required | Min opportunities "
           "| Selector hits (all history) | Verdict |", "|---|---|---|---|---|---|---|---|"]
    for d in matrix["dimensions"]:
        for crit in d["criteria"]:
            cid, c = crit["id"], cmap.get(crit["id"])
            if c is None:
                out.append(f"| {cid} | - | - | - | - | - | - | insufficient evidence: no contract |")
                continue
            measurable = c.get("measurable", all(k in c for k in SELECTORS))
            got = es._classify(c, events, end) if measurable else {"counts": {"failed": 0}, "counted": 0}
            hits = es._classify({**c, "window_start": ""}, events, end)["counts"]["opportunities"] if measurable else "-"
            start = dt.date.fromisoformat(c["window_start"])
            days = max(0, (dt.date.fromisoformat(end) - start).days)
            verdict = _verdict(c, got, days).replace("|", "/")
            out.append(f"| {cid} | {c.get('class', '-')} | {got['counted']} | {got['counts']['failed']} "
                       f"| {days} / {c['min_period_days']} | {c['min_opportunities']} | {hits} | {verdict} |")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contracts", default="proposed", help="proposed (default), active, or a contracts file")
    ap.add_argument("--repo", help="read this repo's ledger instead of every registered project")
    ap.add_argument("--end", default=dt.date.today().isoformat(), help="last day of every window (YYYY-MM-DD)")
    a = ap.parse_args(argv)
    matrix = json.loads(MATRIX.read_text())
    cmap = load_contracts(a.contracts, matrix)
    repos, events = events_of(Path(a.repo).resolve() if a.repo else None)
    measurable = {cid: c for cid, c in cmap.items() if c.get("measurable", all(k in c for k in SELECTORS))}
    print(f"# Level-5 evidence report (end {a.end}, contracts: {a.contracts})\n")
    print("Not a score: level 5 is awarded only by scripts/readiness.py --evidence with an anchored snapshot.\n")
    for r in repos:
        print(f"- repo {r['name']}: {r.get('lines', 0)} ledger lines" + (f"; problems: {'; '.join(r['problems'])}"
                                                                         if r["problems"] else ""))
    if not repos:
        print("- no registered project")
    if not a.repo:
        print(f"- snapshot sha256 {es.build(measurable, a.end)['sha256']}")
    print(f"- {len(measurable)} of {len(cmap)} contracts measurable\n")
    print("\n".join(rows(matrix, cmap, events, a.end)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
