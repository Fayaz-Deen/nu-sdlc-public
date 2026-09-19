import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from faylo import cli, memory, scan  # noqa: E402


@pytest.fixture
def root(tmp_path: Path) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    return tmp_path


# ---------- memory ----------

def test_log_event_appends_and_reads_back(root):
    memory.log_event(root, "10-implementation", "faylo-developer", "US-1", "started")
    memory.log_event(root, "10-implementation", "faylo-developer", "US-1", "ok", note="done")
    events = memory.read_events(root)
    assert len(events) == 2
    assert events[-1]["outcome"] == "ok"
    assert events[-1]["note"] == "done"


def test_log_event_rejects_unknown_outcome(root):
    with pytest.raises(SystemExit):
        memory.log_event(root, "10-implementation", "faylo-developer", "US-1", "bogus")


def test_read_events_filters(root):
    memory.log_event(root, "05-architecture", "faylo-architect", "US-1", "ok")
    memory.log_event(root, "10-implementation", "faylo-developer", "US-2", "fail")
    assert len(memory.read_events(root, stage="05-architecture")) == 1
    assert len(memory.read_events(root, agent="faylo-developer")) == 1
    assert len(memory.read_events(root, artifact_id="US-2")) == 1


def test_rework_rate_by_stage(root):
    memory.log_event(root, "11-verification", "faylo-qa-reviewer", "US-1", "ok")
    memory.log_event(root, "11-verification", "faylo-qa-reviewer", "US-2", "fail")
    rates = memory.rework_rate_by_stage(root)
    assert rates["11-verification"] == 0.5


def test_events_survive_a_corrupt_line(root):
    p = memory._events_path(root)
    memory.log_event(root, "05-architecture", "faylo-architect", "US-1", "ok")
    with p.open("a") as f:
        f.write("not json\n")
    memory.log_event(root, "05-architecture", "faylo-architect", "US-2", "ok")
    assert len(memory.read_events(root)) == 2


def test_cli_log_and_history(root, capsys):
    assert cli.main(["--root", str(root), "log", "05-architecture", "faylo-architect", "US-1", "ok"]) == 0
    assert cli.main(["--root", str(root), "history"]) == 0
    out = capsys.readouterr().out
    assert "faylo-architect" in out


# ---------- scan ----------

def test_scan_flags_missing_writer_tool(tmp_path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "faylo-example.md").write_text(
        "---\nname: faylo-example\ndescription: x\ntools: Read, Grep\n---\n\n"
        "## Outputs\n- `outputs/faylo-example-output.json`\n"
    )
    errs = scan.check_agent_tool_coverage(tmp_path)
    assert len(errs) == 1
    assert "faylo-example.md" in errs[0]


def test_scan_passes_when_writer_tool_present(tmp_path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "faylo-example.md").write_text(
        "---\nname: faylo-example\ndescription: x\ntools: Read, Grep, Write\n---\n\n"
        "## Outputs\n- `outputs/faylo-example-output.json`\n"
    )
    assert scan.check_agent_tool_coverage(tmp_path) == []


def test_scan_flags_hand_written_state_line(tmp_path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "faylo-example.md").write_text("Status: Done\n")
    errs = scan.check_hand_written_state_lines(tmp_path)
    assert len(errs) == 1


def test_scan_flags_secret_pattern(tmp_path):
    (tmp_path / "leaky.md").write_text("token=ghp_" + "a" * 36)
    errs = scan.check_secrets(tmp_path)
    assert len(errs) == 1


def test_scan_clean_repo_passes(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "README.md").write_text("nothing to see here")
    assert scan.run(tmp_path) == []


def test_real_repo_agents_pass_scan():
    """The actual agents/ directory in this repo must pass -- this is the
    regression test for the faylo-architect/faylo-security-architect/
    faylo-tech-lead/faylo-prd-creator tool-grant fixes."""
    repo_root = Path(__file__).resolve().parents[2]
    assert scan.check_agent_tool_coverage(repo_root) == []
