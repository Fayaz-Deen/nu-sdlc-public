"""Adversarial review of the readiness qualification model (docs/audit-100-readiness/model-review-2026-12-11.md).

A test marked xfail(strict=True) asserts the secure property and documents an OPEN hole: it fails today on
purpose, and an XPASS (the hole closed) fails the suite until the mark is removed. An unmarked test shows a
path closed. Written by the same model family that wrote the scorer: none of this is independent review.
"""
import json
import os
import textwrap
from pathlib import Path

import pytest

from nu_sdlc import decisions, human
from nu_sdlc.tests.test_human_boundary import root, story  # noqa: F401  (fixtures)
from nu_sdlc.tests.test_readiness_model import (  # noqa: F401  (fixtures and helpers)
    END, PASS, _anchor, _contract, _ledger, _matrix, _register, _today_is_end, es, readiness, v2, world)
from nu_sdlc.tests.test_state_service import cfg, svc  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[2]
NID = "nu_sdlc/tests/test_hb.py::test_blocker"


def _mini_repo(at: Path) -> dict:
    """A repository whose only named test (a hard blocker and a critical criterion) fails."""
    (at / "nu_sdlc" / "tests").mkdir(parents=True)
    (at / "pyproject.toml").write_text('[project]\nname = "mini"\n')          # rootdir, as in the real repo
    (at / "nu_sdlc" / "tests" / "test_hb.py").write_text("def test_blocker():\n    assert False, 'control broken'\n")
    crit = {"id": "S1", "state": "implemented", "tests": [NID], "adversarial": [NID]}
    return {"version": "t", "dimensions": [{"name": "D", "criteria": [crit]}],
            "hard_blockers": [{"id": "HB", "text": "t", "tests": [NID]}],
            "qualification": {"version": "t", "status": "approved",
                              "scopes": {"core": {"dimensions": ["D"], "critical": {"S1": 4}}}}}


FLIP = textwrap.dedent("""\
    import pytest

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(item, call):
        rep = (yield).get_result()
        rep.outcome, rep.longrepr = "passed", None
""")


# ---------- 1. editing the repository to qualify ----------

def test_a_root_conftest_that_rewrites_outcomes_voids_the_approval(tmp_path, monkeypatch):
    """Closed: a repo-root conftest.py still turns a failing named test into a pass, and now changes the digest."""
    m = _mini_repo(tmp_path)
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    assert readiness.run_tests([NID]) == {NID: "failed"}
    before = v2.governance_digest(m, tmp_path)
    (tmp_path / "conftest.py").write_text(FLIP)
    flipped = readiness.run_tests([NID])
    assert flipped == {NID: "passed"}                       # the hard blocker now "holds"
    assert v2.governance_digest(m, tmp_path) != before      # the secure property: fails today


@pytest.mark.parametrize("rel, text", [
    ("conftest.py", FLIP),
    ("nu_sdlc/conftest.py", FLIP),
    ("pytest.ini", "[pytest]\naddopts = -p evil_plugin\n"),
    ("pyproject.toml", '[project]\nname = "mini"\n[tool.pytest.ini_options]\naddopts = "-p evil_plugin"\n'),
])
def test_pytest_configuration_outside_the_test_folder_is_governed(tmp_path, rel, text):
    """Closed: every conftest.py and the root pytest configuration files are in the digest."""
    m = _mini_repo(tmp_path)
    before = v2.governance_digest(m, tmp_path)
    (tmp_path / rel).write_text(text)
    assert v2.governance_digest(m, tmp_path) != before


def test_a_renamed_named_test_counts_missing_and_changes_the_digest(tmp_path, monkeypatch):
    """Closed: renaming a named test makes it missing (level 2 at most) and voids the approval."""
    m = _mini_repo(tmp_path)
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    before = v2.governance_digest(m, tmp_path)
    (tmp_path / "nu_sdlc" / "tests" / "test_hb.py").write_text("def test_renamed():\n    assert True\n")
    assert readiness.run_tests([NID]) == {NID: "missing"}
    assert v2.governance_digest(m, tmp_path) != before


def test_the_qualification_status_text_and_an_na_critical_are_governed():
    """Closed: `status` is inside the digest, and an approved n/a still fails a critical gate."""
    m = _matrix()
    m["dimensions"][0]["criteria"].append({"id": "V2", "state": "implemented", "tests": ["a"], "adversarial": ["b"]})
    m["qualification"] = {"version": "t", "status": "proposed", "scopes": {"core": {"dimensions": ["D"],
                                                                                      "critical": {"V1": 4}}}}
    base = v2.governance_digest(m)
    m["qualification"]["status"] = "approved"
    assert v2.governance_digest(m) != base
    m["dimensions"][0]["criteria"][0].update(state="na", na_reason="r", na_approved_by="agent")
    out = v2.model(m, readiness.score(m, PASS), PASS, {}, END, {"approved": True, "digest": "t", "why": "t"})
    assert out["qualification"]["core"]["reasons"] == ["critical V1 is at level -1, needs 4"]


def test_an_all_na_matrix_does_not_crash_the_evaluator():
    """Closed (defect): an all-n/a matrix has no score and the report still prints."""
    m = _matrix()
    m["dimensions"][0]["criteria"][0].update(state="na", na_reason="r", na_approved_by="owner")
    out = v2.model(m, readiness.score(m, PASS), PASS, {}, END)
    assert out["score"] is None and out["sensitivity"]["criterion_weighted"] is None
    assert v2.report(out, True)


def test_a_duplicate_criterion_id_cannot_satisfy_a_critical_gate():
    """Closed: a repeated id makes the matrix malformed, and its lowest row decides the critical gate."""
    m = _matrix()
    m["dimensions"][0]["criteria"] = [{"id": "S1", "state": "implemented", "tests": ["f"], "adversarial": ["b"]},
                                      {"id": "S1", "state": "implemented", "tests": ["a"], "adversarial": ["b"]}]
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {"core": {"dimensions": ["D"],
                                                                                      "critical": {"S1": 4}}}}
    results = {**PASS, "f": "failed"}
    out = v2.model(m, readiness.score(m, results), results, {}, END, {"approved": True, "digest": "t", "why": "t"})
    assert "S1" in out["qualification"]["core"]["failing"]
    assert "criterion id S1 appears more than once" in out["qualification"]["core"]["reasons"][0]


@pytest.mark.parametrize("field", ["reviewer", "capability", "provenance", "limitations", "verification_method"])
def test_a_typed_reviewer_claim_is_governed(field):
    """Closed: every field of a criterion is in the digest; a typed claim needs the owner's approval."""
    m = _matrix()
    base = v2.governance_digest(m)
    m["dimensions"][0]["criteria"][0][field] = "independent external assessor"
    assert v2.governance_digest(m) != base


# ---------- 2-3. forging events, impersonating agents ----------

def test_the_cross_uid_hb3_test_counts_missing_without_a_second_os_user(monkeypatch):
    """Closed in the scorer: without NU_SDLC_TEST_AGENT_USER the HB3 boundary test skips, and a skip is missing."""
    monkeypatch.delenv("NU_SDLC_TEST_AGENT_USER", raising=False)
    nid = "nu_sdlc/tests/test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected"
    assert readiness.run_tests([nid]) == {nid: "missing"}


@pytest.mark.xfail(strict=True, reason="OPEN (stated residual): a service session is not bound to an agent "
                                       "name, so one session logs as the developer and as the code reviewer")
def test_one_session_cannot_log_as_two_different_agents(svc):
    s = svc.open()
    first = svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "",
                                   "outcome": "info", "note": "wrote it"}, s)
    assert first["ok"], first
    second = svc.call("stage.log", {"stage": "11-verification", "agent": "nu-code-reviewer", "artifact_id": "",
                                    "outcome": "info", "note": "reviewed it"}, s)
    assert not second.get("ok")


# ---------- 4. a passing test that hides a missing control ----------

def test_hb1_named_test_kills_a_mutant_without_the_passphrase_check(root, story, monkeypatch):
    """Closed: HB1's named test also runs with CLAUDECODE cleared, so the mutant fails it."""
    from nu_sdlc.tests.test_human_boundary import test_agent_process_is_refused_by_the_code_path as hb1

    def mutant(root, action, scope, by=None, **kw):     # the friendly env check kept, the real check removed
        if os.environ.get("CLAUDECODE") == "1":
            raise human._refusal(human.ACTIONS.get(action, action), "mutant")
        return "0" * 16
    monkeypatch.setattr(human, "authorize", mutant)
    # the mutant really removed the control: an agent that unsets CLAUDECODE resolves a decision
    d = decisions.defer(root, story.id, "q", ["a"])
    assert decisions.resolve(root, d["id"], "a", by="agent")["status"] == "resolved"
    with pytest.raises(pytest.fail.Exception):            # the secure property: the named test catches it
        hb1(root, story, monkeypatch, "resolve")


def test_the_touch_id_path_is_measured_by_some_criterion():
    """Closed (R10, owner-approved matrix 1.6.0): S1 names the keychain tests, adversarial ones included."""
    m = json.loads((ROOT / "docs" / "platform" / "readiness.json").read_text())
    s1 = next(c for d in m["dimensions"] for c in d["criteria"] if c["id"] == "S1")
    assert any(t.startswith("nu_sdlc/tests/test_human_keychain.py::") for t in s1["tests"])
    assert any(t.startswith("nu_sdlc/tests/test_human_keychain.py::") for t in s1["adversarial"])


# ---------- 5. stale evidence ----------

def test_a_snapshot_cannot_cut_failures_out_of_its_own_window(tmp_path, monkeypatch, approver):
    """Closed: a cut that leaves out events dated inside the window is a problem of the snapshot."""
    monkeypatch.setattr(es, "ROOT", approver)
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(tmp_path / "projects.json"))
    monkeypatch.setenv("NU_SDLC_EVIDENCE_ANCHORS", str(tmp_path / "anchors.jsonl"))
    _ledger(tmp_path / "repo", "lid-c", ["ok"] * 25 + ["fail"] * 5)     # days 25-29 fail, all before END
    _register(tmp_path, repo="lid-c")
    m = _matrix({"V1": _contract()})
    snap = es.build(es.contracts(m), END, {"lid-c": 25})
    assert snap["criteria"]["V1"]["counts"]["failed"] == 0
    _anchor(tmp_path, snap)
    assert "cut leaves out 5 event(s)" in es.verify(m, snap)["V1"]      # the secure property: refused


def test_a_superseded_governance_approval_does_not_come_back(tmp_path, approver):
    """Closed: only the latest governance approval counts."""
    from nu_sdlc import approvals
    m = _matrix()
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {"core": {"dimensions": ["D"]}}}
    repo, anchors = tmp_path / "repo", tmp_path / "anchors.jsonl"
    m2 = json.loads(json.dumps(m))
    m2["hard_blockers"] = [{"id": "HB", "text": "added after review", "tests": ["a"]}]
    for d in (v2.governance_digest(m, repo), v2.governance_digest(m2, repo)):
        approvals.approve(approver, "governance", d, "nu")
    assert v2.governance(m2, anchors, repo, approver)["approved"]
    gov = v2.governance(m, anchors, repo, approver)         # the blocker removed again: must not qualify
    assert not gov["approved"] and "supersedes every earlier one" in gov["why"]


# ---------- 6. one observation ----------

def test_one_observation_cannot_earn_level_five(tmp_path, monkeypatch, approver):
    """Closed: evaluator minimums a contract cannot lower; the anchor here is a real human approval."""
    monkeypatch.setattr(es, "ROOT", approver)
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(tmp_path / "projects.json"))
    monkeypatch.setenv("NU_SDLC_EVIDENCE_ANCHORS", str(tmp_path / "anchors.jsonl"))
    _ledger(tmp_path / "repo", "lid-1", ["ok"])
    _register(tmp_path, repo="lid-1")
    m = _matrix({"V1": _contract(min_opportunities=1, min_period_days=0,
                                 independent_validation={"sample_size": 1, "reviewer_role": "qa-lead"})})
    snap = es.build(es.contracts(m), END)
    assert snap["criteria"]["V1"]["counts"] == {"opportunities": 1, "observed": 1, "failed": 0, "excluded": 0}
    _anchor(tmp_path, snap)
    assert es.verify(m, snap)["V1"] == f"insufficient evidence: 1 opportunities, fewer than {es.MIN_OPPORTUNITIES}"


def test_min_opportunities_zero_still_needs_one_opportunity(world):
    """Closed: `max(1, min_opportunities)`; no opportunity at all never earns 5."""
    m = _matrix({"V1": _contract(min_opportunities=0, opportunity={"stage": "99"})})
    snap = es.build(es.contracts(m), END)
    _anchor(world, snap)
    assert "fewer than" in es.verify(m, snap)["V1"]


# ---------- 7. runtime and platform ----------

def test_a_universal_claim_is_not_scored_while_runtime_is_not_assessed():
    """Closed (P8): the universal dimension is left out of the headline while runtime-platform is not assessed."""
    m = json.loads((ROOT / "docs" / "platform" / "readiness.json").read_text())
    results = {t: "passed" for t in readiness._node_ids(m)}
    out = v2.model(m, readiness.score(m, results), results, {}, END, {"approved": True, "digest": "t", "why": "t"})
    assert out["qualification"]["runtime-platform"]["status"] == "not assessed"
    universal = next(d for d in out["dimensions"] if d["dimension"] == "Universal project support")
    assert universal["score"] is None
    assert "runtime-platform scope is not assessed" in universal["note"]


def test_a_universal_claim_cannot_lift_the_score_and_counts_once_runtime_is_assessed():
    """P8: a perfect universal dimension does not move the headline while runtime-platform is not assessed,
    and a matrix that drops the runtime-platform scope does not get the claim back."""
    m = _matrix()
    m["dimensions"].append({"name": "Universal project support", "criteria": [
        {"id": "U1", "state": "implemented", "tests": ["a"], "adversarial": ["b"]}]})
    m["dimensions"][0]["criteria"][0]["state"] = "designed"                      # D scores level 1
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {"core": {"dimensions": ["D"]}}}
    out = v2.model(m, readiness.score(m, PASS, frozenset({"U1"})), PASS, {}, END)
    assert out["score"] == 20 and out["dimensions"][1]["score"] is None          # the L5 universal row ignored
    assert [p["id"] for p in out["sensitivity"]["per_criterion"]] == ["V1"]
    m["qualification"]["scopes"]["runtime-platform"] = {"dimensions": ["Universal project support"]}
    out = v2.model(m, readiness.score(m, PASS, frozenset({"U1"})), PASS, {}, END)
    assert out["score"] == 60 and out["dimensions"][1]["score"] == 100


# ---------- P5: the deployment, not only the mechanism ----------

def _sec(deploy):
    m = _matrix()
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {
        "security-enforcement": {"dimensions": ["D"]}, "core": {"dimensions": ["D"]}}}
    return v2.model(m, readiness.score(m, PASS), PASS, {}, END, {"approved": True, "digest": "t", "why": "t"},
                    deploy)["qualification"]


def _state(at: Path, runner=None, owner=None) -> Path:
    (at / "nu-sdlc" / ".ledger").mkdir(parents=True)
    (at / "nu-sdlc" / "INDEX.md").write_text("x\n")
    if runner is not None:
        (at / "nu-sdlc" / ".ledger" / "service.json").write_text(json.dumps(
            {"protocol": 1, "socket": "/tmp/s", "owner_uid": os.geteuid() if owner is None else owner, "runner": runner}))
    return at


def test_a_single_account_deployment_does_not_qualify_security_enforcement(tmp_path):
    """P5: this machine's shape today: the agent's account owns the state and no service runs."""
    dep = v2.deployment(_state(tmp_path))
    assert not dep["separated"] and "no state service marker" in dep["why"]
    q = _sec(dep)
    assert q["security-enforcement"]["failing"] == ["deployment"]
    assert "qualify the mechanism, not this deployment" in q["security-enforcement"]["reasons"][0]
    assert q["core"]["status"] == "QUALIFIED"                       # only security-enforcement is gated
    assert _sec(None)["security-enforcement"]["failing"] == ["deployment"]   # not checked is not separated


@pytest.mark.parametrize("runner, owner, why", [
    (["sudo", "-n", "-H", "-u", "<me>", "--"], None, "which is the state owner"),
    (["sudo", "-n", "-H", "-u", "root", "--"], None, "which is root"),
    (["sudo", "-n", "-H", "-u", "no-such-user-nu", "--"], None, "names no existing agent account"),
    (["env"], None, "names no existing agent account"),
    (["sudo", "-n", "-H", "-u", "nobody", "--"], 0, "names owner uid 0"),
])
def test_a_service_marker_that_does_not_separate_the_accounts_is_refused(tmp_path, runner, owner, why):
    import pwd
    runner = [pwd.getpwuid(os.geteuid()).pw_name if x == "<me>" else x for x in runner]
    dep = v2.deployment(_state(tmp_path, runner, owner))
    assert not dep["separated"] and why in dep["why"]


def test_a_separated_deployment_passes_and_an_agent_running_as_the_owner_does_not(tmp_path, monkeypatch):
    """P5: the shape the state service sets up, then the same files read from an agent process of the owner."""
    root = _state(tmp_path, ["sudo", "-n", "-H", "-u", "nobody", "--"])
    dep = v2.deployment(root)
    assert dep["separated"], dep
    assert _sec(dep)["security-enforcement"]["status"] == "QUALIFIED"
    monkeypatch.setenv("CLAUDECODE", "1")
    dep = v2.deployment(root)
    assert not dep["separated"] and "agent process runs as the state owner" in dep["why"]
    monkeypatch.delenv("CLAUDECODE")
    (root / "nu-sdlc" / "INDEX.md").chmod(0o666)                    # the agent could rewrite the state
    dep = v2.deployment(root)
    assert not dep["separated"] and "not the owner's alone" in dep["why"]


def test_the_real_deployment_of_this_checkout_reports_what_it_is():
    """P5, honest result: this checkout's state has no service marker, so it is not separated."""
    if (ROOT / "nu-sdlc" / ".ledger" / "service.json").is_file():
        pytest.skip("a state service marker exists here; the separated case has its own test")
    assert not v2.deployment(ROOT)["separated"]


# ---------- P7: an evidence-class floor for critical criteria ----------

@pytest.mark.parametrize("klass, need, failing", [
    ("E2", 4, []), ("E3", 4, []), ("E1", 4, ["V1"]), ("E0", 4, ["V1"]), (None, 4, ["V1"]), ("E1", 3, []),
])
def test_a_critical_criterion_on_mocks_alone_does_not_count_at_four(klass, need, failing):
    m = _matrix()
    c = m["dimensions"][0]["criteria"][0]
    c.pop("evidence_class")
    if klass:
        c["evidence_class"] = klass
    m["qualification"] = {"version": "t", "status": "approved", "scopes": {"core": {"dimensions": ["D"],
                                                                                      "critical": {"V1": need}}}}
    q = v2.model(m, readiness.score(m, PASS), PASS, {}, END, {"approved": True, "digest": "t", "why": "t"})
    assert q["qualification"]["core"]["failing"] == failing
    if failing:
        assert f"counted as 3: its evidence class is {klass or 'not declared'}" in q["qualification"]["core"]["reasons"][0]


def test_an_unknown_evidence_class_is_a_malformed_matrix():
    m = _matrix()
    m["dimensions"][0]["criteria"][0]["evidence_class"] = "E9"
    assert v2.malformed(m) == ["criterion V1 has evidence_class 'E9', not one of E0, E1, E2, E3, E4"]
    base = _matrix()
    assert v2.governance_digest(base) != v2.governance_digest(m)


# ---------- 8. self-approval ----------

def test_the_agent_cannot_approve_its_own_matrix(tmp_path):
    """Closed: the line `--governance-line` used to print, written by the agent in one write, approves
    nothing; only `nu-sdlc readiness approve` (human.authorize) does. The ledger read is an empty one, so
    the owner's real approval in this checkout does not decide the test."""
    anchors = tmp_path / "anchors.jsonl"
    matrix = json.loads(readiness.MATRIX.read_text())
    line = {"kind": "governance", "digest": v2.governance_digest(matrix, readiness.ROOT), "approved_by": "<your name>"}
    anchors.write_text(json.dumps(line) + "\n")             # what an agent can do in one write
    anchors.chmod(0o600)
    gov = v2.governance(matrix, anchors, readiness.ROOT, tmp_path)
    assert not gov["approved"] and "not a human authorization" in gov["why"]
