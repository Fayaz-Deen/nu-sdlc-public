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
    with pytest.raises(SystemExit, match="unknown stage|no stage registry"):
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


RUN_LOG = "\n".join([
    '{"type": "system", "subtype": "init"}',
    '{"type": "assistant", "message": {"content": "{\\"type\\": \\"result\\", \\"total_cost_usd\\": 99}"}}',
    'not json at all',
    '{"type": "result", "is_error": false, "total_cost_usd": 0.42, "duration_ms": 1500, '
    '"usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 7}, "modelUsage": {"model-a": {}}}',
])


def test_record_run_reads_the_sessions_own_result_line(root, tmp_path):
    s = story(root)
    log = tmp_path / "run-1.jsonl"
    log.write_text(RUN_LOG)
    assert cli.main(["--root", str(root), "usage", "record-run", str(log), "--story", s.id]) == 0
    [run] = usage.runs(memory.read_events(root))
    assert run == {**run, "model": "model-a", "usd": 0.42, "in": 100, "out": 20, "cached": 7, "sec": 1.5,
                   "source": "provider", "story": s.id, "agent": "nu-sdlc-supervisor"}


def test_record_run_without_a_result_line_records_nothing(root, tmp_path):
    log = tmp_path / "killed.jsonl"
    log.write_text('{"type": "system", "subtype": "init"}\n')
    assert usage.record_run(root, log, "", "nu-sdlc-supervisor")["recorded"] is False
    assert usage.runs(memory.read_events(root)) == []
    with pytest.raises(SystemExit, match="cannot read"):
        usage.record_run(root, tmp_path / "missing.jsonl", "", "nu-sdlc-supervisor")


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
