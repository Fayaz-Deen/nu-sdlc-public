---
name: nu-skill-test-plan
description: A story's test plan as an obligation trace: every acceptance criterion, FRD edge case, threat-model mitigation and principle the story must meet, each mapped to the test that proves it. Written at Stage 09, checked at Stage 11.
---

# nu-skill-test-plan

## Applies to
Auto-loads for `nu-architect` (writes the plan at Stage 09) and `nu-qa-reviewer` (checks it at Stage 11).

## Method
1. List the story's obligations. One row for each:
   - each acceptance criterion of the story (`AC1`, `AC2`, ...);
   - each FRD edge case the story's `Traces` names;
   - each mitigation in the story's threat model with disposition `mitigated <test>` or still `open`;
   - each rule under `architecture-principles/` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`) the story's surface must meet (for example a timeout
     from `resiliency.md`, a budget from `performance-budgets.md`).
2. For each obligation, name the proof:
   - the level (`unit`, `integration`, `end-to-end`, `manual`), from `nu-skill-testing-pyramid`;
   - the test file and test name, or the `Verify:` command of the criterion;
   - `manual` only when no command can decide it, with what a human checks.
3. An obligation with no proof is a gap. Fix it in the plan before the story goes Ready: add a test
   to write at Stage 10, or a `Verify:` command.
4. Write the plan to the ticket's `artifacts/09-planning/test-plan.md`.
5. At Stage 11, check each row against the change: the named test exists, it fails without the change
   or covers the obligation's case, and it passes. A row that does not hold is a finding.

## Checklist
- [ ] Every acceptance criterion has a row.
- [ ] Every traced FRD edge case and every threat-model mitigation has a row.
- [ ] Every row names a level and a test or a command.
- [ ] No row is `manual` when a command could decide it.
- [ ] No gap is left when the story goes Ready.

## Output
`artifacts/09-planning/test-plan.md`:

```
| Obligation | Source | Level | Proof | Status |
|---|---|---|---|---|
| AC1 | story | unit | tests/test_x.py::test_rounds_down | planned |
| Empty basket | FRD-E3 | integration | tests/test_api.py::test_empty | planned |
| Rate limit on login | threat-model T2 | integration | tests/test_login.py::test_limit | planned |
```

Stage 11 sets `Status` to `proved`, `missing` or `fails` for each row and reports every row that is not `proved`.

## Do not
- Do not count one test as proof of an obligation it does not exercise.
- Do not leave an edge case out because it is unlikely.
- Do not mark a row `proved` from the test's name alone; run it.
