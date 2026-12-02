# Faylo autonomy: interview first, then decide and run alone

Date: 2026-12-02. Approved by the owner in session on the same day.

## Goal

For every new request Faylo asks its questions once, at the start, and then runs without stopping
for a human except where a human is required by rule. It gains the agents and workflows it lacks,
and it can work several stories at the same time.

## Owner's choices

| Question | Choice |
|---|---|
| When are the many questions asked? | At the start of each request. After that Faylo runs alone. |
| How far may Faylo decide by itself? | An agent decides when a written basis exists. No basis: deferred to a human. Hard-gate sign-off stays human. |
| Which new agents? | All four groups, 11 agents (listed in Phase 2). |
| Which new workflows? | Parallel run, hotfix, discovery, maintenance. |
| Interview depth | Adaptive, at most 40 questions. |
| Build order | Phases in order. The owner checks after each. |
| Added by the owner after approval | Correct how the existing agents and skills behave and are used, add more agents where a gap is shown, and strengthen the checks. This became Phase 0 and the additions marked in Phase 2. |

## Approach chosen for self-decision

A new CLI verb with a basis check. Rejected: agents writing answers into a document (nothing
enforces it), and letting agents run `faylo decision resolve` (removes the human boundary and
checks no basis). The chosen approach keeps the repo's rule that state is decided by code.

## What does not change

- These stay human-only, blocked by the hook and refused by the code path when run by an agent:
  `faylo decision resolve`, `faylo verify mark`, `faylo signoff`, `faylo pause`, `faylo resume`,
  and any `Operator-Signoff` text.
- Tier only tightens.
- A seat never reviews its own work.
- `faylo` stays Python 3.10+ standard library only.

## Phase 0: correct the existing agents and skills

This runs first. The new agents of Phase 2 copy the pattern of the existing ones, so the pattern
is fixed before it is copied.

### What is wrong today (measured on 2026-12-02)

- All 21 knowledge skills are one paragraph each: 8 lines, about 450 characters. A skill names
  a method and does not teach it. `faylo-skill-threat-modeling` lists the six STRIDE words and
  nothing else.
- 11 of the 28 agents load no skill: `faylo-developer`, `faylo-release-agent`,
  `faylo-pentest-engineer`, `faylo-performance-engineer`, `faylo-accessibility-engineer`,
  `faylo-data-engineer`, `faylo-business-analyst`, `faylo-secops-analyst`,
  `faylo-release-manager`, `faylo-technical-writer` and `faylo-engineering-manager`.
- `faylo-skill-handoff` is loaded by no agent.
- Agent files are 23 to 48 lines. Most hold one rule of their own and the shared conduct block.
  They say what the agent owns, not how it works or what it does when it cannot finish.
- `faylo-pentest-engineer` lists the findings of `faylo-appsec-engineer` as an input. The
  Stage 11 prompt says the specialists do not depend on each other and starts them together.
- `faylo scan` passes on all of this. It checks the format of an agent file, not whether the
  agent can do its job.

### Skill standard

Every `faylo-skill-*/SKILL.md` has this shape, in this order:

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
| `faylo-skill-accessibility` (WCAG 2.2 level AA) | `faylo-accessibility-engineer`, `faylo-ui-designer`, `faylo-frontend-engineer`, `faylo-mobile-engineer` |
| `faylo-skill-performance-budget` | `faylo-performance-engineer` |
| `faylo-skill-pentest` | `faylo-pentest-engineer` |
| `faylo-skill-data-pipeline` | `faylo-data-engineer` |
| `faylo-skill-semver-changelog` | `faylo-release-manager` |
| `faylo-skill-incident-response` | `faylo-secops-analyst`, `faylo-sre-engineer` |
| `faylo-skill-docs` | `faylo-technical-writer` |
| `faylo-skill-delivery-metrics` | `faylo-engineering-manager` |

`faylo-skill-handoff` is added to the five coordinators, which are the agents that hand work on.
`faylo-business-analyst` loads the existing `faylo-skill-ears`, because it writes the FRD's edge
cases in that form. After this phase every agent loads at least one skill.

`faylo-performance-engineer` treats budgets as a gate, but no file defines a budget. A new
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
  `faylo decision defer`, or `faylo route`. It is never "continue on a guess". Today 19 of the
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
  `tier_tighten_to` with the reason; the coordinator runs `faylo tier`. Today 4 files state a
  tier requirement they have no command to enact.
- **Every implementer and verifier gets the story.** Its acceptance criteria and their `Verify:`
  commands are in the Inputs of the five implementation specialists, `faylo-developer` and
  `faylo-qa-automation-engineer`, with the rule that every `Verify:` command passes before the
  agent returns. Today these agents are given the FRD and never the story they are checked
  against.

Claude Code does not enforce the list inside `Agent(...)` for an agent that runs as a subagent. The contract states the list as a rule the coordinator follows. And `faylo route` records a failure itself, so no agent also logs `fail` for a stage that has a failure route: today two agent files do, which uses up a retry.

The contract also gains a table that maps each agent to one of the five seats, so that
`faylo new review --author ... --reviewer ...` names seats the same way every time.

### Agent corrections

Found by an audit of all 28 agent files against the stage prompts, the registry and AGENTS.md.

| Where | Wrong today | Correction |
|---|---|---|
| Stage 12 and its specialists | `faylo-devops-engineer`, `faylo-cloud-engineer` and `faylo-data-engineer` change files after Stage 11 has verified and reviewed the story; nobody reviews that diff | These three move to Stage 10 as conditional specialists of `faylo-developer`, so their changes are verified and reviewed at Stage 11. Stage 12 changes documentation and the changelog only. |
| `faylo-architect`, `faylo-business-analyst`, `faylo-technical-writer` | Stage 00 gives them the as-is documents; none of the three files mentions Stage 00 | A Stage 00 paragraph with its inputs and outputs in each |
| `faylo-developer` and the five implementation specialists | Three agents claim the "fullstack" surface; the architect's surface flag has no defined values; no rule says who is picked | The architect's output names `surface` from a fixed list (frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation); `faylo-developer` holds the routing table |
| `faylo-architect` | On a failed step it logs `fail` and retries by its own count, around `faylo route` | It runs `faylo route` and does what the result says |
| `faylo-architect`, Stage 09 | Security review happens once, at Stage 05; a story tightened later, or one that touches auth when its epic did not, reaches Ready with none (AGENTS.md rule 3) | Stage 09 invokes `faylo-security-architect` before Ready when the tier is async-review or above, or the story touches auth, payments, personal data or a shared contract, and no threat model covers it |
| Stage 05 trigger | A failure is retried by `faylo-tech-lead`, which has no Stage 05 role and cannot assign a tier | The trigger names `faylo-architect` |
| Stage 13 watchers (four agents) | Inputs are "production telemetry"; no source is configured anywhere | With no source configured the agent logs `fail` with "no telemetry source" and stops; it reports nothing as healthy |
| Stage 13 | A finding opens an epic by itself; `business-context/faylo-pulse.md` says a signal must never open a ticket without triage | A finding is deferred as a decision ("open an epic for this?"). Under Phase 1 `faylo-decision-maker` may answer it only where a business-context file allows it. |
| `faylo-performance-engineer` | With no budget defined it has nothing to measure and may pass | No budget for the surface: it reports `no-budget`, never pass |
| `faylo-accessibility-engineer`, Stage 07 | It edits the spec it reviews, then reviews its own edits | It writes findings; `faylo-ui-designer` folds them in |
| `faylo-release-agent`, `faylo-release-manager` | A hard-gate story never gets a changelog: notes are withheld before sign-off and nothing runs after it | On re-entry with a sign-off present, the release manager runs, then gate and transition |
| `faylo-release-manager` | Decides major or minor with no input that says whether a change breaks anything | `faylo-developer`'s output carries `breaking: true` or `false` with the reason |
| `faylo-engineering-manager` | Says it runs "automatically alongside Stage 12"; nothing invokes it | It runs on request only; the sentence is removed |
| `faylo-technical-writer` | On `haiku` while it drafts the business-context file other agents may not contradict | `sonnet` |
| Stage 00 prompt | Cites AGENTS.md rule 3 as requiring hard-gate; the rule requires a Security review | The wording follows the rule |
| Six descriptions | The `description` Claude Code picks the agent by is narrower or wider than the body (`faylo-security-architect`, `faylo-appsec-engineer`, `faylo-pentest-engineer`, `faylo-prd-creator`, `faylo-technical-writer`, `faylo-release-manager`) | Each states its real trigger and stages |
| `faylo-release-agent`, `faylo-tech-lead`, Stage 12 | "Past the SLA", "ambiguous or cross-cutting", "the ones that apply" have no test | Each gets a stated condition, for example: devops when the developer output lists pipeline or container files |

### Stage prompt corrections

Found by an audit of every stage prompt against the registry, the agent files and the CLI. Each
was checked against the file it conflicts with.

| Where | Wrong today | Correction |
|---|---|---|
| Stage 01, 02 | Stage 01 logs against an epic id, but the epic is created in Stage 02 | Stage 01 creates the epic when none matches; Stage 02 reuses it |
| Stage 07 | Says "skip to Stage 08" and "proceed to Stage 08"; the loop order is 08, 09, 07, 10 | Both say Stage 10 |
| Stage 06 | The example acceptance criterion is Given/When/Then; the PRD and Stage 11 use EARS | The example is an EARS sentence, copied from the PRD word for word |
| Stage 00, 01 | `faylo-business-analyst` and `faylo-technical-writer` are told to run `faylo decision defer`; neither has Bash | The agent lists its questions in its output; the main session runs the command. The allowlists stay narrow. |
| Stage 10 | "Specialists consult `faylo-architect` directly"; no specialist can invoke an agent | A design question goes into the specialist's output; `faylo-developer` defers it |
| Stage 10 | "Exactly one specialist", while schema changes always need `faylo-database-engineer` | One primary specialist, plus `faylo-database-engineer` in the same message when the story touches the schema |
| Stage 10 | Says nothing about `Origin: in-flight` stories that Stage 00 creates | Check out the story's branch; if its first decision is open, log `deferred` and return to `faylo next` |
| Stage 09 | The prompt has the architect fix `Verify:` lines; the architect's own rule sends that to `faylo-prd-creator`, which it cannot invoke | The architect fixes a `Verify:` command. A change to the criterion's wording goes back to `faylo-prd-creator` through the main session. |
| Stage 11 | Starts all specialists together; `faylo-pentest-engineer` reads the appsec findings | Pentest runs after appsec; the others still start together |
| Stage 11 | A pending manual criterion falls through to "transition Verified", which fails | Log `deferred` with the criterion, skip review and transition, return to `faylo next` |
| Stage 12 | "hard-gate: STOP" can be read as stopping the whole run | Stop this story only: log `deferred`, return to `faylo next`, the loop goes on |
| Stage 12 | After a human signs off, the resumed story reruns every release specialist | With a sign-off review present: gate, transition to Done, log, nothing else |
| Stage 12 | `faylo-release-manager` reads an output written after the gate; its hard-gate rule conflicts with running before sign-off | It reads the developer output and the tier; for hard-gate it runs on the resume path |
| Stage 13 | Watchers run one by one; the `observe` argument is unused; no stop condition; the empty-id log line never pairs | Start the four together; name the inputs; one pass then stop; log both events against the new epic |
| Stage 13 | Feeds findings into "Stages 02 to 06"; registry and CLAUDE.md say Stage 01; the registry row omits `faylo-performance-engineer` | Stage 01 everywhere; add the agent to the row |
| Stage 13 agents | `faylo-secops-analyst` pre-assigns hard-gate to an incident; the prompt and `faylo-sre-engineer` say no inherited tier | No inherited tier; Stage 05 assigns it |
| Stages 02, 03, 04, 06 | No failure route and no registry trigger, unlike every other stage | A `faylo route` line in each, and a trigger entry sending failures to `faylo-prd-creator` with one retry |
| Stages 02 to 06 | `artifacts/`, `outputs/`, `inputs/` are never anchored; `faylo-prd-creator`'s input file is written by no stage | The skill and the contract state the base folder once (engagement stages in the engagement folder, Stages 07 to 12 in the ticket folder). The unwritten input file is dropped: the request, the context files and the as-is documents are passed in the invocation. |
| Stage 00, 06 | Independent authors run one by one | Start the independent ones in one message |
| Stage 05 | The never-autonomous list omits auth, payments, personal data and schema, which the Architect seat lists | One list, the same in both |
| Stage 02 | The engagement name is "confirmed later" but no decision is ever opened | The Phase 1 interview asks it as its first question |
| Workflow `SKILL.md` | Says 6 phases and 13 stages (registry: 7 and 14); `argument-hint` omits `adopt`; `ticket <US-id>` has no stated entry or stop rule | Corrected counts and hint; `ticket` enters at the stage `faylo next` would give and stops on exhausted or deferred |

### Skill fact corrections

These are fixed as part of the rewrite to the skill standard.

- `faylo-skill-ears` names a "SHALL-NOT regression guard" pattern, which EARS does not have, and
  omits three of the five real patterns. The five are: ubiquitous ("The system shall"),
  event-driven ("When"), state-driven ("While"), unwanted behaviour ("If, then"), optional
  feature ("Where").
- `faylo-skill-security-audit` cites "OWASP Top 10" with no year and no categories. It names the
  current list and year, checked against owasp.org when written, and asks for one line per
  category.
- `faylo-skill-architecture` decides the tier and gives no criteria. It gains the three-tier
  table from the Architect seat and the rule that a rationale cites a principle.
- `faylo-skill-tdd` says Stage 11 checks coverage. Nothing measures coverage. The claim is
  removed.
- `faylo-skill-testing-pyramid` presents 70/20/10 as a standard. It is a rule of thumb and is
  labelled so.
- `faylo-skill-invest` and `faylo-skill-issue-triage` each give a sizing rule that differs from
  `architecture-principles/agile-standards.md` (split above 13 points). Both cite that file.
- `faylo-skill-adr` uses "Deviation Scan", which the repo defines nowhere, gives no output path
  and omits the Status field.
- `faylo-skill-git-safety` says every code-writing agent loads it. Five agents that write in the
  target repo do not: `faylo-qa-automation-engineer`, `faylo-cloud-engineer`,
  `faylo-data-engineer`, `faylo-technical-writer`, `faylo-release-manager`. They are added.
- `faylo-skill-precommit-hooks` repeats `faylo-skill-code-standards` and the gate. It is merged
  into `faylo-skill-code-standards` and removed, which leaves 20 existing skills to rewrite.

### Stronger checks

`faylo scan` gains four checks, each with a test that fails first:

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

## Phase 1: interview and self-decision

This phase creates two agents, each with one skill: `faylo-interviewer` with
`faylo-skill-requirements-interview`, and `faylo-decision-maker` with
`faylo-skill-decision-basis`.

### Interview (Stage 01, now always run)

Today the registry gives Stage 01 to `faylo-business-analyst` and marks it optional. The
registry entry changes to `faylo-interviewer` with no skip condition. `faylo-business-analyst`
keeps its other job, the FRD edge cases at Stage 04, and its interview text is removed, so one
agent owns the interview.

Eight areas: `users`, `scope`, `data`, `security`, `quality`, `success`, `constraints`,
`out-of-scope`.

Flow:

1. The workflow skill invokes `faylo-interviewer` with the request, the relevant
   `business-context/` files, `faylo-sdlc/baseline.json` when present, and the answers so far.
2. The agent returns the next batch: at most 4 questions, each with 2 to 4 answer options and its
   area. It returns no question for anything a business-context file already answers; instead it
   returns that area as covered, naming the file.
3. The main session asks the human. A subagent cannot ask a user directly, so the skill does the
   asking.
4. The skill records each answer with the CLI, then goes back to step 1.
5. The loop ends when the agent returns no further questions, or the cap is reached. The skill
   then closes the interview.

CLI, all under `faylo interview`:

| Command | Does |
|---|---|
| `record <EP-id> --area <area> --q "<question>" --a "<answer>"` | Appends one answer and prints its id (`Q01`, `Q02`, ...). Refuses an unknown area. Refuses the 41st answer. |
| `cover <EP-id> --area <area> --by <file>` | Marks an area as answered by an existing `business-context/` file. Refuses a file that does not exist. |
| `show <EP-id>` | Prints the answers and the coverage of each area. |
| `close <EP-id>` | Fails unless every area has at least one answer or is covered. Logs `01-clarify ok`. |

Storage: `faylo-sdlc/interviews/<EP-id>.jsonl`, one JSON object per line, appended under the
same file lock the decisions file uses. The directory is CLI-owned: the hook blocks a hand edit,
as it does for `decisions.jsonl`.

Stage 02 does not start until `faylo interview close` has succeeded for the epic. The Stage 02
prompt states this and the skill's stage table lists the commands.

### Self-decision

New command: `faylo decision decide <DC-id> "<answer>" --basis <ref> --reason "<why>" --by <agent>`.

`--basis` is one of:

- `<EP-id>#Q<nn>`: an interview answer. The CLI checks that the answer exists.
- `business-context/<file>.md` or `architecture-principles/<file>.md`: the CLI checks that the
  file exists in the installed assets.

The CLI refuses when:

- the basis does not exist;
- the decision is not open;
- the decision was raised by `faylo route` (a story that failed its retries). Those stay human.

On success the row becomes `resolved` with `answered_by` set to the agent, plus two new optional
fields, `basis` and `reason`. Old rows without them stay valid. The event ledger gets an entry.
`faylo decision list --all` shows the basis and reason, so a human can review every agent
decision in one place.

A human overturns an agent decision with `faylo decision resolve <DC-id> "<answer>" --by <name>`.
Today that command refuses a resolved decision; it will accept one whose `answered_by` is an
agent, and record the previous answer in the ledger.

Who may call `decide`: the CLI cannot tell which agent runs it. The limit is enforced the way the
repo enforces other agent contracts: `faylo scan` fails if any agent file other than
`faylo-decision-maker.md` names `decision decide`, and `--by` is written to the ledger.

`faylo-decision-maker` is invoked by a coordinator right after any `faylo decision defer`. It
reads the question, looks for a basis, and either runs `decide` or reports that none exists. With
no basis the decision stays open, the story waits, and `faylo next` reports it as awaiting a
human, exactly as today.

### Rule and hook changes

- AGENTS.md rule 5 becomes: a judgment call is deferred with `faylo decision defer`, never
  guessed. `faylo-decision-maker` may then answer it with `faylo decision decide`, only with a
  basis the CLI accepts. Everything else waits for a human.
- The hook keeps blocking `decision resolve`. It allows `decision decide`. It treats
  `faylo-sdlc/interviews/` as CLI-owned.
- `scripts/validate.sh` keeps its check that human-only verbs block and all others pass.

### Tests (written first)

Interview: record assigns ids in order; unknown area refused; cap of 40; cover refuses a missing
file; close fails with an uncovered area and passes when all eight are covered.
Decision: decide succeeds with each kind of basis; refuses a missing basis, a resolved decision
and a route-raised decision; a human resolve overturns an agent decision; an agent cannot.
Scan: fails when a second agent file names `decision decide`. Hook: `decision decide` allowed,
`decision resolve` blocked, a write under `interviews/` blocked.

## Phase 2: the other new agents

The first two rows below are built in Phase 1 and listed here for a complete picture. Each file
follows `agents/_contracts/AGENT-CONTRACT-SPEC.md` as changed in Phase 0: `tools` allowlist,
`skills`, `model`, `maxTurns`, the body sections including `## Steps` and `## When blocked`, and
the conduct block. Each is added to `stage-registry.json`, to the coordinator's `Agent(...)` list
where one routes to it, and to `agents/_docs/README.md`. Each loads one skill written to the
Phase 0 skill standard.

| Agent | Where it runs | Model | Skill |
|---|---|---|---|
| `faylo-interviewer` | Stage 01 | inherit | `faylo-skill-requirements-interview` |
| `faylo-decision-maker` | Any stage, after a deferred decision | inherit | `faylo-skill-decision-basis` |
| `faylo-code-reviewer` | Stage 11, always; writes the independent review | inherit | `faylo-skill-code-review` (existing) |
| `faylo-api-contract-engineer` | Stage 11, when a shared contract is touched | sonnet | `faylo-skill-api-contract` |
| `faylo-dependency-engineer` | Maintenance workflow; Stage 10 specialist for upgrade stories | sonnet | `faylo-skill-dependency-upgrade` |
| `faylo-market-researcher` | Discovery workflow | sonnet | `faylo-skill-market-research` |
| `faylo-product-manager` | Discovery workflow; orders stories at Stage 06 | sonnet | `faylo-skill-prioritisation` |
| `faylo-estimator` | Discovery workflow; sizes stories at Stage 06 | sonnet | `faylo-skill-estimation` |
| `faylo-compliance-reviewer` | Stages 05 and 11, when personal data is involved | inherit | `faylo-skill-privacy-compliance` |
| `faylo-finops-engineer` | Stage 12 when new infrastructure is added; Stage 13 | sonnet | `faylo-skill-cost-review` |
| `faylo-incident-commander` | Hotfix workflow; Stage 13 | inherit | `faylo-skill-incident-response` (from Phase 0) |
| `faylo-integrator` | Stage 12, after the gate passes | sonnet | `faylo-skill-git-safety` (existing) |
| `faylo-environment-engineer` | Stage 11, before a specialist that needs a running build | sonnet | `faylo-skill-test-environment` |
| `faylo-content-writer` | Stage 10 specialist, when the surface is `content` | sonnet | `faylo-skill-content-drafting` |

The last three were added after the audit, each for a gap with evidence in the repo:

- **`faylo-integrator`.** No stage merges anything. "Done" is a status change and the story's
  branch is left where it is. The integrator merges the story branch into the base branch in the
  local repo after `faylo gate --release --story` passes, one story at a time, and reports a
  conflict with `faylo route 12-release`. It never pushes, never forces and never deletes a
  branch; pushing stays a human act. Phase 4 depends on this agent.
- **`faylo-environment-engineer`.** `faylo-pentest-engineer`, `faylo-performance-engineer` and
  `faylo-accessibility-engineer` test a running build, and no agent starts one before Stage 12.
  It starts the build locally from the project's own run command and hands the address to those
  specialists. With no run command it reports that, and those checks report "not run", never
  pass.
- **`faylo-content-writer`.** `business-context/food-business-ops.md` covers menu text, captions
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

Each is a command of the `/faylo-sdlc` skill with its own stage prompt file, and an entry in
`stage-registry.json`.

**`discover "<idea>"`**. `faylo-market-researcher` gathers what exists, `faylo-product-manager`
writes two or three options, `faylo-estimator` sizes them. Output: a one-pager from
`agents/_templates/one-pager-template.md`. The choice of option is deferred to the human as a
decision; no agent may decide it. `start` then takes the chosen option as its request.

**`hotfix "<problem>"`**. `faylo-incident-commander` triages and opens an epic and one story with
`faylo new`. Stages 02 to 04 are skipped. `faylo-architect` assigns the tier, never below
`async-review`. Then Stages 10, 11 and 12 as normal. On release the incident commander opens a
follow-up story for the root cause. The interview is replaced by at most 4 triage questions,
recorded with `faylo interview record` under the areas they belong to; `close` is not required
for a hotfix epic, which is marked with the header field `Origin: hotfix`.

**`maintain`**. `faylo-dependency-engineer` lists outdated and vulnerable dependencies, opens an
epic and one story per upgrade group with a `Verify` line that runs the project's tests, then the
normal `run` loop takes over.

Tests: registry consistency, every command named in the new prompts exists in the CLI, `close`
is skipped only for an epic with `Origin: hotfix`.

## Phase 4: parallel run

- `faylo next --parallel N` returns up to N stories. No story in the set depends on another in
  the set, and none has an unfinished dependency.
- Each returned story is claimed with a lease in `faylo-sdlc/.ledger/claims.json`: story id,
  claimant, expiry. A claimed story is not handed out again until the lease expires or
  `faylo release-claim <US-id>` runs. Default lease: 2 hours, set by `claim_ttl_minutes` in
  `config.json`.
- `/faylo-sdlc run --parallel N` starts one coordinator per story, each in its own git worktree
  on `feature/{US-id}-{slug}`. All of them call the CLI with `--root` set to the main checkout,
  so there is one state root.
- Every CLI write to the event ledger, the index and the claims file takes the same file lock
  the decisions file uses.
- `faylo-integrator` (Phase 2) merges into the base branch one story at a time, under a merge
  lock. A merge conflict is reported with `faylo route 12-release <US-id>` and follows the normal
  retry bound.

Tests: no two concurrent `next --parallel` calls return the same story; a dependent pair is
never returned together; an expired lease frees the story; concurrent `faylo log` calls from
several processes lose no line.

## Checks for every phase

Tests first, then code. `faylo scan` and `faylo gate` pass. `scripts/validate.sh` ends with 0
findings. One commit per phase. Then stop for the owner's check.

Each phase gets its own implementation plan, written when the phase before it has passed the
owner's check. The order is 0, 1, 2, 3, 4. After any phase that changes `agents/` or `skills/`,
the installed copies are refreshed with `faylo install --user` and `faylo install` in each
product repo.

## Known limits

- Agent prompts are checked statically. A real run on a test repo is needed to prove the
  interview loop and the decision agent behave as written. That run is part of the owner's check
  after Phase 1.
- A basis check proves the cited source exists, not that it supports the answer. The reason is
  logged so a human can judge it.
- Phase 0 is the largest by file count: 28 agent files, 20 rewritten skills, 8 new skills, one
  new principle file and 14 stage prompts. Its risk is low per file and its checks are mostly
  reading, not tests.
- The two audits read the files; they did not run the pipeline. A correction marked verified
  means both sides of the mismatch were read, not that the failure was seen in a run.
- Parallel run writes shared state from several processes. It is last because it is the part
  most likely to need rework.
