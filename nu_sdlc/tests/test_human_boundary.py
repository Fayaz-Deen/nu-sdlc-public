"""The human-only boundary holds in the code paths, not just in the hook."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, human, index, loop, memory, status, verify  # noqa: E402


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("NU_SDLC_HUMAN", raising=False)
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return tmp_path


@pytest.fixture
def story(root):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "hard-gate"}, acs=[("a", "manual")])
    index.write(root)
    return s


def _as_agent(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("NU_SDLC_HUMAN", raising=False)


def test_human_terminal_allows_everything(root, story):
    d = decisions.defer(root, story.id, "q", ["a"])
    assert decisions.resolve(root, d["id"], "a", by="nu")["status"] == "resolved"
    verify.mark_manual(root, story.id, 1, "nu")
    assert loop.signoff(root, story.id, "nu").signoffs()
    loop.pause(root, "nu"); loop.resume(root, "nu")


@pytest.mark.parametrize("action", ["resolve", "mark", "signoff", "pause", "resume", "review-with-signoff"])
def test_agent_process_is_refused_by_the_code_path(root, story, monkeypatch, action):
    d = decisions.defer(root, story.id, "q", ["a"])          # deferring is the agent's job -- allowed
    _as_agent(monkeypatch)
    with pytest.raises(SystemExit, match="human-only"):
        if action == "resolve":
            decisions.resolve(root, d["id"], "a", by="agent")
        elif action == "mark":
            verify.mark_manual(root, story.id, 1, "agent")
        elif action == "signoff":
            loop.signoff(root, story.id, "agent")
        elif action == "pause":
            loop.pause(root, "agent")
        elif action == "resume":
            loop.resume(root, "agent")
        else:
            artifacts.new_artifact(root, "review", "r", fields={"Story": story.id, "Author": "Engineering", "Reviewer": "QA", "Verdict": "pass"},
                                   body="Operator-Signoff: agent 2026-01-01\n")
    # nothing leaked into state
    assert decisions.open_for(root, story.id) and artifacts.find(root, story.id).acs[0].verified == "pending"
    assert not [r for r in artifacts.load_all(root, "review") if r.signoffs()]
    assert loop.paused(root) is None


def test_agent_side_verbs_still_work_under_claudecode(root, story, monkeypatch):
    _as_agent(monkeypatch)
    assert cli.main(["--root", str(root), "next"]) in (0, 3, 4)
    decisions.defer(root, story.id, "q", ["a"])
    memory.log_event(root, "10-implementation", "nu-developer", story.id, "started")
    assert status.transition(root, story.id, "Blocked") == []
    artifacts.new_artifact(root, "review", "r", fields={"Story": story.id, "Author": "Engineering", "Reviewer": "QA", "Verdict": "pass"}, body="fine")


def test_override_is_recorded_in_the_ledger(root, story, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1"); monkeypatch.setenv("NU_SDLC_HUMAN", "nu")
    r = loop.signoff(root, story.id, "nu")
    assert r.signoffs()
    assert "[NU_SDLC_HUMAN=nu]" in memory.read_events(root, stage="12-release")[-1]["note"]
    d = decisions.defer(root, story.id, "q", ["a"])
    assert "[NU_SDLC_HUMAN=nu]" in decisions.resolve(root, d["id"], "a", by="nu")["answered_by"]


def test_cli_exit_and_message_under_agent(root, story, monkeypatch, capsys):
    _as_agent(monkeypatch)
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(root), "signoff", story.id, "--by", "agent"])
    assert "human-only" in str(e.value) and "decision defer" in str(e.value)


def test_hook_and_code_path_agree_on_the_list():
    from nu_sdlc._hooks import block_handwritten_state as h
    for action in human.HUMAN_ONLY:
        assert h._HUMAN_ONLY_CLI.search(f"python3 -m nu_sdlc {action} X"), action
