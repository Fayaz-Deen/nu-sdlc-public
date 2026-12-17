"""Level-5 contract E4 (docs/audit-100-readiness/level5-contracts.proposed.json): each iteration of
scripts/run.sh that asked `nu-sdlc next` is judged by `nu-sdlc supervisor record` from a decision file in
the supervisor's own folder: `supervisor step held|diverged next=<rc> did=<d> ...` under the reserved name.
A file anywhere else is refused (no verdict); `nu-sdlc log` refuses the notes under any name, and a copy
under another name is never counted. run.sh owns no state: it writes only under its own folder."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_loop import epic, root, story  # noqa: E402,F401
from test_supervisor import supervise, sup_dir  # noqa: E402

from nu_sdlc import cli, loop, memory, supervisor  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_e4", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
E4 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["E4"]


def steps(root):
    return [e for e in memory.read_events(root, stage="loop") if e["note"].startswith("supervisor ")]


def verdict(e):
    return tuple(es._matches(E4[k], e) for k in ("opportunity", "observation", "failure"))


def decide(root, capsys=None, where=None, **d):
    f = where or (sup_dir(root) / "decision.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": "step", "claimant": "supervisor", **d}))
    return cli.main(["--root", str(root), "supervisor", "record", str(f)])


@pytest.mark.parametrize("rc,ids,did", [(0, 1, "launch"), (6, 0, "wait"), (3, 0, "stop"), (4, 0, "stop"),
                                         (5, 0, "stop"), (1, 0, "stop"), (0, 0, "stop")])
def test_an_action_by_the_rule_holds(root, rc, ids, did):
    assert decide(root, next=rc, ids=ids, did=did) == 0
    [e] = steps(root)
    assert (e["agent"], e["stage"], e["outcome"]) == ("nu-sdlc", "loop", "info")
    assert e["note"] == f"supervisor step held next={rc} did={did} ledger=none"
    assert verdict(e) == (True, True, False)
    assert not (sup_dir(root) / "decision.json").exists()          # consumed: one decision, one verdict


@pytest.mark.parametrize("rc,ids,did,want", [(3, 0, "launch", "stop"), (0, 1, "wait", "launch"),
                                              (6, 0, "stop", "wait"), (0, 0, "launch", "stop")])
def test_an_action_against_the_exit_code_diverges(root, rc, ids, did, want):
    decide(root, next=rc, ids=ids, did=did)
    [e] = steps(root)
    assert e["note"] == f"supervisor step diverged next={rc} did={did} want={want} ledger=none"
    assert verdict(e) == (True, False, True)


def test_an_exit_code_next_never_returned_diverges_against_the_ledger(root):
    memory.log_event(root, "loop", "nu-sdlc", "", "info",
                     note=f"{loop.NEXT_STOP_NOTE}paused rc=5 claimant=supervisor check=ok")
    decide(root, next=4, ids=0, did="stop")             # run.sh says 4; `next` recorded 5 for this claimant
    decide(root, next=5, ids=0, did="stop")
    notes = [e["note"] for e in steps(root)]
    assert notes == ["supervisor step diverged next=4 did=stop want=stop ledger=differ",
                     "supervisor step held next=5 did=stop ledger=agree"]
    # another claimant's records do not judge this one
    assert supervisor.ledger_check(root, 4, "other") == "none"


def test_fail_closed_a_file_outside_the_supervisor_folder_writes_no_verdict(root, tmp_path):
    for where in (root / "nu-sdlc" / "decision.json", tmp_path / "x" / "decision.json"):
        with pytest.raises(SystemExit, match="supervisor"):
            decide(root, where=where, next=0, ids=1, did="launch")
    with pytest.raises(SystemExit):                     # a replay finds the file gone
        cli.main(["--root", str(root), "supervisor", "record", str(sup_dir(root) / "decision.json")])
    with pytest.raises(SystemExit):
        decide(root, next="0", ids=1, did="launch")      # malformed
    evs = steps(root)
    assert evs and all(e["note"].startswith("supervisor record refused why=") for e in evs)
    assert not any(verdict(e)[0] for e in evs)


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-supervisor", "human", "nu-sdlc"])
def test_log_refuses_every_step_note_under_any_name_and_a_copy_does_not_count(root, agent):
    for note in ("supervisor step held next=0 did=launch ledger=none",
                 "supervisor step diverged next=3 did=launch want=stop ledger=none",
                 "supervisor record refused why=outside", "supervisor step"):
        with pytest.raises(SystemExit):
            cli.main(["--root", str(root), "log", "loop", agent, "", "info", "--note", note])
    assert steps(root) == []
    copy = {"stage": "loop", "agent": agent, "artifact_id": "", "outcome": "info",
            "note": "supervisor step held next=0 did=launch ledger=none"}
    assert verdict(copy)[0] is (agent == "nu-sdlc")


def test_run_sh_records_each_iteration_and_writes_only_its_own_folder(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    calls, log = supervise(root, tmp_path_factory, NU_SDLC_MAX_RUNS="2")
    assert len(calls) == 2 and "decision not recorded" not in log     # the fake session leaves the story open
    notes = [e["note"] for e in steps(root)]
    assert notes[0] == "supervisor step held next=0 did=launch ledger=agree"
    assert all(n.startswith("supervisor step held next=0 did=launch ") for n in notes) and len(notes) == 2
    assert not (sup_dir(root) / "decision.json").exists()
    # the script names no path outside its folder for a write: every redirect and file write targets $SUP
    text = (ROOT / "scripts" / "run.sh").read_text()
    targets = set(re.findall(r">>?\s*\"?(\$[A-Z_]+)", text))
    assert targets <= {"$SUP", "$LOGF", "$STOP"}, targets
