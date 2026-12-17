"""Level-5 instrumentation for E1: every `nu-sdlc next` decision, work or a stop with its reason, is one
event under the reserved name, held to the documented exit code and to the files read again
(`check=ok|mismatch`), bounded to one identical note a minute; `nu-sdlc log` refuses a copy of one."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import artifacts, claims, cli, loop, memory

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["E1"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


def decisions(repo):
    return [e for e in memory.read_events(repo, stage="loop")
            if e["agent"] == "nu-sdlc" and e["note"].startswith((loop.NEXT_WORK_NOTE, loop.NEXT_STOP_NOTE))]


def nxt(repo, *extra):
    return cli.main(["--root", str(repo), "next", *extra])


@pytest.fixture
def epic(repo):
    return artifacts.new_artifact(repo, "epic", "Add refunds").id


def _story(repo, epic, title="S"):
    return artifacts.new_artifact(repo, "story", title, fields={"Epic": epic, "Tier": "autonomous"},
                                  acs=[("G W T", "shell true")]).id


def test_e1_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"
    assert (CONTRACT["declared"], CONTRACT["window_start"]) == ("2026-12-11", "2027-01-01")
    assert CONTRACT["opportunity"]["agent"] == "nu-sdlc" and CONTRACT["failure"] == {"note_token": "check=mismatch"}


def test_work_handed_out_is_one_observed_event(repo, epic):
    sid = _story(repo, epic)
    assert nxt(repo) == loop.EXIT_WORK
    [e] = decisions(repo)
    assert e["note"] == f"next work rc=0 stories=1 first={sid} claimant=- check=ok"
    assert e["artifact_id"] == sid and e["outcome"] == "info" and counted(e) == "observed"


def test_parallel_work_names_the_claimant_and_is_held_to_its_leases(repo, epic):
    a = _story(repo, epic, "A")
    assert nxt(repo, "--parallel", "2", "--claimant", "w1") == loop.EXIT_WORK
    [e] = decisions(repo)
    assert e["note"] == f"next work rc=0 stories=1 first={a} claimant=w1 check=ok" and counted(e) == "observed"
    assert claims.active(repo)[a]["claimant"] == "w1"


def test_a_stop_is_one_observed_event_with_its_reason_and_exit_code(repo):
    assert nxt(repo) == loop.EXIT_ALL_DONE
    [e] = decisions(repo)
    assert e["note"] == "next stop reason=no-stories rc=4 claimant=- check=ok" and e["artifact_id"] == ""
    assert counted(e) == "observed"


def test_a_claimed_stop_is_checked_against_the_live_leases(repo, epic):
    _story(repo, epic)
    assert nxt(repo, "--parallel", "1", "--claimant", "w1") == loop.EXIT_WORK
    assert nxt(repo, "--parallel", "1", "--claimant", "w2") == loop.EXIT_CLAIMED
    stop = [e for e in decisions(repo) if e["note"].startswith(loop.NEXT_STOP_NOTE)]
    assert [e["note"] for e in stop] == ["next stop reason=claimed rc=6 claimant=w2 check=ok"]


def test_the_no_human_stop_is_on_record(repo, epic, monkeypatch):
    monkeypatch.setattr(cli, "no_human_yet", lambda root: {"action": "stop", "reason": "no human is enrolled"})
    assert nxt(repo) == loop.EXIT_AWAITING_HUMAN
    [e] = decisions(repo)
    assert e["note"] == "next stop reason=no-human rc=3 claimant=- check=ok" and counted(e) == "observed"


@pytest.mark.parametrize("rc,out,reason", [
    (loop.EXIT_WORK, {"action": "stop", "reason": "all-done"}, None),              # wrong exit for the reason
    (loop.EXIT_ALL_DONE, {"action": "stop", "reason": "all-done"}, None),          # all-done, a story still open
    (loop.EXIT_CLAIMED, {"action": "stop", "reason": "claimed"}, None),            # claimed, no live lease
    (loop.EXIT_AWAITING_HUMAN, {"action": "stop", "reason": "made-up"}, None),     # no documented exit
    (loop.EXIT_WORK, {"action": "work", "story": "US-9999"}, None),                # a story that does not exist
])
def test_a_decision_that_does_not_hold_is_a_failure(repo, epic, rc, out, reason):
    _story(repo, epic)
    loop.log_next_decision(repo, rc, out, None, reason)
    [e] = decisions(repo)
    assert e["note"].endswith(" check=mismatch") and counted(e) == "failed"


def test_parallel_work_not_leased_to_the_claimant_is_a_failure(repo, epic):
    sid = _story(repo, epic)
    loop.log_next_decision(repo, loop.EXIT_WORK, {"action": "work", "stories": [{"story": sid}]}, "w1")
    [e] = decisions(repo)
    assert e["note"] == f"next work rc=0 stories=1 first={sid} claimant=w1 check=mismatch" and counted(e) == "failed"


def test_a_closed_story_handed_out_is_a_failure(repo, epic):
    sid = _story(repo, epic)
    artifacts.set_field(artifacts.find(repo, sid), "Status", "Done")
    loop.log_next_decision(repo, loop.EXIT_WORK, {"action": "work", "story": sid}, None)
    [e] = decisions(repo)
    assert counted(e) == "failed"


def test_a_check_that_cannot_run_fails_closed(repo, epic, monkeypatch):
    sid = _story(repo, epic)
    monkeypatch.setattr(loop, "load_all", lambda *a, **k: (_ for _ in ()).throw(OSError("unreadable")))
    loop.log_next_decision(repo, loop.EXIT_WORK, {"action": "work", "story": sid}, None)
    [e] = decisions(repo)
    assert e["note"].endswith(" check=mismatch") and counted(e) == "failed"


def test_polling_a_stop_is_bounded(repo):
    for _ in range(5):
        assert nxt(repo) == loop.EXIT_ALL_DONE
    assert len(decisions(repo)) == 1


def test_a_record_that_cannot_be_written_never_changes_the_decision(repo, epic, monkeypatch):
    sid = _story(repo, epic)

    def broken(*a, **k):
        raise OSError("read-only ledger")
    monkeypatch.setattr(memory, "log_refusal", broken)
    assert nxt(repo) == loop.EXIT_WORK                 # the story is still handed out
    assert not decisions(repo) and sid in {e["artifact_id"] for e in memory.read_events(repo, stage="loop")}


@pytest.mark.parametrize("note", ["next work rc=0 stories=1 first=US-0001 claimant=- check=ok",
                                  "next stop reason=all-done rc=4 claimant=- check=ok", "next work rc=",
                                  "next stop reason="])
@pytest.mark.parametrize("agent", ["nu-developer", "w1"])
def test_log_refuses_a_forged_next_decision(repo, note, agent):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="a `next` decision"):
        cli.main(["--root", str(repo), "log", "loop", agent, "", "info", "--note", note])
    assert len(memory.read_events(repo)) == before
