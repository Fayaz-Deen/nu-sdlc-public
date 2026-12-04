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
                   "`Blast-Radius`", "`parallel_groups`", "`nu-sdlc plan`", "`Depends-On`", "its own worktree",
                   "`stages/run-parallel.md`",
                   "may always start together",
                   "wait for every result", "Never predict or assume a result",
                   "a specialist runs when its trigger fires"):
        assert needle in section, needle


def test_the_orchestrator_shows_progress_only_when_the_tool_is_there():
    section = _flat(_section((_WORKFLOW / "SKILL.md").read_text(), "You are the orchestrator"))
    for needle in ("**Show progress.**", "`mcp__savvy-progress__progress`",
                   "exactly the `description` you give the Agent call",
                   "`finished: true`",
                   "no client name, no business data, no secret",
                   "When the tool is not in your tool list, skip this and say nothing about it",
                   "never a reason to stop, to ask the human or to install anything"):
        assert needle in section, needle
    assert section.index("**Wait, then check.**") < section.index("**Show progress.**")


@pytest.mark.parametrize("path", [_WORKFLOW / "SKILL.md", _STAGES / "run-parallel.md"])
def test_prompts_say_next_parallel_hands_out_one_group_per_call(path):
    assert "`nu-sdlc next --parallel` itself hands out only one group per call" in _flat(path.read_text())


@pytest.mark.parametrize("path", [_STAGES / "12-release.md", _STAGES / "run-parallel.md"])
def test_prompts_say_the_merge_conflict_route_clears_the_shell_verified_lines(path):
    assert ("the CLI moves the story to In Progress and clears its shell `Verified:` lines, "
            "so Stage 11 runs `verify run` again") in _flat(path.read_text())


def test_run_parallel_says_a_story_waits_for_the_paths_another_run_holds():
    text = _flat((_STAGES / "run-parallel.md").read_text())
    assert ("a story whose paths overlap a story another run holds, or whose paths are unknown, waits "
            "until that story is freed") in text


_SERIAL_SWITCH = ("In a serial run, before you invoke `nu-integrator`, check that the working tree has no "
                  "uncommitted change and switch the main checkout to the base branch that `nu-sdlc profile show` "
                  "prints (`git switch <base-branch>`)")
_NOT_QUICK = ("the reason `not quick`** is not routed: the floor has already deferred one decision on the story; "
              "go back to `nu-sdlc next`, which holds the story for the human")


@pytest.mark.parametrize("path,phrase", [
    (_STAGES / "12-release.md", _SERIAL_SWITCH),
    (_STAGES / "12-release.md", "With uncommitted changes do not switch: `nu-sdlc route 12-release <US-id> --note "
                                "\"uncommitted changes in the main checkout\"`"),
    (_STAGES / "12-release.md", "In a parallel run the main checkout is already on the base branch"),
    (REPO / "agents" / "nu-integrator.md", "The main checkout must be on the base branch (the main session puts it there). If it is "
                                         "not, return `blocked` and stop; do not switch it."),
    (_STAGES / "11-verification.md", _NOT_QUICK),
    (_STAGES / "12-release.md", _NOT_QUICK),
    (_STAGES / "12-release.md", "No `ok` is logged while the pull request is open: the CLI refuses a release `ok` "
                                "for a story that is not Done"),
    (_WORKFLOW / "SKILL.md", "Stage 12 logs `ok` only once the story is Done (the CLI refuses it before)"),
])
def test_stage_prompts_match_the_cli_at_release(path, phrase):
    assert phrase in _flat(path.read_text()), phrase


def test_no_agent_reports_progress_itself():
    for agent in (REPO / "agents").glob("nu-*.md"):
        assert "savvy-progress" not in agent.read_text(), agent.name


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
        for needle in ("more than one", "`Depends-On`", "`Blast-Radius`", "`parallel_groups`", "base branch", "plain `run`"):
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
