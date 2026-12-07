"""The savvy-progress plugin is optional: the CLI never calls it, works with it absent, switched off or
broken, and the workflow skill treats a failed progress call as nothing."""
import json
import re
from pathlib import Path

import pytest

from nu_sdlc import cli, hooks

REPO = Path(__file__).resolve().parents[2]


def test_no_module_calls_the_plugin():
    # the plugin is named only where install writes or reports its settings entry
    for p in (REPO / "nu_sdlc").glob("*.py"):
        text = p.read_text()
        if p.name in ("hooks.py", "install.py", "cli.py"):
            assert "mcp__savvy" not in text, p.name
            continue
        assert "savvy" not in text, p.name


@pytest.mark.parametrize("plugins", [None, {"savvy-progress@claude-kit": False}, {"savvy-progress@claude-kit": True}])
def test_status_and_next_work_whatever_the_plugin_setting(root_with_settings, plugins, capsys):
    root = root_with_settings(plugins)
    assert cli.main(["--root", str(root), "status"]) in (0, 1)
    assert cli.main(["--root", str(root), "next"]) in (0, 4)          # 4: nothing to do
    assert cli.main(["--root", str(root), "gate"]) == 0


def test_an_unpinned_enabled_plugin_is_reported_not_trusted(root_with_settings):
    root = root_with_settings({"savvy-progress@claude-kit": True})
    rep = hooks.progress_report(root / ".claude" / "settings.json")
    assert rep["pinned"] is False and "not pinned" in rep["note"]


def test_the_skill_says_a_failed_progress_call_changes_nothing():
    text = (REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "SKILL.md").read_text()
    para = text[text.index("Show progress"):][:900]
    assert re.search(r"not in your tool list|absent|fails", para), para


@pytest.fixture
def root_with_settings(tmp_path):
    def make(plugins):
        assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
        s = tmp_path / ".claude" / "settings.json"
        s.parent.mkdir(exist_ok=True)
        s.write_text(json.dumps({} if plugins is None else {"enabledPlugins": plugins}))
        return tmp_path
    return make
