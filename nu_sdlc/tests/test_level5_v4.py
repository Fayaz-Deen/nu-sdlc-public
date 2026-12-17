"""Level-5 instrumentation for V4: every floor run writes the state of each check under the reserved name,
before its `floor ok|fail` line (`check states ... flaky=<checks|-> tier=<t> held=<yes|no|->`). Flaky is a
test command that failed and then passed on the floor's second run of it; it is never shown as `pass`, and
a flaky run that leaves the story below async-review is the contract's failure. `nu-sdlc log` refuses the
prefix under any name (docs/audit-100-readiness/level5-contracts.proposed.json)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, floor, memory  # noqa: E402
from test_level5_instrumentation import CONTRACTS, cli_events, counted, log  # noqa: E402
from test_reviews import set_config, started  # noqa: E402

MISSING = "format=missing typecheck=missing build=missing sast=missing deps=missing license=missing"


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def _flaky(tmp_path_factory):
    flag = tmp_path_factory.mktemp("flake") / "ran-once"     # outside the repo: the floor checks a clean commit
    return f"test -f {flag} || {{ touch {flag}; exit 1; }}"      # fails the first time only


def test_a_flaky_test_is_never_a_pass_and_its_raise_holds(rp, git, tmp_path_factory):
    set_config(rp, commands={"test": _flaky(tmp_path_factory), "lint": None})
    s = started(rp, git)
    assert floor.run(rp, s.id)["ok"]
    floor.run(rp, s.id)                                      # the flag is there now: a clean pass
    flaky, clean = cli_events(rp, floor.CHECK_STATES_NOTE, s.id)
    assert flaky["stage"] == "11-verification" and flaky["outcome"] == "info"
    assert flaky["note"] == f"check states test=flaky lint=off {MISSING} flaky=test tier=async-review held=yes"
    assert clean["note"] == f"check states test=pass lint=off {MISSING} flaky=- tier=async-review held=-"
    assert counted("V4", flaky) == counted("V4", clean) == "observed"
    notes = [e["note"] for e in memory.read_events(rp, artifact_id=s.id)]
    assert notes[-2] == clean["note"] and notes[-1].startswith("floor ok commit=")   # before the result line


def test_a_test_that_fails_twice_is_a_failed_floor_observed_not_flaky(rp, git):
    set_config(rp, commands={"test": "exit 1"})
    s = started(rp, git)
    assert not floor.run(rp, s.id)["ok"]
    [e] = cli_events(rp, floor.CHECK_STATES_NOTE, s.id)
    assert e["note"] == f"check states test=fail lint=missing {MISSING} flaky=- tier=autonomous held=-"
    assert counted("V4", e) == "observed"
    assert memory.read_events(rp, artifact_id=s.id)[-1]["note"].startswith("floor fail commit=")


def test_a_flaky_run_whose_raise_does_not_land_is_the_failure(rp, git, tmp_path_factory, monkeypatch):
    set_config(rp, commands={"test": _flaky(tmp_path_factory)})
    s = started(rp, git)
    monkeypatch.setattr(floor, "_raise_tier", lambda *a, **k: None)          # the raise is lost
    assert floor.run(rp, s.id)["ok"]
    assert artifacts.find(rp, s.id).tier == "autonomous"
    [e] = cli_events(rp, floor.CHECK_STATES_NOTE, s.id)
    assert e["note"].endswith(" flaky=test tier=autonomous held=no")
    assert counted("V4", e) == "failed"


def test_an_unknown_tier_or_state_fails_closed_and_no_test_is_no_opportunity():
    note = floor.check_states_note([{"check": "test", "state": "flaky"}], "made up")
    assert note == "check states test=flaky flaky=test tier=made_up held=no"
    assert counted("V4", {"stage": "11-verification", "agent": "nu-sdlc", "note": note}) == "failed"
    odd = floor.check_states_note([{"check": "test", "state": "weird"}], "autonomous")
    assert odd == "check states test=unknown flaky=- tier=autonomous held=-"
    for state in ("not configured", "off (human)"):
        none = floor.check_states_note([{"check": "test", "state": state}], "autonomous")
        assert counted("V4", {"stage": "11-verification", "agent": "nu-sdlc", "note": none}) is None


def test_a_copy_under_another_name_or_stage_does_not_count():
    note = "check states test=flaky flaky=test tier=autonomous held=no"
    assert counted("V4", {"stage": "11-verification", "agent": "nu-developer", "note": note}) is None
    assert counted("V4", {"stage": "12-release", "agent": "nu-sdlc", "note": note}) is None


@pytest.mark.parametrize("note", ["check states test=pass flaky=- tier=autonomous held=-",
                                  "check states test=flaky flaky=test tier=autonomous held=no", "check statesX"])
@pytest.mark.parametrize("agent,stage", [("nu-developer", "11-verification"), ("nu-sdlc", "11-verification"),
                                         ("nu-qa-reviewer", "12-release")])
def test_log_refuses_a_copy_under_any_name(repo, note, agent, stage):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit):
        log(repo, note, agent, stage)
    assert len(memory.read_events(repo)) == before


def test_v4_is_measurable_and_still_only_proposed():
    c = CONTRACTS["V4"]
    assert c["measurable"] is True and c["status"] == "proposed"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"]["agent"] == "nu-sdlc" and c["failure"] == {"note_prefix": "check states ",
                                                                        "note_token": "held=no"}
