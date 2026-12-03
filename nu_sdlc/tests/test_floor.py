"""The verify floor: checks on the story's current commit, and the release rule built on it."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, floor, gate, index, memory  # noqa: E402


def make_story(repo, tier="autonomous"):
    epic = artifacts.new_artifact(repo, "epic", "E")
    story = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic.id, "Tier": tier},
                                   acs=[("G W T", "shell true")])
    index.write(repo)
    return story


def set_commands(repo, **commands):
    path = repo / "nu-sdlc" / "config.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "commands": commands}))


@pytest.fixture
def story(repo):
    s = make_story(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    return s


def commit(repo, git, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def states(report):
    return {c["check"]: c["state"] for c in report["checks"]}


def test_a_failing_command_fails_the_floor(repo, story, git):
    set_commands(repo, test="echo boom; exit 3")
    report = floor.run(repo, story.id)
    assert report["ok"] is False and states(report)["test"] == "fail"
    assert report["checks"][0]["tail"] == ["boom"] and report["reasons"] == ["test failed"]
    assert floor.last_result(repo, story.id) == ("fail", git(repo, "rev-parse", "HEAD"))
    assert cli.main(["--root", str(repo), "verify", "floor", story.id]) == 1


def test_an_absent_command_is_not_configured_and_null_is_off(repo, story):
    set_commands(repo, test="true", lint=None)
    report = floor.run(repo, story.id)
    assert states(report) == {"test": "pass", "lint": "off (human)", "format": "not configured",
                              "typecheck": "not configured"}
    assert report["ok"] is True
    assert cli.main(["--root", str(repo), "verify", "floor", story.id]) == 0


def test_a_planted_secret_fails_the_floor(repo, story, git):
    (repo / "settings.py").write_text("KEY = '" + "AKIA" + "ABCDEFGHIJKLMNOP" + "'\n")   # split: this file is scanned too
    commit(repo, git)
    report = floor.run(repo, story.id)
    assert report["ok"] is False and report["secrets"] == ["settings.py: matches secret pattern (aws access key id)"]


def test_a_secret_that_was_there_before_the_story_is_not_the_storys_fault(repo, git):
    (repo / "old.py").write_text("KEY = '" + "AKIA" + "ABCDEFGHIJKLMNOP" + "'\n")
    commit(repo, git, "old")
    s = make_story(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    assert floor.run(repo, s.id)["ok"] is True


def _delete_a_test(repo):
    (repo / "tests" / "test_app.py").unlink()


def _skip_a_test(repo):
    (repo / "tests" / "test_app.py").write_text(
        "import pytest\n\n\n@pytest.mark.skip\ndef test_value():\n    assert True\n")


def _change_a_workflow(repo):
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text("on: push\n")


@pytest.mark.parametrize("change,finding", [
    (_delete_a_test, "test file deleted: tests/test_app.py"),
    (_skip_a_test, "skip marker added in tests/test_app.py: skip"),
    (_change_a_workflow, "CI workflow changed: .github/workflows/ci.yml"),
])
def test_a_guard_finding_raises_the_tier_and_does_not_fail_the_floor(repo, story, git, change, finding):
    change(repo)
    commit(repo, git)
    report = floor.run(repo, story.id)
    assert report["ok"] is True and report["guard"] == [finding]
    assert artifacts.find(repo, story.id).tier == "hard-gate"
    assert finding in memory.read_events(repo, artifact_id=story.id)[-2]["note"]


def test_a_new_test_file_is_not_a_finding(repo, story, git):
    (repo / "tests" / "test_more.py").write_text("def test_more():\n    assert 1 + 1 == 2\n")
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == [] and artifacts.find(repo, story.id).tier == "autonomous"


@pytest.mark.parametrize("path,expected", [
    ("tests/test_app.py", True), ("src/__tests__/app.js", True), ("pkg/app_test.go", True),
    ("web/app.test.tsx", True), ("web/app.spec.js", True), ("src/AppTest.java", True),
    ("src/AppTests.kt", True), ("conftest.py", True), ("spec/models/user_spec.rb", True),
    ("src/UserTest.php", True), ("e2e/login.cy.ts", True),
    ("app.py", False), ("src/contest.py", False), ("docs/testing.md", False),
])
def test_what_counts_as_a_test_file(path, expected):
    assert floor.is_test_file(path) is expected


def test_the_floor_refuses_an_uncommitted_change(repo, story):
    (repo / "app.py").write_text("VALUE = 2\n")
    with pytest.raises(SystemExit, match="app.py"):
        floor.run(repo, story.id)


def test_the_floor_fails_without_a_start_commit(repo):
    s = make_story(repo)                               # `branch start` never ran: nothing to measure the diff from
    set_commands(repo, test="true")
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "no start commit" in report["reasons"][0]


def test_the_floor_fails_when_no_test_command_is_set(repo):
    s = make_story(repo)
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "no test command" in report["reasons"][0]
    set_commands(repo, test=None)                      # a human switched the check off: the floor says so and passes
    assert floor.run(repo, s.id)["ok"] is True


def test_the_floor_runs_only_on_the_storys_branch(repo, story, git):
    git(repo, "switch", "-q", "main")
    with pytest.raises(SystemExit, match="is not on the story's branch"):
        floor.run(repo, story.id)
    assert floor.last_result(repo, story.id) is None


def test_the_release_rule_reads_the_story_branch_not_the_checkout(repo, story, git):
    assert floor.run(repo, story.id)["ok"]
    git(repo, "switch", "-q", "main")
    (repo / "other.py").write_text("X = 1\n")
    commit(repo, git, "unrelated work on main")
    assert floor.release_problems(repo, story.id) == []            # the story branch has not moved
    git(repo, "switch", "-q", artifacts.find(repo, story.id).fields["Branch"])
    (repo / "app.py").write_text("VALUE = 3\n")
    commit(repo, git)
    git(repo, "switch", "-q", "main")
    assert "again" in floor.release_problems(repo, story.id)[0]


def test_the_floor_fails_when_the_start_commit_is_not_behind_the_branch(repo, story, git):
    other = git(repo, "commit-tree", "-m", "elsewhere", git(repo, "rev-parse", "HEAD^{tree}"))   # no parent: unrelated history
    name = artifacts.find(repo, story.id).fields["Branch"]
    memory.log_event(repo, "10-implementation", "nu-sdlc", story.id, "info", note=f"branch {name} from main@{other}")
    artifacts.set_field(artifacts.find(repo, story.id), "Base-SHA", other)
    report = floor.run(repo, story.id)
    assert report["ok"] is False and "is not an ancestor" in report["reasons"][0]


def test_a_hand_edited_start_commit_does_not_hide_the_storys_changes(repo, story, git):
    _delete_a_test(repo)
    head = commit(repo, git)
    artifacts.set_field(artifacts.find(repo, story.id), "Base-SHA", head)     # an edit of the value alone passes the hook
    report = floor.run(repo, story.id)
    assert report["ok"] is False and "differ from what `nu-sdlc branch start` recorded" in report["reasons"][0]
    assert report["guard"] == ["test file deleted: tests/test_app.py"]          # still measured from the recorded commit
    assert branch.start(repo, story.id)["base_sha"] != head                     # `branch start` puts the field back
    assert floor.run(repo, story.id)["ok"] is True


def test_a_new_empty_file_with_the_same_name_is_not_a_move(repo, story, git):
    (repo / "tests" / "test_app.py").unlink()
    (repo / "scratch").mkdir()
    (repo / "scratch" / "test_app.py").write_text("")
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == ["test file deleted: tests/test_app.py"]


def test_an_added_line_that_starts_with_plus_signs_is_still_read(repo, story, git):
    (repo / "web").mkdir()
    (repo / "web" / "app.test.js").write_text("let n = 0;\n")
    commit(repo, git, "a test file")
    (repo / "web" / "app.test.js").write_text("let n = 0;\n++n; it.skip('adds', () => {});\n")
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == ["skip marker added in web/app.test.js: skip"]


def test_a_changed_file_with_a_non_ascii_name_is_still_scanned(repo, story, git):
    (repo / "cl\u00e9.py").write_text("KEY = '" + "AKIA" + "ABCDEFGHIJKLMNOP" + "'\n")
    commit(repo, git)
    report = floor.run(repo, story.id)
    assert report["ok"] is False and report["secrets"][0].startswith("cl\u00e9.py")


@pytest.mark.parametrize("line,marker", [
    ("@pytest.mark.skipif(True, reason='x')", "skipif"), ("    pytest.xfail('later')", "xfail"),
    ("it.skip('adds', () => {})", "skip"), ("xdescribe('calc', () => {})", "xdescribe("),
    ("describe.only('calc', () => {})", "describe.only("), ("    @Ignore", "@Ignore"), ("#[ignore]", "#[ignore]"),
    ("\tt.Skipf(\"flaky %d\", n)", "t.Skip"), ("        raise unittest.SkipTest('no db')", "SkipTest"),
    ("test.todo('later')", "test.todo("), ("skip('not on CI')", "skip("), ("    skip 'pending'", "skip '"),
    ("fit('only this one', () => {})", "fit("),
])
def test_what_counts_as_a_skip_marker(line, marker):
    assert floor.skip_marker([line]) == marker


@pytest.mark.parametrize("line", [
    "def test_blank_rows_are_skipped():", "    assert report.skipped == 0", "    # nothing to see", "risk = 3",
    "    # skip header row", "    model.fit(rows)", "to_skip = 3",
])
def test_a_word_that_only_holds_skip_is_not_a_marker(line):
    assert floor.skip_marker([line]) is None


def test_a_moved_test_file_is_not_a_deletion(repo, story, git):
    (repo / "tests" / "unit").mkdir()
    git(repo, "mv", "tests/test_app.py", "tests/unit/test_app.py")
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == []


def test_a_change_to_the_file_a_check_command_runs_is_a_guard_finding(repo, story, git):
    set_commands(repo, test="make test", lint="npm run lint")
    (repo / "Makefile").write_text("test:\n\ttrue\n")
    (repo / "package.json").write_text(json.dumps({"scripts": {"lint": "true", "build": "tsc"}}))
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == ["check command source changed: Makefile",
                                                 "check command source changed: package.json"]


def test_a_package_json_change_outside_the_check_scripts_is_not_a_finding(repo, git):
    (repo / "package.json").write_text(json.dumps({"scripts": {"test": "true"}, "version": "1.0.0"}))
    commit(repo, git, "manifest")
    s = make_story(repo)
    set_commands(repo, test="npm test")
    branch.start(repo, s.id)
    (repo / "package.json").write_text(json.dumps({"scripts": {"test": "true"}, "version": "1.1.0"}))
    commit(repo, git)
    assert floor.run(repo, s.id)["guard"] == []
    # any script may be the one a check runs (`npm run unit`, a `pretest` hook): every script change counts
    (repo / "package.json").write_text(json.dumps({"scripts": {"test": "true", "pretest": "true"}, "version": "1.1.0"}))
    commit(repo, git)
    assert floor.run(repo, s.id)["guard"] == ["check command source changed: package.json"]


def test_the_release_gate_needs_a_floor_pass_on_the_current_commit(repo, story, git):
    def floor_errors():
        return [e for e in gate.run(repo, release=True, story=story.id) if "verify floor" in e]

    assert "has not run" in floor_errors()[0]
    set_commands(repo, test="false")
    floor.run(repo, story.id)
    assert "failed on commit" in floor_errors()[0]
    set_commands(repo, test="true")
    floor.run(repo, story.id)
    assert floor_errors() == []
    (repo / "app.py").write_text("VALUE = 2\n")
    commit(repo, git)
    assert "again" in floor_errors()[0]
    assert gate.run(repo, release=True) == []          # the repo-wide release gate does not ask for a floor


def test_an_agent_cannot_log_a_floor_result_by_hand(repo, story, git):
    head = git(repo, "rev-parse", "HEAD")
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        cli.main(["--root", str(repo), "log", "11-verification", "nu-sdlc", story.id, "info", "--note", f"floor ok commit={head}"])
    memory.log_event(repo, "11-verification", "nu-qa-reviewer", story.id, "info", note=f"floor ok commit={head}")
    assert floor.last_result(repo, story.id) is None
