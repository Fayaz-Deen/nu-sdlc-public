import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, install  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def test_assets_root_is_this_checkout():
    assert install.assets_root() == REPO


def test_init_installs_agents_skills_registry_hooks(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    report = json.loads(capsys.readouterr().out.split("initialised", 1)[1].split("\n", 1)[1])
    agents = sorted(p.name for p in (tmp_path / ".claude" / "agents").glob("nu-*.md"))
    assert agents == sorted(p.name for p in (REPO / "agents").glob("nu-*.md"))
    assert (tmp_path / ".claude" / "skills" / "nu-sdlc" / "SKILL.md").is_file()
    assert (tmp_path / ".claude" / "skills" / "nu-sdlc" / "stages" / "11-verification.md").is_file()
    assert (tmp_path / ".claude" / "skills" / "nu-skill-ears" / "SKILL.md").is_file()
    assert (tmp_path / "nu-sdlc" / "stage-registry.json").is_file()
    assert (tmp_path / ".claude" / "settings.json").is_file()
    assert report["agents"] == len(agents) and report["registry"] is True and report["hooks"]["changed"] is True


def test_install_is_idempotent_and_refreshes_only_changed(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    r = install.install(tmp_path)
    assert r["agents"] == 0 and r["skills"] == 0 and r["registry"] is False and r["hooks"]["changed"] is False
    (tmp_path / ".claude" / "agents" / "nu-architect.md").write_text("drifted")
    r = install.install(tmp_path)
    assert r["agents"] == 1
    assert (tmp_path / ".claude" / "agents" / "nu-architect.md").read_text() == (REPO / "agents" / "nu-architect.md").read_text()


def test_install_rejects_bad_assets_path(tmp_path):
    empty = tmp_path / "empty"; empty.mkdir()
    with pytest.raises(SystemExit):
        install.install(tmp_path, assets=empty)


def test_install_without_sources_warns_but_still_installs_hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "assets_root", lambda: None)   # a wheel install, no sources beside the package
    r = install.install(tmp_path)
    assert r["agents"] == 0 and "not installed" in r["warning"]
    assert r["hooks"]["changed"] is True and (tmp_path / ".claude" / "settings.json").is_file()
    assert not (tmp_path / ".claude" / "agents").exists()


# ---------- install --mcp: opt-in, because a design tool sends prompts to an outside service ----------

def _mcp(root):
    return json.loads((root / ".mcp.json").read_text())


def test_the_stitch_config_holds_no_key():
    cfg = json.loads((REPO / "mcp" / "stitch.json").read_text())
    assert cfg == {"mcpServers": {"stitch": {"type": "http", "url": "https://stitch.googleapis.com/mcp",
                                             "headers": {"X-Goog-Api-Key": "${STITCH_API_KEY}"}}}}


def test_install_without_mcp_never_touches_mcp_json(tmp_path):
    install.install(tmp_path, with_hooks=False)
    assert not (tmp_path / ".mcp.json").exists()
    (tmp_path / ".mcp.json").write_text("not json")
    install.install(tmp_path, with_hooks=False)
    assert (tmp_path / ".mcp.json").read_text() == "not json"


def test_install_mcp_merges_keeps_others_and_is_idempotent(tmp_path, capsys):
    other = {"type": "stdio", "command": "x"}
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {"jira": other}, "note": "kept"}))
    assert cli.main(["--root", str(tmp_path), "install", "--no-hooks", "--mcp"]) == 0
    report = json.loads(capsys.readouterr().out)["mcp"]
    stitch = json.loads((REPO / "mcp" / "stitch.json").read_text())["mcpServers"]["stitch"]
    assert _mcp(tmp_path) == {"mcpServers": {"jira": other, "stitch": stitch}, "note": "kept"}
    assert report["added"] == ["stitch"] and report["changed"] is True
    before = (tmp_path / ".mcp.json").read_bytes()
    r = install.install(tmp_path, with_hooks=False, with_mcp=True)["mcp"]
    assert r["changed"] is False and r["added"] == [] and r["skipped"] == []
    assert (tmp_path / ".mcp.json").read_bytes() == before


def test_install_mcp_creates_the_file_when_absent(tmp_path):
    r = install.install(tmp_path, with_hooks=False, with_mcp=True)["mcp"]
    assert r["added"] == ["stitch"] and "stitch" in _mcp(tmp_path)["mcpServers"]


def test_install_mcp_refuses_a_file_that_is_not_valid_json(tmp_path):
    (tmp_path / ".mcp.json").write_text("{broken")
    with pytest.raises(SystemExit, match="not valid JSON"):
        install.install(tmp_path, with_hooks=False, with_mcp=True)
    assert (tmp_path / ".mcp.json").read_text() == "{broken"


def test_install_mcp_leaves_a_different_server_of_the_same_name(tmp_path):
    mine = {"mcpServers": {"stitch": {"type": "http", "url": "https://example.test/mcp"}}}
    (tmp_path / ".mcp.json").write_text(json.dumps(mine))
    r = install.install(tmp_path, with_hooks=False, with_mcp=True)["mcp"]
    assert r["skipped"] == ["stitch"] and r["changed"] is False
    assert _mcp(tmp_path) == mine


def test_install_mcp_is_for_a_product_repo_not_user_wide(tmp_path):
    with pytest.raises(SystemExit, match="--mcp"):
        cli.main(["--root", str(tmp_path), "install", "--user", "--mcp"])


# ---------- the savvy-progress plugin is enabled in the settings file by default ----------

PLUGIN, MARKET = "savvy-progress@claude-kit", "claude-kit"
MARKET_SOURCE = {"source": {"source": "github", "repo": "johnnyvizz/claude-kit"}}


def _settings_path(root):
    return root / ".claude" / "settings.json"


def _write_settings(root, data):
    _settings_path(root).parent.mkdir(parents=True, exist_ok=True)
    _settings_path(root).write_text(json.dumps(data))


def _settings(root):
    return json.loads(_settings_path(root).read_text())


def test_fresh_install_enables_the_progress_plugin_and_its_marketplace(tmp_path):
    # Act
    install.install(tmp_path)
    # Assert
    s = _settings(tmp_path)
    assert s["enabledPlugins"] == {PLUGIN: True}
    assert s["extraKnownMarketplaces"] == {MARKET: MARKET_SOURCE}


def test_second_install_leaves_the_settings_file_unchanged(tmp_path):
    # Arrange
    install.install(tmp_path)
    before = _settings_path(tmp_path).read_bytes()
    # Act
    r = install.install(tmp_path)
    # Assert
    assert r["hooks"]["changed"] is False
    assert _settings_path(tmp_path).read_bytes() == before


def test_install_keeps_a_progress_plugin_switched_off_by_the_owner(tmp_path):
    # Arrange
    _write_settings(tmp_path, {"enabledPlugins": {PLUGIN: False}})
    # Act
    install.install(tmp_path)
    # Assert
    assert _settings(tmp_path)["enabledPlugins"] == {PLUGIN: False}


def test_install_keeps_a_claude_kit_marketplace_with_another_source(tmp_path):
    # Arrange
    mine = {"source": {"source": "directory", "path": "/opt/claude-kit"}}
    _write_settings(tmp_path, {"extraKnownMarketplaces": {MARKET: mine}})
    # Act
    install.install(tmp_path)
    # Assert
    assert _settings(tmp_path)["extraKnownMarketplaces"] == {MARKET: mine}


def test_install_keeps_the_users_other_plugins_and_marketplaces(tmp_path):
    # Arrange
    other_market = {"source": {"source": "github", "repo": "someone/else"}}
    _write_settings(tmp_path, {"enabledPlugins": {"tool@else": True},
                               "extraKnownMarketplaces": {"else": other_market}})
    # Act
    install.install(tmp_path)
    # Assert
    s = _settings(tmp_path)
    assert s["enabledPlugins"] == {"tool@else": True, PLUGIN: True}
    assert s["extraKnownMarketplaces"] == {"else": other_market, MARKET: MARKET_SOURCE}


@pytest.mark.parametrize("key", ["enabledPlugins", "extraKnownMarketplaces"])
def test_install_refuses_plugin_settings_that_are_not_an_object(tmp_path, key):
    # Arrange
    _write_settings(tmp_path, {key: [PLUGIN]})
    # Act / Assert
    with pytest.raises(SystemExit, match=key):
        install.install(tmp_path)
    assert _settings(tmp_path) == {key: [PLUGIN]}


def test_install_report_names_the_progress_plugin_and_its_install_command(tmp_path, capsys):
    # Act
    assert cli.main(["--root", str(tmp_path), "install"]) == 0
    # Assert
    progress = json.loads(capsys.readouterr().out)["progress"]
    assert progress == {"plugin": PLUGIN, "enabled": True,
                        "install": f"claude plugin install {PLUGIN} --scope project"}


def test_install_report_says_disabled_when_the_settings_file_says_false(tmp_path):
    # Arrange
    _write_settings(tmp_path, {"enabledPlugins": {PLUGIN: False}})
    # Act
    r = install.install(tmp_path)
    # Assert
    assert r["progress"]["enabled"] is False


def test_install_without_hooks_reports_no_progress_plugin(tmp_path):
    # Act
    r = install.install(tmp_path, with_hooks=False)
    # Assert
    assert "progress" not in r and not _settings_path(tmp_path).exists()


def test_install_into_the_checkout_itself_only_touches_hooks():
    r = install.install(REPO, with_hooks=False)
    assert r["agents"] == 0 and r["skills"] == 0 and "checkout itself" in r["warning"]
    assert not (REPO / ".claude" / "agents").exists()
