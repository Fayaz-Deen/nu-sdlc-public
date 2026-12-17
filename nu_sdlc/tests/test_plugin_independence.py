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


def test_no_module_imports_or_requires_savvy_flow():
    # savvy-flow is named only where install writes or reports its settings entry, and its worker
    # names only in hooks.FLOW_WORKERS (scan and the run hook import that constant); no module imports
    # the plugin or calls its agents, and the CLI runs whether it is enabled or not
    for p in (REPO / "nu_sdlc").rglob("*.py"):
        if "tests" in p.parts:
            continue
        text = p.read_text()
        if p.name in ("hooks.py", "install.py", "cli.py"):
            assert not re.search(r"import\s+savvy", text), p.name
            workers = [m.start() for m in re.finditer(r"savvy-flow:savvy", text)]
            if p.name == "hooks.py":
                block = text[text.index("FLOW_WORKERS = ("):]
                block = block[:block.index(")") + 1]
                assert len(workers) == block.count("savvy-flow:savvy") == len(hooks.FLOW_WORKERS) == 5
            else:
                assert workers == [], p.name
            continue
        assert "savvy" not in text, p.name


@pytest.mark.parametrize("plugins", [{"savvy-flow@claude-kit": False}, {"savvy-flow@claude-kit": True}])
def test_status_and_next_work_whatever_the_flow_setting(root_with_settings, plugins):
    root = root_with_settings(plugins)
    assert cli.main(["--root", str(root), "status"]) in (0, 1)
    assert cli.main(["--root", str(root), "gate"]) == 0


STAGES = REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "stages"


@pytest.mark.parametrize("doc", ["10-implementation.md", "run-parallel.md", "quick.md", "hotfix.md"])
def test_implementation_docs_offer_savvy_flow_but_never_a_review_verdict(doc):
    text = " ".join((STAGES / doc).read_text().split())
    assert "savvy-flow" in text, doc
    assert re.search(r"never delegate a review verdict|delegate a review verdict to a savvy worker", text), doc


def test_stage_10_keeps_the_worker_away_from_state_and_skips_without_the_plugin():
    text = " ".join((STAGES / "10-implementation.md").read_text().split())
    para = text[text.index("savvy-flow workers"):]
    for needle in ("`nu-developer`, not the specialists, may hand", "`nu-sdlc install --flow`",
                   "self-contained brief", "reviews every returned diff", "The commit and the evidence stay with the Stage 10 seats",
                   "never stages `nu-sdlc/` or `.claude/`", "never pushes", "skip this silently",
                   "Specialists do not start workers"):
        assert needle in para, needle


@pytest.mark.parametrize("doc", ["run-parallel.md", "quick.md", "hotfix.md"])
def test_short_path_docs_say_only_nu_developer_starts_a_worker(doc):
    text = " ".join((STAGES / doc).read_text().split())
    para = text[text.index("savvy-flow workers"):][:600]
    assert "`nu-developer`" in para and "Stage 10 seats" in para, doc
    assert "the specialist reviews" not in para and "a specialist may hand" not in para, doc


def test_reviewers_do_not_delegate_to_savvy_workers():
    text = " ".join((STAGES / "11-verification.md").read_text().split())
    assert "No reviewer delegates its verdict to a savvy-flow worker" in text
    for p in (REPO / "agents").glob("nu-*.md"):
        body = " ".join(p.read_text().split())
        if "savvy" not in body:
            continue
        # only nu-developer starts workers; an engineer seat (a leaf agent) only says it does not
        assert p.stem == "nu-developer" or p.stem.endswith("-engineer"), p.name
        if p.stem == "nu-developer":
            assert "no review verdict is ever delegated" in body and "you, not the specialists" in body
        else:
            assert "you do not start workers; `nu-developer` may." in body, p.name
            assert "self-contained brief" not in body and "savvy-light" not in body, p.name


@pytest.fixture
def root_with_settings(tmp_path):
    def make(plugins):
        assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
        s = tmp_path / ".claude" / "settings.json"
        s.parent.mkdir(exist_ok=True)
        s.write_text(json.dumps({} if plugins is None else {"enabledPlugins": plugins}))
        return tmp_path
    return make
