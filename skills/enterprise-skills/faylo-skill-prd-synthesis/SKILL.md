---
name: faylo-skill-prd-synthesis
description: What the BRD, PRD and FRD each contain, how each narrows the last, and how every business rule is sourced. Used when the planning documents are written from a one-line request.
---

# faylo-skill-prd-synthesis

## Applies to
Auto-loads for `faylo-prd-creator`. Use it when you write or revise the BRD, PRD or FRD.

## Method
1. Read the request, the engagement's `business-context/` file and, if `faylo-sdlc/baseline.json` exists, the `artifacts/00-adopt/as-is-*.md` files.
2. Write the BRD:
   - Problem: what is wrong today, in the business's terms.
   - Users: who has the problem.
   - Success metric: a number and how it is measured.
   - Scope: what this engagement changes.
   - Out of scope: what it does not change.
   - Open questions.
3. Write the PRD from the BRD: user stories, each with EARS criteria (`faylo-skill-ears`).
4. Write the FRD from the PRD: per story the inputs, outputs, states, edge cases and error responses.
5. Each document narrows the last. Add no scope the earlier document does not have.
6. Source every business rule: cite the `business-context/` file and the line it comes from, as `(business-context/<file>.md: "<quoted rule>")`.
7. A rule that is not in the business context is an open question. Run `python3 -m faylo decision defer <id> "<question>" --option <a> --option <b>` with it, so a human answers it. `<id>` is the epic id (`<EP-id>`) at Stages 02 to 05 and the story id after that. Never assume it.
8. With `faylo-sdlc/baseline.json` present, each document has a section stating what changes against the as-is files.

## Checklist
- [ ] Every business rule cites its source line.
- [ ] Every unsourced rule is an open question with a `python3 -m faylo decision defer`.
- [ ] Out of scope is written.
- [ ] The success metric is a number with a measurement method.
- [ ] The FRD is concrete enough to size without a question.
- [ ] With a baseline, each document states what changes against the as-is.

## Output
```
# BRD: <title>
## Problem
## Users
## Success metric
## Scope
## Out of scope
## Open questions
## Change against as-is   (only with a baseline)

# PRD: <title>
## Story <id>: <title>
AC1: <EARS sentence>

# FRD: <title>
## Story <id>
Inputs | Outputs | States | Edge cases | Error responses
```

## Do not
- Do not name another client or reuse another engagement's rules.
- Do not copy the request back as the problem. State what is wrong and for whom.
- Do not fill a gap with an assumption. Defer it.
- Do not add scope in the PRD or FRD that the BRD does not have.
