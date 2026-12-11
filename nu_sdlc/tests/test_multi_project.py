"""Two unrelated projects on one machine: each keeps its own state, claims, ledger and evidence, and
work in one does not change or satisfy the other (adversarial scenarios 7, 15 and 25)."""
import json
import multiprocessing
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, gate, index, loop, memory  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def _project(path: Path) -> Path:
    path.mkdir()
    assert cli.main(["--root", str(path), "init", "--product", path.name, "--no-install"]) == 0
    (path / "nu-sdlc" / "stage-registry.json").write_text(
        (REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    epic = artifacts.new_artifact(path, "epic", "E")
    for title in ("one", "two"):
        artifacts.new_artifact(path, "story", title, fields={"Epic": epic.id, "Tier": "autonomous",
                                                             "Blast-Radius": f"{title}.py"},
                               acs=[("G W T", "shell true")])
    index.write(path)
    return path


def _claim(root: str, out: str) -> None:
    rc, got = loop.next_stories(Path(root), 2, "worker-1")       # the same claimant name in both projects
    Path(out).write_text(json.dumps({"rc": rc, "stories": [s["story"] for s in got.get("stories", [])]}))


def test_two_projects_claim_concurrently_without_seeing_each_other(tmp_path):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_claim, args=(str(p), str(tmp_path / f"{p.name}.json"))) for p in (a, b)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    assert all(p.exitcode == 0 for p in procs)
    got = {p.name: json.loads((tmp_path / f"{p.name}.json").read_text()) for p in (a, b)}
    ids = {p.name: {s.id for s in artifacts.load_all(p, "story")} for p in (a, b)}
    for name in ("alpha", "beta"):
        assert got[name]["rc"] == loop.EXIT_WORK and set(got[name]["stories"]) == ids[name]
    # each ledger holds only its own project's stories
    for p in (a, b):
        logged = {e["artifact_id"] for e in memory.read_events(p) if e["artifact_id"].startswith("US-")}
        assert logged and logged <= ids[p.name]
        assert gate.run(p) == []


def test_evidence_replayed_from_another_project_breaks_the_ledger(tmp_path):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    sid = next(s.id for s in artifacts.load_all(a, "story"))
    memory.log_event(a, "11-verification", "nu-sdlc", sid, "info", note="floor ok commit=" + "a" * 40)
    line = (a / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes().splitlines(keepends=True)[-1]
    with (b / "nu-sdlc" / ".ledger" / "events.jsonl").open("ab") as f:
        f.write(line)                                               # the event, copied as it is
    assert memory.chain_problems(b)
    assert any("ledger line" in e for e in gate.run(b))
    assert memory.chain_problems(a) == []


def test_a_project_cannot_act_on_a_story_of_another(tmp_path):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    foreign = next(s.id for s in artifacts.load_all(b, "story"))
    import pytest
    with pytest.raises(SystemExit):
        artifacts.find(a, foreign)
    with pytest.raises(SystemExit):
        cli.main(["--root", str(a), "transition", foreign, "Ready"])


def _first_prev(p: Path) -> str:
    return json.loads((p / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes().splitlines()[0])["prev"]


def test_each_project_chain_starts_from_its_own_link_and_an_older_repo_keeps_genesis(tmp_path):
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    for p in (a, b):
        memory.log_event(p, "10-implementation", "nu-developer", "", "info", note="same note in both")
    assert _first_prev(a) != _first_prev(b) and memory.GENESIS not in (_first_prev(a), _first_prev(b))
    old = tmp_path / "old"
    old.mkdir()
    assert cli.main(["--root", str(old), "init", "--product", "old", "--no-install"]) == 0
    cfg_path = old / "nu-sdlc" / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg.pop("ledger_id")
    cfg_path.write_text(json.dumps(cfg))
    (old / "nu-sdlc" / ".ledger" / "events.jsonl").unlink(missing_ok=True)
    memory.log_event(old, "10-implementation", "nu-developer", "", "info", note="x")
    assert _first_prev(old) == memory.GENESIS and memory.chain_problems(old) == []
