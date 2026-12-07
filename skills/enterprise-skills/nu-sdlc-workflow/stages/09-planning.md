# Stage 09 — Planning

`nu-sdlc log 09-planning nu-architect <US-id> started`.

`nu-architect` plans the implementation approach. For a story with more than one `Depends-On` or more than one surface,
`nu-tech-lead` mentors the sequencing of subtasks first and logs its pass with
`nu-sdlc log 09-planning nu-tech-lead <US-id> ok`. The tier may be tightened here with
`nu-sdlc tier <US-id> <tier> --stage 09-planning --by nu-architect` (the Architect seat's call; the
CLI refuses to loosen).

When the tier is async-review or above, or the story touches auth, payments, PII or a shared contract, and no security review of the story or its epic is on record (no `Kind: security` review of either under `nu-sdlc/reviews/`), `nu-architect` invokes `nu-security-architect` for the story before the transition (AGENTS.md rule 3). `nu-security-architect` has no Bash: it writes its findings file with the Write tool, and `nu-architect` records the review, before the transition: `nu-sdlc review request <US-id> --kind security --by nu-architect`, then `nu-sdlc new review "<title>" --kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>` (the full path of the ticket's `artifacts/09-planning/threat-model.md`). The findings file holds a table `| Finding | Severity | Disposition |` (Severity critical, high, medium or low; Disposition `open`, `fixed <commit>`, `mitigated <test>` or `accepted <DC-id>`), or the line `No findings.`, and one `Checked:` line. The CLI sets the verdict: an open critical or high finding, or one accepted without a decision a human resolved, fails it and blocks Ready and Done. Ready is refused without that record. Also log its pass, as every agent's work is logged: `nu-sdlc log 09-planning nu-security-architect <US-id> ok`; in a repository whose `config.json` has no `security_review_kind`, that line is the record.

`nu-architect` also writes the story's `Blast-Radius`, the file paths or globs the story may change, the same list as `blast_radius` in the ticket's `outputs/nu-architect-output.json`: `nu-sdlc field <US-id> Blast-Radius "<path>, <glob>"`. `nu-sdlc plan` reads it: a story without it never runs at the same time as another. `Blast-Radius` changes only through `nu-sdlc field`; it lists source files and folders, and test files and release paths need no entry.

Then move the story: **`nu-sdlc transition <US-id> Ready`**. This fails if any AC lacks a `Verify:`
line — `nu-architect` adds the missing `Verify:` command and re-runs; a criterion whose wording must change goes back to `nu-prd-creator`, which you invoke; if an AC genuinely cannot be
given a command, set `Verify: manual` and note that only a human can `nu-sdlc verify mark` it.

On a transition that still fails: `nu-sdlc route 09-planning <US-id> --note "<error text>"`.
Otherwise `nu-sdlc log 09-planning nu-architect <US-id> ok` and proceed to Stage 07 if the UI
surface is flagged and Stage 07 has not run, else Stage 10.
