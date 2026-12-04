"""`branch start`: the story's branch, its two header fields, and the dirty-tree refusal."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, index  # noqa: E402


def make_story(repo, tier="autonomous", fields=None):
    """`fields` are the in-flight story's Origin and Branch, which only `adopt` sets."""
    epic = artifacts.new_artifact(repo, "epic", "E")
    story = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic.id, "Tier": tier}, owned=fields,
                                   acs=[("G W T", "shell true")])
    index.write(repo)
    return story


def set_config(repo, **changes):
    path = repo / "nu-sdlc" / "config.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))


def test_branch_start_creates_the_branch_and_writes_both_fields(repo, git):
    s = make_story(repo)
    main_sha = git(repo, "rev-parse", "main")
    out = branch.start(repo, s.id)
    name = f"feature/{s.id}-do-thing"
    assert out == {"story": s.id, "branch": name, "base": "main", "base_sha": main_sha, "created": True}
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == name
    fields = artifacts.find(repo, s.id).fields
    assert fields["Branch"] == name and fields["Base-SHA"] == main_sha
    assert branch.start(repo, s.id)["created"] is False            # a second call changes nothing


def test_branch_start_refuses_a_dirty_tree(repo, git):
    s = make_story(repo)
    (repo / "app.py").write_text("VALUE = 2\n")
    with pytest.raises(SystemExit, match="not clean"):
        branch.start(repo, s.id)
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main" and "Branch" not in artifacts.find(repo, s.id).fields


def test_branch_start_keeps_the_branch_of_an_in_flight_story(repo, git):
    main_sha = git(repo, "rev-parse", "main")
    git(repo, "switch", "-q", "-c", "wip")
    (repo / "app.py").write_text("VALUE = 2\n")
    git(repo, "commit", "-q", "-am", "wip")
    git(repo, "switch", "-q", "main")
    s = make_story(repo, fields={"Origin": "in-flight", "Branch": "wip"})
    out = branch.start(repo, s.id)
    assert out["branch"] == "wip" and out["created"] is False and out["base_sha"] == main_sha
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "wip"


def test_branch_start_follows_the_branch_pattern(repo):
    set_config(repo, branch_pattern="story/{id}")
    s = make_story(repo)
    assert branch.start(repo, s.id)["branch"] == f"story/{s.id}"


def test_branch_start_moves_uncommitted_in_flight_work_onto_a_new_branch(repo, git):
    head = git(repo, "rev-parse", "HEAD")
    (repo / "app.py").write_text("VALUE = 2\n")                       # what `adopt` found: uncommitted work
    s = make_story(repo, fields={"Origin": "in-flight", "Branch": "<working-tree>"})
    out = branch.start(repo, s.id)
    assert out["created"] is True and out["base_sha"] == head and out["branch"] == f"feature/{s.id}-do-thing"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == out["branch"]
    assert (repo / "app.py").read_text() == "VALUE = 2\n"
    assert artifacts.find(repo, s.id).fields["Branch"] == out["branch"]


def test_branch_start_refuses_a_switch_that_would_change_tracked_state(repo, git):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "track the state folder")
    git(repo, "switch", "-q", "-c", "other")
    s = make_story(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "state on other")                 # the story exists on `other` only
    with pytest.raises(SystemExit, match="state folder"):
        branch.start(repo, s.id)
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "other"
    assert artifacts.find(repo, s.id).id == s.id


@pytest.mark.parametrize("pattern", ["story/{id.x}", "story/{id!z}", "story/{"])
def test_a_bad_branch_pattern_is_refused_in_plain_words(repo, pattern):
    set_config(repo, branch_pattern=pattern)
    s = make_story(repo)
    with pytest.raises(SystemExit, match="branch_pattern"):
        branch.start(repo, s.id)


@pytest.fixture
def origin(repo, git, tmp_path_factory):
    bare = tmp_path_factory.mktemp("origin") / "app.git"
    git(repo, "init", "-q", "--bare", "-b", "main", str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "-u", "origin", "main")
    return bare


def test_branch_start_begins_from_the_remote_base_when_it_is_ahead(repo, origin, git, tmp_path_factory):
    work = tmp_path_factory.mktemp("teammate") / "w"
    git(repo, "clone", "-q", str(origin), str(work))
    (work / "new.py").write_text("X = 1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "a teammate's work")
    git(work, "push", "-q", "origin", "main")
    s = make_story(repo)
    out = branch.start(repo, s.id)
    assert out["base_sha"] == git(work, "rev-parse", "HEAD") and (repo / "new.py").is_file()


def test_branch_start_keeps_local_commits_that_are_not_pushed(repo, origin, git):
    (repo / "local.py").write_text("Y = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "local, not pushed")
    s = make_story(repo)
    out = branch.start(repo, s.id)
    assert out["base_sha"] == git(repo, "rev-parse", "main") and (repo / "local.py").is_file()
