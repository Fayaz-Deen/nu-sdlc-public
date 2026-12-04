"""Part 2: a story's changed paths measured from git, one comparison for declared and measured paths,
scheduling on both, the floor's own diff, undeclared paths and late overlaps. The audit's C1, C-2
and C2 as tests."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, cli, floor, gate, gitio, index, loop, memory, paths, release,  # noqa: E402
                     status, verify)
from conftest import run_git  # noqa: E402


def set_config(repo, **changes):
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def epic(root):
    return artifacts.new_artifact(root, "epic", "E")


def new_story(root, ep, title, radius="", tier="autonomous"):
    fields = {"Epic": ep.id, "Tier": tier, **({"Blast-Radius": radius} if radius else {})}
    s = artifacts.new_artifact(root, "story", title, fields=fields, acs=[("G W T", "shell true")])
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "ok")
    index.write(root)
    return s


def move(root, sid, *targets):
    for t in targets:
        assert status.transition(root, sid, t) == [], t
    index.write(root)


def commit(root, message="change"):
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", message)
    return run_git(root, "rev-parse", "HEAD")


def write(root, rel, text="x = 1\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def start(root, s):
    run_git(root, "switch", "-q", "main")
    move(root, s.id, "Ready")
    branch.start(root, s.id)
    move(root, s.id, "In Progress")


def measured(root, sid):
    return gitio.measured_paths(root, artifacts.find(root, sid))


# ---------- C-2: one comparison ----------

@pytest.mark.parametrize("a,b,expected", [
    (["src/*.py"], ["src/app.py"], True),
    (["*"], ["anything/at/all"], True),
    (["a/x.py"], ["a/"], True),
    (["src/Auth.py"], ["src/auth.py"], True),                 # case is ignored: when unsure, overlap
    (["src/auth/"], ["src/auth/login.py"], True),
    (["src/auth/"], ["src/authz.py"], False),
    (["src/a*"], ["srcx/b.py"], False),
    (["docs/"], ["src/"], False),
])
def test_overlap_is_one_conservative_comparison(a, b, expected):
    assert paths.overlap(a, b) is expected and paths.overlap(b, a) is expected


@pytest.mark.parametrize("raw,expected", [
    ("./a/x.py", "a/x.py"), ("a//b/", "a/b/"), (".", "*"), ("src/*.py", "src/*.py"),
])
def test_normalise_strips_dot_slash(raw, expected):
    assert paths.normalise(raw) == expected


@pytest.mark.parametrize("raw", ["../x", "a/../b", "/etc/passwd", "C:/x", "a\\b"])
def test_normalise_refuses_a_path_that_leaves_the_repo(raw):
    with pytest.raises(ValueError):
        paths.normalise(raw)


def test_covers_reads_folders_files_and_globs():
    assert paths.covers("src/", "src/a/b.py") and paths.covers("src", "src/a.py") and paths.covers("a.py", "a.py")
    assert paths.covers("src/*.py", "src/a.py") and paths.covers("*", "x")
    assert not paths.covers("src/a.py", "src/a.pyc") and not paths.covers("src", "srcx/a.py")
    assert not paths.covers("src/a.py", "SRC/A.PY") and paths.covers("src/a.py", "SRC/A.PY", fold=True)


# ---------- measuring ----------

def test_a_draft_story_measures_nothing_and_a_started_one_without_a_record_cannot_be_measured(rp):
    ep = epic(rp)
    s = new_story(rp, ep, "S", "a/")
    assert measured(rp, s.id) == set()
    move(rp, s.id, "Ready")
    artifacts.set_field(artifacts.find(rp, s.id), "Status", "In Progress")   # moved before `branch start` was needed
    index.write(rp)
    assert measured(rp, s.id) is None


def test_committed_renamed_deleted_staged_and_untracked_paths_are_measured(rp):
    write(rp, "old/name.py")
    write(rp, "gone.py")
    commit(rp, "base files")
    s = new_story(rp, epic(rp), "S", "x/")
    start(rp, s)
    write(rp, "a/new.py")
    run_git(rp, "mv", "old/name.py", "old/renamed.py")
    run_git(rp, "rm", "-q", "gone.py")
    commit(rp, "work")
    write(rp, "staged.py")
    run_git(rp, "add", "staged.py")
    write(rp, "app.py", "VALUE = 9\n")                         # unstaged
    write(rp, "untracked/file.txt")
    assert measured(rp, s.id) == {"a/new.py", "old/name.py", "old/renamed.py", "gone.py", "staged.py",
                                  "app.py", "untracked/file.txt"}


def test_a_shallow_clone_cannot_be_measured(rp, tmp_path):
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    commit(rp)
    for i in range(3):
        run_git(rp, "switch", "-q", "main")
        write(rp, f"m{i}.py")
        commit(rp, f"main {i}")
    clone = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-single-branch", f"file://{rp}", str(clone)],
                   check=True, capture_output=True)
    run_git(clone, "branch", "-q", f"feature/{s.id}-s", f"origin/feature/{s.id}-s")
    (clone / "nu-sdlc").symlink_to(rp / "nu-sdlc")
    assert measured(clone, s.id) is None


def test_a_worktree_on_a_detached_head_with_the_storys_commit_cannot_be_measured(rp, tmp_path, monkeypatch):
    s = new_story(rp, epic(rp), "S", "a/")
    wt = tmp_path / "wt"
    run_git(rp, "worktree", "add", "-q", "--detach", str(wt), "main")
    move(rp, s.id, "Ready")
    monkeypatch.setenv("NU_SDLC_STATE", str(rp / "nu-sdlc"))       # a coordinator's worktree shares the state
    branch.start(wt, s.id)
    move(rp, s.id, "In Progress")
    write(wt, "a/x.py")
    commit(wt)
    assert measured(rp, s.id) == {"a/x.py"}
    run_git(wt, "switch", "-q", "--detach")
    write(wt, "a/y.py")
    assert measured(rp, s.id) is None


def test_a_worktree_whose_folder_is_gone_holds_nothing_uncommitted(rp, tmp_path, monkeypatch):
    import shutil
    s = new_story(rp, epic(rp), "S", "a/")
    wt = tmp_path / "wt"
    run_git(rp, "worktree", "add", "-q", "--detach", str(wt), "main")
    move(rp, s.id, "Ready")
    monkeypatch.setenv("NU_SDLC_STATE", str(rp / "nu-sdlc"))
    branch.start(wt, s.id)
    move(rp, s.id, "In Progress")
    write(wt, "a/x.py")
    commit(wt)
    shutil.rmtree(wt)                                           # a crashed coordinator's folder, never pruned
    assert measured(rp, s.id) == {"a/x.py"}


# ---------- scheduling: C1, shared paths, unmeasurable ----------

def test_probe_c1_an_undeclared_change_is_seen_by_scheduling(rp):
    ep = epic(rp)
    a = new_story(rp, ep, "A", "a/")
    b = new_story(rp, ep, "B", "b/")
    start(rp, a)
    write(rp, "b/shared.py")
    commit(rp, "A changes b/")
    run_git(rp, "switch", "-q", "main")
    p = loop.plan(rp)
    assert [a.id, b.id] not in p["parallel_groups"] and {a.id, b.id} <= set(p["ready"])
    rc, out = loop.next_stories(rp, 2, "run-x")
    assert [w["story"] for w in out["stories"]] == [a.id]
    rc, out = loop.next_stories(rp, 1, "run-y")
    assert rc == loop.EXIT_CLAIMED and out["waiting"][0]["story"] == b.id


def test_a_shared_path_makes_a_story_run_alone_and_plan_says_why(rp):
    ep = epic(rp)
    a = new_story(rp, ep, "A", "db/migrations/")
    b = new_story(rp, ep, "B", "b/")
    p = loop.plan(rp)
    assert [a.id] in p["parallel_groups"]
    row = next(r for r in p["stories"] if r["id"] == a.id)
    assert "shared path" in row["runs_alone"] and next(r for r in p["stories"] if r["id"] == b.id)["runs_alone"] is None


def test_an_unmeasurable_story_runs_alone_and_plan_says_why(rp):
    ep = epic(rp)
    a = new_story(rp, ep, "A", "a/")
    new_story(rp, ep, "B", "b/")
    move(rp, a.id, "Ready")
    artifacts.set_field(artifacts.find(rp, a.id), "Status", "In Progress")   # moved before `branch start` was needed
    index.write(rp)
    p = loop.plan(rp)
    assert [a.id] in p["parallel_groups"]
    assert "cannot be measured" in next(r for r in p["stories"] if r["id"] == a.id)["runs_alone"]


# ---------- the floor's own diff: C2 ----------

def test_probe_c2_after_a_rebase_the_floor_counts_only_the_storys_own_changes(rp):
    write(rp, "tests/test_auth.py", "def test_x():\n    assert True\n")
    commit(rp, "a test")
    ep = epic(rp)
    s1 = new_story(rp, ep, "One", "src/auth/, tests/, .github/")
    s2 = new_story(rp, ep, "Two", "docs/")
    start(rp, s2)
    write(rp, "docs/readme.md", "two\n")
    commit(rp, "S2 docs")
    start(rp, s1)
    write(rp, "src/auth/session.py")
    run_git(rp, "rm", "-q", "tests/test_auth.py")
    write(rp, ".github/workflows/ci.yml", "on: push\n")
    commit(rp, "S1 work")
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--no-ff", "-m", "merge S1", f"feature/{s1.id}-one")
    run_git(rp, "switch", "-q", f"feature/{s2.id}-two")
    run_git(rp, "-c", "user.name=t", "-c", "user.email=t@example.com", "rebase", "-q", "main")
    rep = floor.run(rp, s2.id)
    assert rep["ok"] and rep["guard"] == [] and artifacts.find(rp, s2.id).tier == "autonomous"
    assert measured(rp, s2.id) == {"docs/readme.md"}


# ---------- undeclared paths ----------

def test_an_undeclared_path_is_reported_by_the_floor_and_refused_at_release(rp):
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    write(rp, "lib/extra.py")
    write(rp, "README.md", "docs\n")                          # a release path: exempt
    write(rp, "tests/test_new.py", "def test_n():\n    assert True\n")   # an added test file: exempt
    commit(rp)
    assert floor.run(rp, s.id)["ok"]
    notes = [e["note"] for e in memory.read_events(rp, stage="11-verification", agent="nu-sdlc", artifact_id=s.id)]
    assert "undeclared: lib/extra.py" in notes
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    problems = release.coverage_problems(rp, artifacts.find(rp, s.id))
    assert problems and "lib/extra.py" in problems[0] and "nu-sdlc field" in problems[0]
    assert any("lib/extra.py" in e for e in gate.run(rp, release=True, story=s.id))
    with pytest.raises(SystemExit, match="does not cover"):
        cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", "a/"])
    assert cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", "a/, lib/extra.py"]) == 0
    assert release.coverage_problems(rp, artifacts.find(rp, s.id)) == []
    assert any(e["note"].startswith("Blast-Radius set to a/, lib/extra.py") for e in memory.read_events(rp, artifact_id=s.id))


def test_an_undeclared_sensitive_path_raises_the_tier(rp):
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    write(rp, "lib/password_reset.py")
    commit(rp)
    floor.run(rp, s.id)
    assert artifacts.find(rp, s.id).tier == "async-review"


@pytest.mark.parametrize("value", ["../outside", "/etc/x", "a/../../b"])
def test_the_field_command_refuses_a_path_that_leaves_the_repo(rp, value):
    s = new_story(rp, epic(rp), "S", "a/")
    with pytest.raises(SystemExit):
        cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", value])


def test_the_field_command_normalises_entries(rp, capsys):
    s = new_story(rp, epic(rp), "S", "a/")
    assert cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", "./src//a.py, docs/"]) == 0
    assert artifacts.find(rp, s.id).fields["Blast-Radius"] == "src/a.py, docs/"


# ---------- late overlap ----------

def test_a_late_overlap_holds_the_story_that_started_second(rp):
    ep = epic(rp)
    first = new_story(rp, ep, "First", "a/")
    second = new_story(rp, ep, "Second", "b/")
    start(rp, first)
    write(rp, "a/x.py")
    commit(rp)
    start(rp, second)
    write(rp, "b/y.py")
    write(rp, "a/x.py", "x = 2\n")                             # also touches the first story's path
    commit(rp)
    p = loop.plan(rp)
    waits = next(r for r in p["stories"] if r["id"] == second.id)["waits_for"]
    assert [w["kind"] for w in waits] == ["overlap"] and first.id in waits[0]["detail"]
    assert first.id in p["ready"] and second.id not in p["ready"]
    rep = floor.run(rp, second.id)
    assert not rep["ok"] and any(r.startswith(f"overlap with {first.id}") for r in rep["reasons"])
    run_git(rp, "switch", "-q", f"feature/{first.id}-first")
    assert floor.run(rp, first.id)["ok"]                        # the first goes on


def test_after_the_first_is_merged_the_second_passes_once_rebased(rp):
    ep = epic(rp)
    first = new_story(rp, ep, "First", "a/")
    second = new_story(rp, ep, "Second", "a/, b/")
    start(rp, first)
    write(rp, "a/x.py")
    commit(rp)
    start(rp, second)
    write(rp, "b/y.py")
    commit(rp)
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--no-ff", "-m", "merge first", f"feature/{first.id}-first")
    artifacts.set_field(artifacts.find(rp, first.id), "Status", "Done")   # merged and closed
    index.write(rp)
    run_git(rp, "switch", "-q", f"feature/{second.id}-second")
    rep = floor.run(rp, second.id)
    assert not rep["ok"] and any("rebase" in r and first.id in r for r in rep["reasons"])
    run_git(rp, "-c", "user.name=t", "-c", "user.email=t@example.com", "rebase", "-q", "main")
    assert floor.run(rp, second.id)["ok"]


# ---------- review fixes: items 1, 2, 4 and 8 ----------

def _verified_with_review(root, sid):
    assert verify.run_story(root, artifacts.find(root, sid))["all_pass"]
    move(root, sid, "Verified")
    artifacts.new_artifact(root, "review", "r", fields={"Story": sid, "Author": "Engineering", "Reviewer": "QA",
                                                        "Verdict": "pass"})
    index.write(root)


def test_work_that_is_not_on_the_storys_branch_is_neither_released_nor_done(rp):
    """Item 1 (probe p9): the branch stays at its start commit, the work reaches main another way."""
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    br = gitio.current_branch(rp)
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "switch", "-q", "-c", "elsewhere")
    write(rp, "a/x.py")
    write(rp, "z/evil.py")
    commit(rp, "real work, off the story branch")
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--ff-only", "elsewhere")
    run_git(rp, "switch", "-q", br)
    assert floor.run(rp, s.id)["ok"]                            # the floor checks a commit, and this one is clean
    _verified_with_review(rp, s.id)
    problems = release.coverage_problems(rp, artifacts.find(rp, s.id))
    assert problems == [f"{s.id}: the story's branch holds no change of its own - its work is not on its branch; "
                        "a human abandons a story that needs no change"]
    assert problems[0] in gate.run(rp, release=True, story=s.id)
    run_git(rp, "switch", "-q", "main")
    assert problems[0] in status.transition(rp, s.id, "Done")


def test_a_fast_forward_then_two_later_merges_keep_the_storys_paths(rp):
    """Item 2 (probe p1): the story's tip is on main's first-parent line."""
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    write(rp, "b/hidden.py")
    commit(rp, "work")
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--ff-only", f"feature/{s.id}-s")
    assert measured(rp, s.id) == {"a/x.py", "b/hidden.py"}
    for name in ("other", "third"):
        run_git(rp, "switch", "-q", "-c", name)
        write(rp, f"{name}.py")
        commit(rp, name)
        run_git(rp, "switch", "-q", "main")
        run_git(rp, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
        assert measured(rp, s.id) == {"a/x.py", "b/hidden.py"}


def test_a_story_merged_on_the_second_parent_side_keeps_its_paths_after_later_merges(rp):
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    commit(rp, "work")
    run_git(rp, "switch", "-q", "main")
    write(rp, "m.py")
    commit(rp, "main moves on")
    run_git(rp, "merge", "-q", "--no-ff", "-m", "merge S", f"feature/{s.id}-s")
    assert measured(rp, s.id) == {"a/x.py"}
    run_git(rp, "switch", "-q", "-c", "other")
    write(rp, "o.py")
    commit(rp, "o")
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--no-ff", "-m", "merge other", "other")
    assert measured(rp, s.id) == {"a/x.py"}


@pytest.mark.parametrize("value", ["*", ".", "**", "*/x", "*.py", "a/, *"])
def test_the_field_command_refuses_an_entry_with_no_literal_first_segment(rp, value):
    """Item 4 (probe p5b): a Blast-Radius names folders or files."""
    s = new_story(rp, epic(rp), "S", "a/")
    with pytest.raises(SystemExit, match="name the folders or files"):
        cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", value])
    assert artifacts.find(rp, s.id).fields["Blast-Radius"] == "a/"


def test_new_story_refuses_such_an_entry_too(rp, capsys):
    ep = epic(rp)
    with pytest.raises(SystemExit, match="name the folders or files"):
        cli.main(["--root", str(rp), "new", "story", "S", "--epic", ep.id, "--field", "Blast-Radius=*",
                  "--ac", "x", "--verify", "shell true"])


def test_an_older_story_with_a_star_still_overlaps_everything(rp):
    ep = epic(rp)
    old = new_story(rp, ep, "Old", "*")                          # written before the field refused it
    other = new_story(rp, ep, "Other", "b/")
    assert [old.id] in loop.plan(rp)["parallel_groups"] and [other.id] in loop.plan(rp)["parallel_groups"]


def test_release_paths_are_repo_relative_files_folders_or_globs(rp):
    """Item 8 (probe p4): a `docs` segment deeper in a path, or a `changelog` prefix, is code."""
    assert artifacts.load_config(rp)["release_paths"] == ["*.md", "docs/", "CHANGELOG*"]
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    for rel in ("a/x.py", "src/docs/payment.py", "changelog_service/core.py", "docs/guide.txt", "CHANGELOG",
                "src/README.md", "README.md", "docs/sub/page.txt"):
        write(rp, rel)
    commit(rp)
    out, _ = release.undeclared(rp, artifacts.find(rp, s.id))
    # round 2, item 8: `*.md` is a top-level markdown file only, so src/README.md is code too
    assert out == ["changelog_service/core.py", "src/README.md", "src/docs/payment.py"]


def test_evidence_goes_stale_after_a_change_under_a_nested_docs_folder(rp):
    s = new_story(rp, epic(rp), "S", "a/, src/")
    start(rp, s)
    write(rp, "a/x.py")
    first = commit(rp)
    write(rp, "docs/page.txt")
    docs = commit(rp, "docs")
    assert release.current(rp, first, docs)
    write(rp, "src/docs/payment.py")
    code = commit(rp, "code in a folder named docs")
    assert not release.current(rp, first, code)


def test_a_release_paths_entry_that_would_exempt_every_file_is_ignored_and_reported(rp):
    """Round 3, item 5: `.`, `*` and `**` are reported like an entry that cannot be read."""
    set_config(rp, release_paths=[".", "*", "**", "*.md", "CHANGELOG"])
    usable, bad = release.release_paths(rp)
    assert usable == ["*.md", "CHANGELOG"] and len(bad) == 3
    errs = gate.run(rp)
    assert sum("release_paths" in e for e in errs) == 3
    assert release.is_release_path("CHANGELOG", usable) and not release.is_release_path("CHANGELOG/x.py", usable)


def test_an_unusable_release_paths_entry_is_ignored_and_reported(rp):
    set_config(rp, release_paths=["*.md", "../outside"])
    errs = gate.run(rp)
    assert any("release_paths" in e and "../outside" in e for e in errs)
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    write(rp, "README.md")
    commit(rp)
    assert release.undeclared(rp, artifacts.find(rp, s.id))[0] == []


# ---------- round 2: items 4, 7 and 8 ----------

@pytest.mark.parametrize("path,expected", [
    ("README.md", True), ("CHANGELOG.md", True), ("CHANGELOG", True), ("docs/guide.md", True),
    ("docs/sub/conf.py", True), ("docs", True),
    ("src/prompts/system.md", False), ("CHANGELOG_svc/core.py", False), ("a.md/x.py", False),
    ("src/docs/payment.py", False), ("changelog.md", True), ("src/readme.MD", False), ("CHANGELOG/run.py", False),
])
def test_a_release_path_glob_does_not_cross_a_slash(rp, path, expected):
    """Item 8 (attack b8): `*` and `?` stay inside one segment; a trailing `/` is a folder."""
    usable, _ = release.release_paths(rp)
    assert release.is_release_path(path, usable) is expected


def test_the_gate_reports_a_too_wide_blast_radius_on_an_open_story(rp):
    """Item 4 (attack b4): a hand edit of the field is caught; a Done story is history."""
    ep = epic(rp)
    s = new_story(rp, ep, "S", "a/")
    artifacts.set_field(artifacts.find(rp, s.id), "Blast-Radius", "*")
    index.write(rp)
    assert any(s.id in e and "Blast-Radius" in e and "nu-sdlc field" in e for e in gate.run(rp))
    artifacts.set_field(artifacts.find(rp, s.id), "Status", "Done")
    index.write(rp)
    assert not any("Blast-Radius" in e for e in gate.run(rp))


def test_a_branch_whose_only_change_is_a_release_path_has_no_change_of_its_own(rp):
    """Item 4 (attack a1): a README tweak on the branch, the real work elsewhere."""
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "README.md", "tweak\n")
    commit(rp, "trivial")
    problems = release.coverage_problems(rp, artifacts.find(rp, s.id))
    assert problems and "holds no change of its own" in problems[0]


def test_a_documentation_story_may_change_only_release_paths(rp):
    s = new_story(rp, epic(rp), "S", "docs/, README.md")
    start(rp, s)
    write(rp, "docs/guide.md", "how\n")
    write(rp, "README.md", "link\n")
    commit(rp, "docs")
    assert release.coverage_problems(rp, artifacts.find(rp, s.id)) == []


def test_status_measures_each_story_once_for_the_repo_and_every_epic(rp, monkeypatch, capsys):
    """Item 15 of the first round: `status` asks the state once per epic; one measurement serves all."""
    eps = [epic(rp) for _ in range(3)]
    stories = [new_story(rp, eps[i], f"S{i}", f"s{i}/") for i in range(3)]
    for i, s in enumerate(stories):
        start(rp, s)
        write(rp, f"s{i}/x.py")
        commit(rp, f"work {i}")
    real, calls = gitio.measure, []

    def counted(root, story, cache=None):
        calls.append(story.id)
        return real(root, story, cache)
    monkeypatch.setattr(gitio, "measure", counted)
    assert cli.main(["--root", str(rp), "status"]) == 0
    assert sorted(calls) == sorted(s.id for s in stories)
    capsys.readouterr()


def test_a_changed_or_deleted_test_file_needs_no_declaration(rp):
    """Item 7: any test file is exempt; scheduling still sees it."""
    write(rp, "tests/test_old.py", "def test_o():\n    assert True\n")
    commit(rp, "a test on main")
    s = new_story(rp, epic(rp), "S", "a/")
    start(rp, s)
    write(rp, "a/x.py")
    write(rp, "tests/test_app.py", "def test_value():\n    assert 1\n")      # changed
    run_git(rp, "rm", "-q", "tests/test_old.py")                                # deleted
    commit(rp, "work and tests")
    assert release.undeclared(rp, artifacts.find(rp, s.id))[0] == []
    entries, _ = paths.effective(rp, artifacts.find(rp, s.id), {})
    assert "tests/test_app.py" in entries and "tests/test_old.py" in entries
