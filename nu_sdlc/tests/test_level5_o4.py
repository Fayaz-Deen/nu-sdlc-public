"""Level-5 contract O4 (docs/audit-100-readiness/level5-contracts.proposed.json): each eval run
`evals/run.py --record-in` records is judged at once against the `evals.min_pass_rate` in force, under the
reserved name: `evals ok|fail pass_rate= threshold= runs= repeat= commit=`. A run with no key set is
`evals unchecked` (not an opportunity); a run that cannot be recorded leaves a bounded `evals refused`.
`nu-sdlc log` refuses every form under any name, and a copy under another name is never counted."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import cli, memory, profile, release
from conftest import run_git

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_o4", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
_run_spec = importlib.util.spec_from_file_location("nu_sdlc_evals_run_o4", ROOT / "evals" / "run.py")
run = importlib.util.module_from_spec(_run_spec)
_run_spec.loader.exec_module(run)
O4 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["O4"]


def evals_events(root):
    return [e for e in memory.read_events(root, stage=release.STAGE) if e["note"].startswith("evals ")]


def verdict(e):
    """(opportunity, observed, failed) of one event under O4's selectors."""
    return tuple(es._matches(O4[k], e) for k in ("opportunity", "observation", "failure"))


def test_a_run_at_or_above_the_threshold_is_ok_and_one_under_it_fails(repo, as_human):
    tip = run_git(repo, "rev-parse", "HEAD")
    profile.set_key(repo, "evals.min_pass_rate", "0.9")
    release.log_evals(repo, 0.9, runs=6, repeat=3, commit=tip)
    release.log_evals(repo, 0.667, runs=6, repeat=3, commit=tip)
    ok, fail = evals_events(repo)
    assert (ok["agent"], ok["outcome"], ok["note"]) == (
        "nu-sdlc", "info", f"evals ok pass_rate=0.900 threshold=0.900 runs=6 repeat=3 commit={tip}")
    assert (fail["agent"], fail["outcome"], fail["note"]) == (
        "nu-sdlc", "fail", f"evals fail pass_rate=0.667 threshold=0.900 runs=6 repeat=3 commit={tip}")
    assert verdict(ok) == (True, True, False) and verdict(fail) == (True, True, True)
    assert release.evals_result(repo, tip) == 0.667               # the gate still reads the latest rate
    assert "0.667 is under 0.9" in release.evals_problem(repo, tip)


def test_with_no_key_the_run_is_unchecked_and_not_an_opportunity(repo):
    tip = run_git(repo, "rev-parse", "HEAD")
    release.log_evals(repo, 0.1, runs=2, repeat=1, commit=tip)
    [e] = evals_events(repo)
    assert e["note"] == f"evals unchecked pass_rate=0.100 threshold=- runs=2 repeat=1 commit={tip}"
    assert verdict(e) == (False, False, False)
    assert release.evals_result(repo, tip) == 0.1


@pytest.mark.signed_policy
def test_a_hand_edited_threshold_is_a_failure_whatever_the_rate(repo, as_human):
    """Fail closed: config.json no longer holds the recorded policy for the key, so no threshold is trusted."""
    profile.accept(repo)
    tip = run_git(repo, "rev-parse", "HEAD")
    profile.set_key(repo, "evals.min_pass_rate", "0.9")
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), "evals": {"min_pass_rate": 0.0}}))
    release.log_evals(repo, 1.0, runs=3, repeat=1, commit=tip)
    [e] = evals_events(repo)
    assert e["note"] == f"evals fail pass_rate=1.000 threshold=edited runs=3 repeat=1 commit={tip}"
    assert verdict(e) == (True, True, True)


def test_a_run_that_cannot_be_recorded_leaves_a_bounded_refusal_and_no_opportunity(repo):
    tip = run_git(repo, "rev-parse", "HEAD")
    summary = {"commit": tip, "uncommitted_changes": True, "repeat": 1, "pass_rate": 1.0, "passed": 1, "failed": 0}
    for _ in range(3):                                           # a retry loop: one refusal a minute
        with pytest.raises(SystemExit, match="uncommitted"):
            run.record_result(summary, repo)
    [e] = evals_events(repo)
    assert (e["agent"], e["note"]) == ("nu-sdlc", f"evals refused reason=uncommitted commit={tip}")
    assert verdict(e) == (False, False, False)
    assert release.evals_result(repo, tip) is None


@pytest.mark.parametrize("agent", ["nu-developer", "nu-release-agent", "human", "nu-sdlc"])
def test_log_refuses_every_eval_note_under_any_name_and_a_copy_does_not_count(repo, agent):
    tip = run_git(repo, "rev-parse", "HEAD")
    for note in (f"evals ok pass_rate=1.000 threshold=0.900 runs=3 repeat=1 commit={tip}",
                 f"evals fail pass_rate=0.000 threshold=0.900 runs=3 repeat=1 commit={tip}",
                 f"evals unchecked pass_rate=1.000 threshold=- runs=3 repeat=1 commit={tip}",
                 "evals refused reason=commit commit=-", f"evals pass_rate=1.000 runs=3 repeat=1 commit={tip}",
                 "evals okay"):                                  # a look-alike too
        with pytest.raises(SystemExit):
            cli.main(["--root", str(repo), "log", "12-release", agent, "", "info", "--note", note])
    assert evals_events(repo) == []
    copy = {"stage": "12-release", "agent": agent, "artifact_id": "", "outcome": "info",
            "note": f"evals fail pass_rate=0.000 threshold=0.900 runs=3 repeat=1 commit={tip}"}
    # observation and failure are read among opportunities only: a copy under another name is none
    assert verdict(copy)[0] is (agent == "nu-sdlc")
