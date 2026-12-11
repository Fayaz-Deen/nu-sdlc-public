"""`nu-sdlc feedback`: a person's comment on an item, for the next agent; it authorizes nothing."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, memory  # noqa: E402


def test_feedback_is_recorded_and_listed_per_item(repo, capsys):
    a = artifacts.new_artifact(repo, "epic", "One")
    b = artifacts.new_artifact(repo, "epic", "Two")
    assert cli.main(["--root", str(repo), "feedback", "add", a.id, "Use the brand colours", "--by", "ana"]) == 0
    assert cli.main(["--root", str(repo), "feedback", "add", b.id, "Other"]) == 0
    capsys.readouterr()
    assert cli.main(["--root", str(repo), "feedback", "list", a.id]) == 0
    out = capsys.readouterr().out
    assert "ana: Use the brand colours" in out and "Other" not in out
    e = memory.read_events(repo, stage="feedback", artifact_id=a.id)[-1]
    assert e["agent"] == "feedback:ana" and e["outcome"] == "info"


def test_feedback_on_an_unknown_id_or_empty_text_is_refused(repo):
    a = artifacts.new_artifact(repo, "epic", "One")
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "feedback", "add", "US-NOPE", "x"])
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "feedback", "add", a.id, "  "])
