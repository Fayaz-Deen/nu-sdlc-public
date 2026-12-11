# Agent contract spec

Source of truth for what every `agents/nu-*.md` file must contain, and for the one conduct
block they all share. `nu-sdlc scan` enforces the mechanical parts; `nu_sdlc/tests/test_loop.py`
enforces the rest. Referenced from `CLAUDE.md`.
What belongs in an agent file, a skill or a stage prompt, and how to keep each small:
`CONTEXT-ENGINEERING.md`. Starting points: `agents/_templates/agent-template.md` and `skill-template.md`.

## Frontmatter (Claude Code subagent format)

| Field | Required | Rule |
|---|---|---|
| `name` | yes | Equals the filename stem. Lowercase, hyphenated, `nu-` prefix. |
| `description` | yes | When Claude should delegate to this agent — one sentence. |
| `tools` | yes | An allowlist. Omitted would inherit every tool, including `Agent`; `nu-sdlc scan` fails on a missing `tools`. Any agent whose `## Outputs` names a file path must include `Write`, `Edit` or `Bash`. |
| `tools: Agent(...)` | coordinators only | The five coordinators (`nu-prd-creator`, `nu-architect`, `nu-developer`, `nu-qa-reviewer`, `nu-release-agent`) carry `Agent(<names>)`; the list for 10/11/12 equals `specialist_routing` in `stage-registry.json` (tested). Leaf agents never carry `Agent`. Claude Code does not enforce the list for an agent that runs as a subagent, so the list is a rule the coordinator follows: it invokes only the agents named there. |
| `skills` | yes | At least one `nu-skill-*`; `nu-sdlc scan` fails on none. Every listed skill names this agent in its "Auto-loads for" sentence, and every skill that names this agent is listed here (tested, both directions). Each listed skill is loaded in full when the agent starts, so list only what the agent uses. |
| `model` | yes | `inherit`, `opus`, `sonnet` or `haiku`; `nu-sdlc scan` fails on anything else. `inherit` (the session's model) for the seats whose judgment carries risk: the five coordinators, `nu-architect`, `nu-security-architect`, `nu-tech-lead`, `nu-appsec-engineer`, `nu-pentest-engineer`, `nu-interviewer`, `nu-decision-maker`, `nu-code-reviewer`, `nu-compliance-reviewer`, `nu-incident-commander`. `sonnet` for implementation and specialist work. `haiku` for mechanical writing (`nu-release-manager`, `nu-engineering-manager`). Move an agent up a tier with evidence from `nu-sdlc history` (rework rate), not by guess. |
| `maxTurns` | yes | A bound on a runaway agent's spend. Defaults: 120 for coordinators, 80 for leaf agents. When hit, the agent stops and the coordinator routes the failure through `nu-sdlc route` — bounded retry, then Blocked and a human decision. Tune per agent with evidence from `nu-sdlc history`, not by guess. |

## Body

`# <name>`, a stage paragraph naming the stage(s) owned and the exact `nu-sdlc` commands run there,
then `## Inputs`, `## Outputs`, `## Steps`, `## When blocked`, `## Rules`, in that order. An agent
that mutates state cites the AGENTS.md rule number and the `nu-sdlc` command that satisfies it. No
agent instructs a human-only action (`decision resolve`, `verify mark`, `signoff`, `pause`,
`resume`, `profile set`, `pr open`, the transition to `Abandoned`, `human enroll`, `human audit`,
`install` with `--assets`, `--mcp`, `--user` or `--progress`) except to say a human does it, with
the passphrase at a terminal.

- `## Steps`: the ordered procedure, three to eight numbered steps per stage the agent serves,
  each naming the command or the file it touches. `nu-sdlc scan` fails on a file without it.
- `## When blocked`: what the agent does when an input is missing, when a command fails and when
  it cannot finish. The answer is one of: return `blocked` to the invoker, `nu-sdlc decision defer`,
  or `nu-sdlc route`. Never "continue on a guess". `nu-sdlc scan` fails on a file without it.

### Paths

`artifacts/`, `outputs/` and `inputs/` are relative to the engagement folder
(`$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/{engagement_name}/`) for Stages 00 to 06 and 13,
and to the ticket folder under it (`tickets/{ticket-id}/`) for Stages 07 to 12. The story itself
is `nu-sdlc/stories/<ticket-id>-<slug>.md` in the product repo.

### Short paths

A story is on a short path when its epic carries `Origin: hotfix` or `Origin: quick`. An agent
sees it in the `Origin` field of the epic file (`nu-sdlc/epics/<EP-id>-*.md`) that the story's
`Epic` field names. The hotfix path skips Stages 02 to 09 for the fix story, which enters at
Stage 10; the root-cause story of a hotfix epic enters at Stage 08 and runs Stages 08 and 09.
The quick path skips Stages 02 to 06, 08 and 09; Stage 07 runs for a quick story whose ticket
`ui_surface` is true, before Stage 10.

- For such a story, a document of a skipped stage (BRD, PRD, FRD, architecture document, epic
  threat model, ticket mapping, documentation stub, plan, and on the hotfix path the component
  spec) is not a missing input.
  Read it when it exists. When it does not, the story file (its body and its criteria) and
  `nu-sdlc interview show <EP-id>` stand in.
- The ticket's `outputs/nu-architect-output.json` is required on every path. On a short path its
  `personal_data` list (empty when none) is the list of record for personal data.
- `nu-developer`, `nu-qa-reviewer` and `nu-release-agent` pass this rule in every specialist
  invocation for such a story.

### Four rules every agent file follows

1. **One owner per output file.** An agent's `## Outputs` names only its own
   `outputs/<agent>-output.json` (`nu-sdlc scan` fails otherwise). A specialist returns its part in
   its reply; its coordinator writes the coordinator's file.
2. **No agent reaches an agent it cannot invoke.** A leaf agent that needs another agent says so
   in the `handoff` field of its reply. Its coordinator makes the call.
3. **Only a coordinator changes a tier.** A specialist reports `tier_tighten_to` with the reason.
   `nu-architect` (Stages 05, 08, 09) or `nu-qa-reviewer` (Stage 11) runs `nu-sdlc tier`.
4. **Every implementer and verifier gets the story.** Its acceptance criteria and their `Verify:`
   commands are in `## Inputs`, and every `Verify:` command passes before the agent returns.

`nu-sdlc route` records the failure itself. No agent runs `nu-sdlc log <stage> ... fail` for a stage
that has an `on_fail` trigger: the second event would use up a retry.

### Stage contracts and the registry

`stage-registry.json` is the one source of stage-to-agent routing, specialist routing, failure
triggers, workflows, seats and stage contracts. An agent file names its stage and the commands it
runs; it does not copy `specialist_routing` or `triggers`. Each stage's `contract` says whether the
stage is `always`, `full-pipeline`, `conditional` (with `applies_when`), `once` or `on-demand`, what it
outputs and what evidence closes it; a lane workflow lists the stages it `skips`. The CLI reads the
contracts (`nu_sdlc/stages.py`): `nu-sdlc graph --record` refuses a stage plan that skips a required
stage or gives a skip no reason, `nu-sdlc log <stage> <id> skipped` refuses a required stage, and Stage
10 of a full-pipeline story waits for a recorded plan. The `ok` of Stages 02 to 04 and 07 names its
document (`doc=<path>`), which must exist and carry the contract's `sections` as headings; at Stage
06 every `Traces` id must appear in a document Stage 02, 03 or 04 named. `nu-sdlc scan` checks the registry itself:
every agent it names has a file, every stage has a contract and a trigger, `max_retries` is 0 to 5, a
`reassess` agent has at least two retries, an `escalate_model` is a model name, every agent sits in exactly one seat, and every list names
existing stages.

### Evals

A change to what an agent, a skill or a stage prompt does comes with a new or changed eval case
(`evals/cases/<id>.json`) in the same commit. `nu-sdlc scan` fails when the workflow skill, or an
agent that invokes other agents, is named in the `covers` list of no case. Evals are run by hand
(`python3 evals/run.py --tier smoke`), never in CI: they cost money and need a login.

### Reply fields

A specialist's reply to its invoker uses these fields, defined in `nu-skill-handoff`:
`result` (pass, fail, done, not-run, no-budget), `changed_files`, `findings`, `handoff`,
`blocked`, `tier_tighten_to`, `breaking`.

### Seats

The table below is data in the stage registry. A review's author seats come from the ledger: the
seats of every agent that logged Stage 10 work on the story (`nu-sdlc log 10-implementation
<agent> <US-id> ...`; none on record, or a name no seat holds, is refused). `nu-sdlc new review
--reviewer <agent>` names an agent, and the CLI refuses a reviewer in any of the author seats (a
security reviewer sits in Security). This is consistent with the ledger, not proof of who called
the command. Done needs the latest code review stamped by the CLI, valid and passing, and for the
story's current commit. A story that was Done before reviews were stamped keeps the older rule
(Author and Reviewer in different seats, an unknown name counting as a seat of its own). A
sign-off review does not count as the independent review.

| Seat | Agents |
|---|---|
| Engineering | `nu-developer`, `nu-frontend-engineer`, `nu-backend-engineer`, `nu-fullstack-engineer`, `nu-database-engineer`, `nu-mobile-engineer`, `nu-devops-engineer`, `nu-cloud-engineer`, `nu-data-engineer`, `nu-sre-engineer`, `nu-release-agent`, `nu-release-manager`, `nu-technical-writer`, `nu-engineering-manager`, `nu-dependency-engineer`, `nu-integrator`, `nu-finops-engineer`, `nu-incident-commander`, `nu-content-writer` |
| QA | `nu-qa-reviewer`, `nu-qa-automation-engineer`, `nu-performance-engineer`, `nu-accessibility-engineer`, `nu-code-reviewer`, `nu-api-contract-engineer`, `nu-environment-engineer` |
| Product | `nu-prd-creator`, `nu-business-analyst`, `nu-ux-researcher`, `nu-ui-designer`, `nu-interviewer`, `nu-market-researcher`, `nu-product-manager`, `nu-estimator` |
| Architect | `nu-architect`, `nu-tech-lead`, `nu-decision-maker` |
| Security | `nu-security-architect`, `nu-appsec-engineer`, `nu-pentest-engineer`, `nu-secops-analyst`, `nu-compliance-reviewer` |

## Conduct block

The last three bullets of every `## Rules` section are exactly the following, verbatim. They are
maintained here once; `nu-sdlc scan` fails on any file whose block differs (REQ-8: one source, not 42
copies to drift).

```
- **Parallel calls:** When tool calls or subagent invocations do not depend on each other, issue them in one message so they run at the same time. Run them in sequence only when one needs another's result.
- **Output Constraints:** Do not generate conversational filler or pleasantries (e.g., "Here is the document..."). Produce ONLY the requested structured output, JSON, or document content. Be highly concise and professional.
- **Verification:** Always double-check your output against the requested format and provided inputs before concluding your task.
```
