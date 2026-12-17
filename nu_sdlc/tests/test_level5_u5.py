"""Level-5 contract U5 (registry add|remove|replaced): each project-registry decision writes one record under the
reserved name into the ledger of the repository it is about, never another project's: `add` (ok after the ledger-id
check, or refused with a reason), `remove` of a project still at its path, and every `list`/`remove` that meets a
replaced path (shown=no; shown=yes, the failure, is a replaced path's row carrying the state of the repository now
there under the old name). `nu-sdlc log` refuses a copy under any name."""
import importlib.util
import json
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, memory, projects

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["U5"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def counted(event):
    if not es._matches(CONTRACT["opportunity"], event):
        return None
    if es._matches(CONTRACT["failure"], event) or not es._matches(CONTRACT["observation"], event):
        return "failed"
    return "observed"


@pytest.fixture(autouse=True)
def registry(tmp_path, monkeypatch):
    p = tmp_path / "registry" / "projects.json"
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(p))
    return p


def make(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--product", name, "--no-install"]) == 0
    return root.resolve()


def _ledger(root: Path) -> bytes:
    p = root / "nu-sdlc" / ".ledger" / "events.jsonl"
    return p.read_bytes() if p.is_file() else b""


def _registry(root: Path):
    return [(e["agent"], e["outcome"], e["note"]) for e in map(json.loads, _ledger(root).decode().splitlines())
            if e["stage"] == projects.STAGE]


def _replace(root: Path):
    """Another project now sits at the path: its config carries another ledger id."""
    cfg = root / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "ledger_id": "f" * 32}))


def test_add_and_remove_are_recorded_in_the_projects_own_ledger(tmp_path):
    a, b = make(tmp_path, "shop-api"), make(tmp_path, "mobile")
    b_before = _ledger(b)
    assert cli.main(["--root", str(a), "projects", "add"]) == 0
    assert cli.main(["--root", str(a), "projects", "add"]) == 0              # re-registering the same project
    assert _registry(a) == [("nu-sdlc", "info", "registry add ok name=shop-api check=ledger-id ids=new"),
                            ("nu-sdlc", "info", "registry add ok name=shop-api check=ledger-id ids=same")]
    assert cli.main(["--root", str(b), "projects", "remove", "shop-api"]) == 0
    assert _registry(a)[-1] == ("nu-sdlc", "info", "registry remove ok name=shop-api path=ok")
    assert all(counted({"stage": "registry", "agent": a_, "outcome": o, "note": n}) == "observed"
               for a_, o, n in _registry(a))
    assert _ledger(b) == b_before                                              # never the other project's ledger
    assert memory.chain_problems(a) == []


def test_a_refused_add_is_recorded_with_its_reason_only_in_the_repository_at_root(tmp_path):
    a, b = make(tmp_path, "one"), make(tmp_path, "two")
    projects.add(a)
    a_before = _ledger(a)
    with pytest.raises(SystemExit, match="another project"):
        projects.add(b, "one")
    with pytest.raises(SystemExit, match="lower-case"):
        projects.add(b, "Bad Name")
    with pytest.raises(SystemExit, match="already registered"):
        projects.add(a, "other-name")
    assert _registry(b) == [("nu-sdlc", "info", "registry add refused reason=taken name=one"),
                            ("nu-sdlc", "info", "registry add refused reason=name name=-")]
    assert _registry(a)[-1] == ("nu-sdlc", "info", "registry add refused reason=registered name=other-name")
    assert _ledger(a)[:len(a_before)] == a_before
    assert json.loads(projects.registry_path().read_text()).keys() == {"one"}


def test_a_replaced_path_is_kept_off_the_list_recorded_there_and_never_re_added_under_the_old_name(tmp_path):
    a = make(tmp_path, "app")
    projects.add(a)
    _replace(a)
    row = projects.listing()[0]
    assert row == {"name": "app", "path": str(a), "state": "replaced"}
    assert _registry(a)[-1] == ("nu-sdlc", "info", "registry replaced name=app shown=no via=list")
    assert counted({"stage": "registry", "agent": "nu-sdlc", "outcome": "info", "note": _registry(a)[-1][2]}) == "observed"
    projects.listing()                                                         # bounded: once a minute
    assert len([r for r in _registry(a) if r[2].startswith("registry replaced")]) == 1
    with pytest.raises(SystemExit, match="another project"):
        projects.add(a, "app")
    assert _registry(a)[-1] == ("nu-sdlc", "info", "registry add refused reason=replaced name=app")
    projects.remove("app")
    assert _registry(a)[-1] == ("nu-sdlc", "info", "registry replaced name=app shown=no via=remove")


def test_a_replaced_row_that_carries_state_is_the_failure(tmp_path, monkeypatch):
    a = make(tmp_path, "app")
    projects.add(a)
    _replace(a)
    real = projects._row
    monkeypatch.setattr(projects, "_row", lambda n, e: {**real(n, e), "stories": {"Draft": 1}})   # a regression
    projects.listing()
    got = _registry(a)[-1]
    assert got == ("nu-sdlc", "fail", "registry replaced name=app shown=yes via=list")
    assert counted({"stage": "registry", "agent": got[0], "outcome": got[1], "note": got[2]}) == "failed"


def test_a_record_that_cannot_be_written_changes_no_answer(tmp_path, monkeypatch):
    a = make(tmp_path, "app")
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    assert projects.add(a)["name"] == "app"
    _replace(a)
    assert projects.listing()[0]["state"] == "replaced"
    with pytest.raises(SystemExit, match="another project"):
        projects.add(a, "app")
    assert _registry(a) == []


def test_no_ledger_or_a_missing_path_writes_nothing(tmp_path, monkeypatch):
    bare = tmp_path / "bare"
    bare.mkdir()
    with pytest.raises(SystemExit, match="init"):
        projects.add(bare)
    assert not (bare / "nu-sdlc").exists()                                     # no state made to hold a record
    a = make(tmp_path, "gone")
    projects.add(a)
    (a / "nu-sdlc" / "config.json").unlink()
    n = len(_registry(a))
    assert projects.listing()[0]["state"] == "missing" and len(_registry(a)) == n


def test_a_list_from_a_worktree_override_writes_into_the_registered_path_not_the_override(tmp_path, monkeypatch):
    a, b = make(tmp_path, "alpha"), make(tmp_path, "beta")
    projects.add(b)
    _replace(b)
    a_before = _ledger(a)
    monkeypatch.setenv("NU_SDLC_STATE", str(a / "nu-sdlc"))
    assert projects.listing()[0]["state"] == "replaced"
    import os
    assert os.environ["NU_SDLC_STATE"] == str(a / "nu-sdlc")                  # the environment is restored
    monkeypatch.delenv("NU_SDLC_STATE")
    assert _ledger(a) == a_before
    assert _registry(b)[-1] == ("nu-sdlc", "info", "registry replaced name=beta shown=no via=list")


@pytest.mark.parametrize("agent", ["nu-developer", "nu-sdlc-bot", "someone"])
@pytest.mark.parametrize("note", ["registry add ok name=x check=ledger-id ids=new",
                                  "registry replaced name=x shown=no via=list",
                                  "registryx"])
def test_log_refuses_a_forged_record_under_any_name(tmp_path, agent, note):
    a = make(tmp_path, "alpha")
    with pytest.raises(SystemExit, match="project registry decision"):
        cli.main(["--root", str(a), "log", projects.STAGE, agent, "", "info", "--note", note])
    assert _registry(a) == []


def test_a_copy_under_another_name_or_stage_does_not_count():
    note = "registry replaced name=x shown=no via=list"
    assert counted({"stage": "registry", "agent": "nu-developer", "outcome": "info", "note": note}) is None
    assert counted({"stage": "loop", "agent": "nu-sdlc", "outcome": "info", "note": note}) is None
    assert counted({"stage": "registry", "agent": "nu-sdlc", "outcome": "info", "note": note}) == "observed"
