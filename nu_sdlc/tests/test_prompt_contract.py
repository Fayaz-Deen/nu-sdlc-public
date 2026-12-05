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


# ---------- brief C4: reviews, security reviews and the fit check (one wording everywhere) ----------

FIX_LOOP = ("QA writes findings as rows of the review's findings table; `nu-developer` fixes only the open rows "
            "and names the commit of each fix; QA checks each row again in the next review.")
SECURITY_WRITER = "`nu-security-architect` has no Bash: it writes its findings file with the Write tool"
SECURITY_RECORD = "--kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>"


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", f"{_STAGES}/10-implementation.md",
                                  "agents/nu-code-reviewer.md", "agents/nu-qa-reviewer.md", "agents/nu-developer.md"])
def test_every_prompt_of_the_fix_loop_says_it_the_same_way(path):
    assert FIX_LOOP in _flat(path), f"{path} must say the fix loop in its one wording"


@pytest.mark.parametrize("path,needles", [
    (f"{_STAGES}/05-architecture.md", [SECURITY_WRITER, "nu-sdlc review request <EP-id> --kind security",
                                       "--kind security --epic <EP-id> --reviewer nu-security-architect --findings-file <path>"]),
    (f"{_STAGES}/09-planning.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/quick.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/hotfix.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/11-verification.md", [SECURITY_WRITER, SECURITY_RECORD, "nu-sdlc review request <US-id> --kind code"]),
    ("AGENTS.md", [SECURITY_WRITER, SECURITY_RECORD]),
    ("agents/nu-security-architect.md", [SECURITY_WRITER, SECURITY_RECORD, "| Finding | Severity | Disposition |"]),
    ("agents/nu-architect.md", [SECURITY_WRITER, "--kind security --story <ticket-id> --reviewer nu-security-architect --findings-file <path>"]),
    ("agents/nu-code-reviewer.md", ["nu_sdlc review request <ticket-id> --kind code", "| Finding | Severity | Disposition |"]),
    ("skills/enterprise-skills/nu-skill-code-review/SKILL.md", ["| Finding | Severity | Disposition |", "`No findings.`"]),
    (f"{_STAGES}/quick.md", ['"Small" stays a judgment: the CLI does not measure the size of a change.',
                             "covers only the paths it listed"]),
])
def test_the_review_prompts_name_the_commands_and_who_runs_them(path, needles):
    text = _flat(path)
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-code-reviewer.md", "agents/nu-qa-reviewer.md"])
def test_the_old_review_command_is_gone(path):
    assert "--author Engineering --reviewer QA" not in _flat(path)


# ---------- brief C4 fixes: items 6 and 8 ----------

ACCEPT = "\"<the finding's text>\" --option \"accept the risk\" --option \"fix it\""


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-code-reviewer.md",
                                  "agents/nu-security-architect.md"])
def test_the_prompts_say_how_a_human_accepts_a_finding(path):
    assert ACCEPT in _flat(path)


def test_the_qa_reviewer_has_the_story_level_security_review_step():
    text = _flat("agents/nu-qa-reviewer.md")
    assert "nu_sdlc review request <ticket-id> --kind security --by nu-qa-reviewer" in text
    assert "--kind security --story <ticket-id> --reviewer nu-security-architect --findings-file <path>" in text


@pytest.mark.parametrize("lane", ["quick", "hotfix"])
def test_a_lane_names_the_threat_model_path_it_writes(lane):
    text = _flat(f"{_STAGES}/{lane}.md")
    assert f"artifacts/{lane}/threat-model.md" in text and "artifacts/09-planning/threat-model.md" not in text
    assert f"artifacts/{lane}/threat-model.md" in _flat("agents/nu-security-architect.md")


# ---------- brief C4 fixes 2: items 7, 8 and 9 ----------

QA_STEP_8 = ("`nu-qa-reviewer` returns `needs a security review`; the main session invokes `nu-security-architect`, which "
             "writes the findings file, then invokes `nu-qa-reviewer` again for step 8 only, and `nu-qa-reviewer` records "
             "the review; steps 2 to 7 are not run again.")


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-qa-reviewer.md"])
def test_the_story_level_security_review_step_says_who_records_it_the_same_way(path):
    assert QA_STEP_8 in _flat(path)


@pytest.mark.parametrize("path", ["AGENTS.md", "agents/_contracts/stage-registry.json"])
def test_no_document_says_author_names_the_seat(path):
    text = _flat(path)
    assert "--author" not in text and "author seats come from the ledger" in text.replace("author's seats", "author seats")


@pytest.mark.parametrize("path", [f"{_STAGES}/10-implementation.md", "agents/nu-developer.md"])
def test_no_per_specialist_stage_10_log_line(path):
    assert "10-implementation <specialist>" not in _flat(path)
