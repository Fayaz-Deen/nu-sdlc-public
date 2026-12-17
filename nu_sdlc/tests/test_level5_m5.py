"""Level-5 contract M5 (docs/audit-100-readiness/level5-contracts.proposed.json): each provider usage record
`usage record-run` writes is checked against the supervisor's session log it came from, read again, and
judged under the reserved name: `provider usage verified|unverified`. A run with no provider record is M1's
(`run usage unrecorded`), never M5's. `nu-sdlc log` refuses the prefix under any name, and a copy under
another name is never counted."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_usage import RUN_LOG, root, story, sup_log  # noqa: E402,F401

from nu_sdlc import cli, memory, usage  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_m5", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
M5 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["M5"]
EMPTY_LOG = '{"type": "result", "is_error": false, "modelUsage": {"model-a": {}}}\n'


def verdict(e):
    """(opportunity, observed, failed) of one event under M5's selectors."""
    return tuple(es._matches(M5[k], e) for k in ("opportunity", "observation", "failure"))


def m5_events(root):
    return [e for e in memory.read_events(root, stage="usage") if verdict(e)[0]]


def run(root, text, name="run-1.jsonl"):
    s = story(root)
    log = sup_log(root, name)
    log.write_text(text)
    return s, log, usage.record_run(root, log, s.id, "nu-backend-engineer")


def test_a_record_that_holds_the_logs_numbers_is_verified_once(root):
    s, _, out = run(root, RUN_LOG)
    assert out["recorded"] is True
    rec, m1, m5 = memory.read_events(root, stage="usage")
    assert rec["note"].startswith("usage model=model-a ") and m1["note"].startswith("run usage recorded ")
    assert (m5["agent"], m5["artifact_id"], m5["outcome"], m5["note"]) == (
        "nu-sdlc", s.id, "info", "provider usage verified log=run-1.jsonl agent=nu-backend-engineer")
    assert [verdict(e) for e in (rec, m1, m5)] == [(False, False, False), (False, False, False), (True, True, False)]
    assert usage.summary(root)["by_source"] == {"provider": {"runs": 1, "usd": 0.42}}   # the record, counted once


def test_a_subscription_run_with_tokens_and_no_cost_is_verified(root):
    run(root, RUN_LOG.replace('"total_cost_usd": 0.42, ', ""))
    [e] = m5_events(root)
    assert verdict(e) == (True, True, False)


def test_a_result_line_with_no_tokens_and_no_cost_is_a_failure(root):
    run(root, EMPTY_LOG)
    [e] = m5_events(root)
    assert e["note"] == "provider usage unverified log=run-1.jsonl agent=nu-backend-engineer why=empty"
    assert verdict(e) == (True, True, True)


def test_a_log_that_changed_after_it_was_read_is_a_mismatch(root, monkeypatch):
    real = usage.record

    def record_then_rewrite(*a, **kw):          # the log is rewritten between record-run's read and the check
        e = real(*a, **kw)
        sup_log(root, "run-1.jsonl").write_text(RUN_LOG.replace("0.42", "4.2"))
        return e
    monkeypatch.setattr(usage, "record", record_then_rewrite)
    run(root, RUN_LOG)
    [e] = m5_events(root)
    assert e["note"].endswith(" why=mismatch") and verdict(e) == (True, True, True)


@pytest.mark.parametrize("case", ["log-gone", "check-raised"])
def test_a_check_that_cannot_run_fails_closed(root, monkeypatch, case):
    real = usage.record

    def record_then_break(*a, **kw):
        e = real(*a, **kw)
        if case == "log-gone":
            sup_log(root, "run-1.jsonl").unlink()
        else:
            monkeypatch.setattr(usage, "result_of", lambda text: (_ for _ in ()).throw(RuntimeError("boom")))
        return e
    monkeypatch.setattr(usage, "record", record_then_break)
    _, _, out = run(root, RUN_LOG)
    assert out["recorded"] is True                                  # the answer is unchanged
    [e] = m5_events(root)
    assert e["note"].endswith(" why=unchecked") and verdict(e) == (True, True, True)


def test_a_run_with_no_provider_record_is_not_an_m5_opportunity(root):
    _, _, out = run(root, '{"type": "system"}\n')
    assert out["recorded"] is False
    assert m5_events(root) == []                                    # M1's `unrecorded` alone, not counted twice


def test_a_failed_verdict_write_never_changes_the_answer(root, monkeypatch):
    real = memory.log_event

    def no_m5(r, stage, agent, art, outcome, note="", **kw):
        if note.startswith(usage.PROVIDER_NOTE):
            raise OSError("disk full")
        return real(r, stage, agent, art, outcome, note=note, **kw)
    monkeypatch.setattr(memory, "log_event", no_m5)
    _, _, out = run(root, RUN_LOG)
    assert out["recorded"] is True and m5_events(root) == []


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc", "nu-sdlc-supervisor"])
@pytest.mark.parametrize("stage", ["usage", "loop", "11-verification"])
@pytest.mark.parametrize("note", ["provider usage verified log=run-1.jsonl agent=x",
                                  "provider usage unverified log=run-1.jsonl agent=x why=empty", "provider usagex"])
def test_log_refuses_a_forged_verdict_under_any_name(root, agent, stage, note):
    s = story(root)
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "log", stage, agent, s.id, "info", "--note", note])
    assert len(memory.read_events(root)) == before


def test_a_copy_under_another_name_does_not_count(root):
    s = story(root)
    e = memory.log_event(root, "usage", "nu-developer", s.id, "info",
                         note="provider usage verified log=run-1.jsonl agent=nu-developer")
    assert verdict(e)[0] is False                                   # not an opportunity: never counted
    assert verdict({**e, "agent": "nu-sdlc"}) == (True, True, False)
