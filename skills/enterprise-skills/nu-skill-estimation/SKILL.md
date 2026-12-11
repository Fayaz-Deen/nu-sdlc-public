---
name: nu-skill-estimation
description: How to size an option with T-shirt sizes and a story with story points (1, 2, 3, 5, 8, 13), by comparison with a reference story. Used in the discovery workflow and at Stage 06.
---

# nu-skill-estimation

## Applies to
Auto-loads for `nu-estimator`. Use it whenever an option or a story is given a size.

## Method
The convention is in `architecture-principles/agile-standards.md`. Read the repo's own file first, else the installed copy `.claude/architecture-principles/agile-standards.md`; it wins over this file. Without it, this file's scale and modes are the convention.

1. Use the right scale for the level:
   - Before tickets exist (an option, a one-pager): T-shirt sizes S, M, L, XL.
   - A story: story points on the scale 1, 2, 3, 5, 8, 13.
2. Use the sizing mode passed in:
   - strict (client engagements): an estimate is a commitment. Size for the likely case plus the named risks.
   - relaxed (Nu Pulse internal): an estimate is a planning input and is expected to shift.
3. Size by comparison, not by counting hours. Story points are relative:
   - Pick a reference story: small, clear and well understood. Give it its points.
   - Size each other story against it: about the same, about twice, about half.
4. Judge three things for each story:
   - work: how much there is to build and test,
   - complexity: how many parts, rules and edge cases,
   - uncertainty: what is not yet known (a new integration, an unclear rule).
5. When a size falls between two values, take the higher one. The gaps in the scale grow because large work is less certain.
6. A story above 13 points is not sized. Mark it `split` and name where it divides: by acceptance criterion, by surface, or by happy path first and edge cases after.
7. For a single figure with a range, use a three-point estimate (PERT): (optimistic + 4 x most likely + pessimistic) / 6. Use it only when the invoker asks for a range.
8. Write the reason for each size in one line, and the question that would change it.
9. Size T-shirts against each other the same way: the smallest option first, then the others relative to it. Say what makes an XL an XL.

## Checklist
- [ ] `architecture-principles/agile-standards.md` was read (the repo's own or the installed copy), or neither exists and this file's scale was used.
- [ ] The sizing mode is stated.
- [ ] Every story has one of the six values, or is marked `split`.
- [ ] The reference story is named.
- [ ] Each size has a one-line reason.
- [ ] Open questions that would change a size are listed.

## Output
Stories, in the reply:

```
mode: strict | relaxed
reference: STORY-7, 2 points

| story | points | reason | would change if |
|---|---|---|---|
| STORY-7 | 2 | one endpoint, one table, rules are written | - |
| STORY-9 | 8 | new payment provider, error cases not all known | provider sandbox is available |
| STORY-11 | split | covers three surfaces | split by surface |
```

Options, in the reply: one line each with the T-shirt size, the reason and the open questions.

## Do not
- Do not use a value outside 1, 2, 3, 5, 8, 13, or a range such as "3 to 5".
- Do not turn points into hours, days or dates unless the project's own mapping is passed in. Invent no mapping.
- Do not size a story whose acceptance criteria are missing. Return the question.
- Do not lower a size to fit a deadline.
- Do not compare points across engagements. A point is relative to its own reference story.
