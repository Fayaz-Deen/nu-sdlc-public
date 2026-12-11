---
name: nu-skill-issue-triage
description: How to order and check stories at ticket breakdown (Stage 06) and order subtasks at planning (Stage 09). Used by the tech lead.
---

# nu-skill-issue-triage

## Applies to
Auto-loads for `nu-tech-lead`. Use it when you order stories into tickets and when you plan a ticket's subtasks.

## Method
At ticket breakdown:
1. Read every story with its points, criteria and `Depends-On`.
2. Check each story: no more than 13 points (`architecture-principles/agile-standards.md`; the repo's own file first, else the installed copy under `.claude/architecture-principles/`), a vertical slice, at least one EARS criterion. Send a failing story back to `nu-prd-creator` with the reason.
3. Order by dependency, not by PRD order: a story comes after every story it depends on. Among stories with no order between them, put the one that removes the most risk first.
4. Flag any story that touches a shared contract (an API another team calls, a shared schema, an event format) for `nu-architect`.

At Stage 09 planning:
5. Break the ticket into subtasks.
6. Order the subtasks so the build passes after each one. A new field is added before code reads it; a caller changes after the callee supports both forms.

## Checklist
- [ ] No story above 13 points.
- [ ] Each story is a vertical slice with at least one EARS criterion.
- [ ] Every story comes after the stories it depends on.
- [ ] Every story that touches a shared contract is flagged.
- [ ] At Stage 09, the build passes after each subtask.

## Output
```
1. <story id> <title>: <reason for this place in the order>
2. <story id> <title>: after <story id>, because <reason>

Flags for nu-architect:
- <story id>: touches <shared contract>
```

## Do not
- Do not change a tier. Only `nu-architect` assigns one; raise a flag instead.
- Do not rewrite a criterion. Send it back to `nu-prd-creator`.
- Do not split until a story has no user-visible result.
- Do not order by PRD order when a dependency says otherwise.
