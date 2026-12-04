"""Part 4: no lost update on a story file. Each single-line writer re-reads the file under a lock and
applies its one change to the fresh text, so two processes that change one story keep both changes."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, status, verify  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def _story(root):
    ep = artifacts.new_artifact(root, "epic", "E")
    return artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "async-review"},
                                  acs=[("first", "shell true"), ("second", "shell true")])


def test_a_writer_with_a_stale_copy_does_not_undo_another_writers_change(tmp_path):
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    one, two = artifacts.find(tmp_path, s.id), artifacts.find(tmp_path, s.id)    # two processes' reads
    artifacts.set_field(one, "Blast-Radius", "src/")
    artifacts.set_verified(two, 1, "yes (2026-12-04)")                          # `two` never saw Blast-Radius
    artifacts.set_tier(tmp_path, s.id, "hard-gate")
    artifacts.set_field(two, "Points", "3")
    fresh = artifacts.find(tmp_path, s.id)
    assert fresh.fields["Blast-Radius"] == "src/" and fresh.fields["Points"] == "3"
    assert fresh.tier == "hard-gate" and fresh.acs[0].verified == "yes (2026-12-04)"
    assert two.fields["Blast-Radius"] == "src/" and two.tier == "hard-gate"     # the copy follows the file


def test_the_status_write_keeps_a_change_made_after_the_read(tmp_path):
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    stale = artifacts.find(tmp_path, s.id)
    artifacts.set_depends_on(tmp_path, s.id, [])
    artifacts.set_field(artifacts.find(tmp_path, s.id), "Blast-Radius", "lib/")
    artifacts.set_field(stale, "Status", "Ready")
    assert artifacts.find(tmp_path, s.id).fields["Blast-Radius"] == "lib/"


def test_set_tier_checks_the_tier_in_the_file_not_in_a_stale_copy(tmp_path, monkeypatch):
    import pytest
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    stale = artifacts.find(tmp_path, s.id)                         # async-review
    artifacts.set_tier(tmp_path, s.id, "hard-gate")
    monkeypatch.setattr(artifacts, "find", lambda root, aid: stale)  # the read happened before the raise
    with pytest.raises(SystemExit, match="only tighten"):
        artifacts.set_tier(tmp_path, s.id, "async-review")
    monkeypatch.undo()
    assert artifacts.find(tmp_path, s.id).tier == "hard-gate"


_WRITER = """
import sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from nu_sdlc import artifacts
root, sid, key = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
for i in range(40):
    s = artifacts.find(root, sid)
    artifacts.set_field(s, key, f"{{key.lower()}}{{i}}")
"""


def test_two_interleaved_writers_keep_both_changes(tmp_path):
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    script = tmp_path / "writer.py"
    script.write_text(_WRITER.format(repo=str(REPO)))
    procs = [subprocess.Popen([sys.executable, str(script), str(tmp_path), s.id, key]) for key in ("Points", "Blast-Radius")]
    assert [p.wait(timeout=120) for p in procs] == [0, 0]
    fresh = artifacts.find(tmp_path, s.id)
    assert fresh.fields["Points"] == "points39" and fresh.fields["Blast-Radius"] == "blast-radius39"


def test_verify_run_and_a_tier_change_at_once_keep_both(tmp_path):
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    stale = artifacts.find(tmp_path, s.id)             # the coordinator read the story before the tier change
    artifacts.set_tier(tmp_path, s.id, "hard-gate")
    assert verify.run_story(tmp_path, stale)["all_pass"]
    fresh = artifacts.find(tmp_path, s.id)
    assert fresh.tier == "hard-gate" and all(ac.passed for ac in fresh.acs)
    report = json.loads((tmp_path / "nu-sdlc" / ".ledger" / "verify-report.json").read_text())
    assert report[s.id]["all_pass"]


def test_a_transition_keeps_a_field_written_since_the_story_was_read(tmp_path, monkeypatch):
    from nu_sdlc import cli
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = _story(tmp_path)
    real_find = artifacts.find
    stale = real_find(tmp_path, s.id)
    artifacts.set_field(real_find(tmp_path, s.id), "Points", "5")
    monkeypatch.setattr(status, "find", lambda root, aid: stale)     # transition works from the stale read
    assert status.transition(tmp_path, s.id, "Blocked") == []
    fresh = real_find(tmp_path, s.id)
    assert fresh.status == "Blocked" and fresh.fields["Points"] == "5"
