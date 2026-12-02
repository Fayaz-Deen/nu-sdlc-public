# Stage 01 — Clarify (optional, tier-gated)

Do not run this stage by default. Only invoke `faylo-business-analyst` when the one-line request is
ambiguous (no clear user, no clear success metric) or when a fast provisional read of the request
looks like it will land at async-review or hard-gate tier. On a clear, small request, skip straight
to Stage 02 — asking questions nobody needs answered is a violation of this pipeline's "never stalls
by default" principle, not a sign of thoroughness.

When triggered: if no Draft epic matches the request (`faylo status`), run
`faylo new epic "<one-line request>"` and use the id it prints as `<EP-id>`.
`faylo log 01-clarify faylo-business-analyst <EP-id> started`. Invoke `faylo-business-analyst`
with the request and your provisional read of the tier. It answers the scoping questions from
`business-context/` and the code into `artifacts/01-clarify/answers.md`, and lists what only a
human can answer under `## For a human`. For each of those you run
`faylo decision defer <EP-id> "<question>" --option ... --option ...`; the stage goes on with the
other answers, it does not wait. `faylo log 01-clarify faylo-business-analyst <EP-id> ok`, then
Stage 02.
