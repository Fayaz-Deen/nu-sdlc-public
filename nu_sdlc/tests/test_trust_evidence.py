"""Level-5 instrumentation of the trust contracts (docs/audit-100-readiness/level5-contracts.proposed.json):
each decision point writes its success and its failure or refusal under the reserved name, the proposed
contract's selectors sort those notes as the code writes them, a refusal that cannot be recorded still
refuses, and `nu-sdlc log` cannot write a copy under any name. No real passphrase: the test human
answers at the fake terminal (conftest `as_human`)."""
import importlib.util
import json
import os
from pathlib import Path

import pytest

from nu_sdlc import cli, human, memory

from conftest import TEST_PASSPHRASE

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def verdict(cid, event):
    """What contract `cid` makes of one event: None (not an opportunity), 'observed' or 'failed'."""
    c = CONTRACTS[cid]
    if not es._matches(c["opportunity"], event):
        return None
    if es._matches(c["failure"], event) or not es._matches(c["observation"], event):
        return "failed"
    return "observed"


def reserved(root, stage, prefix=""):
    return [e for e in memory.read_events(root, stage=stage) if e["agent"] == "nu-sdlc" and e["note"].startswith(prefix)]


def log(root, *args):
    return cli.main(["--root", str(root), "log", *args])


# ---------- S1: human authorization ----------

def test_s1_a_refusal_for_want_of_a_terminal_is_recorded_once_and_still_refuses(repo, as_human, monkeypatch):
    monkeypatch.setattr(human, "_open_tty", lambda: (_ for _ in ()).throw(OSError("no terminal")))
    for _ in range(3):
        with pytest.raises(SystemExit, match="no terminal to ask"):
            human.authorize(repo, "pause", "repo", "nu")
    [e] = reserved(repo, "human", "auth-refused")
    assert e["note"] == "auth-refused pause reason=no-terminal"          # bounded: once a minute
    assert verdict("S1", e) == "observed"
    assert not [x for x in reserved(repo, "human") if x["note"].startswith("auth ")]


def test_s1_a_refusal_under_claude_code_is_recorded(repo, as_human, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="Claude Code"):
        human.authorize(repo, "resume", "repo", "nu")
    [e] = reserved(repo, "human", "auth-refused")
    assert e["note"] == "auth-refused resume reason=claude-code" and verdict("S1", e) == "observed"


def test_s1_a_refusal_that_cannot_be_recorded_still_refuses(repo, as_human, monkeypatch):
    monkeypatch.setattr(human, "_open_tty", lambda: (_ for _ in ()).throw(OSError("no terminal")))
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    with pytest.raises(SystemExit, match="no terminal to ask"):
        human.authorize(repo, "pause", "repo", "nu")


def test_s1_an_authorization_follows_a_passing_keyed_verdict(repo, as_human):
    human.authorize(repo, "pause", "repo", "nu")
    human.authorize(repo, "resume", "repo", "nu")
    notes = [e["note"] for e in reserved(repo, "human") if e["note"].startswith(("auth ", "auth-check"))]
    assert notes[0] == "auth-check ok action=pause by=nu checked=0 failures=0"
    assert notes[1].startswith("auth pause scope=repo by=nu ")
    assert notes[2] == "auth-check ok action=resume by=nu checked=1 failures=0"
    checks = reserved(repo, "human", "auth-check")
    assert [verdict("S1", e) for e in checks] == ["observed", "observed"]
    text = memory._events_path(repo).read_text()
    assert TEST_PASSPHRASE not in text and "mac=" not in "".join(e["note"] for e in checks)


def test_s1_a_forged_authorization_is_a_recorded_failure_and_the_action_is_refused(repo, as_human):
    memory.log_event(repo, "human", "nu-sdlc", "", "info",
                     note=f"auth pause scope=repo by=nu nonce={'1' * 16} prefix={'0' * 64} mac={'0' * 64}")
    with pytest.raises(SystemExit, match="does not hold up"):
        human.authorize(repo, "resume", "repo", "nu")
    [e] = reserved(repo, "human", "auth-check")
    assert e["note"].startswith("auth-check fail action=resume by=nu checked=1 failures=")
    assert verdict("S1", e) == "failed"
    assert [x for x in reserved(repo, "human") if x["note"].startswith("auth ")][-1]["note"].endswith("0" * 64)


def test_s1_a_failed_verdict_that_cannot_be_recorded_still_refuses(repo, as_human, monkeypatch):
    memory.log_event(repo, "human", "nu-sdlc", "", "info",
                     note=f"auth pause scope=repo by=nu nonce={'1' * 16} prefix={'0' * 64} mac={'0' * 64}")
    real = memory.log_event

    def no_verdict(root, stage, agent, aid, outcome, note="", seal=None):
        if note.startswith("auth-check"):
            raise OSError("read-only")
        return real(root, stage, agent, aid, outcome, note=note, seal=seal)
    monkeypatch.setattr(memory, "log_event", no_verdict)
    with pytest.raises(SystemExit, match="does not hold up"):
        human.authorize(repo, "resume", "repo", "nu")


def test_s1_a_passing_verdict_that_cannot_be_recorded_refuses_the_action(repo, as_human, monkeypatch):
    real = memory.log_event

    def no_verdict(root, stage, agent, aid, outcome, note="", seal=None):
        if note.startswith("auth-check"):
            raise OSError("read-only")
        return real(root, stage, agent, aid, outcome, note=note, seal=seal)
    monkeypatch.setattr(memory, "log_event", no_verdict)
    with pytest.raises(OSError):
        human.authorize(repo, "pause", "repo", "nu")
    assert not [x for x in reserved(repo, "human") if x["note"].startswith("auth ")]


def test_s1_wrong_passphrases_then_the_lockout_are_observed_refusals(repo, as_human):
    as_human.passphrases["nu"] = "not the passphrase at all"
    for _ in range(human.MAX_FAILS):
        with pytest.raises(SystemExit, match="wrong passphrase"):
            human.authorize(repo, "pause", "repo", "nu")
    with pytest.raises(SystemExit, match="wrong passphrases in a row"):
        human.authorize(repo, "pause", "repo", "nu")
    fails = reserved(repo, "human", "auth-fail")
    [locked] = reserved(repo, "human", "auth-refused")
    assert len(fails) == human.MAX_FAILS and locked["note"] == "auth-refused pause reason=locked-out by=nu"
    assert {verdict("S1", e) for e in [*fails, locked]} == {"observed"}
    assert "not the passphrase" not in memory._events_path(repo).read_text()


def test_s1_the_audit_records_its_verdict(repo, as_human):
    human.authorize(repo, "pause", "repo", "nu")
    assert human.audit(repo) == ([], 1)
    e = reserved(repo, "human", "auth-check")[-1]
    assert e["note"] == "auth-check ok action=audit by=nu checked=1 failures=0" and verdict("S1", e) == "observed"


@pytest.mark.parametrize("note", ["auth-check ok action=pause by=nu checked=0 failures=0",
                                  "auth-check fail action=pause by=nu checked=1 failures=1",
                                  "auth-refused pause reason=no-terminal", "auth-checked by hand"])
@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-human"])
def test_s1_log_refuses_a_copy_under_any_name(repo, note, agent):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="evidence the CLI writes itself"):
        log(repo, "human", agent, "", "info", "--note", note)
    assert len(memory.read_events(repo)) == before
