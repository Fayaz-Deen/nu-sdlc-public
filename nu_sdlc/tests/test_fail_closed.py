"""The guard fails closed for protected actions when it cannot decide, and stays out of the way of
ordinary work. Covers: import failure, crash, timeout, malformed input, missing state, MCP."""

import io
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from nu_sdlc import hooks
from nu_sdlc._hooks import block_handwritten_state as h
from nu_sdlc._hooks import fallback

SIGNOFF_LINE = "Operator-" + "Signoff: me"      # split so this file's own text is not a sign-off line
PUSH = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
EDIT = {"tool_name": "Edit", "tool_input": {"file_path": "/w/app/src/x.py", "old_string": "a", "new_string": "b"}}
READ_LS = {"tool_name": "Bash", "tool_input": {"command": "ls -la src"}}

PROTECTED_PAYLOADS = [
    PUSH,
    {"tool_name": "Bash", "tool_input": {"command": "git merge feature/US-1"}},
    {"tool_name": "Bash", "tool_input": {"command": "git -C /w commit -m x"}},
    {"tool_name": "Bash", "tool_input": {"command": "git rebase main"}},
    {"tool_name": "Bash", "tool_input": {"command": "gh pr create --title x"}},
    {"tool_name": "Bash", "tool_input": {"command": "nu-sdlc " + "signoff US-ABCDEFGHIJKL"}},
    {"tool_name": "Bash", "tool_input": {"command": "python3 -m nu_sdlc human " + "enroll --name x"}},
    {"tool_name": "Bash", "tool_input": {"command": "nu-sdlc readiness " + "approve"}},
    {"tool_name": "Write", "tool_input": {"file_path": "/w/p/nu-sdlc/stories/US-X.md", "content": "x"}},
    {"tool_name": "Write", "tool_input": {"file_path": "/w/p/nu-sdlc/.ledger/events.jsonl", "content": "x"}},
    {"tool_name": "Edit", "tool_input": {"file_path": "/w/p/.claude/settings.json", "old_string": "a", "new_string": "b"}},
    {"tool_name": "Write", "tool_input": {"file_path": "/w/p/review.md", "content": SIGNOFF_LINE}},
    {"tool_name": "Bash", "tool_input": {"command": "NU_SDLC_STATE=/tmp/x nu-sdlc gate"}},
    {"tool_name": "mcp__github__create_pull_request", "tool_input": {"title": "x"}},
]
ORDINARY_PAYLOADS = [EDIT, READ_LS,
                     {"tool_name": "Bash", "tool_input": {"command": "python3 -m pytest -q"}},
                     {"tool_name": "Bash", "tool_input": {"command": "git status && git diff"}},
                     {"tool_name": "mcp__github__get_file_contents", "tool_input": {"path": "x"}}]


@pytest.fixture(autouse=True)
def _away_from_this_checkout(monkeypatch, tmp_path):
    """The guard records a refusal in the working folder's project; here that is never this checkout."""
    monkeypatch.chdir(tmp_path)


def run_main(monkeypatch, payload_text: str) -> tuple[int, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload_text))
    err = io.StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    return h.main(), err.getvalue()


# ---- the fallback classifier itself ----

@pytest.mark.parametrize("payload", PROTECTED_PAYLOADS)
def test_fallback_blocks_protected(payload):
    assert fallback.decide(json.dumps(payload), payload["tool_name"], "test")[0] == 2


@pytest.mark.parametrize("payload", ORDINARY_PAYLOADS)
def test_fallback_allows_ordinary(payload):
    assert fallback.decide(json.dumps(payload), payload["tool_name"], "test") == (0, "")


# ---- main(): malformed input, crash, overtime ----

def test_malformed_payload_blocks_protected_text(monkeypatch):
    rc, err = run_main(monkeypatch, '{"tool_name": "Bash", "tool_input": {"command": "git push origin main"')
    assert rc == 2 and "not JSON" in err


def test_malformed_payload_allows_ordinary_text(monkeypatch):
    assert run_main(monkeypatch, "not json at all")[0] == 0


def test_non_object_tool_input_with_push_blocked(monkeypatch):
    rc, _ = run_main(monkeypatch, json.dumps({"tool_name": "Bash", "tool_input": ["git push origin main"]}))
    assert rc == 2


def test_empty_stdin_allowed(monkeypatch):
    assert run_main(monkeypatch, "")[0] == 0


def test_crash_in_decide_blocks_push_allows_edit(monkeypatch):
    def boom(payload):
        raise RuntimeError("bug")
    monkeypatch.setattr(h, "decide", boom)
    rc, err = run_main(monkeypatch, json.dumps(PUSH))
    assert rc == 2 and "RuntimeError" in err
    assert run_main(monkeypatch, json.dumps(EDIT))[0] == 0


def test_crash_in_mcp_decision_blocks_write_tool(monkeypatch):
    monkeypatch.setattr(h, "_decide_mcp", lambda *a: 1 / 0)
    payload = {"tool_name": "mcp__some_server__update_thing", "tool_input": {"x": "y"}}
    assert run_main(monkeypatch, json.dumps(payload))[0] == 2
    payload = {"tool_name": "mcp__some_server__list_things", "tool_input": {"x": "y"}}
    assert run_main(monkeypatch, json.dumps(payload))[0] == 0


@pytest.mark.skipif(not hasattr(__import__("signal"), "SIGALRM"), reason="needs SIGALRM")
def test_overtime_blocks_push(monkeypatch):
    monkeypatch.setattr(h, "WATCHDOG_SEC", 1)
    monkeypatch.setattr(h, "decide", lambda payload: (time.sleep(5), (0, ""))[1])
    t = time.time()
    rc, err = run_main(monkeypatch, json.dumps(PUSH))
    assert rc == 2 and "ran past" in err and time.time() - t < 4


@pytest.mark.skipif(not hasattr(__import__("signal"), "SIGALRM"), reason="needs SIGALRM")
def test_overtime_allows_edit(monkeypatch):
    monkeypatch.setattr(h, "WATCHDOG_SEC", 1)
    monkeypatch.setattr(h, "decide", lambda payload: (time.sleep(5), (0, ""))[1])
    assert run_main(monkeypatch, json.dumps(EDIT))[0] == 0


# ---- the commit gate: an error in the gate refuses the commit when state exists ----

def test_commit_gate_error_refuses_commit_with_state(tmp_path, monkeypatch):
    (tmp_path / "nu-sdlc").mkdir()
    (tmp_path / "nu-sdlc" / "config.json").write_text("{}")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    from nu_sdlc import gate
    monkeypatch.setattr(gate, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("gate bug")))
    errs = h._gate_problems(str(tmp_path))
    assert errs and "could not run" in errs[0]


def test_commit_gate_absent_state_allows(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert h._gate_problems(str(tmp_path)) == []


def test_bad_state_override_refuses_commit(tmp_path, monkeypatch):
    (tmp_path / "nu-sdlc").mkdir()
    (tmp_path / "nu-sdlc" / "config.json").write_text("{}")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("NU_SDLC_STATE", "relative/elsewhere")
    assert h._gate_problems(str(tmp_path))


# ---- the shell wrapper when python cannot run the guard ----

def _shell(payload: dict, tmp_path: Path, broken: bool) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if broken:   # a python3 that cannot import nu_sdlc: a shim that fails the way an ImportError does
        shim = tmp_path / "bin"
        shim.mkdir(exist_ok=True)
        py = shim / "python3"
        py.write_text("#!/bin/sh\necho 'ModuleNotFoundError: No module named nu_sdlc' >&2\nexit 1\n")
        py.chmod(py.stat().st_mode | stat.S_IEXEC)
        env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    else:
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    return subprocess.run(["sh", "-c", hooks._PRE_TOOL_USE_CMD], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30,
                          cwd=tmp_path)                     # a refusal is recorded in the working folder's project


@pytest.mark.parametrize("payload", PROTECTED_PAYLOADS)
def test_shell_import_failure_blocks_protected(payload, tmp_path):
    r = _shell(payload, tmp_path, broken=True)
    assert r.returncode == 2, r.stderr
    assert "did not run" in r.stderr


@pytest.mark.parametrize("payload", [p for p in ORDINARY_PAYLOADS if not p["tool_name"].startswith("mcp__")])
def test_shell_import_failure_allows_ordinary(payload, tmp_path):
    assert _shell(payload, tmp_path, broken=True).returncode == 0


def test_shell_import_failure_blocks_every_mcp_tool(tmp_path):
    # without python the shell cannot read a tool name safely: every MCP call waits for the guard
    r = _shell({"tool_name": "mcp__github__get_file_contents", "tool_input": {}}, tmp_path, broken=True)
    assert r.returncode == 2


def test_shell_working_guard_blocks_push_and_allows_edit(tmp_path):
    assert _shell(PUSH, tmp_path, broken=False).returncode == 2
    assert _shell(EDIT, tmp_path, broken=False).returncode == 0


def _silent_python(tmp_path: Path, body: str) -> dict:
    """A python3 on PATH that exits 0 without deciding: a shim, or a planted .pth that ends the process."""
    shim = tmp_path / "bin"
    shim.mkdir(exist_ok=True)
    py = shim / "python3"
    py.write_text(f"#!/bin/sh\n{body}\n")
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    return {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}


@pytest.mark.parametrize("body", [
    "exit 0",                                               # a no-op shim
    "cat >/dev/null; echo nu-sdlc-guard-allow; exit 0",     # claims to allow, without this call's token
    f'exec "{sys.executable}" -c "import sys; sys.exit(0)"',  # a real python whose startup code exits 0
])
def test_shell_exit_zero_without_the_token_blocks_protected(body, tmp_path):
    env = _silent_python(tmp_path, body)
    r = subprocess.run(["sh", "-c", hooks._PRE_TOOL_USE_CMD], input=json.dumps(PUSH),
                       capture_output=True, text=True, env=env, timeout=30, cwd=tmp_path)
    assert r.returncode == 2, r.stderr
    assert "did not run" in r.stderr
    edit = subprocess.run(["sh", "-c", hooks._PRE_TOOL_USE_CMD], input=json.dumps(EDIT),
                          capture_output=True, text=True, env=env, timeout=30, cwd=tmp_path)
    assert edit.returncode == 0                             # ordinary work goes on


def test_guard_prints_the_token_only_when_it_allows(monkeypatch):
    monkeypatch.setenv("NU_SDLC_GUARD_NONCE", "abc123")
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert run_main(monkeypatch, json.dumps(EDIT))[0] == 0
    assert out.getvalue() == "nu-sdlc-guard-allow abc123\n"
    out.truncate(0), out.seek(0)
    assert run_main(monkeypatch, json.dumps(PUSH))[0] == 2
    assert out.getvalue() == ""


# ---- install replaces the fail-open command of earlier versions ----

def test_merge_replaces_old_fail_open_command():
    old = {"hooks": {"PreToolUse": [{"matcher": hooks._GUARD_MATCHER, "hooks": [
        {"type": "command", "timeout": 20, "command": hooks._OLD_PRE_TOOL_USE_CMDS[0]},
        {"type": "command", "command": "my-own-hook"}]}]}}
    merged, changed = hooks.merge(old)
    cmds = [x["command"] for g in merged["hooks"]["PreToolUse"] for x in g["hooks"]]
    assert changed and hooks._PRE_TOOL_USE_CMD in cmds and "my-own-hook" in cmds
    assert hooks._OLD_PRE_TOOL_USE_CMDS[0] not in cmds
    assert hooks.merge(merged)[1] is False


def test_merge_replaces_the_command_without_the_allow_token():
    old = {"hooks": {"PreToolUse": [{"matcher": hooks._GUARD_MATCHER, "hooks": [
        {"type": "command", "timeout": 20, "command": hooks._OLD_PRE_TOOL_USE_CMDS[-1]}]}]}}
    merged, changed = hooks.merge(old)
    cmds = [x["command"] for g in merged["hooks"]["PreToolUse"] for x in g["hooks"]]
    assert changed and hooks._PRE_TOOL_USE_CMD in cmds and hooks._OLD_PRE_TOOL_USE_CMDS[-1] not in cmds
