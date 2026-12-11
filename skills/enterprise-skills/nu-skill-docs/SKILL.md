---
name: nu-skill-docs
description: How to write the four kinds of documentation the pipeline asks for (a business-context draft, a doc stub, the final user text, a launch note), each traced to code or the FRD. Used at Stages 00, 06 and 12.
---

# nu-skill-docs

## Applies to
Auto-loads for `nu-technical-writer`. Use it whenever a business-context draft, a documentation stub or the final documentation is written.

## Method
Stage 00, the business-context draft:
1. One page at most.
2. Only facts specific to this product: its users, its rules, its limits. No general domain explanation.
3. Each fact cites the file it was read from.

Stage 06, the stub:
1. One file per capability, with these headings in order: What it does, Who uses it, How to use it, Configuration, Limits.
2. Fill what the FRD already says. Leave the rest as a named open question.

Stage 12, the final text:
1. Write from the diff and the FRD. Where they differ, the diff wins; note the difference in `handoff`.
2. One example per task, taken from or run against the shipped code.
3. Name every configuration option with its default, from the code.
4. State each limit the code enforces (sizes, rates, supported versions).

Stage 12, the launch note (`artifacts/12-release/launch-note.md`), for the people who run and support the change:
1. What changed, in the user's words, one paragraph.
2. Who is affected: users, roles, other services, data.
3. How to tell it works: the signal from the Stage 12 note (`architecture-principles/observability.md`; the repo's own file first, else the installed copy under `.claude/architecture-principles/`), or "no signal".
4. How to roll it back, from the release's rollback path (`architecture-principles/release-strategy.md`).
5. Known limits and open decisions (`nu-sdlc decision list`).
6. Who to ask: from `business-context/`, or "not stated". Never invent a contact.

## Checklist
- [ ] Every statement can be traced to the code or the FRD.
- [ ] No planned-but-unshipped behaviour.
- [ ] The stub has all five headings in order.
- [ ] Each task has exactly one example, and it works on the shipped code.
- [ ] The business-context draft is one page and cites its sources.
- [ ] The launch note has all six parts; an unknown part says so.

## Output
Stage 00: `artifacts/00-adopt/business-context-draft.md` in the engagement folder; a human copies it into nu-sdlc. Stages 06 and 12: files under the target repo's `docs/`; at Stage 12 also the launch note in the ticket folder, with the headings What changed, Who is affected, How to tell it works, How to roll back, Known limits, Who to ask. A stub or final page has this shape:

```
# <Capability>
## What it does
## Who uses it
## How to use it
## Configuration
## Limits
```

## Do not
- Do not write marketing text.
- Do not document what was planned and not shipped.
- Do not write into the `nu-sdlc` repo.
- Do not copy the FRD wholesale. Write for the reader who uses the feature.
