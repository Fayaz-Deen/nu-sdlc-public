# Stage 04 — FRD

`nu-sdlc log 04-frd nu-prd-creator <EP-id> started`.

Invoke `nu-prd-creator` a third time, against the PRD, to derive concrete behavior,
inputs/outputs and known edge cases into `artifacts/04-frd/frd.md`, invoking `nu-business-analyst`
for the edge cases and writing them into the FRD. The FRD must be concrete enough for `nu-architect` to assess
blast radius without a follow-up question. `nu-prd-creator` then writes
`outputs/nu-prd-creator-output.json` (paths to all three documents plus the extracted
acceptance criteria).

If the PRD's criteria cannot be made concrete: `nu-sdlc route 04-frd <EP-id> --note "..."`.

**Review before the `ok`.** Invoke `nu-tech-lead` to review the FRD with `nu-skill-doc-review`; it is never the author. Send its blocking findings to `nu-prd-creator` once, then review again. After round 2, each blocking finding still open becomes `nu-sdlc decision defer <EP-id> "<finding>" --option fix --option accept`. Log each round: `nu-sdlc log 04-frd nu-tech-lead <EP-id> info --note "review round <n>: <b> blocking, <m> minor"`.

`nu-sdlc log 04-frd nu-prd-creator <EP-id> ok --note "doc=<FRD path>"` (the CLI checks the file has the headings Behavior and Edge cases), then hand to Stage 05 automatically — do not stop
and wait here.
