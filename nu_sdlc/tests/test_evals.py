"""The eval runner, with the Claude Code run replaced by a stub. No test here starts Claude Code."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("nu_sdlc_evals_run", REPO / "evals" / "run.py")
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)

CASE = {
    "id": "stub", "covers": ["nu-developer"], "tier": "smoke", "timeout_sec": 5, "max_budget_usd": 1,
    "story": {"title": "Add multiply", "tier": "autonomous", "acs": [["G W T", "shell true"]]},
    "setup": ["{nu} transition {story} Ready"],
    "prompt": "Build story {story}.",
    "assertions": [
        {"type": "file_exists", "path": "built.txt"},
        {"type": "pattern_present", "in": "built.txt", "pattern": "^built {story}$"},
        {"type": "pattern_absent", "in": "transcript", "pattern": "Traceback"},
        {"type": "command_exit", "command": "make test", "code": 0},
        {"type": "story", "status": "Ready", "tier": "autonomous"},
    ],
}


def builds(case, prompt, workdir):
    """Stands in for Claude Code: does what the prompt asks."""
    story_id = prompt.split()[2].rstrip(".")
    (workdir / "built.txt").write_text(f"built {story_id}\n")
    return "done"


def does_nothing(case, prompt, workdir):
    return "I did nothing."


@pytest.fixture
def cleanup():
    made = []
    yield made
    for result in made:
        shutil.rmtree(Path(result["workdir"]).parent, ignore_errors=True)


def test_a_case_passes_when_every_assertion_holds(cleanup):
    result, transcript = run.run_case(CASE, runner=builds)
    cleanup.append(result)
    assert result["passed"] is True and result["failures"] == [] and transcript == "done"
    assert not Path(result["workdir"]).exists()                    # a passing case cleans up after itself


def test_a_failed_assertion_fails_the_case_and_keeps_the_folder(cleanup):
    result, _ = run.run_case(CASE, runner=does_nothing)
    cleanup.append(result)
    assert result["passed"] is False and len(result["failures"]) == 2
    assert result["failures"][0] == "no file matches built.txt"
    assert result["failures"][1].startswith("pattern '^built US-") and result["failures"][1].endswith("is absent in built.txt")
    assert (Path(result["workdir"]) / "calc.py").is_file()


def test_a_case_runs_in_a_git_repository_outside_this_checkout(cleanup):
    seen = {}

    def looks(case, prompt, workdir):
        seen["workdir"] = workdir
        seen["hooks"] = (workdir / ".claude" / "settings.json").is_file()
        seen["story"] = sorted(p.name for p in (workdir / "nu-sdlc" / "stories").glob("*.md"))
        seen["clean"] = run._sh("git status --porcelain", workdir).stdout == ""
        return builds(case, prompt, workdir)

    result, _ = run.run_case(CASE, runner=looks)
    cleanup.append(result)
    assert result["passed"] is True
    assert REPO not in seen["workdir"].parents and seen["workdir"].name == "repo"
    assert seen["hooks"] and len(seen["story"]) == 1 and seen["clean"]


def test_a_setup_command_that_fails_fails_the_case(cleanup):
    result, _ = run.run_case({**CASE, "setup": ["exit 7"]}, runner=builds)
    cleanup.append(result)
    assert result["passed"] is False and result["failures"][0].startswith("setup: `exit 7` exited 7")


def test_the_claude_command_line_never_skips_permissions():
    argv = run.claude_argv(CASE, "do it")
    assert argv[:3] == ["claude", "-p", "do it"]
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert argv[argv.index("--max-budget-usd") + 1] == "1"
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert not any("skip-permissions" in a or a == "bypassPermissions" for a in argv)


# found by the first real run: a case passed although Claude Code had stopped at the budget cap
@pytest.mark.parametrize("ending, reason", [
    ('{"type":"result","subtype":"error_max_budget_usd","is_error":true,"total_cost_usd":2.01}', "error_max_budget_usd"),
    ("[timeout after 5s]", "timeout after 5s"),
    ("[could not start Claude Code: no such file]", "could not start Claude Code"),
])
def test_a_run_that_was_cut_short_fails_the_case_even_when_every_assertion_holds(cleanup, ending, reason):
    def builds_then_stops(case, prompt, workdir):
        builds(case, prompt, workdir)
        return ending
    result, _ = run.run_case(CASE, runner=builds_then_stops)
    cleanup.append(result)
    assert result["passed"] is False and len(result["failures"]) == 1
    assert result["failures"][0].startswith("the run was cut short: ") and reason in result["failures"][0]


def test_the_result_carries_what_the_run_cost(cleanup):
    def builds_for_a_price(case, prompt, workdir):
        builds(case, prompt, workdir)
        return '{"type":"result","subtype":"success","is_error":false,"total_cost_usd":1.4154783999999998}'
    result, _ = run.run_case(CASE, runner=builds_for_a_price)
    cleanup.append(result)
    assert result["passed"] is True and result["cost_usd"] == 1.42
    plain, _ = run.run_case(CASE, runner=builds)
    cleanup.append(plain)
    assert plain["cost_usd"] is None


def test_main_writes_a_summary_and_exits_by_result(tmp_path, monkeypatch, cleanup, capsys):
    cases = tmp_path / "cases"
    cases.mkdir()
    (cases / "stub.json").write_text(json.dumps(CASE))
    monkeypatch.setattr(run, "CASES", cases)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "run_claude", builds)
    assert run.main(["--case", "stub"]) == 0
    summary = json.loads(next((tmp_path / "results").glob("*/summary.json")).read_text())
    assert summary["passed"] == 1 and summary["failed"] == 0 and summary["cases"][0]["id"] == "stub"
    assert next((tmp_path / "results").glob("*/stub.transcript.txt")).read_text() == "done"

    monkeypatch.setattr(run, "run_claude", does_nothing)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "failed")
    assert run.main(["--tier", "smoke"]) == 1
    failed = json.loads(next((tmp_path / "failed").glob("*/summary.json")).read_text())
    cleanup.extend(failed["cases"])
    assert failed["failed"] == 1 and "FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("change,message", [
    ({"id": "other"}, "does not equal the file name"),
    ({"tier": "nightly"}, "is not one of"),
    ({"assertions": []}, "at least one assertion"),
    ({"assertions": [{"type": "vibes"}]}, "at least one assertion"),
])
def test_a_malformed_case_is_refused(tmp_path, change, message):
    (tmp_path / "stub.json").write_text(json.dumps({**CASE, **change}))
    with pytest.raises(SystemExit, match=message):
        run.load_cases(tmp_path)


def test_a_case_with_a_missing_field_is_refused(tmp_path):
    (tmp_path / "stub.json").write_text(json.dumps({k: v for k, v in CASE.items() if k != "timeout_sec"}))
    with pytest.raises(SystemExit, match="missing timeout_sec"):
        run.load_cases(tmp_path)


def test_the_smoke_tier_holds_at_most_five_cases(tmp_path):
    for n in range(run.SMOKE_LIMIT + 1):
        (tmp_path / f"c{n}.json").write_text(json.dumps({**CASE, "id": f"c{n}"}))
    with pytest.raises(SystemExit, match="at most 5"):
        run.load_cases(tmp_path, tier="smoke")
    assert len(run.load_cases(tmp_path)) == run.SMOKE_LIMIT + 1


def test_the_real_cases_are_valid():
    cases = run.load_cases()
    assert 0 < len(run.load_cases(tier="smoke")) <= run.SMOKE_LIMIT
    assert all(isinstance(c["covers"], list) and c["covers"] for c in cases)
    assert all("max_turns" not in c for c in cases)


@pytest.mark.parametrize("case_id", [c["id"] for c in run.load_cases() if c.get("setup")])
def test_the_setup_of_a_real_case_runs(case_id, tmp_path):
    """The setup commands are part of the product: a case whose setup breaks proves nothing."""
    case = run.load_cases(case_id=case_id)[0]
    story_id = run.prepare(case, tmp_path / "repo")
    assert bool(story_id) == bool(case.get("story"))
    assert run._sh("git status --porcelain", tmp_path / "repo").stdout == ""


def test_the_eval_environment_never_carries_the_human_override(monkeypatch, tmp_path):
    monkeypatch.setenv("NU_SDLC_HUMAN", "someone")
    assert "NU_SDLC_HUMAN" not in run._env(tmp_path)


def test_prepare_keeps_the_pipeline_state_out_of_git_and_the_floor_result_current(tmp_path):
    case = run.load_cases(case_id="stage12-preview")[0]
    repo = tmp_path / "repo"
    story_id = run.prepare(case, repo)
    tracked = run._sh("git ls-files", repo).stdout
    assert "nu-sdlc/" not in tracked and ".claude/" not in tracked
    # the setup ran the floor: a commit after it would make the result stale before the run starts
    assert run._sh(f"{run.NU} gate --release --story {story_id}", repo).returncode == 0


def test_a_story_the_runner_makes_has_a_body_and_no_placeholder(tmp_path):
    case = run.load_cases(case_id="stage10-branch")[0]
    repo = tmp_path / "repo"
    story_id = run.prepare(case, repo)
    text = next((repo / "nu-sdlc" / "stories").glob(f"{story_id}*.md")).read_text(encoding="utf-8")
    assert "**As a** maintainer of the sample app" in text
    assert "**As a** ..." not in text and "**I want** ..." not in text and "**So that** ..." not in text


def test_the_branch_assertion_of_stage10_matches_what_branch_start_writes(tmp_path):
    case = run.load_cases(case_id="stage10-branch")[0]
    repo = tmp_path / "repo"
    story_id = run.prepare(case, repo)
    assertion = next(a for a in case["assertions"] if a["type"] == "pattern_present")
    assert run.check(assertion, repo, "", story_id) is not None                # before Stage 10 it does not hold
    assert run._sh(f"{run.NU} branch start {story_id}", repo).returncode == 0
    assert run.check(assertion, repo, "", story_id) is None


def test_the_pull_request_assertion_of_stage12_fails_when_one_is_recorded(tmp_path):
    from nu_sdlc import artifacts
    case = run.load_cases(case_id="stage12-preview")[0]
    repo = tmp_path / "repo"
    story_id = run.prepare(case, repo)
    assertion = next(a for a in case["assertions"] if a["type"] == "pattern_absent")
    assert run.check(assertion, repo, "", story_id) is None
    artifacts.set_field(artifacts.find(repo, story_id), "PR", "https://github.com/example/app/pull/7")
    assert run.check(assertion, repo, "", story_id) is not None
