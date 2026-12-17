#!/usr/bin/env python3
"""The 100-point readiness score, computed from tests that run now, never typed by hand.

Reads docs/platform/readiness.json (versioned). Each criterion has a state the matrix author sets
(`implemented`, `partial`, `designed`, `missing` or `na` with an approved reason) and the pytest node
ids that show it (`tests`) and that attack it (`adversarial`). This script runs every named test once
and gives each criterion a maturity level:

    0  missing                       1  designed, not built
    2  built, no named test passes   3  every named test passes
    4  level 3, and adversarial tests are named and pass
    5  level 4, and the criterion's active `evidence_contract` is met by an evidence snapshot the
       evaluator recomputes from ledgers and git and finds anchored outside the repository
       (scripts/evidence_snapshot.py; docs/audit-100-readiness/evidence-model.md)

`partial` caps a criterion at 2. A named test that does not exist or fails gives at most 2: an
unknown is never full credit. A dimension's points are 10 x the mean level / 5. `na` criteria are
left out of the mean only when they carry `na_reason` and `na_approved_by`; otherwise they count 0.

Hard blockers: each names tests. If any blocker test fails or is missing, 100/100 is denied whatever
the sum. The score cannot reach 100 without level 5 everywhere, which needs verified evidence.

Version 1 is kept reproducible: its formula, rounding and printed lines are unchanged for every input,
with one exception. Up to matrix 1.3.0 level 5 was given when a criterion's `sustained` field was
non-empty, so typed text would earn it. That was a scorer hole, now closed: `sustained` is ignored.
No criterion ever carried the field, so no historical score changes.

Version 2 (scripts/readiness_v2.py) is printed after it: a whole-number score with equal criterion
weights, per-dimension distributions, and a non-compensable qualification per scope.

Usage: python3 scripts/readiness.py [--json out.json] [--evidence snapshot.json] [--sensitivity]
(a python with pytest; exit 0 always, the score is the result)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_snapshot  # noqa: E402
import readiness_v2  # noqa: E402

MATRIX = ROOT / "docs" / "platform" / "readiness.json"
LEVEL_OF_STATE = {"missing": 0, "designed": 1, "partial": 2, "implemented": 2}


def _node_ids(matrix: dict) -> list[str]:
    ids: set[str] = set()
    for d in matrix["dimensions"]:
        for c in d["criteria"]:
            ids.update(c.get("tests", []))
            ids.update(c.get("adversarial", []))
    for b in matrix.get("hard_blockers", []):
        ids.update(b["tests"])
    return sorted(ids)


def run_tests(ids: list[str]) -> dict[str, str]:
    """node id -> passed | failed | missing. One pytest run; a node id pytest cannot find is missing."""
    if not ids:
        return {}
    # pytest stops the whole run on one node id it cannot find, so collect first and run only real ones
    files = sorted({i.split("::")[0] for i in ids if (ROOT / i.split("::")[0]).is_file()})
    listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *files],
                            cwd=ROOT, capture_output=True, text=True, env=_env()).stdout.splitlines() if files else []
    collected = {ln.split("[")[0] for ln in listed if "::" in ln}
    runnable = [i for i in ids if i in collected]
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "r.xml"
        if not runnable:
            return {i: "missing" for i in ids}
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *runnable],
                       cwd=ROOT, capture_output=True, text=True, env={**_env(), "CLAUDECODE": ""})
        got: dict[str, str] = {}
        if xml.exists():
            for case in ET.parse(xml).iter("testcase"):
                path = case.get("classname", "").replace(".", "/") + ".py"
                nid = f"{path}::{case.get('name')}"
                bad = case.find("failure") is not None or case.find("error") is not None
                skipped = case.find("skipped") is not None
                got[nid] = "failed" if bad else "missing" if skipped else "passed"
    out = {}
    for nid in ids:
        hits = [v for k, v in got.items() if k == nid or k.startswith(nid + "[")]   # parametrized ids
        out[nid] = "missing" if not hits else "failed" if "failed" in hits else "missing" if "missing" in hits else "passed"
    return out


def _env() -> dict[str, str]:
    import os
    env = dict(os.environ)
    # options and plugins from the environment would steer outcomes from outside the governance digest
    for k in ("NU_SDLC_ASSETS", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        env.pop(k, None)
    return env


def level(c: dict, results: dict[str, str], verified: frozenset[str] = frozenset()) -> tuple[int, str]:
    """`verified`: ids whose evidence contract evidence_snapshot.verify found met. Nothing else gives 5."""
    state = c.get("state")             # a missing state is malformed (readiness_v2.malformed) and counts 0
    if state == "na":
        return -1, "n/a"
    base = LEVEL_OF_STATE.get(state, 0)
    if base < 2:
        return base, state
    tests, adv = c.get("tests", []), c.get("adversarial", [])
    if not tests or any(results.get(t) != "passed" for t in tests):
        why = "no named test" if not tests else "a named test fails or is missing"
        return 2, why
    if state == "partial":
        return 2, "partial: capped at 2"
    if not adv:
        return 3, "tested"
    if any(results.get(t) != "passed" for t in adv):
        return 3, "an adversarial test fails or is missing"
    if c.get("id") not in verified:
        return 4, "adversarial tests pass; no sustained-operations evidence"
    return 5, "evidence contract met by an anchored snapshot"


def score(matrix: dict, results: dict[str, str], verified: frozenset[str] = frozenset()) -> dict:
    dims = []
    for d in matrix["dimensions"]:
        rows, levels = [], []
        for c in d["criteria"]:
            lv, why = level(c, results, verified)
            if lv == -1 and not (c.get("na_reason") and c.get("na_approved_by")):
                lv, why = 0, "n/a without an approved reason counts 0"
            rows.append({"id": c.get("id"), "level": lv, "why": why})
            if lv >= 0:
                levels.append(lv)
        mean = sum(levels) / len(levels) if levels else 0.0
        dims.append({"dimension": d["name"], "points": round(10 * mean / 5, 1), "mean_level": round(mean, 2),
                     "criteria": rows})
    blockers = []
    for b in matrix.get("hard_blockers", []):
        failing = [t for t in b["tests"] if results.get(t) != "passed"]
        blockers.append({"id": b["id"], "text": b["text"], "holds": not failing and bool(b["tests"]), "failing": failing})
    total = round(sum(d["points"] for d in dims), 1)
    denied = [b["id"] for b in blockers if not b["holds"]]
    return {"matrix_version": matrix["version"], "total": total, "out_of": 100,
            "hundred_denied_by": denied + ([] if total >= 100 else ["score below 100"]),
            "dimensions": dims, "hard_blockers": blockers,
            "tests": {"passed": sum(v == "passed" for v in results.values()),
                      "failed": sorted(k for k, v in results.items() if v == "failed"),
                      "missing": sorted(k for k, v in results.items() if v == "missing")}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="also write the result here")
    ap.add_argument("--evidence", help="an evidence snapshot (scripts/evidence_snapshot.py) for level 5")
    ap.add_argument("--sensitivity", action="store_true", help="print the v2 sensitivity analysis")
    a = ap.parse_args()
    matrix = json.loads(MATRIX.read_text())
    results = run_tests(_node_ids(matrix))
    l5 = evidence_snapshot.verify(matrix, json.loads(Path(a.evidence).read_text()) if a.evidence else None)
    out = score(matrix, results, frozenset(cid for cid, why in l5.items() if not why))
    # a human approves the digest with `nu-sdlc readiness approve`; a line in the anchor file approves nothing
    gov = readiness_v2.governance(matrix, evidence_snapshot.anchors_path(), ROOT)
    v2 = readiness_v2.model(matrix, out, results, l5, dt.date.today().isoformat(), gov, readiness_v2.deployment(ROOT))
    for d in out["dimensions"]:
        print(f"{d['points']:>5}  L{d['mean_level']:<5} {d['dimension']}")
    print(f"total {out['total']} / 100 (matrix v{out['matrix_version']})")
    for b in out["hard_blockers"]:
        print(f"  blocker {b['id']}: {'holds' if b['holds'] else 'FAILS ' + ', '.join(b['failing'])}")
    print(f"tests: {out['tests']['passed']} passed, {len(out['tests']['failed'])} failed, {len(out['tests']['missing'])} missing")
    for t in out["tests"]["failed"] + out["tests"]["missing"]:
        print(f"  not passing: {t}")
    print("\n".join(readiness_v2.report(v2, a.sensitivity)))
    if a.json:
        Path(a.json).write_text(json.dumps({**out, "v2": v2}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
