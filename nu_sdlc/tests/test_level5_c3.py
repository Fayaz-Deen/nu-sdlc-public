"""Level-5 contract C3 (conflict routed ... back=yes|blocked|no): each routed failure whose note names a merge
conflict writes one verdict under the reserved name on where the route left the story; `back=no` (still
Verified or Done, releasable on its pre-conflict evidence) is the failure. `nu-sdlc log` refuses a copy."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, index, loop, memory, status, verify

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["C3"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


@pytest.fixture
def root(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    (tmp_path / "nu-sdlc" / "stage-registry.json").write_text(
        (ROOT / "agents" / "_contracts" / "stage-registry.json").read_text())
    return tmp_path


def verified(root):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    index.write(root)
    for t in ("Ready", "In Progress"):
        assert status.transition(root, s.id, t) == []
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    assert status.transition(root, s.id, "Verified") == []
    return s


def verdicts(root):
    return [e for e in memory.read_events(root, stage="loop") if e["note"].startswith(loop.CONFLICT_ROUTE_NOTE)]


def test_c3_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"


def test_a_conflict_routed_to_stage_10_is_one_observed_verdict(root):
    s = verified(root)
    out = loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    assert out["status"] == "In Progress"
    [v] = verdicts(root)
    assert (v["agent"], v["outcome"], v["artifact_id"]) == ("nu-sdlc", "info", s.id)
    assert v["note"] == f"conflict routed story={s.id} stage=10-implementation from=Verified to=In_Progress back=yes"
    assert counted(v) == "observed"


def test_spent_retries_leave_it_blocked_for_a_human_and_that_is_observed(root):
    s = verified(root)
    outs = [loop.route_failure(root, "10-implementation", s.id, note="Merge conflict: calc.py", category="integration")
            for _ in range(3)]                  # the registry's 10-implementation budget is 2 retries
    assert [o["action"] for o in outs] == ["retry", "reassess", "exhausted"]
    assert [v["note"].rsplit(" ", 1)[1] for v in verdicts(root)] == ["back=yes", "back=yes", "back=blocked"]
    last = verdicts(root)[-1]
    assert last["note"].endswith(" from=In_Progress to=Blocked back=blocked") and counted(last) == "observed"


def test_a_conflict_that_leaves_the_story_verified_is_the_failure(root):
    s = verified(root)
    loop.route_failure(root, "12-release", s.id, note="merge conflict: calc.py")   # a stage that sends nothing back
    assert artifacts.find(root, s.id).status == "Verified"
    [v] = verdicts(root)
    assert v["outcome"] == "fail" and v["note"].endswith(" stage=12-release from=Verified to=Verified back=no")
    assert counted(v) == "failed"


def test_a_failed_move_back_is_the_failure(root, monkeypatch):
    s = verified(root)
    monkeypatch.setattr(status, "transition", lambda *a, **k: ["refused"])
    loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    [v] = verdicts(root)
    assert v["note"].endswith(" to=Verified back=no") and counted(v) == "failed"


def test_an_unreadable_status_after_the_route_fails_closed(root, monkeypatch):
    s = verified(root)
    real_find, real_route, routed = artifacts.find, loop._route_failure, []

    def route(*a, **k):
        out = real_route(*a, **k)
        routed.append(out)
        return out

    def find(r, sid):
        if routed:                              # the route's own reads pass; the verdict's read cannot
            raise SystemExit("unreadable")
        return real_find(r, sid)
    monkeypatch.setattr(loop, "_route_failure", route)
    monkeypatch.setattr(artifacts, "find", find)
    loop.route_failure(root, "12-release", s.id, note="merge conflict: calc.py")
    [v] = verdicts(root)
    assert v["note"].endswith(" to=unreadable back=no") and counted(v) == "failed"


def test_a_route_that_names_no_conflict_or_a_duplicate_writes_nothing(root):
    s = verified(root)
    loop.route_failure(root, "10-implementation", s.id, note="tests failed", key="k1")
    loop.route_failure(root, "10-implementation", s.id, note="merge conflict: a.py", key="k1")   # a duplicate
    assert verdicts(root) == []


def test_a_failed_verdict_write_never_changes_the_route(root, monkeypatch):
    s = verified(root)
    real = memory.log_event

    def boom(r, stage, agent, aid, outcome, note="", **k):
        if note.startswith(loop.CONFLICT_ROUTE_NOTE):
            raise OSError("disk full")
        return real(r, stage, agent, aid, outcome, note=note, **k)
    monkeypatch.setattr(memory, "log_event", boom)
    out = loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    assert out["status"] == "In Progress" and verdicts(root) == []


def test_a_copy_under_another_name_does_not_count():
    note = "conflict routed story=US-0001 stage=10-implementation from=Verified to=In_Progress back=yes"
    assert counted({"stage": "loop", "agent": "nu-developer", "artifact_id": "US-0001", "outcome": "info",
                    "note": note}) is None


@pytest.mark.parametrize("note", ["conflict routed story=US-0001 stage=10-implementation from=Verified "
                                  "to=In_Progress back=yes", "conflict routed", "conflict routed back=no"])
@pytest.mark.parametrize("agent", ["nu-developer", "nu-integrator", "w1"])
def test_log_refuses_a_forged_conflict_verdict(root, note, agent):
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit, match="a merge conflict route"):
        cli.main(["--root", str(root), "log", "loop", agent, "", "info", "--note", note])
    assert len(memory.read_events(root)) == before
