"""`nu-sdlc doctor`: the states it tells apart, from a fresh repository to one ready for supervised
operation. It reads only; it is no boundary, and it says so."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, hooks, human  # noqa: E402


def doctor(root, capsys):
    rc = cli.main(["--root", str(root), "doctor"])
    return rc, capsys.readouterr().out


def good_python(monkeypatch):
    monkeypatch.setattr(cli, "_hook_python", lambda: ("3.13.0", True))


def test_a_fresh_repository_is_not_ready_and_says_why(repo, capsys, monkeypatch):
    good_python(monkeypatch)
    rc, out = doctor(repo, capsys)
    assert rc == 1 and "no human enrolled" in out and "an agent can enroll itself" in out
    assert "guard hook" in out and "NOT READY" in out and "it is no boundary" in out


def test_enrolled_but_never_checked_with_the_passphrase_is_not_ready(repo, as_human, capsys, monkeypatch):
    good_python(monkeypatch)
    hooks.install(repo)
    as_human.enroll(repo)
    rc, out = doctor(repo, capsys)
    assert rc == 1 and "[warn] no passphrase check" in out and "enrolled: nu" in out


def test_enrolled_installed_and_audited_is_ready(repo, as_human, capsys, monkeypatch):
    good_python(monkeypatch)
    hooks.install(repo)
    as_human.enroll(repo)
    assert human.audit(repo)[0] == []
    rc, out = doctor(repo, capsys)
    assert rc == 0 and "READY for supervised operation" in out and "[fail]" not in out


def test_an_unreadable_store_and_an_old_python_fail(repo, as_human, capsys, monkeypatch):
    hooks.install(repo)
    monkeypatch.setattr(cli, "_hook_python", lambda: ("3.9.6", True))
    human.store_path().parent.mkdir(parents=True, exist_ok=True)
    human.store_path().write_text("{not json")
    rc, out = doctor(repo, capsys)
    assert rc == 1 and "human store unreadable" in out and "needs 3.10+" in out


def test_a_guard_from_an_earlier_version_is_named_as_such(repo, capsys, monkeypatch):
    good_python(monkeypatch)
    settings = repo / hooks.SETTINGS_REL
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": hooks._GUARD_MATCHER, "hooks": [
        {"type": "command", "command": hooks._OLD_PRE_TOOL_USE_CMDS[-1]}]}]}}))
    rc, out = doctor(repo, capsys)
    assert rc == 1 and "guard hook in .claude/settings.json: an earlier version" in out


def test_an_enrolled_name_with_no_check_value_here_fails(repo, capsys, monkeypatch):
    good_python(monkeypatch)
    hooks.install(repo)
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "humans": {"someone": {"fp": "0" * 16}}}))
    rc, out = doctor(repo, capsys)
    assert rc == 1 and "no matching check value on this machine for someone" in out
