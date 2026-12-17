"""Stage 07: a visual direction per page, Google Stitch when it is connected, motion with a
reduced-motion fallback, and Stage 07 on the quick lane for a story with a UI surface."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, interview, loop, memory, status  # noqa: E402
from nu_sdlc.scan import _parse_frontmatter  # noqa: E402
from conftest import security_review  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills" / "enterprise-skills"
STAGES = SKILLS / "nu-sdlc-workflow" / "stages"


@pytest.fixture
def root(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return tmp_path


@pytest.fixture
def epic(root):
    e = artifacts.new_artifact(root, "epic", "Page", fields={"Origin": "quick"})
    interview.record_fit(root, e.id, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    return e


def _read(rel):
    return (REPO / rel).read_text()


def _agent(name):
    return _read(f"agents/{name}.md")


def test_the_visual_design_skill_covers_direction_stitch_data_and_motion():
    text = _read("skills/enterprise-skills/nu-skill-visual-design/SKILL.md")
    fm, _ = _parse_frontmatter(text)
    assert fm["name"] == "nu-skill-visual-design"
    for needle in (
        # direction per page
        "`quiet`", "`balanced`", "`expressive`", "`none`", "`functional`", "one look to every page",
        "design system", "brand tokens",
        # Stitch
        "one Stitch project per epic", "`generate_screen_from_text`", "`generate_variants`", "`get_screen`",
        "At most 4 generation calls per page", "do not retry", "never code to ship",
        # data rule
        "personal data", "placeholder content", "`business-context/`",
        # fallback
        "stitch: not-used: <reason>", "nu-sdlc install --mcp", "STITCH_API_KEY",
        # motion
        "transform and opacity", "prefers-reduced-motion", "2.2.2", "5 seconds",
    ):
        assert needle in text, needle


def test_the_ui_designer_may_use_stitch_but_starts_without_it():
    fm, body = _parse_frontmatter(_agent("nu-ui-designer"))
    assert "mcp__stitch__*" in fm["tools"]
    assert "mcpServers" not in fm                     # the agent starts in a repo with no Stitch connection
    assert "nu-skill-visual-design" in fm["skills"]
    for needle in ("## Visual direction", "Motion:", "stitch: used", "stitch: not-used", "nu-skill-visual-design"):
        assert needle in body, needle


def test_the_component_spec_carries_direction_and_motion():
    text = _read("skills/enterprise-skills/nu-skill-prototype/SKILL.md")
    for needle in ("## Visual direction", "Motion:", "Stitch", "The spec is text"):
        assert needle in text, needle


def test_stage_07_chooses_the_direction_and_names_stitch_use():
    text = (STAGES / "07-design.md").read_text()
    for needle in ("visual direction", "Stitch", "stitch: used | not-used: <reason>", "Origin: quick",
                   "nu-sdlc interview show <EP-id>", "nu-sdlc decision defer <US-id>"):
        assert needle in text, needle
    order = [text.index(a) for a in ("`nu-ux-researcher`", "`nu-ui-designer`", "`nu-accessibility-engineer`")]
    assert order == sorted(order)
    assert "again with those findings" in text


_SAME_RULE = "Stages 02 to 06, 08 and 09"


@pytest.mark.parametrize("rel", [
    "skills/enterprise-skills/nu-sdlc-workflow/stages/quick.md",
    "skills/enterprise-skills/nu-sdlc-workflow/SKILL.md",
    "CLAUDE.md", "docs/REFERENCE.md", "agents/_contracts/AGENT-CONTRACT-SPEC.md",
])
def test_every_doc_says_the_quick_lane_runs_stage_07_for_a_ui_story(rel):
    text = _read(rel)
    assert _SAME_RULE in text, rel
    assert "Stage 07 did not run" not in text, rel
    for sentence in re.split(r"(?<=[.|])\s", text):          # the hotfix path still skips 02 to 09
        if "quick" in sentence.lower():
            assert "02 to 09" not in sentence and "07 to 09" not in sentence, f"{rel}: {sentence[:120]}"


def test_the_quick_lane_enters_stage_07_before_stage_10():
    quick = (STAGES / "quick.md").read_text()
    for needle in ("stages/07-design.md", "`ui_surface` is true", "nu-accessibility-engineer", "at Stage 11"):
        assert needle in quick, needle
    for rel in ("SKILL.md", "stages/10-implementation.md"):
        text = (SKILLS / "nu-sdlc-workflow" / rel).read_text()
        assert "Origin: quick" in text and "07-design" in text, rel
    hotfix = (STAGES / "hotfix.md").read_text()
    assert "No design stage runs for a hotfix" in hotfix and "stages/07-design.md" not in hotfix


def test_next_hands_a_quick_story_to_10_and_follows_stage_07_once_it_starts(root, epic):
    """No CLI change: the prompt enters Stage 07; `next` resumes inside it and then goes on to 10."""
    s = artifacts.new_artifact(root, "story", "Page", fields={"Epic": epic.id, "Tier": "async-review"},
                               acs=[("When x, the system shall y", "shell true")])
    security_review(root, s.id)                                            # AGENTS.md rule 3 record
    memory.log_event(root, "quick", "nu-architect", s.id, "ok", note="tier set")
    status.transition(root, s.id, "Ready")
    assert loop.next_story(root)[1]["resume_at"] == "10-implementation"
    memory.log_event(root, "07-design", "nu-ux-researcher", s.id, "started")
    assert loop.next_story(root)[1]["resume_at"] == "07-design"
    memory.log_event(root, "07-design", "nu-ux-researcher", s.id, "ok")
    assert loop.next_story(root)[1]["resume_at"] == "10-implementation"


def test_the_ux_research_works_from_the_story_on_a_quick_epic():
    for text in (_agent("nu-ux-researcher"), _read("skills/enterprise-skills/nu-skill-ux-design/SKILL.md")):
        assert "Origin: quick" in text and "nu-sdlc interview show <EP-id>" in text


@pytest.mark.parametrize("agent", ["nu-frontend-engineer", "nu-mobile-engineer"])
def test_implementers_build_the_direction_and_the_motion(agent):
    text = _agent(agent)
    assert "visual direction" in text and "reduced-motion" in text


def test_accessibility_checks_motion():
    text = _read("skills/enterprise-skills/nu-skill-accessibility/SKILL.md")
    assert "2.2.2" in text and "prefers-reduced-motion" in text


def test_the_skill_count_is_43_everywhere():
    assert len(list(SKILLS.glob("nu-skill-*/SKILL.md"))) == 43
    for rel in ("CLAUDE.md", "README.md", "docs/REFERENCE.md"):
        text = _read(rel)
        assert not re.search(r"\b4[012] (reusable )?knowledge modules", text), rel
        assert "43 reusable knowledge modules" in text or "43 knowledge modules" in text, rel
