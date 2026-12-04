# Stage 11 — Verification

`nu-sdlc log 11-verification nu-qa-reviewer <US-id> started`.

First the floor, before any specialist: **`nu-sdlc verify floor <US-id>`**. On the story's current
commit it runs the test, lint, format and typecheck commands of the repo profile
(`nu-sdlc profile show`), scans the files the story changed for secrets, and runs the test guard.
It refuses a working tree with uncommitted changes, and a checkout that is not on the story's
branch: run `nu-sdlc branch start <US-id>` and try again.

- **FAIL** (a command failed, a secret was found, or the story has no usable start commit):
  `nu-sdlc route 11-verification <US-id> --note "floor: <reasons>"`.
  `retry` → hand back to `nu-developer` (Stage 10) for the failing checks only, then run the floor
  again; `reassess` → start the route's `agent` (`nu-code-reviewer`) to diagnose (it reads, changes
  nothing, records no review and reports the cause), then hand back to the route's `then`
  (`nu-developer`) with those findings; a reassess is not an extra attempt; `exhausted` → Blocked,
  back to `nu-sdlc next`. No specialist runs on a failing floor.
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

Then the acceptance criteria decide: **`nu-sdlc verify run <US-id>`**. This is the only thing that
writes `Verified:`. A `manual` AC stays pending until a human runs `nu-sdlc verify mark`. If one is pending: `nu-sdlc log 11-verification nu-qa-reviewer <US-id> deferred --note "manual AC<n> pending"`, skip the review and the transition, and go back to `nu-sdlc next`. `nu-sdlc next` holds the story until a human has marked the criterion, then hands it out again at Stage 11.

On FAIL: `nu-sdlc route 11-verification <US-id> --note "AC<n>: <tail of output>"`. `retry` → hand
back to `nu-developer` (Stage 10) for the failing ACs only, then re-run `verify run`;
`reassess` → `nu-code-reviewer` diagnoses first, as for the floor, then `nu-developer` gets its
findings; `exhausted` → Blocked, back to `nu-sdlc next`.

On PASS: the independent review — a seat other than the author. `nu-qa-reviewer` invokes
`nu-code-reviewer` and names the test files this stage added or changed (`stage11_test_files`), so
they are not held against the blast radius. It reads the diff and records exactly one review:
`nu-sdlc new review "<title>" --story <US-id> --author Engineering --reviewer QA --verdict pass`
(`--verdict fail` routes exactly like a verify FAIL). `--author` and `--reviewer` name a seat or an
agent of a seat; the CLI judges independence by seat. After a `fail` review the fix needs a new
`pass` review: Done needs an independent review with `Verdict: pass`, and the latest independent
review must not be a fail. A sign-off review does not count as the independent review. If a commit was made after the floor ran, run
`nu-sdlc verify floor <US-id>` again. Then **`nu-sdlc transition <US-id> Verified`**,
`nu-sdlc log 11-verification nu-qa-reviewer <US-id> ok`, proceed to Stage 12.
