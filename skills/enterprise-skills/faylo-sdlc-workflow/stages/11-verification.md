# Stage 11 — Verification

`faylo log 11-verification faylo-qa-reviewer <US-id> started`.

`faylo-qa-reviewer` coordinates: `faylo-qa-automation-engineer` always; `faylo-appsec-engineer`
when the tier is async-review/hard-gate or the story touches auth/payments/PII;
`faylo-performance-engineer` for the budgets; `faylo-accessibility-engineer` if Stage 07 ran.
These do not depend on each other and start in one message. `faylo-pentest-engineer` runs only for
a hard-gate story with a new attack surface, after `faylo-appsec-engineer` has returned, with its
findings. Each specialist returns its findings in its reply; `faylo-qa-reviewer` writes them to
`outputs/faylo-qa-reviewer-output.json`. A finding that asks for a higher tier is applied with
`faylo tier <US-id> <tier> --stage 11-verification --by faylo-qa-reviewer` (never loosens).

Then the acceptance criteria decide: **`faylo verify run <US-id>`**. This is the only thing that
writes `Verified:`. A `manual` AC stays pending until a human runs `faylo verify mark`. If one is pending: `faylo log 11-verification faylo-qa-reviewer <US-id> deferred --note "manual AC<n> pending"`, skip the review and the transition, and go back to `faylo next`. `faylo next` holds the story until a human has marked the criterion, then hands it out again at Stage 11.

On FAIL: `faylo route 11-verification <US-id> --note "AC<n>: <tail of output>"`. `retry` → hand
back to `faylo-developer` (Stage 10) for the failing ACs only, then re-run `verify run`;
`exhausted` → Blocked, back to `faylo next`.

On PASS: the independent review — a seat other than the author:
`faylo new review "<title>" --story <US-id> --author Engineering --reviewer QA --verdict pass`
(`--verdict fail` routes exactly like a verify FAIL). Then **`faylo transition <US-id> Verified`**,
`faylo log 11-verification faylo-qa-reviewer <US-id> ok`, proceed to Stage 12.
