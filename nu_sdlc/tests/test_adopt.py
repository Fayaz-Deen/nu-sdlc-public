import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import adopt, artifacts, cli, install, loop, memory  # noqa: E402


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)


@pytest.fixture
def brown(tmp_path):
    """A brownfield repo: node app on main, a feature branch 2 commits ahead, dirty tree."""
    r = tmp_path
    _git(r, "init", "-q", "-b", "main", "."); _git(r, "config", "user.email", "t@t"); _git(r, "config", "user.name", "t")
    (r / "package.json").write_text('{"name":"app","scripts":{"test":"jest"}}')
    (r / "src").mkdir(); (r / "src" / "app.ts").write_text("// TODO: auth\nexport const x = 1;\n")
    (r / "README.md").write_text("# app\n"); (r / ".github" / "workflows").mkdir(parents=True); (r / ".github" / "workflows" / "ci.yml").write_text("on: push\n")
    _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "initial")
    _git(r, "checkout", "-q", "-b", "feature/oauth"); (r / "src" / "oauth.ts").write_text("export const o = 1;\n"); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "oauth wip")
    (r / "src" / "oauth.ts").write_text("export const o = 2;\n"); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "oauth more")
    _git(r, "checkout", "-q", "main"); _git(r, "checkout", "-q", "-b", "chore/deps"); (r / "package.json").write_text('{"name":"app","version":"2"}'); _git(r, "add", "-A"); _git(r, "commit", "-q", "-m", "deps")
    _git(r, "checkout", "-q", "main")
    (r / "src" / "app.ts").write_text("// TODO: auth\nexport const x = 2;\n")   # dirty
    assert cli.main(["--root", str(r), "init", "--product", "app", "--no-install"]) == 0
    return r


def test_inventory_detects_stack_tests_docs_ci_and_git(brown):
    inv = adopt.inventory(brown)
    assert "node" in inv["stack"] and inv["test_command_guess"] == "npm test"
    assert "README.md" in inv["docs_present"] and ".github/workflows" in inv["ci_present"]
    assert inv["todo_fixme_count"] >= 1 and inv["files"] >= 4
    g = inv["git"]
    assert g["is_repo"] and g["default_branch"] == "main" and g["current_branch"] == "main"
    assert g["uncommitted"] == 1 and {b["branch"]: b["commits_ahead"] for b in g["unmerged_branches"]} == {"feature/oauth": 2, "chore/deps": 1}


def test_adopt_writes_baseline_epic_and_in_flight_stories_first(brown):
    r = adopt.adopt(brown, "app")
    assert Path(r["baseline"]).is_file() and json.loads(Path(r["baseline"]).read_text())["stack"]
    ep = artifacts.find(brown, r["epic"]); assert ep.fields["Origin"] == "adopt"
    stories = [s for s in artifacts.load_all(brown, "story") if s.fields.get("Origin") == "in-flight"]
    assert {s.fields["Branch"] for s in stories} == {"<working-tree>", "feature/oauth", "chore/deps"}
    assert all(s.acs[0].verify == "manual" for s in stories)
    # precedence: `next` offers an in-flight story before anything created later
    new = artifacts.new_artifact(brown, "story", "New feature", fields={"Epic": ep.id, "Tier": "autonomous"}, acs=[("g", "shell true")], now_ms=9_000_000_000_000)
    rc, out = loop.next_story(brown)
    assert rc == 0 and out["story"] in {s.id for s in stories}
    assert [e["stage"] for e in memory.read_events(brown)][:1] == ["00-adopt"]


def test_adopt_is_idempotent(brown):
    a = adopt.adopt(brown); b = adopt.adopt(brown)
    assert a["first_time"] and not b["first_time"] and b["in_flight_stories"] == [] and a["epic"] == b["epic"]
    assert len([e for e in artifacts.load_all(brown, "epic")]) == 1


def test_adopt_requires_init(tmp_path):
    with pytest.raises(SystemExit):
        adopt.adopt(tmp_path)


def test_adopt_on_non_git_dir(tmp_path):
    (tmp_path / "main.py").write_text("print(1)\n")
    assert cli.main(["--root", str(tmp_path), "init", "--product", "p", "--no-install"]) == 0
    r = adopt.adopt(tmp_path)
    assert r["git"] is None and r["in_flight_stories"] == []


def test_cli_adopt_then_gate(brown, capsys):
    assert cli.main(["--root", str(brown), "adopt", "--product", "app"]) == 0
    assert cli.main(["--root", str(brown), "gate"]) == 0
    assert cli.main(["--root", str(brown), "next"]) == 0


def test_baseline_is_cli_owned_for_the_hook():
    from nu_sdlc._hooks import block_handwritten_state as h
    assert h.decide({"tool_name": "Edit", "tool_input": {"file_path": "/w/p/nu-sdlc/baseline.json", "new_string": "x"}})[0] == 2
    assert h.decide({"tool_name": "Bash", "tool_input": {"command": "echo x > nu-sdlc/baseline.json"}})[0] == 2
    assert h.decide({"tool_name": "Bash", "tool_input": {"command": "python3 -m nu_sdlc adopt --product p"}}) == (0, "")


def test_install_user_puts_skill_and_agents_in_claude_home(tmp_path, monkeypatch, as_human):
    """`install --user` is a human's: authorized by a human enrolled in the repo given as --root."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    repo = tmp_path / "repo"
    assert cli.main(["--root", str(repo), "init", "--no-install", "--no-hooks"]) == 0
    as_human.enroll(repo)
    r = install.install_user(root=repo)
    assert r["agents"] == 42 and (tmp_path / "claude" / "skills" / "nu-sdlc" / "SKILL.md").is_file()
    assert not (tmp_path / "claude" / "settings.json").exists()          # hooks stay per-project by default
    r2 = install.install_user(with_hooks=True, root=repo)
    assert r2["agents"] == 0 and r2["hooks"]["changed"] and (tmp_path / "claude" / "settings.json").is_file()
    assert cli.main(["--root", str(repo), "install", "--user"]) == 0
