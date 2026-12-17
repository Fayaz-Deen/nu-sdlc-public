"""Level-5 instrumentation for C1: every failure `nu-sdlc route` routes writes one `route verdict ok|failed`
under the reserved name, held to what C1 promises when read again after the route: a category picked the
strategy, a retry stays within max_retries, an exhaustion leaves the story Blocked with an open decision.
`nu-sdlc log` refuses a copy under any name, and a copy under another name is not counted."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, decisions, loop, memory
from nu_sdlc.tests.test_recovery import epic, root, story, write_registry  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["C1"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


def verdicts(root, sid):  # noqa: F811
    return [e for e in memory.read_events(root, stage="loop", artifact_id=sid)
            if e["note"].startswith(loop.ROUTE_VERDICT_NOTE)]


def test_c1_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"
    assert (CONTRACT["declared"], CONTRACT["window_start"]) == ("2026-12-11", "2027-01-01")
    assert CONTRACT["opportunity"] == {"stage": "loop", "agent": "nu-sdlc", "note_prefix": "route verdict "}


def test_a_classified_retry_within_the_bound_is_observed(root):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 2}})
    s = story(root, epic(root))
    out = loop.route_failure(root, "10-implementation", s.id, note="db down", category="environment")
    assert out["action"] == "retry"
    [v] = verdicts(root, s.id)
    assert v["agent"] == "nu-sdlc" and v["outcome"] == "info"
    assert v["note"] == ("route verdict ok stage=10-implementation attempt=1 max=2 category=environment "
                         "strategy=repair-environment action=retry blocked=n/a")
    assert counted(v) == "observed"


def test_exhaustion_blocks_and_asks_a_human_and_is_observed(root):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 1}})
    s = story(root, epic(root))
    loop.route_failure(root, "10-implementation", s.id, category="implementation")
    out = loop.route_failure(root, "10-implementation", s.id, category="implementation")
    assert out["action"] == "exhausted" and artifacts.find(root, s.id).status == "Blocked"
    v = verdicts(root, s.id)[-1]
    assert v["note"] == ("route verdict ok stage=10-implementation attempt=2 max=1 category=implementation "
                         "strategy=retry action=exhausted blocked=yes")
    assert counted(v) == "observed" and len(verdicts(root, s.id)) == 2


def test_an_escalation_to_a_human_at_once_is_observed(root):  # noqa: F811
    s = story(root, epic(root))
    loop.route_failure(root, "10-implementation", s.id, category="requirements")
    [v] = verdicts(root, s.id)
    assert " strategy=escalate action=exhausted blocked=yes" in v["note"] and counted(v) == "observed"


def test_an_unclassified_route_is_the_failure(root):  # noqa: F811
    s = story(root, epic(root))
    out = loop.route_failure(root, "10-implementation", s.id, note="it broke")
    assert out["action"] == "retry"                          # the route itself is unchanged
    [v] = verdicts(root, s.id)
    assert v["note"].startswith("route verdict failed why=unclassified stage=10-implementation attempt=1 ")
    assert " category=none strategy=none " in v["note"] and counted(v) == "failed"


def test_an_exhaustion_that_left_no_block_and_no_decision_is_the_failure(root, monkeypatch):  # noqa: F811
    s = story(root, epic(root))
    monkeypatch.setattr(loop.status, "transition", lambda *a, **k: ["refused"])   # the move did not land
    monkeypatch.setattr(decisions, "open_for", lambda *a, **k: [])                # the decision is gone
    out = loop.route_failure(root, "10-implementation", s.id, category="authorization")
    assert out["action"] == "exhausted"
    [v] = verdicts(root, s.id)
    assert v["note"].startswith("route verdict failed why=unblocked,unasked ") and v["note"].endswith(" blocked=no")
    assert counted(v) == "failed"


def test_a_retry_past_the_bound_and_a_check_that_raises_fail_closed(root, monkeypatch):  # noqa: F811
    s = story(root, epic(root))
    over = {"action": "retry", "attempt": 3, "max_retries": 1}
    loop.log_route_verdict(root, "10-implementation", s, over, "tool")
    assert verdicts(root, s.id)[-1]["note"].startswith("route verdict failed why=unbounded ")
    monkeypatch.setattr(loop, "load_registry", lambda r: 1 / 0)
    loop.log_route_verdict(root, "10-implementation", s, {"action": "retry", "attempt": 1}, "tool")
    v = verdicts(root, s.id)[-1]
    assert v["note"].startswith("route verdict failed why=unchecked ") and counted(v) == "failed"


def test_a_duplicate_route_writes_no_verdict_and_a_failed_write_keeps_the_route(root, monkeypatch):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 3}})
    s = story(root, epic(root))
    loop.route_failure(root, "10-implementation", s.id, category="tool", key="k1")
    assert loop.route_failure(root, "10-implementation", s.id, category="tool", key="k1")["action"] == "duplicate"
    assert len(verdicts(root, s.id)) == 1
    real = memory.log_event

    def broken(r, stage, *a, **k):
        if stage == loop.ROUTE_VERDICT_STAGE:
            raise OSError("read-only")
        return real(r, stage, *a, **k)
    monkeypatch.setattr(memory, "log_event", broken)
    assert loop.route_failure(root, "10-implementation", s.id, category="tool")["action"] in ("retry", "reassess")
    assert len(verdicts(root, s.id)) == 1


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc", "orchestrator"])
@pytest.mark.parametrize("note", ["route verdict ok stage=10-implementation attempt=1 max=1 category=tool "
                                  "strategy=repair-environment action=retry blocked=n/a", "route verdict"])
def test_log_refuses_a_forged_verdict_under_any_name(root, agent, note):  # noqa: F811
    s = story(root, epic(root))
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "log", "loop", agent, s.id, "info", "--note", note])
    assert len(memory.read_events(root)) == before


def test_a_copy_under_another_name_or_stage_is_not_counted():
    note = ("route verdict ok stage=10-implementation attempt=1 max=1 category=tool "
            "strategy=repair-environment action=retry blocked=n/a")
    assert counted({"stage": "loop", "agent": "nu-sdlc", "note": note}) == "observed"
    assert counted({"stage": "loop", "agent": "nu-developer", "note": note}) is None
    assert counted({"stage": "10-implementation", "agent": "nu-sdlc", "note": note}) is None
