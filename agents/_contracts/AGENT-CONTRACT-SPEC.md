# Agent contract spec

Source of truth for what every `agents/faylo-*.md` file must contain, and for the one conduct
block they all share. `faylo scan` enforces the mechanical parts; `faylo/tests/test_loop.py`
enforces the rest. Referenced from `CLAUDE.md`.

## Frontmatter (Claude Code subagent format)

| Field | Required | Rule |
|---|---|---|
| `name` | yes | Equals the filename stem. Lowercase, hyphenated, `faylo-` prefix. |
| `description` | yes | When Claude should delegate to this agent — one sentence. |
| `tools` | yes | An allowlist. Omitted would inherit every tool, including `Agent`; `faylo scan` fails on a missing `tools`. Any agent whose `## Outputs` names a file path must include `Write`, `Edit` or `Bash`. |
| `tools: Agent(...)` | coordinators only | The five coordinators (`faylo-prd-creator`, `faylo-architect`, `faylo-developer`, `faylo-qa-reviewer`, `faylo-release-agent`) carry `Agent(<names>)`; the list for 10/11/12 equals `specialist_routing` in `stage-registry.json` (tested). Leaf agents never carry `Agent`. |
| `skills` | when claimed | Every `faylo-skill-*` whose SKILL.md says it auto-loads for this agent is listed here (tested, both directions). |
| `model` | yes | `inherit`, `opus`, `sonnet` or `haiku`; `faylo scan` fails on anything else. `inherit` (the session's model) for the seats whose judgment carries risk: the five coordinators, `faylo-architect`, `faylo-security-architect`, `faylo-tech-lead`, `faylo-appsec-engineer`, `faylo-pentest-engineer`. `sonnet` for implementation and specialist work. `haiku` for mechanical writing (`faylo-release-manager`, `faylo-technical-writer`, `faylo-engineering-manager`). Move an agent up a tier with evidence from `faylo history` (rework rate), not by guess. |
| `maxTurns` | yes | A bound on a runaway agent's spend. Defaults: 120 for coordinators, 80 for leaf agents. When hit, the agent stops and the coordinator routes the failure through `faylo route` — bounded retry, then Blocked and a human decision. Tune per agent with evidence from `faylo history`, not by guess. |

## Body

`# <name>`, a stage paragraph naming the stage(s) owned and the exact `faylo` commands run there,
then `## Inputs`, `## Outputs`, `## Rules`. An agent that mutates state cites the AGENTS.md rule
number and the `faylo` command that satisfies it. No agent instructs a human-only action
(`decision resolve`, `verify mark`, `signoff`, `pause`, `resume`) except to say a human does it.

## Conduct block

The last three bullets of every `## Rules` section are exactly the following, verbatim. They are
maintained here once; `faylo scan` fails on any file whose block differs (REQ-8: one source, not 28
copies to drift).

```
- **Parallel calls:** When tool calls or subagent invocations do not depend on each other, issue them in one message so they run at the same time. Run them in sequence only when one needs another's result.
- **Output Constraints:** Do not generate conversational filler or pleasantries (e.g., "Here is the document..."). Produce ONLY the requested structured output, JSON, or document content. Be highly concise and professional.
- **Verification:** Always double-check your output against the requested format and provided inputs before concluding your task.
```
