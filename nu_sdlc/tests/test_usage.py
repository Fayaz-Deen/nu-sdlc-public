"""Model usage and cost as reported, and the budget that stops `next` (usage.py)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, index, loop, memory, profile, usage  # noqa: E402


@pytest.fixture
def root(tmp_path, request):
    from conftest import enroll_if_requested
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return enroll_if_requested(request, tmp_path)


def story(root, title="Do thing"):
    epic = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": epic.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    index.write(root)
    return s


def test_record_writes_only_what_was_given(root):
    s = story(root)
    e = usage.record(root, s.id, "nu-backend-engineer", model="claude-opus-5-5", tokens_in=100, tokens_out=20,
                     source="provider")
    assert e["stage"] == "usage" and e["note"] == "usage model=claude-opus-5-5 in=100 out=20 source=provider"
    [run] = usage.runs(memory.read_events(root))
    assert "usd" not in run and run["in"] == 100


def test_a_run_without_cost_is_unknown_not_zero(root):
    s = story(root)
    usage.record(root, s.id, "nu-developer", model="m", usd=1.5)
    usage.record(root, s.id, "nu-developer", model="m")
    sp = usage.spend(memory.read_events(root))
    assert sp["usd"] == 1.5 and sp["unknown_cost_runs"] == 1


@pytest.mark.parametrize("kwargs,match", [
    ({"usd": -1}, "negative"), ({"tokens_in": "lots"}, "number"), ({"source": "vibes"}, "source"),
    ({"model": "has space"}, "model"),
])
def test_record_refuses_bad_values(root, kwargs, match):
    s = story(root)
    args = {"model": "m", **kwargs}
    with pytest.raises(SystemExit, match=match):
        usage.record(root, s.id, "nu-developer", **args)


def test_record_refuses_an_unknown_story_and_the_reserved_agent(root):
    with pytest.raises(SystemExit):
        usage.record(root, "US-00000000000Z", "nu-developer", model="m")
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "usage", "record", "", "nu-sdlc", "--model", "m"])


def test_log_cannot_forge_a_usage_event(root):
    with pytest.raises(SystemExit, match="usage stage is written by"):
        cli.main(["--root", str(root), "log", "usage", "nu-developer", "", "info", "--note", "usage model=m usd=0"])


def test_summary_groups_and_cost_per_done_story(root):
    s = story(root)
    usage.record(root, s.id, "nu-developer", model="a", usd=2, tokens_in=10)
    usage.record(root, s.id, "nu-code-reviewer", model="b", usd=1)
    out = usage.summary(root, done={s.id})
    assert out["by_model"]["a"]["usd"] == 2 and out["by_agent"]["nu-code-reviewer"]["runs"] == 1
    assert out["cost_per_done_story"] == 3 and out["done_stories_with_cost"] == 1


def test_no_budget_set_means_no_limit(root):
    s = story(root)
    usage.record(root, s.id, "nu-developer", model="m", usd=1000)
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_WORK and out["story"] == s.id


def test_total_budget_stops_next_for_a_human(root, as_human):
    s = story(root)
    profile.set_key(root, "budget.usd_total", "5")
    assert loop.next_story(root)[0] == loop.EXIT_WORK
    usage.record(root, s.id, "nu-developer", model="m", usd=5)
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and out["reason"] == "budget" and out["usd_spent"] == 5
    profile.set_key(root, "budget.usd_total", "50")                  # the human raises it
    assert loop.next_story(root)[0] == loop.EXIT_WORK


def test_story_budget_holds_that_story_only(root, as_human):
    a, b = story(root, "A"), story(root, "B")
    profile.set_key(root, "budget.usd_per_story", "1")
    usage.record(root, a.id, "nu-developer", model="m", usd=1.2)
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_WORK and out["story"] == b.id
    row = next(r for r in loop.plan(root)["stories"] if r["id"] == a.id)
    assert [w["kind"] for w in row["waits_for"]] == ["budget"] and row["waits_for"][0]["human"]


# ---------- M2: a budget stop is recorded once, with whether every run's cost was counted ----------

def _budget_events(root):
    return [(e["agent"], e["artifact_id"], e["note"]) for e in memory.read_events(root, stage="loop")
            if e["note"].startswith("budget stop")]


def test_a_total_budget_stop_is_recorded_once_under_the_reserved_name(root, as_human):
    s = story(root)
    profile.set_key(root, "budget.usd_total", "5")
    loop.next_story(root)
    assert _budget_events(root) == []                                # no stop, no record
    usage.record(root, s.id, "nu-developer", model="m", usd=5)
    for _ in range(3):                                               # a supervisor asking again is one stop
        assert loop.next_story(root)[1]["reason"] == "budget"
    assert _budget_events(root) == [
        ("nu-sdlc", "", "budget stop counted=all scope=total spent=5.0 limit=5.0 unknown=0")]
    profile.set_key(root, "budget.usd_total", "6")
    usage.record(root, s.id, "nu-developer", model="m")              # a run with no cost: the stop undercounts
    usage.record(root, s.id, "nu-developer", model="m", usd=1)
    assert loop.next_story(root)[1]["reason"] == "budget"
    assert _budget_events(root)[-1] == (
        "nu-sdlc", "", "budget stop counted=partial scope=total spent=6.0 limit=6.0 unknown=1")


def test_a_story_budget_hold_is_recorded_for_that_story(root, as_human):
    a = story(root, "A")
    profile.set_key(root, "budget.usd_per_story", "1")
    usage.record(root, a.id, "nu-developer", model="m", usd=1.2)
    rc, _ = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN
    loop.next_story(root)
    assert _budget_events(root) == [
        ("nu-sdlc", a.id, "budget stop counted=all scope=story spent=1.2 limit=1.0 unknown=0")]


def test_plan_reads_a_budget_hold_without_recording_it(root, as_human):
    a = story(root, "A")
    profile.set_key(root, "budget.usd_per_story", "1")
    usage.record(root, a.id, "nu-developer", model="m", usd=1.2)
    loop.plan(root)
    assert _budget_events(root) == []


RUN_LOG = "\n".join([
    '{"type": "system", "subtype": "init"}',
    '{"type": "assistant", "message": {"content": "{\\"type\\": \\"result\\", \\"total_cost_usd\\": 99}"}}',
    'not json at all',
    '{"type": "result", "is_error": false, "total_cost_usd": 0.42, "duration_ms": 1500, '
    '"usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 7}, "modelUsage": {"model-a": {}}}',
])


def sup_log(root, name):
    """Where scripts/run.sh writes a session's log: the only place record-run reads from."""
    d = root / "nu-sdlc" / ".ledger" / "supervisor"
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def test_record_run_reads_the_sessions_own_result_line(root, tmp_path):
    s = story(root)
    log = sup_log(root, "run-1.jsonl")
    log.write_text(RUN_LOG)
    assert cli.main(["--root", str(root), "usage", "record-run", str(log), "--story", s.id]) == 0
    [run] = usage.runs(memory.read_events(root))
    assert run == {**run, "model": "model-a", "usd": 0.42, "in": 100, "out": 20, "cached": 7, "sec": 1.5,
                   "source": "provider", "story": s.id, "agent": "nu-sdlc-supervisor"}


def test_record_run_without_a_result_line_records_nothing(root, tmp_path):
    log = sup_log(root, "killed.jsonl")
    log.write_text('{"type": "system", "subtype": "init"}\n')
    assert usage.record_run(root, log, "", "nu-sdlc-supervisor")["recorded"] is False
    assert usage.runs(memory.read_events(root)) == []
    with pytest.raises(SystemExit, match="cannot read"):
        usage.record_run(root, sup_log(root, "missing.jsonl"), "", "nu-sdlc-supervisor")


def test_an_agent_cannot_mark_its_own_report_as_provider_usage(root, tmp_path):
    """Gap M5b: `provider` comes only from a supervisor session log; an agent's numbers stay `agent`."""
    s = story(root)
    with pytest.raises(SystemExit, match="record-run"):
        cli.main(["--root", str(root), "usage", "record", s.id, "nu-developer",
                  "--model", "m", "--usd", "0.01", "--source", "provider"])
    fake = tmp_path / "made-up.jsonl"                    # a log the agent wrote itself, outside the folder
    fake.write_text(RUN_LOG)
    with pytest.raises(SystemExit, match="supervisor"):
        cli.main(["--root", str(root), "usage", "record-run", str(fake), "--story", s.id])
    link = sup_log(root, "link.jsonl")
    link.symlink_to(fake)                                # a link from the folder to it is the same file
    with pytest.raises(SystemExit, match="supervisor"):
        usage.record_run(root, link, s.id, "nu-sdlc-supervisor")
    assert usage.runs(memory.read_events(root)) == []


def test_the_summary_splits_spend_by_source(root):
    s = story(root)
    usage.record(root, s.id, "nu-developer", model="m", usd=1.0)
    sup_log(root, "r.jsonl").write_text(RUN_LOG)
    usage.record_run(root, sup_log(root, "r.jsonl"), s.id, "nu-sdlc-supervisor")
    assert usage.summary(root)["by_source"] == {"agent": {"runs": 1, "usd": 1.0},
                                                "provider": {"runs": 1, "usd": 0.42}}


def test_fields_of_takes_only_what_the_result_holds():
    assert usage.fields_of({"type": "result"}) == {"model": "unknown"}
    assert usage.fields_of({"modelUsage": {"a": {}, "b": {}}, "total_cost_usd": True,
                            "usage": {"input_tokens": "9"}}) == {"model": "mixed"}


def test_a_zero_story_budget_holds_a_story_with_no_spend_yet(root, as_human):
    s = story(root)
    profile.set_key(root, "budget.usd_per_story", "0")
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and "budget.usd_per_story" in out["stories"][0]["why"]
    assert out["stories"][0]["story"] == s.id


def test_budget_keys_are_human_only_and_numbers(root, as_human, monkeypatch):
    with pytest.raises(SystemExit, match="US dollars"):
        profile.set_key(root, "budget.usd_total", "a lot")
    with pytest.raises(SystemExit, match="negative"):
        profile.set_key(root, "budget.usd_total", "-1")
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        profile.set_key(root, "budget.usd_total", "1000000")


# ---------- scorecard (roadmap 5.4) ----------

def test_scorecard_rework_rate_per_agent_and_model_with_cost(root):
    a, b = story(root, "A"), story(root, "B")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "started")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "fail", note="tests red")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "ok")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", b.id, "ok")
    memory.log_event(root, "11-verification", "nu-qa-reviewer", a.id, "ok")
    usage.record(root, a.id, "nu-backend-engineer", model="m-big", usd=2.0)
    usage.record(root, b.id, "nu-backend-engineer", model="m-small", usd=0.5)
    usage.record(root, a.id, "nu-qa-reviewer", model="m-small", usd=0.25)
    card = usage.scorecard(root)
    eng = card["by_agent"]["nu-backend-engineer"]
    assert (eng["ok"], eng["fail"], eng["rework_rate"], eng["usd"]) == (2, 1, 0.333, 2.5)
    assert card["by_agent"]["nu-qa-reviewer"]["rework_rate"] == 0.0
    assert card["by_model"]["m-big"] == {**card["by_model"]["m-big"], "ok": 1, "fail": 1, "rework_rate": 0.5, "usd": 2.0}
    assert card["by_model"]["m-small"]["fail"] == 0 and card["by_model"]["m-small"]["ok"] == 2


def test_scorecard_model_is_unknown_when_a_story_ran_on_several_or_none(root):
    a, b = story(root, "A"), story(root, "B")
    memory.log_event(root, "10-implementation", "nu-developer", a.id, "fail")
    memory.log_event(root, "10-implementation", "nu-developer", b.id, "fail")
    usage.record(root, a.id, "nu-developer", model="m1")
    usage.record(root, a.id, "nu-developer", model="m2")      # a retry on a stronger model: which one failed is not on record
    card = usage.scorecard(root)
    assert card["by_model"]["unknown"]["fail"] == 2 and set(card["by_model"]) == {"m1", "m2", "unknown"}


def test_scorecard_takes_the_supervisors_session_model_for_its_story(root):
    a = story(root, "A")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "ok")
    usage.record(root, a.id, "nu-sdlc-supervisor", model="m-session", usd=3.0)
    card = usage.scorecard(root)
    assert card["by_model"]["m-session"]["ok"] == 1
    assert card["by_agent"]["nu-backend-engineer"]["usd"] == 0.0           # the cost is the session's, not the agent's


def test_scorecard_skips_the_cli_own_route_events(root):
    a = story(root, "A")
    memory.log_event(root, "10-implementation", "nu-developer", a.id, "fail")
    loop.route_failure(root, "10-implementation", a.id)
    assert set(usage.scorecard(root)["by_agent"]) == {"nu-developer"}


def test_cli_usage_scorecard_prints_json(root, capsys):
    a = story(root, "A")
    memory.log_event(root, "10-implementation", "nu-developer", a.id, "ok")
    assert cli.main(["--root", str(root), "usage", "scorecard"]) == 0
    assert '"rework_rate": 0.0' in capsys.readouterr().out


# ---------- attacks (readiness M3) ----------

def test_an_ok_logged_again_and_again_does_not_lower_the_rework_rate(root):
    """An agent pads its record: one failed attempt, one pass, then the same `ok` nine more times."""
    a = story(root, "A")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "fail", note="tests red")
    for _ in range(10):
        assert cli.main(["--root", str(root), "log", "10-implementation", "nu-backend-engineer", a.id, "ok"]) == 0
    eng = usage.scorecard(root)["by_agent"]["nu-backend-engineer"]
    assert (eng["ok"], eng["fail"], eng["rework_rate"]) == (1, 1, 0.5)
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "fail", note="red again")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", a.id, "ok")     # a real second pass counts
    eng = usage.scorecard(root)["by_agent"]["nu-backend-engineer"]
    assert (eng["ok"], eng["fail"]) == (2, 2)


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e999"])
def test_a_cost_that_is_not_a_finite_number_is_refused(root, value):
    """A NaN or an infinity would make every total it joins meaningless, and NaN compares false with any budget."""
    a = story(root, "A")
    usage.record(root, a.id, "nu-backend-engineer", model="m", usd=1.0)
    with pytest.raises(SystemExit, match="finite"):
        usage.record(root, a.id, "nu-backend-engineer", model="m", usd=value)
    assert usage.scorecard(root)["by_agent"]["nu-backend-engineer"]["usd"] == 1.0


# ---------- IG6: the supervisor's own signals reach the ledger, from its own log ----------

LIMIT_LOGS = {
    "rejected": '{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1765000000}}\n',
    "unreadable": '{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": "soon"}}\n',
    "error429": '{"type": "result", "is_error": true, "api_error_status": 429, "result": "x|1765000123"}\n',
    "words": '{"type": "result", "is_error": true, "result": "You hit your weekly limit"}\n',
    "said_in_text": '{"type": "assistant", "text": "usage limit reached"}\n' + RUN_LOG,
    "allowed": '{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}\n' + RUN_LOG,
}


def test_record_run_logs_a_usage_limit_and_an_unrecorded_run_under_the_reserved_name(root):
    s = story(root)
    log = sup_log(root, "run-7.jsonl")
    log.write_text(LIMIT_LOGS["rejected"])
    assert usage.record_run(root, log, s.id, "nu-sdlc-supervisor")["recorded"] is False
    notes = [(e["agent"], e["artifact_id"], e["note"]) for e in memory.read_events(root, stage=usage.STAGE)]
    assert notes == [("nu-sdlc", s.id, "run limit reset=1765000000 log=run-7.jsonl"),
                     ("nu-sdlc", s.id, "run usage unrecorded log=run-7.jsonl agent=nu-sdlc-supervisor why=no-result")]
    log.write_text(RUN_LOG)                                  # a normal session adds its usage and the M1 verdict
    usage.record_run(root, log, s.id, "nu-sdlc-supervisor")
    notes = [e["note"] for e in memory.read_events(root, stage=usage.STAGE)][2:]
    assert len(notes) == 3 and notes[0].startswith("usage ")
    assert notes[1] == "run usage recorded log=run-7.jsonl agent=nu-sdlc-supervisor"
    assert notes[2] == "provider usage verified log=run-7.jsonl agent=nu-sdlc-supervisor"      # M5's check


def test_the_limit_rule_is_the_supervisors_own(root):
    """`usage.limit_reset` must read a log exactly as scripts/run.sh's LIMIT_PY does, or the ledger and
    the supervisor disagree on whether a run ended at a usage limit."""
    import re
    import subprocess
    import sys
    script = (Path(__file__).resolve().parents[2] / "scripts" / "run.sh").read_text()
    limit_py = re.search(r"LIMIT_PY='(.*?)'\n", script, re.S).group(1)
    for name, text in LIMIT_LOGS.items():
        p = sup_log(root, f"{name}.jsonl")
        p.write_text(text)
        out = subprocess.run([sys.executable, "-c", limit_py, str(p)], capture_output=True, text=True).stdout.strip()
        assert (str(usage.limit_reset(text)) if usage.limit_reset(text) is not None else "") == out, name


def test_a_log_name_that_could_forge_a_field_is_not_copied_into_the_note(root):
    log = sup_log(root, "a log=x reset=1.jsonl")
    log.write_text(LIMIT_LOGS["rejected"])
    usage.record_run(root, log, "", "nu-sdlc-supervisor")
    assert [e["note"] for e in memory.read_events(root, stage=usage.STAGE)][0] == "run limit reset=1765000000 log=?"
