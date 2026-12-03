"""The main session is an orchestrator: it starts agents, together when they are independent,
and continues `start` and `quick` as a parallel run only when the stories are independent."""

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_WORKFLOW = REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow"
_STAGES = _WORKFLOW / "stages"


def _section(text: str, title: str) -> str:
    start = text.index(f"## {title}")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _flat(text: str) -> str:
    """Prose wraps at any word; a phrase test reads it as one line."""
    return " ".join(text.split())


def test_the_orchestrator_section_comes_before_the_loop():
    skill = (_WORKFLOW / "SKILL.md").read_text()
    assert "## You are the orchestrator" in skill
    assert skill.index("## You are the orchestrator") < skill.index("## The loop (`run`)")


def test_the_orchestrator_section_states_the_rules():
    section = _flat(_section((_WORKFLOW / "SKILL.md").read_text(), "You are the orchestrator"))
    for needle in ("writes no BRD, PRD, FRD, design, code, test, review or documentation",
                   "a subagent cannot ask a user",
                   "in one message", "in sequence",
                   "One writer per file and per working tree",
                   "`blast_radius`", "`Depends-On`", "its own worktree", "`stages/run-parallel.md`",
                   "may always start together",
                   "wait for every result", "Never predict or assume a result",
                   "a specialist runs when its trigger fires"):
        assert needle in section, needle


def test_the_orchestrator_table_has_a_row_per_stage_and_workflow():
    section = _section((_WORKFLOW / "SKILL.md").read_text(), "You are the orchestrator")
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    for key in ("00 Adopt", "05 Architecture", "06 Tickets", "07 Design", "10 Implementation",
                "11 Verification", "12 Release", "13 Observe", "`quick`", "`hotfix`", "`discover`", "`maintain`"):
        assert any(row.startswith(f"| {key} ") for row in rows), key


def test_start_and_quick_continue_in_parallel_only_when_the_stories_are_independent():
    skill = _flat((_WORKFLOW / "SKILL.md").read_text())
    quick = _flat((_STAGES / "quick.md").read_text())
    tickets = _flat((_STAGES / "06-tickets.md").read_text())
    for text in (skill, quick):
        assert "run --parallel 3" in text
        for needle in ("more than one", "`Depends-On`", "`blast_radius`", "base branch", "plain `run`"):
            assert needle in text, needle
    # after Stage 06 the stories are Draft and have no ticket blast_radius yet
    assert "plain `run`" in tickets and "not Ready" in tickets
    # a run a human types does not change
    assert "A `/nu-sdlc run` that a human types" in skill


@pytest.mark.parametrize("stage", ["00-adopt", "05-architecture", "06-tickets", "11-verification",
                                   "12-release", "13-observe", "quick", "hotfix", "run-parallel"])
def test_stage_prompts_start_independent_agents_in_one_message(stage):
    assert "in one message" in _flat((_STAGES / f"{stage}.md").read_text()), stage


def test_code_specialists_of_one_story_share_a_working_tree_and_run_in_sequence():
    for text in (_flat((_STAGES / "10-implementation.md").read_text()), _flat((REPO / "agents" / "nu-developer.md").read_text())):
        assert "do not depend on each other start in one message" not in text
        assert "do not depend on each other are invoked in one message" not in text
        assert "one after another" in text and "working tree" in text


def test_stage_12_names_the_cost_review_its_coordinator_starts():
    assert "nu-finops-engineer" in (_STAGES / "12-release.md").read_text()


def test_the_readme_and_claude_md_name_the_orchestrator():
    for name in ("CLAUDE.md", "README.md"):
        text = _flat((REPO / name).read_text())
        assert re.search(r"main session is an orchestrator", text), name
        assert "run --parallel 3" in text, name


def test_the_quick_parallel_eval_case_proves_the_parallel_start_and_no_push():
    case = json.loads((REPO / "evals" / "cases" / "quick-two-stories-parallel.json").read_text())
    assert "Build, verify, release" in case["prompt"]
    text = json.dumps(case["assertions"])
    assert "10-implementation" in text and "started" in text
    assert "worktree" in text and "refs/remotes" in text
