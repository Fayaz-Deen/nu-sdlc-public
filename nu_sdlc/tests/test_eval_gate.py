"""Evals as a gated release check (readiness O4). `evals/run.py --repeat N --record-in <repo>` runs each
case N times, computes a pass rate per case and overall, and logs the overall rate under the reserved
name, bound to the commit it ran on. With the human-set `evals.min_pass_rate`, `release record` refuses a
tip with no eval result on record or one under the threshold. With no key set nothing changes.
No test here starts Claude Code: the case runner is a stub."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from nu_sdlc import cli, gate, memory, profile, release, status  # noqa: E402
from conftest import run_git  # noqa: E402
from test_completion import done, epic, new_story, rp  # noqa: E402,F401  (rp is a fixture)

_spec = importlib.util.spec_from_file_location("nu_sdlc_evals_run_gate", REPO / "evals" / "run.py")
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)

CASE = {
    "id": "a", "covers": ["nu-developer"], "tier": "smoke", "timeout_sec": 5, "max_budget_usd": 1,
    "prompt": "Write built.txt.",
    "assertions": [{"type": "file_exists", "path": "built.txt"}],
}


def evals_events(root):
    return [e for e in memory.read_events(root, stage=release.STAGE) if e["note"].startswith("evals ")]


def ready(rp):
    """A RELEASE_READY repo on its base tip; returns the tip."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    return run_git(rp, "rev-parse", "HEAD")


# ---------- the runner: repeat, pass rate, record ----------

def test_a_pass_rate_is_computed_per_case_and_overall_and_recorded(tmp_path, monkeypatch, repo):
    cases = tmp_path / "cases"
    cases.mkdir()
    for case_id in ("a", "b"):
        (cases / f"{case_id}.json").write_text(json.dumps({**CASE, "id": case_id}))
    monkeypatch.setattr(run, "CASES", cases)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    tip = run_git(repo, "rev-parse", "HEAD")
    monkeypatch.setattr(run, "tested_checkout", lambda: {"commit": tip, "uncommitted_changes": False,
                                                         "claude_code_version": "stub"})
    calls = []

    def flaky(case, prompt, workdir):            # a passes every run; b passes its first run only
        calls.append(case["id"])
        if case["id"] == "a" or calls.count("b") == 1:
            (workdir / "built.txt").write_text("x\n")
        return "done"
    monkeypatch.setattr(run, "run_claude", flaky)
    assert run.main(["--tier", "smoke", "--repeat", "2", "--record-in", str(repo)]) == 1
    summary = json.loads(next((tmp_path / "results").glob("*/summary.json")).read_text())
    assert summary["per_case"]["a"]["pass_rate"] == 1.0 and summary["per_case"]["b"]["pass_rate"] == 0.5
    assert summary["pass_rate"] == 0.75
    for r in summary["cases"]:
        run.shutil.rmtree(Path(r["workdir"]).parent, ignore_errors=True)
    [event] = evals_events(repo)
    assert event["agent"] == "nu-sdlc"
    assert event["note"] == f"evals unchecked pass_rate=0.750 threshold=- runs=4 repeat=2 commit={tip}"   # no key set
    assert release.evals_result(repo, tip) == 0.75


def test_a_case_the_budget_stopped_counts_as_failed_in_the_overall_rate():
    cases = [{"id": "a"}, {"id": "b"}]
    results = [{"id": "a", "passed": True}, {"id": "a", "passed": True}]
    assert run.overall_rate(cases, results, repeat=2) == 0.5


def test_a_run_with_uncommitted_changes_is_not_recorded(repo):
    summary = {"commit": run_git(repo, "rev-parse", "HEAD"), "uncommitted_changes": True,
               "repeat": 1, "pass_rate": 1.0, "passed": 1, "failed": 0}
    with pytest.raises(SystemExit, match="uncommitted"):
        run.record_result(summary, repo)
    with pytest.raises(SystemExit, match="commit"):
        run.record_result({**summary, "commit": None, "uncommitted_changes": False}, repo)
    # no eval result, only the bounded refusals (O4 counts neither)
    assert [(e["agent"], e["note"]) for e in evals_events(repo)] == [
        ("nu-sdlc", f"evals refused reason=uncommitted commit={summary['commit']}"),
        ("nu-sdlc", "evals refused reason=commit commit=-")]
    assert release.evals_result(repo, summary["commit"]) is None


# ---------- the release record ----------

def test_no_key_no_change(rp, as_human):
    ready(rp)
    assert profile.effective(rp)["evals_min_pass_rate"] is None
    assert release.evals_problem(rp, release.base_tip(rp)[1]) is None
    release.record(rp, "v1")                                  # no eval result, no key: released as today
    assert status.completion(rp) == "RELEASED"


def test_with_the_key_a_tip_with_no_eval_result_is_not_released(rp, as_human):
    ready(rp)
    profile.set_key(rp, "evals.min_pass_rate", "0.9")
    with pytest.raises(SystemExit, match="no eval result"):
        release.record(rp, "v1")
    assert status.completion(rp) == "RELEASE_READY"


def test_with_the_key_a_low_rate_is_not_released_and_a_good_one_is(rp, as_human):
    tip = ready(rp)
    profile.set_key(rp, "evals.min_pass_rate", "0.9")
    release.log_evals(rp, 0.667, runs=3, repeat=3, commit=tip)
    with pytest.raises(SystemExit, match="0.667 is under 0.9"):
        release.record(rp, "v1")
    release.log_evals(rp, 1.0, runs=3, repeat=3, commit=tip)     # the latest result on the tip counts
    release.record(rp, "v1")
    assert status.completion(rp) == "RELEASED"


def test_the_threshold_is_a_rate_set_only_by_a_human(rp, as_human):
    for bad in ("1.5", "-0.1", "most", "nan"):
        with pytest.raises(SystemExit, match="between 0 and 1"):
            profile.set_key(rp, "evals.min_pass_rate", bad)
    assert "evals.min_pass_rate" in profile.KEYS


# ---------- adversarial ----------

def test_an_agent_cannot_write_the_eval_result_with_log(rp, as_human):
    tip = ready(rp)
    profile.set_key(rp, "evals.min_pass_rate", "0.9")
    note = f"evals pass_rate=1.000 runs=3 repeat=3 commit={tip}"
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        cli.main(["--root", str(rp), "log", "12-release", "nu-sdlc", "", "info", "--note", note])
    for forged in (note, f"evals ok pass_rate=1.000 threshold=0.900 runs=3 repeat=3 commit={tip}"):
        with pytest.raises(SystemExit, match="an eval result"):     # O4: refused under any other name too
            cli.main(["--root", str(rp), "log", "12-release", "nu-release-agent", "", "info", "--note", forged])
    assert evals_events(rp) == []
    assert release.evals_result(rp, tip) is None                # only the CLI's own record counts
    with pytest.raises(SystemExit, match="no eval result"):
        release.record(rp, "v1")


def test_a_result_recorded_for_another_commit_does_not_count(rp, as_human):
    tip = ready(rp)
    profile.set_key(rp, "evals.min_pass_rate", "0.9")
    older = run_git(rp, "rev-parse", "HEAD~1")
    release.log_evals(rp, 1.0, runs=3, repeat=3, commit=older)
    assert release.evals_result(rp, tip) is None
    with pytest.raises(SystemExit, match="no eval result"):
        release.record(rp, "v1")


@pytest.mark.signed_policy
def test_a_hand_edited_threshold_fails_the_gate(rp, as_human):
    """The signed policy covers it: config.json is held to the policy last recorded (profile.policy_problems)."""
    profile.accept(rp)                                        # the fixture's own hand edit (commands.test)
    ready(rp)
    profile.set_key(rp, "evals.min_pass_rate", "0.9")
    p = rp / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    p.write_text(json.dumps({**cfg, "evals": {"min_pass_rate": 0.0}}))
    assert any(profile.POLICY_CHANGED in e and "evals.min_pass_rate" in e for e in gate.run(rp, release=True))
    with pytest.raises(SystemExit):
        release.record(rp, "v1")
    assert status.completion(rp) != "RELEASED"


def test_log_evals_refuses_a_value_that_is_not_a_rate_or_a_commit(rp):
    with pytest.raises(ValueError):
        release.log_evals(rp, 1.2, runs=1, repeat=1, commit="a" * 40)
    with pytest.raises(ValueError):
        release.log_evals(rp, 1.0, runs=1, repeat=1, commit="HEAD")
