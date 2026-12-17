"""Level-5 instrumentation for U1, R1, R3, R5, E1, E3 and E5: at each decision point the CLI writes one
event under the reserved name, success and failure alike, refusals included (IG2), and each event is
what the proposed contract's selectors count (docs/audit-100-readiness/level5-contracts.proposed.json).
`nu-sdlc log` refuses a note that starts like one of them, under any name."""
import importlib.util
import json
from pathlib import Path

import pytest

import time

from nu_sdlc import artifacts, claims, cli, interview, loop, memory, stages
from test_graph import plan_ui  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def cli_events(repo, prefix, aid=None):
    return [e for e in memory.read_events(repo, artifact_id=aid)
            if e["agent"] == "nu-sdlc" and e["note"].startswith(prefix)]


def counted(cid, event):
    """'observed', 'failed' or None (not an opportunity), as evidence_snapshot._classify sorts it."""
    c = CONTRACTS[cid]
    if not es._matches(c["opportunity"], event):
        return None
    if es._matches(c["failure"], event) or not es._matches(c["observation"], event):
        return "failed"
    return "observed"


def log(repo, note, agent="nu-developer", stage="loop", aid=""):
    return cli.main(["--root", str(repo), "log", stage, agent, aid, "info", "--note", note])


def _broken_write(*a, **k):
    raise OSError("read-only ledger")


@pytest.mark.parametrize("cid", ["R1", "R3", "E5"])
def test_the_instrumented_contracts_are_measurable_and_still_only_proposed(cid):
    c = CONTRACTS[cid]
    assert c["measurable"] is True and c["status"] == "proposed"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"]["agent"] == "nu-sdlc" and c["failure"] and c["observation"]


# ---------- R1: every interview close, refused or not, held to the read-back on record ----------

@pytest.fixture
def epic(repo):
    return artifacts.new_artifact(repo, "epic", "Add refunds").id


def _answer_all(repo, epic):
    for area in interview.AREAS:
        interview.record(repo, epic, area, f"What about {area}?", f"answer for {area}")


def test_r1_a_close_after_the_read_back_is_observed(repo, epic):
    _answer_all(repo, epic)
    interview.human_turn(repo)
    interview.confirm(repo, epic, by="Fayaz")
    interview.close(repo, epic)
    [e] = cli_events(repo, "interview close", epic)
    assert e["note"].startswith("interview closed: ") and counted("R1", e) == "observed"
    assert not cli_events(repo, interview.CLOSE_UNCONFIRMED_NOTE)


@pytest.mark.parametrize("confirm", [False, True])
def test_r1_a_refused_close_is_on_record_under_the_reserved_name(repo, epic, confirm):
    if confirm:
        _answer_all(repo, epic)
    with pytest.raises(SystemExit, match="cannot close the interview"):
        interview.close(repo, epic)
    [e] = cli_events(repo, interview.CLOSE_REFUSED_NOTE, epic)
    reason = "unconfirmed" if confirm else "open"
    assert e["note"].startswith(f"interview close refused reason={reason} ") and e["stage"] == "01-clarify"
    assert counted("R1", e) == "observed"


def test_r1_a_refusal_whose_record_fails_still_refuses(repo, epic, monkeypatch):
    monkeypatch.setattr(memory, "log_event", _broken_write)
    with pytest.raises(SystemExit, match="cannot close the interview"):
        interview.close(repo, epic)


def test_r1_a_close_the_ledger_shows_no_read_back_for_is_the_failure(repo, epic):
    _answer_all(repo, epic)
    interview._append(repo, epic, {"kind": "confirm", "by": "someone", "date": "2026-12-16"})   # by hand
    interview.close(repo, epic)
    [e] = cli_events(repo, interview.CLOSE_UNCONFIRMED_NOTE, epic)
    assert e["note"] == "interview close unconfirmed by=ledger" and counted("R1", e) == "failed"


@pytest.mark.parametrize("note", ["interview close refused reason=open open=0", "interview close unconfirmed by=ledger",
                                  "interview close refused"])
@pytest.mark.parametrize("agent", ["nu-interviewer", "nu-developer"])
def test_r1_log_refuses_a_copy_of_the_close_records(repo, epic, note, agent):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="nu-sdlc interview"):
        log(repo, note, agent=agent, stage="01-clarify", aid=epic)
    assert len(memory.read_events(repo)) == before


# ---------- R3: every graph verdict on an epic, a refusal too ----------

def _graph(repo, tmp_path, plan, epic=None, *extra):
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan))
    return cli.main(["--root", str(repo), "graph", str(f), *(["--epic", epic] if epic else []), *extra])


def _self_review():
    bad = plan_ui()
    bad["tasks"][0]["agent"] = "nu-code-reviewer"
    return bad


def test_r3_a_passing_graph_is_observed(repo, tmp_path, epic):
    assert _graph(repo, tmp_path, plan_ui(), epic) == 0
    [e] = cli_events(repo, "graph ", epic)
    assert e["note"].startswith("graph validated sha256=") and e["stage"] == "loop" and counted("R3", e) == "observed"


def test_r3_a_refused_graph_is_on_record_with_its_reason(repo, tmp_path, epic):
    assert _graph(repo, tmp_path, _self_review(), epic) == 1
    [e] = cli_events(repo, stages.GRAPH_REFUSED_NOTE, epic)
    assert e["note"].startswith("graph refused reason=capability,review errors=2 ") and counted("R3", e) == "observed"
    assert _graph(repo, tmp_path, _self_review()) == 1                    # no epic: a dry run, nothing written
    assert len(cli_events(repo, "graph ")) == 1


def test_r3_a_refused_graph_whose_record_fails_is_still_refused(repo, tmp_path, epic, monkeypatch):
    monkeypatch.setattr(memory, "log_event", _broken_write)
    assert _graph(repo, tmp_path, _self_review(), epic) == 1


def test_r3_the_plan_record_writes_the_verdict_too(repo, tmp_path, epic):
    assert _graph(repo, tmp_path, _self_review(), epic, "--record") == 1
    [e] = cli_events(repo, "graph ", epic)
    assert e["note"].split()[2] == "reason=capability,review,stage-plan" and counted("R3", e) == "observed"


def test_r3_a_refused_graph_that_passes_later_under_a_looser_policy_is_the_failure(repo, tmp_path, epic, monkeypatch):
    seats = loop.load_seats
    monkeypatch.setattr(loop, "load_seats", lambda root: {"one": ["nu-frontend-engineer", "nu-code-reviewer"]})
    assert _graph(repo, tmp_path, plan_ui(), epic) == 1                   # same seat: refused
    monkeypatch.setattr(loop, "load_seats", seats)
    assert _graph(repo, tmp_path, plan_ui(), epic) == 0                   # the seats loosened: the same graph passes
    [e] = cli_events(repo, stages.GRAPH_REPASS_NOTE, epic)
    assert e["note"].endswith(" policy=changed") and counted("R3", e) == "failed"


def test_r3_graph_reasons_classify_every_validation_error():
    assert stages.graph_reasons(["tasks T1 and T2 depend on each other in a cycle",
                                 "task T3: nu-code-reviewer would review its own work (T1)"]) == "cycle,review"
    assert stages.graph_reasons(["a stage the registry does not know"]) == "stage-plan"


@pytest.mark.parametrize("note", ["graph validated sha256=x tasks=1 min_tier=autonomous",
                                  "graph refused reason=review errors=1", "graph passed after refusal policy=same",
                                  "graph refusedish"])
def test_r3_log_refuses_a_copy_of_a_graph_verdict(repo, epic, note):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="graph verdict"):
        log(repo, note, aid=epic)
    assert len(memory.read_events(repo)) == before


# ---------- E5: every `log --claimant` write, held to the lease ----------

@pytest.fixture
def sid(repo, epic):
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": epic, "Tier": "autonomous"}, acs=[("G W T", "shell true")])
    return s.id


def _grant(repo, sid, who, now=None):
    claims.record_grants(repo, claims.add(repo, [sid], who, now=now), who)


def _write(repo, sid, who):
    return cli.main(["--root", str(repo), "log", "10-implementation", "nu-developer", sid, "info", "--claimant", who])


def test_e5_a_write_under_the_live_lease_is_observed(repo, sid):
    _grant(repo, sid, "w1")
    assert _write(repo, sid, "w1") == 0
    [e] = cli_events(repo, "fenced write", sid)
    assert e["note"] == "fenced write allowed by=w1" and e["stage"] == "loop" and counted("E5", e) == "observed"
    assert counted("E2", e) is None                                        # E2 counts the lease, not the write


def test_e5_a_late_write_is_refused_on_record_apart_from_the_claim_refusal(repo, sid):
    _grant(repo, sid, "w1", now=time.time() - 3 * 3600)                    # w1's lease expired
    _grant(repo, sid, "w2")
    with pytest.raises(SystemExit, match="claimed by w2, not w1"):
        _write(repo, sid, "w1")
    [e] = cli_events(repo, "fenced write", sid)
    assert e["note"] == "fenced write refused by=w1 holder=w2" and counted("E5", e) == "observed"
    [c] = cli_events(repo, "claim refused", sid)
    assert counted("E5", c) is None and counted("E2", c) == "observed"     # two contracts, two prefixes


def test_e5_a_refusal_whose_record_fails_still_refuses(repo, sid, monkeypatch):
    monkeypatch.setattr(memory, "log_event", _broken_write)
    with pytest.raises(SystemExit, match="holds no live claim"):
        _write(repo, sid, "w1")


def test_e5_a_write_allowed_while_the_ledger_shows_another_holder_is_the_failure(repo, sid):
    _grant(repo, sid, "w2")
    claims.add(repo, [sid], "w1")                       # the claims file rewritten to w1, with no grant on record
    assert _write(repo, sid, "w1") == 0
    [ok, leak] = cli_events(repo, "fenced write", sid)
    assert counted("E5", ok) == "observed"
    assert leak["note"] == "fenced write leaked by=w1 holder=w2" and counted("E5", leak) == "failed"


@pytest.mark.parametrize("note", ["fenced write allowed by=w1", "fenced write refused by=w1 holder=w2",
                                  "fenced write leaked by=w1 holder=none", "fenced write refusedx"])
def test_e5_log_refuses_a_copy_of_a_fenced_write_record(repo, sid, note):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="fenced write"):
        log(repo, note, aid=sid)
    assert len(memory.read_events(repo)) == before
