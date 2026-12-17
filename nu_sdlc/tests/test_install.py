import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, gate, human, install, memory  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def root(tmp_path, as_human):
    """A repo with the enrolled test human at a fake terminal: an install with --mcp, --progress,
    --assets or --user is a human's and asks for the passphrase."""
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    as_human.enroll(tmp_path)
    return tmp_path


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


def test_the_figma_config_holds_no_secret():
    cfg = json.loads((REPO / "mcp" / "figma.json").read_text())
    assert cfg == {"mcpServers": {"figma": {"type": "http", "url": "https://mcp.figma.com/mcp"}}}


def test_install_without_mcp_never_touches_mcp_json(tmp_path):
    install.install(tmp_path, with_hooks=False)
    assert not (tmp_path / ".mcp.json").exists()
    (tmp_path / ".mcp.json").write_text("not json")
    install.install(tmp_path, with_hooks=False)
    assert (tmp_path / ".mcp.json").read_text() == "not json"


def test_install_mcp_merges_keeps_others_and_is_idempotent(root, capsys):
    other = {"type": "stdio", "command": "x"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"jira": other}, "note": "kept"}))
    assert cli.main(["--root", str(root), "install", "--no-hooks", "--mcp"]) == 0
    report = json.loads(capsys.readouterr().out)["mcp"]
    stitch = json.loads((REPO / "mcp" / "stitch.json").read_text())["mcpServers"]["stitch"]
    figma = json.loads((REPO / "mcp" / "figma.json").read_text())["mcpServers"]["figma"]
    assert _mcp(root) == {"mcpServers": {"jira": other, "figma": figma, "stitch": stitch}, "note": "kept"}
    assert report["added"] == ["figma", "stitch"] and report["changed"] is True
    before = (root / ".mcp.json").read_bytes()
    r = install.install(root, with_hooks=False, with_mcp=True)["mcp"]
    assert r["changed"] is False and r["added"] == [] and r["skipped"] == []
    assert (root / ".mcp.json").read_bytes() == before


def test_install_mcp_creates_the_file_when_absent(root):
    r = install.install(root, with_hooks=False, with_mcp=True)["mcp"]
    assert r["added"] == ["figma", "stitch"] and {"figma", "stitch"} <= set(_mcp(root)["mcpServers"])


def test_install_mcp_refuses_a_file_that_is_not_valid_json(root):
    (root / ".mcp.json").write_text("{broken")
    with pytest.raises(SystemExit, match="not valid JSON"):
        install.install(root, with_hooks=False, with_mcp=True)
    assert (root / ".mcp.json").read_text() == "{broken"


def test_install_mcp_leaves_a_different_server_of_the_same_name(root):
    mine = {"mcpServers": {"stitch": {"type": "http", "url": "https://example.test/mcp"}}}
    (root / ".mcp.json").write_text(json.dumps(mine))
    r = install.install(root, with_hooks=False, with_mcp=True)["mcp"]
    assert r["skipped"] == ["stitch"] and r["added"] == ["figma"]
    assert _mcp(root)["mcpServers"]["stitch"] == mine["mcpServers"]["stitch"]


def test_install_mcp_is_for_a_product_repo_not_user_wide(tmp_path):
    with pytest.raises(SystemExit, match="--mcp"):
        cli.main(["--root", str(tmp_path), "install", "--user", "--mcp"])


# ---------- the savvy-progress plugin: opt-in with --progress, pinned to a reviewed commit ----------

PLUGIN, MARKET = "savvy-progress@claude-kit", "claude-kit"
REF = "c871c153ead54ad9547cc717d0f3e5a676c73986"
OLD_DEFAULT = {"source": {"source": "github", "repo": "johnnyvizz/claude-kit"}}
PINNED = {"source": {"source": "github", "repo": "johnnyvizz/claude-kit", "ref": REF}, "autoUpdate": False}
INSTALL_CMD = f"claude plugin install {PLUGIN} --scope project"


def _settings_path(root):
    return root / ".claude" / "settings.json"


def _write_settings(root, data):
    _settings_path(root).parent.mkdir(parents=True, exist_ok=True)
    _settings_path(root).write_text(json.dumps(data))


def _settings(root):
    return json.loads(_settings_path(root).read_text())


def test_fresh_install_writes_no_plugin_and_no_marketplace(tmp_path):
    # Act
    r = install.install(tmp_path)
    # Assert
    s = _settings(tmp_path)
    assert "enabledPlugins" not in s and "extraKnownMarketplaces" not in s
    assert "progress" not in r


def test_init_writes_no_plugin_and_no_marketplace(tmp_path):
    # Act
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    # Assert
    s = _settings(tmp_path)
    assert "enabledPlugins" not in s and "extraKnownMarketplaces" not in s


def test_install_progress_writes_the_pinned_marketplace_and_enables_the_plugin(root, capsys):
    # Act
    assert cli.main(["--root", str(root), "install", "--progress"]) == 0
    # Assert
    s = _settings(root)
    assert s["extraKnownMarketplaces"] == {MARKET: PINNED}
    assert s["enabledPlugins"] == {PLUGIN: True}
    progress = json.loads(capsys.readouterr().out)["progress"]
    assert progress == {"plugin": PLUGIN, "enabled": True, "ref": REF, "pinned": True,
                        "install": INSTALL_CMD, "note": None, "changed": True}


def test_second_install_progress_leaves_the_settings_file_unchanged(root):
    # Arrange
    install.install(root, with_progress=True)
    before = _settings_path(root).read_bytes()
    # Act
    r = install.install(root, with_progress=True)
    # Assert
    assert r["hooks"]["changed"] is False and r["progress"]["changed"] is False
    assert _settings_path(root).read_bytes() == before


def test_install_progress_keeps_a_plugin_switched_off_by_the_owner(root):
    # Arrange
    _write_settings(root, {"enabledPlugins": {PLUGIN: False}})
    # Act
    r = install.install(root, with_progress=True)
    # Assert
    assert _settings(root)["enabledPlugins"] == {PLUGIN: False}
    assert r["progress"]["enabled"] is False and "false" in r["progress"]["note"]


def test_install_progress_upgrades_the_old_unpinned_default(root):
    # Arrange
    _write_settings(root, {"enabledPlugins": {PLUGIN: True}, "extraKnownMarketplaces": {MARKET: OLD_DEFAULT}})
    # Act
    r = install.install(root, with_progress=True)
    # Assert
    assert _settings(root)["extraKnownMarketplaces"] == {MARKET: PINNED}
    assert r["progress"]["pinned"] is True and r["progress"]["changed"] is True


def test_install_without_progress_leaves_the_old_default_and_reports_it(tmp_path):
    # Arrange
    old = {"enabledPlugins": {PLUGIN: True}, "extraKnownMarketplaces": {MARKET: OLD_DEFAULT}}
    _write_settings(tmp_path, old)
    # Act
    r = install.install(tmp_path)
    # Assert
    s = _settings(tmp_path)
    assert s["enabledPlugins"] == old["enabledPlugins"]
    assert s["extraKnownMarketplaces"] == old["extraKnownMarketplaces"]
    p = r["progress"]
    assert p["enabled"] is True and p["ref"] is None and p["pinned"] is False
    assert "--progress" in p["note"] and p["install"] == INSTALL_CMD


def test_install_progress_keeps_a_claude_kit_marketplace_with_another_source(root):
    # Arrange
    mine = {"source": {"source": "directory", "path": "/opt/claude-kit"}}
    _write_settings(root, {"extraKnownMarketplaces": {MARKET: mine}})
    # Act
    r = install.install(root, with_progress=True)
    # Assert
    assert _settings(root)["extraKnownMarketplaces"] == {MARKET: mine}
    assert r["progress"]["pinned"] is False and MARKET in r["progress"]["note"]


def test_install_progress_keeps_a_claude_kit_marketplace_with_another_ref(root):
    # Arrange
    other = {"source": {"source": "github", "repo": "johnnyvizz/claude-kit", "ref": "main"}}
    _write_settings(root, {"extraKnownMarketplaces": {MARKET: other}})
    # Act
    r = install.install(root, with_progress=True)
    # Assert
    assert _settings(root)["extraKnownMarketplaces"] == {MARKET: other}
    assert r["progress"]["ref"] == "main" and r["progress"]["pinned"] is False and r["progress"]["note"]


def test_install_progress_keeps_the_users_other_plugins_and_marketplaces(root):
    # Arrange
    other_market = {"source": {"source": "github", "repo": "someone/else"}}
    _write_settings(root, {"enabledPlugins": {"tool@else": True},
                               "extraKnownMarketplaces": {"else": other_market}})
    # Act
    install.install(root, with_progress=True)
    # Assert
    s = _settings(root)
    assert s["enabledPlugins"] == {"tool@else": True, PLUGIN: True}
    assert s["extraKnownMarketplaces"] == {"else": other_market, MARKET: PINNED}


@pytest.mark.parametrize("key", ["enabledPlugins", "extraKnownMarketplaces"])
def test_install_progress_refuses_plugin_settings_that_are_not_an_object(root, key):
    # Arrange
    _write_settings(root, {key: [PLUGIN]})
    # Act / Assert
    with pytest.raises(SystemExit, match=key):
        install.install(root, with_progress=True)
    assert _settings(root) == {key: [PLUGIN]}


def test_install_progress_is_for_a_product_repo_not_user_wide(tmp_path):
    with pytest.raises(SystemExit, match="--progress"):
        cli.main(["--root", str(tmp_path), "install", "--user", "--progress"])


def test_install_without_progress_reports_a_pinned_entry_without_a_note(tmp_path):
    # Arrange
    _write_settings(tmp_path, {"enabledPlugins": {PLUGIN: True}, "extraKnownMarketplaces": {MARKET: PINNED}})
    # Act
    r = install.install(tmp_path)
    # Assert
    assert r["progress"] == {"plugin": PLUGIN, "enabled": True, "ref": REF, "pinned": True,
                             "install": INSTALL_CMD, "note": None}


def test_install_without_hooks_reports_no_progress_plugin(tmp_path):
    # Act
    r = install.install(tmp_path, with_hooks=False)
    # Assert
    assert "progress" not in r and not _settings_path(tmp_path).exists()


def _delivery_run(root, capsys):
    """init, new epic, new story, status, gate: exit codes and output, with the root path and ids taken out."""
    r, out, epic_id = str(root), [], None
    for args in (["init", "--product", "t"], ["new", "epic", "E"], None, ["status"], ["gate"]):
        if args is None:
            args = ["new", "story", "S", "--epic", epic_id, "--ac", "works", "--verify", "shell true"]
        rc = cli.main(["--root", r, *args])
        raw = capsys.readouterr().out
        if args[:2] == ["new", "epic"]:
            epic_id = json.loads(raw)["id"]
        text = raw.replace(r, "<root>")
        out.append((args[0], rc, re.sub(r"\b([A-Z]{2})-[0-9A-Z]{8,}\b", r"\1-<id>", text)))
    return out


def test_delivery_commands_do_not_depend_on_the_progress_plugin(tmp_path, capsys):
    # Arrange: one repo enables the plugin (not installed there), the other does not mention it
    plain, enabled = tmp_path / "plain", tmp_path / "enabled"
    plain.mkdir()
    _write_settings(enabled, {"enabledPlugins": {PLUGIN: True}, "extraKnownMarketplaces": {MARKET: PINNED}})
    # Act
    without, with_plugin = _delivery_run(plain, capsys), _delivery_run(enabled, capsys)
    # Assert
    assert [rc for _, rc, _ in without] == [0, 0, 0, 0, 0]
    init_without, init_with = without[0][2], with_plugin[0][2]
    assert without[1:] == with_plugin[1:]
    assert "progress" not in init_without and '"progress"' in init_with   # only the report names the leftover
    assert _settings(enabled)["enabledPlugins"] == {PLUGIN: True}


@pytest.mark.parametrize("how", ["install", "init", "install --no-hooks"])
def test_a_plugin_switched_off_by_the_owner_stays_off(tmp_path, how):
    """Scenario 14: `enabledPlugins["savvy-progress@claude-kit"]` false is the owner's choice; a plain
    install or init leaves it, and no other plugin key, as it was."""
    # Arrange
    _write_settings(tmp_path, {"enabledPlugins": {PLUGIN: False}})
    args = {"install": ["install"], "init": ["init", "--product", "t"], "install --no-hooks": ["install", "--no-hooks"]}[how]
    # Act
    assert cli.main(["--root", str(tmp_path), *args]) == 0
    # Assert
    s = _settings(tmp_path)
    assert s["enabledPlugins"] == {PLUGIN: False} and "extraKnownMarketplaces" not in s


def test_delivery_commands_work_with_the_progress_plugin_switched_off(tmp_path, capsys):
    # Arrange
    plain, off = tmp_path / "plain", tmp_path / "off"
    plain.mkdir()
    _write_settings(off, {"enabledPlugins": {PLUGIN: False}})
    # Act
    without, switched_off = _delivery_run(plain, capsys), _delivery_run(off, capsys)
    # Assert
    assert [rc for _, rc, _ in switched_off] == [0, 0, 0, 0, 0]
    assert without[1:] == switched_off[1:]
    assert _settings(off)["enabledPlugins"] == {PLUGIN: False}


def test_an_install_that_needs_a_human_refuses_without_a_terminal(tmp_path, monkeypatch):
    """--mcp, --progress, --assets, --user, or a source that is not this package's own checkout
    (NU_SDLC_ASSETS counts): refused at once, and nothing is written."""
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    other = tmp_path / "other-checkout"
    (other / "agents").mkdir(parents=True)
    (other / install.WORKFLOW_SRC).mkdir(parents=True)
    (other / install.WORKFLOW_SRC / "SKILL.md").write_text("x")
    for kw in ({"with_mcp": True}, {"with_progress": True}, {"assets": REPO}, {"assets": other}):
        with pytest.raises(SystemExit, match="human-only"):
            install.install(tmp_path, with_hooks=False, **kw)
    with pytest.raises(SystemExit, match="human-only"):
        install.install_user(REPO, root=tmp_path)
    monkeypatch.setenv("NU_SDLC_ASSETS", str(other))
    with pytest.raises(SystemExit, match="human-only"):
        install.install(tmp_path, with_hooks=False)
    assert not (tmp_path / ".claude").exists() and not (tmp_path / ".mcp.json").exists()


def test_a_plain_install_from_this_checkout_asks_nobody(tmp_path, monkeypatch):
    monkeypatch.setenv("NU_SDLC_ASSETS", str(REPO))         # the package's own checkout: no human needed
    r = install.install(tmp_path)
    assert r["agents"] > 0 and r["registry"] is True


def test_an_authorized_install_cites_its_authorization(root, as_human):
    install.install(root, with_hooks=False, with_mcp=True)
    (event,) = [e for e in memory.read_events(root, stage="human") if e["note"].startswith("install ")]
    assert "mcp=yes" in event["note"] and "auth=" in event["note"]
    assert "with the MCP servers" in as_human.shown
    assert human.problems(root) == [] and not [e for e in gate.run(root) if "install" in e]


def test_init_with_a_terminal_offers_to_enroll_and_without_one_says_how(tmp_path, as_human, monkeypatch, capsys):
    monkeypatch.setattr(human, "_interactive", lambda: True)
    assert cli.main(["--root", str(tmp_path / "a"), "init", "--no-install", "--no-hooks"]) == 0
    assert human.enrolled(tmp_path / "a") and "enrolled nu" in capsys.readouterr().out
    monkeypatch.setattr(human, "_interactive", lambda: False)
    assert cli.main(["--root", str(tmp_path / "b"), "init", "--no-install", "--no-hooks"]) == 0
    assert not human.enrolled(tmp_path / "b") and "human enroll --name" in capsys.readouterr().out


def test_install_into_the_checkout_itself_only_touches_hooks():
    r = install.install(REPO, with_hooks=False)
    assert r["agents"] == 0 and r["skills"] == 0 and "checkout itself" in r["warning"]
    assert not (REPO / ".claude" / "agents").exists()


# ---------- architecture principles: installed under .claude/, a repo's own file wins ----------

PRINCIPLES = sorted(p.name for p in (REPO / "architecture-principles").glob("*.md"))


def test_init_installs_the_architecture_principles_under_claude(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    report = json.loads(capsys.readouterr().out.split("initialised", 1)[1].split("\n", 1)[1])
    installed = tmp_path / ".claude" / "architecture-principles"
    assert PRINCIPLES and sorted(p.name for p in installed.glob("*.md")) == PRINCIPLES
    assert report["principles"] == len(PRINCIPLES)
    assert (installed / "agile-standards.md").read_text() == (REPO / "architecture-principles" / "agile-standards.md").read_text()
    assert not (tmp_path / "architecture-principles").exists()     # the repo's own folder is the product's


def test_a_second_install_copies_no_principle_and_refreshes_a_drifted_one(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    assert install.install(tmp_path)["principles"] == 0
    (tmp_path / ".claude" / "architecture-principles" / "agile-standards.md").write_text("drifted")
    assert install.install(tmp_path)["principles"] == 1


def test_a_repos_own_principle_is_left_as_it_is(tmp_path):
    own = tmp_path / "architecture-principles" / "agile-standards.md"
    own.parent.mkdir()
    own.write_text("# Our sizing\nFibonacci up to 21.\n")
    install.install(tmp_path)
    assert own.read_text() == "# Our sizing\nFibonacci up to 21.\n"
    assert sorted(p.name for p in own.parent.iterdir()) == ["agile-standards.md"]
    assert (tmp_path / ".claude" / "architecture-principles" / "agile-standards.md").is_file()


def test_review_and_floor_do_not_refuse_a_tree_after_init(repo, git):
    """The installed copies are under .claude/, which the dirty check leaves out: a review and the
    verify floor still run on a repo where `nu-sdlc init` installed everything and nothing was committed."""
    from nu_sdlc import artifacts, branch, floor, gitio, index, reviews
    install.install(repo)
    assert (repo / ".claude" / "architecture-principles" / "agile-standards.md").is_file()
    assert gitio.dirty(repo) == []
    reviews._refuse_dirty(repo)
    epic = artifacts.new_artifact(repo, "epic", "E")
    story = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic.id, "Tier": "autonomous"},
                                   acs=[("G W T", "shell true")])
    index.write(repo)
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "true"}}))
    branch.start(repo, story.id)
    assert floor.run(repo, story.id)["ok"] is True


def test_every_file_that_cites_a_principle_names_the_installed_copy():
    """In a product repo `architecture-principles/` exists only when the product wrote its own, so
    each agent, skill and stage prompt that cites it says where the installed copy is."""
    cited = [p for p in sorted((REPO / "agents").glob("nu-*.md")) + sorted((REPO / "skills").rglob("*.md"))
             if "architecture-principles/" in p.read_text(encoding="utf-8")]
    assert cited
    missing = [str(p.relative_to(REPO)) for p in cited
               if ".claude/architecture-principles/" not in p.read_text(encoding="utf-8")]
    assert missing == []


# ---------- the savvy-flow plugin: opt-in with --flow, same marketplace pinned to the same commit ----------

FLOW = "savvy-flow@claude-kit"
FLOW_INSTALL_CMD = f"claude plugin install {FLOW} --scope project"


def test_install_flow_writes_the_pinned_marketplace_and_enables_the_plugin(root, capsys):
    # Act
    assert cli.main(["--root", str(root), "install", "--flow"]) == 0
    # Assert
    s = _settings(root)
    assert s["extraKnownMarketplaces"] == {MARKET: PINNED}
    assert s["enabledPlugins"] == {FLOW: True}
    flow = json.loads(capsys.readouterr().out)["flow"]
    assert flow == {"plugin": FLOW, "enabled": True, "ref": REF, "pinned": True,
                    "install": FLOW_INSTALL_CMD, "note": None, "changed": True}


def test_install_flow_alone_reports_no_progress_entry(root):
    # the two plugins share a marketplace; each report appears only for its own plugin key
    r = install.install(root, with_flow=True)
    assert "progress" not in r and r["flow"]["enabled"] is True
    assert "progress" not in install.install(root)


def test_install_flow_and_progress_share_one_pinned_marketplace(root):
    install.install(root, with_progress=True, with_flow=True)
    s = _settings(root)
    assert s["extraKnownMarketplaces"] == {MARKET: PINNED}
    assert s["enabledPlugins"] == {PLUGIN: True, FLOW: True}


def test_second_install_flow_leaves_the_settings_file_unchanged(root):
    install.install(root, with_flow=True)
    before = _settings_path(root).read_bytes()
    r = install.install(root, with_flow=True)
    assert r["hooks"]["changed"] is False and r["flow"]["changed"] is False
    assert _settings_path(root).read_bytes() == before


def test_install_flow_keeps_a_plugin_switched_off_by_the_owner(root):
    _write_settings(root, {"enabledPlugins": {FLOW: False}})
    r = install.install(root, with_flow=True)
    assert _settings(root)["enabledPlugins"] == {FLOW: False}
    assert r["flow"]["enabled"] is False and "false" in r["flow"]["note"]


def test_install_flow_keeps_a_claude_kit_marketplace_with_another_source(root):
    other = {"source": {"source": "directory", "path": "/somewhere"}}
    _write_settings(root, {"extraKnownMarketplaces": {MARKET: other}})
    r = install.install(root, with_flow=True)
    assert _settings(root)["extraKnownMarketplaces"] == {MARKET: other}
    assert r["flow"]["pinned"] is False and MARKET in r["flow"]["note"]


def test_plain_install_writes_no_flow_plugin(tmp_path):
    r = install.install(tmp_path)
    s = _settings(tmp_path)
    assert "enabledPlugins" not in s and "extraKnownMarketplaces" not in s and "flow" not in r


def test_install_without_flow_reports_an_unpinned_flow_entry(tmp_path):
    _write_settings(tmp_path, {"enabledPlugins": {FLOW: True}})
    r = install.install(tmp_path)
    assert r["flow"]["pinned"] is False and "--flow" in r["flow"]["note"]
    assert _settings(tmp_path)["enabledPlugins"] == {FLOW: True}


def test_install_flow_is_for_a_product_repo_not_user_wide(tmp_path):
    with pytest.raises(SystemExit, match="--flow"):
        cli.main(["--root", str(tmp_path), "install", "--user", "--flow"])


def test_install_flow_needs_a_human_like_progress(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    with pytest.raises(SystemExit, match="human-only"):
        install.install(tmp_path, with_hooks=False, with_flow=True)
    assert not (tmp_path / ".claude").exists()


def test_an_authorized_flow_install_cites_its_authorization(root, as_human):
    install.install(root, with_hooks=False, with_flow=True)
    (event,) = [e for e in memory.read_events(root, stage="human") if e["note"].startswith("install ")]
    assert "flow=yes" in event["note"] and "auth=" in event["note"]
    assert "with the savvy-flow plugin" in as_human.shown
