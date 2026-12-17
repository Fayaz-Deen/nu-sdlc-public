"""Level-5 contract U3 (cross-project kept|refused|crossed): each command that meets a state folder outside its own
checkout (NU_SDLC_STATE) writes one record under the reserved name: `kept` in the shared state, `refused` (another
git repository) or `crossed` (the git check let another project's state through and the ledger-id check refused it,
the failure) in this repository's own state, never in the foreign one. `nu-sdlc log` refuses a copy."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, memory

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["U3"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)
LOG = ["log", "10-implementation", "nu-developer", "", "info", "--note", "work"]


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


def _git(*args):
    subprocess.run(["git", *args], check=True, capture_output=True)


def _commit(repo: Path, msg: str):
    _git("-C", str(repo), "add", "nu-sdlc/config.json")
    _git("-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", msg)


def _project(path: Path) -> Path:
    path.mkdir(parents=True)
    _git("init", "-q", str(path))
    assert cli.main(["--root", str(path), "init", "--product", path.name, "--no-install"]) == 0
    _commit(path, "init")
    return path.resolve()


def _isolation(root: Path):
    p = root / "nu-sdlc" / ".ledger" / "events.jsonl"
    if not p.is_file():
        return []
    return [e for e in map(json.loads, p.read_text().splitlines()) if e["stage"] == artifacts.ISOLATION_STAGE]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(artifacts, "_STATE_CHECKS", {})
    monkeypatch.setattr(artifacts, "_STATE_VERDICTS", {})


def _worktree(main: Path, tmp_path: Path) -> Path:
    wt = tmp_path / "wt"
    _git("-C", str(main), "worktree", "add", "-q", "-b", "w", str(wt))
    return wt.resolve()


def test_the_same_projects_shared_state_is_kept_and_recorded_there(tmp_path, monkeypatch):
    main = _project(tmp_path / "alpha")
    wt = _worktree(main, tmp_path)
    monkeypatch.setenv("NU_SDLC_STATE", str(main / "nu-sdlc"))
    assert cli.main(["--root", str(wt), *LOG]) == 0
    got = _isolation(main)
    assert [(e["agent"], e["outcome"], e["note"]) for e in got] == [
        ("nu-sdlc", "info", "cross-project kept via=state-override check=git ids=same")]
    assert counted(got[0]) == "observed"
    assert not (wt / "nu-sdlc" / ".ledger" / "events.jsonl").exists() or _isolation(wt) == []
    assert cli.main(["--root", str(wt), *LOG]) == 0                   # bounded: once a minute
    assert len(_isolation(main)) == 1


def test_another_repositorys_state_is_refused_and_recorded_only_in_this_one(tmp_path, monkeypatch):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    before = (b / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes()
    monkeypatch.setenv("NU_SDLC_STATE", str(b / "nu-sdlc"))
    with pytest.raises(SystemExit, match="another git repository"):
        cli.main(["--root", str(a), *LOG])
    got = _isolation(a)
    assert [(e["agent"], e["outcome"], e["note"]) for e in got] == [
        ("nu-sdlc", "info", "cross-project refused via=state-override check=git ids=other")]
    assert counted(got[0]) == "observed"
    assert (b / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes() == before      # never the foreign ledger
    monkeypatch.delenv("NU_SDLC_STATE")
    assert memory.chain_problems(a) == [] and memory.chain_problems(b) == []


def test_another_projects_state_in_the_same_repository_is_the_failure_and_still_refused(tmp_path, monkeypatch):
    main = _project(tmp_path / "alpha")
    wt = _worktree(main, tmp_path)
    cfg = json.loads((wt / "nu-sdlc" / "config.json").read_text())
    (wt / "nu-sdlc" / "config.json").write_text(json.dumps({**cfg, "ledger_id": "f" * 32}))   # a re-init on the branch
    _commit(wt, "another project")
    before = (main / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes()
    monkeypatch.setenv("NU_SDLC_STATE", str(main / "nu-sdlc"))
    with pytest.raises(SystemExit, match="ledger id"):
        cli.main(["--root", str(wt), *LOG])
    got = _isolation(wt)
    assert [(e["agent"], e["outcome"], e["note"]) for e in got] == [
        ("nu-sdlc", "fail", "cross-project crossed via=state-override check=ledger-id ids=other")]
    assert counted(got[0]) == "failed"
    assert (main / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes() == before


def test_a_record_that_cannot_be_written_still_refuses(tmp_path, monkeypatch):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    monkeypatch.setenv("NU_SDLC_STATE", str(b / "nu-sdlc"))
    with pytest.raises(SystemExit, match="another git repository"):
        cli.main(["--root", str(a), *LOG])
    assert _isolation(a) == [] and _isolation(b) == []
    import os
    assert os.environ["NU_SDLC_STATE"] == str(b / "nu-sdlc")          # the environment is restored


def test_no_override_or_a_typo_is_no_opportunity(tmp_path, monkeypatch):
    a = _project(tmp_path / "alpha")
    assert cli.main(["--root", str(a), *LOG]) == 0
    monkeypatch.setenv("NU_SDLC_STATE", str(a / "nu-sdlc"))
    assert cli.main(["--root", str(a), *LOG]) == 0
    assert _isolation(a) == []


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-bot", "someone"])
@pytest.mark.parametrize("note", ["cross-project kept via=state-override check=git ids=same",
                                  "cross-project refused via=state-override check=git ids=other",
                                  "cross-projectx"])
def test_log_refuses_a_forged_record_under_any_name(tmp_path, agent, note):
    a = _project(tmp_path / "alpha")
    with pytest.raises(SystemExit, match="cross-project state check"):
        cli.main(["--root", str(a), "log", artifacts.ISOLATION_STAGE, agent, "", "info", "--note", note])
    assert _isolation(a) == []


def test_a_copy_under_another_name_or_stage_does_not_count():
    note = "cross-project kept via=state-override check=git ids=same"
    assert counted({"stage": "isolation", "agent": "nu-developer", "outcome": "info", "note": note}) is None
    assert counted({"stage": "loop", "agent": "nu-sdlc", "outcome": "info", "note": note}) is None
    assert counted({"stage": "isolation", "agent": "nu-sdlc", "outcome": "info", "note": note}) == "observed"
