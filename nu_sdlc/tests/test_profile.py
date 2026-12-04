"""The repo profile: detect fills only what is not set, and only a human changes a key."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, profile  # noqa: E402


def config(repo):
    return json.loads((repo / "nu-sdlc" / "config.json").read_text())


def write_config(repo, **changes):
    (repo / "nu-sdlc" / "config.json").write_text(json.dumps({**config(repo), **changes}))


def rows(result):
    return {r["key"]: r for r in result}


MAKEFILE = "test:\n\ttouch ran.txt\n\nlint:\n\ttrue\n"


def test_detect_fills_only_unset_keys(repo):
    (repo / "Makefile").write_text(MAKEFILE)
    write_config(repo, commands={"test": "my own test command"})
    found = rows(profile.detect(repo))
    assert found["commands.test"]["source"] == "set" and config(repo)["commands"]["test"] == "my own test command"
    assert found["commands.lint"] == {"key": "commands.lint", "value": "make lint", "source": "detected (Makefile)"}
    assert found["commands.typecheck"]["source"] == "not configured" and "typecheck" not in config(repo)["commands"]
    assert config(repo)["base_branch"] == "main"


def test_detect_never_overwrites_a_check_a_human_switched_off(repo):
    (repo / "Makefile").write_text(MAKEFILE)
    write_config(repo, commands={"lint": None})
    assert rows(profile.detect(repo))["commands.lint"]["source"] == "off (human)"
    assert config(repo)["commands"]["lint"] is None


def test_detect_never_runs_a_command_it_finds(repo):
    (repo / "Makefile").write_text(MAKEFILE)
    profile.detect(repo)
    assert config(repo)["commands"]["test"] == "make test" and not (repo / "ran.txt").exists()


def test_detect_reads_package_json_and_pyproject(repo):
    (repo / "package.json").write_text(json.dumps({"scripts": {
        "test": "echo \"Error: no test specified\" && exit 1", "lint": "eslint .", "typecheck": "tsc --noEmit"}}))
    (repo / "pyproject.toml").write_text("[tool.pytest.ini_options]\n\n[tool.ruff]\n")
    commands = config(repo).get("commands", {})
    assert commands == {}
    profile.detect(repo)
    assert config(repo)["commands"] == {
        "test": "python3 -m pytest -q",          # the npm placeholder script is not a test command
        "lint": "npm run lint",                  # package.json is read after pyproject.toml
        "format": "ruff format --check .",
        "typecheck": "npm run typecheck",
    }


def test_integration_is_pr_only_with_a_github_remote(repo, git):
    assert profile.effective(repo)["integration"] == "local"
    assert rows(profile.show(repo))["integration"] == {"key": "integration", "value": "local", "source": "default"}
    git(repo, "remote", "add", "origin", "https://github.com/example/app.git")
    assert profile.effective(repo)["integration"] == "pr"
    # `show` reports what the delivery commands will use, before anyone runs `detect`
    assert rows(profile.show(repo))["integration"] == {"key": "integration", "value": "pr", "source": "default (git remote)"}
    assert rows(profile.detect(repo))["integration"]["source"] == "detected (git remote)"
    assert config(repo)["integration"] == "pr"


def test_set_is_refused_for_an_agent(repo, monkeypatch):
    before = config(repo)
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        profile.set_key(repo, "commands.test", "true")
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(repo), "profile", "set", "commands.test", "null"])
    assert config(repo) == before


def test_null_switches_a_check_off_and_show_reports_it(repo, as_human):
    profile.set_key(repo, "commands.lint", "null")
    assert rows(profile.show(repo))["commands.lint"]["source"] == "off (human)"
    assert profile.effective(repo)["commands"] == {"lint": None}


@pytest.mark.parametrize("key,value", [
    ("base_branch", "null"),               # only a check can be switched off
    ("integration", "merge-queue"),
    ("branch_pattern", "feature/no-id"),
    ("commands.test", " "),
])
def test_set_rejects_a_bad_value(repo, key, value):
    with pytest.raises(SystemExit):
        profile.set_key(repo, key, value)


def test_init_and_adopt_run_detect(tmp_path, git, capsys):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "Makefile").write_text(MAKEFILE)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    assert config(tmp_path)["commands"] == {"test": "make test", "lint": "make lint"}
    (tmp_path / "Makefile").write_text(MAKEFILE + "\ntypecheck:\n\ttrue\n")
    capsys.readouterr()
    assert cli.main(["--root", str(tmp_path), "adopt"]) == 0
    assert "commands.typecheck" in capsys.readouterr().out
    assert config(tmp_path)["commands"]["typecheck"] == "make typecheck"
