# Hotfix — a production problem, fixed on the short path

`/nu-sdlc hotfix "<problem>"` skips Stages 02 to 04. It does not skip the tier, the review, the
verify floor, the release gate or the sign-off.

`nu-sdlc new epic "<problem>" --field Origin=hotfix` and use the id it prints as `<EP-id>`. The
command writes the epic's `Origin: hotfix` field; never write it by hand, and never use this
field for work that is not a production problem a human reported with this command.
`nu-sdlc log hotfix nu-incident-commander <EP-id> started`.

**Triage.** Invoke `nu-incident-commander` with the problem. It reads the code, the runbooks and
`business-context/` and returns what is broken, who is affected, the smallest fix, and **at most 4
questions** that only a human can answer, each with options and the interview area it belongs to
(`users`, `scope`, `data`, `security`, `quality`, `success`, `constraints`, `out-of-scope`). Ask
the human those questions in one message and record each answer:

`nu-sdlc interview record <EP-id> --area <area> --q "<question>" --a "<answer>"`

This replaces the Stage 01 interview. `nu-sdlc interview close` is not required for an epic with
`Origin: hotfix`. A question the human does not answer is deferred with
`nu-sdlc decision defer <EP-id> "<question>" --option ... --option ...`; the fix goes on with what
does not depend on it.

**One story.** Open the fix under the epic, from the incident commander's reply:

```
nu-sdlc new story "<the fix>" --epic <EP-id> --tier async-review \
    --body "<what is broken, who is affected, the smallest fix>" \
    --ac "When <trigger>, the <system> shall <response>" --verify "shell <command that fails today>"
```

Each `--verify` is a command that fails while the fault is there and passes when it is fixed;
`manual` only when no command can decide it. The story holds the fix and nothing else.

**Tier.** Invoke `nu-architect` with the story and the triage answers. A hotfix is never
`autonomous`: the story starts at `async-review`, and the architect tightens it when the blast
radius asks for it: `nu-sdlc tier <US-id> hard-gate --stage hotfix --by nu-architect`. The
architect invokes `nu-security-architect` as at Stage 09 when the fix touches auth, payments, PII
or a shared contract. Then `nu-sdlc transition <US-id> Ready`.

If a command above is refused, or the incident commander cannot name a fix:
`nu-sdlc route hotfix <EP-id> --note "<what failed>"` and do what it says.

`nu-sdlc log hotfix nu-incident-commander <EP-id> ok --note "<US-id> <tier>"`.

**Build, verify, release.** Run Stage 10, then 11, then 12 for `<US-id>`: read
`stages/10-implementation.md`, `stages/11-verification.md` and `stages/12-release.md` and follow
each exactly. Nothing in them is relaxed for a hotfix. A hard-gate hotfix waits for a human to run
`nu-sdlc signoff`; with `integration: pr` a human runs `nu-sdlc pr open` and merges.

**Root cause.** When Stage 12 ends for the story (Done, or held for a pull request or a sign-off),
invoke `nu-incident-commander` again with the shipped diff. It returns the follow-up for the root
cause; open it under the same epic, with the hotfix story's tier:

```
nu-sdlc new story "Root cause: <problem>" --epic <EP-id> --tier <tier of the hotfix story> \
    --ac "..." --verify "shell <command>"
```

`nu-sdlc log hotfix nu-incident-commander <EP-id> info --note "follow-up <US-id>"`. Do not work
the follow-up here: `/nu-sdlc run` picks it up at Stage 08 like any other story. Then stop.
