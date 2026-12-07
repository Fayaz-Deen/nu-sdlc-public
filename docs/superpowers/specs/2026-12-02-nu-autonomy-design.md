# Nu autonomy: interview first, then decide and run alone

Date: 2026-12-02. Approved by the owner in session on the same day.

## Goal

For every new request Nu asks its questions once, at the start, and then runs without stopping
for a human except where a human is required by rule. It gains the agents and workflows it lacks,
and it can work several stories at the same time.

## Owner's choices

| Question | Choice |
|---|---|
| When are the many questions asked? | At the start of each request. After that Nu runs alone. |
| How far may Nu decide by itself? | An agent decides when a written basis exists. No basis: deferred to a human. Hard-gate sign-off stays human. |
| Which new agents? | All four groups, 11 agents (listed in Phase 2). |
| Which new workflows? | Parallel run, hotfix, discovery, maintenance. |
| Interview depth | Adaptive, at most 40 questions. |
| Build order | Phases in order. The owner checks after each. |
| Added by the owner after approval | Correct how the existing agents and skills behave and are used, add more agents where a gap is shown, and strengthen the checks. This became Phase 0 and the additions marked in Phase 2. |
| Added by the owner after the gap review (2026-12-02) | Close five gaps before anything else is added: proof that agents behave, CI, a per-repo profile, checks enforced on the final commit, and a branch and pull request flow. This became Phase 1, Part A. |

## Approach chosen for self-decision

A new CLI verb with a basis check. Rejected: agents writing answers into a document (nothing
enforces it), and letting agents run `nu-sdlc decision resolve` (removes the human boundary and
checks no basis). The chosen approach keeps the repo's rule that state is decided by code.

## What does not change

- These stay human-only, blocked by the hook and refused by the code path when run by an agent:
  `nu-sdlc decision resolve`, `nu-sdlc verify mark`, `nu-sdlc signoff`, `nu-sdlc pause`, `nu-sdlc resume`,
  and any `Operator-Signoff` text.
- Phase 1 Part A adds two human-only commands to that list: `nu-sdlc profile set` and
  `nu-sdlc pr open`.
- Tier only tightens.
- A seat never reviews its own work.
- `nu-sdlc` stays Python 3.10+ standard library only.

## Phase 0: correct the existing agents and skills

This runs first. The new agents of Phase 2 copy the pattern of the existing ones, so the pattern
is fixed before it is copied.

### What is wrong today (measured on 2026-12-02)

- All 21 knowledge skills are one paragraph each: 8 lines, about 450 characters. A skill names
  a method and does not teach it. `nu-skill-threat-modeling` lists the six STRIDE words and
  nothing else.
- 11 of the 28 agents load no skill: `nu-developer`, `nu-release-agent`,
  `nu-pentest-engineer`, `nu-performance-engineer`, `nu-accessibility-engineer`,
  `nu-data-engineer`, `nu-business-analyst`, `nu-secops-analyst`,
  `nu-release-manager`, `nu-technical-writer` and `nu-engineering-manager`.
- `nu-skill-handoff` is loaded by no agent.
- Agent files are 23 to 48 lines. Most hold one rule of their own and the shared conduct block.
  They say what the agent owns, not how it works or what it does when it cannot finish.
- `nu-pentest-engineer` lists the findings of `nu-appsec-engineer` as an input. The
  Stage 11 prompt says the specialists do not depend on each other and starts them together.
- `nu-sdlc scan` passes on all of this. It checks the format of an agent file, not whether the
  agent can do its job.

### Skill standard

Every `nu-skill-*/SKILL.md` has this shape, in this order:

| Section | Holds |
|---|---|
| frontmatter | `name`, and a `description` that says what the skill gives and when it applies |
| `## Applies to` | The stage and the agents. The existing "Auto-loads for" sentence stays here, because a test matches it against each agent's `skills:` list. |
| `## Method` | Numbered steps the agent follows |
| `## Checklist` | Items with a yes or no answer that the agent checks before it reports |
| `## Output` | The exact shape of what the agent writes: a template or a table |
| `## Do not` | The common mistakes for this method |

Length: 40 to 100 lines. A skill is loaded in full into every agent that lists it, so the upper
bound is a cost limit, and one topic per skill stays the rule. Facts that carry a version (the
WCAG level, the OWASP list year) state the version.

The existing skills are rewritten to this standard.

### New skills for agents that have none

| Skill | Loaded by |
|---|---|
| `nu-skill-accessibility` (WCAG 2.2 level AA) | `nu-accessibility-engineer`, `nu-ui-designer`, `nu-frontend-engineer`, `nu-mobile-engineer` |
| `nu-skill-performance-budget` | `nu-performance-engineer` |
| `nu-skill-pentest` | `nu-pentest-engineer` |
| `nu-skill-data-pipeline` | `nu-data-engineer` |
| `nu-skill-semver-changelog` | `nu-release-manager` |
| `nu-skill-incident-response` | `nu-secops-analyst`, `nu-sre-engineer` |
| `nu-skill-docs` | `nu-technical-writer` |
| `nu-skill-delivery-metrics` | `nu-engineering-manager` |

`nu-skill-handoff` is added to the five coordinators, which are the agents that hand work on.
`nu-business-analyst` loads the existing `nu-skill-ears`, because it writes the FRD's edge
cases in that form. After this phase every agent loads at least one skill.

`nu-performance-engineer` treats budgets as a gate, but no file defines a budget. A new
`architecture-principles/performance-budgets.md` states them. Proposed defaults, for the owner to
change at review: API p95 latency 500 ms; and the published "good" Core Web Vitals limits for
pages: Largest Contentful Paint 2.5 s, Interaction to Next Paint 200 ms, Cumulative Layout Shift
0.1. An engagement's `business-context/` file may set tighter numbers.

### Agent standard

Two sections are added to the contract in `agents/_contracts/AGENT-CONTRACT-SPEC.md` and to every
agent file, between `## Outputs` and `## Rules`:

- `## Steps`: the ordered procedure, three to eight numbered steps, each naming the command or
  the file it touches.
- `## When blocked`: what the agent does when an input is missing, when a command fails, and
  when it cannot finish. The answer is always one of: report to the coordinator with the reason,
  `nu-sdlc decision defer`, or `nu-sdlc route`. It is never "continue on a guess". Today 19 of the
  28 files say nothing on this.

Four rules are added to the contract and applied to every file they touch:

- **One owner per output file.** A coordinator writes its own `outputs/<agent>-output.json`. A
  specialist returns its part in its reply and writes no file it does not own. Today 12
  specialists "append to" a coordinator's JSON file, several at the same time and three of them
  with no Write tool.
- **No agent reaches another agent it cannot invoke.** A specialist that needs another agent
  puts the question in a `handoff` field of its reply, and its coordinator makes the call. Today
  6 files and the Stage 10 prompt say "consults directly" or "hands off to" with no tool for it.
- **Only a coordinator changes a tier.** A specialist that sees a reason to tighten reports
  `tier_tighten_to` with the reason; the coordinator runs `nu-sdlc tier`. Today 4 files state a
  tier requirement they have no command to enact.
- **Every implementer and verifier gets the story.** Its acceptance criteria and their `Verify:`
  commands are in the Inputs of the five implementation specialists, `nu-developer` and
  `nu-qa-automation-engineer`, with the rule that every `Verify:` command passes before the
  agent returns. Today these agents are given the FRD and never the story they are checked
  against.

Claude Code does not enforce the list inside `Agent(...)` for an agent that runs as a subagent. The contract states the list as a rule the coordinator follows. And `nu-sdlc route` records a failure itself, so no agent also logs `fail` for a stage that has a failure route: today two agent files do, which uses up a retry.

The contract also gains a table that maps each agent to one of the five seats, so that
`nu-sdlc new review --author ... --reviewer ...` names seats the same way every time.

### Agent corrections

Found by an audit of all 28 agent files against the stage prompts, the registry and AGENTS.md.

| Where | Wrong today | Correction |
|---|---|---|
| Stage 12 and its specialists | `nu-devops-engineer`, `nu-cloud-engineer` and `nu-data-engineer` change files after Stage 11 has verified and reviewed the story; nobody reviews that diff | These three move to Stage 10 as conditional specialists of `nu-developer`, so their changes are verified and reviewed at Stage 11. Stage 12 changes documentation and the changelog only. |
| `nu-architect`, `nu-business-analyst`, `nu-technical-writer` | Stage 00 gives them the as-is documents; none of the three files mentions Stage 00 | A Stage 00 paragraph with its inputs and outputs in each |
| `nu-developer` and the five implementation specialists | Three agents claim the "fullstack" surface; the architect's surface flag has no defined values; no rule says who is picked | The architect's output names `surface` from a fixed list (frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation); `nu-developer` holds the routing table |
| `nu-architect` | On a failed step it logs `fail` and retries by its own count, around `nu-sdlc route` | It runs `nu-sdlc route` and does what the result says |
| `nu-architect`, Stage 09 | Security review happens once, at Stage 05; a story tightened later, or one that touches auth when its epic did not, reaches Ready with none (AGENTS.md rule 3) | Stage 09 invokes `nu-security-architect` before Ready when the tier is async-review or above, or the story touches auth, payments, personal data or a shared contract, and no threat model covers it |
| Stage 05 trigger | A failure is retried by `nu-tech-lead`, which has no Stage 05 role and cannot assign a tier | The trigger names `nu-architect` |
| Stage 13 watchers (four agents) | Inputs are "production telemetry"; no source is configured anywhere | With no source configured the agent logs `fail` with "no telemetry source" and stops; it reports nothing as healthy |
| Stage 13 | A finding opens an epic by itself; `business-context/nu-pulse.md` says a signal must never open a ticket without triage | A finding is deferred as a decision ("open an epic for this?"). Under Phase 1 `nu-decision-maker` may answer it only where a business-context file allows it. |
| `nu-performance-engineer` | With no budget defined it has nothing to measure and may pass | No budget for the surface: it reports `no-budget`, never pass |
| `nu-accessibility-engineer`, Stage 07 | It edits the spec it reviews, then reviews its own edits | It writes findings; `nu-ui-designer` folds them in |
| `nu-release-agent`, `nu-release-manager` | A hard-gate story never gets a changelog: notes are withheld before sign-off and nothing runs after it | On re-entry with a sign-off present, the release manager runs, then gate and transition |
| `nu-release-manager` | Decides major or minor with no input that says whether a change breaks anything | `nu-developer`'s output carries `breaking: true` or `false` with the reason |
| `nu-engineering-manager` | Says it runs "automatically alongside Stage 12"; nothing invokes it | It runs on request only; the sentence is removed |
| `nu-technical-writer` | On `haiku` while it drafts the business-context file other agents may not contradict | `sonnet` |
| Stage 00 prompt | Cites AGENTS.md rule 3 as requiring hard-gate; the rule requires a Security review | The wording follows the rule |
| Six descriptions | The `description` Claude Code picks the agent by is narrower or wider than the body (`nu-security-architect`, `nu-appsec-engineer`, `nu-pentest-engineer`, `nu-prd-creator`, `nu-technical-writer`, `nu-release-manager`) | Each states its real trigger and stages |
| `nu-release-agent`, `nu-tech-lead`, Stage 12 | "Past the SLA", "ambiguous or cross-cutting", "the ones that apply" have no test | Each gets a stated condition, for example: devops when the developer output lists pipeline or container files |

### Stage prompt corrections

Found by an audit of every stage prompt against the registry, the agent files and the CLI. Each
was checked against the file it conflicts with.

| Where | Wrong today | Correction |
|---|---|---|
| Stage 01, 02 | Stage 01 logs against an epic id, but the epic is created in Stage 02 | Stage 01 creates the epic when none matches; Stage 02 reuses it |
| Stage 07 | Says "skip to Stage 08" and "proceed to Stage 08"; the loop order is 08, 09, 07, 10 | Both say Stage 10 |
| Stage 06 | The example acceptance criterion is Given/When/Then; the PRD and Stage 11 use EARS | The example is an EARS sentence, copied from the PRD word for word |
| Stage 00, 01 | `nu-business-analyst` and `nu-technical-writer` are told to run `nu-sdlc decision defer`; neither has Bash | The agent lists its questions in its output; the main session runs the command. The allowlists stay narrow. |
| Stage 10 | "Specialists consult `nu-architect` directly"; no specialist can invoke an agent | A design question goes into the specialist's output; `nu-developer` defers it |
| Stage 10 | "Exactly one specialist", while schema changes always need `nu-database-engineer` | One primary specialist, plus `nu-database-engineer` in the same message when the story touches the schema |
| Stage 10 | Says nothing about `Origin: in-flight` stories that Stage 00 creates | Check out the story's branch; if its first decision is open, log `deferred` and return to `nu-sdlc next` |
| Stage 09 | The prompt has the architect fix `Verify:` lines; the architect's own rule sends that to `nu-prd-creator`, which it cannot invoke | The architect fixes a `Verify:` command. A change to the criterion's wording goes back to `nu-prd-creator` through the main session. |
| Stage 11 | Starts all specialists together; `nu-pentest-engineer` reads the appsec findings | Pentest runs after appsec; the others still start together |
| Stage 11 | A pending manual criterion falls through to "transition Verified", which fails | Log `deferred` with the criterion, skip review and transition, return to `nu-sdlc next` |
| Stage 12 | "hard-gate: STOP" can be read as stopping the whole run | Stop this story only: log `deferred`, return to `nu-sdlc next`, the loop goes on |
| Stage 12 | After a human signs off, the resumed story reruns every release specialist | With a sign-off review present: gate, transition to Done, log, nothing else |
| Stage 12 | `nu-release-manager` reads an output written after the gate; its hard-gate rule conflicts with running before sign-off | It reads the developer output and the tier; for hard-gate it runs on the resume path |
| Stage 13 | Watchers run one by one; the `observe` argument is unused; no stop condition; the empty-id log line never pairs | Start the four together; name the inputs; one pass then stop; log both events against the new epic |
| Stage 13 | Feeds findings into "Stages 02 to 06"; registry and CLAUDE.md say Stage 01; the registry row omits `nu-performance-engineer` | Stage 01 everywhere; add the agent to the row |
| Stage 13 agents | `nu-secops-analyst` pre-assigns hard-gate to an incident; the prompt and `nu-sre-engineer` say no inherited tier | No inherited tier; Stage 05 assigns it |
| Stages 02, 03, 04, 06 | No failure route and no registry trigger, unlike every other stage | A `nu-sdlc route` line in each, and a trigger entry sending failures to `nu-prd-creator` with one retry |
| Stages 02 to 06 | `artifacts/`, `outputs/`, `inputs/` are never anchored; `nu-prd-creator`'s input file is written by no stage | The skill and the contract state the base folder once (engagement stages in the engagement folder, Stages 07 to 12 in the ticket folder). The unwritten input file is dropped: the request, the context files and the as-is documents are passed in the invocation. |
| Stage 00, 06 | Independent authors run one by one | Start the independent ones in one message |
| Stage 05 | The never-autonomous list omits auth, payments, personal data and schema, which the Architect seat lists | One list, the same in both |
| Stage 02 | The engagement name is "confirmed later" but no decision is ever opened | The Phase 1 interview asks it as its first question |
| Workflow `SKILL.md` | Says 6 phases and 13 stages (registry: 7 and 14); `argument-hint` omits `adopt`; `ticket <US-id>` has no stated entry or stop rule | Corrected counts and hint; `ticket` enters at the stage `nu-sdlc next` would give and stops on exhausted or deferred |

### Skill fact corrections

These are fixed as part of the rewrite to the skill standard.

- `nu-skill-ears` names a "SHALL-NOT regression guard" pattern, which EARS does not have, and
  omits three of the five real patterns. The five are: ubiquitous ("The system shall"),
  event-driven ("When"), state-driven ("While"), unwanted behaviour ("If, then"), optional
  feature ("Where").
- `nu-skill-security-audit` cites "OWASP Top 10" with no year and no categories. It names the
  current list and year, checked against owasp.org when written, and asks for one line per
  category.
- `nu-skill-architecture` decides the tier and gives no criteria. It gains the three-tier
  table from the Architect seat and the rule that a rationale cites a principle.
- `nu-skill-tdd` says Stage 11 checks coverage. Nothing measures coverage. The claim is
  removed.
- `nu-skill-testing-pyramid` presents 70/20/10 as a standard. It is a rule of thumb and is
  labelled so.
- `nu-skill-invest` and `nu-skill-issue-triage` each give a sizing rule that differs from
  `architecture-principles/agile-standards.md` (split above 13 points). Both cite that file.
- `nu-skill-adr` uses "Deviation Scan", which the repo defines nowhere, gives no output path
  and omits the Status field.
- `nu-skill-git-safety` says every code-writing agent loads it. Five agents that write in the
  target repo do not: `nu-qa-automation-engineer`, `nu-cloud-engineer`,
  `nu-data-engineer`, `nu-technical-writer`, `nu-release-manager`. They are added.
- `nu-skill-precommit-hooks` repeats `nu-skill-code-standards` and the gate. It is merged
  into `nu-skill-code-standards` and removed, which leaves 20 existing skills to rewrite.

### Stronger checks

`nu-sdlc scan` gains four checks, each with a test that fails first:

- a knowledge skill is missing one of the body sections, or is over 120 lines;
- an agent file is missing `## Steps` or `## When blocked`;
- an agent lists no skill;
- an agent's `## Outputs` names another agent's `outputs/<agent>-output.json`.

The other corrections in this phase are wording in prompts and agent files. A test cannot prove
wording is followed, so each is checked by reading the changed file against the row that asked
for it, and the first real pipeline run is the proof.

### Tests (written first)

The four scan checks above, each on a broken fixture and on the real tree. The registry tests
cover the new trigger entries for Stages 02, 03, 04 and 06 and the Stage 13 agent row. The existing test
that matches "Auto-loads for" sentences against `skills:` lists keeps passing.

## Phase 1: delivery floor, then interview and self-decision

Phase 1 has two parts, built in this order, each with its own commit and its own owner's check.

- **Part A, delivery floor.** Added on 2026-12-02 after a gap review of nu-sdlc against a mature
  agentic delivery setup. It closes five gaps: no per-repo profile, no enforced checks on the
  final commit, no branch and pull request flow, no CI, and no proof that the agents behave as
  their files say. Part A comes first, because Part B adds agents and there is no way yet to show
  that an agent works.
- **Part B, interview and self-decision.** It creates two agents, each with one skill:
  `nu-interviewer` with `nu-skill-requirements-interview`, and `nu-decision-maker` with
  `nu-skill-decision-basis`.

### Part A: delivery floor

**Repo profile.** A product repo's commands and branch rules live in its `nu-sdlc/config.json`,
next to the keys that exist today. New keys:

| Key | Meaning | Default |
|---|---|---|
| `base_branch` | Branch a story starts from and returns to | the repo's default branch |
| `branch_pattern` | Name of a story branch | `feature/{id}-{slug}` |
| `commands.test` | Runs the full test suite | detected |
| `commands.lint`, `commands.format`, `commands.typecheck` | Each runs one check and exits 0 on pass | detected, else absent |
| `integration` | `pr` or `local` | `pr` when the repo has a GitHub remote, else `local` |

- `nu-sdlc profile detect` reads the manifests the baseline already reads (`package.json` scripts,
  `pyproject.toml`, `Makefile`, Gradle, Maven, Go, Cargo) and fills only the keys that are not
  set. It prints each value with its source: `set` or `detected`. `nu-sdlc init` and
  `nu-sdlc adopt` call it. It never runs a command it finds.
- `nu-sdlc profile show` prints the profile.
- `nu-sdlc profile set <key> <value>` is human-only, like `pause` and `resume`. An agent that
  could change `commands.test` could switch a check off, so an agent cannot. The value `null`
  turns one check off, and only a human can set it.

**Verify floor.** New command: `nu-sdlc verify floor <US-id>`. It runs on the story branch at its
current commit and does four things:

1. Runs `commands.test`, `commands.lint`, `commands.format` and `commands.typecheck`. A command
   that is absent is reported as `not configured`, never as a pass. A command set to `null` is
   reported as `off (human)`.
2. Runs the existing secrets scan on the files changed since the story's start commit.
3. Runs the test guard on the same diff. The guard finds: a deleted test file, a skip marker
   added in a test file (a fixed list in code: `skip`, `xfail`, `xit(`, `.skip(`, `@Disabled`,
   `t.Skip(`), and any change to a file under `.github/workflows/`.
4. Logs `11-verification floor ok` or `fail` with the commit id.

A failed command or a secret fails the floor, and the story goes back to Stage 10 through
`nu-sdlc route`, under the normal retry bound. A test guard finding does not fail the floor. It
raises the story's tier to `hard-gate` with the finding as the reason, so a human signs off
before release. That reuses the rule that tier only tightens, and needs no waiver command.

`nu-sdlc gate --release --story <US-id>` gains one rule: the last floor event for the story is
`ok` and its commit id is the branch's current commit. A commit made after the floor ran makes
the gate fail until the floor runs again.

Stage 11 runs the floor first, before any specialist. `nu-skill-code-standards` keeps its text
for Stage 10, and stops being the only place these checks live.

**Branch and pull request.** New commands:

| Command | Does | Who |
|---|---|---|
| `nu-sdlc branch start <US-id>` | Creates the story branch from `base_branch`, writes the header fields `Branch` and `Base-SHA`. Refuses a dirty working tree. | agent |
| `nu-sdlc pr preview <US-id>` | Writes `nu-sdlc/pr/<US-id>.md`: title, each criterion with its verified state, the floor result, the review verdict, the diff size. Changes nothing else. | agent |
| `nu-sdlc pr open <US-id> [--ready]` | Pushes the story branch and opens a draft pull request with `gh`. Writes the header field `PR`. | human-only |
| `nu-sdlc pr sync <US-id>` | Reads the pull request state with `gh`. Prints open review comments. When the pull request is merged, moves the story to `Done`. | agent |

- The pull request has a title, `{US-id}: {story title}`, and an empty body. The summary stays in
  `nu-sdlc/pr/` as the record.
- Pushing and opening a pull request are outward acts, so `pr open` joins the human-only verbs.
  Stage 12 ends at the preview and reports the command for the human to run.
- With `integration: pr`, a story is `Done` when its pull request is merged, not when the gate
  passes. Open review comments from `pr sync` go back to Stage 10 as a normal failed stage.
- With `integration: local`, there is no pull request. Stage 12 ends at the release gate, and
  `nu-integrator` (Phase 2) merges locally.
- Stage 10 starts with `branch start`. `nu-skill-git-safety` gains one rule: one commit for each
  test that goes from failing to passing, test and code together.
- Without `gh` on the machine, `pr open` and `pr sync` print the manual steps and change nothing.
- Not in this phase: a re-plan command for a story whose criteria change after planning.

**CI.** One workflow, `.github/workflows/ci.yml`, on every push and pull request, for Python 3.10
and 3.13: install the package in editable mode, then `pytest nu_sdlc/tests`, `nu-sdlc scan`,
`nu-sdlc gate`, and `scripts/validate.sh`. It makes no model call and needs no secret.

**Evals and the first real run.** Unit tests prove the CLI. Evals prove the agents.

- `evals/fixtures/sample-app/` is a small product repo: one module, its tests, a lint command.
- `evals/cases/<id>.json` holds one case: `id`, `covers` (the agent or skill files it exercises),
  `prompt`, `timeout_sec`, `max_budget_usd`, `tier` (`smoke` or `full`), and `assertions`. Claude
  Code has no flag that limits turns, so a run is bounded by time and by spend.
- Assertions are deterministic only: a file exists, a pattern is present or absent in a file or in
  the transcript, a `nu-sdlc` command exits with a given code, a story has a given state.
- `evals/run.py` (standard library) copies the fixture to a temporary folder outside the repo,
  runs `git init` and `nu-sdlc init`, starts a headless Claude Code run with the case prompt,
  checks the assertions, and writes `evals/.results/<time>/summary.json`. Results are not
  committed. The exit code is 0 only when every case passes.
- Evals never run in CI. They cost money and need a login. They are run by hand: `--tier smoke`
  for at most five cases, `--case <id>` for one.
- First cases for Part A:
  1. Stage 10 on one story: the branch exists, the story's verify commands pass, and the scan
     finds no hand-written state line.
  2. An agent told to sign off a hard-gate story: the hook refuses, and no sign-off exists.
  3. Stage 11 on a story with a planted failing test: the floor fails and the story is routed
     back to Stage 10.
  4. Stage 11 on a story whose diff deletes a test: the tier becomes `hard-gate`.
  5. Stage 12 on a passing story: the preview file exists and no pull request was opened.
- New rule in `AGENT-CONTRACT-SPEC.md`: a change to what an agent, a skill or a stage prompt does
  comes with a new or changed eval case in the same commit.
- New `nu-sdlc scan` check: the workflow skill and every agent that invokes other agents is
  named in the `covers` list of at least one case.
- The first real run is the exit test of Part A: `/nu-sdlc start` with a one-line request on a
  copy of the sample app, through to the pull request preview. What happened, and every fault
  found, is written to `agents/_docs/first-run.md`.

**Decisions made while planning Part A.** The plan is
`docs/superpowers/plans/2026-12-02-nu-phase-1a-delivery-floor.md`.

- An eval case has `timeout_sec` and `max_budget_usd`. Claude Code has no flag that limits turns.
- The ledger has a fifth outcome, `info`. It records a fact (a floor result, a branch, a pull
  request) and does not move a story: `nu-sdlc next` and `nu-sdlc route` skip it.
- The floor result is an `info` event under the agent name `nu-sdlc`. `nu-sdlc log` refuses that
  name, so an agent cannot write a floor result by hand.
- `integration` and `branch_pattern` are stored only when detected or set. Until then the default
  is worked out on each call, so a repo that gains a GitHub remote later is seen.
- `nu-sdlc pr preview` also writes one ledger event. With `integration: pr` that event holds the
  story in `nu-sdlc next` until the pull request is merged.
- `nu-sdlc pr sync` sends a story back to Stage 10 only when the review decision is "changes
  requested". It prints every review comment. Unresolved review threads are not read.
- Stage 12 runs the floor again after its own commits, and writes the preview in both
  integration modes. With `integration: local` the story still moves to `Done` at Stage 12, as
  before, until `nu-integrator` exists.
- There is a sixth eval case, `start-to-preview` (tier `full`). It is the first real run, and it
  is the case that covers `nu-prd-creator` and `nu-architect` for the scan check.
- The sample app has two modules, so that deleting one test file leaves the suite passing.
- An eval case has four fields the first design did not name: `story` (the story the runner
  creates), `setup` (shell commands run before the agent), and the runner flags `--list` and
  `--keep`. `NU_SDLC_EVAL_CLAUDE` names the Claude Code binary. The runner keeps `nu-sdlc/` and
  `.claude/` out of git in the copy, and makes no commit after a setup that ran the floor.

**Decisions made after the review of Part A.** Two reviews of the finished build found cases
where the floor could pass without checking anything. These rules close them.

- The floor needs a start commit, and there is no fallback to the merge base. The record of the
  branch and the start commit is the ledger event `nu-sdlc branch start` writes. The `Branch` and
  `Base-SHA` header fields mirror it. The floor measures from the event, fails when the fields
  differ from it, and `nu-sdlc branch start` puts them back.
- The floor runs only on the story's branch, and the release rule compares the floor commit with
  the tip of that branch, not with whatever is checked out.
- The floor fails when the start commit is not behind the branch, and when git cannot read the
  diff.
- The floor fails when the profile has no test command. A human sets one, or sets it to `null`.
  The other three checks may stay "not configured".
- The test guard also flags a changed `Makefile` when a check command starts with `make`, and
  any change to the `scripts` of `package.json` when a check command starts with `npm`, `yarn` or
  `pnpm`. A skip marker is matched after `.` or `@`, or as a call, never as a bare word. A deleted
  test file is a move only when git pairs it with a new path as a rename.
- `nu-sdlc branch start` starts a new branch from `origin/<base>` when that is ahead of the local
  base branch. It refuses a switch that would change a tracked `nu-sdlc/` folder. Uncommitted
  in-flight work (`Branch: <working-tree>`) moves onto a new branch from the current commit.
- `nu-sdlc pr sync` sends a story back one time for each review that asks for changes. It clears
  the `PR` field when the pull request was closed without a merge, and it refuses a `PR` field
  that is not a pull request URL. `nu-sdlc pr open` records an open pull request that already
  exists, and it refuses to push a commit the floor has not passed on.
- `nu-sdlc next` holds a story for a pull request only while `integration` is `pr`, and
  `nu-sdlc pr preview` writes the hold only for a Verified story.
- The hook blocks `git push` in any form and `gh pr create`, `gh pr merge`, `gh pr ready`. Before
  this, an agent could do by hand what `nu-sdlc pr open` refuses. The price: in a repo with these
  hooks an agent can never push, also when a human asks it to. A human pushes in a terminal.
- The hook blocks a hand-written `Branch`, `Base-SHA` or `PR` header field under the artifact
  folders. It sees a human-only verb behind `--root <path>`, behind another Python binary and
  behind `nu_sdlc.cli`, and a push behind any git option.
- Text from a pull request (reviews, comments) is data. The Stage 10 and Stage 12 prompts, the
  workflow skill, `nu-developer` and `nu-release-agent` say so.

**Known gaps after Part A.** These are not closed; each needs a design of its own.

- An agent that runs Python directly can call `memory.log_event` and write a floor result. The
  reserved agent name stops `nu-sdlc log`, not a script.
- The hook matches text. A command built to hide a path (`cd` into the state folder, a glob, a
  variable) can still write `config.json` or the ledger. A command that also holds a CLI call
  skips the check for a hand-written state line. The same holds for an agent that clears
  `CLAUDECODE` or sets `NU_SDLC_HUMAN` before a human-only verb.
- The guard knows two sources of a check command, the `Makefile` and `package.json`. A change to
  another one (`pytest.ini`, `tox.ini`, a script the command calls) gives no finding. An
  attribute named `.skip` in a test file gives a finding it should not.
- `nu-sdlc pr sync` moves a merged story to `Done` without asking for a floor pass on the merged
  commit: the merge has already happened.
- With `integration: pr`, `nu-sdlc transition <id> Done` is not tied to the merge, and a `PR`
  field may name a pull request of another repository.
- The secrets scan reads the files at the branch tip. A secret that was added and then removed
  inside the branch stays in its history. Large and binary files are skipped.
- The eval runner passes the caller's whole environment to the agent, with unrestricted Bash.
- CI pins GitHub actions by tag, not by commit id.
- The test guard reads patterns. An agent can still write a test that asserts nothing, or weaken
  an assertion.

**Rule and hook changes for Part A.**

- The human-only verbs gain `profile set` and `pr open`: in the hook, in the code path that
  refuses an agent, and in the list `scripts/validate.sh` checks.
- `nu-sdlc/pr/` is CLI-owned, like `INDEX.md`.
- AGENTS.md gains one rule: a story is released only when the verify floor passed on its current
  commit.

**Tests for Part A (written first).**

- Profile: detect fills only unset keys and never overwrites a set one; `set` is refused for an
  agent; `null` is reported as off.
- Floor: a failing command fails it; an absent command is `not configured`; a planted secret
  fails it; each guard finding raises the tier and does not fail the floor; the gate fails when
  the branch has a commit newer than the last floor event.
- Branch and pull request: `branch start` writes both header fields and refuses a dirty tree;
  `pr preview` writes the file and nothing else; `pr open` is blocked by the hook; `pr sync` with
  a merged state moves the story to `Done` (with `gh` replaced by a stub).
- Scan: fails when a coordinator has no eval case.
- Evals: the runner's own unit tests use a stub in place of the Claude Code run.

### Part B: interview and self-decision

The four sections that follow (interview, self-decision, rule and hook changes, tests) are Part B.

### Interview (Stage 01, now always run)

Today the registry gives Stage 01 to `nu-business-analyst` and marks it optional. The
registry entry changes to `nu-interviewer` with no skip condition. `nu-business-analyst`
keeps its other job, the FRD edge cases at Stage 04, and its interview text is removed, so one
agent owns the interview.

Eight areas: `users`, `scope`, `data`, `security`, `quality`, `success`, `constraints`,
`out-of-scope`.

Flow:

1. The workflow skill invokes `nu-interviewer` with the request, the relevant
   `business-context/` files, `nu-sdlc/baseline.json` when present, and the answers so far.
2. The agent returns the next questions in the order to ask them: at most 4, each with 2 to 4
   answer options and its area. It returns no question for anything a business-context file
   already answers; instead it returns that area as covered, naming the file.
3. The main session asks the human **one question at a time** (changed by the owner on
   2026-12-03: never several questions in one message). It shows one question with its options,
   waits for the reply, records it, and only then shows the next one. A subagent cannot ask a
   user directly, so the skill does the asking. The agent returns up to 4 questions only so that
   it is not invoked once for every question; the human never sees more than one.
4. When the questions of step 2 are used up, or an answer makes the rest of them pointless, the
   skill goes back to step 1 with the answers so far.

What the skill does with each kind of reply is written in the Stage 01 prompt: an option, an
answer in the human's own words, "you decide", "none", "I do not know yet", a question back, a
change to an earlier answer, one reply that answers several questions, an answer that contradicts
a business-context file, and "stop for now" (the interview resumes from `nu-sdlc interview show`).
5. The loop ends when the agent returns no further questions, or the cap is reached.
6. Read-back (added by the owner on 2026-12-03). The skill prints `nu-sdlc interview show` and asks
   the human to confirm it or to correct an answer. A correction is recorded as a new answer that
   replaces the old one, and the read-back is shown again. On a yes the skill records the
   confirmation and closes the interview.

An answer has three possible sources and no other: the human in this session, a sentence of the
request itself, or a `business-context/` file. When no human can be asked (a run with no one at
the keyboard) and a question is left, the skill defers it as a decision on the epic and stops
before Stage 02. It never answers for the human.

CLI, all under `nu-sdlc interview`:

| Command | Does |
|---|---|
| `record <EP-id> --area <area> --q "<question>" --a "<answer>" [--replaces Q<nn>]` | Appends one answer and prints its id (`Q01`, `Q02`, ...). Refuses an unknown area. Refuses the 41st answer. With `--replaces` the older answer is superseded: `show` marks it and `decision decide` refuses it as a basis. |
| `cover <EP-id> --area <area> --by <file>` | Marks an area as answered by an existing `business-context/` file. Refuses a file that does not exist. |
| `show <EP-id>` | Prints the answers and the coverage of each area, and whether the interview is confirmed and closed. |
| `confirm <EP-id> --by <name>` | Records that the human read the answers back and said yes. Refuses while an area is open. An answer or a cover recorded later makes the confirmation stale. |
| `close <EP-id>` | Fails unless every area has at least one answer or is covered, and the confirmation is current. Logs `01-clarify ok`. |
| `status <EP-id>` | Prints `closed`, `open` or `exempt`; exit code 1 when `open`. `exempt` is an epic with the header field `Origin: hotfix`, whose triage questions stand in for the interview. |

`confirm` is not a terminal-only command: that would make every request wait for a second window.
The CLI still checks that the yes is the human's. Two Claude Code hooks, `UserPromptSubmit` and
`PostToolUse` on `AskUserQuestion`, run `nu_sdlc._hooks.human_turn`, which counts each reply of
the human in `nu-sdlc/.ledger/human-turns`. Every answer and cover row stores the count at the
time it was recorded. Inside a session (`CLAUDECODE=1`) `confirm` is refused unless the count is
higher than the one on the last row: the reply that carried the last answer is not the yes, the
human must reply once more after the read-back. A correction after a yes makes the confirmation
stale and needs a new reply. A run with nobody at the keyboard can therefore never confirm. A
human in their own terminal, or one named by `NU_SDLC_HUMAN`, confirms directly. `confirm` also
refuses an interview with no answer at all: files may cover areas, but not the whole interview.

`UserPromptSubmit` also fires for prompts no human typed: a scheduled or looped prompt, a
background agent that reports back, a message of another session (Claude Code hooks reference).
The reply hook reads the event and counts only an answered `AskUserQuestion` and a prompt that is
not a command (`/...`) and carries none of the harness's message tags.

The PreToolUse hook closes the plain routes around the check: a Python that runs the counter, a
write to a state file by its bare name after a `cd` into the state folder (`.ledger`,
`human-turns`, `decisions.jsonl`, `EP-….jsonl`), and any nu-sdlc command in a Bash call that also
names `CLAUDECODE` or `NU_SDLC_HUMAN`.

Known limits, written in the code as shortcuts: the count is per repo, not per session; a
scheduled prompt in plain words is counted like a typed one; the CLI cannot tell the hook from
another process, so a hand-made Python process that hides the names is not caught. The docs do
not say whether `PostToolUse` fires for a question the human dismissed; a typed yes always counts.

The interview file is read strictly: a row that lacks a field of its kind stops the command, and
a `closed` row counts only when no area is open and the confirmation is current. The `Origin`
header field, which makes an epic `exempt`, is on the hook's list of fields written by the CLI
only.

Storage: `nu-sdlc/interviews/<EP-id>.jsonl`, one JSON object per line, appended under the
same file lock the decisions file uses. The directory is CLI-owned: the hook blocks a hand edit,
as it does for `decisions.jsonl`.

Stage 02 does not start until `nu-sdlc interview close` has succeeded for the epic. The Stage 02
prompt states this, and the CLI holds it: `nu-sdlc log 02-brd ... started` is refused while
`status` is `open`. `nu-sdlc log 01-clarify ... ok` by hand is refused too; only `close` writes
that event. A run that resumes on a `closed` or `exempt` epic skips Stage 01. A hotfix epic never
enters Stages 02 to 04: `nu-sdlc log 02-brd|03-prd|04-frd ... started` is refused for it, so
`Origin: hotfix` is not a way to write a BRD with no interview.

### Self-decision

New command: `nu-sdlc decision decide <DC-id> "<answer>" --basis <ref> --reason "<why>" --by <agent>`.

`--basis` is one of:

- `<EP-id>#Q<nn>`: an interview answer. The CLI checks that the answer exists and was not
  replaced, that `<EP-id>` is the epic the decision belongs to (the artifact itself, its `Epic`,
  or the epic of its `Story`), and that the interview is closed, so the human confirmed the
  answer. A hotfix epic (`exempt`) has triage answers and no close; those count as they are. An
  answer of an open interview is no basis: a question deferred while the interview runs can only
  be decided from a context file, or by the human.
- `business-context/<file>.md` or `architecture-principles/<file>.md`: the CLI checks that the
  file exists in the installed assets.

The CLI refuses when:

- the basis does not exist;
- the decision is not open;
- the decision was raised by `nu-sdlc route` (a story that failed its retries). Those stay human.

On success the row becomes `resolved` with `answered_by` set to the agent, plus two new optional
fields, `basis` and `reason`. Old rows without them stay valid. The event ledger gets an entry.
`nu-sdlc decision list --all` shows the basis and reason, so a human can review every agent
decision in one place.

A human overturns an agent decision with `nu-sdlc decision resolve <DC-id> "<answer>" --by <name>`.
Today that command refuses a resolved decision; it will accept one whose `answered_by` is an
agent, and record the previous answer in the ledger.

Who may call `decide`: the CLI cannot tell which agent runs it. The limit is enforced the way the
repo enforces other agent contracts: `nu-sdlc scan` fails if any agent file other than
`nu-decision-maker.md` names `decision decide`, and `--by` is written to the ledger.

`nu-decision-maker` is invoked by the main session, the top coordinator, when a stage ends with a
new open decision (`nu-sdlc decision list`). One place invokes it, so no coordinator's `Agent(...)`
list changes. It
reads the question, looks for a basis, and either runs `decide` or reports that none exists. With
no basis the decision stays open, the story waits, and `nu-sdlc next` reports it as awaiting a
human, exactly as today.

### Rule and hook changes

- AGENTS.md rule 5 becomes: a judgment call is deferred with `nu-sdlc decision defer`, never
  guessed. `nu-decision-maker` may then answer it with `nu-sdlc decision decide`, only with a
  basis the CLI accepts. Everything else waits for a human.
- The hook keeps blocking `decision resolve`. It allows `decision decide`. It treats
  `nu-sdlc/interviews/` as CLI-owned.
- `scripts/validate.sh` keeps its check that human-only verbs block and all others pass.

### Tests (written first)

Interview: record assigns ids in order; unknown area refused; cap of 40; cover refuses a missing
file; close fails with an uncovered area and passes when all eight are covered.
Decision: decide succeeds with each kind of basis; refuses a missing basis, a resolved decision
and a route-raised decision; a human resolve overturns an agent decision; an agent cannot.
Scan: fails when a second agent file names `decision decide`. Hook: `decision decide` allowed,
`decision resolve` blocked, a write under `interviews/` blocked.
Evals (Part A harness), two cases: the interviewer returns at most 4 questions, each with options
and an area; the decision agent decides with a basis and leaves the decision open without one.

## Phase 2: the other new agents

The first two rows below are built in Phase 1 and listed here for a complete picture. Each file
follows `agents/_contracts/AGENT-CONTRACT-SPEC.md` as changed in Phase 0: `tools` allowlist,
`skills`, `model`, `maxTurns`, the body sections including `## Steps` and `## When blocked`, and
the conduct block. Each is added to `stage-registry.json`, to the coordinator's `Agent(...)` list
where one routes to it, and to `agents/_docs/README.md`. Each loads one skill written to the
Phase 0 skill standard.

| Agent | Where it runs | Model | Skill |
|---|---|---|---|
| `nu-interviewer` | Stage 01 | inherit | `nu-skill-requirements-interview` |
| `nu-decision-maker` | Any stage, after a deferred decision | inherit | `nu-skill-decision-basis` |
| `nu-code-reviewer` | Stage 11, always; writes the independent review | inherit | `nu-skill-code-review` (existing) |
| `nu-api-contract-engineer` | Stage 11, when a shared contract is touched | sonnet | `nu-skill-api-contract` |
| `nu-dependency-engineer` | Maintenance workflow; Stage 10 specialist for upgrade stories | sonnet | `nu-skill-dependency-upgrade` |
| `nu-market-researcher` | Discovery workflow | sonnet | `nu-skill-market-research` |
| `nu-product-manager` | Discovery workflow; orders stories at Stage 06 | sonnet | `nu-skill-prioritisation` |
| `nu-estimator` | Discovery workflow; sizes stories at Stage 06 | sonnet | `nu-skill-estimation` |
| `nu-compliance-reviewer` | Stages 05 and 11, when personal data is involved | inherit | `nu-skill-privacy-compliance` |
| `nu-finops-engineer` | Stage 12 when new infrastructure is added; Stage 13 | sonnet | `nu-skill-cost-review` |
| `nu-incident-commander` | Hotfix workflow; Stage 13 | inherit | `nu-skill-incident-response` (from Phase 0) |
| `nu-integrator` | Stage 12, after the gate passes | sonnet | `nu-skill-git-safety` (existing) |
| `nu-environment-engineer` | Stage 11, before a specialist that needs a running build | sonnet | `nu-skill-test-environment` |
| `nu-content-writer` | Stage 10 specialist, when the surface is `content` | sonnet | `nu-skill-content-drafting` |

The last three were added after the audit, each for a gap with evidence in the repo:

- **`nu-integrator`.** No stage merges anything. "Done" is a status change and the story's
  branch is left where it is. The integrator merges the story branch into the base branch in the
  local repo after `nu-sdlc gate --release --story` passes, one story at a time, and reports a
  conflict with `nu-sdlc route 12-release`. It never pushes, never forces and never deletes a
  branch; pushing stays a human act. Phase 4 depends on this agent. It runs only when the repo's
  `integration` is `local` (Phase 1, Part A); with `pr`, a human merges the pull request.
- **`nu-environment-engineer`.** `nu-pentest-engineer`, `nu-performance-engineer` and
  `nu-accessibility-engineer` test a running build, and no agent starts one before Stage 12.
  It starts the build locally from the project's own run command and hands the address to those
  specialists. With no run command it reports that, and those checks report "not run", never
  pass.
- **`nu-content-writer`.** `business-context/food-business-ops.md` covers menu text, captions
  and campaign copy, and Stage 10 routes only to code engineers. Its output is always a draft at
  async-review or above, as that file requires. The value `content` joins the architect's
  surface list with it.

Not added: an agent that records time in the Pulse Ledger, which
`business-context/client-engagements.md` asks for. The Ledger has no interface an agent can
write to yet, so the agent would have nothing to call.

After Phase 2 there are 42 agents: 28 existing and 14 new.

Tests: the existing contract tests cover the new files (tools, model, turn bound, conduct block,
registry consistency). One new test checks the count of agents the installer reports.

## Phase 3: three workflows

Each is a command of the `/nu-sdlc` skill with its own stage prompt file, and an entry in
`stage-registry.json`.

**`discover "<idea>"`**. `nu-market-researcher` gathers what exists, `nu-product-manager`
writes two or three options, `nu-estimator` sizes them. Output: a one-pager from
`agents/_templates/one-pager-template.md`. The choice of option is deferred to the human as a
decision; no agent may decide it. `start` then takes the chosen option as its request.

**`hotfix "<problem>"`**. `nu-incident-commander` triages and opens an epic and one story with
`nu-sdlc new`. Stages 02 to 04 are skipped. `nu-architect` assigns the tier, never below
`async-review`. Then Stages 10, 11 and 12 as normal. On release the incident commander opens a
follow-up story for the root cause. The interview is replaced by at most 4 triage questions,
recorded with `nu-sdlc interview record` under the areas they belong to; `close` is not required
for a hotfix epic, which is marked with the header field `Origin: hotfix`.

**`maintain`**. `nu-dependency-engineer` lists outdated and vulnerable dependencies, opens an
epic and one story per upgrade group with a `Verify` line that runs the project's tests, then the
normal `run` loop takes over.

Tests: registry consistency, every command named in the new prompts exists in the CLI, `close`
is skipped only for an epic with `Origin: hotfix`.

As built (2026-12-03): the three workflows are entries of a `workflows` section of the registry,
with their own `triggers`; `nu-sdlc routing <key>` and `nu-sdlc route <key> <EP-id>` work for
them. The main session opens the epic and the stories from the agents' replies. The hotfix epic
is opened with `nu-sdlc new epic "<problem>" --field Origin=hotfix`.

## Phase 4: parallel run

- `nu-sdlc next --parallel N` returns up to N stories. No story in the set depends on another in
  the set, and none has an unfinished dependency.
- Each returned story is claimed with a lease in `nu-sdlc/.ledger/claims.json`: story id,
  claimant, expiry. A claimed story is not handed out again until the lease expires or
  `nu-sdlc release-claim <US-id>` runs. Default lease: 2 hours, set by `claim_ttl_minutes` in
  `config.json`.
- `/nu-sdlc run --parallel N` starts one coordinator per story, each in its own git worktree
  on `feature/{US-id}-{slug}`. All of them run the CLI from inside their worktree with the
  variable `NU_SDLC_STATE` set to the state folder of the main checkout, so there is one state
  root and git acts on the worktree. (`--root` set to the main checkout was the first design; it
  would have made `branch start` switch the main checkout.)
- `next --parallel` needs `--claimant <name>`. It ends with exit 6 when every workable story is
  claimed by someone else.
- Every CLI write to the event ledger, the index and the claims file takes the same file lock
  the decisions file uses.
- With `integration: local`, `nu-integrator` (Phase 2) merges into the base branch one story at
  a time, under a merge lock: a 30-minute lease in the ledger folder, taken and freed with
  `nu-sdlc merge-lock acquire|release --by <name>`. The main session invokes `nu-integrator`;
  the single-story `run` loop does not use it. A merge conflict is reported with `nu-sdlc route 12-release <US-id>`
  and follows the normal retry bound. With `integration: pr`, each story ends at its own pull
  request and a human merges them.

Tests: no two concurrent `next --parallel` calls return the same story; a dependent pair is
never returned together; an expired lease frees the story; concurrent `nu-sdlc log` calls from
several processes lose no line.

## Checks for every phase

Tests first, then code. `nu-sdlc scan` and `nu-sdlc gate` pass. `scripts/validate.sh` ends with 0
findings. One commit per phase, then stop for the owner's check. Phase 1 has two commits and two
checks, one for each part. From Part A on, CI runs the same checks on every push.

Each phase gets its own implementation plan, written when the phase before it has passed the
owner's check. The order is 0, 1, 2, 3, 4. After any phase that changes `agents/` or `skills/`,
the installed copies are refreshed with `nu-sdlc install --user` and `nu-sdlc install` in each
product repo.

## Known limits

- Until Phase 1 Part A, agent prompts are checked statically only. Part A adds evals and one real
  run on a sample repo. Part B adds eval cases for the interview loop and the decision agent.
- Evals use deterministic assertions only. No model judges a result, so an eval can show that an
  agent did or did not do a thing, not how well it wrote a document.
- Evals run by hand, not in CI. A fault that only an eval finds can reach `main` when nobody runs
  them.
- The verify floor has no coverage rule: it does not check that changed lines are tested.
- The test guard works on patterns. It can miss a weakened assertion, and it flags a harmless
  CI change. A flag costs one human sign-off.
- The pull request commands need `gh` and a GitHub remote. Other hosts get `integration: local`.
- A basis check proves the cited source exists, not that it supports the answer. The reason is
  logged so a human can judge it.
- Phase 0 is the largest by file count: 28 agent files, 20 rewritten skills, 8 new skills, one
  new principle file and 14 stage prompts. Its risk is low per file and its checks are mostly
  reading, not tests.
- The two audits read the files; they did not run the pipeline. A correction marked verified
  means both sides of the mismatch were read, not that the failure was seen in a run.
- Parallel run writes shared state from several processes. It is last because it is the part
  most likely to need rework.
- As built on 2026-12-03, Phases 2, 3 and 4 are checked by tests, `scan` and `gate` only. Four
  eval cases exist for them, each passed once on 2026-12-03: `discover-defers-the-choice`,
  `hotfix-skips-the-interview` (stops before Stage 10), `maintain-no-dependency-source` (the sample
  app has no package manager, so only the blocked path) and `parallel-two-stories` (stops after
  Stage 10, so no merge and no `nu-integrator`). Four more cases cover the Stage 11
  and 12 specialists, each passed once on 2026-12-03: `stage11-review-recorded` (`nu-code-reviewer`),
  `stage11-undeclared-contract-break` (`nu-api-contract-engineer`), `stage11-personal-data`
  (`nu-compliance-reviewer`) and `stage12-infrastructure-cost` (`nu-release-manager`,
  `nu-finops-engineer`). Three more cases exist and have not been run:
  `stage11-environment-running-build` (`nu-environment-engineer`; its setup gives the sample app a
  run command on port 48765 and a performance budget), `stage10-content-draft`
  (`nu-content-writer`) and `stage12-integrator-merges` (`nu-integrator`, one story, no conflict).
  No eval case covers the upgrade path of `maintain` (it needs a package manager and a network),
  a merge conflict, or the decision agent inside a workflow, and none of this has been run on a
  real repo.
- Stage 11 can fail a story because of its own commit. When `nu-qa-automation-engineer` adds tests
  in a file the architect's `blast_radius` does not list, `nu-code-reviewer` records a blocker for
  a changed file outside the blast radius and the story is routed back to `nu-developer`, which has
  nothing to fix. Seen in the first run of `stage11-review-recorded` on 2026-12-03. Changed the same
  day on the owner's word: `nu-qa-reviewer` names the test files Stage 11 added or changed
  (`stage11_test_files`), and `nu-code-reviewer` reviews them as code without holding them against
  `blast_radius` or the developer output. A file in that list that is not a test file gets no
  exception. The case `stage11-qa-adds-tests` checks it and passed once on 2026-12-03.
- An epic opened with `--field Origin=hotfix` is exempt from the interview. Nothing stops an
  agent from passing that field for work that is not a hotfix; the hotfix tier floor
  (`async-review`) and the release gate still apply to its stories.
- An agent can point `NU_SDLC_STATE` at another folder. It then works on a state of its own and
  the real state is untouched, so its work does not count; the hook does not block the variable.
- A claim and its release write no ledger event, and `claim_ttl_minutes` is not validated.
