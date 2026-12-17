"""Level-5 instrumentation for U1: every `init` and `adopt` run writes one `register verdict ok|failed` under
the reserved name, read again from what the run left on disk (init: the state folders and a config.json with
its own ledger_id; adopt: a baseline.json naming stack, test command, docs, CI and git). A run that raises
writes `failed` with the reason and the step where it stopped, wherever the repo can still take a write.
`nu-sdlc log` refuses a copy under any name, and a copy under another name is not counted."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from nu_sdlc import adopt, cli, memory

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["U1"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


def verdicts(root):
    return [e for e in memory.read_events(root, stage=adopt.REGISTER_VERDICT_STAGE)
            if e["note"].startswith(adopt.REGISTER_VERDICT_NOTE)]


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "app"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    (r / "pyproject.toml").write_text("[project]\nname='app'\n")
    (r / "README.md").write_text("# app\n")
    return r


def _init(r):
    return cli.main(["--root", str(r), "init", "--product", "app", "--no-install", "--no-hooks"])


def test_u1_is_measurable_and_still_only_proposed():
    assert CONTRACT["measurable"] is True and CONTRACT["status"] == "proposed"
    assert (CONTRACT["declared"], CONTRACT["window_start"]) == ("2026-12-11", "2027-01-01")
    assert CONTRACT["opportunity"] == {"stage": "register", "agent": "nu-sdlc", "note_prefix": "register verdict "}


def test_an_init_and_an_adopt_that_hold_are_each_observed(repo):
    assert _init(repo) == 0
    [v] = verdicts(repo)
    assert v["agent"] == "nu-sdlc" and v["outcome"] == "info" and v["note"] == "register verdict ok cmd=init step=install"
    assert counted(v) == "observed"
    adopt.adopt(repo)
    [_, a] = verdicts(repo)
    assert a["note"] == "register verdict ok cmd=adopt stack=1 tests=yes docs=1 ci=0 git=yes step=adopt"
    assert counted(a) == "observed"


def test_an_init_that_raises_after_the_config_is_written_is_a_failure(repo, monkeypatch):
    def boom(root):
        raise OSError("disk full")
    monkeypatch.setattr(cli.index, "write", boom)
    with pytest.raises(OSError):
        _init(repo)
    [v] = verdicts(repo)
    assert v["note"] == "register verdict failed cmd=init why=raised step=profile"
    assert counted(v) == "failed"


def test_an_adopt_that_leaves_no_baseline_is_a_failure(repo, monkeypatch):
    assert _init(repo) == 0
    def boom(root):
        raise RuntimeError("unreadable tree")
    monkeypatch.setattr(adopt, "inventory", boom)
    with pytest.raises(RuntimeError):
        adopt.adopt(repo)
    v = verdicts(repo)[-1]
    assert v["note"] == "register verdict failed cmd=adopt why=raised,no-baseline step=adopt"
    assert counted(v) == "failed"


def test_a_baseline_missing_what_u1_promises_is_a_failure_even_when_adopt_returned(repo, monkeypatch):
    assert _init(repo) == 0
    real = adopt.inventory
    monkeypatch.setattr(adopt, "inventory", lambda root: {k: v for k, v in real(root).items() if k != "ci_present"})
    adopt.adopt(repo)
    v = verdicts(repo)[-1]
    assert v["note"] == "register verdict failed cmd=adopt why=incomplete-baseline step=adopt"
    assert counted(v) == "failed"


def test_a_check_that_raises_reads_as_failed_and_never_changes_the_run(repo, monkeypatch):
    assert _init(repo) == 0
    def boom(root):
        raise ValueError("cannot read")
    monkeypatch.setattr(adopt, "adopt_problems", boom)
    assert adopt.adopt(repo)["first_time"] is True                     # the run stands
    v = verdicts(repo)[-1]
    assert v["note"] == "register verdict failed cmd=adopt why=unchecked step=adopt" and counted(v) == "failed"


def test_a_lost_write_never_changes_the_run(repo, monkeypatch):
    def lost(*a, **k):
        raise OSError("read-only ledger")
    monkeypatch.setattr(memory, "log_event", lost)
    with pytest.raises(OSError):                  # the baseline write in init itself goes through log_event
        _init(repo)
    monkeypatch.undo()
    assert verdicts(repo) == []
    monkeypatch.setattr(adopt.memory, "log_refusal", lambda *a, **k: False)
    assert _init(repo) == 0 and verdicts(repo) == []                    # unrecorded, and init still succeeds


def test_a_failure_before_any_ledger_exists_cannot_be_recorded(tmp_path):
    """Fail-closed: adopt before init refuses, and with no config.json there is no ledger to write to."""
    with pytest.raises(SystemExit, match="init"):
        adopt.adopt(tmp_path)
    assert not (tmp_path / "nu-sdlc").exists()


def test_identical_verdicts_inside_a_minute_are_written_once(repo):
    assert _init(repo) == 0 and _init(repo) == 0
    assert [v["note"] for v in verdicts(repo)] == ["register verdict ok cmd=init step=install"]


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-x", "human"])
def test_log_refuses_a_verdict_under_any_name(repo, agent):
    assert _init(repo) == 0
    for note in ("register verdict ok cmd=adopt stack=1 tests=yes docs=1 ci=1 git=yes step=adopt",
                 "register verdict failed cmd=init why=raised step=state", "register verdict"):
        with pytest.raises(SystemExit, match="register verdict"):
            cli.main(["--root", str(repo), "log", "register", agent, "", "info", "--note", note])
    assert len(verdicts(repo)) == 1


def test_a_copy_under_another_name_is_not_counted():
    note = "register verdict ok cmd=init step=install"
    assert counted({"stage": "register", "agent": "nu-developer", "note": note}) is None
    assert counted({"stage": "00-adopt", "agent": "nu-sdlc", "note": note}) is None
    assert counted({"stage": "register", "agent": "nu-sdlc", "note": "adopt: baseline written"}) is None
    assert counted({"stage": "register", "agent": "nu-sdlc", "note": note}) == "observed"
