"""Level-5 contract R2 (docs/audit-100-readiness/level5-contracts.proposed.json): every `ok` of 02-brd,
03-prd or 04-frd advances one requirement document, and `nu-sdlc log` writes one verdict on it under the
reserved name before the `ok`: `trace ok` when the document exists, has its contract's sections and the
stage it traces to has an `ok` on the same epic, `trace broken reason=...` when it advanced anyway (only
with `stage_contracts` off). A refused `ok` leaves a bounded `trace refused` (not an opportunity). `log`
refuses every form under any name, and a copy under another name is never counted."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import memory, stages
from test_stage_contracts import BRD, PRD, epic, interviewed, log

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("evidence_snapshot_r2", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
R2 = json.loads((ROOT / "docs" / "audit-100-readiness" / "level5-contracts.proposed.json").read_text())["contracts"]["R2"]
FRD = "# FRD\n\n## Behavior\nFR-1\n\n## Edge cases\ne\n"


def docs(root):
    (root / "docs").mkdir(exist_ok=True)
    for name, text in (("brd", BRD), ("prd", PRD), ("frd", FRD)):
        (root / "docs" / f"{name}.md").write_text(text)


def trace_events(root):
    return [e for e in memory.read_events(root) if e["note"].startswith("trace ")]


def verdict(e):
    """(opportunity, observed, failed) of one event under R2's selectors."""
    return tuple(es._matches(R2[k], e) for k in ("opportunity", "observation", "failure"))


def contracts_off(root):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), "stage_contracts": False}))


def test_each_document_that_advances_with_its_trace_gets_one_ok_verdict_before_its_ok(repo):
    docs(repo)
    ep = interviewed(repo)
    for stage in stages.TRACE_STAGES:
        assert log(repo, stage, "nu-prd-creator", ep, "ok", "--note", f"doc=docs/{stage[3:]}.md") == 0
    evs = [e for e in memory.read_events(repo, artifact_id=ep) if e["stage"] in stages.TRACE_STAGES]
    assert [(e["stage"], e["agent"], e["outcome"], e["note"]) for e in evs] == [
        x for stage, prior in (("02-brd", "01-clarify"), ("03-prd", "02-brd"), ("04-frd", "03-prd")) for x in (
            (stage, "nu-sdlc", "info", f"trace ok stage={stage} doc=docs/{stage[3:]}.md traces_to={prior} "
                                       "reason=- contracts=on"),
            (stage, "nu-prd-creator", "ok", f"doc=docs/{stage[3:]}.md"))]
    assert [verdict(e) for e in trace_events(repo)] == [(True, True, False)] * 3


def test_a_document_that_advances_with_a_broken_trace_is_a_failure(repo):
    """With the checks off, a PRD advances with no BRD on record and an FRD names no document: each `ok` is
    logged, and each is an R2 failure."""
    docs(repo)
    contracts_off(repo)
    ep = epic(repo)
    assert log(repo, "03-prd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/prd.md") == 0
    assert log(repo, "04-frd", "nu-prd-creator", ep, "ok", "--note", "done") == 0
    assert log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/gone.md") == 0
    (repo / "docs" / "thin.md").write_text("# BRD\n\n## Problem\np\n")
    assert log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/thin.md") == 0
    evs = trace_events(repo)
    assert [e["note"] for e in evs] == [
        "trace broken stage=03-prd doc=docs/prd.md traces_to=02-brd reason=no-prior contracts=off",
        "trace broken stage=04-frd doc=- traces_to=03-prd reason=no-doc contracts=off",
        "trace broken stage=02-brd doc=docs/gone.md traces_to=01-clarify reason=missing contracts=off",
        "trace broken stage=02-brd doc=docs/thin.md traces_to=01-clarify reason=sections contracts=off"]
    assert {e["agent"] for e in evs} == {"nu-sdlc"}
    assert [verdict(e) for e in evs] == [(True, True, True)] * 4


def test_a_refused_ok_leaves_a_bounded_refusal_that_is_no_opportunity(repo):
    docs(repo)
    ep = epic(repo)
    for _ in range(3):                                            # a retry loop: one record a minute
        with pytest.raises(SystemExit, match="traces to 02-brd"):
            log(repo, "03-prd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/prd.md")
    [e] = trace_events(repo)
    assert (e["stage"], e["agent"], e["note"]) == (
        "03-prd", "nu-sdlc", "trace refused stage=03-prd doc=docs/prd.md traces_to=02-brd reason=no-prior contracts=on")
    assert verdict(e) == (False, False, False)
    assert [x for x in memory.read_events(repo, artifact_id=ep) if x["outcome"] == "ok"] == []


def test_fail_closed_an_ok_whose_verdict_cannot_be_written_is_not_logged(repo, monkeypatch):
    docs(repo)
    ep = interviewed(repo)
    real = memory.log_event

    def broken(root, stage, agent, aid, outcome, note=""):
        if note.startswith("trace "):
            raise OSError("ledger is read-only")
        return real(root, stage, agent, aid, outcome, note=note)

    monkeypatch.setattr(memory, "log_event", broken)
    with pytest.raises(OSError):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/brd.md")
    assert memory.read_events(repo, stage="02-brd") == []         # no advance without its verdict


def test_other_stages_and_outcomes_write_no_verdict(repo):
    docs(repo)
    ep = interviewed(repo)
    assert log(repo, "02-brd", "nu-prd-creator", ep, "started") == 0
    assert log(repo, "05-architecture", "nu-tech-lead", ep, "started") == 0
    assert trace_events(repo) == []


@pytest.mark.parametrize("agent", ["nu-prd-creator", "nu-sdlc-bot", "x"])
@pytest.mark.parametrize("note", ["trace ok stage=02-brd doc=docs/brd.md traces_to=01-clarify reason=- contracts=on",
                                  "trace broken stage=03-prd doc=- traces_to=02-brd reason=no-doc contracts=off",
                                  "trace refused stage=03-prd", "trace okay", "trace brokenly"])
def test_log_refuses_a_forged_verdict_under_any_name(repo, agent, note):
    with pytest.raises(SystemExit, match="trace verdict"):
        log(repo, "02-brd", agent, "EP-0001", "info", "--note", note)
    assert trace_events(repo) == []


def test_a_copy_under_another_name_does_not_count(repo):
    docs(repo)
    ep = interviewed(repo)
    assert log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/brd.md") == 0
    [real] = trace_events(repo)
    copy = {**real, "agent": "nu-prd-creator"}
    broken = {**real, "agent": "nu-prd-creator", "note": real["note"].replace("trace ok", "trace broken")}
    assert verdict(real) == (True, True, False)
    for other in (copy, broken, {**real, "stage": "05-architecture"}):     # not an opportunity: never counted
        assert not es._matches(R2["opportunity"], other)
    counts = es._classify({**R2, "window_start": "2000-01-01"}, [("a", real), ("b", copy), ("c", broken)], "2999-12-31")
    assert counts["counts"] == {"opportunities": 1, "observed": 1, "failed": 0, "excluded": 0}
