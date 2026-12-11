---
name: nu-skill-adr
description: When to raise an Architecture Decision Record at Stage 05 and the one-page format it takes. Used by the architect when a plan departs from a principle or picks between options with different reach.
---

# nu-skill-adr

## Applies to
Auto-loads for `nu-architect`. Use it at Stage 05 when deciding whether a change needs an ADR, and when writing one.

## Method
1. Read the rules in `architecture-principles/*.md` that touch the change (the repo's own file first, else the installed copy under `.claude/architecture-principles/`).
2. Raise an ADR only in one of two cases:
   - The plan departs from a rule in `architecture-principles/`.
   - The plan picks between two workable options whose reach differs (one touches a shared module, data store or contract and the other does not).
3. If a principle already covers the case and the plan follows it, write no ADR.
4. Number ADRs in order within the engagement: list `artifacts/05-architecture/adr-*.md` and take the next three-digit number.
5. Write the file at `artifacts/05-architecture/adr-<nnn>-<slug>.md`, one page, with the headings in the Output template.
6. For a departure from a principle, also run `python3 -m nu_sdlc decision defer <id> "<question with the ADR path>" --option accept --option reject`. `<id>` is the epic id (`<EP-id>`) at Stages 02 to 05 and the story id after that. A human answers it and accepts a departure, never the agent.
7. List the ADR path in the `adr` field of your output.

## Checklist
- [ ] The ADR cites the principle file and the exact rule it departs from or applies.
- [ ] Consequences say what breaks or must be redone if the decision is reversed.
- [ ] A departure from a principle has a matching `python3 -m nu_sdlc decision defer`.
- [ ] No ADR exists for a case a principle already covers.
- [ ] The file fits on one page.

## Output
`artifacts/05-architecture/adr-<nnn>-<slug>.md`:

```
# ADR-<nnn>: <title>

## Status
Proposed | Accepted | Superseded by adr-<nnn>

## Context
<the forces: the requirement, the constraint, the options considered>

## Decision
<what is chosen, in one or two sentences>

## Consequences
<what gets easier, what gets harder, what breaks if reversed>

## Principle affected
<architecture-principles/<file>.md: the rule, quoted> or "none"
```

A new ADR starts as Proposed.

## Do not
- Do not write an ADR for a choice inside one module.
- Do not use the term "Deviation Scan". It is not a step in this pipeline.
- Do not write the status field as a line that starts with the word and a colon. Keep it a heading, as in the template.
- Do not mark a departure Accepted yourself.
