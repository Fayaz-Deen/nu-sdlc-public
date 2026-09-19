# Stage 11 — Verification

`faylo-qa-reviewer` coordinates: `faylo-qa-automation-engineer` always runs the automated suite; `faylo-appsec-engineer` runs when tier is async-review/hard-gate or the ticket touches auth/payments/PII; `faylo-pentest-engineer` runs only for hard-gate tickets on a genuinely new attack surface; `faylo-performance-engineer` checks latency/payload budgets; `faylo-accessibility-engineer` spot-checks the implementation if Stage 07 ran. Any specialist finding an uncovered case or shared-contract impact can raise (never lower) the ticket's tier before Stage 12.
