# Hotfix — a production problem, fixed on the short path

`/nu-sdlc hotfix "<problem>"` skips Stages 02 to 09 for the fix story: the triage below replaces
the Stage 01 interview, and the tier step below makes the story Ready, so `nu-sdlc next` hands it
out at Stage 10. No design stage runs for it. The root-cause story opened at the end is a normal
story: `nu-sdlc next` hands it out at Stage 08. A hotfix does not skip the tier, the security
review, the code review, the verify floor, the release gate or the sign-off.

`nu-sdlc new epic "<problem>" --field Origin=hotfix` and use the id it prints as `<EP-id>`. The
command writes the epic's `Origin: hotfix` field; never write it by hand, and never use this
field for work that is not a production problem a human reported with this command.
`nu-sdlc log hotfix nu-incident-commander <EP-id> started`.

**Triage.** Invoke `nu-incident-commander` with the problem. It reads the code, the runbooks and
`business-context/` and returns what is broken, who is affected, the smallest fix, and **at most 4
questions** that only a human can answer, each with options and the interview area it belongs to
(`users`, `scope`, `data`, `security`, `quality`, `success`, `constraints`, `out-of-scope`). Ask
the human those questions, one question per message, and record each answer:

`nu-sdlc interview record <EP-id> --area <area> --q "<question>" --a "<answer>"`

This replaces the Stage 01 interview. `nu-sdlc interview close` is not required for an epic with
`Origin: hotfix`. A question the human does not answer is deferred: on the story when it is about
the fix story alone, `nu-sdlc decision defer <US-id> "<question>" --option ... --option ...`; on the
epic when it is about the whole problem or no story exists yet, `nu-sdlc decision defer <EP-id> ...`.
An open decision on the epic holds every story of the epic. The fix goes on with what does not
depend on it.

**One story.** Open the fix under the epic, from the incident commander's reply:

```
nu-sdlc new story "<the fix>" --epic <EP-id> --tier async-review \
    --body "<what is broken, who is affected, the smallest fix>" \
    --ac "When <trigger>, the <system> shall <response>" --verify "shell <command that fails today>"
```

Each `--verify` is a command that fails while the fault is there and passes when it is fixed;
`manual` only when no command can decide it. The story holds the fix and nothing else.

**Tier.** Invoke `nu-architect` with the story and the triage answers, and say that this is the
hotfix workflow. It writes the ticket's `outputs/nu-architect-output.json` (tier, `blast_radius`,
rationale, `ui_surface`, `surface`, `personal_data`), as at Stage 08. A hotfix is never
`autonomous`: the story starts at `async-review`, and the architect tightens it when the blast
radius asks for it: `nu-sdlc tier <US-id> hard-gate --stage hotfix --by nu-architect`. It writes the
story's `Blast-Radius`, the same file paths or globs as `blast_radius`:
`nu-sdlc field <US-id> Blast-Radius "<path>, <glob>"`. `Blast-Radius` changes only through
`nu-sdlc field`; it lists source files and folders, and test files and release paths need no entry.
A hotfix story is never below async-review,
so AGENTS.md rule 3 always applies: the architect invokes `nu-security-architect` for the story,
as a short pass on the fix only. For a fix that touches personal data it also invokes
`nu-compliance-reviewer` with the story and applies a `tier_tighten_to` it returns. When both run,
it starts them in one message: neither needs the other's result.

When the architect returns, record the security review. `nu-security-architect` has no Bash: it
writes its findings file with the Write tool, and the main session records the review:
`nu-sdlc review request <US-id> --kind security --by nu-architect`, then
`nu-sdlc new review "<title>" --kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>`
(the full path of the ticket's `artifacts/hotfix/threat-model.md`). The findings file holds a
table `| Finding | Severity | Disposition |` (Severity critical, high, medium or low; Disposition
`open`, `fixed <commit>`, `mitigated <test>` or `accepted <DC-id>`), or the line `No findings.`, and
one `Checked:` line, and no `#` heading (the CLI refuses a heading). The CLI sets the verdict: an open critical or high finding, or one accepted
without a decision a human resolved, fails it and blocks Ready and Done. Then
`nu-sdlc transition <US-id> Ready`. Ready is refused without that record. Also log its pass, as every agent's work is logged:
`nu-sdlc log hotfix nu-security-architect <US-id> ok`; in a repository whose `config.json` has no
`security_review_kind`, that line is the record.

If a command above is refused, or the incident commander cannot name a fix:
`nu-sdlc route hotfix <EP-id> --note "<what failed>"` and do what it says.

`nu-sdlc log hotfix nu-incident-commander <EP-id> ok --note "<US-id> <tier>"`.

**Build, verify, release.** Run Stage 10, then 11, then 12 for `<US-id>`: read
`stages/10-implementation.md`, `stages/11-verification.md` and `stages/12-release.md` and follow
each exactly, with these three notes for what the skipped stages did not write:

- The story's criteria and `nu-sdlc interview show <EP-id>` stand in for
  `outputs/nu-prd-creator-output.json`, the BRD and the FRD. Say so when you invoke an agent that
  names one of them as an input.
- No documentation stub exists from Stage 06. At Stage 12 `nu-technical-writer` writes the page
  from the story and the shipped diff.
- No design stage runs for a hotfix. When the ticket's `ui_surface` is true, invoke
  `nu-accessibility-engineer` at Stage 11 on the built UI all the same.

Nothing else is relaxed for a hotfix. A hard-gate hotfix waits for a human to run
`nu-sdlc signoff`; with `integration: pr` a human runs `nu-sdlc pr open` and merges.

Stage 10's optional savvy-flow workers (`stages/10-implementation.md`) apply here with the same
rules: only `nu-developer` starts one, for implementation sub-tasks only; it reviews the diff, the
commit stays with the Stage 10 seats, and no one may delegate a review verdict to a savvy worker.

**Root cause.** When Stage 12 ends for the story (Done, or held for a pull request or a sign-off),
invoke `nu-incident-commander` again with the shipped diff. It returns the follow-up for the root
cause; open it under the same epic, with the hotfix story's tier:

```
nu-sdlc new story "Root cause: <problem>" --epic <EP-id> --tier <tier of the hotfix story> \
    --ac "..." --verify "shell <command>"
```

`nu-sdlc log hotfix nu-incident-commander <EP-id> info --note "follow-up <US-id>"`. Do not work
the follow-up here: `/nu-sdlc run` picks it up at Stage 08 like any other story. Then stop.
