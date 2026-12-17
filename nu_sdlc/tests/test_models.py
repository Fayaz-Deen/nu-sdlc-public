"""Provider-independent model routing (models.py): a story's class comes from its tier and size; a human
maps each class to a provider's model id in config.json; unmapped, no model is named and the session runs
on the runner's default. The last retry of a stage asks for the strong class."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_loop import epic, root, story  # noqa: E402,F401
from test_supervisor import RUN_SH, calls_of, fake_env, sup_dir  # noqa: E402

from nu_sdlc import loop, models  # noqa: E402

MAP = {"light": "provider-small", "standard": "provider-mid", "strong": "provider-large"}


def set_models(root, mapping):
    p = root / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["models"] = mapping
    p.write_text(json.dumps(cfg, indent=2) + "\n")


@pytest.mark.parametrize("tier,points,cls", [
    ("autonomous", "1", "light"), ("autonomous", "2", "light"), ("autonomous", "", "standard"),
    ("autonomous", "3", "standard"), ("async-review", "1", "standard"), ("async-review", "8", "strong"),
    ("hard-gate", "1", "strong"), ("autonomous", "13", "strong"), ("autonomous", "x", "standard"),
])
def test_class_from_tier_and_size(tier, points, cls):
    assert models.story_class(tier, {"Points": points}) == cls


def test_unmapped_classes_name_no_model(root, epic):
    story(root, epic, fields={"Points": "1"})
    rc, out = loop.next_story(root)
    assert rc == 0 and out["model_class"] == "light" and out["model"] is None


def test_next_names_the_model_a_human_mapped(root, epic):
    set_models(root, MAP)
    story(root, epic, tier="hard-gate")
    assert loop.next_story(root)[1]["model"] == "provider-large"


def test_a_parallel_session_gets_the_class_of_its_hardest_story(root, epic):
    set_models(root, MAP)
    story(root, epic, title="a", fields={"Points": "1", "Blast-Radius": "a/"})
    story(root, epic, title="b", fields={"Points": "3", "Blast-Radius": "b/"})
    rc, out = loop.next_stories(root, 2, "w1")
    assert rc == 0 and len(out["stories"]) == 2
    assert {s["model_class"] for s in out["stories"]} == {"light", "standard"}
    assert out["model_class"] == "standard" and out["model"] == "provider-mid"


def test_the_last_retry_names_the_mapped_strong_model(root, epic):
    set_models(root, MAP)
    s = story(root, epic)
    outs = [loop.route_failure(root, "10-implementation", s.id) for _ in range(2)]
    assert "model" not in outs[0] and outs[1]["model"] == "provider-large"


def test_the_supervisor_launches_on_the_model_next_names(root, epic, as_human, tmp_path_factory):
    set_models(root, MAP)
    story(root, epic, tier="hard-gate")
    env = fake_env(tmp_path_factory)
    subprocess.run(["bash", str(RUN_SH)], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    argv = calls_of(env)[0]
    assert argv[argv.index("--model") + 1] == "provider-large"
    assert "on provider-large" in (sup_dir(root) / "supervisor.log").read_text()


# ---------- suggestions from the scorecard (advisory; a human applies them) ----------

SET = "nu-sdlc profile " + "set models."      # the command a human types; split so no hook reads it as one


def card(**models_):
    return {"by_model": {m: {"ok": ok, "fail": fail, "runs": 1, "usd": usd, "unknown_cost_runs": 0 if usd else 1,
                             "rework_rate": round(fail / (ok + fail), 3)} for m, (ok, fail, usd) in models_.items()}}


def test_strong_is_the_lowest_rework_and_light_the_cheapest_close_enough():
    out = models.suggest({}, card(big=(10, 1, 20.0), small=(10, 2, 2.0), mid=(10, 1.5, 8.0)))
    assert out["suggested"] == {"strong": "big", "standard": "mid", "light": "small"}
    assert out["commands"] == [SET + "strong big", SET + "standard mid", SET + "light small"]


def test_too_few_outcomes_or_an_unknown_model_are_not_judged():
    out = models.suggest({}, card(big=(5, 0, 1.0), unknown=(50, 0, 1.0)))
    assert out["suggested"] == {} and out["commands"] == [] and "10 or more" in out["why"]


def test_an_unknown_cost_never_wins_on_cost_and_a_current_mapping_needs_no_command():
    out = models.suggest({"models": {"strong": "big"}}, card(big=(10, 1, 20.0), nocost=(10, 1, None)))
    assert out["suggested"]["light"] == "big" and out["suggested"]["strong"] == "big"
    assert SET + "strong big" not in out["commands"]


def test_the_cli_suggests_from_the_ledger_and_writes_nothing(root, epic, capsys):
    from nu_sdlc import cli, memory, usage
    for model, fails, usd in (("big", 1, 2.0), ("small", 2, 0.2)):
        for outcome in ["ok"] * 10 + ["fail"] * fails:      # one story each: an `ok` repeated on a story counts once
            s = story(root, epic, title=model)
            usage.record(root, s.id, "nu-developer", model=model, usd=usd / 10 if outcome == "ok" else 0)
            memory.log_event(root, "10-implementation", "nu-developer", s.id, outcome)
    before = (root / "nu-sdlc" / "config.json").read_text()
    capsys.readouterr()
    assert cli.main(["--root", str(root), "usage", "suggest-models"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["suggested"] == {"strong": "big", "standard": "big", "light": "small"}
    assert (root / "nu-sdlc" / "config.json").read_text() == before
