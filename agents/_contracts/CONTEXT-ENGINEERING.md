# Context engineering

Rules for what goes into an agent's context: the agent file, the skills it preloads, the stage
prompt and what its invoker passes. Every byte is read on every run, by every engagement, so a
file here is written for cost as much as for clarity. Templates: `agents/_templates/agent-template.md`
and `agents/_templates/skill-template.md`. `AGENT-CONTRACT-SPEC.md` holds what `nu-sdlc scan` enforces;
these rules are what review enforces.

## What goes where

| Content | Home | Loaded |
|---|---|---|
| Who the agent is, its stages, inputs, outputs, steps | `agents/nu-<name>.md` | Every run of that agent |
| A method used by more than one agent (INVEST, STRIDE, a checklist) | `skills/enterprise-skills/nu-skill-<topic>/SKILL.md` | Every run of each agent that lists it |
| What the main session does at one stage | `skills/enterprise-skills/nu-sdlc-workflow/stages/<stage>.md` | Read when that stage starts |
| Long reference (a table of rules, a worked example) | `agents/_reference/nu-<agent>/` | Read by the agent only when a step says so |
| Facts about one product or client | `business-context/<file>.md` | Read when cited |
| Rules that hold across engagements | `architecture-principles/<file>.md`; in a product repo the repo's own file, else the copy `nu-sdlc install` put in `.claude/architecture-principles/` | Read when cited |

## Rules

1. One fact lives in one file. Other files point to it by path; they do not copy it.
2. A skill teaches one method. Two methods are two skills; an agent lists only what it uses,
   because a listed skill is loaded in full every time (`SKILL_MAX_LINES` bounds it).
3. An agent file states what to do, not why the pipeline was designed this way. History and
   rationale go to `docs/`.
4. A step names the command or the file it touches. "Check the story" is not a step;
   "run `nu-sdlc history --artifact-id <US-id>`" is.
5. An invoker passes paths, not file contents: the agent reads what it needs.
6. Reference material over a paragraph moves to `agents/_reference/` and a step says when to read it.
7. Write for a reader with no memory of earlier runs: no "as before", no "the usual".
8. Every rule is testable by a reader: "must", "never", a number, a command. Not "try to", not "where possible".
9. Before adding text, look for the file that already says it, and change that one.
10. A change to an agent or a skill is a production change: `nu-sdlc scan`, the unit tests, and
    for a behavior change an eval case under `evals/cases/` with before and after results.
