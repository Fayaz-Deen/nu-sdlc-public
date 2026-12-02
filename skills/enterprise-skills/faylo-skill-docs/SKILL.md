---
name: faylo-skill-docs
description: How to write the three kinds of documentation the pipeline asks for (a business-context draft, a doc stub, the final user text), each traced to code or the FRD. Used at Stages 00, 06 and 12.
---

# faylo-skill-docs

## Applies to
Auto-loads for `faylo-technical-writer`. Use it whenever a business-context draft, a documentation stub or the final documentation is written.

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

## Checklist
- [ ] Every statement can be traced to the code or the FRD.
- [ ] No planned-but-unshipped behaviour.
- [ ] The stub has all five headings in order.
- [ ] Each task has exactly one example, and it works on the shipped code.
- [ ] The business-context draft is one page and cites its sources.

## Output
Stage 00: `artifacts/00-adopt/business-context-draft.md` in the engagement folder; a human copies it into faylo-sdlc. Stages 06 and 12: files under the target repo's `docs/`. A stub or final page has this shape:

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
- Do not write into the `faylo-sdlc` repo.
- Do not copy the FRD wholesale. Write for the reader who uses the feature.
