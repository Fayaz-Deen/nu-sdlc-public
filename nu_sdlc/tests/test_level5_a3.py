"""Level-5 instrumentation for A3: each floor run whose architecture check (config `architecture_rules`) consumed
the codebase index writes one freshness verdict of that index under the reserved name, before A4's record, and
it is what the proposed contract's selectors count (docs/audit-100-readiness/level5-contracts.proposed.json).
`fresh` and `rebuilt` are observed; `stale` (an index not at the judged commit, or unreadable) is the failure,
and the floor fails closed on it. `nu-sdlc log` refuses the prefix."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, codemap, floor, gitio, memory  # noqa: E402
from test_level5_instrumentation import cli_events, counted, log, story  # noqa: E402
from test_reviews import commit, set_config, started  # noqa: E402

RULES = [{"name": "ui does not reach the database", "from": "src/ui/*", "not_to": "src/db/*"}]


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


def test_a_behind_index_is_rebuilt_and_a_current_one_is_fresh_both_observed(rp, git):
    _layout(rp, git)
    s = started(rp, git, radius="app.py, src/")
    codemap.path(rp).unlink(missing_ok=True)
    assert floor.run(rp, s.id)["ok"]
    head = gitio.head(rp)[:12]
    codemap.write(rp)                                                   # the stored index is now at HEAD
    assert floor.run(rp, s.id)["ok"]
    rebuilt, fresh = cli_events(rp, codemap.INDEX_NOTE, s.id)
    assert rebuilt["stage"] == "11-verification" and rebuilt["outcome"] == "info"
    assert rebuilt["note"] == f"codemap index rebuilt decision=floor used={head} stored=none head={head}"
    assert fresh["note"] == f"codemap index fresh decision=floor used={head} stored={head} head={head}"
    assert counted("A3", rebuilt) == counted("A3", fresh) == "observed"
    events = memory.read_events(rp, artifact_id=s.id)
    assert events[-4]["note"] == fresh["note"] and events[-3]["note"].startswith(floor.ARCH_NOTE)
    assert events[-1]["note"].startswith("floor ok commit=")            # still the story's last floor event


def test_an_index_behind_the_judged_commit_is_stale_and_fails_the_floor(rp, git, monkeypatch):
    _layout(rp, git)
    s = started(rp, git, radius="app.py, src/")
    real = codemap.build

    def behind(root):                                                   # HEAD moved while the check read the tree
        return {**real(root), "head": "f" * 40}
    monkeypatch.setattr(codemap, "build", behind)
    res = floor.run(rp, s.id)
    assert not res["ok"] and codemap.STALE in res["reasons"]
    [e] = cli_events(rp, codemap.INDEX_NOTE, s.id)
    head = gitio.head(rp)[:12]
    assert e["note"] == f"codemap index stale decision=floor used={'f' * 12} stored=none head={head}"
    assert counted("A3", e) == "failed"


def test_an_unreadable_head_is_stale_never_fresh(rp, git, monkeypatch):
    _layout(rp, git)
    data = codemap.build(rp)
    sha = data["head"]

    def broken(root):
        raise OSError("git is gone")
    monkeypatch.setattr(codemap.gitio, "head", broken)
    note = codemap.index_note(rp, data, sha, sha, decision="floor")
    assert note.startswith("codemap index stale decision=floor used=none ")
    monkeypatch.undo()
    assert codemap.index_note(rp, {"head": None}, None, None, decision="floor").startswith("codemap index stale ")
    assert codemap.index_note(rp, "not an index", sha, sha, decision="floor").startswith("codemap index stale ")
    assert counted("A3", {"stage": "11-verification", "agent": "nu-sdlc", "note": note}) == "failed"


def test_no_consumption_writes_nothing(rp, git):
    s = started(rp, git)
    floor.run(rp, s.id)
    assert cli_events(rp, codemap.INDEX_NOTE, s.id) == []               # no `architecture_rules`
    set_config(rp, architecture_rules=[{"name": "half a rule", "from": "src/*"}])
    assert not floor.run(rp, s.id)["ok"]
    assert cli_events(rp, codemap.INDEX_NOTE, s.id) == []               # malformed: the index is never read
    unstarted = story(rp, start=False)                                  # the diff is not read
    set_config(rp, architecture_rules=RULES)
    floor.run(rp, unstarted.id)
    assert cli_events(rp, codemap.INDEX_NOTE, unstarted.id) == []
    before = len(memory.read_events(rp))
    codemap.impact(rp, ["src/ui/view.py"])                              # a read-only suggestion: no event
    assert len(memory.read_events(rp)) == before


@pytest.mark.parametrize("note", ["codemap index fresh decision=floor used=a stored=a head=a",
                                  "codemap index stale decision=floor used=a stored=none head=b",
                                  "codemap index"])
@pytest.mark.parametrize("agent,stage", [("nu-developer", "11-verification"), ("nu-sdlc", "11-verification"),
                                         ("nu-qa-reviewer", "12-release")])
def test_log_refuses_the_record_under_any_name(repo, note, agent, stage):
    assert codemap.INDEX_NOTE.rstrip() in cli._cli_evidence_notes()
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit) as refused:                          # the reserved name is refused first
        log(repo, note, agent, stage)
    assert agent == "nu-sdlc" or "codebase index freshness verdict" in str(refused.value)
    assert len(memory.read_events(repo)) == before


def test_a_copy_under_another_name_is_not_counted():
    note = "codemap index fresh decision=floor used=aaaaaaaaaaaa stored=aaaaaaaaaaaa head=aaaaaaaaaaaa"
    for agent in ("nu-developer", "nu", "nu-sdlc-bot"):
        assert counted("A3", {"stage": "11-verification", "agent": agent, "note": note}) is None
    assert counted("A3", {"stage": "12-release", "agent": "nu-sdlc", "note": note}) is None
