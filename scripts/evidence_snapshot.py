#!/usr/bin/env python3
"""Evidence snapshots for readiness level 5, built from ledgers and git, never typed by hand.

A criterion reaches level 5 only through its `evidence_contract` (docs/audit-100-readiness/evidence-model.md).
`build` reads every project in the machine-wide registry (a project cannot be left out to hide its
failures), takes each ledger up to a fixed line, and sorts every event the contract's `opportunity`
selector matches into observed, failed or excluded. A failure stays a failure even when an exclusion
names it, and an event that matches neither `observation` nor `failure` counts as failed. The snapshot
ends with a sha256 over its canonical form.

`verify` is the evaluator side. It recomputes the snapshot from the same sources, requires a matching
line in the anchor file outside every repository (`$NU_SDLC_EVIDENCE_ANCHORS`, default
~/.config/nu-sdlc/evidence-anchors.jsonl) that cites a human authorization of exactly that line
(`nu-sdlc readiness approve --anchor`, nu_sdlc/approvals.py; a line written to the file alone earns
nothing), and checks each contract against it and against fixed evaluator minimums no contract can
lower. It says why when it refuses; it never awards 5 by default.

Usage: python3 scripts/evidence_snapshot.py [--end YYYY-MM-DD] [--out snapshot.json]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nu_sdlc import approvals, memory, projects  # noqa: E402

SCHEMA = "nu-sdlc-evidence-snapshot/1"
ALLOWED_SOURCES = ("ledger",)        # shortcut: git-commit sources are not read yet; add a kind here with its reader
MAX_EVIDENCE_AGE_DAYS = 30           # level 5 is sustained operation now: a window that ended long ago earns nothing
# evaluator minimums a contract cannot go below (it may ask for more): one event is never sustained operation
MIN_OPPORTUNITIES = 30
MIN_PERIOD_DAYS = 30
MIN_SAMPLE_SIZE = 5
TODAY = dt.date.today                # a seam for tests
REQUIRED = ("observation", "opportunity", "failure", "max_failure_rate", "min_opportunities", "min_period_days",
            "source", "independent_validation", "exclusions", "declared", "window_start")


def canonical_hash(obj: dict) -> str:
    body = {k: v for k, v in obj.items() if k != "sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


anchors_path = approvals.anchors_path


def contracts(matrix: dict) -> dict[str, dict]:
    return {c["id"]: c["evidence_contract"] for d in matrix["dimensions"] for c in d["criteria"]
            if isinstance(c.get("evidence_contract"), dict)}


def _matches(sel: dict, event: dict) -> bool:
    """Every key must hold: a list means one of, a key ending in `_prefix` means the field starts with it
    (or, for a list, with one of them: D4's two failure states need it), and a key ending in `_token`
    means one whitespace-separated word of the field is exactly the value (or one of them), so a
    `name=value` field in the middle of a note can be selected (IG8: `reason=`, `class=`, `source=`,
    `pass_rate=`); a key ending in `_tokens` needs every listed word (IG3: `["floor=ok", "same=yes"]`).
    Whole words, never a substring or a pattern: `reason=fallback` does not match `reason=fallback-2`
    or `xreason=fallback`."""
    for k, v in sel.items():
        if k.endswith("_prefix"):
            if not str(event.get(k[:-7], "")).startswith(tuple(v) if isinstance(v, list) else v):
                return False
        elif k.endswith("_tokens"):                       # all of them, each a whole word
            if not set(v if isinstance(v, list) else [v]) <= set(str(event.get(k[:-7], "")).split()):
                return False
        elif k.endswith("_token"):
            if not set(str(event.get(k[:-6], "")).split()) & set(v if isinstance(v, list) else [v]):
                return False
        elif event.get(k) not in (v if isinstance(v, list) else [v]):
            return False
    return True


def _day(line: bytes) -> str:
    try:
        ev = json.loads(line)
    except ValueError:
        return ""                       # a torn line dates nothing
    return str(ev.get("ts", ""))[:10] if isinstance(ev, dict) else ""


def _repo(name: str, entry: dict, upto: int | None, end: str = "") -> tuple[dict, list[tuple[str, dict]]]:
    root = Path(entry.get("path", ""))
    lid = projects._ledger_id(root) if root.is_dir() else None
    rec = {"name": name, "ledger_id": entry.get("ledger_id"), "problems": []}
    if lid != entry.get("ledger_id"):
        rec["problems"].append("missing or replaced: its ledger id is not the registered one")
        return rec, []
    git = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=root, capture_output=True, text=True)
    rec["root_commit"] = git.stdout.split()[0] if git.returncode == 0 and git.stdout.split() else None
    p = memory._events_path(root)
    lines = [ln for ln in (p.read_bytes().split(b"\n") if p.exists() else []) if ln.strip()]
    # a cut may not leave out an event of the window: the failures it hides would be gone from the snapshot
    late = sum(1 for ln in (lines[upto:] if upto is not None else []) if _day(ln) <= end)
    lines = lines[:upto] if upto is not None else lines
    rec["lines"] = len(lines)
    rec["ledger_head"] = memory._line_hash(lines[-1] if lines else None)
    rec["problems"] += memory.chain_report(root)["problems"]
    if late:
        rec["problems"].append(f"the snapshot's cut leaves out {late} event(s) dated on or before its end {end}")
    events = []
    for ln in lines:
        try:
            ev = json.loads(ln)
        except ValueError:
            continue                    # a torn line is not an event; the chain report covers it
        if isinstance(ev, dict):
            events.append((f"{lid}:{memory._line_hash(ln)}", ev))
    return rec, events


# What a note says of who acted, when and under which free name: a repeat with another is the same action.
_FREE_FIELDS = ("by=", "claimant=", "holder=", "until=", "name=", "agent=", "env=", "invoker=", "started=")
_SUBJECT = ("commit=", "log=")       # the release or the session log an event is about: evidence once, not once a day
_WORK_ITEM = re.compile(r"(?:US|EP)-")


def _refusal(note: str) -> bool:
    """A control that refused: it held, and anyone can make it refuse again at no cost."""
    words = note.split()
    return "refused" in words or words[:1] in (["auth-refused"], ["auth-fail"])


def _units(oid: str, ev: dict) -> set[tuple]:
    """What an observation must be the first of to count. Opportunities are independent only per story or per
    release (level5-contracts.proposed.json, rules.independence): a verdict on a story or epic (the words
    before its first `name=value`) counts once, whatever commit it ran on. Any other event counts once a day
    by what its note says without the commit, and once ever when it names a commit (one release) or a log."""
    ledger, stage, aid, words = oid.rsplit(":", 1)[0], ev.get("stage"), ev.get("artifact_id") or "", str(ev.get("note", "")).split()
    if _WORK_ITEM.match(aid):
        head = itertools.takewhile(lambda w: "=" not in w, words)
        return {(ledger, stage, aid, " ".join(head), ev.get("outcome"))}
    said = [w for w in words if not w.startswith(_FREE_FIELDS)]
    bare = [w for w in said if not w.startswith("commit=")]
    units = {(ledger, stage, aid, " ".join(bare), str(ev.get("ts", ""))[:10])}
    return units if not any(w.startswith(_SUBJECT) for w in said) else units | {(ledger, stage, aid, " ".join(said), "ever")}


def _classify(contract: dict, events: list[tuple[str, dict]], end: str) -> dict:
    start = contract.get("window_start", "")
    ex = contract.get("exclusions")
    excluded = {x.get("id"): x.get("reason") for x in (ex.get("items", []) if isinstance(ex, dict) else [])}
    opps, counts = [], {"opportunities": 0, "observed": 0, "failed": 0, "excluded": 0}
    seen: set[tuple] = set()
    independent = 0
    for oid, ev in events:
        day = str(ev.get("ts", ""))[:10]
        if not (start <= day <= end) or not _matches(contract.get("opportunity", {}), ev):
            continue
        row = {"id": oid, "ts": ev.get("ts")}
        if _matches(contract.get("failure", {}), ev) or (oid not in excluded
                                                          and not _matches(contract.get("observation", {}), ev)):
            row["result"] = "failed"
            if oid in excluded:
                row["exclusion_refused"] = excluded[oid]     # failures are counted, never dropped
        elif oid in excluded:
            row.update(result="excluded", reason=excluded[oid])
        else:
            row["result"] = "observed"
            if _refusal(str(ev.get("note", ""))):
                row["uncounted"] = "refusal"
            elif (units := _units(oid, ev)) & seen:
                row["uncounted"] = "repeat"
            else:
                seen |= units
                independent += 1
        counts["opportunities"] += 1
        counts[row["result"]] += 1
        opps.append(row)
    return {"source": contract.get("source"), "window": {"start": start, "end": end},
            "contract_sha256": hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest(),
            "opportunities": opps, "counts": counts, "counted": counts["failed"] + independent}


def build(contract_map: dict[str, dict], end: str, upto: dict[str, int] | None = None) -> dict:
    """The snapshot of every registered project, each ledger cut at `upto[ledger_id]` lines (all when absent)."""
    repos, events = [], []
    for name, entry in sorted(projects._load().items()):
        rec, evs = _repo(name, entry, (upto or {}).get(entry.get("ledger_id")), end)
        repos.append(rec)
        events += evs
    crit = {cid: _classify(c, events, end) for cid, c in sorted(contract_map.items())}
    snap = {"schema": SCHEMA, "end": end, "repos": repos, "criteria": crit}
    return {**snap, "sha256": canonical_hash(snap)}


def _anchor(snap: dict) -> tuple[dict | None, str]:
    p = anchors_path().expanduser().resolve()
    inside = [r for r in [ROOT, *(Path(e.get("path", "")) for e in projects._load().values())]
              if r.is_dir() and p.is_relative_to(r.resolve())]
    if inside:
        return None, f"the anchor file {p} is inside a repository; it must live outside every one"
    heads = {r["ledger_id"]: r.get("ledger_head") for r in snap["repos"]}
    refused = ""
    for line in (p.read_text(encoding="utf-8").splitlines() if p.is_file() else []):
        try:
            a = json.loads(line)
        except ValueError:
            continue
        if isinstance(a, dict) and a.get("snapshot_sha256") == snap["sha256"] and a.get("ledger_heads") == heads:
            if not (refused := approvals.evidence_problem(ROOT, a)):
                return a, ""
    return None, (f"the anchor in {p} for this snapshot is not approved: {refused}" if refused
                  else f"no anchor in {p} names this snapshot and its ledger heads")


def _check(cid: str, c: dict, got: dict | None, anchor: dict, ids: dict[str, set]) -> str:
    """'' when the contract is met, else why not."""
    if c.get("status") != "active":
        return f"contract is {c.get('status') or 'without a status'}, not active"
    if (gap := [k for k in REQUIRED if k not in c]):
        return "contract lacks " + ", ".join(gap)
    if c["source"] not in ALLOWED_SOURCES or got is None or got["source"] != c["source"]:
        return f"source {c['source']!r} is not an allowed kind {ALLOWED_SOURCES} for this criterion"
    if not isinstance(c["exclusions"], dict) or any(not x.get("reason") for x in c["exclusions"].get("items", [])):
        return "an exclusion is listed without a reason"
    if not str(c["declared"]) <= str(c["window_start"]):
        return "the window and exclusions were not declared before the window began"
    end = dt.date.fromisoformat(got["window"]["end"])
    if end > TODAY():
        return f"the window ends {end}, after today: a window cannot be stretched into the future"
    days = (end - dt.date.fromisoformat(c["window_start"])).days
    if days < (need := max(MIN_PERIOD_DAYS, c["min_period_days"])):
        return f"window of {days} days is shorter than {need}"
    age = (TODAY() - end).days
    if age > (most := min(MAX_EVIDENCE_AGE_DAYS, c.get("max_evidence_age_days", MAX_EVIDENCE_AGE_DAYS))):
        return f"stale: the window ended {age} days ago (at most {most})"
    # every failure, and each independent observation once: repeats and refusals neither fill the sample nor
    # dilute the failure rate
    n, base = got["counts"], got["counted"]
    if base < (need := max(MIN_OPPORTUNITIES, c["min_opportunities"])):
        return f"{base} opportunities, fewer than {need}"
    if n["failed"] / base > c["max_failure_rate"]:
        return f"{n['failed']} failures of {base} exceed the rate {c['max_failure_rate']}"
    for other, theirs in ids.items():
        if other != cid and other not in c.get("shares_evidence_with", []) and ids[cid] & theirs:
            return f"observations reused from {other}, which the contract does not allow"
    iv, val = c["independent_validation"], (anchor.get("validation") or {}).get(cid) or {}
    sampled = set(val.get("sampled", [])) & {o["id"] for o in got["opportunities"] if "uncounted" not in o}
    need = max(MIN_SAMPLE_SIZE, iv.get("sample_size", 1))
    if val.get("reviewer_role") != iv.get("reviewer_role") or len(sampled) < need:
        return f"no independent validation of {need} sampled items by a {iv.get('reviewer_role')}"
    if val.get("disagreements"):
        return "the independent validation disagrees on " + ", ".join(val["disagreements"][:3])
    return ""


def verify(matrix: dict, snap: dict | None) -> dict[str, str]:
    """criterion id -> '' (level 5 earned) or the reason it is not; only criteria with a contract appear.
    A snapshot or contract of the wrong shape refuses every contract; it never stops the score."""
    try:
        return _verify(matrix, snap)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return {cid: f"insufficient evidence: malformed snapshot or contract ({type(e).__name__}: {e})"
                for cid in contracts(matrix)}


def _verify(matrix: dict, snap: dict | None) -> dict[str, str]:
    cmap = contracts(matrix)
    out = {cid: (f"not applicable: {c['not_applicable']['reason']}" if (c.get("not_applicable") or {}).get("approved_by")
                 else "insufficient evidence: no snapshot" if c.get("status") == "active"
                 else f"insufficient evidence: contract is {c.get('status') or 'without a status'}, not active")
           for cid, c in cmap.items()}
    if not snap or not cmap:
        return out
    why = ""
    if snap.get("sha256") != canonical_hash(snap):
        why = "the snapshot's sha256 does not match its content (tampered)"
    elif build(cmap, snap["end"], {r["ledger_id"]: r.get("lines", 0) for r in snap["repos"]})["sha256"] != snap["sha256"]:
        why = "the snapshot does not match its sources recomputed now (another repo, ledger head or contract)"
    elif (bad := [f"{r['name']}: {p}" for r in snap["repos"] for p in r["problems"]]):
        why = "a registered project does not hold up: " + "; ".join(bad[:3])
    anchor, no_anchor = _anchor(snap) if not why else (None, "")
    why = why or no_anchor
    ids = {cid: {o["id"] for o in g["opportunities"]} for cid, g in snap["criteria"].items()}
    for cid, c in cmap.items():
        if out[cid].startswith("not applicable"):
            continue
        reason = why or _check(cid, c, snap["criteria"].get(cid), anchor or {}, ids)
        out[cid] = reason and f"insufficient evidence: {reason}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", default=(dt.date.today() - dt.timedelta(days=1)).isoformat(),
                    help="last day of every window (YYYY-MM-DD; default yesterday: a day still running is not over)")
    ap.add_argument("--out", help="write the snapshot here (default: stdout)")
    a = ap.parse_args()
    snap = build(contracts(json.loads((ROOT / "docs/platform/readiness.json").read_text())), a.end)
    text = json.dumps(snap, indent=1, sort_keys=True) + "\n"
    Path(a.out).write_text(text) if a.out else sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
