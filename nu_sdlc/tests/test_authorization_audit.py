"""Every human-only action checks the ledger with the human's own key before it writes anything:
an authorization the passphrase did not make, a ledger changed before an authorization, or a ledger
cut back since the last one refuses the action. The gate has no secret and cannot do this; the
human's passphrase can. Repeated wrong passphrases pause the name."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import human, loop, memory  # noqa: E402


def ledger(root) -> Path:
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def forge(root, action="signoff", scope="US-0000000000AA", by="nu", nonce="f" * 16):
    """What a process that writes the ledger through the library can append: a well-formed
    authorization with a made-up check value, linked into the chain like any event."""
    return memory.log_event(root, "human", "nu-sdlc", "", "info",
                            note=f"auth {action} scope={scope} by={by} nonce={nonce} prefix={'0' * 64} mac={'1' * 64}")


def test_a_clean_ledger_lets_the_human_act_again_and_again(repo, as_human):
    loop.pause(repo)
    loop.resume(repo)
    loop.pause(repo)
    assert human.problems(repo) == []
    assert human.audit(repo)[0] == []


def test_a_forged_authorization_refuses_the_humans_next_action(repo, as_human):
    forge(repo)
    assert human.problems(repo) == []                      # the gate has no secret: it passes there
    with pytest.raises(SystemExit) as e:
        loop.pause(repo)
    assert "check value is wrong" in str(e.value) and "nothing was changed" in str(e.value)
    assert loop.paused(repo) is None
    assert not any(ev["note"].startswith("auth pause") for ev in memory.read_events(repo, stage="human"))


def test_a_ledger_changed_before_an_authorization_refuses_the_next_action(repo, as_human):
    memory.log_event(repo, "10-implementation", "nu-developer", "", "ok", note="work")
    loop.pause(repo)
    p = ledger(repo)
    p.write_text(p.read_text().replace('"note": "work"', '"note": "more"'))
    with pytest.raises(SystemExit) as e:
        loop.resume(repo)
    assert "changed after it was written" in str(e.value) or "hash chain" in str(e.value)
    assert loop.paused(repo) is not None


def test_a_ledger_cut_back_since_the_last_action_refuses_the_next_one(repo, as_human):
    loop.pause(repo)
    loop.resume(repo)
    p = ledger(repo)
    lines = p.read_text().splitlines(True)
    p.write_text("".join(lines[:-2]))                      # the resume and its authorization are gone
    with pytest.raises(SystemExit) as e:
        loop.pause(repo)
    assert "rolled back or rewritten" in str(e.value)


def test_another_humans_authorizations_are_counted_not_judged(repo, as_human):
    as_human.enroll(repo, "ana", by="nu")
    as_human.name = "ana"
    loop.pause(repo, by="ana")
    as_human.name = "nu"
    loop.resume(repo, by="nu")                             # ana's check values cannot be checked with nu's key
    assert human.unchecked_by_others(repo, "nu") == 1


def test_five_wrong_passphrases_pause_the_name(repo, as_human):
    as_human.passphrases["nu"] = "not the passphrase"
    for _ in range(human.MAX_FAILS):
        with pytest.raises(SystemExit, match="wrong passphrase"):
            loop.pause(repo)
    del as_human.passphrases["nu"]                         # the right one again: it waits all the same
    with pytest.raises(SystemExit) as e:
        loop.pause(repo)
    assert "wrong passphrases" in str(e.value) and "wait" in str(e.value)
    assert loop.paused(repo) is None


def test_the_pause_ends_and_a_right_passphrase_clears_the_count(repo, as_human, monkeypatch):
    as_human.passphrases["nu"] = "not the passphrase"
    for _ in range(human.MAX_FAILS):
        with pytest.raises(SystemExit):
            loop.pause(repo)
    del as_human.passphrases["nu"]
    real = time.time
    monkeypatch.setattr(human.time, "time", lambda: real() + human.LOCK_SEC + 1)
    loop.pause(repo)                                       # the window is over
    monkeypatch.setattr(human.time, "time", real)
    as_human.passphrases["nu"] = "not the passphrase"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        loop.resume(repo)                                  # one failure after a success: no pause
    del as_human.passphrases["nu"]
    loop.resume(repo)
    assert json.loads((repo / "nu-sdlc" / ".ledger" / "paused.json").read_text())["paused"] is False
