# Acceptance verification strategy

## The contract

A story's acceptance criteria and their `Verify:` lines are the acceptance contract. `verify run` records which
lines passed on which commit. A Verify line changed, a criterion reworded or a criterion removed after a run opens a
decision only a human answers (`test_a_check_changed_after_a_run_goes_to_a_human`). Rewording with the same
Verify line was missed before this pass. A new criterion, a reorder or a renumbering is no change.

## What the floor checks on the exact commit (`nu-sdlc verify floor`)

| Check | Result when it trips |
|---|---|
| Profile commands: test, lint, format, typecheck, sast, deps | Fail on a failed command; absent = "not configured"; null = "off (human)" |
| Required security commands for the tier (`security_checks`, sast and deps from async-review) | Fail when absent |
| Test command fails then passes | `flaky`; tier raised to async-review |
| Secret patterns in changed files | Fail |
| Test file deleted (not moved), skip marker added, CI workflow changed, check-command source changed | Tier to hard-gate |
| Fewer assertions or test cases in a changed test file | Tier to hard-gate |
| A shell Verify line already passes on the start commit (clean worktree) | Tier to hard-gate |
| Paths outside Blast-Radius, late overlap | Logged; overlap fails; release refuses undeclared paths |

A guard finding raises the tier instead of failing, so a human looks at it. Tiers never go down.

## Evidence

Each floor writes an evidence record: story, commit, base, commands, changed paths, result, isolation, and a
sha256. `release` refuses evidence from another commit or with changed commands (`evidence.stale_reasons`). Only
the CLI writes floor results; `log` refuses the reserved agent name.

## Completion

Done needs: merged change on the branch, floor ok on the tip, verify run, independent code review from another seat,
security review where required, sign-off for hard-gate. `gate` re-judges Done against today's rules.

## Not built

Mutation testing, property-based tests, contract tests as a profile key, and reviewer identity from a recorded run.
The fail-first check is the main defence against tests that always pass.
