# Stage 11 — Verification

`nu-sdlc log 11-verification nu-qa-reviewer <US-id> started`.

First the floor, before any specialist: **`nu-sdlc verify floor <US-id>`**. On the story's current
commit it runs the test, lint, format and typecheck commands of the repo profile
(`nu-sdlc profile show`), scans the files the story changed for secrets, and runs the test guard.
`nu-sdlc verify run` and `nu-sdlc verify floor` check a commit: they refuse a working tree with
uncommitted changes. The floor also refuses a checkout that is not on the story's branch: run
`nu-sdlc branch start <US-id>` and try again.

- **FAIL** (a command failed, a secret was found, or the story has no usable start commit):
  `nu-sdlc route 11-verification <US-id> --note "floor: <reasons>"`.
  `retry` → hand back to `nu-developer` (Stage 10) for the failing checks only, then run the floor
  again; `reassess` → start the route's `agent` (`nu-code-reviewer`) to diagnose (it reads, changes
  nothing, records no review and reports the cause), then hand back to the route's `then`
  (`nu-developer`) with those findings; a reassess is not an extra attempt; `exhausted` → Blocked,
  back to `nu-sdlc next`. No specialist runs on a failing floor. A route does not end Stage 11: the hand-back to `nu-developer` and the check run again belong to this Stage 11 run, and they repeat until the check passes or `nu-sdlc route` answers `exhausted`.
- **FAIL with the reason `no test command`** is not the story's fault and is not routed. Only a
  human sets it (`nu-sdlc profile set commands.test <command>`, or `null` to switch the check off).
  `nu-sdlc decision defer <US-id> "Which test command does this repo use?" --option "set a command" --option "switch the check off"`,
  then go back to `nu-sdlc next`.
- **FAIL with the reason `not quick`** is not routed: the floor has already deferred one decision on
  the story; go back to `nu-sdlc next`, which holds the story for the human.
- **FAIL with the reason `overlap with <US-id>`** is not routed: a story whose branch started first
  changes the same paths. `nu-sdlc log 11-verification nu-qa-reviewer <US-id> deferred --note
  "<reason>"` and go back to `nu-sdlc next`, which holds this story until the other is merged.
  **FAIL with the reason `rebase on <base>`** (the other story is merged now):
  `nu-sdlc route 10-implementation <US-id> --note "<reason>"`; the developer rebases the branch on
  the base branch, and Stage 11 runs again.
- **A test guard finding** (a deleted test file, a skip marker added in a test file, a changed
  file under `.github/workflows/`, a changed `Makefile` or changed `scripts` in `package.json` when a
  check command runs them) does not fail the floor. The command has already raised the
  story to hard-gate, so a human signs off before release. Go on.
- A check printed as `not configured` is not a pass. Name it in `outputs/nu-qa-reviewer-output.json`.

The floor's FAIL reasons that are not routed: `no test command` (a human sets it), `not quick` and
`overlap with <US-id>` (back to `nu-sdlc next`); `rebase on <base>` goes to
`nu-sdlc route 10-implementation <US-id>`.

Then `nu-qa-reviewer` coordinates: `nu-qa-automation-engineer` always; `nu-appsec-engineer`
when the tier is async-review/hard-gate or the story touches auth/payments/PII;
`nu-performance-engineer` for the budgets; `nu-accessibility-engineer` if Stage 07 ran or the
ticket's `ui_surface` is true;
`nu-api-contract-engineer` when the story touches a shared contract; `nu-compliance-reviewer` when
it involves personal data. A specialist that tests a running build gets its address from
`nu-environment-engineer`, which runs first.
These do not depend on each other and start in one message. `nu-pentest-engineer` runs only for
a hard-gate story with a new attack surface, after `nu-appsec-engineer` has returned, with its
findings. Each specialist returns its findings in its reply; `nu-qa-reviewer` writes them to
`outputs/nu-qa-reviewer-output.json`. A finding that asks for a higher tier is applied with
`nu-sdlc tier <US-id> <tier> --stage 11-verification --by nu-qa-reviewer` (never loosens).

When the ticket has `artifacts/09-planning/test-plan.md`, `nu-qa-reviewer` checks it row by row (`nu-skill-test-plan`): the named test exists, covers the obligation and passes. A row that is `missing` or `fails` is a finding, routed like any other.

Then the acceptance criteria decide: **`nu-sdlc verify run <US-id>`**. This is the only thing that
writes `Verified:`. Fix the code, not the check: once `nu-sdlc verify run` has run, changing or
removing a criterion's `Verify:` line opens a decision only a human answers, and the story waits for
it; adding a criterion does not. A `manual` AC stays pending until a human runs `nu-sdlc verify mark`. If one is pending: `nu-sdlc log 11-verification nu-qa-reviewer <US-id> deferred --note "manual AC<n> pending"`, skip the review and the transition, and go back to `nu-sdlc next`. `nu-sdlc next` holds the story until a human has marked the criterion, then hands it out again at Stage 11.

On FAIL: `nu-sdlc route 11-verification <US-id> --note "AC<n>: <tail of output>"`. `retry` → hand
back to `nu-developer` (Stage 10) for the failing ACs only, then re-run `verify run`;
`reassess` → `nu-code-reviewer` diagnoses first, as for the floor, then `nu-developer` gets its
findings; `exhausted` → Blocked, back to `nu-sdlc next`. As for the floor, the fix and `verify run` repeat in this Stage 11 run until it passes or the route is exhausted. Stage 11 gives 3 fix rounds; before the
last one the route answers `reassess`: `nu-code-reviewer` diagnoses, then `nu-developer` fixes.

On PASS: the independent review, by a seat other than the author's. No reviewer delegates its
verdict to a savvy-flow worker.
`nu-qa-reviewer` asks for the code review and `nu-code-reviewer` records it.
`nu-sdlc review request` comes before every `nu-sdlc new review`. `nu-qa-reviewer` asks for it:
`nu-sdlc review request <US-id> --kind code --by nu-qa-reviewer` (the CLI records the story's tip
and the paths it changed). Then it invokes `nu-code-reviewer` and names the test files this stage
added or changed (`stage11_test_files`), so they are not held against the blast radius. It reads the
diff and records exactly one review:
`nu-sdlc new review "<title>" --story <US-id> --reviewer nu-code-reviewer --body "<findings>"`.
The findings are a table, one row per finding: `| Finding | Severity | Disposition |`, Severity
`critical`, `high`, `medium` or `low`, Disposition `open`, `fixed <commit>` or `accepted <DC-id>`.
With nothing found the body says `No findings.` instead. Either way one `Checked: <paths>` line
names the files it read, among them every file the story changed (release paths aside). The author's seat comes
from the ledger (the agents that logged Stage 10 work on the story); a reviewer in any of those
seats is refused. It starts `nu-code-reviewer` with the Agent tool and puts the story id in the
prompt: the Agent tool hook records that run, and a review with no run of its reviewer after the
request is refused (config `reviewer_runs`). The CLI sets the verdict: any `open` row makes it `fail` (`--verdict fail` may
only make it stricter), and a `fail` review routes exactly like a verify FAIL. A story that is
already Verified (a new review asked for at Stage 12) goes back first:
`nu-sdlc transition <US-id> "In Progress"`, because the gate refuses a Verified story with an open
finding, and with it a commit of the fix.

The fix loop: QA writes findings as rows of the review's findings table; `nu-developer` fixes only
the open rows and names the commit of each fix; QA checks each row again in the next review. That
review lists every row the failing review left open, at its severity or higher, each with
`fixed <commit>` (one of the story's own commits that changes code and is a new change),
`accepted <DC-id>` or still `open`; a row it leaves out stays open. A rebased or reworded copy of
the reviewed work is not a fix. To accept a finding instead of fixing it, a human decides:
`nu-sdlc decision defer <US-id> "<the finding's text>" --option "accept the risk" --option "fix it"`;
only a human's answer `accept the risk` lets a row say `accepted <DC-id>`. After a `fail` review the fix needs a new `pass`
review. Verified and Done are refused while the latest code
review has an open finding, and `nu-sdlc status` shows the count of open findings per story. A
commit after the review makes it stale for Done; Stage 12 then asks for a new review. A sign-off
review does not count as the independent review.

A hard-gate story, or one whose floor logged `sensitive paths: ...`, needs for Done a story-level
security review whose `Scope-Paths` hold those paths (in a repository whose `config.json` has
`security_review_kind: "review"`). `nu-qa-reviewer` returns `needs a security review`; the main session invokes `nu-security-architect`, which writes the findings file, then invokes `nu-qa-reviewer` again for step 8 only, and `nu-qa-reviewer` records the review; steps 2 to 7 are not run again. `nu-security-architect` has no Bash: it writes its findings
file with the Write tool, and `nu-qa-reviewer` records the review:
`nu-sdlc review request <US-id> --kind security --by nu-qa-reviewer`, then
`nu-sdlc new review "<title>" --kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>`.

If a commit was made after the floor ran, run
`nu-sdlc verify floor <US-id>` again. Then **`nu-sdlc transition <US-id> Verified`**,
`nu-sdlc log 11-verification nu-qa-reviewer <US-id> ok`, proceed to Stage 12.
