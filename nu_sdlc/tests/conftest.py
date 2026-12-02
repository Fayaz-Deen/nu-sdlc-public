"""Tests run the same whether pytest is launched from a human terminal or from
inside Claude Code (which exports CLAUDECODE=1). Tests that exercise a
human-only path act as the human unless they set the agent environment
themselves (see test_human_boundary.py)."""
import pytest


@pytest.fixture(autouse=True)
def _act_as_human(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("NU_SDLC_HUMAN", raising=False)
