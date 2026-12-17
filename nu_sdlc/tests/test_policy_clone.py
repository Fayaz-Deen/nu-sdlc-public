"""A clone passes the gate its origin passes: `init` records the keys it detects, so the policy check
does not depend on the clone's own git remote or default branch."""
import json

import pytest

from nu_sdlc import cli, gate, memory

pytestmark = pytest.mark.signed_policy


@pytest.fixture
def github_repo(tmp_path, git):
    root = tmp_path / "origin"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "remote", "add", "origin", "https://github.com/example/app.git")
    (root / "Makefile").write_text("test:\n\ttrue\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "state")
    return root


def edit(root, change):
    p = root / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    change(cfg)
    p.write_text(json.dumps(cfg))


def test_a_clone_with_another_remote_and_branch_passes_the_gate(github_repo, tmp_path, git):
    git(github_repo, "switch", "-q", "-c", "feature/x")          # the clone's origin/HEAD is this branch
    git(tmp_path, "clone", "-q", str(github_repo), "clone")
    clone = tmp_path / "clone"
    cfg = json.loads((clone / "nu-sdlc" / "config.json").read_text())
    assert (cfg["integration"], cfg["base_branch"]) == ("pr", "main")
    assert gate.run(clone) == []


@pytest.mark.parametrize("key,change", [
    ("integration", lambda c: c.pop("integration")),
    ("integration", lambda c: c.update(integration="local")),
    ("base_branch", lambda c: c.update(base_branch="other")),
    ("commands.test", lambda c: c["commands"].pop("test")),
])
def test_a_detected_key_that_is_edited_or_removed_fails_the_gate(github_repo, key, change):
    edit(github_repo, change)
    assert any("last recorded" in e and key in e for e in gate.run(github_repo))


def test_a_detection_that_crashes_still_leaves_a_policy_on_record(tmp_path, git, monkeypatch):
    git(tmp_path, "init", "-q", "-b", "main")

    def crash(root):
        raise OSError("disk")
    monkeypatch.setattr(cli.profile, "detect", crash)
    with pytest.raises(OSError):
        cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"])
    assert [e for e in memory.read_events(tmp_path, stage="profile") if e["note"].startswith("policy baseline")]


@pytest.fixture
def late_repo(tmp_path, git):
    """Initialised before it had a GitHub remote or a test target; `detect` fills both later."""
    root = tmp_path / "late"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    git(root, "remote", "add", "origin", "https://github.com/example/late.git")
    (root / "Makefile").write_text("test:\n\ttrue\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def test_keys_detect_fills_later_are_on_record_so_a_clone_passes(late_repo, tmp_path, git):
    assert cli.main(["--root", str(late_repo), "profile", "detect"]) == 0
    notes = [e["note"] for e in memory.read_events(late_repo, stage="profile")]
    assert notes[-2].startswith("profile detect added=") and "integration:" in notes[-2]
    assert notes[-1] == f"detect verdict ecosystem=make filled=test:make:{cli.profile._short('make test')} empty=-"   # U2
    git(late_repo, "add", "-A")
    git(late_repo, "commit", "-q", "-m", "detect")
    git(tmp_path, "clone", "-q", str(late_repo), "late-clone")
    assert gate.run(tmp_path / "late-clone") == []


def test_a_key_detect_filled_later_and_then_removed_fails_the_gate(late_repo):
    assert cli.main(["--root", str(late_repo), "profile", "detect"]) == 0
    edit(late_repo, lambda c: c.pop("integration"))
    assert any("last recorded" in e and "integration" in e for e in gate.run(late_repo))


def test_detect_does_not_put_a_hand_edit_on_record(late_repo):
    edit(late_repo, lambda c: c.setdefault("commands", {}).update(lint="true"))
    assert cli.main(["--root", str(late_repo), "profile", "detect"]) == 0
    assert "commands.lint" not in memory.read_events(late_repo, stage="profile")[-1]["note"]
    assert any("added: commands.lint" in e for e in gate.run(late_repo))


def test_a_detect_record_not_written_by_the_cli_counts_for_nothing(github_repo):
    with pytest.raises(SystemExit):
        cli.main(["--root", str(github_repo), "log", "profile", "nu-developer", "", "info",
                  "--note", "profile detect added=commands.lint:00000000"])
    edit(github_repo, lambda c: c["commands"].update(lint="true"))
    memory.log_event(github_repo, "profile", "nu-developer", "", "info",
                     note="profile detect added=commands.lint:" + cli.profile._short("true"))
    assert any("added: commands.lint" in e for e in gate.run(github_repo))


# ---- a detect record carries no secret: a script can append one with a valid chain link ----

def forge_detect(root, key, value, agent=None):
    """What a same-user script can do: append a correctly chained detect record."""
    memory.log_event(root, "profile", agent or cli.human.AGENT, "", "info",
                     note=f"profile detect added={key}:{cli.profile._short(value)}")


@pytest.mark.parametrize("key,value", [
    ("sensitive_paths", []),                       # not a key detect fills: it would switch path rules off
    ("security_checks", {"from_tier": "hard-gate", "commands": []}),
    ("commands.sast", "true"),                     # detect never guesses sast, deps or license
])
def test_a_forged_detect_record_for_a_key_detect_never_fills_fails_the_gate(github_repo, key, value):
    edit(github_repo, lambda c: c.update({key.split(".")[0]: value} if "." not in key
                                         else {"commands": {**c["commands"], "sast": value}}))
    assert gate.run(github_repo)                   # the hand edit alone fails
    forge_detect(github_repo, key, value)
    problems = gate.run(github_repo)
    assert any("detect record nu-sdlc did not write" in e for e in problems)
    assert any("last recorded" in e and key in e for e in problems)


def test_a_forged_detect_record_for_a_value_detect_would_not_write_counts_for_nothing(tmp_path, git):
    root = tmp_path / "bare"                       # no manifest: no test command is detected
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "commit", "-q", "--allow-empty", "-m", "init")
    git(root, "branch", "evil")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    for key, value in (("commands.test", "true"), ("integration", "local")):
        cfg_key, _, sub = key.partition(".")
        edit(root, lambda c: c.setdefault(cfg_key, {}).update({sub: value}) if sub else c.update({key: value}))
        forge_detect(root, key, value)
        assert any("last recorded" in e and key in e for e in gate.run(root)), key


def test_a_forged_detect_record_cannot_move_the_base_branch_to_any_branch(tmp_path, git):
    root = tmp_path / "nobase"
    root.mkdir()
    git(root, "init", "-q", "-b", "trunk")         # detect finds no base branch: none of main/master/develop
    git(root, "commit", "-q", "--allow-empty", "-m", "init")
    git(root, "branch", "evil")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    assert "base_branch" not in json.loads((root / "nu-sdlc" / "config.json").read_text())
    edit(root, lambda c: c.update(base_branch="evil"))
    forge_detect(root, "base_branch", "evil")
    assert any("last recorded" in e and "base_branch" in e for e in gate.run(root))


def test_a_detect_record_under_another_agent_name_is_reported(github_repo):
    forge_detect(github_repo, "commands.lint", "true", agent="nu-developer")
    assert any("detect record nu-sdlc did not write" in e for e in gate.run(github_repo))


def test_a_malformed_detect_record_is_reported(github_repo):
    memory.log_event(github_repo, "profile", cli.human.AGENT, "", "info", note="profile detect added=oops")
    assert any("detect record nu-sdlc did not write" in e for e in gate.run(github_repo))


def test_a_genuine_detect_record_only_names_keys_detect_can_fill(tmp_path, git):
    """DETECTABLE must cover every key a source fills, or a real `detect` would be reported as forged."""
    root = tmp_path / "full"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    git(root, "remote", "add", "origin", "https://github.com/example/full.git")
    (root / "package.json").write_text(json.dumps({"scripts": {k: "x" for k in (
        "test", "lint", "format:check", "typecheck", "build")}}))
    (root / "pyproject.toml").write_text("[tool.pytest.ini_options]\n[tool.ruff]\n[tool.mypy]\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "code")
    assert cli.main(["--root", str(root), "profile", "detect"]) == 0
    *_, record, verdict = [e["note"] for e in memory.read_events(root, stage="profile")]
    assert verdict == "detect verdict ecosystem=npm ecosystem=python filled=" + ",".join(   # U2, after the record
        f"{k}:npm:{cli.profile._short(v)}" for k, v in (("build", "npm run build"), ("format", "npm run format:check"),
                                                        ("lint", "npm run lint"), ("test", "npm test"),
                                                        ("typecheck", "npm run typecheck"))) + " empty=-"
    keys = {p.split(":")[0] for p in record.split("=", 1)[1].split(",")}
    assert keys and keys <= set(cli.profile.DETECTABLE)
    assert set(cli.profile._detected(root)) <= set(cli.profile.DETECTABLE)
    assert gate.run(root) == []


def test_a_base_branch_detect_filled_later_holds_in_a_clone_on_another_branch(late_repo, tmp_path, git):
    """`_producible`: a recorded `main` counts where `main` exists, though the clone detects another branch."""
    assert cli.main(["--root", str(late_repo), "profile", "detect"]) == 0
    notes = [e["note"] for e in memory.read_events(late_repo, stage="profile")]
    assert "base_branch:" in notes[-2]
    assert notes[-1] == f"detect verdict ecosystem=make filled=test:make:{cli.profile._short('make test')} empty=-"   # U2
    git(late_repo, "add", "-A")
    git(late_repo, "commit", "-q", "-m", "detect")
    git(late_repo, "switch", "-q", "-c", "feature/x")          # the clone's origin/HEAD is this branch
    git(tmp_path, "clone", "-q", str(late_repo), "late-clone-2")
    clone = tmp_path / "late-clone-2"
    assert cli.profile._detected(clone)["base_branch"][0] == "feature/x"
    assert gate.run(clone) == []


def test_a_command_detect_filled_later_and_then_removed_fails_the_gate(late_repo):
    """`_producible` allows the command detected today, so the later record holds it like the baseline."""
    assert cli.main(["--root", str(late_repo), "profile", "detect"]) == 0
    edit(late_repo, lambda c: c["commands"].pop("test"))
    assert any("last recorded" in e and "commands.test" in e for e in gate.run(late_repo))


def test_a_forged_detect_record_cannot_name_a_default_branch_that_does_not_exist(tmp_path, git):
    """`_producible` counts `main`, `master` or `develop` only where that branch exists in this checkout."""
    root = tmp_path / "nodevelop"
    root.mkdir()
    git(root, "init", "-q", "-b", "trunk")
    git(root, "commit", "-q", "--allow-empty", "-m", "init")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    edit(root, lambda c: c.update(base_branch="develop"))
    forge_detect(root, "base_branch", "develop")
    assert any("last recorded" in e and "base_branch" in e for e in gate.run(root))


def test_a_detect_record_with_no_policy_on_record_is_ignored_not_a_crash(tmp_path, git):
    """`_recorded`: in a repository older than the policy check (no baseline) a detect record adds nothing."""
    git(tmp_path, "init", "-q", "-b", "main")
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    (tmp_path / "nu-sdlc" / ".ledger" / "events.jsonl").write_text("")      # as before the baseline existed
    forge_detect(tmp_path, "integration", "pr")
    assert cli.profile.policy_problems(tmp_path) == []
