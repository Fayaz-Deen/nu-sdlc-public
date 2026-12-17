"""IG5: the interview's and the usage commands' own records go under the reserved name `nu-sdlc`, and
`nu-sdlc log` (an agent's own command) cannot write a copy of them under any name. So an evidence reader
that counts only records under the reserved name counts only what the CLI wrote."""
import pytest

from nu_sdlc import artifacts, cli, index, memory, usage
from nu_sdlc import interview

RUN_LOG = ('{"type": "result", "is_error": false, "total_cost_usd": 0.42, "duration_ms": 1500, '
           '"usage": {"input_tokens": 100, "output_tokens": 20}, "modelUsage": {"model-a": {}}}\n')


@pytest.fixture
def epic(repo):
    return artifacts.new_artifact(repo, "epic", "Add refunds").id


@pytest.fixture
def story(repo, epic):
    s = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    index.write(repo)
    return s.id


def _log(repo, *args):
    return cli.main(["--root", str(repo), "log", *args])


def _close_interview(repo, epic):
    for area in interview.AREAS:
        interview.record(repo, epic, area, f"What about {area}?", f"answer for {area}")
    interview.human_turn(repo)
    interview.confirm(repo, epic, by="Fayaz")
    interview.close(repo, epic)


def test_the_interview_records_go_under_the_reserved_name(repo, epic):
    _close_interview(repo, epic)
    events = memory.read_events(repo, stage=interview.STAGE, artifact_id=epic)
    assert [(e["agent"], e["outcome"], e["note"].split(" by ")[0].split(":")[0]) for e in events] == [
        ("nu-sdlc", "info", "read-back confirmed"), ("nu-sdlc", "ok", "interview closed")]


@pytest.mark.parametrize("agent", ["nu-interviewer", "nu-developer", "nu-sdlc-interviewer"])
@pytest.mark.parametrize("note", ["read-back confirmed by Fayaz", "interview closed: 8 answer(s), depth detailed",
                                  "interview depth minimal: areas scope"])
def test_log_refuses_a_copy_of_an_interview_record_under_any_name(repo, epic, agent, note):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="nu-sdlc interview"):
        _log(repo, "01-clarify", agent, epic, "info", "--note", note)
    with pytest.raises(SystemExit, match="nu-sdlc interview"):          # nor under another stage
        _log(repo, "02-brd", agent, epic, "deferred", "--note", note)
    assert len(memory.read_events(repo)) == before


def test_log_refuses_the_reserved_name_on_the_interview_stage(repo, epic):
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        _log(repo, "01-clarify", "nu-sdlc", epic, "info", "--note", "anything")


def test_the_interviewer_still_logs_its_own_events(repo, epic):
    assert _log(repo, "01-clarify", "nu-interviewer", epic, "started") == 0
    assert _log(repo, "01-clarify", "nu-interviewer", epic, "info", "--note", "batch 1 proposed") == 0
    assert [e["agent"] for e in memory.read_events(repo, stage="01-clarify")] == ["nu-interviewer"] * 2


def test_the_close_still_counts_for_the_interviewer_in_the_agent_statistics(repo, epic):
    _close_interview(repo, epic)
    perf = memory.performance(memory.read_events(repo))["by_agent"]
    assert perf["nu-interviewer"]["ok"] == 1 and "nu-sdlc" not in perf
    card = usage.scorecard(repo)["by_agent"]
    assert card["nu-interviewer"]["ok"] == 1 and "nu-sdlc" not in card


@pytest.mark.parametrize("note", ["usage model=m usd=0 source=provider", "run limit reset=1 log=x",
                                  "run unrecorded log=x", "anything"])
@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-supervisor"])
def test_log_refuses_the_usage_stage_under_any_name(repo, story, note, agent):
    with pytest.raises(SystemExit, match="usage stage is written by"):
        _log(repo, "usage", agent, story, "info", "--note", note)
    assert memory.read_events(repo, stage="usage") == []


def test_usage_record_refuses_the_reserved_name_from_any_caller(repo, story):
    with pytest.raises(SystemExit, match="kept for"):
        cli.main(["--root", str(repo), "usage", "record", story, "nu-sdlc", "--model", "m"])
    with pytest.raises(SystemExit, match="kept for"):
        usage.record(repo, story, "nu-sdlc", model="m", source="provider")    # the API, not only the CLI
    with pytest.raises(SystemExit, match="kept for"):
        usage.record(repo, story, "nu-developer", model="m", run_agent="nu-developer")
    assert memory.read_events(repo, stage="usage") == []


def _sup_log(repo, name):
    d = repo / "nu-sdlc" / ".ledger" / "supervisor"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(RUN_LOG)
    return d / name


def test_record_run_writes_provider_usage_under_the_reserved_name(repo, story):
    log = _sup_log(repo, "run-1.jsonl")
    assert cli.main(["--root", str(repo), "usage", "record-run", str(log), "--story", story,
                     "--agent", "nu-backend-engineer"]) == 0
    e, verdict, m5 = memory.read_events(repo, stage="usage")
    assert verdict["note"] == "run usage recorded log=run-1.jsonl agent=nu-backend-engineer"
    assert (m5["agent"], m5["note"]) == ("nu-sdlc", "provider usage verified log=run-1.jsonl agent=nu-backend-engineer")
    assert e["agent"] == "nu-sdlc" and e["note"].startswith("usage model=model-a ")
    assert e["note"].endswith(" source=provider agent=nu-backend-engineer")
    [run] = usage.runs(memory.read_events(repo))
    assert run["agent"] == "nu-backend-engineer" and run["source"] == "provider" and run["usd"] == 0.42
    assert "nu-backend-engineer" in usage.summary(repo)["by_agent"]
    with pytest.raises(SystemExit):
        usage.record_run(repo, log, story, "nu-sdlc")


def test_an_agent_name_in_a_note_counts_only_under_the_reserved_name(repo, story):
    """An agent's own record cannot claim another agent's run by writing `agent=` into its note; and an
    old record under an agent's own name (before IG5) still counts for that agent."""
    usage.record(repo, story, "nu-developer", model="m", usd=1.0)
    rec = memory.log_event(repo, "usage", "nu-developer", story, "info", note="usage model=m usd=2 agent=nu-qa")
    assert rec["agent"] == "nu-developer"
    assert {r["agent"] for r in usage.runs(memory.read_events(repo))} == {"nu-developer"}
    memory.log_event(repo, "usage", "nu-sdlc", story, "info", note="usage model=m usd=3 source=provider")
    assert len(usage.runs(memory.read_events(repo))) == 2          # reserved, but names no agent: not counted


# ---------- M1: every record-run call ends in one reserved-name verdict ----------

def test_record_run_writes_a_recorded_verdict_after_the_usage(repo, story):
    log = _sup_log(repo, "run-2.jsonl")
    usage.record_run(repo, log, story, "nu-backend-engineer")
    events = memory.read_events(repo, stage="usage")
    assert [(e["agent"], e["note"].split(" model=")[0]) for e in events] == [
        ("nu-sdlc", "usage"), ("nu-sdlc", "run usage recorded log=run-2.jsonl agent=nu-backend-engineer"),
        ("nu-sdlc", "provider usage verified log=run-2.jsonl agent=nu-backend-engineer")]       # then M5's check


@pytest.mark.parametrize("case", ["outside", "agent", "story", "missing"])
def test_a_refused_or_unreadable_record_run_still_writes_an_unrecorded_verdict(repo, story, tmp_path, case):
    log = _sup_log(repo, "run-3.jsonl")
    target, agent, sid, why = log, "nu-backend-engineer", story, "refused"
    if case == "outside":
        (tmp_path / "run-3.jsonl").write_text(RUN_LOG)
        target = tmp_path / "run-3.jsonl"
    elif case == "agent":
        agent = "nu-sdlc"
    elif case == "story":
        sid = "US-9999"
    else:
        target, why = log.with_name("gone.jsonl"), "unreadable"
    with pytest.raises(SystemExit):
        usage.record_run(repo, target, sid, agent)
    [e] = memory.read_events(repo, stage="usage")
    assert e["agent"] == "nu-sdlc" and e["note"].startswith("run usage unrecorded ")
    assert e["note"].endswith(f" why={why}") and usage.runs(memory.read_events(repo)) == []
    assert e["artifact_id"] == ("" if case == "story" else story)


def test_a_failed_verdict_write_never_turns_a_refusal_into_a_pass(repo, story, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("read-only")
    monkeypatch.setattr(memory, "log_event", boom)
    (tmp_path / "x.jsonl").write_text(RUN_LOG)
    with pytest.raises(SystemExit, match="supervisor"):
        usage.record_run(repo, tmp_path / "x.jsonl", story, "nu-backend-engineer")


@pytest.mark.parametrize("stage", ["usage", "11-verification", "loop"])
def test_log_refuses_a_forged_run_usage_verdict_under_any_stage(repo, story, stage):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit):
        _log(repo, stage, "nu-developer", story, "info", "--note", "run usage recorded log=run-1.jsonl agent=x")
    assert len(memory.read_events(repo)) == before


@pytest.mark.parametrize("note", ["budget stop counted=all scope=total spent=1 limit=1 unknown=0", "budget stopx"])
def test_log_refuses_a_forged_budget_stop(repo, story, note):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="reads as evidence"):
        _log(repo, "loop", "nu-developer", story, "info", "--note", note)
    assert len(memory.read_events(repo)) == before
