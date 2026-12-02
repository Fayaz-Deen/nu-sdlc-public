# Stage 09 — Planning

`faylo log 09-planning faylo-architect <US-id> started`.

`faylo-architect` plans the implementation approach. For a story with more than one `Depends-On` or more than one surface,
`faylo-tech-lead` mentors the sequencing of subtasks first and logs its pass with
`faylo log 09-planning faylo-tech-lead <US-id> ok`. The tier may be tightened here with
`faylo tier <US-id> <tier> --stage 09-planning --by faylo-architect` (the Architect seat's call; the
CLI refuses to loosen).

When the tier is async-review or above, or the story touches auth, payments, PII or a shared contract, and no threat model covers it, `faylo-architect` invokes `faylo-security-architect` before the transition (AGENTS.md rule 3).

Then move the story: **`faylo transition <US-id> Ready`**. This fails if any AC lacks a `Verify:`
line — `faylo-architect` adds the missing `Verify:` command and re-runs; a criterion whose wording must change goes back to `faylo-prd-creator`, which you invoke; if an AC genuinely cannot be
given a command, set `Verify: manual` and note that only a human can `faylo verify mark` it.

On a transition that still fails: `faylo route 09-planning <US-id> --note "<error text>"`.
Otherwise `faylo log 09-planning faylo-architect <US-id> ok` and proceed to Stage 07 if the UI
surface is flagged and Stage 07 has not run, else Stage 10.
