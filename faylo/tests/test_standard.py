"""Phase 0 standard: the shape of a knowledge skill and of an agent file, and the corrections
to the registry and the stage prompts that a test can hold."""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from faylo import scan  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
STAGES = REPO / "skills" / "enterprise-skills" / "faylo-sdlc-workflow" / "stages"

GOOD_SKILL = (
    "---\nname: faylo-skill-x\ndescription: d\n---\n\n# faylo-skill-x\n\n"
    "## Applies to\nAuto-loads for `faylo-a`.\n\n## Method\n1. a\n\n## Checklist\n- [ ] a\n\n"
    "## Output\nt\n\n## Do not\n- a\n"
)
GOOD_AGENT = (
    "---\nname: faylo-a\ndescription: d\ntools: Read\nskills:\n  - faylo-skill-x\nmodel: sonnet\nmaxTurns: 80\n---\n\n"
    "# faylo-a\n\n## Inputs\n- i\n\n## Outputs\n- Findings, returned in the reply\n\n"
    "## Steps\n1. a\n\n## When blocked\n- b\n\n## Rules\n- r\n"
)


def _skill(tmp_path: Path, text: str) -> None:
    d = tmp_path / "skills" / "enterprise-skills" / "faylo-skill-x"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(text)


def _agent(tmp_path: Path, text: str) -> None:
    (tmp_path / "agents").mkdir(exist_ok=True)
    (tmp_path / "agents" / "faylo-a.md").write_text(text)


def test_a_complete_skill_passes(tmp_path):
    _skill(tmp_path, GOOD_SKILL)
    assert scan.check_skill_shape(tmp_path) == []


def test_a_skill_missing_a_section_fails(tmp_path):
    _skill(tmp_path, GOOD_SKILL.replace("## Checklist\n- [ ] a\n\n", ""))
    errs = scan.check_skill_shape(tmp_path)
    assert len(errs) == 1 and "## Checklist" in errs[0] and "faylo-skill-x" in errs[0]


def test_a_skill_over_the_line_limit_fails(tmp_path):
    _skill(tmp_path, GOOD_SKILL + "- x\n" * scan.SKILL_MAX_LINES)
    errs = scan.check_skill_shape(tmp_path)
    assert len(errs) == 1 and "lines" in errs[0]


def test_the_workflow_skill_is_not_held_to_the_knowledge_skill_shape(tmp_path):
    d = tmp_path / "skills" / "enterprise-skills" / "faylo-sdlc-workflow"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: faylo-sdlc\n---\n" + "x\n" * 300)
    assert scan.check_skill_shape(tmp_path) == []


def test_a_complete_agent_passes(tmp_path):
    _agent(tmp_path, GOOD_AGENT)
    assert scan.check_agent_sections(tmp_path) == []
    assert scan.check_agent_skills(tmp_path) == []
    assert scan.check_agent_output_ownership(tmp_path) == []


@pytest.mark.parametrize("section", ["## Steps", "## When blocked"])
def test_an_agent_missing_a_section_fails(tmp_path, section):
    _agent(tmp_path, GOOD_AGENT.replace(section, "## Other"))
    errs = scan.check_agent_sections(tmp_path)
    assert len(errs) == 1 and section in errs[0]


def test_an_agent_with_no_skill_fails(tmp_path):
    _agent(tmp_path, GOOD_AGENT.replace("skills:\n  - faylo-skill-x\n", ""))
    errs = scan.check_agent_skills(tmp_path)
    assert len(errs) == 1 and "no skill" in errs[0]


def test_an_agent_that_writes_another_agents_output_file_fails(tmp_path):
    _agent(tmp_path, GOOD_AGENT.replace(
        "- Findings, returned in the reply", "- Findings appended to `outputs/faylo-b-output.json`"))
    errs = scan.check_agent_output_ownership(tmp_path)
    assert len(errs) == 1 and "faylo-b" in errs[0]


def test_an_agent_may_name_its_own_output_file_and_read_anothers(tmp_path):
    text = GOOD_AGENT.replace("- i\n", "- `outputs/faylo-b-output.json`\n").replace(
        "- Findings, returned in the reply", "- `outputs/faylo-a-output.json`")
    _agent(tmp_path, text)
    assert scan.check_agent_output_ownership(tmp_path) == []


def test_the_real_tree_meets_the_standard():
    """Red until Task 6: every skill and agent in this repo passes the four checks."""
    for check in (scan.check_skill_shape, scan.check_agent_sections,
                  scan.check_agent_skills, scan.check_agent_output_ownership):
        assert check(REPO) == [], check.__name__


def _registry() -> dict:
    return json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())


def _routed(stage: str) -> list[str]:
    return [n.split(" ")[0] for n in _registry()["specialist_routing"][stage]]


def test_every_engagement_stage_has_a_failure_route():
    triggers = _registry()["triggers"]
    for stage in ("02-brd", "03-prd", "04-frd", "06-tickets"):
        assert triggers[stage] == {"on_fail": "faylo-prd-creator", "max_retries": 1}, stage
    assert triggers["05-architecture"]["on_fail"] == "faylo-architect"


def test_code_changing_specialists_run_before_verification():
    for agent in ("faylo-devops-engineer", "faylo-cloud-engineer", "faylo-data-engineer"):
        assert agent in _routed("10-implementation") and agent not in _routed("12-release"), agent


def test_stage_13_row_names_all_four_watchers():
    row = next(s for s in _registry()["stages"] if s["stage"] == "13-observe")
    for agent in ("faylo-sre-engineer", "faylo-secops-analyst", "faylo-data-engineer", "faylo-performance-engineer"):
        assert agent in row["agent"], agent


def test_a_stage_with_a_failure_route_never_logs_its_own_fail():
    """`faylo route` records the failure. A second `fail` event would use up a retry."""
    triggers = _registry()["triggers"]
    pattern = re.compile(r"faylo log (\S+) \S+ \S+ fail")
    for path in list((REPO / "agents").glob("faylo-*.md")) + list(STAGES.glob("*.md")):
        for stage in pattern.findall(path.read_text()):
            assert "on_fail" not in triggers.get(stage, {}), f"{path.name}: `faylo route {stage}` already records the failure"


def test_stage_07_leads_to_stage_10():
    text = (STAGES / "07-design.md").read_text()
    assert "skip to Stage 08" not in text and "proceed to Stage 08" not in text
    assert "Stage 10" in text


def test_stage_06_example_criterion_is_ears():
    text = (STAGES / "06-tickets.md").read_text()
    assert "Given ... When ... Then" not in text and "shall" in text


def test_hard_gate_holds_one_story_not_the_run():
    text = (STAGES / "12-release.md").read_text()
    assert "STOP" not in text and "faylo next" in text


def test_scan_runs_the_standard_checks(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "faylo-a.md").write_text(GOOD_AGENT.replace("## Steps", "## Other"))
    assert any("## Steps" in e for e in scan.run(tmp_path))
