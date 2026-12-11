# Stage 02 — BRD

**The epic is the engagement's anchor.** Stage 01 created it or reused it; use that `EP-id`
(`nu-sdlc status`: a Draft epic with no stories whose title matches the request). Every engagement-level stage logs against it, so `nu-sdlc history --artifact-id <EP-id>` is
the engagement's timeline and its resume point.

**Stage 02 does not start until the interview is done.** Run `nu-sdlc interview status <EP-id>`.
It must print `closed`. On `open`: go back to Stage 01; never draft the BRD on an open interview.
On `exempt` the epic is a hotfix or quick epic: stop. It never enters Stages 02 to 06 and the CLI
refuses to start them.

`nu-sdlc log 02-brd nu-prd-creator <EP-id> started`.

`engagement_name` is the answer to the interview's first question (`nu-sdlc interview show <EP-id>`).
It must be kebab-case, max 50 chars, pattern `^[a-z0-9]+(-[a-z0-9]+)*$`
(`agents/_contracts/WORKSPACE-CONVENTION.md`); put the human's answer into that form and nothing
more. Record it in the BRD header and in `--note`.

If `nu-sdlc/baseline.json` exists, this is a delta: read `artifacts/00-adopt/as-is-product.md` and `as-is-requirements.md` first and state what changes against them. Invoke `nu-prd-creator` with the one-line request, the relevant `business-context/` file(s), and
the interview answers (the output of `nu-sdlc interview show <EP-id>`). Draft the BRD (`artifacts/02-brd/brd.md`)
automatically — do not wait on a human to write it. A business rule that is missing from
`business-context/` is an open question in the BRD and a `nu-sdlc decision defer <EP-id> ...`, never
an invention (AGENTS.md rule 4).

If the BRD cannot be drafted (no `business-context/` file applies, or the request contradicts one): `nu-sdlc route 02-brd <EP-id> --note "..."`.

**Review before the `ok`.** Invoke `nu-business-analyst` to review the BRD with `nu-skill-doc-review`; it is never the author. Send its blocking findings to `nu-prd-creator` once, then review again. After round 2, each blocking finding still open becomes `nu-sdlc decision defer <EP-id> "<finding>" --option fix --option accept`. Log each round: `nu-sdlc log 02-brd nu-business-analyst <EP-id> info --note "review round <n>: <b> blocking, <m> minor"`.

`nu-sdlc log 02-brd nu-prd-creator <EP-id> ok --note "engagement_name=<name> doc=<BRD path>"`.
The CLI checks that the file exists and has the headings Problem, stakeholders, Success metric
and Business rules (registry contract of 02-brd; the BRD template has them), then straight to
Stage 03.
