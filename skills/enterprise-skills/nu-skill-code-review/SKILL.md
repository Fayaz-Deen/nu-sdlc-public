---
name: nu-skill-code-review
description: The order of checks, severity scale and verdict rule for reviewing a ticket's diff at Stage 11. Used by the QA reviewer.
---

# nu-skill-code-review

## Applies to
Auto-loads for `nu-qa-reviewer` and `nu-code-reviewer`. Use it whenever you review a diff against a story.

## Method
Check in this order. Record every finding as you go.
1. Each acceptance criterion against the diff: is there code that meets it, and a test or `Verify:` command that decides it?
2. The changed files against the architect's `blast_radius`. A file outside it is a finding, and set `tier_tighten_to` with the reach it adds. `nu-qa-reviewer` then runs `python3 -m nu_sdlc tier <story-id> <tier> --stage 11-verification --by nu-qa-reviewer`. One exception: a test file that Stage 11 itself added or changed, named by `nu-qa-reviewer` as `stage11_test_files`. Review it as code, but do not hold it against `blast_radius`, and do not expect it in the developer output: the developer did not write it and has nothing to fix. A file in that list that is not a test file gets no exception.
3. Error handling at boundaries: calls to the network, disk, database and other services. An error is handled or passed up, never swallowed.
4. Input validation where data enters: request bodies, query strings, files, messages.
5. Secrets: no key, token or password in code, config or tests.
6. A test for every new branch of logic (each `if`, each error path).
7. Names and function size: names say what a thing is; a function does one job.
8. Dead code: unused functions, commented-out code, debug output.

Give each finding a severity:

| Severity | Meaning |
|---|---|
| blocker | A criterion is not met, a secret is exposed, data can be lost or leaked, or a file outside the blast radius changed without a tier raise (a Stage 11 test file excepted, see check 2). |
| major | A real bug or missing test that is not a blocker. |
| minor | Clarity or maintainability. |

Any blocker means the verdict is fail.

## Checklist
- [ ] Every acceptance criterion was checked against the diff.
- [ ] Every changed file was compared to `blast_radius`.
- [ ] The review names at least one thing that was checked and could have failed.
- [ ] Each finding has file, line, problem and fix.
- [ ] The verdict is fail if there is any blocker.

## Output
```
| file:line | severity | problem | fix |
|---|---|---|---|
| src/orders/api.py:42 | blocker | request body not validated | validate with the existing OrderSchema |

Checked: <what was checked and could have failed>
Verdict: pass | fail
```

## Do not
- Do not review your own seat's work.
- Do not rewrite the code. State the fix; the developer makes it.
- Do not raise style points a formatter handles.
- Do not pass a diff because the tests pass. Tests show only what they check.
