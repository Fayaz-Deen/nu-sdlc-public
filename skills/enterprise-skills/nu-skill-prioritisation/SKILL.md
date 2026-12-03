---
name: nu-skill-prioritisation
description: How to write options that differ in scope, and how to order stories with MoSCoW and RICE under their dependencies. Used in the discovery workflow and at Stage 06.
---

# nu-skill-prioritisation

## Applies to
Auto-loads for `nu-product-manager`. Use it whenever options are written for an idea or the stories of an epic are put in order.

## Method
Options (discovery):
1. Write two or three options. Each is a different scope, not a different wording.
2. One option is the smallest version that still solves the stated problem.
3. For each option state: the problem it solves, the user, the success criteria, what it leaves out, and the research claims it rests on.
4. State what a human gives up by choosing each one. Recommend none as chosen.

Ordering (Stage 06):
1. Sort each story with MoSCoW (from DSDM):
   - Must have: without it the release fails its purpose or breaks a rule.
   - Should have: important, but the release works without it.
   - Could have: wanted, small effect if left out.
   - Won't have this time: agreed as out for now.
   The class comes from the PRD's success criteria, never from preference.
2. Inside one class, score with RICE: (Reach x Impact x Confidence) / Effort.
   - Reach: people or events affected in a stated period, from a document.
   - Impact: 3 massive, 2 high, 1 medium, 0.5 low, 0.25 minimal.
   - Confidence: 100% high, 80% medium, 50% low.
   - Effort: the story's size, from the estimator.
3. A number no document gives is written `unknown`, and Confidence drops to 50%. With Reach unknown for every story, order by MoSCoW and risk alone and say so.
4. Apply the dependencies last: a story never comes before a story it depends on, whatever its score.
5. Move a story forward when it removes a large risk early: an unproven integration, a shared contract, a schema change other stories build on.
6. Write one line of reason for each position.

## Checklist
- [ ] Options differ in scope, and one is the smallest that solves the problem.
- [ ] Each option says what it leaves out.
- [ ] Each story has a MoSCoW class with its reason from the PRD.
- [ ] Each RICE number has a source or is `unknown`.
- [ ] No story is ordered before one it depends on.
- [ ] Every Must have comes before every Could have, unless a dependency says otherwise.

## Output
Options, in the reply:

```
Option A: <name>
problem: ...   user: ...   success criteria: ...
leaves out: ...
rests on: <research claims and their sources>
gives up: ...
```

Order, in the reply:

```
| # | story | MoSCoW | reach | impact | confidence | effort | RICE | reason |
|---|---|---|---|---|---|---|---|---|
| 1 | STORY-12 | Must | unknown | 2 | 50% | 3 | unknown | every other story reads its schema |
```

## Do not
- Do not choose the option. A human answers the deferred decision.
- Do not invent a Reach figure, a revenue figure or a business rule.
- Do not class everything as Must have. If more than about 60% of the effort is Must have, say the scope is at risk (the DSDM guideline).
- Do not let a score override a dependency.
- Do not size the stories. The estimator does.
