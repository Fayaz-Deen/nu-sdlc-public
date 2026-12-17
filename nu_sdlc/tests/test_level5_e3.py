"""Level-5 contract E3 (merge lease held|overlap): each merge lease taken writes `merge lease held` under the
reserved name, then is held to the ledger's own merge lease records; a lease taken while another holder's
recorded lease is live (no release, expiry not passed) writes `merge lease overlap`, the failure. A check
that raises is an overlap too (`holder=unchecked`). `nu-sdlc log` refuses a copy under any name."""
import importlib.util
import json
import time
from pathlib import Path

import pytest

from nu_sdlc import claims, cli, memory

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["E3"]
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
    return tmp_path


def lease_notes(root):
    return [e["note"] for e in memory.read_events(root, stage="loop") if e["note"].startswith("merge lease")]


def tally(root):
    return [c for e in memory.read_events(root) if (c := counted(e))]


def test_e3_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"


def test_serial_merges_are_one_observed_lease_each_and_a_renewal_or_release_is_not_counted(root):
    lease = claims.merge_lock_acquire(root, "nu-integrator-US-0001")
    claims.merge_lock_acquire(root, "nu-integrator-US-0001")                  # renewal: nothing new
    assert claims.merge_lock_release(root, "nu-integrator-US-0001") is True
    assert claims.merge_lock_acquire(root, "w2")["by"] == "w2"
    assert lease_notes(root) == [f"merge lease held by=nu-integrator-US-0001 until={lease['expires']}",
                                 "merge lease released by=nu-integrator-US-0001",
                                 f"merge lease held by=w2 until={claims._read(claims._merge_path(root))['expires']}"]
    assert all(e["agent"] == memory.RESERVED_AGENT for e in memory.read_events(root, stage="loop"))
    assert tally(root) == ["observed", "observed"]


def test_the_in_process_lock_records_its_lease_and_its_release(root):
    with claims.merge_lock(root, "w1"):
        pass
    with claims.merge_lock(root, "w2", wait_sec=0.2):
        pass
    assert [n.split(" until=")[0] for n in lease_notes(root)] == [
        "merge lease held by=w1", "merge lease released by=w1", "merge lease held by=w2", "merge lease released by=w2"]
    assert tally(root) == ["observed", "observed"]


def test_an_expired_lease_in_the_ledger_is_no_overlap(root):
    claims.merge_lock_acquire(root, "w1", now=time.time() - claims.MERGE_LOCK_TTL_MINUTES * 60 - 5)
    claims.merge_lock_acquire(root, "w2")
    assert tally(root) == ["observed", "observed"]


def test_a_lease_taken_while_another_is_live_in_the_ledger_is_a_failure(root):
    first = claims.merge_lock_acquire(root, "w1")
    claims._merge_path(root).unlink()                    # the file no longer serialises: w1's merge still runs
    claims.merge_lock_acquire(root, "w2")
    assert lease_notes(root)[-1] == f"merge lease overlap by=w2 holder=w1 until={first['expires']}"
    assert tally(root) == ["observed", "observed", "failed"]


def test_a_check_that_raises_reads_as_an_overlap_and_the_lease_stands(root, monkeypatch):
    def boom(*a, **k):
        raise OSError("unreadable")
    monkeypatch.setattr(memory, "read_events", boom)
    assert claims.merge_lock_acquire(root, "w1")["by"] == "w1"
    monkeypatch.undo()
    assert lease_notes(root)[-1] == "merge lease overlap by=w1 holder=unchecked until=-"
    assert tally(root) == ["observed", "failed"]


def test_a_failed_write_never_changes_the_lease(root, monkeypatch):
    def boom(*a, **k):
        raise OSError("read-only ledger")
    monkeypatch.setattr(memory, "log_event", boom)
    assert claims.merge_lock_acquire(root, "w1")["by"] == "w1"
    assert claims.merge_lock_release(root, "w1") is True
    monkeypatch.undo()
    assert lease_notes(root) == []


def test_a_copy_under_another_name_does_not_count():
    for agent in ("nu-integrator", "nu-sdlc-x", "human"):
        for note in ("merge lease held by=w1 until=2099-01-01T00:00:00Z",
                     "merge lease overlap by=w2 holder=w1 until=2099-01-01T00:00:00Z"):
            assert counted({"stage": "loop", "agent": agent, "artifact_id": "", "note": note}) is None
    assert counted({"stage": "loop", "agent": "nu-sdlc", "artifact_id": "",
                    "note": "merge lease released by=w1"}) is None


@pytest.mark.parametrize("agent", ["nu-integrator", "nu-developer", "anyone", "NU-SDLC"])
@pytest.mark.parametrize("note", ["merge lease held by=w1 until=2099-01-01T00:00:00Z",
                                  "merge lease overlap by=w2 holder=w1 until=-", "merge lease released by=w1",
                                  "merge lease heldx"])
def test_log_refuses_a_forged_merge_lease_record_under_any_name(root, agent, note):
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "log", "loop", agent, "", "info", "--note", note])
    assert len(memory.read_events(root)) == before


def test_logs_refusal_names_the_merge_lease_record(root):
    with pytest.raises(SystemExit, match="a merge lease record"):
        cli.main(["--root", str(root), "log", "loop", "nu-integrator", "", "info", "--note",
                  "merge lease held by=w1 until=2099-01-01T00:00:00Z"])
