"""The prompts, the policy text and the documents say what the CLI does (Batch 4a): plan and
parallel groups, Blast-Radius, reassess, the session limit, the security-review record, the
integrator in a serial run, the hotfix path, the order of authority."""
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_STAGES = "skills/enterprise-skills/nu-sdlc-workflow/stages"
_SKILL = "skills/enterprise-skills/nu-sdlc-workflow/SKILL.md"


def _flat(rel: str) -> str:
    return " ".join((REPO / rel).read_text().split())


@pytest.mark.parametrize("path,needles", [
    # A: commands and results
    (f"{_STAGES}/run-parallel.md", ["nu-sdlc release-claim <US-id> --claimant <name>", "nu-sdlc plan", "`parallel_groups`",
                                    "`session-limit`", "you do not count them", "`run-<EP-id>`", "`\"stale\": true`"]),
    (_SKILL, ["nu-sdlc plan", "nu-sdlc agents", "`reassess`", "`session-limit`", "you do not count them",
              "release-claim US-... --claimant <name>", "human's passphrase at the terminal itself", "`Abandoned`",
              "`DELIVERY_COMPLETE`", "Never say a story was released or deployed"]),
    ("README.md", ["release-claim <US-id> --claimant <name>", "`Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`",
                   "| `fit <EP-id>", "| `plan [--epic EP-…]`", "| `agents [--agent <name>]`", "`not_quick_paths`",
                   "Every human-only command opens the terminal itself", "`reassess`", "`session-limit`", "`CANCELLED`",
                   "logs itself as an `info` event", "a hand-written manual line fails the gate"]),
    (f"{_STAGES}/10-implementation.md", ["on `reassess`", "(`nu-tech-lead`)", "not an extra attempt"]),
    (f"{_STAGES}/11-verification.md", ["`reassess`", "(`nu-code-reviewer`)", "a new `pass` review"]),
    ("agents/nu-developer.md", ["`reassess`", "`nu-tech-lead` to diagnose"]),
    ("agents/nu-qa-reviewer.md", ["`reassess`", "`nu-code-reviewer` to diagnose", "a new `pass` review"]),
    ("agents/nu-tech-lead.md", ["diagnosis on `reassess`"]),
    ("agents/nu-code-reviewer.md", ["diagnosis on `reassess`", "records no review"]),
    # A5: Blast-Radius, written by the architect
    (f"{_STAGES}/09-planning.md", ["nu-sdlc field <US-id> Blast-Radius"]),
    (f"{_STAGES}/quick.md", ["nu-sdlc field <US-id> Blast-Radius", "nu-sdlc plan --epic <EP-id>", "`parallel_groups`"]),
    (f"{_STAGES}/hotfix.md", ["nu-sdlc field <US-id> Blast-Radius"]),
    ("agents/nu-architect.md", ["nu_sdlc field <ticket-id> Blast-Radius"]),
    ("skills/enterprise-skills/nu-skill-architecture/SKILL.md", ["Blast-Radius", "file paths or globs"]),
    # B: the security-review record
    ("AGENTS.md", ["nu-sdlc log <stage> nu-security-architect", "Done needs an independent review"]),
    (f"{_STAGES}/05-architecture.md", ["nu-sdlc log 05-architecture nu-security-architect <EP-id> ok"]),
    (f"{_STAGES}/09-planning.md", ["nu-sdlc log 09-planning nu-security-architect <US-id> ok"]),
    (f"{_STAGES}/quick.md", ["nu-sdlc log quick nu-security-architect <US-id> ok"]),
    (f"{_STAGES}/hotfix.md", ["nu-sdlc log hotfix nu-security-architect <US-id> ok", "rule 3 always applies"]),
    ("agents/nu-architect.md", ["nu_sdlc log 09-planning nu-security-architect <ticket-id> ok"]),
    ("skills/enterprise-skills/nu-skill-architecture/SKILL.md", ["If the tier is async-review or above, or the reach includes"]),
    # C: contradictions between prompts
    (f"{_STAGES}/12-release.md", ["in a serial run too", "invoke `nu-integrator`",
                                  "nu-sdlc route 10-implementation <US-id> --note \"merge conflict: <files>\"",
                                  "No agent reverts a merge"]),
    (f"{_STAGES}/run-parallel.md", ["nu-sdlc route 10-implementation <US-id> --note \"merge conflict: <files>\"",
                                    "`commands.test`", "No agent reverts a merge"]),
    ("agents/nu-integrator.md", ["serial `/nu-sdlc run`", "`commands.test`", "Never revert the merge", "it does not route"]),
    ("agents/nu-release-agent.md", ["in a serial run too", "invokes `nu-integrator`"]),
    (f"{_STAGES}/hotfix.md", ["skips Stages 02 to 09", "at Stage 08", "one question per message",
                              "An open decision on the epic holds every story"]),
    ("agents/nu-incident-commander.md", ["skips Stages 02 to 09", "one question per message"]),
    (f"{_STAGES}/quick.md", ["An open decision on the epic holds every story"]),
    ("agents/nu-prd-creator.md", ["nu_sdlc interview show <EP-id>"]),
    # D: the order of authority
    ("AGENTS.md", ["## Order of authority", "An agent's advice never overrides 1 to 4"]),
    ("agents/nu-decision-maker.md", ["Order of authority"]),
    ("skills/enterprise-skills/nu-skill-decision-basis/SKILL.md", ["Order of authority"]),
])
def test_the_prompt_names_what_the_cli_does(path, needles):
    text = _flat(path)
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


@pytest.mark.parametrize("path,stale", [
    ("agents/nu-prd-creator.md", "`nu-business-analyst`'s clarifying answers"),
    ("agents/nu-integrator.md", "parallel run only"),
    (f"{_STAGES}/run-parallel.md", "iterations +="),
    (_SKILL, "iterations +="),
    (f"{_STAGES}/hotfix.md", "in one message and record"),
    (f"{_STAGES}/quick.md", "Never defer it on the epic"),
    ("README.md", "the seven human-only"),
    ("CLAUDE.md", "I/O schemas"),
])
def test_the_old_wording_is_gone(path, stale):
    assert stale not in _flat(path), f"{path} still says {stale!r}"
