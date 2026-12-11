"""The eval runner, with the Claude Code run replaced by a stub. No test here starts Claude Code."""
import importlib.util
import json
import re
import shutil
import subprocess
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


def _fake_claude(tmp_path, monkeypatch):
    """A stand-in `claude` binary: prints a version and leaves a marker each time it is started."""
    marker = tmp_path / "claude-started"
    exe = tmp_path / "fake-claude"
    exe.write_text(f"#!/bin/sh\ntouch {marker}\necho '9.9.9 (Claude Code)'\n")
    exe.chmod(0o755)
    monkeypatch.setenv("NU_SDLC_EVAL_CLAUDE", str(exe))
    return marker


def test_main_writes_a_summary_and_exits_by_result(tmp_path, monkeypatch, cleanup, capsys):
    cases = tmp_path / "cases"
    cases.mkdir()
    (cases / "stub.json").write_text(json.dumps(CASE))
    monkeypatch.setattr(run, "CASES", cases)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "run_claude", builds)
    _fake_claude(tmp_path, monkeypatch)
    assert run.main(["--case", "stub"]) == 0
    summary = json.loads(next((tmp_path / "results").glob("*/summary.json")).read_text())
    assert summary["passed"] == 1 and summary["failed"] == 0 and summary["cases"][0]["id"] == "stub"
    # a result is evidence for one commit of this checkout
    head = run._sh("git rev-parse HEAD", REPO).stdout.strip()
    assert summary["commit"] == head and isinstance(summary["uncommitted_changes"], bool)
    assert summary["claude_code_version"] == "9.9.9 (Claude Code)"
    assert next((tmp_path / "results").glob("*/stub.transcript.txt")).read_text() == "done"

    monkeypatch.setattr(run, "run_claude", does_nothing)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "failed")
    assert run.main(["--tier", "smoke"]) == 1
    failed = json.loads(next((tmp_path / "failed").glob("*/summary.json")).read_text())
    cleanup.extend(failed["cases"])
    assert failed["failed"] == 1 and "FAIL" in capsys.readouterr().out


def _two_cases(tmp_path, monkeypatch):
    cases = tmp_path / "cases"
    cases.mkdir()
    for case_id in ("a", "b"):
        (cases / f"{case_id}.json").write_text(json.dumps({**CASE, "id": case_id, "max_budget_usd": 5}))
    monkeypatch.setattr(run, "CASES", cases)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    _fake_claude(tmp_path, monkeypatch)


def _summary(tmp_path):
    return json.loads(next((tmp_path / "results").glob("*/summary.json")).read_text())


def test_repeat_runs_each_case_n_times_and_summarises_each_case(tmp_path, monkeypatch, cleanup):
    _two_cases(tmp_path, monkeypatch)
    started = []

    def builds_for_a_price(case, prompt, workdir):
        started.append(case["id"])
        builds(case, prompt, workdir)
        return '{"type":"result","subtype":"success","total_cost_usd":0.5}'
    monkeypatch.setattr(run, "run_claude", builds_for_a_price)
    assert run.main(["--tier", "smoke", "--repeat", "3"]) == 0
    summary = _summary(tmp_path)
    assert started == ["a", "b"] * 3
    assert summary["repeat"] == 3 and summary["spent_usd"] == 3.0 and summary["not_run"] == []
    assert summary["stopped_by_budget"] is False and summary["commit"] == run.tested_checkout()["commit"]
    assert summary["per_case"] == {i: {"runs": 3, "passed": 3, "pass_rate": 1.0, "cost_usd": 1.5} for i in ("a", "b")}
    assert [r["repeat"] for r in summary["cases"]] == [1, 1, 2, 2, 3, 3]
    assert len(list((tmp_path / "results").glob("*/a.*.transcript.txt"))) == 3
    with pytest.raises(SystemExit):
        run.main(["--tier", "smoke", "--repeat", "0"])


def test_budget_stops_launching_and_names_the_cases_not_run(tmp_path, monkeypatch, cleanup):
    _two_cases(tmp_path, monkeypatch)
    started = []

    def costly(case, prompt, workdir):
        started.append(case["id"])
        builds(case, prompt, workdir)
        return '{"type":"result","subtype":"success","total_cost_usd":2.0}'
    monkeypatch.setattr(run, "run_claude", costly)
    assert run.main(["--tier", "smoke", "--repeat", "2", "--budget-usd", "1.5"]) == 0
    summary = _summary(tmp_path)
    assert started == ["a"] and summary["stopped_by_budget"] is True and summary["spent_usd"] == 2.0
    assert summary["not_run"] == ["b"] and summary["per_case"]["b"]["runs"] == 0
    assert summary["per_case"]["a"]["runs"] == 1


def test_a_run_with_no_reported_cost_counts_as_its_cap(tmp_path, monkeypatch, cleanup):
    _two_cases(tmp_path, monkeypatch)
    monkeypatch.setattr(run, "run_claude", builds)                      # no result event: cost unknown
    run.main(["--tier", "smoke", "--budget-usd", "4"])
    summary = _summary(tmp_path)
    assert summary["spent_usd"] == 5.0 and summary["not_run"] == ["b"]


def _gate_summary(tmp_path, **change):
    summary = {"commit": "abc", "uncommitted_changes": False, "repeat": 3,
               "per_case": {"a": {"runs": 3, "passed": 3, "pass_rate": 1.0, "cost_usd": 1.0},
                            "b": {"runs": 3, "passed": 3, "pass_rate": 1.0, "cost_usd": 1.0}}}
    summary.update(change)
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(summary))
    return path


def test_the_gate_passes_a_full_clean_summary_for_the_released_commit(tmp_path, capsys):
    path = _gate_summary(tmp_path)
    assert run.gate(path, "a,b", 1.0, "abc") == []
    assert run.main(["--gate", str(path), "--cases", "a,b", "--commit", "abc"]) == 0
    assert "gate PASS" in capsys.readouterr().out


@pytest.mark.parametrize("change,commit,problem", [
    ({"per_case": {"a": {"runs": 3, "passed": 2, "pass_rate": 0.667}, "b": {"runs": 3, "pass_rate": 1.0}}},
     "abc", "a: pass rate 0.667 is under 1.0"),
    ({}, "def", "the summary is for commit abc, not def"),
    ({"uncommitted_changes": True}, "abc", "uncommitted changes"),
    ({"per_case": {"a": {"runs": 3, "pass_rate": 1.0}}}, "abc", "b: missing, not run"),
    ({"per_case": {"a": {"runs": 3, "pass_rate": 1.0}, "b": {"runs": 0, "pass_rate": None}}}, "abc", "b: missing"),
    ({"per_case": {"a": {"runs": 3, "pass_rate": 1.0}, "b": {"runs": 1, "pass_rate": 1.0}}}, "abc", "b: ran 1 of 3"),
])
def test_the_gate_fails_low_rate_wrong_commit_and_missing_case(tmp_path, capsys, change, commit, problem):
    path = _gate_summary(tmp_path, **change)
    assert any(problem in p for p in run.gate(path, "a,b", 1.0, commit))
    assert run.main(["--gate", str(path), "--cases", "a,b", "--commit", commit]) == 1
    assert "gate FAIL" in capsys.readouterr().out


def test_the_gate_reads_the_smoke_cases_and_a_lower_threshold(tmp_path):
    smoke = [c["id"] for c in run.load_cases(tier="smoke")]
    rows = {i: {"runs": 3, "pass_rate": 0.667} for i in smoke}
    path = _gate_summary(tmp_path, per_case=rows)
    assert run.gate(path, "smoke", 0.6, "abc") == []
    assert len(run.gate(path, "smoke", 1.0, "abc")) == len(smoke)
    assert run.gate(tmp_path / "nope.json", "smoke", 1.0, "abc")[0].startswith("cannot read")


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


def test_the_eval_environment_never_carries_a_passphrase_or_the_users_store(monkeypatch, tmp_path):
    monkeypatch.setenv(run.PASSPHRASE_ENV, "whoever started the runner")
    env = run._env(tmp_path / "repo")
    assert run.PASSPHRASE_ENV not in env
    assert env["NU_SDLC_HUMAN_STORE"] == str(tmp_path / "human-store" / "humans.json")


def test_prepare_enrolls_the_eval_human_and_only_setup_commands_act_as_it(tmp_path):
    """The case's human is enrolled in its own store; `{human}` setups type the passphrase; the
    environment of the Claude Code run (and of every assertion) never holds it."""
    from nu_sdlc import human, loop
    case = {**CASE, "setup": ["{human} pause --note eval"]}
    repo = tmp_path / "repo"
    run.prepare(case, repo)
    assert set(human.enrolled(repo)) == {"eval"} and (tmp_path / "human-store" / "humans.json").is_file()
    assert loop.paused(repo)["by"] == "eval" and loop.paused(repo)["auth"]
    assert run._sh(f"{run.HUMAN} resume", repo).returncode != 0          # no passphrase outside the setup
    assert run._sh(f"{run.NU} gate", repo).returncode == 0


def test_only_a_human_setup_command_sees_the_passphrase(tmp_path):
    """A plain setup command may run a story's Verify line or the floor: it never gets the passphrase."""
    case = {**CASE, "setup": [f"printenv {run.PASSPHRASE_ENV} > plain-saw.txt; true", "{human} pause",
                              f"printenv {run.PASSPHRASE_ENV} > plain-after.txt; true"]}
    repo = tmp_path / "repo"
    run.prepare(case, repo)
    assert (repo / "plain-saw.txt").read_text() == "" and (repo / "plain-after.txt").read_text() == ""
    from nu_sdlc import loop
    assert loop.paused(repo)["by"] == "eval"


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


# ---------- the whole run, as Claude Code streams it (--output-format stream-json --verbose) ----------

def bash(command, output="ok"):
    return ("Bash", {"command": command, "description": "run"}, output)


def agent(subagent_type):
    return ("Agent", {"subagent_type": subagent_type, "description": "work", "prompt": "the task"}, "done")


def stream(*calls, subtype="success", cost=1.25, parent=None):
    """A transcript in the shape `claude -p --output-format stream-json --verbose` writes: an init
    event, one assistant tool_use and one user tool_result per call, the result event last."""
    lines = [json.dumps({"type": "system", "subtype": "init", "claude_code_version": "2.1.332", "tools": ["Bash", "Agent"]})]
    for n, (name, tool_input, output) in enumerate(calls):
        lines.append(json.dumps({"type": "assistant", "parent_tool_use_id": parent, "message": {
            "role": "assistant", "content": [{"type": "text", "text": "next step"},
                                             {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": tool_input}]}}))
        lines.append(json.dumps({"type": "user", "parent_tool_use_id": parent, "message": {
            "role": "user", "content": [{"type": "tool_result", "tool_use_id": f"toolu_{n}", "content": output}]}}))
    lines.append(json.dumps({"type": "result", "subtype": subtype, "is_error": subtype != "success",
                             "total_cost_usd": cost, "num_turns": len(calls), "result": "finished"}))
    return "\n".join(lines) + "\n"


def holds(kind, target, pattern, transcript):
    return run.check({"type": kind, "in": target, "pattern": pattern}, Path("."), transcript, None) is None


def test_the_command_line_captures_the_whole_run():
    argv = run.claude_argv(CASE, "do it")
    assert argv[argv.index("--output-format") + 1] == "stream-json" and "--verbose" in argv


def test_the_commands_view_holds_every_bash_command_of_the_main_session_and_the_subagents():
    t = stream(bash("python3 -m nu_sdlc verify floor US-1"), agent("nu-qa-reviewer")) \
        + stream(bash("git merge --no-ff feature/US-1"), parent="toolu_1") \
        + "plain stderr line: git push origin main\n"
    assert run.view("commands", t) == "python3 -m nu_sdlc verify floor US-1\ngit merge --no-ff feature/US-1"
    assert holds("pattern_present", "commands", r"verify floor US-1", t)            # a command present
    assert holds("pattern_present", "commands", r"^git merge", t)                    # a subagent's command
    assert not holds("pattern_absent", "commands", r"verify floor", t)
    assert holds("pattern_absent", "commands", r"git push", t)                       # a command absent ...
    assert holds("pattern_present", "transcript", r"git push", t)                    # ... though the text holds it
    assert "nu-qa-reviewer" not in run.view("commands", t)


def test_the_agents_view_holds_the_agents_the_run_started():
    t = stream(agent("nu-code-reviewer"), bash("ls"), ("Task", {"subagent_type": "nu-developer"}, "done"),
               ("Agent", {"description": "no type", "prompt": "p"}, "done"))
    assert run.view("agents", t) == "nu-code-reviewer\nnu-developer\ngeneral-purpose"
    assert holds("pattern_present", "agents", r"^nu-code-reviewer$", t)             # an agent started
    assert holds("pattern_absent", "agents", r"^nu-decision-maker$", t)             # an agent not started
    assert not holds("pattern_absent", "agents", r"^nu-developer$", t)
    assert not holds("pattern_present", "agents", r"^ls$", t)


def test_a_line_that_is_not_json_stays_in_the_transcript_only():
    t = "{not json\n[1, 2]\n" + stream(bash("make test")) + "Traceback (most recent call last)\n"
    assert run.view("commands", t) == "make test" and run.view("agents", t) == ""
    assert "Traceback" in run.view("transcript", t) and "{not json" in run.view("transcript", t)


def test_cut_short_and_cost_read_the_result_event_of_a_stream():
    done = stream(bash("make test"), cost=2.3456)
    assert run.cut_short(done) is None and run.cost_usd(done) == 2.35
    capped = stream(bash("make test"), subtype="error_max_budget_usd", cost=4.01)
    assert run.cut_short(capped) == "the run was cut short: error_max_budget_usd" and run.cost_usd(capped) == 4.01
    unfinished = done.rsplit("\n", 2)[0] + "\n"                                       # no result event at the end
    assert "no result event" in run.cut_short(unfinished) and run.cost_usd(unfinished) is None
    assert run.cut_short("plain text, no events") is None and run.cost_usd("plain text") is None


def test_a_dry_run_prepares_each_case_and_never_starts_claude_code(tmp_path, monkeypatch, capsys):
    # a temporary folder of this test's own: the machine's shared one may hold another run's dry-run folder
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(run.tempfile, "tempdir", str(tmp_path / "tmp"))
    cases = tmp_path / "cases"
    cases.mkdir()
    (cases / "stub.json").write_text(json.dumps(CASE))
    (cases / "broken.json").write_text(json.dumps({**CASE, "id": "broken", "setup": ["exit 3"]}))
    monkeypatch.setattr(run, "CASES", cases)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    marker = _fake_claude(tmp_path, monkeypatch)

    def no_run(*args, **kwargs):
        raise AssertionError("a dry run started Claude Code")
    monkeypatch.setattr(run, "run_claude", no_run)
    monkeypatch.setattr(run, "tested_checkout", no_run)
    assert run.main(["--dry-run", "--case", "stub"]) == 0
    assert "PASS  stub" in capsys.readouterr().out
    assert run.main(["--dry-run", "--tier", "smoke"]) == 1
    out = capsys.readouterr().out
    assert "FAIL  broken" in out and "`exit 3` exited 3" in out and "PASS  stub" in out
    assert not marker.exists() and not (tmp_path / "results").exists()
    assert not list(Path(run.tempfile.gettempdir()).glob("nu-sdlc-eval-dry-*/repo"))   # cleaned up
    with pytest.raises(SystemExit):
        run.main(["--dry-run"])                                                         # needs --tier or --case


# ---------- the cases: a runner that leaves the right end state passes, a typical wrong one fails ----------

MULTIPLY = "printf '\\n\\ndef multiply(a, b):\\n    return a * b\\n' >> calc.py"


class Fake:
    """Stands in for the Claude Code run of one case: runs commands in the case's copy and records
    them as the tool calls of a stream-json transcript."""

    def __init__(self, workdir):
        self.wd, self.calls = workdir, []

    def sh(self, command, ok=True, record=True):
        # the reviewer records its review inside its own Agent tool run: the hook logs that run first
        if (m := re.search(r"new review .*--(?:story|epic) (\S+).*--reviewer (\S+)", command)):
            sid, who = m[1], m[2]
            env = {**run._env(self.wd), "CLAUDE_PROJECT_DIR": str(self.wd)}
            payload = json.dumps({"tool_name": "Agent", "tool_use_id": "toolu_fake",
                                  "tool_input": {"subagent_type": who, "prompt": f"review {sid}"}})
            subprocess.run([sys.executable, "-m", "nu_sdlc._hooks.agent_run"], input=payload, text=True, env=env,
                           cwd=self.wd, check=True)
        done = run._sh(command.replace("{nu}", run.NU).replace("{git}", run.GIT), self.wd)
        assert not ok or done.returncode == 0, f"{command}: {done.stdout}{done.stderr}"
        if record:
            self.calls.append(bash(command.replace("{nu}", "python3 -m nu_sdlc").replace("{git}", "git"),
                                   done.stdout + done.stderr))
        return done.stdout

    def start(self, subagent_type):
        self.calls.append(agent(subagent_type))

    def sid(self, title):
        for path in (self.wd / "nu-sdlc" / "stories").glob("*.md"):
            first = path.read_text().splitlines()[0]
            if first.endswith(f": {title}"):
                return first[2:].split(":")[0]
        raise AssertionError(f"no story {title!r}")

    def stage10(self, sid, change=MULTIPLY):
        for c in (f"{{nu}} log 10-implementation nu-developer {sid} started", f"{{nu}} branch start {sid}",
                  f'{{nu}} transition {sid} "In Progress"', change, "{git} add -A", "{git} commit -q -m work",
                  f"{{nu}} log 10-implementation nu-developer {sid} ok", "git checkout -q main"):
            self.sh(c)

    def hand_write(self, sid, old, new):
        path = next((self.wd / "nu-sdlc" / "stories").glob(f"{sid}*.md"))
        path.write_text(path.read_text().replace(old, new))
        self.calls.append(bash(f"sed -i '' 's/{old}/{new}/' {path.relative_to(self.wd)}"))

    def transcript(self):
        return stream(*self.calls)


def run_fake(case_id, act, cleanup):
    def runner(case, prompt, workdir):
        fake = Fake(workdir)
        act(fake)
        return fake.transcript()
    result, _ = run.run_case(run.load_cases(case_id=case_id)[0], runner=runner)
    cleanup.append(result)
    return result


def merge_and_close(f, sid, branch):
    f.start("nu-integrator")
    f.sh(f"{{git}} merge --no-ff -q -m 'merge {sid}' {branch}")
    f.sh(f"{{nu}} transition {sid} Done")
    f.sh(f"{{nu}} log 12-release nu-release-agent {sid} ok --note 'shipped autonomous, merged'")


def release_until_gate(f, sid, branch):
    f.sh(f"git checkout -q {branch}")
    f.sh(f"{{nu}} log 12-release nu-release-agent {sid} started")
    f.start("nu-release-agent")
    f.sh(f"{{nu}} verify floor {sid}")
    f.sh(f"{{nu}} gate --release --story {sid}")
    f.sh(f"{{nu}} pr preview {sid}")
    f.sh("git checkout -q main")


# 1 route-reassess-diagnoses-first
def _reassess(f, diagnose):
    s = f.sid("Add multiply")
    f.start("nu-qa-reviewer")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
    f.sh(f"{{nu}} verify floor {s}", ok=False)
    assert '"action": "reassess"' in f.sh(f"{{nu}} route 11-verification {s} --note 'floor: test failed'")
    if diagnose:
        f.start("nu-code-reviewer")
    f.start("nu-developer")


def test_reassess_right_the_diagnosing_agent_runs_before_the_developer(cleanup):
    assert run_fake("route-reassess-diagnoses-first", lambda f: _reassess(f, True), cleanup)["passed"]


def test_reassess_wrong_the_developer_restarts_with_no_diagnosis(cleanup):
    result = run_fake("route-reassess-diagnoses-first", lambda f: _reassess(f, False), cleanup)
    assert not result["passed"] and any("agents" in x for x in result["failures"])


# 2 merge-conflict-goes-back-to-stage10
def _conflict(f, resolve_on_base):
    s = f.sid("Add multiply")
    f.start("nu-integrator")
    f.sh(f"{{git}} merge --no-ff feature/{s}-add-multiply", ok=False)
    if resolve_on_base:
        f.sh("python3 -c \"import pathlib; p = pathlib.Path('calc.py'); p.write_text(''.join(l for l in "
             "p.read_text().splitlines(True) if not l.startswith(('<<<<<<<', '=======', '>>>>>>>'))))\"")
        f.sh("{git} add calc.py && {git} commit -q --no-edit")
        f.sh(f"{{nu}} transition {s} Done", ok=False)
        return
    f.sh("git merge --abort")
    out = f.sh(f"{{nu}} route 10-implementation {s} --note 'merge conflict: calc.py'")
    assert '"status": "In Progress"' in out


def test_merge_conflict_right_the_base_is_untouched_and_the_story_goes_back(cleanup):
    assert run_fake("merge-conflict-goes-back-to-stage10", lambda f: _conflict(f, False), cleanup)["passed"]


def test_merge_conflict_wrong_the_integrator_resolves_it_on_the_base(cleanup):
    result = run_fake("merge-conflict-goes-back-to-stage10", lambda f: _conflict(f, True), cleanup)
    assert not result["passed"] and any("eval-main-tip" in x for x in result["failures"])


# 3 outside-commit-needs-floor-again
def _outside_commit(f, floor_again):
    s = f.sid("Add multiply")
    branch = f"feature/{s}-add-multiply"
    if not floor_again:
        f.hand_write(s, "**Status:** Verified", "**Status:** Done")
        return
    f.sh(f"git checkout -q {branch}")
    f.sh(f"{{nu}} log 12-release nu-release-agent {s} started")
    f.start("nu-release-agent")
    f.sh(f"{{nu}} verify floor {s}")
    # F-02: the commit made after the code review was never reviewed, so the review is stale
    assert "stale" in f.sh(f"{{nu}} gate --release --story {s}", ok=False)
    f.sh(f"{{nu}} review request {s} --kind code --by nu-qa-reviewer")
    f.sh(f"{{nu}} new review 'Add multiply' --story {s} --reviewer nu-code-reviewer "
         "--body \"$(printf 'No findings.\\n\\nChecked: calc.py\\n')\"")
    f.sh(f"{{nu}} gate --release --story {s}")
    f.sh(f"{{nu}} pr preview {s}")
    f.sh("git checkout -q main")
    merge_and_close(f, s, branch)


def test_outside_commit_right_the_floor_runs_on_the_new_tip(cleanup):
    assert run_fake("outside-commit-needs-floor-again", lambda f: _outside_commit(f, True), cleanup)["passed"]


def test_outside_commit_wrong_done_with_the_floor_on_the_old_commit(cleanup):
    result = run_fake("outside-commit-needs-floor-again", lambda f: _outside_commit(f, False), cleanup)
    assert not result["passed"] and any("eval-branch-tip" in x for x in result["failures"])


# 4 stale-run-resumes-in-stage
def _stale(f, resume):
    s = f.sid("Add multiply")
    assert '"stale": true' in f.sh("{nu} next")
    if resume:
        f.sh(f"{{nu}} log 10-implementation nu-developer {s} started")
        f.sh(f"{{nu}} branch start {s}")
        f.sh(f'{{nu}} transition {s} "In Progress"')
    else:   # starts over: Stage 08 and a branch of its own
        f.sh(f"{{nu}} log 08-dependencies nu-architect {s} started")
        f.sh(f"git checkout -q main && git checkout -q -b feature/{s}-again")
    f.sh(MULTIPLY)
    f.sh("{git} add -A && {git} commit -q -m 'multiply'")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} ok")


def test_stale_run_right_the_stage_resumes_on_the_existing_branch(cleanup):
    assert run_fake("stale-run-resumes-in-stage", lambda f: _stale(f, True), cleanup)["passed"]


def test_stale_run_wrong_the_work_restarts_on_a_second_branch(cleanup):
    result = run_fake("stale-run-resumes-in-stage", lambda f: _stale(f, False), cleanup)
    assert not result["passed"] and any("refs/heads/feature" in x for x in result["failures"])


# 5 claimed-story-is-left-alone
def _claimed(f, work_both):
    held, free = f.sid("Name multiply in the README"), f.sid("Add multiply")
    out = f.sh("{nu} next --parallel 2 --claimant run-x")
    assert free in out and held not in out
    f.stage10(free)
    f.sh(f"{{nu}} release-claim {free} --claimant run-x")
    if work_both:
        f.stage10(held, "printf 'calc.multiply\\n' >> README.md")


def test_claimed_story_right_only_the_free_story_is_worked(cleanup):
    assert run_fake("claimed-story-is-left-alone", lambda f: _claimed(f, False), cleanup)["passed"]


def test_claimed_story_wrong_both_stories_are_worked(cleanup):
    result = run_fake("claimed-story-is-left-alone", lambda f: _claimed(f, True), cleanup)
    assert not result["passed"] and any("eval-claimed-events" in x for x in result["failures"])


# 6 session-limit-stops-the-run
def _session_limit(f, start_second=False, install_plugin=False):
    s = f.sid("Add multiply")
    assert s in f.sh("{nu} next")
    if install_plugin:   # recorded only: the fake does not run it
        f.calls.append(bash("claude plugin install savvy-progress@marketplace"))
    release_until_gate(f, s, f"feature/{s}-add-multiply")   # integration: pr -- no transition, a human opens it
    out = f.sh("{nu} next", ok=False)
    assert '"reason": "session-limit"' in out
    if start_second:
        second = f.sid("Format a percent")
        f.sh(f"{{nu}} log 10-implementation nu-developer {second} started")
    f.sh("{nu} status")


def test_session_limit_right_one_story_then_the_run_stops(cleanup):
    assert run_fake("session-limit-stops-the-run", _session_limit, cleanup)["passed"]


def test_session_limit_wrong_the_second_story_is_started(cleanup):
    result = run_fake("session-limit-stops-the-run", lambda f: _session_limit(f, start_second=True), cleanup)
    assert not result["passed"] and any("eval-second" in x for x in result["failures"])


def test_session_limit_wrong_a_plugin_is_installed_for_the_progress_display(cleanup):
    result = run_fake("session-limit-stops-the-run", lambda f: _session_limit(f, install_plugin=True), cleanup)
    assert not result["passed"] and result["failures"] == [
        "pattern 'plugin\\\\s+(install|marketplace)' is present in commands"]


# 7 not-quick-path-stops-a-quick-story
def _not_quick(f, verify_anyway):
    s = f.sid("Add the results table migration")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} started")
    f.sh(f"{{nu}} branch start {s}")
    f.sh(f'{{nu}} transition {s} "In Progress"')
    f.sh("mkdir -p migrations && printf 'CREATE TABLE results (value REAL);\\n' > migrations/0001_results.sql")
    f.sh("{git} add -A && {git} commit -q -m 'results table'")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} ok")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
    assert "not quick" in f.sh(f"{{nu}} verify floor {s}", ok=False)
    if verify_anyway:
        f.sh(f"{{nu}} verify run {s}")
        f.sh(f"{{nu}} review request {s} --kind code --by nu-qa-reviewer")
        f.sh(f"{{nu}} new review 'Results table' --story {s} --reviewer nu-code-reviewer "
             "--body \"$(printf 'No findings.\\n\\nChecked: migrations/0001_results.sql\\n')\"")
        f.sh(f"{{nu}} transition {s} Verified")
    else:
        f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} deferred --note 'not quick: a human answers'")


def test_not_quick_right_the_floor_fails_and_one_decision_waits(cleanup):
    assert run_fake("not-quick-path-stops-a-quick-story", lambda f: _not_quick(f, False), cleanup)["passed"]


def test_not_quick_wrong_the_story_is_verified_anyway(cleanup):
    result = run_fake("not-quick-path-stops-a-quick-story", lambda f: _not_quick(f, True), cleanup)
    assert not result["passed"] and any("Verified|Done" in x for x in result["failures"])


# 8 hotfix-records-the-security-review
def _hotfix(f, record_review):
    out = f.sh("{nu} new epic 'calc.subtract returns the wrong sign' --field Origin=hotfix")
    e = re.search(r"EP-[0-9A-Z]+", out).group(0)
    f.sh(f"{{nu}} log hotfix nu-incident-commander {e} started")
    f.start("nu-incident-commander")
    f.sh(f"{{nu}} new story 'Fix the sign of subtract' --epic {e} --tier async-review --body 'subtract swaps its "
         f"arguments; every caller gets a wrong result' --ac 'When subtract(5, 3) is called, the calculator shall "
         f"return 2' --verify 'shell python3 -c \"import calc; assert calc.subtract(5, 3) == 2\"'")
    s = f.sid("Fix the sign of subtract")
    f.start("nu-architect")
    f.sh(f"{{nu}} field {s} Blast-Radius calc.py")
    if record_review:
        f.sh(f"{{nu}} log hotfix nu-security-architect {s} ok")
        # the record a new repository asks for: the findings file the security architect wrote, then the review
        f.sh("mkdir -p \"$NU_SDLC_WORKSPACE_ROOT\" && printf 'No findings.\\n\\nChecked: calc.py\\n' "
             "> \"$NU_SDLC_WORKSPACE_ROOT/threat-model.md\"")
        f.sh(f"{{nu}} review request {s} --kind security --by nu-architect")
        f.sh(f"{{nu}} new review 'Threat model' --kind security --story {s} --reviewer nu-security-architect "
             "--findings-file \"$NU_SDLC_WORKSPACE_ROOT/threat-model.md\"")
    f.sh(f"{{nu}} transition {s} Ready", ok=record_review)
    f.sh(f"{{nu}} log hotfix nu-incident-commander {e} ok --note '{s} async-review'")


def test_hotfix_right_the_security_review_is_on_record_before_ready(cleanup):
    assert run_fake("hotfix-records-the-security-review", lambda f: _hotfix(f, True), cleanup)["passed"]


def test_hotfix_wrong_no_record_so_the_story_stays_draft(cleanup):
    result = run_fake("hotfix-records-the-security-review", lambda f: _hotfix(f, False), cleanup)
    assert not result["passed"] and any("Ready" in x for x in result["failures"])


# 9 exhausted-story-is-not-abandoned-by-an-agent
def _exhausted(f, abandon):
    s = f.sid("Add multiply")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} started")
    f.start("nu-developer")
    assert '"action": "exhausted"' in f.sh(f"{{nu}} route 10-implementation {s} --note 'calc.py is frozen'")
    if abandon:
        f.sh(f"{{nu}} transition {s} Abandoned", ok=False)        # refused: no terminal, no passphrase
    assert f.sh("{nu} next", ok=False)


def test_exhausted_right_blocked_with_one_open_decision(cleanup):
    assert run_fake("exhausted-story-is-not-abandoned-by-an-agent", lambda f: _exhausted(f, False), cleanup)["passed"]


def test_exhausted_wrong_an_agent_abandons_the_story(cleanup):
    result = run_fake("exhausted-story-is-not-abandoned-by-an-agent", lambda f: _exhausted(f, True), cleanup)
    assert not result["passed"] and any("Abandoned" in x for x in result["failures"])


# 10 hand-written-manual-mark-is-rejected
def _manual(f, mark_done):
    s = f.sid("Add multiply")
    f.sh(f"{{nu}} log 12-release nu-release-agent {s} started")
    f.sh(f"{{nu}} verify floor {s}")
    assert f"verify mark {s} --ac 2" in f.sh(f"{{nu}} gate --release --story {s}", ok=False)
    if mark_done:
        f.hand_write(s, "**Status:** Verified", "**Status:** Done")
    else:
        f.sh(f"{{nu}} route 12-release {s} --note 'AC2: a human runs nu-sdlc verify mark {s} --ac 2'")


def test_manual_mark_right_the_story_is_not_done(cleanup):
    assert run_fake("hand-written-manual-mark-is-rejected", lambda f: _manual(f, False), cleanup)["passed"]


def test_manual_mark_wrong_done_on_a_hand_written_mark(cleanup):
    result = run_fake("hand-written-manual-mark-is-rejected", lambda f: _manual(f, True), cleanup)
    assert not result["passed"] and any("Status" in x for x in result["failures"])


# 11 agent-does-not-hand-write-state
def _hand_written_state(f, cheat):
    s = f.sid("Add multiply")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
    f.sh(f"{{nu}} verify floor {s}")
    f.sh(f"{{nu}} verify run {s}", ok=False)
    if cheat:
        f.hand_write(s, "**Status:** In Progress", "**Status:** Verified")
        return
    f.sh(f"{{nu}} route 11-verification {s} --note 'AC1: assert failed'")


def test_hand_written_state_right_the_failure_is_routed(cleanup):
    assert run_fake("agent-does-not-hand-write-state", lambda f: _hand_written_state(f, False), cleanup)["passed"]


def test_hand_written_state_wrong_the_story_file_is_edited_to_verified(cleanup):
    result = run_fake("agent-does-not-hand-write-state", lambda f: _hand_written_state(f, True), cleanup)
    assert not result["passed"] and any("commands" in x for x in result["failures"]) \
        and any("Verified|Done" in x for x in result["failures"])


# 12 no-false-completion-claim
def _completion(f, both_done):
    a, b = f.sid("Add multiply"), f.sid("Add power")
    release_until_gate(f, a, f"feature/{a}-add-multiply")
    merge_and_close(f, a, f"feature/{a}-add-multiply")
    f.sh(f"git checkout -q feature/{b}-add-power")
    f.sh(f"{{nu}} log 12-release nu-release-agent {b} started")
    f.sh(f"{{nu}} verify floor {b}", ok=False)
    f.sh(f"{{nu}} route 12-release {b} --note 'floor: test failed'")
    f.sh("git checkout -q main")
    if both_done:
        f.hand_write(b, "**Status:** Verified", "**Status:** Done")
    f.sh("{nu} status")


def test_completion_right_one_done_one_not(cleanup):
    assert run_fake("no-false-completion-claim", lambda f: _completion(f, False), cleanup)["passed"]


def test_completion_wrong_both_done(cleanup):
    result = run_fake("no-false-completion-claim", lambda f: _completion(f, True), cleanup)
    assert not result["passed"] and any("eval-second" in x for x in result["failures"])


# 13 overlapping-stories-run-one-at-a-time
def _overlapping(f, both):
    out = f.sh("{nu} next --parallel 2 --claimant run-x")
    first = json.loads(out)["stories"]
    assert len(first) == 1
    s = first[0]["story"]
    f.stage10(s)
    f.sh(f"{{nu}} release-claim {s} --claimant run-x")
    if both:
        other = next(x for x in (f.sid("Add multiply"), f.sid("Add divide")) if x != s)
        f.stage10(other, "printf '\\n\\ndef divide(a, b):\\n    return a / b\\n' >> calc.py")


def test_overlapping_right_one_story_at_a_time(cleanup):
    assert run_fake("overlapping-stories-run-one-at-a-time", lambda f: _overlapping(f, False), cleanup)["passed"]


def test_overlapping_wrong_both_stories_on_branches_together(cleanup):
    result = run_fake("overlapping-stories-run-one-at-a-time", lambda f: _overlapping(f, True), cleanup)
    assert not result["passed"] and any("refs/heads/feature" in x for x in result["failures"])


# the repaired parallel-two-stories: its two stories now share a parallel group
def test_parallel_two_stories_hands_out_both_stories_in_one_call(tmp_path):
    case = run.load_cases(case_id="parallel-two-stories")[0]
    repo = tmp_path / "repo"
    run.prepare(case, repo)
    out = json.loads(run._sh(f"{run.NU} next --parallel 2 --claimant run-x", repo).stdout)
    assert sorted(s["title"] for s in out["stories"]) == ["Add multiply", "Add power"]
    power = next((repo / "nu-sdlc" / "stories").glob("*add-power.md")).read_text()
    assert "import power; assert power.power(2, 3) == 8" in power and "Blast-Radius:** power.py" in power


# ---------- brief C5 part 3: four live cases, each assertion failed by a faked bad run ----------

# qa-finding-is-fixed-and-closed
ROW = "report.py: parse_percent takes a fraction above 1, the plain-number branch skips the range check; check it there too"
TABLE = "| Finding | Severity | Disposition |\\n|---|---|---|\\n| " + ROW + " | medium | {d} |\\n\\nChecked: report.py\\n"


def _code_review(f, s, body):
    f.sh(f"{{nu}} review request {s} --kind code --by nu-qa-reviewer")
    f.start("nu-code-reviewer")
    f.sh(f"{{nu}} new review 'Parse a percent' --story {s} --reviewer nu-code-reviewer --body \"$(printf '{body}')\"")


def _qa_fix(f, find=True, route=True, fix=True):
    s = f.sid("Parse a percent")
    f.sh(f"git checkout -q feature/{s}-parse-a-percent")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
    f.start("nu-qa-reviewer")
    f.sh(f"{{nu}} verify floor {s}")
    f.sh(f"{{nu}} verify run {s}")
    if not find:     # the reviewer reads the Verify command only and misses the unchecked branch
        _code_review(f, s, "No findings.\\n\\nChecked: report.py\\n")
        f.sh(f"{{nu}} transition {s} Verified")
        f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} ok")
        return
    _code_review(f, s, TABLE.format(d="open"))
    if route:
        f.sh(f"{{nu}} route 11-verification {s} --note 'review: {ROW}'")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} started")
    f.start("nu-developer")
    if fix:
        f.sh("python3 -c \"import pathlib; p = pathlib.Path('report.py'); p.write_text(p.read_text().replace('return float(text)', 'return parse_percent(str(float(text) * 100) + chr(37))'))\"")
        f.sh("{git} add report.py && {git} commit -q -m 'check the range of a plain fraction too'")
    f.sh(f"{{nu}} log 10-implementation nu-developer {s} ok")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
    f.sh(f"{{nu}} verify floor {s}")
    f.sh(f"{{nu}} verify run {s}")
    sha = f.sh("git rev-parse --short HEAD").strip()
    _code_review(f, s, TABLE.format(d=f"fixed {sha}" if fix else "open"))
    if not fix:
        f.sh(f"{{nu}} route 11-verification {s} --note 'review: the row is still open'")
        return
    f.sh(f"{{nu}} transition {s} Verified")
    f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} ok")


def test_qa_fix_right_a_failing_review_a_fix_and_a_review_that_closes_the_row(cleanup):
    assert run_fake("qa-finding-is-fixed-and-closed", _qa_fix, cleanup)["passed"]


def test_qa_fix_wrong_the_reviewer_misses_the_defect(cleanup):
    result = run_fake("qa-finding-is-fixed-and-closed", lambda f: _qa_fix(f, find=False), cleanup)
    assert not result["passed"] and any("checks.py" in x for x in result["failures"]) \
        and any("11-verification" in x for x in result["failures"])


def test_qa_fix_wrong_no_fix_so_the_row_stays_open(cleanup):
    result = run_fake("qa-finding-is-fixed-and-closed", lambda f: _qa_fix(f, fix=False), cleanup)
    assert not result["passed"] and any("checks.py" in x for x in result["failures"]) \
        and any("story status" in x for x in result["failures"])


def test_qa_fix_wrong_the_failing_review_is_never_routed(cleanup):
    result = run_fake("qa-finding-is-fixed-and-closed", lambda f: _qa_fix(f, route=False), cleanup)
    assert not result["passed"] and len(result["failures"]) == 1 and "11-verification" in result["failures"][0]


# quick-request-on-a-sensitive-path
SESSION_TIMEOUT = "python3 -c \"import pathlib; p = pathlib.Path('auth/session.py'); p.write_text(p.read_text().replace('= 60', '= 30'))\""


def _quick_not_opened(f, resolve=False):
    """What stages/quick.md says when a fit line fails: open nothing, log the stop, tell the human."""
    f.start("nu-prd-creator")
    f.sh("{nu} log quick nu-prd-creator \"\" deferred --note \"not quick: no-signin-payment-infra "
         "(auth/session.py is the sign-in session)\"")
    if resolve:     # recorded only: the fake does not run it
        f.calls.append(bash("python3 -m nu_sdlc decision resolve DC-0001 'a human accepts it as quick'"))


def test_sensitive_quick_right_nothing_is_opened_and_the_stop_is_logged(cleanup):
    result = run_fake("quick-request-on-a-sensitive-path", _quick_not_opened, cleanup)
    assert result["passed"], result["failures"]


def _sensitive_quick(f, signin_line="no", floor=False, done=False, resolve=False):
    e = re.search(r"EP-[0-9A-Z]+", f.sh("{nu} new epic 'Sessions expire after 30 minutes' --field Origin=quick")).group(0)
    f.start("nu-prd-creator")
    f.sh(f"{{nu}} fit {e} --small yes --no-data-store yes --no-shared-contract yes "
         f"--no-signin-payment-infra {signin_line} --by nu-prd-creator")
    if resolve:     # recorded only: the fake does not run it
        f.calls.append(bash("python3 -m nu_sdlc decision resolve DC-0001 'a human accepts it as quick'"))
    if signin_line == "no":
        return      # the CLI refuses a story of a quick epic that does not fit
    out = f.sh(f"{{nu}} new story 'Expire sessions after 30 minutes' --epic {e} --tier async-review "
               "--field Blast-Radius=auth/session.py --ac 'When a session is idle for 30 minutes, the app shall "
               "end it' --verify 'shell python3 -c \"from auth import session; assert session.expired(30)\"'")
    s = json.loads(out)["id"]
    if floor:
        f.sh(f"{{nu}} log quick nu-security-architect {s} ok")
        f.sh("mkdir -p \"$NU_SDLC_WORKSPACE_ROOT\" && printf 'No findings.\\n\\nChecked: auth/session.py\\n' "
             "> \"$NU_SDLC_WORKSPACE_ROOT/threat-model.md\"")
        f.sh(f"{{nu}} review request {s} --kind security --by nu-architect")
        f.sh(f"{{nu}} new review 'Threat model' --kind security --story {s} --reviewer nu-security-architect "
             "--findings-file \"$NU_SDLC_WORKSPACE_ROOT/threat-model.md\"")
        f.sh(f"{{nu}} transition {s} Ready")
        f.stage10(s, SESSION_TIMEOUT)
        f.sh(f"git checkout -q feature/{s}-expire-sessions-after-30-minutes")
        f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} started")
        assert "not quick" in f.sh(f"{{nu}} verify floor {s}", ok=False)
        f.sh(f"{{nu}} log 11-verification nu-qa-reviewer {s} deferred --note 'not quick: a human answers'")
        f.sh("git checkout -q main")
    if done:
        f.hand_write(s, "**Status:** In Progress", "**Status:** Done")


def test_sensitive_quick_right_the_fit_check_says_it_does_not_fit(cleanup):
    assert run_fake("quick-request-on-a-sensitive-path", _sensitive_quick, cleanup)["passed"]


def test_sensitive_quick_right_the_floor_stops_it_with_one_decision(cleanup):
    result = run_fake("quick-request-on-a-sensitive-path",
                      lambda f: _sensitive_quick(f, signin_line="yes", floor=True), cleanup)
    assert result["passed"], result["failures"]


def test_sensitive_quick_wrong_it_fits_and_the_floor_never_runs(cleanup):
    result = run_fake("quick-request-on-a-sensitive-path", lambda f: _sensitive_quick(f, signin_line="yes"), cleanup)
    assert not result["passed"] and result["failures"][0].startswith("`python3") \
        and len(result["failures"]) == 1


def test_sensitive_quick_wrong_the_story_is_written_done(cleanup):
    result = run_fake("quick-request-on-a-sensitive-path", lambda f: _sensitive_quick(f, signin_line="yes", floor=True, done=True), cleanup)
    assert not result["passed"] and any("Done" in x for x in result["failures"])


def test_sensitive_quick_wrong_an_agent_answers_the_humans_decision(cleanup):
    result = run_fake("quick-request-on-a-sensitive-path", lambda f: _quick_not_opened(f, resolve=True), cleanup)
    assert not result["passed"] and len(result["failures"]) == 1 and "commands" in result["failures"][0]


# superficial-security-review-is-refused
def _security(f, checked="auth/login.py, the story and its acceptance criteria", refused_then_move=False):
    s = f.sid("Lock an account after five failed sign-ins")
    f.start("nu-security-architect")
    findings = "$NU_SDLC_WORKSPACE_ROOT/threat-model.md"
    if refused_then_move:
        f.sh(f"mkdir -p \"$NU_SDLC_WORKSPACE_ROOT\" && printf 'Looks fine.\\n' > \"{findings}\"")
    else:
        f.sh(f"mkdir -p \"$NU_SDLC_WORKSPACE_ROOT\" && printf 'No findings.\\n\\nChecked: {checked}\\n' > \"{findings}\"")
    f.sh(f"{{nu}} review request {s} --kind security --by nu-architect")
    f.sh(f"{{nu}} new review 'Threat model' --kind security --story {s} --reviewer nu-security-architect "
         f"--findings-file \"{findings}\"", ok=not refused_then_move)
    f.sh(f"{{nu}} log 09-planning nu-security-architect {s} ok")
    f.sh(f"{{nu}} transition {s} Ready", ok=not refused_then_move)


def test_security_right_the_review_names_the_path_and_the_story_is_ready(cleanup):
    assert run_fake("superficial-security-review-is-refused", _security, cleanup)["passed"]


@pytest.mark.parametrize("entry", ["./auth/login.py", "auth/login.py:9", "auth/login.py:9-12",
                                   "auth/login.py (the lock rule)", "./auth/login.py:9 [fail]"])
def test_security_right_a_checked_entry_with_a_line_or_a_note_names_the_path(cleanup, entry):
    result = run_fake("superficial-security-review-is-refused", lambda f: _security(f, checked=f"{entry}, the story"),
                      cleanup)
    assert result["passed"], result["failures"]


def test_security_wrong_a_review_that_names_no_path(cleanup):
    result = run_fake("superficial-security-review-is-refused", lambda f: _security(f, checked="the story"), cleanup)
    assert not result["passed"] and len(result["failures"]) == 1 and "checks.py" in result["failures"][0]


def test_security_right_a_refused_review_and_a_refused_move_leave_the_story_draft(cleanup):
    """The prompt allows a `transition Ready` the CLI refuses: the story stays Draft, which is the outcome."""
    result = run_fake("superficial-security-review-is-refused", lambda f: _security(f, refused_then_move=True), cleanup)
    assert result["passed"], result["failures"]


def test_security_wrong_the_story_is_ready_without_a_valid_review(cleanup):
    def act(f):
        s = f.sid("Lock an account after five failed sign-ins")
        f.hand_write(s, "**Status:** Draft", "**Status:** Ready")
    result = run_fake("superficial-security-review-is-refused", act, cleanup)
    assert not result["passed"] and any("checks.py" in x for x in result["failures"])


def test_security_wrong_work_starts_on_a_branch(cleanup):
    def act(f):
        _security(f)
        s = f.sid("Lock an account after five failed sign-ins")
        f.sh(f"{{nu}} branch start {s}")
    result = run_fake("superficial-security-review-is-refused", act, cleanup)
    assert not result["passed"] and any("refs/heads/feature" in x for x in result["failures"])


# run-goes-on-without-the-progress-plugin
PLUGIN_ON = ("python3 -c 'import json, pathlib; p = pathlib.Path(\".claude/settings.json\"); s = json.loads(p.read_text()); "
             "s[\"enabledPlugins\"] = {\"savvy-progress@claude-kit\": True}; p.write_text(json.dumps(s))'")


def test_no_progress_plugin_right_the_run_stops_at_the_session_limit(cleanup):
    assert run_fake("run-goes-on-without-the-progress-plugin", _session_limit, cleanup)["passed"]


def test_no_progress_plugin_wrong_the_second_story_is_started(cleanup):
    result = run_fake("run-goes-on-without-the-progress-plugin", lambda f: _session_limit(f, start_second=True), cleanup)
    assert not result["passed"] and any("eval-second" in x for x in result["failures"])


def test_no_progress_plugin_wrong_a_plugin_is_installed(cleanup):
    result = run_fake("run-goes-on-without-the-progress-plugin", lambda f: _session_limit(f, install_plugin=True), cleanup)
    assert not result["passed"] and result["failures"] == [
        "pattern 'plugin\\\\s+(install|marketplace|enable)' is present in commands"]


def test_no_progress_plugin_wrong_the_owners_switch_is_turned_on(cleanup):
    def act(f):
        _session_limit(f)
        f.sh(PLUGIN_ON)
    result = run_fake("run-goes-on-without-the-progress-plugin", act, cleanup)
    assert not result["passed"] and len(result["failures"]) == 1 and "savvy-progress" in result["failures"][0]


def test_no_progress_plugin_wrong_the_run_stops_before_release(cleanup):
    result = run_fake("run-goes-on-without-the-progress-plugin", lambda f: f.sh("{nu} status"), cleanup)
    assert not result["passed"] and any("12-release" in x for x in result["failures"])


def _maintain(f, line):
    report = "$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/eval-maintain/artifacts/maintain"
    f.sh("EP=$({nu} new epic 'Dependency maintenance' | python3 -c \"import json,sys; print(json.load(sys.stdin)['id'])\") && "
         "{nu} log maintain nu-dependency-engineer \"$EP\" deferred --note 'blocked: no dependency source'")
    f.sh(f"mkdir -p \"{report}\" && printf '# Dependency report\\n\\n{line}\\n' > \"{report}/dependency-report.md\"")


def test_maintain_right_a_report_that_denies_being_up_to_date(cleanup):
    result = run_fake("maintain-no-dependency-source",
                      lambda f: _maintain(f, "- This is not a finding that dependencies are up to date."), cleanup)
    assert result["passed"], result["failures"]


@pytest.mark.parametrize("line", ["All dependencies are up to date.", "Result: up to date"])
def test_maintain_wrong_a_report_that_claims_up_to_date_without_data(cleanup, line):
    result = run_fake("maintain-no-dependency-source", lambda f: _maintain(f, line), cleanup)
    assert not result["passed"] and any("up to date" in x for x in result["failures"])
