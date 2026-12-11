---
name: nu-skill-invest
description: The six INVEST tests for a user story and the fix for each failure. Used when stories are written and broken down into tickets.
---

# nu-skill-invest

## Applies to
Auto-loads for `nu-prd-creator`. Use it on every user story before it becomes a ticket.

## Method
1. Test each story against the six letters. Each has one test:

   | Letter | Test |
   |---|---|
   | Independent | It can ship alone. If it cannot, record `Depends-On` with the story it needs. |
   | Negotiable | It states the outcome, not the build. |
   | Valuable | A user or the business can see the result. |
   | Estimable | No unknown blocks sizing. |
   | Small | 13 points or below (`architecture-principles/agile-standards.md`; the repo's own file first, else the installed copy under `.claude/architecture-principles/`). |
   | Testable | It has at least one EARS criterion. |

2. Apply the fix for a failure:
   - Fails Small: split into vertical slices. Each slice goes through every layer it needs and gives a result a user can see.
   - Fails Estimable: name the unknown. Defer it with `python3 -m nu_sdlc decision defer <id> "<question>" --option <a> --option <b>` (`<id>` is the epic id `<EP-id>` at Stages 02 to 05 and the story id after that; a human answers it), or add a spike story that answers it.
   - Fails Testable: rewrite the criteria with `nu-skill-ears`.
   - Fails Independent: record `Depends-On`, or merge the two stories if neither has value alone.
   - Fails Negotiable: rewrite as the outcome; move the build detail to the FRD.
   - Fails Valuable: merge it into the story whose result it serves.
3. Test the fixed story again.

## Checklist
- [ ] Every story has all six letters marked.
- [ ] No story is above 13 points.
- [ ] Every story has at least one EARS criterion.
- [ ] Every dependency is recorded as `Depends-On`.
- [ ] Every failure has a fix applied.

## Output
Per story:

```
Story <id>: <title>
I yes | N yes | V yes | E no | S yes | T yes
Fix: <the fix applied, or none>
```

## Do not
- Do not split by layer (a database story, an API story, a UI story). Split by user-visible slice.
- Do not pass a story with an unknown that blocks sizing.
- Do not mark Testable without an EARS criterion.
