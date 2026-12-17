"""Platform evidence: the guard's hook command decides the same in each POSIX shell, and the supported
Python floor is stated once. docs/platform/RUNTIME-PLATFORM-EVIDENCE.md records where these ran."""

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from nu_sdlc import cli, hooks, service_client

ROOT = Path(__file__).resolve().parents[2]
PUSH = {"tool_name": "Bash", "tool_input": {"command": "git " + "push origin main"}}
EDIT = {"tool_name": "Edit", "tool_input": {"file_path": "/w/app/src/x.py", "old_string": "a", "new_string": "b"}}


def _run(shell: str, payload: dict, tmp_path: Path, broken: bool) -> int:
    env = dict(os.environ)
    if broken:   # a python3 on PATH that cannot import nu_sdlc: the shell fallback decides
        shim = tmp_path / "bin"
        shim.mkdir(exist_ok=True)
        py = shim / "python3"
        py.write_text("#!/bin/sh\necho 'ModuleNotFoundError: No module named nu_sdlc' >&2\nexit 1\n")
        py.chmod(py.stat().st_mode | stat.S_IEXEC)
        env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    else:
        env["PYTHONPATH"] = str(ROOT)
    return subprocess.run([shell, "-c", hooks._PRE_TOOL_USE_CMD], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30,
                          cwd=tmp_path).returncode               # a refusal is recorded in the working folder's project


@pytest.mark.parametrize("shell", ["sh", "bash", "zsh", "dash"])
def test_the_guard_command_decides_the_same_in_each_shell(shell, tmp_path):
    # sh is bash on macOS and dash on Debian; Claude Code hands the hook command to a shell
    if not shutil.which(shell):
        pytest.skip(f"{shell} is not installed here")
    for broken in (False, True):
        assert _run(shell, PUSH, tmp_path, broken) == 2, (shell, broken)
        assert _run(shell, EDIT, tmp_path, broken) == 0, (shell, broken)


def test_the_supported_python_floor_is_the_same_everywhere():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    floor = tuple(int(x) for x in re.search(r'requires-python\s*=\s*">=(\d+)\.(\d+)"', text).groups())
    assert cli.SUPPORTED_PYTHON == floor
    assert service_client.MIN_PYTHON == floor
    assert f"Python {floor[0]}.{floor[1]} or newer" in (ROOT / "INSTALL.md").read_text(encoding="utf-8")
