"""`nu-sdlc export`: epics and stories as CSV or JSON, for a tracker (Jira, Linear, a sheet) to import.

A read. One row per epic and per story, with the fields a tracker maps to its own. The tracker copy is
a copy: nu-sdlc stays the record, and nothing is read back from the tracker.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from . import artifacts

COLUMNS = ("id", "type", "title", "status", "tier", "epic", "points", "depends_on", "blast_radius", "traces",
           "acs_passed", "acs_total", "acceptance_criteria")


def rows(root: Path) -> list[dict[str, str]]:
    out = []
    for kind in ("epic", "story"):
        for a in artifacts.load_all(root, kind):
            f = a.fields
            out.append({
                "id": a.id, "type": kind, "title": a.title, "status": a.status, "tier": a.tier or "",
                "epic": f.get("Epic", ""), "points": f.get("Points", ""), "depends_on": f.get("Depends-On", ""),
                "blast_radius": f.get("Blast-Radius", ""), "traces": f.get("Traces", ""),
                "acs_passed": str(sum(1 for ac in a.acs if ac.passed)), "acs_total": str(len(a.acs)),
                "acceptance_criteria": "\n".join(f"AC{ac.n}: {ac.text}" for ac in a.acs),
            })
    return out


def render(root: Path, fmt: str) -> str:
    data = rows(root)
    if fmt == "json":
        return json.dumps(data, indent=2) + "\n"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in data:
        # a cell starting with = + - @ is a formula in a spreadsheet; a leading ' keeps it text
        w.writerow({k: ("'" + v if v[:1] in ("=", "+", "-", "@") else v) for k, v in r.items()})
    return buf.getvalue()
