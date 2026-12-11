# Stage 03 — PRD

`nu-sdlc log 03-prd nu-prd-creator <EP-id> started`.

Invoke `nu-prd-creator` again, against the BRD from Stage 02, to derive the user stories and
EARS acceptance criteria (the five patterns in `nu-skill-ears`) into `artifacts/03-prd/prd.md`. Every acceptance
criterion must be phrased so that Stage 06 can attach a `--verify "shell <cmd>"` to it; one that
cannot be is marked `manual` there and will need a human's `nu-sdlc verify mark`.

If the BRD is too thin to derive a criterion from: `nu-sdlc route 03-prd <EP-id> --note "..."`.

**Review before the `ok`.** Invoke `nu-business-analyst` to review the PRD with `nu-skill-doc-review`; it is never the author. Send its blocking findings to `nu-prd-creator` once, then review again. After round 2, each blocking finding still open becomes `nu-sdlc decision defer <EP-id> "<finding>" --option fix --option accept`. Log each round: `nu-sdlc log 03-prd nu-business-analyst <EP-id> info --note "review round <n>: <b> blocking, <m> minor"`.

`nu-sdlc log 03-prd nu-prd-creator <EP-id> ok --note "doc=<PRD path>"` (the CLI checks the file has the headings Acceptance criteria and Out of scope), then straight to Stage 04. No manual handoff.
