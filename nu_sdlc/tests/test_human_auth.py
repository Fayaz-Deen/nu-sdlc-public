"""Human authorization: enrollment, the passphrase per action, the gate's consistency check and
the audit. The fake terminal (conftest `as_human`) answers prompts in-process; the pseudo-terminal
tests at the end run the real terminal code in a child process."""
import hashlib
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from nu_sdlc import artifacts, cli, decisions, gate, human, index, loop, memory, profile  # noqa: E402

from conftest import TEST_PASSPHRASE  # noqa: E402


def _auth_events(root):
    return [e for e in memory.read_events(root, stage="human", agent="nu-sdlc") if e["note"].startswith("auth ")]


def _story(root, tier="hard-gate"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "Ship it", fields={"Epic": ep.id, "Tier": tier}, acs=[("a", "manual")])
    index.write(root)
    return s


# ---------- enrollment ----------

def test_the_first_enrollment_writes_the_store_and_the_fingerprint(repo, as_human):
    store = human.store_path()
    rec = json.loads(store.read_text())["nu"]
    assert set(rec) == {"salt", "iterations", "verifier"} and rec["iterations"] == 1000
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.parent.stat().st_mode) == 0o700
    cfg = json.loads((repo / "nu-sdlc" / "config.json").read_text())
    assert cfg["humans"]["nu"]["fp"] == hashlib.sha256(bytes.fromhex(rec["verifier"])).hexdigest()[:16]
    assert TEST_PASSPHRASE not in store.read_text() and TEST_PASSPHRASE not in json.dumps(cfg)
    assert [p for p in as_human.prompts if "new passphrase" in p] == ["new passphrase for nu: ", "new passphrase for nu, again: "]
    assert any(e["note"].startswith("enroll nu fp=") for e in memory.read_events(repo, stage="human"))
    assert gate.run(repo) == []


def test_a_short_or_mistyped_passphrase_is_refused(tmp_path, as_human, monkeypatch):
    assert cli.main(["--root", str(tmp_path), "init", "--no-install"]) == 0
    as_human.passphrases["bob"] = "short"
    with pytest.raises(SystemExit, match="at least 12"):
        human.enroll(tmp_path, "bob")
    answers = iter(["a long enough one", "a different long one"])
    monkeypatch.setattr(human, "_read_secret", lambda tty, prompt, echo=False: next(answers))
    with pytest.raises(SystemExit, match="differ"):
        human.enroll(tmp_path, "bob")
    assert human.enrolled(tmp_path) == {} and not human.store_path().exists()


def test_a_name_already_in_the_store_is_checked_and_enrolled_in_another_repo(repo, tmp_path_factory, as_human):
    other = tmp_path_factory.mktemp("other")
    assert cli.main(["--root", str(other), "init", "--no-install"]) == 0
    as_human.passphrases["nu"] = "not the passphrase at all"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        human.enroll(other, "nu")
    assert human.enrolled(other) == {}
    as_human.passphrases["nu"] = TEST_PASSPHRASE
    human.enroll(other, "nu")
    assert human.enrolled(other)["nu"]["fp"] == human.enrolled(repo)["nu"]["fp"]


def test_a_later_enrollment_needs_an_enrolled_human(repo, as_human):
    as_human.passphrases["nu"] = "not the passphrase at all"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        as_human.enroll(repo, "bob")
    assert set(human.enrolled(repo)) == {"nu"}
    as_human.passphrases["nu"] = TEST_PASSPHRASE
    out = as_human.enroll(repo, "bob")
    assert out["authorized_by"] == "nu" and set(human.enrolled(repo)) == {"nu", "bob"}
    assert gate.run(repo) == []
    with pytest.raises(SystemExit, match="name yourself with --by"):
        loop.pause(repo)                          # two humans: --by is no longer implied


def test_enroll_needs_a_terminal_and_a_plain_name(repo):
    with pytest.raises(SystemExit, match="no terminal"):
        human.enroll(repo, "nu")
    with pytest.raises(SystemExit, match="a name is"):
        human.enroll(repo, "nu-sdlc")


# ---------- authorize ----------

def test_the_right_passphrase_logs_one_authorization_with_a_check_value(repo, as_human):
    nonce = human.authorize(repo, "pause", "repo", "nu", detail="pause the loop")
    (e,) = _auth_events(repo)
    assert f"nonce={nonce}" in e["note"] and e["note"].startswith("auth pause scope=repo by=nu ")
    assert "pause the loop" in as_human.shown and "nu" in as_human.shown
    assert as_human.prompts[-1] == "passphrase for nu: "


def test_a_wrong_passphrase_is_logged_and_refused(repo, as_human):
    as_human.passphrases["nu"] = "not the passphrase at all"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        human.authorize(repo, "pause", "repo", "nu")
    assert _auth_events(repo) == []
    assert any(e["note"].startswith("auth-fail pause") for e in memory.read_events(repo, stage="human"))


def test_without_a_terminal_it_refuses_at_once_and_says_to_defer(repo, as_human, monkeypatch):
    monkeypatch.setattr(human, "_open_tty", lambda: (_ for _ in ()).throw(OSError("no tty")))
    asked = len(as_human.prompts)
    t = time.monotonic()
    with pytest.raises(SystemExit, match="no terminal") as e:
        human.authorize(repo, "signoff", "US-1", "nu")
    assert time.monotonic() - t < 2 and "decision defer" in str(e.value)
    assert len(as_human.prompts) == asked and _auth_events(repo) == []


def test_under_claude_code_it_refuses_before_opening_the_terminal(repo, as_human, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    opened = len(as_human.screens)
    with pytest.raises(SystemExit, match="human-only"):
        human.authorize(repo, "pause", "repo", "nu")
    assert len(as_human.screens) == opened


def test_no_enrolled_human_or_an_unknown_name_is_refused(tmp_path, as_human):
    assert cli.main(["--root", str(tmp_path), "init", "--no-install"]) == 0
    with pytest.raises(SystemExit, match="human enroll"):
        human.authorize(tmp_path, "pause", "repo", None)
    as_human.enroll(tmp_path)
    with pytest.raises(SystemExit, match="not enrolled"):
        human.authorize(tmp_path, "pause", "repo", "mallory")


def test_a_store_that_does_not_match_the_fingerprint_is_refused(repo, as_human, monkeypatch, tmp_path_factory):
    # an agent points the store at one it made, with a passphrase it knows
    fake = tmp_path_factory.mktemp("fake") / "humans.json"
    monkeypatch.setenv(human.STORE_ENV, str(fake))
    rec = {"salt": "00" * 16, "iterations": 1000}
    rec["verifier"] = human._derive("agent knows this one", rec)[0].hex()
    fake.write_text(json.dumps({"nu": rec}))
    as_human.passphrases["nu"] = "agent knows this one"
    with pytest.raises(SystemExit, match="does not match this repository's fingerprint"):
        human.authorize(repo, "pause", "repo", "nu")
    assert _auth_events(repo) == []


def test_with_one_enrolled_human_by_defaults_to_that_human(repo, as_human):
    d = loop.pause(repo)
    assert d["by"] == "nu" and d["auth"]


# ---------- the gate ----------

def _append_event(root, **e):
    p = root / "nu-sdlc" / ".ledger" / "events.jsonl"
    with p.open("a") as f:
        f.write(json.dumps({"artifact_id": "", "note": "", "outcome": "info", **e}, sort_keys=True) + "\n")


def _ts(offset=0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + offset))


def test_an_effect_without_an_authorization_fails_the_gate(repo, as_human):
    s = _story(repo)
    _append_event(repo, ts=_ts(), stage="11-verification", agent="nu-sdlc", artifact_id=s.id,
                  note="manual AC1 marked by nu")
    assert any("cites no human authorization" in e for e in human.problems(repo))
    assert any(s.id in e for e in gate.run(repo))


def test_a_nonce_cited_twice_or_for_another_scope_fails_the_gate(repo, as_human):
    s = _story(repo)
    nonce = human.authorize(repo, "verify-mark", f"{s.id}#AC1", "nu")
    other = human.authorize(repo, "pause", "repo", "nu")     # before the lines by hand: a later action audits the ledger
    for _ in range(2):
        _append_event(repo, ts=_ts(), stage="11-verification", agent="nu-sdlc", artifact_id=s.id,
                      note=f"manual AC1 marked by nu auth={nonce}")
    assert any("already used" in e for e in human.problems(repo))
    _append_event(repo, ts=_ts(), stage="12-release", agent="nu", artifact_id=s.id,
                  note=f"pull request push and open feature/x auth={other}")
    assert any("which is for pause repo" in e for e in human.problems(repo))


def test_an_effect_written_more_than_ten_minutes_after_its_authorization_fails(repo, as_human):
    s = _story(repo)
    nonce = human.authorize(repo, "abandon", s.id, "nu")
    _append_event(repo, ts=_ts(11 * 60), stage="loop", agent="nu-sdlc", artifact_id=s.id,
                  note=f"abandoned (was Draft) by nu auth={nonce}")
    assert any("not within 10 minutes" in e for e in human.problems(repo))


def test_an_authorization_with_a_forged_check_value_passes_the_gate_and_fails_the_audit(repo, as_human):
    s = _story(repo)
    forged = "f" * 16
    _append_event(repo, ts=_ts(), stage="human", agent="nu-sdlc", artifact_id=s.id,
                  note=f"auth verify-mark scope={s.id}#AC1 by=nu nonce={forged} prefix={'0' * 64} mac={'1' * 64}")
    _append_event(repo, ts=_ts(), stage="11-verification", agent="nu-sdlc", artifact_id=s.id,
                  note=f"manual AC1 marked by nu auth={forged}")
    assert human.problems(repo) == []            # the documented limit: the gate has no secret
    failures, checked = human.audit(repo)
    assert checked == 1 and any("check value is wrong" in f for f in failures)
    assert any("changed after it was written" in f for f in failures)


def test_the_audit_passes_on_real_authorizations_and_finds_an_edited_ledger(repo, as_human):
    loop.pause(repo)
    loop.resume(repo)
    assert human.audit(repo) == ([], 2)
    p = repo / "nu-sdlc" / ".ledger" / "events.jsonl"
    lines = p.read_text().splitlines(True)
    assert "auth resume" in lines[3]
    lines.insert(2, json.dumps({"ts": _ts(), "stage": "11-verification", "agent": "nu-sdlc", "artifact_id": "",
                                "outcome": "info", "note": "floor ok commit=abc"}) + "\n")   # slipped in before it
    p.write_text("".join(lines))
    failures, _ = human.audit(repo)
    auth = [f for f in failures if "authorization" in f]
    assert len(auth) == 1 and "resume repo" in auth[0] and "changed after it was written" in auth[0]
    assert any("hash chain" in f for f in failures) and any("rolled back" in f for f in failures)


def test_a_swapped_check_value_fails_the_audit_and_every_authorization(repo, as_human):
    cfg = repo / "nu-sdlc" / "config.json"
    data = json.loads(cfg.read_text())
    data["humans"]["nu"]["fp"] = "0" * 16
    cfg.write_text(json.dumps(data))
    failures, _ = human.audit(repo)
    assert any("does not match the fingerprint" in f for f in failures)
    assert any("no enrollment of nu with that fingerprint" in e for e in human.problems(repo))
    with pytest.raises(SystemExit, match="fingerprint"):
        human.authorize(repo, "pause", "repo", "nu")


def _without_the_strict_key(root):
    """A repository from before human authorization: its config has no `human_auth_required`."""
    p = root / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    assert cfg.pop("human_auth_required") is True          # `init` writes it into a new repository
    p.write_text(json.dumps(cfg))


def test_records_from_before_the_first_enrollment_are_legacy_not_violations(repo, as_human, capsys):
    _without_the_strict_key(repo)
    s = _story(repo)
    p = repo / "nu-sdlc" / ".ledger" / "events.jsonl"
    old = json.dumps({"ts": "2020-01-01T00:00:00Z", "stage": "11-verification", "agent": "nu-sdlc",
                      "artifact_id": s.id, "outcome": "info", "note": "manual AC1 marked by nu"}, sort_keys=True)
    p.write_text(old + "\n" + p.read_text())
    assert human.problems(repo) == [] and len(human.legacy(repo)) == 1
    assert cli.main(["--root", str(repo), "status"]) == 0
    assert "from before the first enrollment" in capsys.readouterr().out


def test_a_repository_with_no_enrollment_holds_only_legacy(repo):
    _without_the_strict_key(repo)
    s = _story(repo)
    memory.log_event(repo, "11-verification", "nu-sdlc", s.id, "info", note="manual AC1 marked by nu")
    assert human.problems(repo) == [] and human.legacy(repo)


# ---------- review fixes ----------

def _hand_written_signoff(root, story_id):
    """A sign-off review written past the CLI, as a script could."""
    p = root / "nu-sdlc" / "reviews" / "RV-2NZ0000000AA-hand.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# RV-2NZ0000000AA: hand\n\n> **Story:** {story_id}\n> **Author:** nu-release-agent\n"
                 f"> **Reviewer:** nu\n> **Verdict:** pass\n\n## Findings\n\nOperator-Signoff: nu 2026-12-04\n")
    index.write(root)


def test_a_new_repository_needs_an_authorization_even_before_anyone_enrolled(repo):
    s = _story(repo)
    _hand_written_signoff(repo, s.id)
    errs = gate.run(repo)
    assert any("RV-2NZ0000000AA" in e and "a human must enroll" in e for e in errs)
    assert human.legacy(repo) == []


def test_an_old_repository_without_the_key_lists_the_same_file_as_old(repo, capsys):
    _without_the_strict_key(repo)
    s = _story(repo)
    _hand_written_signoff(repo, s.id)
    assert not [e for e in gate.run(repo) if "RV-2NZ0000000AA" in e]
    assert any("RV-2NZ0000000AA" in x for x in human.legacy(repo))
    assert cli.main(["--root", str(repo), "status"]) == 0
    out = capsys.readouterr().out
    assert out.count("no human is enrolled") == 1 and "human enroll" in out


def test_a_new_repository_after_a_real_authorization_passes(repo, as_human):
    s = _story(repo)
    loop.signoff(repo, s.id)
    assert gate.run(repo) == []
    _hand_written_signoff(repo, s.id)                       # and a forged one beside it still fails
    assert any("RV-2NZ0000000AA" in e and "cites no human authorization" in e for e in gate.run(repo))


def _forged_auth(root, by, nonce, scope="repo", action="pause"):
    _append_event(root, ts=_ts(), stage="human", agent="nu-sdlc",
                  note=f"auth {action} scope={scope} by={by} nonce={nonce} prefix={'0' * 64} mac={'1' * 64}")


def test_an_authorization_by_a_name_that_is_not_enrolled_fails_the_gate_and_the_audit(repo, as_human):
    _forged_auth(repo, "mallory", "a" * 16)
    _append_event(repo, ts=_ts(), stage="loop", agent="mallory", outcome="deferred", note=f"paused: x auth={'a' * 16}")
    assert any("mallory" in e and "not enrolled" in e for e in human.problems(repo))
    failures, _ = human.audit(repo)
    assert any("mallory" in x and "not checked" in x for x in failures)
    assert cli.main(["--root", str(repo), "human", "audit"]) == 1


def test_the_audit_reports_every_authorization_it_could_not_check(repo, as_human):
    as_human.enroll(repo, "bob")
    loop.pause(repo, "bob")
    store = json.loads(human.store_path().read_text())
    del store["bob"]                                        # bob's check value is not on this machine
    human.store_path().write_text(json.dumps(store))
    failures, checked = human.audit(repo)
    assert any(x.startswith("bob:") and "not checked" in x for x in failures)
    assert checked == 1                                     # nu's authorization of bob's enrollment
    failures, _ = human.audit(repo, "nu")                   # one human asked for: the others are out of scope
    assert not [x for x in failures if x.startswith("bob")]


def test_a_tree_without_the_humans_key_still_needs_an_enrolled_authorizer(repo, as_human):
    """config.json is per branch: on an older tree it may name nobody while the ledger holds an
    enrollment. Then the enrollment is not the first, and a human of the ledger must authorize it."""
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    del cfg["humans"]
    p.write_text(json.dumps(cfg))
    as_human.passphrases["nu"] = "not the passphrase at all"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        as_human.enroll(repo, "mallory")
    assert human.enrolled(repo) == {}
    as_human.passphrases["nu"] = TEST_PASSPHRASE
    assert as_human.enroll(repo, "mallory")["authorized_by"] == "nu"
    assert "passphrase for nu: " in as_human.prompts


def test_the_first_enrollment_is_first_only_when_the_ledger_holds_none(tmp_path, as_human):
    assert cli.main(["--root", str(tmp_path), "init", "--no-install", "--no-hooks"]) == 0
    assert as_human.enroll(tmp_path, "nu")["authorized_by"] is None
    assert [p for p in as_human.prompts if p.startswith("passphrase for")] == []


def test_profile_detect_keeps_an_enrollment_written_while_it_ran(repo, monkeypatch):
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg.pop("base_branch", None)
    p.write_text(json.dumps(cfg))
    found = profile._detected

    def detected_while_an_enrollment_lands(root):
        human._write_fingerprint(root, "zed", "0" * 16)
        return found(root)
    monkeypatch.setattr(profile, "_detected", detected_while_an_enrollment_lands)
    profile.detect(repo)
    cfg = json.loads(p.read_text())
    assert cfg["humans"]["zed"]["fp"] == "0" * 16 and cfg["base_branch"] == "main"


def test_the_prompt_shows_no_control_characters_and_caps_long_text(repo, as_human):
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "Ship\x1b]0;owned\x07 it", fields={"Epic": ep.id, "Tier": "hard-gate"},
                               acs=[("a", "manual")])
    index.write(repo)
    d = decisions.defer(repo, s.id, "Keep data?\x1b[2K\rApprove the refund of every order" + "x" * 500, ["yes"])
    decisions.resolve(repo, d["id"], "no")
    loop.signoff(repo, s.id)
    shown = as_human.shown
    assert "\x1b" not in shown and "\r" not in shown and "\x07" not in shown
    assert "Keep data??[2K?Approve" in shown and "Ship?]0;owned? it" in shown
    assert "x" * 500 not in shown and "..." in shown


def test_the_store_is_never_written_through_a_link(tmp_path, as_human, monkeypatch):
    assert cli.main(["--root", str(tmp_path / "r"), "init", "--no-install", "--no-hooks"]) == 0
    target = tmp_path / "elsewhere.json"
    target.write_text("{}")
    link = tmp_path / "linked" / "humans.json"
    link.parent.mkdir()
    link.symlink_to(target)
    monkeypatch.setenv(human.STORE_ENV, str(link))
    with pytest.raises(SystemExit, match="link"):
        as_human.enroll(tmp_path / "r")
    assert target.read_text() == "{}"
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "folder-link").symlink_to(real)
    monkeypatch.setenv(human.STORE_ENV, str(tmp_path / "folder-link" / "humans.json"))
    with pytest.raises(SystemExit, match="link"):
        as_human.enroll(tmp_path / "r")
    assert list(real.iterdir()) == []


# ---------- the real terminal, under a pseudo-terminal ----------

try:
    import pty  # noqa: F401
except ImportError:      # Windows: no pseudo-terminals (CI runs Linux, development runs macOS)
    pty = None
needs_pty = pytest.mark.skipif(pty is None, reason="this platform has no pseudo-terminals (the pty module)")
sys.path.insert(0, str(REPO / "evals"))
import as_human as helper  # noqa: E402

_CHILD = ("import sys; from pathlib import Path; from nu_sdlc import human; "
          "print('NONCE=' + human.authorize(Path(sys.argv[1]), 'pause', 'repo', 'nu'))")


def _child_env():
    return {**os.environ, "PYTHONPATH": str(REPO)}      # the store is the test's (conftest); no CLAUDECODE


def _pty_run(repo, passphrase, capfd, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    rc = helper.run([sys.executable, "-c", _CHILD, str(repo)], passphrase, timeout=60)
    return rc, capfd.readouterr().out


@needs_pty
def test_pty_the_right_passphrase_authorizes(repo, as_human, capfd, monkeypatch):
    rc, out = _pty_run(repo, TEST_PASSPHRASE, capfd, monkeypatch)
    assert rc == 0, out
    assert "passphrase for nu:" in out and TEST_PASSPHRASE not in out     # asked, and not echoed
    nonce = out.split("NONCE=")[1].split()[0]
    assert any(f"nonce={nonce}" in e["note"] for e in _auth_events(repo))
    assert human.audit(repo) == ([], 1)


@needs_pty
def test_pty_a_wrong_passphrase_is_refused(repo, as_human, capfd, monkeypatch):
    rc, out = _pty_run(repo, "not the passphrase at all", capfd, monkeypatch)
    assert rc != 0 and "wrong passphrase" in out
    assert _auth_events(repo) == []


def test_no_terminal_refuses_at_once_in_a_real_process(repo, as_human):
    t = time.monotonic()
    done = subprocess.run([sys.executable, "-c", _CHILD, str(repo)], env=_child_env(), capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, start_new_session=True, timeout=60)
    assert done.returncode != 0 and "no terminal" in done.stderr
    assert time.monotonic() - t < 30
    assert _auth_events(repo) == []
