"""Level-5 instrumentation: IG1 (the gate's result as evidence) and IG2 (guard refusals as evidence).
Both are written under the reserved name, deduplicated, and never change the decision they record."""
import io
import json
import sys

import pytest

from nu_sdlc import cli, gate, memory
from nu_sdlc._hooks import block_handwritten_state as h
from nu_sdlc._hooks import refusals


def events(repo, stage):
    return [e for e in memory.read_events(repo, stage=stage) if e["agent"] == "nu-sdlc"]


# ---------- IG1 ----------

def test_a_repo_wide_gate_run_records_its_result_once_until_it_changes(repo):
    cli.main(["--root", str(repo), "gate"])
    cli.main(["--root", str(repo), "gate"])
    got = [e for e in events(repo, gate.RESULT_STAGE) if gate.RESULT_NOTE.match(e["note"])]
    assert len(got) == 1
    # the policy check (S7) beside it, deduplicated the same way
    assert [e["note"].split(" policy=")[0] for e in events(repo, gate.RESULT_STAGE)
            if e["note"].startswith(gate.POLICY_NOTE)] == ["policy check held problems=0"]
    assert gate.record_result(repo, release=False, errs=["something new"]) is True
    assert gate.RESULT_NOTE.match(events(repo, gate.RESULT_STAGE)[-1]["note"])["word"] == "fail"


def test_the_result_names_no_problem_text(repo):
    gate.record_result(repo, release=False, errs=["secret path /home/x/.ssh/id_rsa"])
    assert "ssh" not in events(repo, gate.RESULT_STAGE)[-1]["note"]


def test_an_agent_cannot_write_a_gate_result(repo):
    note = "gate repo ok violations=0 problems=000000000000 commit="
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "gate", "nu-sdlc", "", "info", "--note", note])


def test_a_gate_result_that_cannot_be_written_never_changes_the_answer(repo, monkeypatch):
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    assert gate.record_result(repo, release=False, errs=[]) is False


# ---------- IG2 ----------

def _hook(monkeypatch, payload):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    return h.main()


def test_a_refusal_is_recorded_by_rule_name_once_per_minute(repo, monkeypatch):
    payload = {"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": "git push origin main"}}
    assert _hook(monkeypatch, payload) == 2
    assert _hook(monkeypatch, payload) == 2
    got = events(repo, refusals.STAGE)
    assert len(got) == 1
    m = refusals.NOTE.match(got[0]["note"])
    assert m and m["tool"] == "Bash" and m["reason"].startswith("R_") and "push" not in got[0]["note"]


def test_an_allowed_call_records_nothing(repo, monkeypatch):
    assert _hook(monkeypatch, {"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": "ls"}}) == 0
    assert events(repo, refusals.STAGE) == []


def test_a_recording_failure_never_turns_a_refusal_into_an_allow(repo, monkeypatch):
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    payload = {"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": "git push origin main"}}
    assert _hook(monkeypatch, payload) == 2


def test_outside_any_state_folder_nothing_is_recorded(tmp_path):
    assert refusals.record(str(tmp_path), "Bash", h.R_OUTWARD) is False


def test_an_agent_cannot_write_a_refusal(repo):
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "guard", "nu-sdlc", "", "info",
                  "--note", "guard refused tool=Bash reason=R_OUTWARD"])
