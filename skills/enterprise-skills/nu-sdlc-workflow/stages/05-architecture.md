# Stage 05 — Architecture

`nu-sdlc log 05-architecture nu-architect <EP-id> started`.

Invoke `nu-architect` against the FRD, `architecture-principles/*.md` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`), and — for an adopted codebase — `artifacts/00-adopt/as-is-architecture.md`, whose blast-radius map is the starting point. It assigns the
engagement's autonomy tier — `autonomous`, `async-review` or `hard-gate` — and flags the blast
radius, into `outputs/nu-architect-output.json`. If the provisional read is
async-review/hard-gate, or the FRD touches auth, payments, PII or a shared contract,
`nu-architect` invokes `nu-security-architect` for a threat-model pass
(`artifacts/05-architecture/threat-model.md`) before finalizing — AGENTS.md rule 3. When the work involves personal data it also invokes `nu-compliance-reviewer`, in one message with `nu-security-architect` when both apply (neither needs the other's result), and applies the tier it asks for. Shared contracts, auth, payments, PII, schema changes and public client commerce logic are never `autonomous`.

When `nu-architect` returns and it invoked `nu-security-architect`, record that review.
`nu-security-architect` has no Bash: it writes its findings file with the Write tool, and the main
session records the review: `nu-sdlc review request <EP-id> --kind security --by nu-architect`, then
`nu-sdlc new review "<title>" --kind security --epic <EP-id> --reviewer nu-security-architect --findings-file <path>`
(the full path of `artifacts/05-architecture/threat-model.md` in the engagement folder under
`$NU_SDLC_WORKSPACE_ROOT`; a path outside the repository and the workspace root, with `..` or a
symlink, is refused). The findings file holds a table
`| Finding | Severity | Disposition |` (Severity critical, high, medium or low; Disposition `open`,
`fixed <commit>`, `mitigated <test>` or `accepted <DC-id>`), or the line `No findings.`, and one
`Checked:` line. The CLI sets the verdict: an open critical or high finding, or one accepted without
a decision a human resolved, fails it and blocks Ready and Done. This is the record AGENTS.md rule 3
asks for; it covers every story of the epic, and Ready is refused without it. Also log its pass, as every agent's work is
logged: `nu-sdlc log 05-architecture nu-security-architect <EP-id> ok`; in a repository whose
`config.json` has no `security_review_kind`, that line is the record.

The tier from this stage is what Stage 06 passes as `--tier` on every `nu-sdlc new story`. It can
only tighten downstream, never loosen (`nu-sdlc tier-gate`).

If the FRD is not concrete enough to size: `nu-sdlc route 05-architecture <EP-id> --note "..."`
(`retry` → `nu-architect` sizes it again, with `nu-tech-lead` helping to decompose; `exhausted` → deferred to a human).
Otherwise `nu-sdlc log 05-architecture nu-architect <EP-id> ok --note "tier=<tier>"`, then Stage
06 automatically.
