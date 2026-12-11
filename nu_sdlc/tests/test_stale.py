"""`nu-sdlc stale`: a planning document changed after a later stage was built on it."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, dashboard, memory, stale  # noqa: E402


def planned(repo, tmp_path, shared=False):
    epic = artifacts.new_artifact(repo, "epic", "Checkout totals")
    brd, prd = tmp_path / "brd.md", tmp_path / ("brd.md" if shared else "prd.md")
    for p in {brd, prd}:
        p.write_text("# doc\n")
        os.utime(p, (time.time() - 3600, time.time() - 3600))       # written an hour before the stages logged ok
    memory.log_event(repo, "02-brd", "nu-prd-creator", epic.id, "ok", note=f"doc={brd}")
    memory.log_event(repo, "03-prd", "nu-prd-creator", epic.id, "ok", note=f"doc={prd}")
    memory.log_event(repo, "06-tickets", "nu-prd-creator", epic.id, "ok", note="1 stories")
    story = artifacts.new_artifact(repo, "story", "Round", fields={"Epic": epic.id}, acs=[("a", "shell true")])
    return epic, story, brd, prd


def touch_later(p):
    future = time.time() + 120
    os.utime(p, (future, future))


def test_unchanged_documents_are_not_stale(repo, tmp_path, capsys):
    planned(repo, tmp_path)
    assert stale.findings(repo) == []
    assert cli.main(["--root", str(repo), "stale"]) == 0 and "stale: none" in capsys.readouterr().out


def test_a_brd_changed_after_later_stages_names_them_and_the_open_stories(repo, tmp_path, capsys):
    epic, story, brd, _ = planned(repo, tmp_path)
    touch_later(brd)
    found = stale.findings(repo)
    assert [(f["of"], f["after"]) for f in found] == [("02-brd", "03-prd"), ("02-brd", "06-tickets")]
    assert found[1]["stories"] == [story.id] and found[0]["stories"] == []
    assert cli.main(["--root", str(repo), "stale", epic.id]) == 1
    out = capsys.readouterr().out
    assert "rescope.md" in out and story.id in out
    assert any(a["kind"] == "stale document" for a in dashboard.collect(repo)["attention"])


def test_one_shared_document_is_not_stale_against_itself(repo, tmp_path):
    _, _, brd, _ = planned(repo, tmp_path, shared=True)
    touch_later(brd)
    assert [(f["of"], f["after"]) for f in stale.findings(repo)] == [("02-brd", "06-tickets"), ("03-prd", "06-tickets")]
