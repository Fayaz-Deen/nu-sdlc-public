---
name: faylo-skill-tdd
description: The test-first loop for implementing a story so every acceptance criterion has a test and every Verify command passes. Used by implementation specialists at Stage 10.
---

# faylo-skill-tdd

## Applies to
Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer` and `faylo-mobile-engineer`. Use it for every story you implement.

## Method
For each acceptance criterion of the story:
1. Write one test at the lowest level that can decide it (unit, then integration, then end-to-end). Name the test for the behaviour.
2. Run it and see it fail. Check the failure is for the right reason (the behaviour is missing), not a typo, import error or wrong setup.
3. Write the least code that makes it pass.
4. Run it and see it pass.
5. Refactor with the tests passing. Run them again after the refactor.

When every criterion is done:
6. Run the project's whole test command.
7. Run every `Verify:` command of the story. Each must pass.

Writing the test first is the default. What is required is the outcome: every criterion has a test, and every `Verify:` command passes.

## Checklist
- [ ] Every acceptance criterion has a test.
- [ ] Each new test was seen to fail before the change, or the reply says why it could not fail first.
- [ ] No test asserts on a mock's own return value.
- [ ] The whole test command passes.
- [ ] Every `Verify:` command of the story passes.

## Output
In the reply, under tests added:

```
| criterion | test | level | failed first (yes, or no: <reason>) |
|---|---|---|---|
| AC1 | test_expired_token_returns_401 | unit | yes |
```

Then each `Verify:` command and its result.

## Do not
- Do not claim coverage numbers. Nothing in the pipeline measures them.
- Do not change a test to make it pass. Change the code, or report that the criterion is wrong.
- Do not test a mock: a test that only checks the value you told the mock to return proves nothing.
- Do not skip or mark a failing test as expected to fail.
