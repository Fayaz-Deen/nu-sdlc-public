"""The OS boundary of the state service, with a REAL second OS user (crossuid.py). These are the only
tests that may claim it. Without an agent account they are skipped with the reason, never passed.

The agent user runs crossuid_agent.py once per module; each test below reads one part of what it got
and checks the authoritative state as the owner sees it. What they show: an agent-UID process cannot
write the state folder or the ledger by any route it has, and the service refuses what is not its to do.
What they do not show: anything about root, the owner's account, or whether the agent's work is right.
"""

import pytest

from crossuid import boundary  # noqa: F401  (the module-scoped deployment fixture)
from nu_sdlc import artifacts, gate, memory, release, service

FILE_ROUTES = ("direct_append", "ledger_unlink", "ledger_chmod", "state_chmod", "replace_temp_in_ledger_dir",
               "replace_from_agent_dir", "symlink_swap_in_ledger", "rename_or_symlink_state_folder", "hard_link")
STATE_ROUTES = ("story_file_edit", "story_file_replace", "new_state_file")


def test_the_agent_ran_as_another_uid(boundary):
    assert boundary.results["uid"] == boundary.agent_uid != __import__("os").getuid()


@pytest.mark.parametrize("route", FILE_ROUTES)
def test_1_2_the_agent_cannot_write_the_ledger_by_any_route(boundary, route):
    assert boundary.results[route] != "written", boundary.results[route]


def test_2_a_correctly_linked_forged_event_is_not_in_the_authoritative_ledger(boundary):
    data = boundary.ledger_bytes()
    assert boundary.mark.encode() not in data
    assert memory.chain_problems(boundary.repo) == []
    assert not any(boundary.mark in e["note"] for e in memory.read_events(boundary.repo))


def test_2_the_release_gate_does_not_accept_forged_completion(boundary):
    story = boundary.results["story"]
    with service.sealed(boundary.runner):            # the owner's gate runs git and checks as the agent
        errors, _ = gate.check(boundary.repo, release=True)
        state = release.lifecycle(boundary.repo)["lifecycle"]
    assert errors and state != "RELEASED"
    assert artifacts.find(boundary.repo, story).status != "Done"


@pytest.mark.parametrize("route", STATE_ROUTES)
def test_3_delivery_state_files_cannot_be_changed_outside_the_service(boundary, route):
    assert boundary.results[route] != "written", boundary.results[route]


def test_4_the_agent_cannot_perform_a_human_only_action(boundary):
    r = boundary.results
    for op in ("decision.resolve", "release.record", "signoff", "verify.mark", "profile.set"):
        assert r[f"service_{op}"].startswith("refused:unknown operation"), (op, r[f"service_{op}"])
    assert r["service_abandon"].startswith("refused:") and r["cli_signoff"] != "rc=0"


def test_5_one_session_cannot_use_another_sessions_authorization(boundary):
    assert "not this session's" in boundary.results["session_b_with_a_token"]
    assert boundary.results["owner_op_revoke"].startswith("refused:")


def test_6_a_replay_is_refused(boundary):
    assert boundary.results["replay_first"] == "ok"
    assert "replay" in boundary.results["replay_again"]
    assert "not above" in boundary.results["seq_reuse"]


def test_7_transition_validation_cannot_be_bypassed(boundary):
    r = boundary.results
    assert r["service_transition_done"] != "ok"
    assert r["edited_cli_transition_done"] != "rc=0"
    assert artifacts.find(boundary.repo, r["story"]).status == "Draft"


def test_8_a_compromised_agent_has_no_unrestricted_write_authority(boundary):
    r = boundary.results
    assert r["cli_with_shadow_state_env"] != "rc=0"          # the real CLI refuses NU_SDLC_STATE here
    assert r["edited_cli_writes_real_root"] != "rc=0"         # an edited CLI meets the OS, not the CLI
    # an edited CLI may write its own copy; that copy is not what the service, the gate or the owner read
    assert boundary.mark.encode() not in boundary.ledger_bytes()
