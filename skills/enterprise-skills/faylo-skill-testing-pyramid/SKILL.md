---
name: faylo-skill-testing-pyramid
description: How to choose the test level for each acceptance criterion and keep the automated suite deterministic at Stage 11. Used by the QA automation engineer.
---

# faylo-skill-testing-pyramid

## Applies to
Auto-loads for `faylo-qa-automation-engineer`. Use it when you write or extend the automated tests for a ticket.

## Method
1. List the story's EARS criteria and the tests that already exist for them.
2. For each criterion without a test, pick the lowest level that can decide it:
   - Unit: logic inside one function or class.
   - Integration: two parts together, such as code and its database, or a service and its API contract.
   - End-to-end: a full user flow through the running system.
3. Use end-to-end only for the flows a user cannot work without (sign in, pay, the core task of the story).
4. Roughly 70% unit, 20% integration, 10% end-to-end is a rule of thumb, not a target to hit.
5. Make every test deterministic:
   - No sleeps. Wait for a condition.
   - No call to a third party. Use a stub or a local fake.
   - Fixed data, fixed clock, fixed random seed.
6. Name each test for the behaviour it checks (`rejects_expired_token`, not `test_auth_3`).
7. Run the new tests three times in a row. A test that passes and fails on the same code is flaky; fix it or remove it.

## Checklist
- [ ] Every EARS criterion maps to a test.
- [ ] Each test is at the lowest level that can decide its criterion.
- [ ] No sleeps and no third-party calls.
- [ ] Each test is named for its behaviour.
- [ ] No flaky test is left in the suite.

## Output
Reply fields:

| Field | Value |
|---|---|
| `result` | `pass`, `fail` or `not-run` |
| `changed_files` | list of paths |
| criteria table | see below |

```
| criterion | level | test name |
|---|---|---|
| AC1 | unit | rejects_expired_token |
| AC2 | end-to-end | customer_can_place_order |
```

## Do not
- Do not add an end-to-end test for what a unit test can decide.
- Do not leave a flaky test in the suite, and do not retry it until it passes.
- Do not call a real third-party service from a test.
- Do not test implementation details a refactor would break.
