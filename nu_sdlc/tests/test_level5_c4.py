"""Level-5 contract C4 (docs/audit-100-readiness/level5-contracts.proposed.json): each usage-limit hit
scripts/run.sh acted on, and each give-up after fast deaths, is judged by `nu-sdlc supervisor record`
against the rule (fallback first, then sleep until the reset; give up only at 5 fast deaths), with the
reset read again from the session's own log in the supervisor's folder:
`supervisor limit fallback|sleep|gave-up|misrouted ...` under the reserved name. `nu-sdlc log` refuses
the notes under any name, and a copy under another name is never counted."""
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_loop import epic, root, story  # noqa: E402,F401
from test_supervisor import supervise, sup_dir  # noqa: E402

from nu_sdlc import cli, memory, supervisor  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_c4", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
C4 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["C4"]
FB = "claude-opus-5-5"


def limits(root):
    return [e for e in memory.read_events(root, stage="loop") if e["note"].startswith("supervisor ")]


def verdict(e):
    return tuple(es._matches(C4[k], e) for k in ("opportunity", "observation", "failure"))


def run_log(root, name="run-1.jsonl", reset=None):
    """A session log in the supervisor's folder; `reset` set: it ended at a usage limit."""
    sup_dir(root).mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "result", "is_error": False, "result": "done"})]
    if reset is not None:
        lines = [json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": reset}}),
                 json.dumps({"type": "result", "is_error": True, "api_error_status": 429, "result": "limit"})]
    (sup_dir(root) / name).write_text("\n".join(lines) + "\n")
    return name


def decide(root, where=None, **d):
    f = where or (sup_dir(root) / "decision.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": "limit", "fallback": FB, "at": int(time.time()), **d}))
    return cli.main(["--root", str(root), "supervisor", "record", str(f)])


def test_fallback_then_sleep_then_give_up_by_the_rule(root):
    ahead, past = int(time.time()) + 3600, int(time.time()) - 600
    decide(root, did="fallback", model="default", deaths=2, log=run_log(root, "run-1.jsonl", ahead))
    decide(root, did="sleep", model=FB, deaths=0, log=run_log(root, "run-2.jsonl", ahead))
    decide(root, did="sleep", model="default", deaths=0, log=run_log(root, "run-3.jsonl", past))
    decide(root, did="gave-up", model="default", deaths=5, log=run_log(root, "run-4.jsonl"))
    evs = limits(root)
    assert [e["note"] for e in evs] == [
        f"supervisor limit fallback model=default reset={ahead} deaths=2 log=run-1.jsonl",
        f"supervisor limit sleep model={FB} reset={ahead} deaths=0 log=run-2.jsonl",
        f"supervisor limit sleep model=default reset={past} deaths=0 log=run-3.jsonl",
        "supervisor limit gave-up model=default reset=- deaths=5 log=run-4.jsonl"]
    assert all(e["agent"] == "nu-sdlc" and verdict(e) == (True, True, False) for e in evs)


@pytest.mark.parametrize("did,model,deaths,reset,want", [
    ("sleep", "default", 0, 3600, "fallback"),          # slept without trying the fallback
    ("sleep", "default", 0, -1, "fallback"),            # an unknown reset falls back too
    ("fallback", FB, 0, 3600, "sleep"),                 # already on the fallback
    ("gave-up", "default", 4, None, "continue"),        # gave up before the fast-death bound
    ("gave-up", "default", 5, 3600, "fallback"),        # a usage limit is not a death
    ("fallback", "default", 0, None, "continue"),       # acted on a limit the log does not show
])
def test_an_action_against_the_rule_is_misrouted(root, did, model, deaths, reset, want):
    r = None if reset is None else (reset if reset < 0 else int(time.time()) + reset)
    decide(root, did=did, model=model, deaths=deaths, log=run_log(root, reset=r))
    [e] = limits(root)
    assert e["note"].startswith(f"supervisor limit misrouted did={did} want={want} model={model} ")
    assert verdict(e) == (True, False, True)


def test_fail_closed_refusals_write_no_verdict(root, tmp_path):
    name = run_log(root, reset=-1)
    with pytest.raises(SystemExit):           # the decision file outside the supervisor's folder
        decide(root, where=tmp_path / "decision.json", did="fallback", model="default", deaths=0, log=name)
    with pytest.raises(SystemExit):           # a log name that leaves the folder
        decide(root, did="fallback", model="default", deaths=0, log="../config.json")
    with pytest.raises(SystemExit):           # no such log
        decide(root, did="fallback", model="default", deaths=0, log="run-9.jsonl")
    with pytest.raises(SystemExit):           # a clock far off this one's
        decide(root, did="fallback", model="default", deaths=0, log=name, at=int(time.time()) - 86400)
    evs = limits(root)
    assert evs and all(e["note"].startswith("supervisor record refused why=") for e in evs)
    assert not any(verdict(e)[0] for e in evs)


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-supervisor", "human", "nu-sdlc"])
def test_log_refuses_every_limit_note_under_any_name_and_a_copy_does_not_count(root, agent):
    for note in ("supervisor limit fallback model=default reset=-1 deaths=0 log=run-1.jsonl",
                 "supervisor limit misrouted did=sleep want=fallback model=m reset=1 deaths=0 log=r",
                 "supervisor limit gave-up model=m reset=- deaths=5 log=r", "supervisor limit"):
        with pytest.raises(SystemExit):
            cli.main(["--root", str(root), "log", "loop", agent, "", "info", "--note", note])
    assert limits(root) == []
    copy = {"stage": "loop", "agent": agent, "artifact_id": "", "outcome": "info",
            "note": "supervisor limit sleep model=m reset=-1 deaths=0 log=run-1.jsonl"}
    assert verdict(copy)[0] is (agent == "nu-sdlc")


def test_run_sh_records_the_fallback_then_the_sleep(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    calls, log = supervise(root, tmp_path_factory, mode="limit_twice", FAKE_RESET_IN="-115")
    assert len(calls) == 3 and "decision not recorded" not in log
    notes = [e["note"] for e in limits(root) if e["note"].startswith("supervisor limit")]
    assert [n.split()[2] for n in notes] == ["fallback", "sleep"], notes
    assert notes[0].startswith("supervisor limit fallback model=default ") and f"model={FB} " in notes[1]


def test_run_sh_records_the_give_up_at_its_bound(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    calls, _ = supervise(root, tmp_path_factory, mode="die", NU_SDLC_MAX_RUNS="10")
    assert len(calls) == 5
    [n] = [e["note"] for e in limits(root) if e["note"].startswith("supervisor limit")]
    assert n.startswith("supervisor limit gave-up model=default reset=- deaths=5 log=run-")
    # run.sh's bound is the CLI's
    assert re.search(r'\[ "\$fast" -ge (\d+) \]', (ROOT / "scripts" / "run.sh").read_text()).group(1) \
        == str(supervisor.FAST_DEATH_BOUND)
