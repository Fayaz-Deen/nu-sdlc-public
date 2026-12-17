"""Level-5 instrumentation for A4: each floor run with config `architecture_rules` set writes one record of what
the architecture check read and found, under the reserved name, before the run's `floor ok|fail` line, and it is
what the proposed contract's selectors count (docs/audit-100-readiness/level5-contracts.proposed.json). A pass
with a hit, or a pass without reading the diff, is the failure. `nu-sdlc log` refuses the prefix."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, floor, memory  # noqa: E402
from test_level5_instrumentation import cli_events, counted, log, story  # noqa: E402
from test_reviews import commit, set_config, started  # noqa: E402

RULES = [{"name": "ui does not reach the database", "from": "src/ui/*", "not_to": "src/db/*"},
         {"name": "deps", "new_dependency": "review"}]


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def _layout(rp, git):
    (rp / "src" / "ui").mkdir(parents=True)
    (rp / "src" / "db").mkdir(parents=True)
    (rp / "src" / "db" / "store.py").write_text("ROWS = []\n")
    (rp / "src" / "ui" / "view.py").write_text("X = 1\n")
    commit(rp, git, "layout")
    set_config(rp, architecture_rules=RULES)


def test_a_pass_and_a_hit_are_both_held_and_logged_before_the_floor_line(rp, git):
    _layout(rp, git)
    s = started(rp, git, radius="app.py, src/")
    assert floor.run(rp, s.id)["ok"]
    (rp / "src" / "ui" / "view.py").write_text("from src.db import store\nX = store.ROWS\n")
    commit(rp, git, "reach the database")
    res = floor.run(rp, s.id)
    assert not res["ok"] and any("architecture rule 'ui does not reach the database'" in r for r in res["reasons"])
    held, hit = cli_events(rp, floor.ARCH_NOTE, s.id)
    assert held["stage"] == "11-verification" and held["outcome"] == "info"
    assert held["note"] == "architecture rules held ran=yes rules=2 checked=1 matched=0 hits=0 floor=ok"
    assert hit["note"] == "architecture rules held ran=yes rules=2 checked=2 matched=1 hits=1 floor=fail"
    assert counted("A4", held) == counted("A4", hit) == "observed"
    events = memory.read_events(rp, artifact_id=s.id)
    assert events[-1]["note"].startswith("floor fail commit=")            # still the story's last floor event
    # then V4's check states record (written on every floor run), then the floor line
    assert events[-3]["note"] == hit["note"] and events[-2]["note"].startswith(floor.CHECK_STATES_NOTE)


def test_a_malformed_rule_list_and_an_unread_diff_fail_closed_and_stay_held(rp, git):
    s = started(rp, git)
    set_config(rp, architecture_rules=[{"name": "half a rule", "from": "src/*"}])
    assert not floor.run(rp, s.id)["ok"]
    [e] = cli_events(rp, floor.ARCH_NOTE, s.id)
    assert e["note"] == "architecture rules held ran=yes rules=1 checked=1 matched=0 hits=1 floor=fail"
    unstarted = story(rp, start=False)                                  # no start commit: the diff is not read
    set_config(rp, architecture_rules=RULES)
    res = floor.run(rp, unstarted.id)
    assert not res["ok"] and any("no start commit" in r for r in res["reasons"])
    [blind] = cli_events(rp, floor.ARCH_NOTE, unstarted.id)
    assert blind["note"] == "architecture rules held ran=no rules=2 checked=0 matched=0 hits=0 floor=fail"
    assert counted("A4", blind) == "observed"


def test_a_pass_with_a_hit_or_without_the_diff_is_the_failure_and_no_rules_write_nothing(rp, git):
    escaped = floor.architecture_note(RULES, ["src/ui/view.py"], 1, ok=True)
    assert escaped == "architecture rules escaped ran=yes rules=2 checked=1 matched=1 hits=1 floor=ok"
    blind = floor.architecture_note(RULES, None, 0, ok=True)
    assert blind == "architecture rules escaped ran=no rules=2 checked=0 matched=0 hits=0 floor=ok"
    assert floor.architecture_note(RULES, None, 0, ok=False).startswith("architecture rules held ran=no ")
    assert floor.architecture_note("not a list", ["a.py"], 1, ok=False).startswith("architecture rules held ran=yes rules=0 ")
    for note in (escaped, blind):
        assert counted("A4", {"stage": "11-verification", "agent": "nu-sdlc", "note": note}) == "failed"
    s = started(rp, git)
    floor.run(rp, s.id)
    assert cli_events(rp, floor.ARCH_NOTE, s.id) == []                 # no `architecture_rules`: no opportunity


@pytest.mark.parametrize("note", ["architecture rules held ran=yes rules=1 checked=1 matched=1 hits=0 floor=ok",
                                  "architecture rules escaped ran=no rules=1 checked=0 matched=0 hits=0 floor=ok"])
@pytest.mark.parametrize("agent,stage", [("nu-developer", "11-verification"), ("nu-sdlc", "11-verification"),
                                         ("nu-qa-reviewer", "12-release")])
def test_log_refuses_the_record_under_any_name(repo, note, agent, stage):
    assert floor.ARCH_NOTE in cli._cli_evidence_notes()
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit) as refused:                          # the reserved name is refused first
        log(repo, note, agent, stage)
    assert agent == "nu-sdlc" or "nothing was logged" in str(refused.value)
    assert len(memory.read_events(repo)) == before


def test_a_copy_under_another_name_is_not_counted():
    note = "architecture rules escaped ran=yes rules=1 checked=1 matched=1 hits=1 floor=ok"
    for agent in ("nu-developer", "nu", "nu-sdlc-bot"):
        assert counted("A4", {"stage": "11-verification", "agent": agent, "note": note}) is None
    assert counted("A4", {"stage": "12-release", "agent": "nu-sdlc", "note": note}) is None
