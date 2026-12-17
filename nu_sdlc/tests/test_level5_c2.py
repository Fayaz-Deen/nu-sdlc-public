"""C2 level-5 evidence: the first write after a torn last line records `resumed after crash` under the
reserved name, once per tear, linked so the chain stays valid; `chain=broken` when the ledger before the tear
did not hold; the append goes on if the record cannot be built; `nu-sdlc log` refuses the prefix."""

from __future__ import annotations

import json

import pytest

from nu_sdlc import cli, memory


def _ledger(root):
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def _log(root, note):
    return memory.log_event(root, "10-implementation", "nu-developer", "", "info", note=note)


def _crashes(root):
    return [e for e in memory.read_events(root) if e["stage"] == memory.CRASH_STAGE]


def test_a_torn_line_is_recorded_once_and_the_chain_holds(repo):
    _log(repo, "before")
    torn = b'{"agent": "nu-developer", "artifact_id": "", "note": "dyi'
    with _ledger(repo).open("ab") as f:
        f.write(torn)
    n = len(_ledger(repo).read_bytes().split(b"\n"))           # the torn line's number
    _log(repo, "after the crash")
    _log(repo, "and again")
    crashes = _crashes(repo)
    assert [(e["agent"], e["outcome"], e["note"]) for e in crashes] == [
        ("nu-sdlc", "info", f"resumed after crash chain=ok torn=partial line={n} bytes={len(torn)}")]
    notes = [e["note"] for e in memory.read_events(repo)]
    assert notes[-3:] == [crashes[0]["note"], "after the crash", "and again"]   # the record comes first
    r = memory.chain_report(repo)
    assert r["problems"] == [] and r["partial"] == [n]


def test_no_tear_writes_no_crash_record(repo):
    for i in range(3):
        _log(repo, f"e{i}")
    assert _crashes(repo) == []


def test_a_whole_event_that_lost_only_its_newline_is_torn_event(repo):
    _log(repo, "one")
    p = _ledger(repo)
    p.write_bytes(p.read_bytes().rstrip(b"\n"))
    _log(repo, "two")
    (c,) = _crashes(repo)
    assert " torn=event " in c["note"] and c["note"].startswith("resumed after crash chain=ok ")
    assert memory.chain_problems(repo) == []
    assert [e["note"] for e in memory.read_events(repo) if e["agent"] == "nu-developer"] == ["one", "two"]


def test_a_ledger_broken_before_the_tear_is_a_failure(repo):
    for i in range(3):
        _log(repo, f"event {i}")
    p = _ledger(repo)
    lines = p.read_bytes().split(b"\n")
    k = next(i for i, ln in enumerate(lines) if b"event 1" in ln)
    lines[k] = lines[k].replace(b"event 1", b"event X")         # an edit before the crash
    p.write_bytes(b"\n".join(lines).rstrip(b"\n") + b'\n{"agent": "w", "no')
    _log(repo, "after")
    (c,) = _crashes(repo)
    assert c["note"].startswith("resumed after crash chain=broken torn=partial ")


def test_the_append_goes_on_when_the_record_cannot_be_built(repo, monkeypatch):
    _log(repo, "before")
    with _ledger(repo).open("ab") as f:
        f.write(b'{"ts": "2026')
    monkeypatch.setattr(memory, "_crash_note", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    _log(repo, "after")
    assert _crashes(repo) == [] and memory.read_events(repo)[-1]["note"] == "after"
    assert memory.chain_problems(repo) == []


def test_a_sealed_write_after_a_tear_seals_the_bytes_that_precede_it(repo):
    import hashlib
    _log(repo, "before")
    with _ledger(repo).open("ab") as f:
        f.write(b'{"ts": "2026')
    seen = {}
    ev = memory.log_event(repo, "human", "nu-developer", "", "info",
                          seal=lambda ts, h: seen.setdefault("h", f"sealed {h}"))
    data = _ledger(repo).read_bytes()
    before = data[: data.rindex(json.dumps(ev).encode())]
    assert seen["h"] == f"sealed {hashlib.sha256(before).hexdigest()}" and b"resumed after crash" in before


@pytest.mark.parametrize("agent", ["nu-developer", "anyone"])
def test_log_refuses_a_forged_crash_record(repo, agent):
    for note in ("resumed after crash chain=ok torn=partial line=2 bytes=9", "resumed after crash"):
        with pytest.raises(SystemExit, match="resumed crash"):
            cli.main(["--root", str(repo), "log", "ledger", agent, "", "info", "--note", note])
    assert _crashes(repo) == []
    assert memory.CRASH_NOTE in cli.cli_evidence_prefixes()
