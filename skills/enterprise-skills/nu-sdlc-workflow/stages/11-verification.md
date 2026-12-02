# Stage 11 — Verification

`nu-sdlc log 11-verification nu-qa-reviewer <US-id> started`.

`nu-qa-reviewer` coordinates: `nu-qa-automation-engineer` always; `nu-appsec-engineer`
when the tier is async-review/hard-gate or the story touches auth/payments/PII;
`nu-performance-engineer` for the budgets; `nu-accessibility-engineer` if Stage 07 ran.
These do not depend on each other and start in one message. `nu-pentest-engineer` runs only for
a hard-gate story with a new attack surface, after `nu-appsec-engineer` has returned, with its
findings. Each specialist returns its findings in its reply; `nu-qa-reviewer` writes them to
`outputs/nu-qa-reviewer-output.json`. A finding that asks for a higher tier is applied with
`nu-sdlc tier <US-id> <tier> --stage 11-verification --by nu-qa-reviewer` (never loosens).

Then the acceptance criteria decide: **`nu-sdlc verify run <US-id>`**. This is the only thing that
writes `Verified:`. A `manual` AC stays pending until a human runs `nu-sdlc verify mark`. If one is pending: `nu-sdlc log 11-verification nu-qa-reviewer <US-id> deferred --note "manual AC<n> pending"`, skip the review and the transition, and go back to `nu-sdlc next`. `nu-sdlc next` holds the story until a human has marked the criterion, then hands it out again at Stage 11.

On FAIL: `nu-sdlc route 11-verification <US-id> --note "AC<n>: <tail of output>"`. `retry` → hand
back to `nu-developer` (Stage 10) for the failing ACs only, then re-run `verify run`;
`exhausted` → Blocked, back to `nu-sdlc next`.

On PASS: the independent review — a seat other than the author:
`nu-sdlc new review "<title>" --story <US-id> --author Engineering --reviewer QA --verdict pass`
(`--verdict fail` routes exactly like a verify FAIL). Then **`nu-sdlc transition <US-id> Verified`**,
`nu-sdlc log 11-verification nu-qa-reviewer <US-id> ok`, proceed to Stage 12.
