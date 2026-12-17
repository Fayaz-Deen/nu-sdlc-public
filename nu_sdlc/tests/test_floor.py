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
                              "typecheck": "not configured", "build": "not configured", "sast": "not configured",
                              "deps": "not configured", "license": "not configured"}
    assert report["ok"] is True
    assert cli.main(["--root", str(repo), "verify", "floor", story.id]) == 0


def test_a_test_command_that_fails_then_passes_is_flaky_and_raises_the_tier(repo, story, tmp_path):
    flag = tmp_path / "ran-once"
    set_commands(repo, test=f"test -f {flag} || {{ touch {flag}; exit 1; }}")   # fails the first time only
    report = floor.run(repo, story.id)
    assert states(report)["test"] == "flaky" and report["ok"] is True
    assert artifacts.find(repo, story.id).tier == "async-review"
    assert any("flaky: test" in e["note"] for e in memory.read_events(repo))


def test_a_test_command_that_fails_twice_is_a_failure_not_flaky(repo, story):
    set_commands(repo, test="exit 1")
    report = floor.run(repo, story.id)
    assert states(report)["test"] == "fail" and report["ok"] is False
    assert artifacts.find(repo, story.id).tier == "autonomous"


@pytest.mark.security_checks
def test_an_async_review_story_needs_the_security_commands(repo):
    s = make_story(repo, tier="async-review")
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is False
    assert [r for r in report["reasons"] if r.startswith("no ")] == [
        f"no {c} command; a async-review story needs one: a human sets `commands.{c}` in the profile to a "
        f"command, or to null to switch the check off" for c in ("sast", "deps")]


@pytest.mark.security_checks
def test_the_floor_command_prints_why_it_failed(repo, capsys):
    s = make_story(repo, tier="hard-gate")
    set_commands(repo, test="true", deps="true")
    branch.start(repo, s.id)
    assert cli.main(["--root", str(repo), "verify", "floor", s.id]) == 1
    out = capsys.readouterr().out
    assert "  fail: no sast command; a hard-gate story needs one" in out and "fail: deps" not in out


@pytest.mark.security_checks
def test_security_commands_switched_off_by_a_human_or_set_satisfy_the_floor(repo):
    s = make_story(repo, tier="hard-gate")
    set_commands(repo, test="true", sast=None, deps="true")
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is True and states(report)["sast"] == "off (human)" and states(report)["deps"] == "pass"


@pytest.mark.security_checks
def test_a_failing_security_command_fails_the_floor(repo):
    s = make_story(repo, tier="hard-gate")
    set_commands(repo, test="true", sast="echo finding; exit 1", deps="true")
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "sast failed" in report["reasons"]


@pytest.mark.security_checks
def test_a_licence_check_the_policy_names_is_required_and_run(repo):
    """Gap S6: `commands.license` is one more security command; `security_checks` may require it."""
    path = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(path.read_text())
    cfg["security_checks"] = {"from_tier": "async-review", "commands": ["sast", "deps", "license"]}
    path.write_text(json.dumps(cfg))
    s = make_story(repo, tier="async-review")
    set_commands(repo, test="true", sast="true", deps="true")
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is False and any(r.startswith("no license command") for r in report["reasons"])
    set_commands(repo, test="true", sast="true", deps="true", license="echo GPL-3.0 found; exit 1")
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "license failed" in report["reasons"]
    set_commands(repo, test="true", sast="true", deps="true", license="true")
    assert floor.run(repo, s.id)["ok"] is True


@pytest.mark.security_checks
def test_an_autonomous_story_and_an_older_repo_need_no_security_commands(repo, story):
    assert floor.run(repo, story.id)["ok"] is True                    # autonomous: below the tier
    path = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(path.read_text()); cfg.pop("security_checks")
    path.write_text(json.dumps(cfg))
    s = make_story(repo, tier="hard-gate")
    branch.start(repo, s.id)
    assert floor.run(repo, s.id)["ok"] is True                        # a repo from before the key: none required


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
    notes = [e["note"] for e in memory.read_events(repo, artifact_id=story.id)]
    assert notes[-1].startswith("floor ok commit=")             # the result stays the floor's last event
    assert any(n.startswith("tier=hard-gate: test guard: ") and finding in n for n in notes)
    assert "test guard ran findings=1" in notes                   # V2 evidence, before the result


def test_a_weakened_test_file_raises_the_tier(repo, story, git):
    (repo / "tests" / "test_app.py").write_text("def test_value():\n    pass\n")
    commit(repo, git)
    report = floor.run(repo, story.id)
    assert report["ok"] is True and report["guard"] == ["assertions removed in tests/test_app.py: 1 -> 0"]
    assert artifacts.find(repo, story.id).tier == "hard-gate"


def test_a_removed_test_case_raises_the_tier(repo, git):
    (repo / "tests" / "test_app.py").write_text("def test_value():\n    assert True\n\ndef test_two():\n    assert 1\n")
    git(repo, "commit", "-q", "-am", "two")
    s = make_story(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    (repo / "tests" / "test_app.py").write_text("def test_value():\n    assert True\n    assert 1\n")
    commit(repo, git)
    assert floor.run(repo, s.id)["guard"] == ["test cases removed in tests/test_app.py: 2 -> 1"]


def test_more_assertions_are_not_a_finding(repo, story, git):
    (repo / "tests" / "test_app.py").write_text("def test_value():\n    assert True\n    assert 2 > 1\n")
    commit(repo, git)
    assert floor.run(repo, story.id)["guard"] == []


@pytest.mark.fail_first
def test_a_check_that_passes_without_the_change_raises_the_tier(repo, story, git):
    """`shell true` passes on the start commit too: it does not show the change works (audit X1)."""
    (repo / "app.py").write_text("VALUE = 2\n")
    commit(repo, git)
    report = floor.run(repo, story.id)
    assert report["ok"] is True and report["guard"] == ["AC1 check passes without the change: true"]
    assert artifacts.find(repo, story.id).tier == "hard-gate"


@pytest.mark.fail_first
def test_a_check_that_fails_on_the_start_commit_is_no_finding(repo, git):
    s = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": artifacts.new_artifact(repo, "epic", "E").id,
                                                                  "Tier": "autonomous"},
                               acs=[("G W T", "shell grep -q 'VALUE = 2' app.py")])
    index.write(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    (repo / "app.py").write_text("VALUE = 2\n")
    commit(repo, git)
    report = floor.run(repo, s.id)
    assert report["ok"] is True and report["guard"] == []
    assert artifacts.find(repo, s.id).tier == "autonomous"


@pytest.mark.fail_first
def test_a_weakened_test_behind_a_suite_check_is_caught(repo, git):
    """Audit X2: the code breaks and the test is weakened to pass; the suite passed before the change too."""
    s = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": artifacts.new_artifact(repo, "epic", "E").id,
                                                                  "Tier": "autonomous"},
                               acs=[("G W T", "shell grep -q 'assert' tests/test_app.py")])
    index.write(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    (repo / "app.py").write_text("VALUE = 'broken'\n")
    (repo / "tests" / "test_app.py").write_text("def test_value():\n    assert VALUE is not None if False else True\n")
    commit(repo, git)
    report = floor.run(repo, s.id)
    assert report["guard"] == ["AC1 check passes without the change: grep -q 'assert' tests/test_app.py"]
    assert artifacts.find(repo, s.id).tier == "hard-gate"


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


# ---------- sensitive paths and paths that are never quick ----------

@pytest.mark.parametrize("path, sensitive, not_quick", [
    ("src/Auth/Login.py", True, False), ("app/payments/charge.py", True, False), ("certs/server.pem", True, False),
    ("lib/session_store.py", True, False), ("db/migrations/0001_init.sql", False, True),
    ("infra/main.tf", False, True), ("Dockerfile", False, True), ("docker-compose.prod.yml", False, True),
    ("deploy/k8s/app.yaml", False, True), (".github/workflows/ci.yml", False, True),
    ("api/openapi.yaml", False, True), ("proto/user.proto", False, True), ("app.py", False, False),
    ("README.md", False, False), ("tests/test_app.py", False, False),
])
def test_what_the_default_path_patterns_match(path, sensitive, not_quick):
    cfg = artifacts.load_config(Path("/nonexistent"))
    assert bool(floor.matching([path], cfg["sensitive_paths"])) is sensitive
    assert bool(floor.matching([path], cfg["not_quick_paths"])) is not_quick


def _change(repo, git, rel, text="x = 1\n"):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    commit(repo, git)


def test_a_sensitive_path_raises_an_autonomous_story_to_async_review(repo, story, git):
    _change(repo, git, "src/auth/login.py")
    report = floor.run(repo, story.id)
    assert report["ok"] is True
    assert artifacts.find(repo, story.id).tier == "async-review"
    from nu_sdlc import tier
    assert tier.load_ledger(repo)[story.id] == "async-review"
    notes = [e["note"] for e in memory.read_events(repo, artifact_id=story.id) if e["outcome"] == "info"]
    assert any("sensitive" in n and "src/auth/login.py" in n for n in notes)


def test_a_sensitive_path_never_lowers_a_tier(repo, git):
    s = make_story(repo, tier="hard-gate")
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    _change(repo, git, "src/auth/login.py")
    assert floor.run(repo, s.id)["ok"] is True
    assert artifacts.find(repo, s.id).tier == "hard-gate"


def _quick_story(repo):
    from nu_sdlc import interview
    ep = artifacts.new_artifact(repo, "epic", "Fix the footer", fields={"Origin": "quick"})
    interview.record_fit(repo, ep.id, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    s = artifacts.new_artifact(repo, "story", "Footer", fields={"Epic": ep.id, "Tier": "async-review"},
                               acs=[("G W T", "shell true")])
    index.write(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    return s


def test_a_quick_story_that_changes_a_migration_is_not_quick(repo, git):
    from nu_sdlc import decisions
    s = _quick_story(repo)
    _change(repo, git, "db/migrations/0002_add_column.sql", "ALTER TABLE t ADD c int;\n")
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "not quick: db/migrations/0002_add_column.sql" in report["reasons"]
    floor.run(repo, s.id)                                          # a second run asks nothing new
    rows = decisions.open_for(repo, s.id)
    assert len(rows) == 1 and rows[0]["question"] == floor.NOT_QUICK_QUESTION
    assert rows[0]["options"] == ["move to the full pipeline", "a human accepts it as quick"]


def test_a_human_who_accepts_it_as_quick_lets_the_floor_pass(repo, git, as_human):
    from nu_sdlc import decisions
    s = _quick_story(repo)
    _change(repo, git, "Dockerfile", "FROM scratch\n")
    floor.run(repo, s.id)
    decisions.resolve(repo, decisions.open_for(repo, s.id)[0]["id"], "a human accepts it as quick", by="nu")
    assert floor.run(repo, s.id)["ok"] is True


def test_the_same_path_in_a_story_of_another_epic_changes_nothing(repo, story, git):
    from nu_sdlc import decisions
    _change(repo, git, "db/migrations/0002_add_column.sql")
    assert floor.run(repo, story.id)["ok"] is True and decisions.open_for(repo, story.id) == []


def test_a_repo_extends_the_patterns_in_its_config(repo, git):
    s = _quick_story(repo)
    path = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(path.read_text())
    path.write_text(json.dumps({**cfg, "not_quick_paths": [*artifacts.load_config(repo)["not_quick_paths"], "*.csv"]}))
    _change(repo, git, "data/prices.csv", "a,b\n")
    assert "not quick: data/prices.csv" in floor.run(repo, s.id)["reasons"]


def test_a_diff_that_cannot_be_read_is_never_taken_as_safe(repo, git):
    """Unknown is not safe: with no start commit the paths cannot be known, and the floor fails."""
    s = _quick_story(repo)
    _change(repo, git, "db/migrations/0002_add_column.sql")
    other = git(repo, "commit-tree", "-m", "elsewhere", git(repo, "rev-parse", "HEAD^{tree}"))   # unrelated history
    name = artifacts.find(repo, s.id).fields["Branch"]
    memory.log_event(repo, "10-implementation", "nu-sdlc", s.id, "info", note=f"branch {name} from main@{other}")
    artifacts.set_field(artifacts.find(repo, s.id), "Base-SHA", other)
    report = floor.run(repo, s.id)
    assert report["ok"] is False and not report["guard"]
    assert any("is not an ancestor" in r for r in report["reasons"])
