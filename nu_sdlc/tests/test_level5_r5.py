"""Level-5 contract R5 (AC prose change goes to a human): each recorded `verify run` writes R4's `acceptance
check` event, which carries `acs_same=yes|added|no|none` - the criteria map (`acs=`, keyed by each criterion's
text) against the reference's. A reworded criterion whose Verify line stayed the same is `acs_same=no` with a
human-only decision; `none` (no map to hold the criteria to) is the failure. `nu-sdlc log` refuses a copy."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nu_sdlc import decisions, memory, verify  # noqa: E402
from test_level5_instrumentation import by_hand, cli_events, commands, counted, log, story  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["R5"]


def acs_same(event):
    [w] = [t for t in event["note"].split() if t.startswith("acs_same=")]
    return w.split("=", 1)[1]


def test_r5_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"
    assert (CONTRACT["declared"], CONTRACT["window_start"]) == ("2026-12-11", "2027-01-01")
    assert CONTRACT["opportunity"]["agent"] == "nu-sdlc"
    r4 = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["R4"]
    assert CONTRACT["shares_evidence_with"] == ["R4"] and r4["shares_evidence_with"] == ["R5"]   # one event, two reads


def test_a_run_held_to_the_freeze_then_a_reworded_criterion_sent_to_a_human(repo):
    commands(repo, test="true")
    s = story(repo)
    verify.run_story(repo, s)
    [same] = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)
    assert acs_same(same) == "yes" and counted("R5", same) == "observed" and counted("R4", same) == "observed"
    s = by_hand(repo, s, "it works", "it mostly works")        # the prose only: the Verify line is unchanged
    verify.run_story(repo, s)
    changed = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)[-1]
    assert changed["note"].startswith("acceptance check changed ref=run ") and acs_same(changed) == "no"
    [row] = [r for r in decisions.load(repo) if r["question"] == verify.CHECKS_CHANGED_QUESTION]
    assert f"decision={row['id']}" in changed["note"].split()
    assert counted("R5", changed) == "observed" and counted("R4", changed) == "observed"


def test_a_new_criterion_is_no_change_and_observed(repo):
    commands(repo, test="true")
    s = story(repo)
    verify.run_story(repo, s)
    s = by_hand(repo, s, "  - **Verified:** ", "  - **Verified:** pending\n- **AC2:** it also works\n"
                "  - **Verify:** shell true\n  - **Verified:** ")
    assert len(s.acs) == 2
    verify.run_story(repo, s)
    e = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)[-1]
    assert e["note"].startswith("acceptance check same ") and acs_same(e) == "added"
    assert counted("R5", e) == "observed"


def test_a_run_with_no_map_to_hold_its_criteria_to_is_the_failure(repo):
    commands(repo, test="true")
    s = story(repo, start=False)                     # no branch start: the acceptance was never frozen
    verify.run_story(repo, s)
    [e] = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)
    assert e["note"].startswith("acceptance check unfrozen ") and acs_same(e) == "none"
    assert counted("R5", e) == "failed"


def test_an_older_run_with_no_map_fails_closed(repo):
    """A last run that kept only the checks hash cannot show a reworded criterion: `none`, a failure."""
    commands(repo, test="true")
    s = story(repo, start=False)
    memory.log_event(repo, verify.STAGE, verify.AGENT, s.id, "info",
                     note=f"verify run commit=none pass=1 fail= checks={verify.checks_hash(s)}")
    s = by_hand(repo, s, "it works", "it mostly works")
    verify.run_story(repo, s)
    [e] = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)
    assert e["note"].startswith("acceptance check same ref=run ") and acs_same(e) == "none"
    assert counted("R5", e) == "failed" and counted("R4", e) == "observed"


def test_a_note_without_the_word_is_not_an_opportunity():
    ev = {"stage": "11-verification", "agent": "nu-sdlc",
          "note": "acceptance check same ref=frozen checks=0000000000000000 frozen=same"}
    assert counted("R5", ev) is None and counted("R4", ev) == "observed"


def test_a_copy_under_another_name_does_not_count():
    note = "acceptance check same ref=frozen checks=0000000000000000 frozen=same acs_same=yes"
    assert counted("R5", {"stage": "11-verification", "agent": "nu-sdlc", "note": note}) == "observed"
    for agent in ("nu-developer", "nu", "NU-SDLC", "nu-sdlc "):
        assert counted("R5", {"stage": "11-verification", "agent": agent, "note": note}) is None


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc", "nu", "qa"])
@pytest.mark.parametrize("word", ["yes", "no", "none"])
def test_log_refuses_a_forged_verdict_under_any_name(repo, agent, word):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit):
        log(repo, f"acceptance check same ref=frozen checks=0000000000000000 frozen=same acs_same={word}", agent)
    assert len(memory.read_events(repo)) == before
