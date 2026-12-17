"""A review's reviewer is an agent that ran (audit G4, roadmap 3.1): with config `reviewer_runs`,
`nu-sdlc new review --reviewer <agent>` needs a run of that agent on the subject, recorded by the
Agent tool hook after the latest request. A review typed under `nu-code-reviewer` by a process
that never started it is refused."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import hooks, memory, reviews  # noqa: E402
from nu_sdlc._hooks import agent_run  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as guard  # noqa: E402
from conftest import reviewer_run  # noqa: E402
from test_reviews import set_config, started  # noqa: E402

pytestmark = pytest.mark.reviewer_runs
CLEAN = "No findings.\n\nChecked: app.py\n"


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def record(root, sid, reviewer="nu-code-reviewer"):
    return reviews.record(root, "Code review", kind="code", story=sid, reviewer=reviewer, body=CLEAN)


def payload(prompt, agent="nu-code-reviewer", tool="Agent"):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_use_id": "toolu_01abc",
                       "tool_input": {"subagent_type": agent, "description": "review", "prompt": prompt}})


def run_events(root):
    return [e for e in memory.read_events(root) if e["stage"] == agent_run.STAGE]


def test_init_turns_the_check_on(rp):
    assert json.loads((rp / "nu-sdlc" / "config.json").read_text())["reviewer_runs"] is True


def test_a_review_with_a_recorded_run_is_accepted(rp, git):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    reviewer_run(rp, s.id)
    assert record(rp, s.id).fields["Reviewer"] == "nu-code-reviewer"


def test_a_review_with_no_run_is_refused(rp, git):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    with pytest.raises(SystemExit, match=f"no recorded run of nu-code-reviewer on {s.id}.*Agent tool"):
        record(rp, s.id)


def test_a_run_older_than_the_request_does_not_count(rp, git):
    s = started(rp, git)
    reviewer_run(rp, s.id)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    with pytest.raises(SystemExit, match="no recorded run"):
        record(rp, s.id)


def test_a_run_of_another_agent_or_story_does_not_count(rp, git):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    reviewer_run(rp, s.id, "nu-qa-reviewer")
    reviewer_run(rp, "US-0000000000AA")
    with pytest.raises(SystemExit, match="no recorded run of nu-code-reviewer"):
        record(rp, s.id)


def test_a_look_alike_logged_under_another_name_does_not_count(rp, git):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    memory.log_event(rp, agent_run.STAGE, "nu-qa-reviewer", s.id, "info", note="agent-run nu-code-reviewer run=x")
    with pytest.raises(SystemExit, match="no recorded run"):
        record(rp, s.id)


def test_a_security_review_needs_a_run_of_its_reviewer(rp, git):
    s = started(rp, git)
    findings = rp / "nu-sdlc" / f"threat-model-{s.id}.md"
    findings.write_text("No findings.\n\nChecked: the story\n")
    reviews.request(rp, s.id, "security", "nu-architect")
    with pytest.raises(SystemExit, match="no recorded run of nu-security-architect"):
        reviews.record(rp, "Threat model", kind="security", story=s.id, reviewer="nu-security-architect",
                       findings_file=str(findings))


def test_a_repository_without_the_key_behaves_as_before(rp, git):
    p = rp / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({k: v for k, v in json.loads(p.read_text()).items() if k != "reviewer_runs"}))
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    assert record(rp, s.id).fields["Verdict"] == "pass"


# ---------- the hook ----------

def test_the_hook_records_an_agent_call_that_names_a_story(rp, monkeypatch, git):
    s = started(rp, git)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(rp))
    assert agent_run.main(payload(f"Review the diff of {s.id} and record it; {s.id} only.")) == 0
    (e,) = run_events(rp)
    assert (e["agent"], e["artifact_id"], e["outcome"]) == ("nu-sdlc", s.id, "info")
    assert e["note"] == "agent-run nu-code-reviewer run=toolu_01abc"
    # and the review it records counts
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    agent_run.main(payload(f"Review {s.id}"))
    assert record(rp, s.id).fields["Reviewer"] == "nu-code-reviewer"


def test_the_hook_records_nothing_for_a_call_that_names_no_story(rp, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(rp))
    assert agent_run.main(payload("Look around the repository")) == 0
    assert agent_run.main(json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo US-0000000000AA"}})) == 0
    assert agent_run.main("not json") == 0
    assert run_events(rp) == []


def test_the_hook_reads_the_older_task_tool_name():
    assert agent_run.runs(json.loads(payload("fix US-0000000000AA", "nu-developer", "Task"))) == [
        ("nu-developer", "US-0000000000AA", "toolu_01abc")]


def test_the_hook_records_a_flow_worker_run_but_no_other_plugin_name():
    # an audit trail of what nu-developer started; any other `plugin:agent` name is not recorded
    for worker in hooks.FLOW_WORKERS:
        assert agent_run.runs(json.loads(payload("fix US-0000000000AA", worker))) == [
            (worker, "US-0000000000AA", "toolu_01abc")]
    for other in ("someone:savvy-light", "savvy-flow:savvy-reviewer", "savvy-flow:savvy-light x"):
        assert agent_run.runs(json.loads(payload("fix US-0000000000AA", other))) == []


def test_a_flow_worker_record_never_stands_for_a_reviewer_run():
    for worker in hooks.FLOW_WORKERS:
        assert agent_run.NOTE.match(f"agent-run {worker} run=toolu_01abc") is None


def test_the_hook_is_installed_for_the_agent_tool():
    (group,) = [g for g in hooks.HOOKS["PreToolUse"] if g["matcher"] == "Agent|Task"]
    assert "nu_sdlc._hooks.agent_run" in group["hooks"][0]["command"]


@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc._hooks.agent_run",
    "echo '{}' | CLAUDE_PROJECT_DIR=. python3 -m nu_sdlc._hooks.agent_run",
    "python3 nu_sdlc/_hooks/agent_run.py",
    "python3 -c \"from nu_sdlc._hooks import agent_run; agent_run.main('{}')\"",
])
def test_the_guard_refuses_running_the_hook_by_hand(cmd):
    assert guard._decide_bash(cmd)[0] == 2


@pytest.mark.parametrize("cmd", ["grep -rn agent_run nu_sdlc/", "python3 -m pytest nu_sdlc/tests -k agent_run"])
def test_the_guard_lets_a_read_or_a_test_run_name_it(cmd):
    assert guard._decide_bash(cmd)[0] == 0
