"""Evidence provenance: the floor records what it ran on; a clean run ignores files no commit holds;
a later change of the check commands makes the recorded pass stale."""
import json

from nu_sdlc import cli, evidence, floor, memory
from nu_sdlc.tests.test_floor import commit, set_commands, story  # noqa: F401  (fixture)


def _evidence_events(repo, sid):
    return [evidence.parse(e["note"]) for e in memory.read_events(repo, artifact_id=sid) if evidence.parse(e["note"])]


def test_floor_records_evidence_bound_to_the_commit(repo, story, git):  # noqa: F811
    rep = floor.run(repo, story.id)
    rec = _evidence_events(repo, story.id)[-1]
    assert rec["commit"] == rep["commit"] == git(repo, "rev-parse", "HEAD")
    assert rec["sha"] == rep["evidence"]["sha256"] and rec["isolated"] == "no"


def test_an_ignored_file_that_changes_the_result_is_seen_and_a_clean_run_excludes_it(repo, story, git):  # noqa: F811
    (repo / ".gitignore").write_text("local-flag\n")
    commit(repo, git, "ignore")
    (repo / "local-flag").write_text("x")                      # a developer-local file, in no commit
    set_commands(repo, test="test -f local-flag")               # the result depends on it
    dirty_rep = floor.run(repo, story.id)
    assert dirty_rep["ok"] is True and "local-flag" in dirty_rep["evidence"]["ignored_present"]
    clean_rep = floor.run(repo, story.id, clean=True)
    assert clean_rep["ok"] is False and clean_rep["evidence"]["isolated"] is True
    assert _evidence_events(repo, story.id)[-1]["isolated"] == "yes"


def test_a_clean_run_leaves_no_worktree_behind(repo, story, git):  # noqa: F811
    floor.run(repo, story.id, clean=True)
    assert git(repo, "worktree", "list").count("\n") == 0


def test_changed_commands_make_the_floor_evidence_stale(repo, story, git):  # noqa: F811
    assert floor.run(repo, story.id)["ok"]
    assert floor.release_problems(repo, story.id) == []
    set_commands(repo, test="true && echo different")
    probs = floor.release_problems(repo, story.id)
    assert probs and "stale" in probs[0] and "commands changed" in probs[0]


def test_a_new_commit_makes_the_floor_stale(repo, story, git):  # noqa: F811
    assert floor.run(repo, story.id)["ok"]
    (repo / "x.py").write_text("x = 1\n")
    commit(repo, git)
    assert "again" in floor.release_problems(repo, story.id)[0]


def test_lock_files_are_read_from_the_commit_not_the_checkout(repo, git):
    (repo / "package-lock.json").write_text("{}")
    head = commit(repo, git, "lock")
    before = evidence.locks_hash(repo, head)
    (repo / "package-lock.json").write_text('{"changed": true}')     # uncommitted: not part of the commit
    assert evidence.locks_hash(repo, head) == before
    assert "package-lock.json" in evidence.locks_at(repo, head)


def test_the_evidence_note_names_no_environment_value(repo, story, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CI", "secret-looking-value")
    floor.run(repo, story.id)
    notes = " ".join(e["note"] for e in memory.read_events(repo, artifact_id=story.id))
    assert "secret-looking-value" not in notes


def test_cli_clean_flag(repo, story, capsys):  # noqa: F811
    assert cli.main(["--root", str(repo), "verify", "floor", story.id, "--clean"]) == 0
    assert "clean worktree" in capsys.readouterr().out
