"""Level-5 instrumentation for U2: every profile detection (read from manifests, never by running anything) writes
a `detect verdict` under the reserved name, and the first floor run after it judges it once (`detect judged
held|wrong|none`): a command it filled that the shell cannot find or execute (exit 126/127) or an ecosystem whose
manifest gave no command is a wrong detection - a missing command is not a pass. `nu-sdlc log` refuses both
prefixes under any name, and a copy under another name is neither judged nor counted.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import floor, memory, profile  # noqa: E402
from test_level5_instrumentation import CONTRACTS, cli_events, counted, log  # noqa: E402
from test_reviews import commit, set_config, started  # noqa: E402

JUDGED = floor.DETECT_JUDGED_NOTE


@pytest.fixture
def bare(repo):
    """An initialised repo whose profile has no command yet, its state kept out of git."""
    set_config(repo, commands={})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def detected(repo, git, files, symlinks=()):
    for name, text in files.items():
        (repo / name).write_text(text)
    for name, target in symlinks:
        os.symlink(target, repo / name)
    commit(repo, git, "manifests")
    profile.detect(repo)
    return [e for e in memory.read_events(repo, stage="profile") if e["note"].startswith(profile.DETECT_VERDICT_NOTE)]


def test_u2_is_measurable_and_still_only_proposed():
    c = CONTRACTS["U2"]
    assert c["measurable"] is True and c["status"] == "proposed" and c["source"] == "ledger"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"] == {"stage": "11-verification", "agent": "nu-sdlc", "note_prefix": "detect judged ",
                                "note_token": ["held", "wrong"]}
    assert c["failure"] == {"note_prefix": "detect judged wrong"} and c["shares_evidence_with"] == ["U4"]


def test_a_detection_whose_command_runs_is_held_once(bare, git):
    [v] = detected(bare, git, {"Makefile": "test:\n\ttrue\n"})
    assert v["agent"] == "nu-sdlc" and v["stage"] == "profile"
    assert v["note"] == f"detect verdict ecosystem=make filled=test:make:{profile._short('make test')} empty=-"
    s = started(bare, git)
    assert floor.run(bare, s.id)["ok"]
    [j] = cli_events(bare, JUDGED, s.id)
    of = v["prev"][:12]
    assert j["note"] == (f"detect judged held of={of} ecosystem=make ok=test notfound=- changed=- empty=- "
                         "ext=- ext_held=-")
    assert counted("U2", j) == "observed" and counted("U4", j) is None
    notes = [e["note"] for e in memory.read_events(bare, artifact_id=s.id)]
    assert notes[-3] == j["note"] and notes[-2].startswith("check states ") and notes[-1].startswith("floor ok")
    floor.run(bare, s.id)                                         # judged once: the next floor run adds nothing
    assert cli_events(bare, JUDGED, s.id) == [j]


def test_a_filled_command_the_shell_cannot_run_is_a_wrong_detection(bare, git):
    (bare / "mvnw").write_text("#!/bin/sh\nexit 0\n")              # not executable: the shell answers 126
    [v] = detected(bare, git, {"pom.xml": "<project/>\n"})
    s = started(bare, git)
    report = floor.run(bare, s.id)
    assert not report["ok"] and report["checks"][0]["code"] == 126  # the floor fails as before; U2 names why
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"] == (f"detect judged wrong of={v['prev'][:12]} ecosystem=maven ok=- notfound=test changed=- "
                         "empty=- ext=maven ext_held=no")
    assert counted("U2", j) == "failed"


def test_an_ecosystem_with_no_command_is_a_wrong_detection(bare, git):
    # a pyproject.toml that cannot be read (a dangling symlink): the stack is seen and no command comes of it
    [v] = detected(bare, git, {"Makefile": "lint:\n\ttrue\n"}, symlinks=[("pyproject.toml", "missing.toml")])
    assert v["note"].endswith(" empty=python") and "ecosystem=python" in v["note"]
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert " ok=lint notfound=- " in j["note"] and " empty=python " in j["note"]
    assert j["note"].startswith("detect judged wrong ") and counted("U2", j) == "failed"


def test_a_key_changed_before_the_floor_is_not_judged(bare, git):
    detected(bare, git, {"Makefile": "test:\n\ttrue\n"})
    set_config(bare, commands={"test": "true"})                   # a human changed it: not this detection's
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"].startswith("detect judged none ") and " changed=test " in j["note"]
    assert counted("U2", j) is None


def test_no_detection_no_judgement(bare, git):
    set_config(bare, commands={"test": "true"})
    s = started(bare, git)
    floor.run(bare, s.id)
    assert cli_events(bare, JUDGED, s.id) == []


def test_a_judgement_that_raises_reads_wrong_and_never_changes_the_floor(bare, git, monkeypatch):
    detected(bare, git, {"Makefile": "test:\n\ttrue\n"})
    s = started(bare, git)
    def boom(*a, **k):
        raise ValueError("cannot read")
    monkeypatch.setattr(floor.profile, "_short", boom)
    assert floor.run(bare, s.id)["ok"]                            # the floor's answer stands
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"] == "detect judged wrong of=- why=unchecked"
    assert counted("U2", j) == "failed" and counted("U4", j) is None


def test_an_unreadable_verdict_under_the_reserved_name_is_wrong(bare, git):
    memory.log_event(bare, "profile", "nu-sdlc", "", "info", note="detect verdict garbled")
    set_config(bare, commands={"test": "true"})
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"].startswith("detect judged wrong of=") and j["note"].endswith(" why=unreadable")


def test_a_lost_write_never_changes_detect_or_the_floor(bare, git, monkeypatch):
    monkeypatch.setattr(profile.memory, "log_refusal", lambda *a, **k: False)
    assert detected(bare, git, {"Makefile": "test:\n\ttrue\n"}) == []
    s = started(bare, git)
    assert floor.run(bare, s.id)["ok"] and cli_events(bare, JUDGED, s.id) == []


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-bot", "human"])
@pytest.mark.parametrize("note", ["detect judged held of=000000000000 ecosystem=make ok=test notfound=- changed=- "
                                  "empty=- ext=- ext_held=-", "detect verdict ecosystem=make filled=- empty=-",
                                  "detect judged", "detect verdict"])
def test_log_refuses_a_verdict_or_judgement_under_any_name(repo, agent, note):
    with pytest.raises(SystemExit, match="detect verdict or its judgement"):
        log(repo, note, agent=agent)
    assert not [e for e in memory.read_events(repo) if e["note"].startswith("detect ")]


def test_a_copy_under_another_name_is_neither_judged_nor_counted(bare, git):
    memory.log_event(bare, "profile", "nu-developer", "", "info",
                     note=f"detect verdict ecosystem=make filled=test:make:{profile._short('true')} empty=-")
    set_config(bare, commands={"test": "true"})
    s = started(bare, git)
    floor.run(bare, s.id)
    assert cli_events(bare, JUDGED, s.id) == []                    # the floor judges the reserved name only
    copy = {"stage": "11-verification", "agent": "nu-developer", "artifact_id": s.id, "outcome": "info",
            "note": "detect judged held of=000000000000 ecosystem=make ok=test notfound=- changed=- empty=- ext=- ext_held=-"}
    assert counted("U2", copy) is None and counted("U4", copy) is None
