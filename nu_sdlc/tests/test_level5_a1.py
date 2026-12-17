"""Level-5 instrumentation for A1: the release-time path check of one story writes one verdict under the
reserved name per story per decision (the move to Done, `gate --release --story`, and once per Done story
and tip at a release gate), success and failure alike, and each is what the proposed contract's selectors
count (docs/audit-100-readiness/level5-contracts.proposed.json). `nu-sdlc log` refuses the prefix."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, gate, memory, release  # noqa: E402
from test_level5_instrumentation import CONTRACTS, cli_events, counted, log  # noqa: E402
from test_reviews import commit, merge, move, set_config, started, to_verified  # noqa: E402


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def _done(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    merge(rp, git, s)
    move(rp, s.id, "Done")
    return artifacts.find(rp, s.id)


def test_the_move_to_done_and_one_release_gate_per_tip_record_a_path_verdict(rp, git):
    s = _done(rp, git)
    tip = git(rp, "rev-parse", f"feature/{s.id}-s")
    [at_move] = cli_events(rp, release.PATHS_NOTE, s.id)
    assert at_move["stage"] == "12-release" and at_move["outcome"] == "info"
    assert at_move["note"] == f"release paths ok story={s.id} done=no commit={tip}"
    gate.run(rp, release=True)
    at_gate = cli_events(rp, release.PATHS_NOTE, s.id)[-1]
    assert at_gate["note"] == f"release paths ok story={s.id} done=yes commit={tip}"
    assert counted("A1", at_move) == counted("A1", at_gate) == "observed"
    gate.run(rp, release=True)                                     # the same tip again: no second opportunity
    gate.run(rp, release=True, story=s.id)
    gate.run(rp, release=True, check_only=True, story=s.id)        # `--check` reads; it writes nothing
    assert [e["note"] for e in cli_events(rp, release.PATHS_NOTE, s.id)] == [at_move["note"], at_gate["note"]]


def test_gate_release_story_of_a_story_not_done_is_a_decision_and_check_only_or_a_dirty_tree_write_nothing(rp, git):
    s = started(rp, git)
    gate.run(rp, release=True, check_only=True, story=s.id)
    assert cli_events(rp, release.PATHS_NOTE, s.id) == []
    (rp / "ok.flag").write_text("x\n")                              # a dirty tree: the gate judges no commit
    gate.run(rp, release=True, story=s.id)
    assert cli_events(rp, release.PATHS_NOTE, s.id) == []
    (rp / "ok.flag").unlink()
    gate.run(rp, release=True, story=s.id)
    [e] = cli_events(rp, release.PATHS_NOTE, s.id)
    assert e["note"].startswith(f"release paths ok story={s.id} done=no commit=")
    assert counted("A1", e) == "observed"


def test_a_refused_move_is_observed_and_a_done_story_outside_its_radius_is_the_failure(rp, git):
    s = started(rp, git, radius="app.py")
    (rp / "other.py").write_text("X = 1\n")
    commit(rp, git, "undeclared")
    assert release.checked_coverage(rp, s)                         # the check refuses it: the control working
    [refused] = cli_events(rp, release.PATHS_NOTE, s.id)
    assert refused["outcome"] == "info" and refused["note"].startswith(
        f"release paths refused reason=undeclared story={s.id} done=no commit=")
    assert counted("A1", refused) == "observed"
    s = artifacts.find(rp, s.id)
    s.path.write_text(s.path.read_text().replace("**Status:** In Progress", "**Status:** Done"))
    release.log_release_paths(rp, artifacts.find(rp, s.id))        # a Done story that never passed the check
    escape = cli_events(rp, release.PATHS_NOTE, s.id)[-1]
    assert " reason=undeclared " in escape["note"] and " done=yes " in escape["note"]
    assert escape["outcome"] == "info" and counted("A1", escape) == "failed"


@pytest.mark.parametrize("reason,want", [("undeclared", "failed"), ("empty", "failed"), ("config", "failed"),
                                         ("unmeasured", "observed")])
def test_each_refusal_reason_of_a_done_story_and_none_before_done_fails(reason, want):
    ev = {"stage": "12-release", "agent": "nu-sdlc", "outcome": "info",
          "note": f"release paths refused reason={reason} story=US-1 done=yes commit=-"}
    assert counted("A1", ev) == want
    assert counted("A1", {**ev, "note": ev["note"].replace("done=yes", "done=no")}) == "observed"
    assert counted("A1", {**ev, "agent": "nu-developer"}) is None


def test_no_branch_start_writes_nothing_and_a_failed_write_changes_no_answer(rp, git, monkeypatch):
    ep = artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    release.log_release_paths(rp, s)
    assert cli_events(rp, release.PATHS_NOTE, s.id) == []
    s2 = started(rp, git, radius="app.py")
    (rp / "other.py").write_text("X = 1\n")
    commit(rp, git, "undeclared")
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    assert any("outside its Blast-Radius" in p for p in release.checked_coverage(rp, s2))   # fail-closed


@pytest.mark.parametrize("note", ["release paths ok story=US-1 done=yes commit=-",
                                  "release paths refused reason=undeclared story=US-1 done=yes commit=-",
                                  "release paths"])
@pytest.mark.parametrize("agent,stage", [("nu-developer", "11-verification"), ("nu-qa-reviewer", "12-release")])
def test_log_refuses_a_copy_under_any_name(repo, note, agent, stage):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="nothing was logged"):
        log(repo, note, agent, stage)
    assert len(memory.read_events(repo)) == before


def test_a1_is_measurable_and_still_only_proposed():
    c = CONTRACTS["A1"]
    assert c["measurable"] is True and c["status"] == "proposed"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"] == {"stage": "12-release", "agent": "nu-sdlc", "note_prefix": "release paths "}
