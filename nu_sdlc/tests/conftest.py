"""Tests run the same whether pytest is launched from a human terminal or from
inside Claude Code (which exports CLAUDECODE=1). Tests that exercise a
human-only path act as the human unless they set the agent environment
themselves (see test_human_boundary.py)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture(autouse=True)
def _act_as_human(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("NU_SDLC_HUMAN", raising=False)
    monkeypatch.delenv("NU_SDLC_STATE", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)   # the guard's commit check reads it


def run_git(path, *args):
    """git with a fixed author and no signing, so a test needs no machine configuration."""
    r = subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def git():
    return run_git


@pytest.fixture
def repo(tmp_path, git):
    """A product repo: a git repository on `main` with one commit, one test file and an
    initialised state root."""
    from nu_sdlc import cli
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text("VALUE = 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_value():\n    assert True\n")
    (tmp_path / ".gitignore").write_text("__pycache__/\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return tmp_path
