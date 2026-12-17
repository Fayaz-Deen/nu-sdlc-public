import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, hooks, memory, scan  # noqa: E402


@pytest.fixture
def root(tmp_path: Path) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    # init logs exactly two events: the policy baseline, then its own U1 register verdict
    assert [(e["stage"], e["agent"], e["note"].split(" ")[0] + " " + e["note"].split(" ")[1])
            for e in memory.read_events(tmp_path)] == [("profile", "nu-sdlc", "policy baseline"),
                                                       ("register", "nu-sdlc", "register verdict")]
    assert memory.read_events(tmp_path)[1]["note"] == "register verdict ok cmd=init step=install"
    return tmp_path


# ---------- memory ----------

def test_log_event_appends_and_reads_back(root):
    memory.log_event(root, "10-implementation", "nu-developer", "US-1", "started")
    memory.log_event(root, "10-implementation", "nu-developer", "US-1", "ok", note="done")
    events = memory.read_events(root)[2:]                          # [0], [1]: what `init` logs (fixture)
    assert [e["outcome"] for e in events] == ["started", "ok"]
    assert events[-1]["note"] == "done"


def test_log_event_rejects_unknown_outcome(root):
    with pytest.raises(SystemExit):
        memory.log_event(root, "10-implementation", "nu-developer", "US-1", "bogus")


def test_log_event_refuses_uninitialised_root(tmp_path):
    """Logging must never create delivery state on its own -- only `nu-sdlc init` does."""
    with pytest.raises(SystemExit):
        memory.log_event(tmp_path, "05-architecture", "nu-architect", "US-1", "ok")
    assert not (tmp_path / "nu-sdlc").exists()


def test_read_events_filters_and_limit(root):
    memory.log_event(root, "05-architecture", "nu-architect", "US-1", "ok")
    memory.log_event(root, "10-implementation", "nu-developer", "US-2", "fail")
    memory.log_event(root, "10-implementation", "nu-developer", "US-3", "ok")
    assert len(memory.read_events(root, stage="05-architecture")) == 1
    assert len(memory.read_events(root, agent="nu-developer")) == 2
    assert len(memory.read_events(root, artifact_id="US-2")) == 1
    assert [e["artifact_id"] for e in memory.read_events(root, limit=1)] == ["US-3"]


def test_read_events_skips_bad_json_and_malformed_events(root):
    memory.log_event(root, "05-architecture", "nu-architect", "US-1", "ok")
    p = memory._events_path(root)
    with p.open("a") as f:
        f.write("not json\n")
        f.write(json.dumps({"stage": "x"}) + "\n")                       # missing keys
        f.write(json.dumps({"ts": "nope", "stage": "s", "agent": "a", "outcome": "ok"}) + "\n")  # bad ts
        f.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "stage": "s", "agent": "a", "outcome": "weird"}) + "\n")
        f.write("[1,2,3]\n")
    memory.log_event(root, "05-architecture", "nu-architect", "US-2", "ok")
    assert len(memory.read_events(root)) == 4                      # with the two events `init` logs (fixture)
    assert cli.main(["--root", str(root), "history"]) == 0            # must not KeyError


def _write(root, ts, stage, artifact, outcome):
    p = memory._events_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(json.dumps({"ts": ts, "stage": stage, "agent": "a", "artifact_id": artifact, "outcome": outcome, "note": ""}) + "\n")


def test_cycle_time_is_utc_and_excludes_unfinished(root):
    _write(root, "2026-03-08T01:59:00Z", "10-implementation", "US-1", "started")
    _write(root, "2026-03-08T03:01:00Z", "10-implementation", "US-1", "ok")     # spans a US DST switch
    _write(root, "2026-03-08T03:05:00Z", "10-implementation", "US-2", "started")  # never finishes
    ct = memory.cycle_time_by_stage(root)
    assert ct == {"10-implementation": 62 * 60.0}


def test_rework_rate_by_stage(root):
    memory.log_event(root, "11-verification", "nu-qa-reviewer", "US-1", "ok")
    memory.log_event(root, "11-verification", "nu-qa-reviewer", "US-2", "fail")
    memory.log_event(root, "11-verification", "nu-qa-reviewer", "US-3", "deferred")  # not terminal
    assert memory.rework_rate_by_stage(root) == {"11-verification": 0.5}


def test_summary_reads_once_and_reports_count(root):
    memory.log_event(root, "05-architecture", "nu-architect", "US-1", "started")
    memory.log_event(root, "05-architecture", "nu-architect", "US-1", "ok")
    s = memory.summary(root)
    assert s["events"] == 4                                        # with the two events `init` logs (fixture)
    assert "05-architecture" in s["cycle_time_seconds_by_stage"]


def test_cli_log_three_and_four_positional_forms(root, capsys):
    assert cli.main(["--root", str(root), "log", "05-architecture", "nu-architect", "ok"]) == 0
    assert cli.main(["--root", str(root), "log", "05-architecture", "nu-architect", "US-1", "ok", "--note", "n"]) == 0
    events = memory.read_events(root)
    assert [e["artifact_id"] for e in events[2:]] == ["", "US-1"]  # [0], [1]: what `init` logs (fixture)
    assert cli.main(["--root", str(root), "history", "--summary"]) == 0
    assert '"events": 4' in capsys.readouterr().out


# ---------- scan ----------

def _agent(tmp_path, tools, outputs):
    agents = tmp_path / "agents"
    agents.mkdir(exist_ok=True)
    (agents / "nu-example.md").write_text(
        f"---\nname: nu-example\ndescription: x\ntools: {tools}\n---\n\n## Outputs\n{outputs}\n\n## Rules\n- r\n"
    )


def test_scan_flags_missing_writer_tool(tmp_path):
    _agent(tmp_path, "Read, Grep", "- `outputs/nu-example-output.json`")
    errs = scan.check_agent_tool_coverage(tmp_path)
    assert len(errs) == 1 and "nu-example.md" in errs[0]


@pytest.mark.parametrize("tools", ["Read, Write", "Read, Edit", "Read, Bash", "Read, MultiEdit"])
def test_scan_passes_with_any_writer_tool(tmp_path, tools):
    _agent(tmp_path, tools, "- `outputs/nu-example-output.json`")
    assert scan.check_agent_tool_coverage(tmp_path) == []


def test_scan_ignores_outputs_that_name_no_file(tmp_path):
    _agent(tmp_path, "Read", "- A tier decision returned to `nu-architect`")
    assert scan.check_agent_tool_coverage(tmp_path) == []


@pytest.mark.parametrize("line", [
    "Status: Done", "> **Status:** Done", "  - **Verified:** yes (2026-01-01)", "Operator-Signoff: nu 2026-01-01",
])
def test_scan_flags_state_lines_in_both_forms(tmp_path, line):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "nu-example.md").write_text(f"# x\n\n{line}\n")
    assert len(scan.check_hand_written_state_lines(tmp_path)) == 1


def test_scan_exempts_docs_and_templates_and_inline_mentions(tmp_path):
    (tmp_path / "agents" / "_docs").mkdir(parents=True)
    (tmp_path / "agents" / "_templates").mkdir()
    (tmp_path / "agents" / "_docs" / "a.md").write_text("Status: draft doc\n")
    (tmp_path / "agents" / "_templates" / "t.md").write_text("> **Status:** <fill in>\n")
    (tmp_path / "agents" / "nu-x.md").write_text("Never hand-write a `Status:` line.\n")
    assert scan.check_hand_written_state_lines(tmp_path) == []


@pytest.mark.parametrize("secret", [
    "ghp_" + "a" * 36, "github_pat_" + "A1" * 20, "AKIA" + "B" * 16, "sk-ant-" + "x" * 40,
    "AIza" + "C" * 35, "xoxb-" + "1234567890-abcdef", "-----BEGIN " + "RSA PRIVATE KEY-----",   # split so this file never trips scan
])
def test_scan_flags_secret_patterns(tmp_path, secret):
    (tmp_path / "leaky.md").write_text(f"token={secret}\n")
    assert len(scan.check_secrets(tmp_path)) == 1


def test_scan_skips_binary_and_oversized_and_ignored(tmp_path, monkeypatch):
    (tmp_path / "bin.dat").write_bytes(b"\0\0ghp_" + b"a" * 36)
    (tmp_path / "big.txt").write_text("x" * (scan.MAX_BYTES + 1) + "ghp_" + "a" * 36)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "dep.js").write_text("ghp_" + "a" * 36)
    assert scan.check_secrets(tmp_path) == []      # no git here -> walk with exclusions


def test_scan_uses_git_scope_when_available(tmp_path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("secrets/\n")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "k.txt").write_text("ghp_" + "a" * 36)   # ignored -> not scanned
    (tmp_path / "src.txt").write_text("clean")
    assert scan.check_secrets(tmp_path) == []


def test_scan_clean_repo_passes(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "README.md").write_text("nothing to see here")
    assert scan.run(tmp_path) == []


def test_real_repo_passes_scan():
    """This repo's own agents/, skills/, seats/ etc. must pass -- the
    regression test for the tool-grant fixes and for any future agent file."""
    repo_root = Path(__file__).resolve().parents[2]
    assert scan.check_agent_tool_coverage(repo_root) == []
    assert scan.check_hand_written_state_lines(repo_root) == []


# ---------- hooks install ----------

def test_init_installs_hooks_idempotently(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    path = tmp_path / ".claude" / "settings.json"
    first = path.read_text()
    assert "block_handwritten_state" in first
    assert cli.main(["--root", str(tmp_path), "hooks", "install"]) == 0
    assert path.read_text() == first                                   # no duplicates, no rewrite


def test_hooks_merge_preserves_existing(tmp_path):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps({
        "permissions": {"allow": ["Bash(ls:*)"]},
        "hooks": {"PreToolUse": [{"matcher": "Bash|Edit|Write|MultiEdit", "hooks": [{"type": "command", "command": "echo mine"}]}]},
    }))
    _, changed = hooks.install(tmp_path)
    assert changed
    s = json.loads(path.read_text())
    assert s["permissions"] == {"allow": ["Bash(ls:*)"]}
    groups = s["hooks"]["PreToolUse"]
    # the user's group stays as it was; the guard sits in its own group under the current matcher
    assert groups[0] == {"matcher": "Bash|Edit|Write|MultiEdit", "hooks": [{"type": "command", "command": "echo mine"}]}
    assert any("block_handwritten_state" in h["command"] for g in groups[1:] for h in g["hooks"])
    assert "SessionStart" in s["hooks"] and "SessionEnd" in s["hooks"]


def test_init_no_hooks_flag(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-hooks"]) == 0
    assert not (tmp_path / ".claude" / "settings.json").exists()
    assert (tmp_path / ".claude" / "agents").is_dir()                  # assets still installed


def test_init_no_install_no_hooks_touches_nothing_under_claude(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    assert not (tmp_path / ".claude").exists()


def test_hooks_install_refuses_invalid_json(tmp_path):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text("{not json")
    with pytest.raises(SystemExit):
        hooks.install(tmp_path)
    assert path.read_text() == "{not json"                             # never clobbered


def test_scan_frontmatter_parser_handles_lists_and_specifiers(tmp_path):
    from nu_sdlc.scan import _parse_frontmatter, _tool_names, _agent_specifiers
    fm, body = _parse_frontmatter("---\nname: x\ntools:\n  - Read\n  - Agent(a, b)\nskills:\n  - s1\n---\nbody")
    assert _tool_names(fm) == {"Read", "Agent"} and _agent_specifiers(fm) == ["a", "b"] and fm["skills"] == ["s1"] and body.strip() == "body"
    fm, _ = _parse_frontmatter("---\ntools: Read, Bash\n---\n")
    assert fm["tools"] == ["Read", "Bash"]


def test_scan_flags_missing_allowlist_and_unknown_delegate(tmp_path):
    agents = tmp_path / "agents"; agents.mkdir()
    (agents / "nu-a.md").write_text("---\nname: nu-a\ndescription: x\n---\n\n## Rules\n- r\n")
    (agents / "nu-b.md").write_text("---\nname: nu-b\ndescription: x\ntools:\n  - Read\n  - Agent(nu-a, nu-ghost)\n---\n")
    errs = scan.check_agent_allowlists(tmp_path)
    assert any("nu-a.md" in e and "allowlist" in e for e in errs)
    assert any("nu-ghost" in e for e in errs)
    assert len(errs) == 2


# ---------- the scan in a product repo reads the installed agents ----------

def _installed(tmp_path, name, frontmatter, body=""):
    d = tmp_path / ".claude" / "agents"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.md").write_text(f"---\n{frontmatter}---\n{body}")


def test_the_scan_reads_claude_agents_when_there_is_no_agents_folder(tmp_path):
    _installed(tmp_path, "nu-x", "name: nu-x\nmodel: gpt\n", "## Outputs\n`out.json`\n")
    errs = scan.run(tmp_path)
    for needle in ("no `tools:` allowlist", "`model:`", "'## Steps'", "lists no skill"):
        assert any("nu-x.md" in e and needle in e for e in errs), needle
    assert not any("eval case" in e for e in errs)          # evals belong to the nu-sdlc checkout


def test_an_installed_agent_finds_its_installed_skill(tmp_path):
    skill = tmp_path / ".claude" / "skills" / "nu-skill-tdd"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("x\n")
    _installed(tmp_path, "nu-y", "name: nu-y\nmodel: sonnet\ntools: Read\nskills:\n  - nu-skill-tdd\n  - nu-skill-ghost\n")
    errs = scan.check_agent_allowlists(tmp_path)
    assert errs == ["nu-y.md: skills: names 'nu-skill-ghost', which has no SKILL.md"]


def test_the_agents_folder_wins_over_the_installed_copy(tmp_path):
    _installed(tmp_path, "nu-x", "name: nu-x\n")
    (tmp_path / "agents").mkdir()
    assert scan.check_agent_models(tmp_path) == []
