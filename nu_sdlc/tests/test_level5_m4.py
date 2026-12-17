"""Level-5 contract M4 (docs/audit-100-readiness/level5-contracts.proposed.json): each `usage suggest-models`
answer on a distinct measured record is judged against the recorded rule, read again from the scorecard,
under the reserved name: `models suggest ok|failed ... digest=`. Asking again on the same record writes
nothing; no model measured is `models suggest none` (not an opportunity). `nu-sdlc log` refuses every form
under any name, and a copy under another name is never counted."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_loop import epic, root, story  # noqa: E402,F401

from nu_sdlc import cli, memory, models, usage  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_m4", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
M4 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["M4"]


def suggest_events(root):
    return [e for e in memory.read_events(root, stage="usage") if e["note"].startswith("models suggest")]


def verdict(e):
    """(opportunity, observed, failed) of one event under M4's selectors."""
    return tuple(es._matches(M4[k], e) for k in ("opportunity", "observation", "failure"))


def measure(root, epic, model, oks, fails, usd):
    """`oks + fails` stories run on `model`, one outcome each; `usd=None` records no cost."""
    for i in range(oks + fails):
        sid = story(root, epic, title=model).id
        kw = {} if usd is None else {"usd": usd}
        usage.record(root, sid, "nu-developer", model=model, **kw)
        memory.log_event(root, "10-implementation", "nu-developer", sid, "ok" if i < oks else "fail")


def ask(root, capsys):
    capsys.readouterr()
    assert cli.main(["--root", str(root), "usage", "suggest-models"]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_suggestion_by_the_rule_is_ok_once_per_measured_record(root, epic, capsys):
    measure(root, epic, "big", 10, 1, 2.0)
    measure(root, epic, "small", 10, 2, 0.2)
    out = ask(root, capsys)
    assert out["suggested"] == {"strong": "big", "standard": "big", "light": "small"}
    [e] = suggest_events(root)
    assert (e["agent"], e["stage"], e["artifact_id"], e["outcome"]) == ("nu-sdlc", "usage", "models", "info")
    assert e["note"].startswith("models suggest ok light=small standard=big strong=big measured=2 digest=")
    assert verdict(e) == (True, True, False)
    assert ask(root, capsys) == out                     # the same record again: same answer, no second verdict
    assert len(suggest_events(root)) == 1
    measure(root, epic, "small", 1, 0, 0.2)        # the record moved: a new opportunity
    ask(root, capsys)
    assert len(suggest_events(root)) == 2


def test_a_cheapest_pick_with_no_known_cost_fails_as_uncosted(root, epic, capsys):
    measure(root, epic, "nocost", 10, 1, None)
    out = ask(root, capsys)
    assert out["suggested"] == {"strong": "nocost", "standard": "nocost", "light": "nocost"}   # the answer is unchanged
    [e] = suggest_events(root)
    assert e["note"].startswith("models suggest failed why=uncosted light=nocost standard=nocost strong=nocost ")
    assert verdict(e) == (True, True, True)


def test_a_suggestion_that_contradicts_the_rule_or_rests_on_thin_data_fails():
    card = {"by_model": {m: {"ok": 10, "fail": f, "runs": 1, "usd": u, "unknown_cost_runs": 0,
                             "rework_rate": round(f / (10 + f), 3)} for m, f, u in
                         (("big", 1, 20.0), ("small", 3, 2.0), ("tiny", 0, 0.0))}}
    card["by_model"]["tiny"]["ok"] = 3                                  # under MIN_OUTCOMES: never judged
    good = models.suggest({}, card)
    assert models.suggestion_problems(good, card) == []
    bad = {"suggested": {"strong": "small", "standard": "big", "light": "tiny"}}
    assert models.suggestion_problems(bad, card) == ["contradicts", "thin"]
    assert models.suggestion_problems({"suggested": {}}, card) == ["thin"]


def test_a_check_that_raises_fails_closed_and_no_data_is_not_an_opportunity(root, epic, capsys, monkeypatch):
    out = ask(root, capsys)
    assert out["suggested"] == {}
    [none] = suggest_events(root)
    assert none["note"].startswith("models suggest none measured=0 digest=") and verdict(none) == (False, False, False)

    def boom(*_):
        raise ValueError("broken")
    measure(root, epic, "big", 10, 0, 1.0)
    monkeypatch.setattr(models, "suggestion_problems", boom)
    out = ask(root, capsys)
    assert out["suggested"]["strong"] == "big"                   # the answer stands
    e = suggest_events(root)[-1]
    assert e["note"].startswith("models suggest failed why=unchecked light=big standard=big strong=big ") and verdict(e) == (True, True, True)


def test_a_failed_write_never_changes_the_answer(root, epic, capsys, monkeypatch):
    measure(root, epic, "big", 10, 0, 1.0)

    def refuse(*_a, **_k):
        raise OSError("read-only ledger")
    monkeypatch.setattr(memory, "log_event", refuse)
    assert ask(root, capsys)["suggested"]["strong"] == "big"
    monkeypatch.undo()
    assert suggest_events(root) == []


@pytest.mark.parametrize("agent", ["nu-developer", "nu-architect", "human", "nu-sdlc"])
def test_log_refuses_every_suggestion_note_under_any_name_and_a_copy_does_not_count(root, agent):
    for note in ("models suggest ok light=a standard=a strong=a measured=1 digest=0123456789abcdef",
                 "models suggest failed why=uncosted light=a standard=a strong=a measured=1 digest=0",
                 "models suggest none measured=0 digest=0", "models suggestion", "models suggest"):
        with pytest.raises(SystemExit):
            cli.main(["--root", str(root), "log", "usage", agent, "models", "info", "--note", note])
    assert suggest_events(root) == []
    copy = {"stage": "usage", "agent": agent, "artifact_id": "models", "outcome": "info",
            "note": "models suggest ok light=a standard=a strong=a measured=1 digest=0123456789abcdef"}
    assert verdict(copy)[0] is (agent == "nu-sdlc")    # observation and failure are read among opportunities only
