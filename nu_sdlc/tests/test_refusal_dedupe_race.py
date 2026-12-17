"""Two processes refusing the same thing at once write one record, not two: the "written recently" check
runs under the ledger lock with the append (memory.recent_record, log_event(skip=))."""

import multiprocessing as mp
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nu_sdlc import cli, memory  # noqa: E402
from nu_sdlc._hooks import refusals  # noqa: E402

WORKERS = 8


def _cli_refusal(root, barrier):
    barrier.wait()
    memory.log_refusal(Path(root), "claims", "", "claim refused reason=fenced by=w2 holder=w1")


def _guard_refusal(root, barrier):
    barrier.wait()
    refusals.record(root, "Bash", "R_CLI_OWNED: the CLI owns this")


def _race(root, target):
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(WORKERS)
    procs = [ctx.Process(target=target, args=(str(root), barrier)) for _ in range(WORKERS)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(30)
        assert p.exitcode == 0


def _repo(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init"]) == 0
    return tmp_path


def test_concurrent_cli_refusals_write_one_record(tmp_path):
    root = _repo(tmp_path)
    _race(root, _cli_refusal)
    notes = [e["note"] for e in memory.read_events(root, stage="claims") if e["agent"] == "nu-sdlc"]
    assert notes == ["claim refused reason=fenced by=w2 holder=w1"]
    assert memory.chain_problems(root) == []


def test_concurrent_guard_refusals_write_one_record(tmp_path):
    root = _repo(tmp_path)
    _race(root, _guard_refusal)
    notes = [e["note"] for e in memory.read_events(root, stage=refusals.STAGE)]
    assert len(notes) == 1 and notes[0].startswith("guard refused tool=Bash reason=")


def test_a_record_older_than_the_bound_is_written_again(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    assert memory.log_refusal(root, "claims", "", "claim refused reason=x") is True
    assert memory.log_refusal(root, "claims", "", "claim refused reason=x") is False      # within the bound
    real = memory.time.time
    monkeypatch.setattr(memory.time, "time", lambda: real() + memory.REFUSAL_DEDUPE_SEC + 1)
    assert memory.log_refusal(root, "claims", "", "claim refused reason=x") is True


def test_an_unreadable_time_on_a_matching_record_does_not_block_writing(tmp_path):
    hit = memory.recent_record("claims", lambda n: n == "x", 60)
    assert hit(b'{"stage": "claims", "agent": "nu-sdlc", "note": "x", "ts": "not a time"}\n') is False
    assert hit(b'not json\n') is False
