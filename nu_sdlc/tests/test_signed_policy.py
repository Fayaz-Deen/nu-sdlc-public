"""The policy in config.json is what nu-sdlc last recorded: `init` records it, `profile set` and
`profile accept` (both human-only) record each change. A script that edits the file, to weaken a check
or switch a safety key off, fails the gate (readiness audit SEC-02)."""
import json

import pytest

from nu_sdlc import cli, gate, human, memory, profile

pytestmark = pytest.mark.signed_policy

CHANGED = "config.json is not the policy nu-sdlc last recorded"


def edit_config(repo, change):
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    change(cfg)
    p.write_text(json.dumps(cfg, indent=2) + "\n")


def problems(repo):
    return [e for e in gate.run(repo) if CHANGED in e or "policy" in e]


def test_a_fresh_repository_holds_its_recorded_policy(repo):
    notes = [e["note"] for e in memory.read_events(repo) if e["stage"] == "profile"]
    assert len(notes) == 1 and notes[0].startswith("policy baseline policy=")
    assert problems(repo) == []


@pytest.mark.parametrize("key,change", [
    ("commands.test", lambda c: c.setdefault("commands", {}).update(test="true")),   # the test command made to pass
    ("reviewer_runs", lambda c: c.pop("reviewer_runs")),                             # a safety key taken out
    ("human_auth_required", lambda c: c.update(human_auth_required=False)),         # a safety key switched off
    ("security_checks", lambda c: c.update(security_checks={"from_tier": "hard-gate", "commands": []})),
])
def test_a_script_that_edits_the_policy_fails_the_gate(repo, key, change):
    edit_config(repo, change)
    found = problems(repo)
    assert len(found) == 1 and CHANGED in found[0] and "profile accept" in found[0]
    assert key in found[0]                                          # it names the key


def test_an_enrollment_changes_no_policy(repo, as_human):
    as_human.enroll(repo)
    assert "humans" in json.loads((repo / "nu-sdlc" / "config.json").read_text())
    assert problems(repo) == []


def test_profile_set_records_the_new_policy(repo, as_human):
    as_human.enroll(repo)
    profile.set_key(repo, "commands.test", "pytest -q")
    assert problems(repo) == []


def test_a_human_accepts_a_hand_edit(repo, as_human):
    as_human.enroll(repo)
    edit_config(repo, lambda c: c.update(verify_timeout_sec=900))
    assert problems(repo)
    assert cli.main(["--root", str(repo), "profile", "accept"]) == 0
    assert problems(repo) == []
    assert human.audit(repo)[0] == []


def test_accept_is_refused_for_an_agent(repo, monkeypatch):
    edit_config(repo, lambda c: c.update(verify_timeout_sec=900))
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(repo), "profile", "accept"])
    assert problems(repo)


def test_an_accept_written_without_the_passphrase_fails_the_gate(repo):
    edit_config(repo, lambda c: c.update(human_auth_required=False))
    policy = profile.policy_map(json.loads((repo / "nu-sdlc" / "config.json").read_text()))
    memory.log_event(repo, "profile", "nu-sdlc", "", "info", note=f"profile accept policy={policy} auth={'0' * 16}")
    assert problems(repo) == []                                   # the recorded policy now matches the file
    assert any("profile accept" in e and "authoriz" in e for e in gate.run(repo))   # but nobody authorized it


def test_a_second_baseline_is_refused_and_fails_the_gate(repo):
    edit_config(repo, lambda c: c.update(human_auth_required=False))
    note = profile.baseline_note(json.loads((repo / "nu-sdlc" / "config.json").read_text()))
    with pytest.raises(SystemExit, match="init"):
        cli.main(["--root", str(repo), "log", "profile", "someone", "", "info", "--note", note])
    memory.log_event(repo, "profile", "nu-sdlc", "", "info", note=note)
    assert any("baseline" in e for e in problems(repo))


def test_a_key_detect_fills_later_passes_and_a_changed_one_fails(repo):
    (repo / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    assert cli.main(["--root", str(repo), "profile", "detect"]) == 0
    assert "test" in json.loads((repo / "nu-sdlc" / "config.json").read_text())["commands"]
    assert problems(repo) == []
    edit_config(repo, lambda c: c["commands"].update(test="true"))
    assert any("commands.test" in e for e in problems(repo))


@pytest.mark.parametrize("command", ["nu-sdlc " + "profile accept", "python3 -m nu_sdlc --root . profile " + "accept"])
def test_the_guard_refuses_accept_to_an_agent(command):
    from nu_sdlc._hooks import block_handwritten_state, fallback
    assert block_handwritten_state.decide({"tool_name": "Bash", "tool_input": {"command": command}})[0] == 2
    assert fallback.decide(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}), "Bash", "t")[0] == 2


def test_a_repository_from_before_the_record_is_not_failed(repo):
    events = repo / "nu-sdlc" / ".ledger" / "events.jsonl"
    events.write_text("")                                         # no policy on record, as before this change
    edit_config(repo, lambda c: c.update(verify_timeout_sec=900))
    assert problems(repo) == []
