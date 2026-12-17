"""Readiness v2 and level 5: typed claims earn nothing, evidence is recomputed and anchored, gates do not compensate."""
import datetime as dt
import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


readiness = _load("readiness")
es = readiness.evidence_snapshot
v2 = readiness.readiness_v2

PASS = {"a": "passed", "b": "passed"}
START = dt.date(2026, 10, 1)
END = "2026-11-15"                      # 45 days after START


@pytest.fixture(autouse=True)
def _today_is_end(monkeypatch):
    """The evaluator's today is the windows' end, so the evidence is fresh whatever the calendar says."""
    monkeypatch.setattr(readiness.evidence_snapshot, "TODAY", lambda: dt.date.fromisoformat(END))


def _contract(**over):
    c = {"status": "active", "source": "ledger", "declared": "2026-09-30", "window_start": START.isoformat(),
         "observation": {"outcome": "ok"}, "opportunity": {"stage": "11", "outcome": ["ok", "fail"]},
         "failure": {"outcome": "fail"}, "max_failure_rate": 0.1, "min_opportunities": 20, "min_period_days": 30,
         "independent_validation": {"sample_size": 5, "reviewer_role": "qa-lead"},
         "exclusions": {"policy": "declared before the window: fixture smoke events only", "items": []}}
    return {**c, **over}


def _matrix(contracts=None, blockers=()):
    # evidence class E2: these fixtures stand for criteria tested against a real local mechanism (P7)
    crit = [{"id": cid, "state": "implemented", "tests": ["a"], "adversarial": ["b"], "evidence_class": "E2",
             "evidence_contract": c}
            for cid, c in (contracts or {}).items()] or [{"id": "V1", "state": "implemented", "tests": ["a"],
                                                           "adversarial": ["b"], "evidence_class": "E2"}]
    return {"version": "t", "dimensions": [{"name": "D", "criteria": crit}], "hard_blockers": list(blockers)}


def _ledger(root: Path, lid: str, outcomes: list[str]):
    """A chained ledger written as nu-sdlc writes it, one stage-11 event a day from START."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                    "-q", "--allow-empty", "-m", "root"], check=True)
    (root / "nu-sdlc" / ".ledger").mkdir(parents=True)
    (root / "nu-sdlc" / "config.json").write_text(json.dumps({"ledger_id": lid}))
    prev = hashlib.sha256(f"nu-sdlc ledger {lid}".encode()).hexdigest()
    with (root / "nu-sdlc" / ".ledger" / "events.jsonl").open("ab") as f:
        for i, outcome in enumerate(outcomes):
            ev = {"agent": "nu-qa-reviewer", "artifact_id": f"US-{i:012d}", "note": "", "outcome": outcome,
                  "stage": "11", "ts": f"{START + dt.timedelta(days=i)}T10:00:00Z", "prev": prev}
            line = json.dumps(ev).encode()
            f.write(line + b"\n")
            prev = hashlib.sha256(line).hexdigest()


@pytest.fixture
def world(tmp_path, monkeypatch, approver):
    """One registered project with 30 stage-11 results (one failure), a registry, an anchor file outside it,
    and the state root where the test human approves anchors (the evaluator's ROOT)."""
    monkeypatch.setattr(es, "ROOT", approver)
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(tmp_path / "projects.json"))
    monkeypatch.setenv("NU_SDLC_EVIDENCE_ANCHORS", str(tmp_path / "anchors.jsonl"))
    _ledger(tmp_path / "repo", "lid-x", ["ok"] * 14 + ["fail"] + ["ok"] * 15)
    _register(tmp_path, repo="lid-x")
    return tmp_path


def _register(tmp_path, **repos):
    (tmp_path / "projects.json").write_text(json.dumps(
        {name: {"path": str(tmp_path / name), "ledger_id": lid} for name, lid in repos.items()}))


def _anchor_line(snap, validation=None, heads=None):
    val = validation if validation is not None else {
        cid: {"reviewer_role": "qa-lead", "sampled": [o["id"] for o in g["opportunities"][:5]], "disagreements": []}
        for cid, g in snap["criteria"].items()}
    return {"snapshot_sha256": snap["sha256"], "by": "test human", "validation": val,
            "ledger_heads": heads or {r["ledger_id"]: r["ledger_head"] for r in snap["repos"]}}


def _anchor(tmp_path, snap, validation=None, heads=None):
    """The human-only step, `nu-sdlc readiness approve --anchor`: the test human authorizes the line (the
    snapshot's hash, its ledger heads and the sampled validation) in the evaluator's ledger (es.ROOT), and
    it is appended to the anchor file ($NU_SDLC_EVIDENCE_ANCHORS) with the nonce."""
    from nu_sdlc import approvals
    line = _anchor_line(snap, validation, heads)
    approvals.approve(es.ROOT, "evidence", approvals.anchor_sha(line), "nu", anchor=line)


def _anchored(tmp_path, m, **kw):
    snap = es.build(es.contracts(m), END)
    _anchor(tmp_path, snap, **kw)
    return snap


def _level(m, snap, cid="V1"):
    l5 = es.verify(m, snap)
    c = next(c for c in m["dimensions"][0]["criteria"] if c["id"] == cid)
    return readiness.level(c, PASS, frozenset(k for k, why in l5.items() if not why))[0], l5[cid]


# ---------- level 5 ----------

def test_a_criterion_that_meets_its_contract_with_an_anchored_snapshot_reaches_five(world):
    m = _matrix({"V1": _contract()})
    snap = _anchored(world, m)
    assert snap["criteria"]["V1"]["counts"] == {"opportunities": 30, "observed": 29, "failed": 1, "excluded": 0}
    assert _level(m, snap) == (5, "")
    _ledger_append = (world / "repo" / "nu-sdlc" / ".ledger" / "events.jsonl")
    last = _ledger_append.read_bytes().splitlines()[-1]
    ev = {"agent": "x", "artifact_id": "", "note": "", "outcome": "fail", "stage": "11",
          "ts": "2026-11-16T10:00:00Z", "prev": hashlib.sha256(last).hexdigest()}
    with _ledger_append.open("ab") as f:          # the ledger grows after the window: it still verifies
        f.write(json.dumps(ev).encode() + b"\n")
    assert _level(m, snap) == (5, "")


def test_an_anchor_line_written_without_a_human_authorization_earns_nothing(world):
    """Attack (review P3): the agent appends the anchor line itself, or copies an approved line's nonce."""
    m = _matrix({"V1": _contract()})
    snap = es.build(es.contracts(m), END)
    (world / "anchors.jsonl").write_text(json.dumps(_anchor_line(snap)) + "\n")
    lv, why = _level(m, snap)
    assert lv == 4 and "cites no human authorization" in why
    other = es.build(es.contracts(_matrix({"V1": _contract(max_failure_rate=0.2)})), END)
    _anchor(world, other)                                         # a real approval, of another snapshot
    nonce = json.loads((world / "anchors.jsonl").read_text().splitlines()[-1])["auth"]
    with (world / "anchors.jsonl").open("a") as f:
        f.write(json.dumps({**_anchor_line(snap), "auth": nonce}) + "\n")
    lv, why = _level(m, snap)
    assert lv == 4 and "no ledger record approves this anchor line" in why


def test_evidence_whose_window_ended_long_ago_is_stale(world, monkeypatch):
    """Attack: a snapshot that once met its contract keeps level 5 forever unless the evidence must be recent."""
    m = _matrix({"V1": _contract()})
    snap = _anchored(world, m)
    monkeypatch.setattr(es, "TODAY", lambda: dt.date.fromisoformat(END) + dt.timedelta(days=31))
    level, why = _level(m, snap)
    assert level == 4 and "stale" in why


@pytest.mark.parametrize("text", ["", "ops log: 90 days of releases, no incident"])
def test_sustained_text_cannot_earn_five(text):
    c = {"id": "V1", "state": "implemented", "tests": ["a"], "adversarial": ["b"], "sustained": text}
    assert readiness.level(c, PASS) == (4, "adversarial tests pass; no sustained-operations evidence")
    assert readiness.score(_matrix() | {"dimensions": [{"name": "D", "criteria": [c]}]}, PASS)["total"] == 8.0


@pytest.mark.parametrize("source", ["manual", "attestation", "ci-dashboard"])
def test_a_manual_claim_or_an_untrusted_source_cannot_earn_five(world, source):
    m = _matrix({"V1": _contract(source=source)})
    snap = _anchored(world, m)                    # a human anchored it and attested the sample: still no
    lv, why = _level(m, snap)
    assert lv == 4 and "not an allowed kind" in why


def test_insufficient_observations_cannot_earn_five(world):
    m = _matrix({"V1": _contract(min_opportunities=31)})
    lv, why = _level(m, _anchored(world, m))
    assert lv == 4 and why == "insufficient evidence: 30 opportunities, fewer than 31"


def test_a_too_short_window_cannot_earn_five(world):
    m = _matrix({"V1": _contract(min_period_days=60)})
    lv, why = _level(m, _anchored(world, m))
    assert lv == 4 and "shorter than 60" in why
    m = _matrix({"V1": _contract(declared="2026-10-20")})          # declared after the window began
    lv, why = _level(m, _anchored(world, m))
    assert lv == 4 and "not declared before the window" in why


def test_a_tampered_snapshot_cannot_earn_five(world):
    m = _matrix({"V1": _contract()})
    snap = _anchored(world, m)
    edited = json.loads(json.dumps(snap))
    edited["criteria"]["V1"]["counts"]["failed"] = 0
    assert _level(m, edited) == (4, "insufficient evidence: the snapshot's sha256 does not match its content (tampered)")
    edited["criteria"]["V1"]["opportunities"] = [o for o in edited["criteria"]["V1"]["opportunities"]
                                                 if o["result"] != "failed"]
    edited["sha256"] = es.canonical_hash(edited)                    # re-hashed: the sources say otherwise
    lv, why = _level(m, edited)
    assert lv == 4 and "does not match its sources" in why
    junk = {"criteria": [], "repos": 3}
    junk["sha256"] = es.canonical_hash(junk)                        # well hashed, wrong shape: refused, no crash
    assert "malformed" in _level(m, junk)[1]


def test_a_replayed_snapshot_cannot_earn_five(world):
    m = _matrix({"V1": _contract()})
    snap = _anchored(world, m)
    _ledger(world / "other", "lid-y", ["ok"] * 30)
    _register(world, other="lid-y")                                 # evaluated against another project
    lv, why = _level(m, snap)
    assert lv == 4 and "does not match its sources" in why
    _register(world, repo="lid-x")
    (world / "anchors.jsonl").write_text("")
    _anchor(world, snap, heads={"lid-y": "0" * 64})                 # an anchor naming another ledger head
    lv, why = _level(m, snap)
    assert lv == 4 and "no anchor" in why


def test_an_anchor_inside_a_repository_or_none_at_all_earns_nothing(world, monkeypatch):
    m = _matrix({"V1": _contract()})
    snap = es.build(es.contracts(m), END)
    assert "no anchor" in _level(m, snap)[1]
    monkeypatch.setenv("NU_SDLC_EVIDENCE_ANCHORS", str(world / "repo" / "anchors.jsonl"))
    _anchor(world / "repo", snap)
    assert "inside a repository" in _level(m, snap)[1]


def test_failed_observations_cannot_be_excluded_silently(world):
    m = _matrix({"V1": _contract(max_failure_rate=0)})
    fail_id = next(o["id"] for o in es.build(es.contracts(m), END)["criteria"]["V1"]["opportunities"]
                   if o["result"] == "failed")
    m = _matrix({"V1": _contract(max_failure_rate=0, exclusions={"policy": "p", "items": [
        {"id": fail_id, "reason": "flaky runner"}]})})
    snap = _anchored(world, m)
    row = next(o for o in snap["criteria"]["V1"]["opportunities"] if o["id"] == fail_id)
    assert row["result"] == "failed" and row["exclusion_refused"] == "flaky runner"
    assert snap["criteria"]["V1"]["counts"]["failed"] == 1
    assert "1 failures of 30" in _level(m, snap)[1]
    m = _matrix({"V1": _contract(exclusions={"policy": "p", "items": [{"id": fail_id}]})})
    assert "without a reason" in _level(m, _anchored(world, m))[1]


def test_the_same_evidence_reused_for_an_unrelated_criterion_is_refused(world):
    m = _matrix({"V1": _contract(), "S3": _contract()})
    snap = _anchored(world, m)
    assert "reused from" in _level(m, snap)[1] and "reused from" in _level(m, snap, "S3")[1]
    m = _matrix({"V1": _contract(shares_evidence_with=["S3"]), "S3": _contract(shares_evidence_with=["V1"])})
    snap = _anchored(world, m)
    assert _level(m, snap) == (5, "") and _level(m, snap, "S3") == (5, "")


def test_a_proposed_contract_or_a_failed_validation_never_earns_five(world):
    m = _matrix({"V1": _contract(status="proposed")})
    assert _level(m, _anchored(world, m)) == (4, "insufficient evidence: contract is proposed, not active")
    assert _level(m, None)[0] == 4
    m = _matrix({"V1": _contract()})
    snap = es.build(es.contracts(m), END)
    ids = [o["id"] for o in snap["criteria"]["V1"]["opportunities"][:5]]
    _anchor(world, snap, validation={"V1": {"reviewer_role": "qa-lead", "sampled": ids, "disagreements": ids[:1]}})
    assert "disagrees" in _level(m, snap)[1]


# ---------- v1 stays reproducible ----------

def _shipped():
    return json.loads((ROOT / "docs" / "platform" / "readiness.json").read_text())


def _historical():
    """Matrix v1.3.0 as shipped at 01035e8: the v1 score must stay reproducible on historical data."""
    return json.loads((ROOT / "nu_sdlc" / "tests" / "fixtures" / "readiness-1.3.0.json").read_text())


def _here(m):
    """Results as on a machine with no second OS user: the cross-UID tests skip, which counts as missing."""
    return {t: "missing" if "test_state_service_boundary.py" in t or t.endswith("_forged_link_is_rejected")
            else "passed" for t in readiness._node_ids(m)}


def test_v1_for_the_shipped_matrix_is_unchanged():
    m = _historical()
    assert not any("sustained" in c for d in m["dimensions"] for c in d["criteria"])   # so the fix changes nothing
    hb3 = next(b for b in m["hard_blockers"] if b["id"] == "HB3")["tests"][0]
    out = readiness.score(m, {t: "failed" if t == hb3 else "passed" for t in readiness._node_ids(m)})
    assert out["total"] == 77.1 and out["hundred_denied_by"] == ["HB3", "score below 100"]
    assert [d["points"] for d in out["dimensions"]] == [8.0, 8.0, 8.0, 8.0, 8.0, 7.1, 8.0, 8.0, 6.0, 8.0]
    assert set(out) == {"matrix_version", "total", "out_of", "hundred_denied_by", "dimensions", "hard_blockers",
                        "tests"}


# ---------- v2 qualification ----------

APPROVED = {"approved": True, "digest": "test", "why": "approved in the test"}


def _v2(m, results, verified=frozenset(), gov=APPROVED):
    """The technical gates, with governance approved unless a test says otherwise."""
    if gov is APPROVED and "qualification" in m:
        m["qualification"].setdefault("status", "approved")
    return v2.model(m, readiness.score(m, results, verified), results, {}, "2026-12-11", gov)


# ---------- governance: the matrix author cannot qualify their own claims ----------

def _qualifying():
    m = _matrix()
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {"core": {"dimensions": ["D"]}}}
    return m


def test_every_governed_edit_changes_the_digest():
    base = v2.governance_digest(_qualifying())
    edits = [lambda m: m["hard_blockers"].append({"id": "HB9", "text": "t", "tests": ["a"]}),
             lambda m: m["qualification"]["scopes"]["core"].update(min_dimension_level={"D": 1}),
             lambda m: m["dimensions"][0]["criteria"][0].update(state="partial"),
             lambda m: m["dimensions"][0]["criteria"][0].update(adversarial=[]),
             lambda m: m["dimensions"][0]["criteria"][0].update(na_reason="r", na_approved_by="me")]
    for edit in edits:
        m = _qualifying()
        edit(m)
        assert v2.governance_digest(m) != base


def _approve(approver, m, repo):
    """`nu-sdlc readiness approve` as the test human: authorize the digest, record it in the ledger."""
    from nu_sdlc import approvals
    return approvals.approve(approver, "governance", v2.governance_digest(m, repo), "nu")


def test_without_an_approved_digest_nothing_qualifies(tmp_path):
    m = _qualifying()
    gov = v2.governance(m, tmp_path / "anchors.jsonl", tmp_path / "repo")
    q = _v2(m, PASS, gov=gov)["qualification"]["core"]
    assert q["status"] == "NOT QUALIFIED" and q["failing"] == ["governance"]


def test_an_authorized_approval_of_this_digest_qualifies_and_an_edit_voids_it(tmp_path, approver):
    m = _qualifying()
    _approve(approver, m, tmp_path / "repo")
    gov = v2.governance(m, tmp_path / "anchors.jsonl", tmp_path / "repo", approver)
    assert gov["approved"] and "approved by nu through human.authorize" in gov["why"]
    assert _v2(m, PASS, gov=gov)["qualification"]["core"]["status"] == "QUALIFIED"
    m["qualification"]["scopes"]["core"]["min_dimension_level"] = {"D": 0}     # loosened after approval
    assert not v2.governance(m, tmp_path / "anchors.jsonl", tmp_path / "repo", approver)["approved"]


@pytest.mark.parametrize("mode", [0o600, 0o666])
def test_a_line_in_the_anchor_file_approves_nothing_whoever_can_write_it(tmp_path, mode):
    """Attack (review P3): the line `--governance-line` used to print, appended by any process of the user."""
    m = _qualifying()
    digest = v2.governance_digest(m, tmp_path / "repo")
    anchors = tmp_path / "anchors.jsonl"
    anchors.write_text("not json\n" + json.dumps({"kind": "governance", "digest": digest, "approved_by": "Owner"}) + "\n")
    anchors.chmod(mode)
    gov = v2.governance(m, anchors, tmp_path / "repo")
    assert not gov["approved"] and "a line in a file is not a human authorization" in gov["why"]


def test_an_approval_record_without_a_matching_authorization_approves_nothing(tmp_path, approver):
    """Attack: a ledger record that cites no authorization, or one made for another digest."""
    from nu_sdlc import memory
    m = _qualifying()
    digest = v2.governance_digest(m, tmp_path / "repo")
    memory.log_event(approver, "readiness", "nu-sdlc", "", "ok", note=f"readiness approve governance={digest}")
    gov = v2.governance(m, tmp_path / "anchors.jsonl", tmp_path / "repo", approver)
    assert not gov["approved"] and "cites no human authorization" in gov["why"]
    other = _approve(approver, _matrix(), tmp_path / "repo")["auth"]       # a real authorization, of another scope
    memory.log_event(approver, "readiness", "nu-sdlc", "", "ok", note=f"readiness approve governance={digest} auth={other}")
    gov = v2.governance(m, tmp_path / "anchors.jsonl", tmp_path / "repo", approver)
    assert not gov["approved"] and "which is for readiness-approve governance=" in gov["why"]


def test_proposed_thresholds_do_not_qualify_even_when_the_digest_is_approved(tmp_path, approver):
    m = _qualifying()
    m["qualification"]["status"] = "proposed"
    _approve(approver, m, tmp_path / "repo")
    q = _v2(m, PASS, gov=v2.governance(m, tmp_path / "a.jsonl", tmp_path / "repo", approver))["qualification"]["core"]
    assert q["status"] == "NOT QUALIFIED" and q["failing"] == ["thresholds"]


def test_weakening_a_named_test_voids_the_approval(tmp_path, approver):
    """Attack: keep the node id, replace the test body with `assert True`; the approval must not survive."""
    repo = tmp_path / "repo"
    (repo / "t").mkdir(parents=True)
    (repo / "t" / "test_x.py").write_text("def test_a():\n    assert check_the_thing()\n")
    m = _qualifying()
    m["dimensions"][0]["criteria"][0]["tests"] = ["t/test_x.py::test_a"]
    _approve(approver, m, repo)
    assert v2.governance(m, tmp_path / "a.jsonl", repo, approver)["approved"]
    (repo / "t" / "test_x.py").write_text("def test_a():\n    assert True\n")
    assert not v2.governance(m, tmp_path / "a.jsonl", repo, approver)["approved"]


def test_an_old_approval_does_not_approve_a_changed_matrix(tmp_path, approver):
    """Attack: replay the approval of an earlier matrix after changing a threshold or a blocker."""
    m = _qualifying()
    m["hard_blockers"] = [{"id": "HB", "text": "t", "tests": ["a"]}]
    _approve(approver, m, tmp_path / "repo")
    assert v2.governance(m, tmp_path / "a.jsonl", tmp_path / "repo", approver)["approved"]
    m["hard_blockers"] = []                                   # the blocker dropped after the approval
    assert not v2.governance(m, tmp_path / "a.jsonl", tmp_path / "repo", approver)["approved"]


def test_readiness_approve_is_human_only_and_records_the_digest_of_the_checkout(tmp_path, approver, monkeypatch, capsys):
    """The CLI computes the digest from the checkout it runs in, and an agent process is refused."""
    from nu_sdlc import cli
    (approver / "scripts").mkdir()
    (approver / "scripts" / "readiness_v2.py").write_bytes((ROOT / "scripts" / "readiness_v2.py").read_bytes())
    (approver / "docs" / "platform").mkdir(parents=True)
    m = _qualifying()
    (approver / "docs" / "platform" / "readiness.json").write_text(json.dumps(m))
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(approver), "readiness", "approve"])
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["--root", str(approver), "readiness", "approve"]) == 0
    digest = v2.governance_digest(m, approver)
    assert json.loads(capsys.readouterr().out)["approved"] == f"governance={digest}"
    assert v2.governance(m, tmp_path / "a.jsonl", approver)["approved"]


def test_a_blocker_status_field_in_the_matrix_is_ignored():
    """Attack: write `holds: true` on a failing blocker; only its tests decide."""
    m = _matrix(blockers=[{"id": "HB", "text": "t", "tests": ["f"], "holds": True}])
    out = readiness.score(m, {**PASS, "f": "failed"})
    assert [b["holds"] for b in out["hard_blockers"]] == [False]


def test_a_failing_hard_blocker_is_not_qualified_even_at_a_high_score():
    m = _matrix(blockers=[{"id": "HB", "text": "t", "tests": ["f"]}])
    m["qualification"] = {"version": "t", "scopes": {"core": {"dimensions": ["D"]}}}
    out = _v2(m, {**PASS, "f": "failed"}, frozenset({"V1"}))
    assert out["score"] == 100
    assert out["qualification"]["core"] == {"status": "NOT QUALIFIED", "score": 100, "failing": ["HB"],
                                            "reasons": ["hard blocker HB fails"]}


def test_a_critical_criterion_under_its_minimum_is_not_qualified():
    m = _matrix()
    m["dimensions"][0]["criteria"].append({"id": "S5", "state": "designed"})
    m["qualification"] = {"version": "t", "scopes": {
        "sec": {"dimensions": ["D"], "critical": {"S5": 3}},
        "floor": {"dimensions": ["D"], "min_dimension_level": {"D": 2}},
        "ok": {"dimensions": ["D"], "critical": {"V1": 4}}}}
    q = _v2(m, PASS)["qualification"]
    assert q["sec"]["status"] == "NOT QUALIFIED" and q["sec"]["reasons"] == ["critical S5 is at level 1, needs 3"]
    assert q["floor"]["status"] == "NOT QUALIFIED" and q["ok"]["status"] == "QUALIFIED"


def test_the_shipped_matrix_qualifies_nothing_and_does_not_assess_runtime():
    m = _shipped()
    out = _v2(m, _here(m))
    q = out["qualification"]
    assert q["runtime-platform"]["status"] == "not assessed" and q["runtime-platform"]["score"] is None
    assert q["core-sdlc"]["status"] == q["security-enforcement"]["status"] == "NOT QUALIFIED"
    assert "HB3" in q["security-enforcement"]["failing"]
    assert "Security and trust boundaries" in q["security-enforcement"]["failing"]   # S5 at 2 until a second user
    assert out["score"] == 79 and not any(r["level"] == 5 for r in out["criteria"])   # D4 live evidence: level 4
    assert {r["reviewer"] for r in out["criteria"]} == {"unreviewed"}
    assert "deployment" in q["security-enforcement"]["failing"]                       # P5: no gov or deploy given
    s = out["sensitivity"]                     # P8: the 5 universal criteria are out of both weightings
    assert s["criterion_weighted"] == 79.07 and s["dimension_weighted"] == 79.37
    assert "U1" not in {p["id"] for p in s["per_criterion"]}
    for c in (c for d in m["dimensions"] for c in d["criteria"] if c["id"] == "V1"):
        c["evidence_class"] = "E2"             # so the P7 floor does not already fail V1's gate
    v1_row = next(p for p in _v2(m, _here(m))["sensitivity"]["per_criterion"] if p["id"] == "V1")
    assert v1_row["down"]["gate_changes"] == ["core-sdlc +V1"]
