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
2. The changed files against the architect's `blast_radius`. A file outside it is a finding, and set `tier_tighten_to` with the reach it adds. `nu-qa-reviewer` then runs `python3 -m nu_sdlc tier <story-id> <tier> --stage 11-verification --by nu-qa-reviewer`. One exception: a test file that Stage 11 itself added or changed, named by `nu-qa-reviewer` as `stage11_test_files`. Review it as code, but do not hold it against `blast_radius`, and do not expect it in the developer output: the developer did not write it and has nothing to fix. A file in that list that is not a test file gets no exception. Release paths (top-level `*.md` files, `docs/`, top-level `CHANGELOG*` files) and test files need no `blast_radius` entry, whoever changed them: a change to one is never a finding for being outside the declaration, and raises no tier.
3. Error handling at boundaries: calls to the network, disk, database and other services. An error is handled or passed up, never swallowed.
4. Input validation where data enters: request bodies, query strings, files, messages.
5. Secrets: no key, token or password in code, config or tests.
6. A test for every new branch of logic (each `if`, each error path).
7. Names and function size: names say what a thing is; a function does one job.
8. Dead code: unused functions, commented-out code, debug output.

Give each finding a severity:

| Severity | Meaning |
|---|---|
| critical | A secret is exposed, or data can be lost or leaked. |
| high | A criterion is not met, or a file outside the blast radius changed without a tier raise (release paths and test files excepted, see check 2). |
| medium | A real bug or a missing test that is not critical or high. |
| low | Clarity or maintainability that must still change before release. |

Every finding is a row, and every row is `open` until the developer's commit fixes it (`fixed <commit>`) or a human accepts it with a decision (`accepted <DC-id>`). Any `open` row means the verdict is fail: the CLI sets it. A remark that need not change before release is a note under the table, not a row.

## Checklist
- [ ] Every acceptance criterion was checked against the diff.
- [ ] Every changed file was compared to `blast_radius`.
- [ ] The review names at least one thing that was checked and could have failed.
- [ ] Each finding is one row: file:line, the problem and the fix in one line, with no `|` in it.
- [ ] An earlier failing review's open rows are all in the table again, each with its disposition.

## Output
The `--body` of `nu-sdlc new review`:
```
| Finding | Severity | Disposition |
|---|---|---|
| src/orders/api.py:42 request body not validated; validate with the existing OrderSchema | high | open |

Checked: src/orders/api.py, tests/test_orders.py
```
With no finding: the line `No findings.` instead of the table, and the `Checked:` line. `Checked:` names the files read, among them every file the story changed (release paths aside): the CLI refuses a review that leaves one out.

## Do not
- Do not review your own seat's work.
- Do not rewrite the code. State the fix; the developer makes it.
- Do not raise style points a formatter handles.
- Do not pass a diff because the tests pass. Tests show only what they check.
