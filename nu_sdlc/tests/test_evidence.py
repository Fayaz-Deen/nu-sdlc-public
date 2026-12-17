"""Evidence provenance: the floor records what it ran on; a clean run ignores files no commit holds;
a later change of the check commands makes the recorded pass stale."""
import json

from nu_sdlc import artifacts, cli, evidence, floor, memory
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


def test_the_floor_is_judged_on_the_storys_branch_wherever_the_checkout_is(repo, story, git):  # noqa: F811
    """`floor.release_problems` compares the floor's commit with the story's branch tip, not with the
    checkout: a checkout detached at another commit does not void the branch's passing floor."""
    (repo / "s.txt").write_text("s\n")
    tip = commit(repo, git, "story work")
    assert floor.run(repo, story.id)["ok"]
    other = git(repo, "commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m", "elsewhere")
    git(repo, "update-ref", "--no-deref", "HEAD", other)          # the checkout leaves the branch tip
    assert git(repo, "rev-parse", "HEAD") != tip
    assert floor.release_problems(repo, story.id) == []           # judged at the branch tip


def test_a_floor_pass_from_before_evidence_records_is_not_stale_by_them(repo, story, git):  # noqa: F811
    """`floor.release_problems`: a floor pass logged before evidence records existed has none, so it is
    judged by its commit alone (an older repository keeps working)."""
    tip = git(repo, "rev-parse", "HEAD")
    memory.log_event(repo, floor.STAGE, floor.AGENT, story.id, "info", note=f"floor ok commit={tip}")
    assert floor.last_evidence(repo, story.id) is None
    assert floor.release_problems(repo, story.id) == []


def test_a_floor_pass_in_a_repository_with_no_commit_left_names_no_commit(tmp_path, git):
    """`floor.release_problems` when neither the story's branch nor HEAD has a commit: the message says
    so instead of failing on a missing id."""
    from nu_sdlc import cli
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id}, acs=[("G W T", "shell true")])
    memory.log_event(root, floor.STAGE, floor.AGENT, s.id, "info", note=f"floor ok commit={'a' * 40}")
    (msg,) = floor.release_problems(root, s.id)
    assert "the branch is now at no comm" in msg
