# Faylo Phase 0: Correct Existing Agents, Skills and Stage Prompts — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the 28 existing agents, the knowledge skills and the 14 stage prompts correct and usable, and add scan checks that keep them so.

**Architecture:** Four new `faylo scan` checks define a standard (skill shape, agent sections, at least one skill per agent, one owner per output file). Every skill and agent file is then rewritten to pass them, and each stage prompt gets the corrections listed in the spec. Code-changing release specialists move from Stage 12 to Stage 10 so that everything that changes files is verified and reviewed.

**Tech Stack:** Python 3.10+ standard library (`faylo/`), pytest, Markdown agent and skill files in Claude Code subagent format, JSON stage registry.

**Spec:** `docs/superpowers/specs/2026-12-02-faylo-autonomy-design.md`, section "Phase 0".

---

## Read this first

**Commands.** Run from `/Users/fayaz.m/faylo-sdlc`.

- Tests: `python3 -m pytest faylo/tests -q -p no:cacheprovider`
- Scan: `python3 -m faylo scan`
- Full check: `scripts/validate.sh` (must end with `RESULT: 0 finding(s)`)

**Commits.** The owner's rule is one commit for the phase, on `main`, no new branch. Tasks 1 to 8 end with a test run, not a commit. Task 9 commits.

**How prose files are specified.** Python and JSON are given in full. For the 28 skill files this plan gives one complete example and, for each other skill, the facts it must contain; the worker writes the file to the standard and the scan check proves the shape. For agent files and stage prompts the plan gives the exact new text of every part that changes; text not mentioned stays as it is.

**Traps in this repo.**

- `faylo scan` fails on any line in `agents/`, `skills/`, `seats/`, `business-context/` or `architecture-principles/` that starts with one of the three state field names (`Status`, `Verified`, `Operator-Signoff`) followed by a colon (also after `> `, `- ` or `**`). In a template, write the field name as a heading or without the colon.
- The PreToolUse hook (`faylo/_hooks/block_handwritten_state.py`) refuses any Write or Edit, to any file, whose new text contains the sign-off field name followed by a colon. Write `Operator-Signoff` without the colon, as this plan does.
- The same hook blocks a Bash command when a segment (split on `&&`, `||`, `;`, `|`, newline) names `.claude` paths or CLI-owned state files and does not start with a read-only verb. Nothing in this plan needs such a command.
- `scripts/validate.sh` fails on the text pattern `<number> tests` in README, CLAUDE.md, AGENTS.md, agents and skills. Do not write a test count there.
- `faylo/tests/test_loop.py::test_no_agent_or_stage_instructs_a_human_only_action`: a line that names `faylo decision resolve`, `faylo verify mark`, `faylo signoff`, `faylo pause` or `faylo resume` must also contain one of the words human, never, not, only.
- `faylo/tests/test_loop.py::test_skill_autoload_claims_are_bidirectional` reads the first sentence in each skill that starts with "Auto-loads for". It takes the agent names in backticks up to the first full stop. Put every agent that loads the skill in that one sentence, in backticks, and no full stop inside it. Do not use the phrase "Stage 10 specialist" in that sentence.
- The last three bullets of every agent's `## Rules` are the conduct block from `agents/_contracts/AGENT-CONTRACT-SPEC.md`, verbatim. `## Rules` stays the last section. New sections go between `## Outputs` and `## Rules`.

**Facts this plan relies on.**

- A Claude Code subagent can invoke other subagents (three layers below the main session), and the full text of every skill in `skills:` is loaded into the subagent when it starts. Source: the Claude Code subagents documentation, read on 2026-12-02 through a summarising fetch. The same page says the list inside `Agent(...)` is ignored for an agent that runs as a subagent. So the list documents who a coordinator may invoke and the tests keep it equal to the registry, but nothing enforces it at run time. Task 2 writes that into the contract.
- `faylo route` writes the `fail` event itself (`faylo/loop.py`, `route_failure`) and counts earlier `fail` events for the stage and artifact. An agent that also runs `faylo log <stage> ... fail` uses up one retry. Two agent files do this today.

**Decisions that differ from the spec.** The spec is updated in Task 9 to match.

1. Spec: a Stage 12 specialist that changed files gets a separate review. Plan: `faylo-devops-engineer`, `faylo-cloud-engineer` and `faylo-data-engineer` (its instrumentation work) move to Stage 10, so their changes go through Stage 11 like all other changes. Stage 12 specialists may change documentation and the changelog only.
2. Spec: `faylo-skill-semver-changelog` is loaded by the release manager and the release agent. Plan: release manager only. The release agent writes no changelog.

## File structure

| File | Change | Responsibility |
|---|---|---|
| `faylo/scan.py` | modify | Four new checks; wired into `run()` in Task 8 |
| `faylo/tests/test_standard.py` | create | Tests for the four checks and for the registry and prompt corrections |
| `faylo/tests/test_loop.py` | modify (lines 335-354) | Skill claim test in both directions |
| `agents/_contracts/AGENT-CONTRACT-SPEC.md` | modify | Agent standard, four rules, seat table, base folder |
| `agents/_contracts/stage-registry.json` | modify | Triggers, routing lists, Stage 13 row |
| `architecture-principles/performance-budgets.md` | create | The budgets `faylo-performance-engineer` checks |
| `architecture-principles/README.md` | modify | Index row |
| `skills/enterprise-skills/faylo-skill-*/SKILL.md` | rewrite 20, create 8, delete 1 | Knowledge skills to the standard |
| `agents/faylo-*.md` (28) | modify | Skills, Steps, When blocked, corrections |
| `skills/enterprise-skills/faylo-sdlc-workflow/SKILL.md` and `stages/*.md` (14) | modify | Prompt corrections |
| `agents/_docs/README.md`, `README.md`, `CLAUDE.md` | modify | Counts and stage ownership |
| `docs/superpowers/specs/2026-12-02-faylo-autonomy-design.md` | modify | The two decisions above |

---

### Task 1: The four scan checks, with tests

**Files:**
- Create: `faylo/tests/test_standard.py`
- Modify: `faylo/scan.py` (add after `check_agent_conduct_block`, before `check_hand_written_state_lines`)

- [ ] **Step 1: Write the failing tests**

Create `faylo/tests/test_standard.py`:

```python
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
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `python3 -m pytest faylo/tests/test_standard.py -q -p no:cacheprovider`
Expected: every test fails with `AttributeError: module 'faylo.scan' has no attribute 'check_skill_shape'` (or `SKILL_MAX_LINES`, `check_agent_sections`).

- [ ] **Step 3: Write the checks**

In `faylo/scan.py`, insert after the end of `check_agent_conduct_block` (its last line is `    return errs`) and before `def check_hand_written_state_lines`:

```python
SKILL_MAX_LINES = 120
_SKILL_SECTIONS = ("## Applies to", "## Method", "## Checklist", "## Output", "## Do not")
_AGENT_SECTIONS = ("## Steps", "## When blocked")
_OUTPUT_FILE = re.compile(r"outputs/(faylo-[a-z-]+)-output\.json")


def _agent_files(root: Path) -> list[Path]:
    d = root / "agents"
    return sorted(d.glob("faylo-*.md")) if d.is_dir() else []


def check_skill_shape(root: Path) -> list[str]:
    """A knowledge skill teaches a method: the five sections, within the line limit. A skill is
    loaded in full into every agent that lists it, so the limit is a cost bound."""
    errs: list[str] = []
    for path in sorted((root / "skills" / "enterprise-skills").glob("faylo-skill-*/SKILL.md")):
        lines = [ln.rstrip() for ln in path.read_text(encoding="utf-8").splitlines()]
        rel = path.relative_to(root)
        missing = [s for s in _SKILL_SECTIONS if s not in lines]
        if missing:
            errs.append(f"{rel}: missing section(s): {', '.join(missing)}")
        if len(lines) > SKILL_MAX_LINES:
            errs.append(f"{rel}: {len(lines)} lines; a knowledge skill is at most {SKILL_MAX_LINES}")
    return errs


def check_agent_sections(root: Path) -> list[str]:
    """Every agent says how it works and what it does when it cannot finish."""
    errs: list[str] = []
    for path in _agent_files(root):
        _, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        lines = [ln.rstrip() for ln in body.splitlines()]
        for section in _AGENT_SECTIONS:
            if section not in lines:
                errs.append(f"{path.name}: no '{section}' section (AGENT-CONTRACT-SPEC.md)")
    return errs


def check_agent_skills(root: Path) -> list[str]:
    errs: list[str] = []
    for path in _agent_files(root):
        fm, _ = _parse_frontmatter(path.read_text(encoding="utf-8"))
        if not fm.get("skills"):
            errs.append(f"{path.name}: lists no skill -- every agent preloads at least one faylo-skill-*")
    return errs


def check_agent_output_ownership(root: Path) -> list[str]:
    """One owner per output file: an agent's '## Outputs' may name only its own
    outputs/<agent>-output.json. A specialist returns its part in its reply."""
    errs: list[str] = []
    for path in _agent_files(root):
        _, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        m = re.search(r"^##\s*Outputs\s*$(.*?)(?=^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
        if not m:
            continue
        for owner in sorted(set(_OUTPUT_FILE.findall(m.group(1)))):
            if owner != path.stem:
                errs.append(f"{path.name}: '## Outputs' names {owner}'s output file -- an agent writes only its own")
    return errs
```

Do not add the checks to `run()` yet. Task 8 does that, once the files pass.

- [ ] **Step 4: Run the tests**

Run: `python3 -m pytest faylo/tests/test_standard.py -q -p no:cacheprovider`
Expected: all pass except `test_the_real_tree_meets_the_standard`, which fails and lists today's files. That test stays red until Task 6.

- [ ] **Step 5: Run the whole suite**

Run: `python3 -m pytest faylo/tests -q -p no:cacheprovider`
Expected: one failure, `test_the_real_tree_meets_the_standard`. Nothing else changed.

---

### Task 2: The contract

**Files:**
- Modify: `agents/_contracts/AGENT-CONTRACT-SPEC.md`

- [ ] **Step 1: Change the `tools: Agent(...)` row** (line 14). Replace the row with:

```markdown
| `tools: Agent(...)` | coordinators only | The five coordinators (`faylo-prd-creator`, `faylo-architect`, `faylo-developer`, `faylo-qa-reviewer`, `faylo-release-agent`) carry `Agent(<names>)`; the list for 10/11/12 equals `specialist_routing` in `stage-registry.json` (tested). Leaf agents never carry `Agent`. Claude Code does not enforce the list for an agent that runs as a subagent, so the list is a rule the coordinator follows: it invokes only the agents named there. |
```

- [ ] **Step 2: Change the `skills` row** (line 15). Replace with:

```markdown
| `skills` | yes | At least one `faylo-skill-*`; `faylo scan` fails on none. Every listed skill names this agent in its "Auto-loads for" sentence, and every skill that names this agent is listed here (tested, both directions). Each listed skill is loaded in full when the agent starts, so list only what the agent uses. |
```

- [ ] **Step 3: Change the `model` row** (line 16). In that row replace
`` `haiku` for mechanical writing (`faylo-release-manager`, `faylo-technical-writer`, `faylo-engineering-manager`) ``
with
`` `haiku` for mechanical writing (`faylo-release-manager`, `faylo-engineering-manager`) ``.
`faylo-technical-writer` becomes `sonnet`: it drafts the business-context page other agents may not contradict.

- [ ] **Step 4: Replace the `## Body` section** (lines 19-24) with:

```markdown
## Body

`# <name>`, a stage paragraph naming the stage(s) owned and the exact `faylo` commands run there,
then `## Inputs`, `## Outputs`, `## Steps`, `## When blocked`, `## Rules`, in that order. An agent
that mutates state cites the AGENTS.md rule number and the `faylo` command that satisfies it. No
agent instructs a human-only action (`decision resolve`, `verify mark`, `signoff`, `pause`,
`resume`) except to say a human does it.

- `## Steps`: the ordered procedure, three to eight numbered steps per stage the agent serves,
  each naming the command or the file it touches. `faylo scan` fails on a file without it.
- `## When blocked`: what the agent does when an input is missing, when a command fails and when
  it cannot finish. The answer is one of: return `blocked` to the invoker, `faylo decision defer`,
  or `faylo route`. Never "continue on a guess". `faylo scan` fails on a file without it.

### Paths

`artifacts/`, `outputs/` and `inputs/` are relative to the engagement folder
(`$FAYLO_WORKSPACE_ROOT/faylo-project-docs/2026/{engagement_name}/`) for Stages 00 to 06 and 13,
and to the ticket folder under it (`tickets/{ticket-id}/`) for Stages 07 to 12. The story itself
is `faylo-sdlc/stories/<ticket-id>-<slug>.md` in the product repo.

### Four rules every agent file follows

1. **One owner per output file.** An agent's `## Outputs` names only its own
   `outputs/<agent>-output.json` (`faylo scan` fails otherwise). A specialist returns its part in
   its reply; its coordinator writes the coordinator's file.
2. **No agent reaches an agent it cannot invoke.** A leaf agent that needs another agent says so
   in the `handoff` field of its reply. Its coordinator makes the call.
3. **Only a coordinator changes a tier.** A specialist reports `tier_tighten_to` with the reason.
   `faylo-architect` (Stages 05, 08, 09) or `faylo-qa-reviewer` (Stage 11) runs `faylo tier`.
4. **Every implementer and verifier gets the story.** Its acceptance criteria and their `Verify:`
   commands are in `## Inputs`, and every `Verify:` command passes before the agent returns.

`faylo route` records the failure itself. No agent runs `faylo log <stage> ... fail` for a stage
that has an `on_fail` trigger: the second event would use up a retry.

### Reply fields

A specialist's reply to its invoker uses these fields, defined in `faylo-skill-handoff`:
`result` (pass, fail, done, not-run, no-budget), `changed_files`, `findings`, `handoff`,
`blocked`, `tier_tighten_to`, `breaking`.

### Seats

`faylo new review --author <seat> --reviewer <seat>` names seats, never agents.

| Seat | Agents |
|---|---|
| Engineering | `faylo-developer`, `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer`, `faylo-mobile-engineer`, `faylo-devops-engineer`, `faylo-cloud-engineer`, `faylo-data-engineer`, `faylo-sre-engineer`, `faylo-release-agent`, `faylo-release-manager`, `faylo-technical-writer`, `faylo-engineering-manager` |
| QA | `faylo-qa-reviewer`, `faylo-qa-automation-engineer`, `faylo-performance-engineer`, `faylo-accessibility-engineer` |
| Product | `faylo-prd-creator`, `faylo-business-analyst`, `faylo-ux-researcher`, `faylo-ui-designer` |
| Architect | `faylo-architect`, `faylo-tech-lead` |
| Security | `faylo-security-architect`, `faylo-appsec-engineer`, `faylo-pentest-engineer`, `faylo-secops-analyst` |
```

- [ ] **Step 5: Check**

Run: `python3 -m faylo scan`
Expected: `scan: PASS (0 violation(s))` (the conduct block was not touched).

---

### Task 3: The performance-budget principle

**Files:**
- Create: `architecture-principles/performance-budgets.md`
- Modify: `architecture-principles/README.md`

- [ ] **Step 1: Create the principle file**

```markdown
# Performance Budgets

Last reviewed: 2026-12-02

- An API endpoint must answer within 500 ms at the 95th percentile under the engagement's expected load, measured at the service boundary.
- A page must meet the "good" Core Web Vitals limits at the 75th percentile: Largest Contentful Paint at or under 2.5 s, Interaction to Next Paint at or under 200 ms, Cumulative Layout Shift at or under 0.1.
- An engagement's `business-context/` file may set a tighter budget; it must not set a looser one without a decision record.
- A change above the autonomous tier must not ship with a measured result over budget.
- A surface with no measurement must be reported as not measured; it must not be reported as within budget.
```

- [ ] **Step 2: Add the index row.** In `architecture-principles/README.md`, after the `agile-standards.md` row, add:

```markdown
| `performance-budgets.md` | API latency and Core Web Vitals budgets, and how a missing measurement is reported |
```

- [ ] **Step 3: Check**

Run: `python3 -m faylo scan`
Expected: PASS.

---

### Task 4: Rewrite the 20 existing skills

**Files:**
- Modify: 20 files `skills/enterprise-skills/faylo-skill-<topic>/SKILL.md`
- Delete: `skills/enterprise-skills/faylo-skill-precommit-hooks/` (its content moves into `faylo-skill-code-standards`)

**The standard.** Every file has, in this order: frontmatter (`name`, `description` saying what the skill gives and when it applies), `# <name>`, `## Applies to` (first sentence: "Auto-loads for `agent`, `agent` and `agent`."), `## Method` (numbered steps), `## Checklist` (items with a yes or no answer, written `- [ ] ...`), `## Output` (the exact shape: a template or a table), `## Do not` (the common mistakes). 40 to 100 lines. One topic. A fact with a version states the version.

- [ ] **Step 1: Write `faylo-skill-ears/SKILL.md` exactly as below.** It is the model for the others.

```markdown
---
name: faylo-skill-ears
description: The five EARS sentence patterns for acceptance criteria a command can decide. Used when criteria are written (Stages 00, 03, 04) and when they are checked (Stage 11).
---

# faylo-skill-ears

## Applies to
Auto-loads for `faylo-prd-creator`, `faylo-business-analyst` and `faylo-qa-reviewer`. Use it whenever an acceptance criterion or an as-is requirement is written or checked.

## Method
1. Write each criterion as one sentence in one of the five patterns:
   - Ubiquitous: "The <system> shall <response>."
   - Event-driven: "When <trigger>, the <system> shall <response>."
   - State-driven: "While <state>, the <system> shall <response>."
   - Unwanted behaviour: "If <condition>, then the <system> shall <response>."
   - Optional feature: "Where <feature is included>, the <system> shall <response>."
2. A complex criterion joins them in the order While, When, If: "While <state>, when <trigger>, the <system> shall <response>."
3. Name the system by its real name (the service, the page). Never "it" or "the app".
4. Give the response a value a command can observe: a status code, a field value, a row count, a visible text.
5. Write what must not happen as an unwanted-behaviour sentence with the safe response: "If the token is expired, then the API shall return 401."
6. Pair each criterion with the command that decides it. If no command can decide it, mark it `manual` and say why.

## Checklist
- [ ] One "shall" per criterion.
- [ ] The sentence starts with The, When, While, If or Where.
- [ ] None of these words: should, may, fast, user-friendly, correctly, properly, etc.
- [ ] A command can observe the response, or the criterion is marked `manual` with a reason.
- [ ] Every number has a unit.

## Output
One criterion per line, in the document that asks for it:

`AC<n>: <EARS sentence>`, then on the next line `Verify: shell <command>` or `Verify: manual (<reason>)`.

## Do not
- Do not write "shall not" as a pattern of its own. EARS has no such pattern. Use the unwanted-behaviour form.
- Do not put two responses in one sentence. Split it.
- Do not use Given/When/Then. The pipeline checks EARS sentences.
- Do not describe how the system is built. A criterion states what can be observed.
```

- [ ] **Step 2: Rewrite each skill in the table to the standard.** The second column is the exact "Auto-loads for" sentence. The third column is what `## Method`, `## Checklist`, `## Output` and `## Do not` must contain; write it out in full sentences in the file.

| Skill | "Auto-loads for" sentence | Required content |
|---|---|---|
| `faylo-skill-adr` | Auto-loads for `faylo-architect`. | Raise an ADR only when the plan departs from a rule in `architecture-principles/`, or picks between two workable options with different reach. File: `artifacts/05-architecture/adr-<nnn>-<slug>.md`, one page, headings Title, Status (Proposed, Accepted, Superseded by adr-nnn), Context, Decision, Consequences, Principle affected. A departure from a principle is also deferred with `faylo decision defer`, because a human accepts it. Checklist: cites the principle file and the rule; says what breaks if the decision is reversed; no ADR when a principle already covers the case. Do not: no ADR for a choice inside one module; never use the term "Deviation Scan". Write `Status` as a heading in the template, never as a line that starts with the word and a colon. |
| `faylo-skill-architecture` | Auto-loads for `faylo-architect`. | Method: list what the change can reach (modules, shared contracts, data stores, auth, payments, PII, schema, public client commerce logic); the tier is the highest row that matches. Table: **autonomous** = code local to one engagement, none of the items below; **async-review** = a shared module, or data read across a module or engagement boundary; **hard-gate** = auth, payments, PII, a schema change, a shared contract, public client commerce logic, or data leaving the system of record. The rationale cites one rule from `architecture-principles/*.md` and names the specific reach, never "to be safe". Tier only tightens. Surface values: frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation (a list; `fullstack-small` is used alone). Output: the fields of `outputs/faylo-architect-output.json`: `tier`, `blast_radius` (list), `rationale`, `ui_surface` (true or false), `surface` (list), `adr` (list of paths). Do not: size by line count; skip Security when the reach includes auth, payments, PII or a shared contract. |
| `faylo-skill-cicd` | Auto-loads for `faylo-devops-engineer`. | Method: first decide whether the existing pipeline covers the change (new service, new build step, new environment variable, new container image); change only what is needed; pin action and image versions; secrets come from the secret store, never from a config file; run the pipeline's lint or dry-run where the tool has one. Checklist: no secret value in any file; every new step has a failure exit; versions pinned. Output: reply fields `result`, `changed_files`, `pipeline_covers_change` (yes or no), `tier_tighten_to`. Do not: weaken or skip a check to get a build through; change another engagement's pipeline. |
| `faylo-skill-cloud-infra` | Auto-loads for `faylo-cloud-engineer`. | When it applies: a new queue, a managed database, a scaling policy; not a setting inside existing infrastructure. Method: infrastructure as code only; run the tool's plan or diff and read it; least privilege on every new role; note the monthly cost and the rollback. Shared infrastructure (more than one engagement depends on it): report `tier_tighten_to: async-review` or higher. Output: reply fields `result`, `changed_files`, the plan summary (resources added, changed, destroyed), `tier_tighten_to`. Do not: never run apply or destroy, the pipeline or a human does that; never create a resource by hand outside the code. |
| `faylo-skill-code-review` | Auto-loads for `faylo-qa-reviewer`. | Method, in this order: each acceptance criterion against the diff; the files changed against the architect's `blast_radius` (a file outside it is a finding and a `tier_tighten_to`); error handling at boundaries; input validation; secrets; a test for every new branch of logic; names and function size; dead code. Severity: blocker, major, minor. Any blocker means verdict fail. Checklist: the review names at least one thing that was checked and could have failed; each finding has file, line, problem, fix. Output: a table `file:line`, severity, problem, fix, then the verdict. Do not: review your own seat's work; rewrite the code; raise style points a formatter handles. |
| `faylo-skill-code-standards` | Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer` and `faylo-mobile-engineer`. | Method: follow the style of the code around the change; names say what a thing is; errors are handled where they happen and never swallowed; input is validated at the boundary; no dead or commented-out code; no secret in any file; public functions are documented the way the project does it. Before reporting: run the project's lint and format command, its tests, and `faylo gate`. A secret finding blocks at any tier. Checklist: lint clean, tests pass, gate passes, diff touches only what the story needs. Output: reply fields `result`, `changed_files`, tests added, `breaking`, `handoff`. Do not: "clean up while here"; add a dependency for a few lines; leave debug output. |
| `faylo-skill-git-safety` | Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer`, `faylo-mobile-engineer`, `faylo-devops-engineer`, `faylo-cloud-engineer`, `faylo-data-engineer`, `faylo-qa-automation-engineer`, `faylo-technical-writer` and `faylo-release-manager`. | Method: work only on `feature/{ticket-id}-{slug}` in the target repo; an in-flight story keeps its existing branch; small commits with Conventional Commit messages; `faylo gate` before each commit. Checklist: on the story's branch; nothing staged that the story does not need; no secret staged. Output: the branch name and the commit ids, in the reply. Do not: never work in the `faylo-sdlc` repo or on another engagement's branch; never force-push, hard-reset, discard the working tree, delete a branch or rewrite pushed history; never push unless the stage prompt says so. |
| `faylo-skill-handoff` | Auto-loads for `faylo-prd-creator`, `faylo-architect`, `faylo-developer`, `faylo-qa-reviewer` and `faylo-release-agent`. | Method for the coordinator: pass in the invocation everything the specialist needs (ticket id, the story path, the tier, the surface, the paths of the documents to read, open questions); invoke independent specialists in one message; read each reply; act on `handoff` by invoking the named agent if it is in your `Agent(...)` list, otherwise defer; write your own output file from the replies. Define the reply fields here, one line each: `result` (pass, fail, done, not-run, no-budget), `changed_files`, `findings`, `handoff` (who is needed and for what), `blocked` (what is missing or what failed), `tier_tighten_to` (tier and reason), `breaking` (true or false with the reason). Checklist: the next agent can act on the output alone, with no question back. Do not: invoke an agent outside your list; pass a summary where the document path would do; drop a `blocked` or `tier_tighten_to` from a reply. |
| `faylo-skill-invest` | Auto-loads for `faylo-prd-creator`. | The six letters with one test each: Independent (can ship alone, else record `Depends-On`), Negotiable (states the outcome, not the build), Valuable (a user or the business can see the result), Estimable (no unknown that blocks sizing), Small (13 points or below, `architecture-principles/agile-standards.md`), Testable (at least one EARS criterion). Fixes: fails Small, split into vertical slices; fails Estimable, name the unknown and defer it or add a spike story; fails Testable, rewrite the criteria with `faylo-skill-ears`. Output: per story, the six letters each marked yes or no, and the fix applied. Do not: split by layer (a database story, an API story, a UI story). |
| `faylo-skill-issue-triage` | Auto-loads for `faylo-tech-lead`. | Method: order stories by dependency, not by PRD order; no story above 13 points (`agile-standards.md`); each story is a vertical slice with at least one EARS criterion; a story that touches a shared contract is flagged for `faylo-architect`; at Stage 09, order the subtasks so each leaves the build passing. Output: the sequence as a numbered list with the reason for each ordering, and the flags. Do not: change a tier or rewrite a criterion; split until a story has no user-visible result. |
| `faylo-skill-ops-runbook` | Auto-loads for `faylo-sre-engineer`. | One entry per alert, headings in this order: Symptom, Impact, Check (the commands to confirm), Likely causes, Mitigation (the first safe action), Rollback, Escalation (a named role), Last tested. Checklist: every step is a command or a named role; the mitigation needs no deploy; the rollback is stated. Do not: restate the SLO as a runbook; write a step that says "investigate". |
| `faylo-skill-prd-synthesis` | Auto-loads for `faylo-prd-creator`. | Each document narrows the last. BRD: problem, users, success metric (a number and how it is measured), scope, out of scope, open questions. PRD: user stories, each with EARS criteria. FRD: per story the inputs, outputs, states, edge cases and error responses. Every business rule cites the line of the `business-context/` file it comes from; a rule that is not there is an open question and a `faylo decision defer`, never an assumption. With `faylo-sdlc/baseline.json` present, each document states what changes against the `artifacts/00-adopt/as-is-*.md` files. Checklist: no rule without a source; out of scope is written; the FRD is concrete enough to size without a question. Do not: name another client; copy the request back as the problem. |
| `faylo-skill-prototype` | Auto-loads for `faylo-ui-designer`. | A component spec is text. Per component: purpose, data and props, the states (loading, empty, error, success, disabled), interactions, validation messages, behaviour on a narrow screen, accessibility notes (role, label, focus order). Checklist: every component has all five states or says why one cannot occur; every error state has its message text. Output: `artifacts/07-design/component-spec.md`, one section per component in the order above. Do not: draw; leave a state as "standard". |
| `faylo-skill-security-audit` | Auto-loads for `faylo-appsec-engineer`. | Before writing this file, open https://owasp.org/Top10/ and copy the current list's year and category names; the audit of 2026-12-02 expects the 2025 list (A01 Broken Access Control to A10 Mishandling of Exceptional Conditions) but did not fetch it. For an API surface also use the OWASP API Security Top 10, 2023. Method: map the changed surface from the developer output; for each new endpoint or data access check authentication, authorisation, input validation, secrets, new dependencies, sensitive data in logs. Output: one line per category (touched, not touched, or the finding), then findings with severity (high, medium, low). A high finding sets `tier_tighten_to: hard-gate`. Do not: audit the whole application; report a finding with no way to test it. |
| `faylo-skill-slo-sli` | Auto-loads for `faylo-sre-engineer`. | An SLI is good events divided by valid events, from real instrumentation. An SLO is a target for it over a window (28 days unless the engagement says otherwise). Error budget is 1 minus the target. State the alert on budget burn. Output: `artifacts/13-observe/slo.md` with a table: capability, SLI definition, source of the data, target, window, budget, alert. Do not: write a target with nothing measured behind it; where the instrumentation is missing, report the gap in `handoff`. |
| `faylo-skill-tdd` | Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer` and `faylo-mobile-engineer`. | Method: for each acceptance criterion of the story write one test at the lowest level that can decide it; run it and see it fail for the right reason; write the least code that passes; refactor with the tests passing; run every `Verify:` command of the story. Writing the test first is the default; what is required is the outcome: every criterion has a test and every `Verify:` command passes. Checklist: each new test failed before the change; no test asserts on a mock's own return value. Do not: claim coverage numbers, nothing in the pipeline measures them; change a test to make it pass. |
| `faylo-skill-testing-pyramid` | Auto-loads for `faylo-qa-automation-engineer`. | Method: each EARS criterion is covered at the lowest level that can decide it (unit, then integration, then end-to-end); end-to-end only for the flows a user cannot work without; roughly 70/20/10 is a rule of thumb, not a target to hit. Tests are deterministic: no sleeps, no call to a third party. A test is named for the behaviour it checks. Output: reply fields `result`, `changed_files`, a table of criterion, level, test name. Do not: add an end-to-end test for what a unit test can decide; leave a flaky test in the suite. |
| `faylo-skill-threat-modeling` | Auto-loads for `faylo-security-architect`. | Method: list the elements the FRD changes (actors, processes, data stores, data flows) and the trust boundaries they cross; for each element that crosses a boundary ask the six STRIDE questions: Spoofing (can a caller pretend to be another?), Tampering (can data be changed in transit or at rest?), Repudiation (can an action be denied for lack of a record?), Information disclosure (can data reach someone not entitled to it, including across engagements?), Denial of service (can one caller exhaust it?), Elevation of privilege (can a caller do what its role does not allow?). Rank findings by how easily they are exploited. Output: `threat-model.md` with a table: element, category, threat, mitigation, the test that proves the mitigation, tier effect. Do not: model the whole system; list a threat with no test. |
| `faylo-skill-ux-design` | Auto-loads for `faylo-ux-researcher`. | A journey is built from what the BRD and PRD say. Sections: persona (only when the BRD names a user segment), goal, entry point, steps (each a user action and the system's response), decision points, failure paths, exit. A gap in the source is an open question in the file, never invented. Output: `artifacts/07-design/user-journey.md`. Do not: invent research; write a journey for a story with no user-facing surface. |

- [ ] **Step 3: Delete the merged skill**

```bash
git rm -r -q skills/enterprise-skills/faylo-skill-precommit-hooks
```

(The four agent files that list it are corrected in Task 6. Until then `faylo scan` reports them; that is expected.)

- [ ] **Step 4: Check the shape**

Run: `python3 -c "from pathlib import Path; from faylo import scan; print(scan.check_skill_shape(Path('.')))"`
Expected: `[]`.

---

### Task 5: The 8 new skills

**Files:**
- Create: `skills/enterprise-skills/faylo-skill-<topic>/SKILL.md` for the eight topics below

- [ ] **Step 1: Write each skill to the standard of Task 4.**

| Skill | "Auto-loads for" sentence | Required content |
|---|---|---|
| `faylo-skill-accessibility` | Auto-loads for `faylo-accessibility-engineer`, `faylo-ui-designer`, `faylo-frontend-engineer` and `faylo-mobile-engineer`. | The standard is WCAG 2.2, level AA. Checklist, each with its success criterion number: text alternatives (1.1.1); contrast 4.5:1 for normal text and 3:1 for large text (1.4.3); contrast 3:1 for controls and graphics (1.4.11); content reflows at 320 CSS px wide (1.4.10); all functions work by keyboard with no trap (2.1.1, 2.1.2); focus is visible (2.4.7) and not hidden behind other content (2.4.11); a drag has a single-pointer alternative (2.5.7); targets are at least 24 by 24 CSS px (2.5.8); errors are identified in text (3.3.1); inputs have labels or instructions (3.3.2); no re-entry of data already given (3.3.7); sign-in needs no memory test (3.3.8); every control has a name, role and value (4.1.2); status messages reach assistive technology (4.1.3). Method: at Stage 07 check the spec against the list; at Stage 11 run the project's accessibility check if it has one and do a keyboard pass on a running build; with no running build mark the runtime items `not-run`. Output: a table of criterion number, where, problem, fix, and `result`. Do not: pass an item that was not checked. |
| `faylo-skill-performance-budget` | Auto-loads for `faylo-performance-engineer`. | The budgets are in `architecture-principles/performance-budgets.md`; the engagement's `business-context/` file may tighten them. Method: find the budget for the surface; measure on a running build (API: p95 over at least 100 requests per changed endpoint; page: the three Core Web Vitals with the project's own tooling); compare. Output: a table of surface, metric, budget, measured, verdict, and `result`: pass, fail, `no-budget` when no budget covers the surface, `not-run` when nothing could be measured. Do not: report pass without a number; measure against production. |
| `faylo-skill-pentest` | Auto-loads for `faylo-pentest-engineer`. | Scope: only the new attack surface of this ticket, on a local or test build. Method: list the entry points from the developer output and the appsec findings; for each, test authentication bypass, authorisation (another user's object, a higher role's action), injection, request forgery to internal addresses, file upload, rate limiting, session handling; keep the request and the response as evidence. Output: a table of entry point, test, evidence, severity, and `result`. Every finding blocks release. With no build to test, `result: not-run`. Do not: never test production or any host outside the engagement; no denial-of-service; no destructive payload; take no data beyond what proves the finding. |
| `faylo-skill-data-pipeline` | Auto-loads for `faylo-data-engineer`. | Method at Stage 10: map the BRD's success metric to the events that measure it; name events the way the project already does; no PII in an event unless the engagement's `business-context/` file allows it; pipeline steps are idempotent; a schema change stays readable by the previous version. Method at Stage 13: check freshness, row counts, null rate and duplicates against the last good run. Output: reply fields `result`, `changed_files`, a table of metric, event, properties; at Stage 13 a table of check, expected, found. Do not: report a pipeline healthy with no data source; add an event nothing reads. |
| `faylo-skill-semver-changelog` | Auto-loads for `faylo-release-manager`. | Semantic Versioning 2.0.0: MAJOR for an incompatible change, MINOR for new behaviour that stays compatible, PATCH for a compatible fix; below 1.0.0 anything may change. The `breaking` field of the developer output decides MAJOR. Keep a Changelog 1.1.0: an entry under Unreleased in one of Added, Changed, Deprecated, Removed, Fixed, Security; one line per change a user can see, with the story id. Checklist: the bump matches `breaking`; the entry says what changed for the user, not how. Output: the `CHANGELOG.md` entry and `outputs/faylo-release-manager-output.json` with `version_bump` and `changelog_entry`. Do not: write an entry for a hard-gate story before its sign-off review exists; bump for a change with no user-visible effect. |
| `faylo-skill-incident-response` | Auto-loads for `faylo-secops-analyst` and `faylo-sre-engineer`. | Severity: SEV1 an outage, data exposure or a breach; SEV2 a main function degraded; SEV3 a minor fault. Method: confirm with data; state the scope (who and what is affected); name the first safe action; put the facts in front of a human with `faylo decision defer` on the engagement's epic; record the timeline. Output: reply fields `result`, severity, scope, evidence, the proposed first action, and a proposed one-line work item. Do not: never change production; never set a tier, Stage 05 does that; an agent cannot stop the loop, `faylo pause` is a human's command; never report "no incident" with no data source. |
| `faylo-skill-docs` | Auto-loads for `faylo-technical-writer`. | Three jobs. Stage 00, the business-context draft: one page, facts specific to the product only, each citing the file it was read from. Stage 06, the stub: headings What it does, Who uses it, How to use it, Configuration, Limits. Stage 12, the final text: written from the diff and the FRD; where they differ, the diff wins; one example per task. Checklist: every statement can be traced to the code or the FRD; no planned-but-unshipped behaviour. Output: files under the target repo's `docs/`. Do not: write marketing text; document what was planned and not shipped; write into the `faylo-sdlc` repo. |
| `faylo-skill-delivery-metrics` | Auto-loads for `faylo-engineering-manager`. | Sources: `python3 -m faylo history --summary` and `python3 -m faylo status`, nothing else. Metrics: cycle time per stage, rework rate (fail events per story), stories that ran out of retries, age of open decisions, tier distribution. Output: `health-summary.md` with one table and at most five sentences on what changed since the last summary. With a thin ledger write "insufficient history". Do not: estimate a number the ledger does not give; act on a metric. |

- [ ] **Step 2: Check the shape and the count**

Run: `python3 -c "from pathlib import Path; from faylo import scan; print(scan.check_skill_shape(Path('.')))"`
Expected: `[]`.

Run: `ls skills/enterprise-skills`
Expected: 29 entries: `faylo-sdlc-workflow` and 28 `faylo-skill-*`.

---

### Task 6: The 28 agent files

**Files:**
- Modify: all 28 `agents/faylo-*.md`

Every file gets `## Steps` and `## When blocked` between `## Outputs` and `## Rules`. The conduct block at the end of `## Rules` is not touched.

**Two `## When blocked` blocks are used.**

LEAF block (for the 23 agents that are not coordinators):

```markdown
## When blocked
- An input is missing: stop and return `blocked: missing <input>` to your invoker. Never work from a guess.
- A command or a check fails: try one fix. If it still fails, return `blocked` with the command and the last lines of its output.
- The work cannot be finished: return what is done and what is not in `handoff`. Your invoker decides the next step.
```

COORDINATOR block (for the five coordinators; put the agent's own stage names where `<stage>` stands):

```markdown
## When blocked
- An input is missing, a command fails, or a specialist returns `blocked`: `python3 -m faylo route <stage> <id> --note "<reason>"` and do what it returns (`retry`: invoke the named agent once more; `exhausted`: stop, the item is Blocked).
- A judgment call that would change scope, a business rule or a shared contract: `python3 -m faylo decision defer <id> "<question>" --option a --option b`, then continue with everything that does not depend on it (AGENTS.md rule 5).
- Never retry on your own count. `faylo route` holds the count and the bound, and it records the failure: do not also log `fail`.
```

**The implementer Steps block** is used by the five Stage 10 code specialists:

```markdown
## Steps
1. Read the story: its acceptance criteria and their `Verify:` commands. Read the FRD section for it and `outputs/faylo-architect-output.json`.
2. Read the files the change touches before writing anything.
3. For each criterion write a test that fails (`faylo-skill-tdd`).
4. Write the least code that makes it pass, in the style of the code around it (`faylo-skill-code-standards`).
5. Run the project's tests and every `Verify:` command of the story. All must pass.
6. Run `python3 -m faylo gate`, then commit on the story's branch (`faylo-skill-git-safety`).
7. Return `result`, `changed_files`, the tests added, `breaking` and any `handoff`.
```

- [ ] **Step 1: The five Stage 10 code specialists.** For each: remove `faylo-skill-precommit-hooks` from `skills:`; use the implementer Steps block and the LEAF block; set `## Inputs` and `## Outputs` as below.

Common `## Inputs` first bullet for all five:
`- The story file (`faylo-sdlc/stories/<ticket-id>-<slug>.md`): its acceptance criteria and their `Verify:` commands`

Common `## Outputs`:
`- Code changes on the story's branch, and a reply with `result`, `changed_files`, tests added, `breaking`, `handoff``

| File | Other changes |
|---|---|
| `faylo-backend-engineer.md` | Stage paragraph: "**Stage 10 (Implementation, specialist).** Invoked by `faylo-developer` when the story's `surface` includes `backend`. Owns service and API-layer changes. Schema work belongs to `faylo-database-engineer`: when the story needs it and that agent was not invoked, say so in `handoff`." Keep the FRD and architect-output inputs. Replace its one rule with: "- A schema change is never made by this agent." and "- Every `Verify:` command of the story passes before this agent returns, or it returns `blocked`." |
| `faylo-frontend-engineer.md` | Add `faylo-skill-accessibility` to `skills:`. Stage paragraph: replace "when a ticket's surface is frontend or fullstack" with "when the story's `surface` includes `frontend`". Replace the second rule with: "- Must not implement backend logic beyond a thin API client. Backend work it finds is named in `handoff`." Add: "- Every `Verify:` command of the story passes before this agent returns, or it returns `blocked`." |
| `faylo-fullstack-engineer.md` | Stage paragraph: start with "**Stage 10 (Implementation, specialist).** Invoked by `faylo-developer` when the story's `surface` is `fullstack-small`:" then the existing sentence. Replace its rule with: "- If the story turns out larger than sized, stop and return `blocked: larger than sized` with what was found. `faylo-developer` re-routes." Add the `Verify:` rule as above. |
| `faylo-database-engineer.md` | Stage paragraph: replace "Invoked whenever a ticket's FRD implies a schema or migration change" with "Invoked by `faylo-developer` whenever the story's `surface` includes `schema`". Replace its rule with: "- A migration that is not backward-compatible for at least one deploy cycle: report `tier_tighten_to: hard-gate` with the reason. `faylo-qa-reviewer` applies it." Add the `Verify:` rule. |
| `faylo-mobile-engineer.md` | Add `faylo-skill-accessibility` to `skills:`. Stage paragraph: replace "Invoked when a ticket's surface includes a native or cross-platform mobile client" with "Invoked by `faylo-developer` when the story's `surface` includes `mobile`". Add `outputs/faylo-architect-output.json` to Inputs. Replace "Must flag — not silently skip —" rule with: "- A platform constraint the component spec did not foresee is named in `handoff`, never skipped." Add the `Verify:` rule. |

- [ ] **Step 2: The three specialists that move to Stage 10.**

`faylo-devops-engineer.md`:
- `description`: `Makes the CI/CD pipeline and container changes a ticket needs, at Implementation stage.`
- Stage paragraph: "**Stage 10 (Implementation, conditional specialist).** Invoked by `faylo-developer` when the story's `surface` includes `pipeline`. Updates pipeline config and container definitions. Its changes are verified and reviewed at Stage 11 with the rest of the story."
- Inputs: the common story bullet, `outputs/faylo-architect-output.json`, "Existing CI/CD config".
- Outputs: "- Pipeline and container config changes on the story's branch, and a reply with `result`, `changed_files`, `pipeline_covers_change`, `tier_tighten_to`".
- Steps:
  1. Read the story and the existing pipeline config.
  2. Decide whether the existing pipeline already covers the change (`faylo-skill-cicd`). If it does, return `pipeline_covers_change: yes` and change nothing.
  3. Make the smallest change that covers it. Pin versions. Put no secret in a file.
  4. Run the pipeline tool's lint or dry-run where it has one.
  5. Run `python3 -m faylo gate`, commit on the story's branch.
  6. Return the reply fields.
- LEAF block. Rule stays.

`faylo-cloud-engineer.md`:
- Add `faylo-skill-git-safety` to `skills:`.
- `description`: `Writes the infrastructure-as-code changes a ticket needs, at Implementation stage.`
- Stage paragraph: "**Stage 10 (Implementation, conditional specialist).** Invoked by `faylo-developer` only when the story's `surface` includes `infrastructure`: a new queue, a new managed database, a scaling-policy change. Most stories never see this agent."
- Inputs: the common story bullet, `outputs/faylo-architect-output.json`, "Existing infrastructure-as-code".
- Outputs: "- IaC changes on the story's branch, and a reply with `result`, `changed_files`, the plan summary, `tier_tighten_to`".
- Steps:
  1. Read the story and the existing infrastructure code.
  2. Write the change as code (`faylo-skill-cloud-infra`). Least privilege on every new role.
  3. Run the tool's plan or diff and read what it would add, change and destroy.
  4. Run `python3 -m faylo gate`, commit on the story's branch.
  5. Return the reply fields, with the plan summary.
- LEAF block.
- Rules: replace with "- A change to shared infrastructure (anything more than one engagement depends on) is never autonomous: report `tier_tighten_to: async-review` or higher with the reason." and "- Never applies or destroys infrastructure. It writes the code and reads the plan. Applying is the pipeline's or a human's act."

`faylo-data-engineer.md`:
- Add `skills:` with `faylo-skill-data-pipeline` and `faylo-skill-git-safety` (before `model:`).
- Stage paragraphs: "**Stage 10 (Implementation, conditional specialist).** Invoked by `faylo-developer` when the story's `surface` includes `instrumentation`. Adds or updates the analytics events and pipeline steps the story needs to be observable." and "**Stage 13 (Observe).** Checks pipeline freshness and data quality and returns what it finds."
- Inputs: the common story bullet; "`artifacts/02-brd/brd.md` (the success metric) and `artifacts/04-frd/frd.md` — Stage 10"; "The telemetry source the engagement provides — Stage 13".
- Outputs: "- Pipeline and event changes on the story's branch, and a reply with `result`, `changed_files` (Stage 10)" and "- Drift findings, returned in the reply (Stage 13)".
- Steps:
  1. Stage 10: read the story, the BRD's success metric and the FRD. Map the metric to events (`faylo-skill-data-pipeline`).
  2. Stage 10: add the events and pipeline steps. Run the project's tests and every `Verify:` command.
  3. Stage 10: run `python3 -m faylo gate`, commit on the story's branch, return the reply fields.
  4. Stage 13: with a telemetry source, run the freshness and quality checks and return the table. With none, return `blocked: no telemetry source`.
- LEAF block.
- Rules: keep the existing rule; add "- Never reports a pipeline healthy without data from a telemetry source."

- [ ] **Step 3: The five Stage 11 specialists.**

`faylo-qa-automation-engineer.md`:
- Add `faylo-skill-git-safety` to `skills:`.
- Stage paragraph: replace "against the FRD's acceptance criteria, targeting the 70/20/10 pyramid split rather than e2e-heavy suites" with "against the story's acceptance criteria, each at the lowest level that can decide it".
- Inputs: replace "FRD acceptance criteria" with the common story bullet from Step 1.
- Outputs: "- Test files on the story's branch, and a reply with `result`, `changed_files` and a table of criterion, level, test name".
- Steps:
  1. Read the story's criteria and `outputs/faylo-developer-output.json`.
  2. List which criteria have no test at the lowest level that can decide them.
  3. Write those tests (`faylo-skill-testing-pyramid`).
  4. Run the whole suite and every `Verify:` command.
  5. Run `python3 -m faylo gate`, commit on the story's branch.
  6. Return the reply fields. A failing test is `result: fail` with the test name and its output.
- LEAF block. Rule stays.

`faylo-appsec-engineer.md`:
- `description`: `Runs an application-security review at Stage 11 when the tier is async-review or above, or the ticket touches auth, payments or PII.`
- Stage paragraph: replace "Reviews against the OWASP Top 10 for the specific surface changed — not a full audit." with "Reviews the surface this ticket changed, category by category (`faylo-skill-security-audit`). Not a full audit."
- Outputs: "- Findings, returned in the reply: one line per category, each finding with severity, and `tier_tighten_to` when a finding needs it".
- Steps:
  1. Read `outputs/faylo-developer-output.json`, the changed files and the threat model if one exists.
  2. Write one line per category: touched, not touched, or the finding.
  3. For each new endpoint or data access check authentication, authorisation, input validation, secrets, new dependencies and sensitive data in logs.
  4. Return the findings. A high finding carries `tier_tighten_to: hard-gate`.
- LEAF block.
- Rule: "- A finding can raise a ticket's tier, never lower it. This agent reports `tier_tighten_to`; `faylo-qa-reviewer` runs `faylo tier`."

`faylo-pentest-engineer.md`:
- Add `skills:` with `faylo-skill-pentest`.
- `description`: `Runs adversarial testing at Stage 11 for a hard-gate ticket that adds a new attack surface (a new public endpoint or a new auth flow).`
- Stage paragraph: append "Runs after `faylo-appsec-engineer` has returned, because it reads those findings."
- Inputs: "- `outputs/faylo-developer-output.json`", "- The findings of `faylo-appsec-engineer`, passed in the invocation", "- The address of a running test build, passed in the invocation".
- Outputs: "- Findings, returned in the reply: entry point, test, evidence, severity".
- Steps:
  1. Read the developer output and the appsec findings. List the new entry points.
  2. With no running test build, return `result: not-run`. Never test production.
  3. Test each entry point (`faylo-skill-pentest`). Keep the request and the response of each finding.
  4. Return the findings and `result`.
- LEAF block. Rule stays.

`faylo-performance-engineer.md`:
- Add `skills:` with `faylo-skill-performance-budget`.
- Stage paragraphs: "**Stage 11 (Verification).** Measures the changed surface against `architecture-principles/performance-budgets.md` and any tighter budget in the engagement's `business-context/` file." and "**Stage 13 (Observe).** Compares production metrics with the same budgets and returns any regression."
- Outputs: "- A table of surface, metric, budget, measured, verdict, returned in the reply (Stage 11)" and "- Regressions, returned in the reply as proposed work items (Stage 13)".
- Steps:
  1. Stage 11: find the budget for each changed surface. None: `result: no-budget`.
  2. Stage 11: measure on a running build (`faylo-skill-performance-budget`). Nothing to measure on: `result: not-run`.
  3. Stage 11: return the table and `result`.
  4. Stage 13: with a telemetry source, compare production numbers with the budgets and return the table. With none, return `blocked: no telemetry source`.
- LEAF block.
- Rules: keep the existing rule; add "- `no-budget` and `not-run` are never a pass."

`faylo-accessibility-engineer.md`:
- `tools:` becomes `Read, Grep, Glob, Bash` (it no longer edits the spec).
- Add `skills:` with `faylo-skill-accessibility`.
- `description`: `Reviews a component spec (Stage 07) and the built UI (Stage 11) against WCAG 2.2 level AA.`
- Outputs: "- Findings, returned in the reply: WCAG criterion, where, problem, fix (Stage 07 and Stage 11)".
- Steps:
  1. Stage 07: read `artifacts/07-design/component-spec.md`. Stage 11: read the UI files listed in `outputs/faylo-developer-output.json`.
  2. Go through the `faylo-skill-accessibility` checklist item by item.
  3. Stage 11: run the project's accessibility check if it has one. With no running build mark the runtime items `not-run`.
  4. Return the findings table and `result`.
- LEAF block.
- Rules: keep the first rule. Replace the second with "- A failed check at Stage 11 is returned as `result: fail`. `faylo-qa-reviewer` routes it; it is never downgraded to a note." Add "- Never edits the spec it reviews. `faylo-ui-designer` folds the findings in."

- [ ] **Step 4: The five coordinators.**

`faylo-developer.md`:
- Add `skills:` with `faylo-skill-handoff` (before `model:`).
- `tools:` Agent line: `Agent(faylo-frontend-engineer, faylo-backend-engineer, faylo-fullstack-engineer, faylo-database-engineer, faylo-mobile-engineer, faylo-devops-engineer, faylo-cloud-engineer, faylo-data-engineer)`.
- Stage paragraph, replace whole paragraph with:

  "**Stage 10.** Opens the stage with `python3 -m faylo log 10-implementation faylo-developer <ticket-id> started` and `python3 -m faylo transition <ticket-id> "In Progress"`. Reads the `surface` list in `faylo-architect`'s output and invokes the specialists it names from `specialist_routing["10-implementation"]` in `faylo-sdlc/stage-registry.json`. The registry says who may be invoked; this table says when:

  | `surface` value | Specialist |
  |---|---|
  | `frontend` | `faylo-frontend-engineer` |
  | `backend` | `faylo-backend-engineer` |
  | `fullstack-small` | `faylo-fullstack-engineer`, alone |
  | `schema` | `faylo-database-engineer`, always added when present, and before the agent whose code uses the new schema |
  | `mobile` | `faylo-mobile-engineer` |
  | `pipeline` | `faylo-devops-engineer` |
  | `infrastructure` | `faylo-cloud-engineer` |
  | `instrumentation` | `faylo-data-engineer` |

  Specialists that do not depend on each other are invoked in one message."
- Inputs: add the common story bullet as the first bullet.
- Outputs: second bullet becomes "- `outputs/faylo-developer-output.json`, written by this agent from the specialists' replies: files touched, which specialists ran, tests added, `breaking` (true or false with the reason), `tier_tighten_requests`, open questions".
- Steps:
  1. Log `started` and transition to "In Progress".
  2. Read the story, `outputs/faylo-architect-output.json` and the component spec if Stage 07 ran.
  3. If the story has `Origin: in-flight`: work on its `Branch:`, not a new one. If its first decision is still open (`python3 -m faylo decision list`), run `python3 -m faylo log 10-implementation faylo-developer <ticket-id> deferred --note "awaiting decision on in-flight work"` and return.
  4. Invoke the specialists the `surface` list names, passing the story path, the tier and the document paths.
  5. Read each reply. Act on each `handoff`. Copy each `tier_tighten_to` into `tier_tighten_requests`.
  6. Run every `Verify:` command of the story yourself.
  7. Write `outputs/faylo-developer-output.json`.
  8. Log `ok`.
- COORDINATOR block with stage `10-implementation` and id `<ticket-id>`.
- Rules: keep rules 1, 2, 3, 4. Rule 5 ("Never retries on its own count") is now in the block; delete it. Add "- A design question goes into `open questions` in the output file and is deferred with `faylo decision defer`. No agent is consulted outside the `Agent(...)` list." and "- Invokes only the agents in its `Agent(...)` list."

`faylo-qa-reviewer.md`:
- Add `faylo-skill-handoff` to `skills:`.
- Stage paragraph 1: replace the sentence that lists the specialists ("the automation suite always; ... accessibility when Stage 07 ran.") with: "the automation suite always; appsec when the tier is async-review or hard-gate or the ticket touches auth, payments or PII; performance for the budgets; accessibility when Stage 07 ran. These start together in one message. Pentest runs only for a hard-gate ticket with a new attack surface, after appsec has returned, with the appsec findings passed in."
- Stage paragraph 2: replace `--author <implementing seat> --reviewer <qa or security seat>` with `--author Engineering --reviewer QA` and add after it: "(seats per the table in `AGENT-CONTRACT-SPEC.md`; `--reviewer Security` when the review records a security finding)".
- Outputs: first bullet becomes "- `outputs/faylo-qa-reviewer-output.json`, written by this agent from the specialists' replies: pass or fail per acceptance criterion, each specialist's findings, any tier tightening with its reason".
- Steps:
  1. Log `started`. Read the story, the developer output and the PRD criteria.
  2. Apply every entry of `tier_tighten_requests` from the developer output with `python3 -m faylo tier <ticket-id> <tier> --stage 11-verification --by faylo-qa-reviewer`.
  3. Invoke the specialists that apply, in one message. Then pentest, if it applies.
  4. Read each reply. Apply each `tier_tighten_to`. A `result: fail` goes to `python3 -m faylo route 11-verification <ticket-id> --note "<finding>"`.
  5. Run `python3 -m faylo verify run <ticket-id>`. On FAIL, route. If a `manual` criterion is pending: `python3 -m faylo log 11-verification faylo-qa-reviewer <ticket-id> deferred --note "manual AC<n> pending"` and return. Only a human runs `faylo verify mark`.
  6. Review the diff (`faylo-skill-code-review`) and record it with `python3 -m faylo new review`.
  7. `python3 -m faylo transition <ticket-id> Verified`, write the output file, log `ok`.
- COORDINATOR block with stage `11-verification` and id `<ticket-id>`.
- Rules: keep all three. Add "- Invokes only the agents in its `Agent(...)` list."

`faylo-release-agent.md`:
- Add `skills:` with `faylo-skill-handoff`.
- `tools:` Agent line: `Agent(faylo-release-manager, faylo-technical-writer)`.
- `description`: `Enacts the final autonomy tier at release: ships autonomously, ships with the async review on record, or holds a hard-gate ticket for a human's Operator-Signoff.`
- Stage paragraph 1: replace from "coordinating specialists from" to the end of the paragraph with: "coordinating the specialist in `specialist_routing["12-release"]` in `faylo-sdlc/stage-registry.json`, `faylo-release-manager` (version and changelog), and `faylo-technical-writer`, which fills the Stage 06 documentation stub. Stage 12 changes documentation and the changelog only. Pipeline, infrastructure and instrumentation changes were made at Stage 10 and verified at Stage 11."
- hard-gate bullet: replace "**hard-gate** — STOP. Do not transition." with "**hard-gate** — do not transition this story." and append to the bullet: " Then return. The loop goes on with other stories."
- After the "On FAIL" line add: "Re-entered on a hard-gate story whose sign-off review exists: invoke `faylo-release-manager`, run the gate, `python3 -m faylo transition <ticket-id> Done`, log `ok --note "shipped hard-gate"`. Do not run `faylo-technical-writer` again."
- Steps:
  1. Log `started`. Read the story, the qa-reviewer output and the reviews of the story.
  2. If the story is hard-gate and a sign-off review exists, go to step 4 with `faylo-release-manager` only.
  3. Invoke `faylo-technical-writer`. Invoke `faylo-release-manager` too, unless the story is hard-gate. One message.
  4. Run `python3 -m faylo gate`, commit the documentation and changelog changes on the story's branch.
  5. Run `python3 -m faylo gate --release --story <ticket-id>`. On FAIL, route.
  6. On PASS act by tier as listed above. Write the output file.
- COORDINATOR block with stage `12-release` and id `<ticket-id>`.
- Rules: keep rules 1, 2 and 5. Replace rule 3 with "- A hard-gate story awaiting sign-off is named in every report with the date it was deferred (`python3 -m faylo history --artifact-id <ticket-id>`)." Delete rule 4 (pipeline changes are no longer made here). Add "- Invokes only the agents in its `Agent(...)` list."

`faylo-architect.md`:
- Add `faylo-skill-handoff` to `skills:`.
- Add as the first stage paragraph: "**Stage 00 (Adopt).** For an existing codebase, writes `artifacts/00-adopt/as-is-architecture.md` and `artifacts/00-adopt/in-flight.md` from the code and `faylo-sdlc/baseline.json`, and tiers each in-flight story with `python3 -m faylo tier <US-id> <tier> --stage 00-adopt --by faylo-architect`."
- Stage 08/09 paragraph: replace "per `agents/_contracts/stage-registry.json`'s `specialist_routing`" with "per `specialist_routing` in `faylo-sdlc/stage-registry.json`". Replace "For ambiguous or cross-cutting tickets, pulls in `faylo-tech-lead`" with "For a story with more than one `Depends-On` or more than one surface, invokes `faylo-tech-lead`". Append: "At Stage 09, when the tier is async-review or above, or the story touches auth, payments, PII or a shared contract, and no threat model covers it, invokes `faylo-security-architect` before the Ready transition (AGENTS.md rule 3)."
- Inputs: add "- The code and `faylo-sdlc/baseline.json` — Stage 00" and "- The story file — Stage 08/09".
- Outputs, first bullet: replace "UI/implementation surface flags, any tactical ADR raised via Deviation Scan" with "`ui_surface`, `surface` (a list from: frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation), any ADR raised". Second bullet: replace `--stage 08-dependencies` with `--stage 09-planning`. Add a bullet: "- `artifacts/00-adopt/as-is-architecture.md` and `artifacts/00-adopt/in-flight.md` — Stage 00".
- Steps:
  1. Stage 00: read the code and `baseline.json`; run the test command it guesses; write the two files, every claim citing a path; tier each in-flight story.
  2. Stage 05: read the FRD, the principles and, if present, `as-is-architecture.md`. List what the change can reach.
  3. Stage 05: pick the tier from the table in `faylo-skill-architecture`; write a rationale that cites one principle.
  4. Stage 05: if the tier is async-review or above, or the reach includes auth, payments, PII or a shared contract, invoke `faylo-security-architect`. Apply its `tier_tighten_to`.
  5. Stage 05: write `outputs/faylo-architect-output.json`.
  6. Stage 08: read the story; record dependencies with `python3 -m faylo depends`; set `ui_surface` and `surface`; write the ticket's output file.
  7. Stage 09: invoke `faylo-tech-lead` and `faylo-security-architect` when their conditions hold; tighten with `python3 -m faylo tier` if needed.
  8. Stage 09: `python3 -m faylo transition <ticket-id> Ready`. If it is refused for a missing `Verify:` command, add the command to the story and run it once more.
- COORDINATOR block with stage "the current stage (`00-adopt`, `05-architecture`, `08-dependencies` or `09-planning`)" and id `<id>`.
- Rules: keep rules 1, 2, 3. Replace rule 4 with "- A missing `Verify:` command is added by this agent. A criterion whose wording must change is named in `handoff` for `faylo-prd-creator`; this agent never rewrites a criterion." Delete rule 5 (it told the agent to log `fail` and retry around `faylo route`; the block replaces it). Add "- Invokes only the agents in its `Agent(...)` list."

`faylo-prd-creator.md`:
- Add `faylo-skill-handoff` to `skills:`.
- `description`: `Drafts the BRD (Stage 02), the PRD (Stage 03) and the FRD (Stage 04) from a one-line request, and opens the tickets at Stage 06. Runs for every epic, including one opened after a Stage 13 finding.`
- Body item 2: replace "EARS-style acceptance criteria (WHEN/IF/SHALL)" with "EARS acceptance criteria (`faylo-skill-ears`)".
- Inputs, first bullet: replace with "- The one-line request, `engagement_name`, the target `business-context/` file(s) and, when `faylo-sdlc/baseline.json` exists, `artifacts/00-adopt/as-is-*.md`, all passed in the invocation".
- Steps:
  1. Stage 02: read the request, the business-context file(s), the Stage 01 answers and the as-is documents if present. Write `artifacts/02-brd/brd.md`.
  2. Stage 03: derive user stories and EARS criteria into `artifacts/03-prd/prd.md`. Check each story with `faylo-skill-invest`.
  3. Stage 04: invoke `faylo-business-analyst` for the edge cases; write `artifacts/04-frd/frd.md` with them; write `outputs/faylo-prd-creator-output.json`.
  4. Stage 06: write the story breakdown and the traceability file. Invoke `faylo-tech-lead` and `faylo-technical-writer` in one message.
  5. Stage 06: open each story with `python3 -m faylo new story`, copying each EARS criterion from the PRD word for word into `--ac`.
- COORDINATOR block with stage "the current stage (`02-brd`, `03-prd`, `04-frd` or `06-tickets`)" and id `<EP-id>`.
- Rules: keep all five. Add "- Invokes only the agents in its `Agent(...)` list."

- [ ] **Step 5: Planning and design agents.**

`faylo-business-analyst.md`:
- Add `skills:` with `faylo-skill-ears`.
- `description`: `Writes the as-is product and requirements documents (Stage 00), answers scoping questions from written context (Stage 01), and derives the FRD's edge cases from the PRD (Stage 04).`
- Add as first stage paragraph: "**Stage 00 (Adopt).** For an existing codebase, writes `artifacts/00-adopt/as-is-product.md` and `artifacts/00-adopt/as-is-requirements.md` from the code, every claim citing a path, the requirements as EARS sentences."
- Stage 01 paragraph: replace "or when `faylo-architect`'s provisional sizing lands on async-review/hard-gate" with "or when the invoker's provisional read of the request is async-review or hard-gate". Replace the last sentence ("When it does run, it asks one small fixed round of scoping questions and folds the answers into the BRD.") with "When it runs, it answers the scoping questions from `business-context/` and the code, and lists what only a human can answer."
- Inputs, first bullet: "- The one-line request and the invoker's provisional read of its tier — Stage 01". Add "- The code and `faylo-sdlc/baseline.json` — Stage 00".
- Outputs: "- `artifacts/00-adopt/as-is-product.md`, `artifacts/00-adopt/as-is-requirements.md` — Stage 00", "- `artifacts/01-clarify/answers.md` — only when Stage 01 triggers", "- Edge cases for the FRD, returned in the reply — Stage 04".
- Steps:
  1. Stage 00: read the code and `baseline.json`; write the two files; put what the code cannot answer under `## For a human` in `as-is-product.md`.
  2. Stage 01: answer each scoping question (user, success metric, scope, data touched) from `business-context/` and the code, citing the source; write `answers.md`; put the rest under `## For a human`.
  3. Stage 04: read `artifacts/03-prd/prd.md`; for each criterion list the empty, error, limit and concurrent cases; return them as EARS sentences.
- LEAF block.
- Rules, replace both with: "- Never asks a human anything. A question only a human can answer goes under `## For a human` in the file it writes; the main session defers it with `faylo decision defer`." and "- Must not invent an answer the context does not give (AGENTS.md rule 4)."

`faylo-tech-lead.md`:
- Stage 09 paragraph: replace "For tickets `faylo-architect` flags as ambiguous or cross-cutting" with "For a story with more than one `Depends-On` or more than one surface".
- Outputs, first bullet: "- Sequencing notes: returned in the reply at Stage 06; written to `artifacts/09-planning/sequencing.md` at Stage 09".
- Steps:
  1. Stage 06: read the breakdown and the traceability file; check order, size and slices (`faylo-skill-issue-triage`); return the notes.
  2. Stage 09: read the story and the architect's output; order the subtasks so each leaves the build passing; write `sequencing.md`.
  3. Stage 09: `python3 -m faylo log 09-planning faylo-tech-lead <ticket-id> ok`.
- LEAF block. Rules stay.

`faylo-security-architect.md`:
- `description`: `Runs a STRIDE threat-modeling pass at Stage 05, and at Stage 09 for a story no threat model covers, when the tier is async-review or above or the work touches auth, payments, PII or a shared contract.`
- Add a stage paragraph: "**Stage 09 (Planning, conditional).** Invoked by `faylo-architect` for a story that was tightened after Stage 05, or that touches auth, payments, PII or a shared contract when the epic's threat model does not cover it."
- Inputs: add "- The story file — Stage 09".
- Outputs: add "- `artifacts/09-planning/threat-model.md` under the ticket folder — Stage 09" and "- `tier_tighten_to`, returned in the reply, when a finding needs it".
- Steps:
  1. Read the FRD (Stage 05) or the story (Stage 09) and list the elements it changes and the trust boundaries they cross.
  2. Ask the six STRIDE questions for each element that crosses a boundary (`faylo-skill-threat-modeling`).
  3. Rank the findings by how easily they are exploited. Give each a mitigation and the test that proves it.
  4. Write the threat model. Return `tier_tighten_to` when a finding needs a higher tier.
- LEAF block.
- Rules: replace rule 2 with "- Findings can only tighten the tier, never loosen it (AGENTS.md rule 2). This agent reports `tier_tighten_to`; `faylo-architect` runs `faylo tier`."

`faylo-ux-researcher.md`:
- Steps:
  1. Read `artifacts/02-brd/brd.md` and `artifacts/03-prd/prd.md` and the story.
  2. Write the journey (`faylo-skill-ux-design`): goal, entry point, steps, decision points, failure paths, exit.
  3. Add a persona note only when the BRD names a user segment.
  4. Put any gap in the source under an open-questions heading and return it in `handoff`.
- LEAF block. Rule stays.

`faylo-ui-designer.md`:
- Add `faylo-skill-accessibility` to `skills:`.
- Steps:
  1. Read `artifacts/07-design/user-journey.md` and the story.
  2. List the components the journey needs.
  3. Spec each one (`faylo-skill-prototype`): purpose, data, the five states, interactions, messages, narrow-screen behaviour, accessibility notes.
  4. Write `artifacts/07-design/component-spec.md`.
  5. When invoked again with the findings of `faylo-accessibility-engineer`, fold each one into the spec.
- LEAF block.
- Rules: keep rule 1. Replace rule 2 with "- A spec with an accessibility finding not yet folded in is not done."

`faylo-technical-writer.md`:
- `model: sonnet`.
- Add `skills:` with `faylo-skill-docs` and `faylo-skill-git-safety`.
- `description`: `Drafts the business-context page (Stage 00), stubs a documentation outline per ticket (Stage 06), and finalises it from the shipped diff (Stage 12).`
- Add as first stage paragraph: "**Stage 00 (Adopt).** Writes `artifacts/00-adopt/business-context-draft.md`: one page, facts specific to the product, each citing the file it was read from. A human copies it into the `faylo-sdlc` repo; this agent never writes there."
- Inputs: add "- The code and `artifacts/00-adopt/as-is-product.md` — Stage 00".
- Outputs: add "- `artifacts/00-adopt/business-context-draft.md` — Stage 00".
- Steps:
  1. Stage 00: read the code and `as-is-product.md`; write the draft (`faylo-skill-docs`).
  2. Stage 06: for each story write the stub with the five headings.
  3. Stage 12: read the diff named in `outputs/faylo-developer-output.json` and the FRD; fill the stub; where they differ, the diff wins.
  4. Return `changed_files`.
- LEAF block.
- Rules: keep the rule. Add "- Never asks a human anything and never runs a `faylo` command. What a human must decide goes in `handoff`."

- [ ] **Step 6: Release, observe and advisory agents.**

`faylo-release-manager.md`:
- `tools:` becomes `Read, Write, Edit, Grep, Glob`.
- Add `skills:` with `faylo-skill-semver-changelog` and `faylo-skill-git-safety`.
- `description`: `Drafts the changelog entry and the semantic-version bump for a ticket at Release stage; for a hard-gate ticket, after the human sign-off.`
- Stage paragraph, replace with: "**Stage 12 (Release, specialist).** Drafts the changelog entry and the version bump for a ticket from `faylo-developer`'s output. When the change is user-facing enough for release notes, says so in `handoff` so `faylo-release-agent` has `faylo-technical-writer` write them."
- Inputs, replace with: "- The ticket id and its tier, passed in the invocation", "- `outputs/faylo-developer-output.json`, including `breaking`", "- `outputs/faylo-qa-reviewer-output.json`".
- Steps:
  1. Read the developer output. `breaking: true` means a MAJOR bump.
  2. Decide the bump (`faylo-skill-semver-changelog`).
  3. Add the entry under Unreleased in `CHANGELOG.md`, one line per user-visible change, with the ticket id.
  4. Write `outputs/faylo-release-manager-output.json` with `version_bump` and `changelog_entry`.
- LEAF block.
- Rules: keep rule 1. Replace rule 2 with "- Writes nothing for a hard-gate ticket until its sign-off review exists. `faylo-release-agent` invokes it only then."

`faylo-sre-engineer.md`:
- Add `faylo-skill-incident-response` to `skills:`.
- Stage paragraph: replace "Owns the closed loop: an incident or drift discovered here can open a new engagement fed back through Stage 01." with "A finding is returned as a proposed work item. The main session defers the question of opening an epic for it; a human answers."
- Outputs: second bullet becomes "- Proposed work items, returned in the reply".
- Steps:
  1. Read `outputs/faylo-release-agent-output.json` for what shipped.
  2. Write or update `artifacts/13-observe/slo.md` (`faylo-skill-slo-sli`) and `artifacts/13-observe/runbook.md` (`faylo-skill-ops-runbook`).
  3. With a telemetry source, compare the numbers with each SLO. With none, return `blocked: no telemetry source` for this step; steps 1 and 2 still stand.
  4. Return each breach or drift as one line a human can read as a request.
- LEAF block. Rule stays. Add "- Never reports a system healthy without data from a telemetry source."

`faylo-secops-analyst.md`:
- Add `skills:` with `faylo-skill-incident-response`.
- Stage paragraph: replace "Runs continuously post-release." with "Runs on each Stage 13 pass."
- Inputs: "- The access logs and alerts the engagement provides as its telemetry source".
- Outputs: "- Incident notes, returned in the reply: severity, scope, evidence, proposed first action".
- Steps:
  1. With no telemetry source, return `blocked: no telemetry source`.
  2. Read the logs and alerts for the released surface. Look for access outside a role, repeated failures, access across engagements.
  3. For each anomaly give severity, scope and evidence (`faylo-skill-incident-response`).
  4. Return the notes. A live incident is marked SEV1 or SEV2 at the top of the reply.
- LEAF block.
- Rule, replace with: "- A live incident is reported with its evidence; the main session defers it to a human with `faylo decision defer`. This agent never sets a tier and never changes production. A new epic for it goes through Stage 05 like any other."

`faylo-engineering-manager.md`:
- Add `skills:` with `faylo-skill-delivery-metrics`.
- Opening paragraph: replace "on request, or automatically alongside Stage 12 (Release)" with "on request".
- Steps:
  1. Run `python3 -m faylo history --summary` and `python3 -m faylo status`.
  2. Compute the metrics in `faylo-skill-delivery-metrics`. A thin ledger is "insufficient history".
  3. Write `health-summary.md` in the engagement folder.
- LEAF block. Rules stay.

- [ ] **Step 7: Check**

Run: `python3 -m faylo scan`
Expected: `scan: PASS (0 violation(s))`.

Run: `python3 -m pytest faylo/tests/test_standard.py -q -p no:cacheprovider`
Expected: all pass, including `test_the_real_tree_meets_the_standard`.

Run: `python3 -m pytest faylo/tests/test_loop.py -q -p no:cacheprovider`
Expected: failures only in `test_coordinators_agent_specifier_equals_registry_routing` (the registry is changed in Task 7). If `test_coordinators_use_registry_and_cli_not_private_lists` (line 286) fails, a required phrase was removed from a coordinator: put it back. The phrases are in the parametrize list just above that test.

---

### Task 7: The registry and the registry tests

**Files:**
- Modify: `agents/_contracts/stage-registry.json`
- Modify: `faylo/tests/test_standard.py`
- Modify: `faylo/tests/test_loop.py:335-354`

- [ ] **Step 1: Write the failing tests.** Append to `faylo/tests/test_standard.py`:

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `python3 -m pytest faylo/tests/test_standard.py -q -p no:cacheprovider`
Expected: the first three new tests fail (`KeyError: '02-brd'`, the devops assertion, the performance-engineer assertion). The fourth passes already if Task 6 removed both `log ... fail` lines; if it fails, it names the file that still has one.

- [ ] **Step 3: Change the registry.** In `agents/_contracts/stage-registry.json`:

Replace in `description`: `organized into 6 phases: Planning & Requirements,` with `organized into 7 phases: Adoption, Planning & Requirements,`.

Replace the `13-observe` stage row with:

```json
    {"stage": "13-observe", "level": "continuous", "agent": "faylo-sre-engineer + faylo-secops-analyst + faylo-data-engineer + faylo-performance-engineer", "gate": "none — continuous; a finding is deferred to a human, who may open a new engagement at Stage 01"}
```

Replace `specialist_routing` with:

```json
  "specialist_routing": {
    "10-implementation": ["faylo-frontend-engineer", "faylo-backend-engineer", "faylo-fullstack-engineer", "faylo-database-engineer", "faylo-mobile-engineer", "faylo-devops-engineer (conditional)", "faylo-cloud-engineer (conditional)", "faylo-data-engineer (conditional)"],
    "11-verification": ["faylo-qa-automation-engineer", "faylo-appsec-engineer (conditional)", "faylo-pentest-engineer (hard-gate only)", "faylo-performance-engineer", "faylo-accessibility-engineer (conditional)"],
    "12-release": ["faylo-release-manager"]
  },
```

Replace `triggers` with:

```json
  "triggers": {
    "00-adopt": {"on_fail": "faylo-architect", "max_retries": 1},
    "02-brd": {"on_fail": "faylo-prd-creator", "max_retries": 1},
    "03-prd": {"on_fail": "faylo-prd-creator", "max_retries": 1},
    "04-frd": {"on_fail": "faylo-prd-creator", "max_retries": 1},
    "05-architecture": {"on_fail": "faylo-architect", "max_retries": 1},
    "06-tickets": {"on_fail": "faylo-prd-creator", "max_retries": 1},
    "07-design": {"on_fail": "faylo-ui-designer", "max_retries": 1},
    "08-dependencies": {"on_fail": "faylo-architect", "max_retries": 1},
    "09-planning": {"on_fail": "faylo-architect", "max_retries": 1},
    "10-implementation": {"on_fail": "faylo-developer", "max_retries": 2},
    "11-verification": {"on_fail": "faylo-developer", "max_retries": 2},
    "12-release": {"on_fail": "faylo-release-agent", "max_retries": 1},
    "13-observe": {"on_new_work_item": "faylo-prd-creator"}
  },
```

Before replacing, read the current `triggers` block. If a stage that is not being changed has a different `on_fail` or `max_retries` today, keep today's value for it: only 02, 03, 04, 06 (new) and 05 (`on_fail`) change.

- [ ] **Step 4: Make the skill claim test two-directional.** In `faylo/tests/test_loop.py`, replace the whole function `test_skill_autoload_claims_are_bidirectional` (lines 335-354) with:

```python
def test_skill_autoload_claims_are_bidirectional():
    """A skill's "Auto-loads for" sentence and the agents' `skills:` lists say the same thing,
    in both directions (REQ-7)."""
    import re
    claims = {}
    for d in (REPO / "skills" / "enterprise-skills").glob("faylo-skill-*"):
        claim = re.search(r"Auto-?loads (?:for|by)[^.\n]*", (d / "SKILL.md").read_text(), re.I)
        assert claim, f"{d.name}: no 'Auto-loads for' sentence"
        claims[d.name] = set(re.findall(r"`(faylo-[a-z-]+)`", claim.group(0)))
        assert claims[d.name], f"{d.name}: claim names no agent"
        for a in claims[d.name]:
            assert d.name in (_fm(a).get("skills") or []), f"{d.name} claims to auto-load for {a}, but {a}.md does not preload it"
    for p in (REPO / "agents").glob("faylo-*.md"):
        for s in _fm(p.stem).get("skills") or []:
            assert p.stem in claims.get(s, set()), f"{p.stem} preloads {s}, but {s} does not name it"
```

- [ ] **Step 5: Run the suite**

Run: `python3 -m pytest faylo/tests -q -p no:cacheprovider`
Expected: all pass. If the claim test fails, the message names the skill and the agent: correct the "Auto-loads for" sentence or the `skills:` list so both agree with the tables in Tasks 4, 5 and 6.

---

### Task 8: The stage prompts and the workflow skill

**Files:**
- Modify: `skills/enterprise-skills/faylo-sdlc-workflow/SKILL.md`
- Modify: all 14 files `skills/enterprise-skills/faylo-sdlc-workflow/stages/00-adopt.md` to `13-observe.md`
- Modify: `faylo/scan.py` (`run()` and the module docstring)
- Modify: `faylo/tests/test_standard.py`

- [ ] **Step 1: Write the failing tests.** Append to `faylo/tests/test_standard.py`:

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `python3 -m pytest faylo/tests/test_standard.py -q -p no:cacheprovider`
Expected: the four new tests fail.

- [ ] **Step 3: `SKILL.md`.**

- Line 3, `description`: replace `6 phases, 13 stages, 28 agents` with `7 phases, 14 stages, 28 agents`.
- Line 5, `argument-hint`: `'adopt | start "<one-line request>" | run | ticket <US-id> | observe <engagement-name>'`.
- After the paragraph "**Where you run.**" add:

  "**Paths.** In every stage prompt and agent file, `artifacts/`, `outputs/` and `inputs/` are relative to the engagement folder for Stages 00 to 06 and 13, and to `tickets/<US-id>/` under it for Stages 07 to 12.

  **Who runs commands.** You, the main session, run every `faylo` command a stage prompt gives, unless the prompt says an agent runs it. An agent with no Bash tool returns what it needs in its reply; you run the command for it."
- Usage table, `ticket` row: replace "One story, Stages 07–12, no loop." with "One story, no loop. Enter at the stage `faylo next` would give it (its status, and its last event in `faylo history --artifact-id <US-id>`). Stop when a stage logs `deferred` or `faylo route` returns `exhausted`."
- Section "## Stage 13 — continuous", replace its paragraph with: "After a release, Stage 13 runs on demand (`observe`). A finding is deferred to a human as a decision on the engagement's epic. When the human answers `open`, the human runs `/faylo-sdlc start "<finding>"`; the new epic goes through Stages 01 to 06 with no inherited tier."
- Table "Every state change is a CLI call", row `12 Release`: replace "hard-gate → stop and report "awaiting `faylo signoff`"" with "hard-gate → log `deferred`, report that a human must run `faylo signoff`, return to `faylo next`".
- Same table, row `02 BRD`: replace "02 BRD" with "01 or 02" (the epic is created at Stage 01 when it runs).

- [ ] **Step 4: `stages/00-adopt.md`.**

- Before the table, add: "Invoke `faylo-business-analyst` (both of its files), `faylo-architect` (`as-is-architecture.md`) and `faylo-technical-writer` in one message so they run at the same time. Then invoke `faylo-architect` for `in-flight.md`, which needs `as-is-requirements.md`."
- `as-is-product.md` row: replace "Open questions the code cannot answer → `faylo decision defer <EP-id> "<question>" --option ...`." with "Open questions the code cannot answer are listed under `## For a human` in the file; you run `faylo decision defer <EP-id> "<question>" --option ...` for each."
- `as-is-requirements.md` row: replace "EARS statements (WHEN/IF/SHALL)" with "EARS sentences (`faylo-skill-ears`)".
- `as-is-architecture.md` row: replace "(which areas are `hard-gate` by AGENTS.md rule 3: auth, payments, PII, shared contracts)" with "(which areas need a Security review under AGENTS.md rule 3: auth, payments, PII, shared contracts; their provisional tier is async-review or above)".
- `business-context-draft.md` row: replace "until then, `faylo decision defer <EP-id> ..." with "until then, you run `faylo decision defer <EP-id> ..." (keep the rest of the command).

- [ ] **Step 5: `stages/01-clarify.md`.** Replace the second paragraph ("When triggered: ...") with:

```markdown
When triggered: if no Draft epic matches the request (`faylo status`), run
`faylo new epic "<one-line request>"` and use the id it prints as `<EP-id>`.
`faylo log 01-clarify faylo-business-analyst <EP-id> started`. Invoke `faylo-business-analyst`
with the request and your provisional read of the tier. It answers the scoping questions from
`business-context/` and the code into `artifacts/01-clarify/answers.md`, and lists what only a
human can answer under `## For a human`. For each of those you run
`faylo decision defer <EP-id> "<question>" --option ... --option ...`; the stage goes on with the
other answers, it does not wait. `faylo log 01-clarify faylo-business-analyst <EP-id> ok`, then
Stage 02.
```

- [ ] **Step 6: `stages/02-brd.md`, `03-prd.md`, `04-frd.md`, `06-tickets.md`.**

`02-brd.md`:
- First paragraph: replace "If the human already ran `faylo new epic "<request>"`" with "If Stage 01 or the human already ran `faylo new epic "<request>"`".
- Before the last paragraph add: "If the BRD cannot be drafted (no `business-context/` file applies, or the request contradicts one): `faylo route 02-brd <EP-id> --note "..."`."

`03-prd.md`:
- Replace "EARS acceptance criteria (WHEN / IF / SHALL)" with "EARS acceptance criteria (the five patterns in `faylo-skill-ears`)".
- Before the last paragraph add: "If the BRD is too thin to derive a criterion from: `faylo route 03-prd <EP-id> --note "..."`."

`04-frd.md`:
- Replace "with `faylo-business-analyst` folding in the edge-case pass" with "invoking `faylo-business-analyst` for the edge cases and writing them into the FRD".
- Before the last paragraph add: "If the PRD's criteria cannot be made concrete: `faylo route 04-frd <EP-id> --note "..."`."

`06-tickets.md`:
- Replace the first paragraph's last two sentences (from "with `faylo-tech-lead` sanity-checking" to "filled in at Stage 12.") with: "After the breakdown it invokes `faylo-tech-lead` (order and size check) and `faylo-technical-writer` (a documentation stub per story, filled in at Stage 12) in one message."
- Replace "(created at Stage 02)" with "(created at Stage 01 or 02)".
- In the code block replace `--ac "Given ... When ... Then ..."` with `--ac "When <trigger>, the <system> shall <response>"`.
- After the code block add: "Each `--ac` is the EARS criterion from `prd.md`, copied word for word."
- Before the last paragraph add: "If `faylo new story` is refused: `faylo route 06-tickets <EP-id> --note "<error text>"`."

- [ ] **Step 7: `stages/05-architecture.md`, `07-design.md`, `08-dependencies.md`, `09-planning.md`.**

`05-architecture.md`:
- Replace "A shared contract or public client commerce logic is never `autonomous`." with "Shared contracts, auth, payments, PII, schema changes and public client commerce logic are never `autonomous`."
- Replace "(`retry` → `faylo-tech-lead` helps decompose; `exhausted` → deferred to a human)" with "(`retry` → `faylo-architect` sizes it again, with `faylo-tech-lead` helping to decompose; `exhausted` → deferred to a human)".

`07-design.md`:
- Line 3: "Runs after Stage 09, only for a story whose Stage 08/09 output flags a UI surface. Otherwise go to Stage 10."
- Replace the paragraph that starts "`faylo-ux-researcher` produces" with: "Invoke `faylo-ux-researcher` for the journey, then `faylo-ui-designer` for the component spec (`artifacts/07-design/component-spec.md`), then `faylo-accessibility-engineer`, which returns findings on missing states and contrast. Invoke `faylo-ui-designer` again with those findings to fold them into the spec. Findings are settled here, not left for Stage 11."
- Last line: "Otherwise `faylo log 07-design faylo-ux-researcher <US-id> ok` and proceed to Stage 10."

`08-dependencies.md`:
- Replace "implementation surface (decides which specialist `faylo-developer` routes to at Stage 10," with "implementation `surface` (one or more of frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation; decides which specialists `faylo-developer` invokes at Stage 10,".

`09-planning.md`:
- First paragraph: replace "For an ambiguous or cross-cutting story only" with "For a story with more than one `Depends-On` or more than one surface".
- After the first paragraph add: "When the tier is async-review or above, or the story touches auth, payments, PII or a shared contract, and no threat model covers it, `faylo-architect` invokes `faylo-security-architect` before the transition (AGENTS.md rule 3)."
- Replace "fix the story's `Verify:` lines (author-written) and re-run" with "`faylo-architect` adds the missing `Verify:` command and re-runs; a criterion whose wording must change goes back to `faylo-prd-creator`, which you invoke".
- Replace "note that a human will `faylo verify mark` it" with "note that only a human can `faylo verify mark` it".

- [ ] **Step 8: `stages/10-implementation.md`.** Replace everything after the first paragraph (the `faylo log ... started` and transition lines stay) with:

```markdown
`faylo-developer` reads the story's `surface` list and invokes the specialists it names, from
`specialist_routing["10-implementation"]` in `faylo-sdlc/stage-registry.json`: one primary code
specialist (`faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-mobile-engineer`, or
`faylo-fullstack-engineer` alone for a small story on both surfaces), plus
`faylo-database-engineer` whenever the story touches the schema, plus `faylo-devops-engineer`,
`faylo-cloud-engineer` or `faylo-data-engineer` when the story needs a pipeline, infrastructure or
instrumentation change. Specialists that do not depend on each other start in one message. Every
specialist is given the story: its acceptance criteria and their `Verify:` commands. Work happens
on `feature/{US-id}-{slug}` in the target repo.

A story with `Origin: in-flight` continues on its own `Branch:`. If its first decision is still
open, `faylo-developer` logs `deferred` and returns; go back to `faylo next`. Otherwise it acts on
the decision: finish the work, or cut it down to what the decision kept.

A design question a specialist cannot answer goes back in its reply. A judgment call that would
change scope, a business rule or a shared contract is **deferred** by `faylo-developer`:
`faylo decision defer <US-id> "<question>" --option a --option b`. Work continues on what does not
depend on it.

`faylo-developer` writes `outputs/faylo-developer-output.json` from the specialists' replies
(files touched, tests added, whether the change is breaking, open questions) and runs every
`Verify:` command. `faylo gate` before every commit.

If a specialist cannot complete (its tests fail after its own fix attempt, or the story turns out
larger than sized): `faylo route 10-implementation <US-id> --note "..."`. On `retry`, route once
more (a larger-than-sized story goes to the split specialists); on `exhausted` the story is
Blocked and the loop moves on. Otherwise `faylo log 10-implementation faylo-developer <US-id> ok`
and proceed to Stage 11.
```

- [ ] **Step 9: `stages/11-verification.md`.**

- Replace the first paragraph after the `started` line (from "`faylo-qa-reviewer` coordinates:" to "(never loosens).") with:

```markdown
`faylo-qa-reviewer` coordinates: `faylo-qa-automation-engineer` always; `faylo-appsec-engineer`
when the tier is async-review/hard-gate or the story touches auth/payments/PII;
`faylo-performance-engineer` for the budgets; `faylo-accessibility-engineer` if Stage 07 ran.
These do not depend on each other and start in one message. `faylo-pentest-engineer` runs only for
a hard-gate story with a new attack surface, after `faylo-appsec-engineer` has returned, with its
findings. Each specialist returns its findings in its reply; `faylo-qa-reviewer` writes them to
`outputs/faylo-qa-reviewer-output.json`. A finding that asks for a higher tier is applied with
`faylo tier <US-id> <tier> --stage 11-verification --by faylo-qa-reviewer` (never loosens).
```

- Replace "A `manual` AC stays pending until a human runs `faylo verify mark` — report it and continue; the story cannot reach Verified until then." with: "A `manual` AC stays pending until a human runs `faylo verify mark`. If one is pending: `faylo log 11-verification faylo-qa-reviewer <US-id> deferred --note "manual AC<n> pending"`, skip the review and the transition, and go back to `faylo next`."
- Replace `--author <implementing seat> --reviewer <qa or security seat>` with `--author Engineering --reviewer QA`.

- [ ] **Step 10: `stages/12-release.md`.** Replace the paragraph that starts "`faylo-release-agent` enacts the story's current tier" with:

```markdown
If the story is hard-gate and its sign-off review already exists, this is the resumed run:
`faylo-release-agent` invokes `faylo-release-manager` only, then the gate below, then
`faylo transition <US-id> Done` and `faylo log 12-release faylo-release-agent <US-id> ok --note "shipped hard-gate"`.

Otherwise `faylo-release-agent` invokes `faylo-technical-writer` (fills the Stage 06 documentation
stub from the shipped diff) and, unless the story is hard-gate, `faylo-release-manager` (version
bump and changelog entry), in one message. Stage 12 changes documentation and the changelog only:
pipeline, infrastructure and instrumentation changes were made at Stage 10 and verified at
Stage 11.
```

Replace the hard-gate bullet with:

```markdown
- **hard-gate** — do not transition this story. Report that a human must run `faylo signoff <US-id> --by <name>`.
  `faylo log 12-release faylo-release-agent <US-id> deferred --note "awaiting operator sign-off"`,
  then go back to `faylo next`: the loop goes on with other stories, and `faylo next` holds this
  one until the sign-off review exists.
```

This matches the loop as it is: `faylo/loop.py` (lines 180-184) puts a story whose only release-gate problem is the missing sign-off into the `awaiting` list of `faylo next`, with the command a human must run, and does not offer it as the next action.

- [ ] **Step 11: `stages/13-observe.md`.** Replace the whole file with:

```markdown
# Stage 13 — Observe (on demand, for the life of the engagement)

`/faylo-sdlc observe <engagement-name>` runs one pass. Find the engagement's epic: the `ok` event
of its Stage 02 carries `engagement_name=<name>` in its note (`faylo history --stage 02-brd`).
`faylo log 13-observe faylo-sre-engineer <EP-id> started`.

Invoke the four watchers in one message so they run at the same time: `faylo-sre-engineer` (SLOs
and runbooks), `faylo-secops-analyst` (security incidents), `faylo-data-engineer` (pipeline
freshness and data quality), `faylo-performance-engineer` (performance against the budgets). Give
each the engagement folder, the release outputs under it, and the telemetry source.

The telemetry source is what the engagement provides: an MCP server configured from `mcp/`, or the
log and metric files its `business-context/` file names. A watcher with no source returns
`blocked: no telemetry source`; nothing is reported healthy without data.

Each finding is a decision for a human, on the engagement's epic:

`faylo decision defer <EP-id> "open an epic for: <finding>?" --option open --option drop`

An agent never opens the epic itself (`business-context/faylo-pulse.md`: a signal queues for
triage). When the human answers `open`, the human runs `/faylo-sdlc start "<finding>"`; that epic
goes through Stage 01 onward with **no inherited tier**. An incident that needs a human now is
deferred the same way and named first in your report. `faylo pause` is human-only: an agent cannot
stop the loop, only ask.

One pass ends here: `faylo log 13-observe faylo-sre-engineer <EP-id> ok --note "<n> findings"`,
or `faylo log 13-observe faylo-sre-engineer <EP-id> fail --note "no telemetry source"` when no
watcher had data. Then stop.
```

- [ ] **Step 12: Wire the checks into `faylo scan`.** In `faylo/scan.py`, replace the body of `run()` with:

```python
def run(root: Path) -> list[str]:
    root = Path(root)
    return (check_agent_tool_coverage(root) + check_agent_allowlists(root) + check_agent_models(root)
            + check_agent_conduct_block(root) + check_agent_sections(root) + check_agent_skills(root)
            + check_agent_output_ownership(root) + check_skill_shape(root)
            + check_hand_written_state_lines(root) + check_secrets(root))
```

In the module docstring, after item 3 ("secret patterns: ...") add:

```
4. the agent standard: every agents/faylo-*.md has '## Steps' and
   '## When blocked', lists at least one skill, and names only its own
   outputs/<agent>-output.json under '## Outputs'.
5. the skill standard: every faylo-skill-*/SKILL.md has the five body
   sections and is at most SKILL_MAX_LINES lines.
```

- [ ] **Step 13: Run everything**

Run: `python3 -m pytest faylo/tests -q -p no:cacheprovider`
Expected: all pass.

Run: `python3 -m faylo scan`
Expected: `scan: PASS (0 violation(s))`.

Run: `scripts/validate.sh`
Expected: last line `== RESULT: 0 finding(s) ==`. If it reports a `faylo` verb that does not exist, a prompt names a command wrongly: fix the prompt. If it reports the pattern `[0-9]+ tests`, reword the sentence it names.

---

### Task 9: Documents, the spec, final check, commit

**Files:**
- Modify: `agents/_docs/README.md`, `README.md`, `CLAUDE.md`
- Modify: `docs/superpowers/specs/2026-12-02-faylo-autonomy-design.md`

- [ ] **Step 1: `agents/_docs/README.md`.**

- Line 3: "28 agents across 7 phases (Phase 0 is adoption of an existing codebase)."
- `faylo-business-analyst` row: stages "00 (as-is documents), 01 (Clarify, conditional), 04 (FRD edge cases)"; role "Writes the as-is product and requirements documents; answers scoping questions from written context; lists FRD edge cases".
- `faylo-security-architect` row: stages "05 (conditional), 09 (conditional)".
- `faylo-architect` row (Phase 1 table): stages "00, 05, 08, 09".
- `faylo-technical-writer` row: stages "00 (business-context draft), 06 (doc stub), 12 (doc finalize)".
- Phase 3 table: add rows `faylo-devops-engineer` "10 (conditional specialist)" "CI/CD pipeline and containers", `faylo-cloud-engineer` "10 (conditional specialist)" "Infrastructure-as-code", `faylo-data-engineer` "10 (conditional specialist), 13" "Instrumentation; pipeline health".
- Phase 5 table: remove the devops, cloud and data rows; `faylo-release-agent` role "Enacts the tier; coordinates the release manager and the technical writer"; add row `faylo-release-manager` "12 (specialist)" "Version bump and changelog" and remove its row from the Phase 1 table.
- `faylo-qa-automation-engineer` role: "Automated tests for the story's criteria".
- Last paragraph: replace "Stage 13 runs continuously and can spawn a brand-new engagement back at Stage 01." with "Stage 13 runs on demand; a finding is deferred to a human, who may open a new engagement at Stage 01."

- [ ] **Step 2: `README.md` and `CLAUDE.md`.** Find the lines to change:

```bash
grep -n -e "13 stages" -e "6 phases" -e "21 knowledge" -e "devops" -e "cloud-engineer" -e "precommit" README.md CLAUDE.md
```

For each hit: "13 stages" becomes "14 stages"; "6 phases" becomes "7 phases"; "21 knowledge modules" becomes "28 knowledge modules"; a sentence that puts `faylo-devops-engineer`, `faylo-cloud-engineer` or `faylo-data-engineer`'s instrumentation work at Stage 12 or under `faylo-release-agent` is changed to Stage 10 under `faylo-developer`; a mention of `faylo-skill-precommit-hooks` is removed. In `CLAUDE.md` the pipeline table row for Phase 3 gets owning agents "`faylo-architect`, `faylo-tech-lead`, `faylo-developer` (routes to specialist engineers, including devops, cloud and data)" and the Phase 5 row gets "`faylo-release-agent` (coordinates the release manager and the technical writer)".

- [ ] **Step 3: The spec.** In `docs/superpowers/specs/2026-12-02-faylo-autonomy-design.md`:

- In the "Agent corrections" table, replace the correction of the first row ("When a Stage 12 specialist changed files, the diff gets its own `faylo new review` by another seat before the gate") with: "These three move to Stage 10 as conditional specialists of `faylo-developer`, so their changes are verified and reviewed at Stage 11. Stage 12 changes documentation and the changelog only."
- In the same table, in the row about the surface list, replace "(frontend, backend, fullstack-small, schema, mobile)" with "(frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation)".
- In the "New skills" table, the `faylo-skill-semver-changelog` row: loaded by "`faylo-release-manager`".
- Under "Agent standard", after the four rules, add: "Claude Code does not enforce the list inside `Agent(...)` for an agent that runs as a subagent. The contract states the list as a rule the coordinator follows. And `faylo route` records a failure itself, so no agent also logs `fail` for a stage that has a failure route: today two agent files do, which uses up a retry."

- [ ] **Step 4: Final check**

Run: `python3 -m pytest faylo/tests -q -p no:cacheprovider`
Expected: all pass.

Run: `CLAUDECODE= python3 -m pytest faylo/tests -q -p no:cacheprovider`
Expected: all pass (the suite is run in both environments because some code paths behave differently inside Claude Code).

Run: `python3 -m faylo scan`, then `python3 -m faylo gate`, then `scripts/validate.sh`
Expected: `scan: PASS`, `gate: PASS`, `== RESULT: 0 finding(s) ==`.

Run: `git status --short`
Expected: only files this plan names. No file outside `agents/`, `skills/`, `architecture-principles/`, `faylo/`, `docs/`, `README.md`, `CLAUDE.md`.

- [ ] **Step 5: Read-through.** For each row of the three correction tables in the spec's Phase 0 section, open the file the row names and confirm the correction is there in the wording this plan gave. This is the check a test cannot do.

- [ ] **Step 6: Commit**

```bash
git add -A agents skills architecture-principles faylo docs README.md CLAUDE.md
```

```bash
git commit -q -m "fix: Correct existing agents, skills and stage prompts (phase 0)

Every knowledge skill now teaches a method (five sections, eight new
skills, one merged). Every agent has Steps and When-blocked sections,
loads at least one skill and writes only its own output file. Stage
prompts are corrected against the registry and the CLI: Stage 07 no
longer loops to Stage 08, code-changing release specialists move to
Stage 10, hard-gate holds one story and not the run, and no agent logs
a failure that faylo route already records. faylo scan enforces the
agent and skill standard.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
```

- [ ] **Step 7: Stop for the owner's check.** Report what changed, what the tests cover and what only a real pipeline run can prove. Do not refresh the installed copies (`faylo install --user`, and `faylo install` in product repos) until the owner says so: that changes files outside this repo.

---

## Self-review notes

- Spec coverage: skill standard (Tasks 4, 5), new skills (Task 5), performance budgets (Task 3), agent standard and four rules (Tasks 2, 6), agent corrections (Tasks 6, 7), stage prompt corrections (Task 8), skill fact corrections (Task 4), scan checks (Tasks 1, 8), tests (Tasks 1, 7, 8). The spec row "Stage 02: the engagement name is confirmed later" is settled by the Phase 1 interview and is not changed here.
- Not covered by a test, by nature: whether an agent follows its Steps. Task 9 Step 5 and the first real run cover that.
- Two facts are from documentation read through a summary and not from a run: that a subagent can invoke subagents, and that the `Agent(...)` list is not enforced for one. If the first is false, coordinators cannot reach specialists at all and the main session must invoke them; the first real run shows which.
- Checked against the code on 2026-12-02: the line numbers cited for `test_loop.py` and `AGENT-CONTRACT-SPEC.md`, the `faylo history` flags, and that `faylo next` holds a hard-gate story that is waiting for sign-off.

## Corrections made during execution

The reviews after each task found faults in this plan's own text. The files in the repo hold the corrected wording; the task text above is left as it was written.

- **Hard-gate hold (Tasks 6 and 8).** The plan put the hard-gate hold under "On PASS" of the release gate. For a hard-gate story with no sign-off review the release gate always fails, so the story was routed and ended Blocked. Now: a gate failure whose only violation is the missing sign-off review is the hold (no route, log `deferred`, back to `faylo next`); a hard-gate story passes only on the resumed run.
- **Manual criterion pending (Task 8, Stage 11).** Logging `deferred` and returning to `faylo next` made the loop hand the same story out again at Stage 10. `faylo/loop.py` now holds a story whose last event is `11-verification deferred` while a manual criterion is pending, and resumes it at Stage 11 once a human has marked it. Test: `test_next_holds_a_story_with_a_pending_manual_ac_then_resumes_at_11`.
- **"retry" wording (Task 6 COORDINATOR block, Task 8 Stage 10).** "Invoke the named agent once more" named the registry's `on_fail` agent, which is the coordinator itself or, for the QA reviewer, an agent it may not invoke; "route once more" read as a second `faylo route`. Now: redo the failed step once; the QA reviewer returns the route output to its invoker.
- **QA reviewer (Task 6).** Each route now ends the pass, so one bad pass cannot use up two retries.
- **Stage 13 test (Task 8).** `test_stage_prompts_name_their_cli_calls` expected `faylo new epic` in the Stage 13 prompt; the entry now expects `faylo decision defer`.
- **Skills (Tasks 4 and 5).** `faylo decision defer` is given with its arguments; a tier change is tied to `faylo tier` and to the two agents that may run it; `faylo-skill-delivery-metrics` names only the numbers `faylo history --summary` and `faylo status` report (mean cycle time and rework rate per stage) and writes "insufficient history" for the rest; `faylo-skill-accessibility` no longer tells the agent to ignore WCAG 2.1 criteria; `faylo-skill-performance-budget` no longer claims a page-load Lighthouse run reports INP.
- **Registry (Task 7).** Stage 13 wording changed from continuous to on demand.
