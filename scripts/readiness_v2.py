"""Readiness v2: a qualification model reported beside the v1 score (docs/audit-100-readiness/scoring-model.md).

Score: 100 x (mean level of every scored criterion) / 5, each criterion one equal weight. v1 weighs each
dimension equally instead, so there a criterion's weight depends on how many criteria share its
dimension. The headline is a whole number: one decimal claims a precision that ordinal levels lack.

Qualification is separate and not compensable. A scope is QUALIFIED only when every hard blocker holds,
every critical criterion is at its minimum level and the lowest level in each critical dimension is at
its minimum (readiness.json `qualification`). A high score never makes up for a failed gate. A scope
with no criteria is "not assessed", never a score.

Three gates come from the evaluator, not the matrix (docs/audit-100-readiness/model-review-2026-12-11.md,
P5, P7, P8). P5: security-enforcement qualifies only where the deployment runs the agent under another OS
account than the state owner. P7: a critical criterion counts at most 3 for its gate unless its
`evidence_class` is E2 or above (a real local mechanism); an undeclared class is unknown and counts as E1.
P8: a dimension that claims universal support is left out of the score while the scope that would assess
it (runtime-platform) is not assessed.
"""

from __future__ import annotations

import hashlib
import json
import os
import pwd
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nu_sdlc import approvals, artifacts, service  # noqa: E402

METHODS = ("automated-test", "evidence-contract", "manual")
# section 2 of the model review: E0 a typed claim, E1 mocks or fixtures, E2 a real local mechanism,
# E3 a live external system once, E4 sustained operation under a contract
CLASSES = ("E0", "E1", "E2", "E3", "E4")
STRONG = ("E2", "E3", "E4")
DEPLOYMENT_GATED = ("security-enforcement",)                   # P5
UNIVERSAL = {"Universal project support": "runtime-platform"}  # P8: dimension -> the scope that must assess it
EVALUATOR = ("scripts/readiness.py", "scripts/readiness_v2.py", "scripts/evidence_snapshot.py")
# pytest reads these at the root before any test runs (addopts, plugins, entry points): hashed whole
PYTEST_CONFIG = ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini")
REQUIRED = ("id", "state")


def _conftests(root: Path) -> set[str]:
    """Every conftest.py of the repository: pytest loads the ones on the path to a test, and a hook in one
    can rewrite outcomes. Hidden folders (.git, .claude worktrees, venvs) and nested repositories are
    their own trees, not this one."""
    out = set()
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in ("__pycache__", "node_modules")
                         and not (Path(d) / x / ".git").exists())
        if "conftest.py" in files:
            out.add(str((Path(d) / "conftest.py").relative_to(root)))
    return out


def _test_files(matrix: dict, root: Path) -> dict[str, str]:
    """sha256 of every test file a criterion or blocker names: a node id stays the same when its test body
    is weakened to `assert True`, the file content does not."""
    named = {t.split("::")[0] for d in matrix["dimensions"] for c in d["criteria"]
             for t in c.get("tests", []) + c.get("adversarial", [])}
    named |= {t.split("::")[0] for b in matrix.get("hard_blockers", []) for t in b.get("tests", [])}
    # what decides a test's outcome besides its own file, and the evaluator itself: an autouse fixture in
    # conftest.py, a helper, a fixture file, the pytest configuration or an edited scorer would otherwise
    # leave the approval standing
    tests = root / "nu_sdlc" / "tests"
    if tests.is_dir():
        named |= {str(p.relative_to(root)) for p in tests.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith("test_")}
    named |= set(EVALUATOR) | set(PYTEST_CONFIG) | (_conftests(root) if root.is_dir() else set())
    out = {}
    for rel in sorted(named):
        p = root / rel
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "missing"
    return out


def governance_digest(matrix: dict, root: Path | None = None) -> str:
    """sha256 over what decides qualification and what the matrix author could claim: the hard blockers,
    the qualification block, every criterion whole (its state and evidence, and the claims the report
    prints: reviewer, capability, provenance, limitations) with its dimension, and (with `root`) the
    content of every test file they name and of the pytest configuration. Editing any of them (a blocker
    removed, a threshold lowered, a state promoted, an n/a declared, a named test weakened, a conftest.py
    added) changes the digest."""
    body = {"hard_blockers": matrix.get("hard_blockers", []), "qualification": matrix.get("qualification", {}),
            "criteria": [{"dimension": d["name"], **c} for d in matrix["dimensions"] for c in d["criteria"]]}
    if root is not None:
        body["test_files"] = _test_files(matrix, root)
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _line_only(anchors: Path, digest: str) -> str:
    """Who a governance line in the anchor file names for this digest (the format before approvals), or ''."""
    p = anchors.expanduser()
    for line in (p.read_text(encoding="utf-8").splitlines() if p.is_file() else []):
        try:
            a = json.loads(line)
        except ValueError:
            continue
        if isinstance(a, dict) and a.get("kind") == "governance" and a.get("digest") == digest:
            return str(a.get("approved_by") or "?")
    return ""


def governance(matrix: dict, anchors: Path, repo: Path, ledger: Path | None = None) -> dict:
    """Approved only when the latest governance approval in the ledger of `ledger` (default `repo`) names
    this digest and cites a human authorization that holds (approvals.py, `nu-sdlc readiness approve`).
    The anchor file is read only to say that a line there no longer approves anything."""
    digest = governance_digest(matrix, repo)
    ok, why = approvals.governance_standing(ledger or repo, digest)
    if not ok and (who := _line_only(anchors, digest)):
        why += (f"; {anchors} holds a line naming this digest (approved_by {who}), but a line in a file is not a "
                "human authorization and approves nothing")
    if not ok:
        why += ("; the thresholds, blockers and criterion states are the matrix author's claim until a human "
                "approves them")
    return {"approved": ok, "digest": digest, "why": why}


def _runner_user(runner: list) -> str:
    """The account `sudo ... -u <user> --` names; '' for any other runner form.
    shortcut: only the sudo form STATE-SERVICE-PROTOCOL.md documents is read; parse others when one is used."""
    args = runner[: runner.index("--")] if "--" in runner else runner
    return str(args[args.index("-u") + 1]) if args[:1] == ["sudo"] and "-u" in args[:-1] else ""


def deployment(root: Path) -> dict:
    """P5: does the deployment this checkout's evidence comes from run the agent under another OS account
    than the state owner? Read from the disk: the state folder's owner, the marker the state service writes
    when it starts (STATE-SERVICE-PROTOCOL.md), and the agent account its runner names. A process of the
    owner's account can write all of these, so a pass states what the files say, not a proof; a failure is
    final. The cross-UID tests prove the mechanism; this asks whether the deployment uses it."""
    state = root / artifacts.STATE_DIR
    try:
        owner = os.lstat(state).st_uid
    except OSError:
        return {"separated": False, "why": f"no state folder at {state}"}
    why = []
    if os.environ.get("CLAUDECODE") == "1" and os.geteuid() == owner:
        why.append(f"this agent process runs as the state owner (uid {owner})")
    try:
        marker = json.loads((state / service.MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        marker = None
    if not isinstance(marker, dict):
        why.append(f"no state service marker at {state / service.MARKER}: no service owns the state, so the "
                   f"agent writes it as its owner (uid {owner})")
    else:
        if marker.get("owner_uid") != owner:
            why.append(f"the service marker names owner uid {marker.get('owner_uid')}, the state folder is uid {owner}'s")
        user = _runner_user(marker.get("runner") if isinstance(marker.get("runner"), list) else [])
        try:
            agent = pwd.getpwnam(user).pw_uid if user else None
        except KeyError:
            agent = None
        if agent is None:
            why.append(f"the service runner names no existing agent account ({marker.get('runner')!r})")
        elif agent in (0, owner):
            why.append(f"the service runner runs agents as uid {agent}, which is {'root' if agent == 0 else 'the state owner'}")
    if (tree := service._tree_problems(state, owner)):
        why.append(f"the state folder is not the owner's alone: {tree[0]}")
    if why:
        return {"separated": False, "why": "; ".join(why)}
    return {"separated": True, "why": f"state uid {owner}, agent {user} (uid {agent}) through the state service; "
                                      "read from files the owner's account can write"}


def malformed(matrix: dict) -> list[str]:
    """Why the matrix cannot be evaluated as written: an evaluator that reads it anyway would let one row
    hide another (a second criterion with the same id) or gate a dimension nobody defined."""
    out, seen = [], set()
    dims = [d.get("name") for d in matrix.get("dimensions", [])]
    for d in matrix.get("dimensions", []):
        for c in d.get("criteria", []):
            if (gap := [k for k in REQUIRED if not isinstance(c.get(k), str) or not c.get(k)]):
                out.append(f"a criterion in {d.get('name')!r} lacks {', '.join(gap)}")
            if not all(isinstance(t, str) for t in c.get("tests", []) + c.get("adversarial", [])):
                out.append(f"criterion {c.get('id')} names a test that is not a node id")
            if "evidence_class" in c and c["evidence_class"] not in CLASSES:
                out.append(f"criterion {c.get('id')} has evidence_class {c['evidence_class']!r}, not one of {', '.join(CLASSES)}")
            if c.get("id") in seen:
                out.append(f"criterion id {c.get('id')} appears more than once")
            seen.add(c.get("id"))
    if len(set(dims)) != len(dims) or not all(isinstance(n, str) and n for n in dims):
        out.append("dimension names are missing or repeated")
    for name, s in matrix.get("qualification", {}).get("scopes", {}).items():
        out += [f"scope {name} names dimension {x!r}, which the matrix does not have"
                for x in s.get("dimensions", []) + list(s.get("min_dimension_level", {})) if x not in dims]
        out += [f"scope {name} gates criterion {cid}, which the matrix does not have"
                for cid in s.get("critical", {}) if cid not in seen]
    return out


def _score(levels: list[int]) -> float | None:
    scored = [lv for lv in levels if lv >= 0]          # -1 is n/a with an approved reason
    return 100 * sum(scored) / len(scored) / 5 if scored else None


def _whole(x: float | None) -> int | None:
    return None if x is None else int(x + 0.5)         # half up, never banker's rounding


def criteria(matrix: dict, v1: dict, results: dict[str, str], l5: dict[str, str], run_date: str) -> list[dict]:
    """One row per criterion: its v1 level and its metadata. Nothing is invented: a field the matrix
    does not carry stays empty, except `last_verified` (this run, when a named test ran) and
    `verification_method` when it follows from the evidence."""
    rows = []
    for d, vd in zip(matrix["dimensions"], v1["dimensions"]):
        for c, r in zip(d["criteria"], vd["criteria"]):
            named = c.get("tests", []) + c.get("adversarial", [])
            method = c.get("verification_method") or ("evidence-contract" if r["level"] == 5
                                                      else "automated-test" if c.get("tests") else None)
            rows.append({"id": c.get("id"), "dimension": d["name"], "level": r["level"],
                         "level5": "evidence contract met" if r["level"] == 5
                         else l5.get(c["id"], "insufficient evidence: no evidence contract"),
                         "capability": c.get("capability"), "evidence": c.get("evidence", []),
                         "evidence_class": c.get("evidence_class"),
                         "provenance": c.get("provenance"),
                         "last_verified": run_date if any(t in results for t in named) else None,
                         "verification_method": method if method in METHODS + (None,) else f"invalid: {method}",
                         "reviewer": c.get("reviewer", "unreviewed"), "limitations": c.get("limitations")})
    return rows


def _critical(cid: str, need: int, level: dict[str, int], klass: dict[str, str | None]) -> str:
    """'' when critical `cid` meets `need`, else why not. P7: below E2 it counts at most 3."""
    lv = level.get(cid, -1)
    capped = lv > 3 and klass.get(cid) not in STRONG
    if (3 if capped else lv) >= need:
        return ""
    if capped:
        return (f"critical {cid} is at level {lv}, counted as 3: its evidence class is "
                f"{klass.get(cid) or 'not declared'}, below E2 (a real local mechanism); needs {need}")
    return f"critical {cid} is at level {level.get(cid, 'absent')}, needs {need}"


def qualify(q: dict, rows: list[dict], blockers: list[dict], gov: dict | None = None,
            bad_matrix: list[str] = (), deploy: dict | None = None) -> dict:
    """`gov`, `deploy`: the governance and deployment checks; None (the sensitivity analysis) leaves them
    out, so the gates it reports are the technical ones. `bad_matrix`: why the matrix is malformed; it fails
    every scope."""
    level: dict[str, int] = {}
    for r in rows:              # a repeated id: its lowest row decides, never the last one written
        level[r["id"]] = min(level.get(r["id"], r["level"]), r["level"])
    klass = {r["id"]: r.get("evidence_class") for r in rows}   # a repeated id is malformed and fails anyway
    out = {}
    for name, s in q.get("scopes", {}).items():
        mine = [r["level"] for r in rows if r["dimension"] in s.get("dimensions", [])]
        if not mine:
            out[name] = {"status": "not assessed", "score": None, "failing": [], "reasons": [s.get("note", "no criteria")]}
            continue
        fails = {"matrix": "the matrix is malformed: " + "; ".join(bad_matrix)} if bad_matrix else {}
        if gov is not None and not gov["approved"]:
            fails["governance"] = gov["why"]
        if gov is not None and q.get("status") != "approved":
            fails["thresholds"] = f"qualification thresholds are {q.get('status') or 'without a status'}, not approved"
        if deploy is not None and name in DEPLOYMENT_GATED and not deploy["separated"]:
            fails["deployment"] = (f"the deployment does not separate the agent's OS account from the state owner "
                                   f"({deploy['why']}); the cross-UID tests qualify the mechanism, not this deployment")
        fails |= {b["id"]: f"hard blocker {b['id']} fails" for b in blockers if not b["holds"]}
        fails |= {cid: why for cid, need in s.get("critical", {}).items()
                  if (why := _critical(cid, need, level, klass))}
        for dim, need in s.get("min_dimension_level", {}).items():
            low = min((r["level"] for r in rows if r["dimension"] == dim and r["level"] >= 0), default=-1)
            if low < need:
                fails[dim] = f"lowest level in {dim!r} is {low}, needs {need}"
        out[name] = {"status": "NOT QUALIFIED" if fails else "QUALIFIED", "score": _whole(_score(mine)),
                     "failing": list(fails), "reasons": list(fails.values())}
    return out


def _dimension_weighted(rows: list[dict], dims: list[str]) -> float:
    """The mean dimension score: v1's total when all ten dimensions are scored, still out of 100 when P8
    leaves one out."""
    return sum((_score([r["level"] for r in rows if r["dimension"] == d]) or 0) for d in dims) / len(dims) if dims else 0.0


def sensitivity(rows: list[dict], q: dict, blockers: list[dict], dims: list[str]) -> dict:
    """Both weightings, and what one criterion moving one level does to each and to the qualification
    gates (a gate that starts or stops failing shows even while another gate keeps a scope NOT QUALIFIED)."""
    base = {k: set(v["failing"]) for k, v in qualify(q, rows, blockers).items()}
    per = []
    for i, r in enumerate(rows):
        if r["level"] < 0:
            continue
        eff = {}
        for step in (-1, 1):
            lv = min(5, max(0, r["level"] + step))
            if lv == r["level"]:
                continue
            moved = rows[:i] + [{**r, "level": lv}] + rows[i + 1:]
            now = {k: set(v["failing"]) for k, v in qualify(q, moved, blockers).items()}
            gates = [f"{k} {sign}{g}" for k in now for sign, gs in (("+", now[k] - base[k]), ("-", base[k] - now[k]))
                     for g in sorted(gs)]
            eff["up" if step > 0 else "down"] = {
                "criterion_weighted": round(_score([m["level"] for m in moved]) - _score([m["level"] for m in rows]), 3),
                "dimension_weighted": round(_dimension_weighted(moved, dims) - _dimension_weighted(rows, dims), 3),
                "gate_changes": gates}
        per.append({"id": r["id"], "level": r["level"], **eff})
    exact = _score([r["level"] for r in rows])          # None when every criterion is an approved n/a
    return {"criterion_weighted": None if exact is None else round(exact, 2),
            "dimension_weighted": round(_dimension_weighted(rows, dims), 2), "per_criterion": per}


def model(matrix: dict, v1: dict, results: dict[str, str], l5: dict[str, str], run_date: str,
          gov: dict | None = None, deploy: dict | None = None) -> dict:
    rows = criteria(matrix, v1, results, l5, run_date)
    q = matrix.get("qualification", {})
    gov = gov or {"approved": False, "digest": governance_digest(matrix), "why": "governance not checked"}
    deploy = deploy or {"separated": False, "why": "the deployment was not checked"}
    qual = qualify(q, rows, v1["hard_blockers"], gov, malformed(matrix), deploy)
    # P8: a universal claim scores only through an assessed scope; a scope the matrix lacks is not assessed
    unscored = {d: f"not scored: the {scope} scope is not assessed"
                for d, scope in UNIVERSAL.items() if qual.get(scope, {}).get("status", "not assessed") == "not assessed"}
    dims = [d["name"] for d in matrix["dimensions"] if d["name"] not in unscored]
    scored = [r for r in rows if r["dimension"] not in unscored]
    exact = _score([r["level"] for r in scored])
    return {"model": "qualification", "qualification_version": q.get("version"), "run_date": run_date,
            "governance": gov, "deployment": deploy,
            "score": _whole(exact), "score_exact": None if exact is None else round(exact, 2),
            "weights": "equal per criterion",
            "dimensions": [{"dimension": d, "score": None if d in unscored else _whole(_score(lv)),
                            "min_level": min(lv, default=None), "levels": {str(n): lv.count(n) for n in sorted(set(lv))},
                            **({"note": unscored[d]} if d in unscored else {})}
                           for d in [x["name"] for x in matrix["dimensions"]]
                           for lv in [[r["level"] for r in rows if r["dimension"] == d and r["level"] >= 0]]],
            "qualification": qual,
            "criteria": rows,
            "sensitivity": sensitivity(scored, q, v1["hard_blockers"], dims)}


def report(v2: dict, with_sensitivity: bool) -> list[str]:
    g = v2["governance"]
    out = [f"v2 (qualification model {v2['qualification_version']}): score {v2['score']} / 100, "
           f"{v2['weights']}, run {v2['run_date']}",
           f"  governance digest {g['digest']}: {'approved' if g['approved'] else 'NOT approved'} ({g['why']})"]
    if (dep := v2.get("deployment")):
        out.append(f"  deployment: {'separated' if dep['separated'] else 'NOT separated'} ({dep['why']})")
    for d in v2["dimensions"]:
        dist = " ".join(f"L{k}x{n}" for k, n in d["levels"].items())
        out.append(f"  {'-' if d['score'] is None else d['score']:>3}  min L{d['min_level']}  {dist:<14} {d['dimension']}"
                   + (f" ({d['note']})" if d.get("note") else ""))
    for name, s in v2["qualification"].items():
        out.append(f"  {name}: {s['status']}" + ("" if s["score"] is None else f" (score {s['score']})"))
        out += [f"    - {w}" for w in s["reasons"]]
    l5 = [r for r in v2["criteria"] if r["level"] == 5]
    out.append(f"  level 5: {len(l5)} criteria" + ("" if l5 else "; none has verified evidence"))
    if with_sensitivity:
        s = v2["sensitivity"]
        out.append(f"sensitivity: equal criterion weights {s['criterion_weighted']}, "
                   f"equal dimension weights {s['dimension_weighted']}")
        out.append("  id   L   -1 crit  -1 dim   +1 crit  +1 dim   gates that start (+) or stop (-) failing")
        for p in s["per_criterion"]:
            cell = lambda k: (f"{p[k]['criterion_weighted']:>+7.2f}  {p[k]['dimension_weighted']:>+6.2f}"  # noqa: E731
                              if k in p else f"{'-':>7}  {'-':>6}")
            gates = [f"{'+1' if k == 'up' else '-1'}: {g}" for k in ("down", "up") if k in p for g in p[k]["gate_changes"]]
            out.append(f"  {p['id']:<4} {p['level']}  {cell('down')}   {cell('up')}   {'; '.join(gates) or '-'}")
    return out
