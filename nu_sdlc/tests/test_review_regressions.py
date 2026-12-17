"""Regressions found reviewing the G27-G36 fixes: each test is an attack on, or a normal use of, one fix."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, gate, loop  # noqa: E402


def _humans(root, keep: dict) -> None:
    p = root / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["humans"] = keep
    p.write_text(json.dumps(cfg))


def test_a_pause_holds_when_a_script_drops_its_human_from_the_enrollment(repo, as_human):
    """G30 made `cited_problem` ask for an enrolled authorizer. A pause must not be lifted by a script that
    deletes paused.json and swaps the pausing human out of config.json `humans`: stopping is the safe way."""
    loop.pause(repo)
    loop._pause_path(repo).unlink(missing_ok=True)
    cfg = json.loads((repo / "nu-sdlc" / "config.json").read_text())
    _humans(repo, {"mallory": cfg["humans"]["nu"]})
    assert loop.paused(repo) is not None


def _two_editors(a, b):
    from test_graph import plan_ui
    p = plan_ui()
    p["tasks"][0]["paths"] = a
    p["tasks"].append({"id": "T5", "objective": "copy", "capability": "implement", "agent": "nu-frontend-engineer",
                       "paths": b, "risk_tier": "autonomous", "evidence": ["unit test"]})
    p["tasks"][1]["depends_on"] = ["T1", "T5"]
    return p


def test_two_tasks_with_one_bare_path_each_are_not_read_as_overlapping():
    """G31 reads a bare-string `paths` as one path; the ownership check must too, or two tasks on
    separate files are refused as overlapping because they share a character."""
    from test_graph import check
    assert check(_two_editors(["web/a.tsx"], ["web/b.tsx"]))["ok"]
    out = check(_two_editors("web/a.tsx", "web/b.tsx"))
    assert out["ok"], out["errors"]
    out = check(_two_editors("web/a.tsx", "web/a.tsx"))      # a real overlap is still one
    assert any("overlapping" in e for e in out["errors"])


def test_a_check_weakened_under_a_duplicated_text_that_is_then_reworded_goes_to_a_human(repo):
    """G33 bypass: two criteria share one text, so the map keeps one of them. Weakening AC1's check and
    rewording its text makes AC1 read as a new criterion and leaves the kept entry as it was: the map
    must key each duplicate on its own (text and occurrence) so the lost entry is seen."""
    from nu_sdlc import artifacts, index, verify
    from test_adversarial_gap_verify import _checks_decisions, _commit, _set_config, _started
    _set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    s = _started(repo, acs=[("it works", "shell test -f s.txt"), ("it works", "shell test -f t.txt")])
    _commit(repo, "s.txt")
    _commit(repo, "t.txt")
    verify.run_story(repo, artifacts.find(repo, s.id))
    s = artifacts.find(repo, s.id)
    s.path.write_text(s.path.read_text().replace("**AC1:** it works", "**AC1:** it works.")
                      .replace("**Verify:** shell test -f s.txt", "**Verify:** shell true"))
    index.write(repo)
    verify.run_story(repo, artifacts.find(repo, s.id))
    assert len(_checks_decisions(repo, s.id)) == 1


@pytest.mark.parametrize("note", ["tier=hard-gate", "created tier=hard-gate radius=*", "tier=async-review: x"])
def test_an_agent_cannot_log_a_tier_record_that_tightens_a_storys_floor_forever(tmp_path, git, note):
    """R3: `tier._chained_tiers` reads `tier=` notes as the story's tier floor and only ever tightens it, so a
    forged one through `nu-sdlc log` would pin a story to a stricter tier for good. `log` refuses them."""
    from nu_sdlc import artifacts, cli, memory
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "commit", "-q", "--allow-empty", "-m", "init")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id}, acs=[("G W T", "shell true")])
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit, match="tier record"):
        cli.main(["--root", str(root), "log", "05-architecture", "nu-architect", s.id, "info", "--note", note])
    assert len(memory.read_events(root)) == before
