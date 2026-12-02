# Stage 04 — FRD

`faylo log 04-frd faylo-prd-creator <EP-id> started`.

Invoke `faylo-prd-creator` a third time, against the PRD, to derive concrete behavior,
inputs/outputs and known edge cases into `artifacts/04-frd/frd.md`, invoking `faylo-business-analyst`
for the edge cases and writing them into the FRD. The FRD must be concrete enough for `faylo-architect` to assess
blast radius without a follow-up question. `faylo-prd-creator` then writes
`outputs/faylo-prd-creator-output.json` (paths to all three documents plus the extracted
acceptance criteria).

If the PRD's criteria cannot be made concrete: `faylo route 04-frd <EP-id> --note "..."`.

`faylo log 04-frd faylo-prd-creator <EP-id> ok`, then hand to Stage 05 automatically — do not stop
and wait here.
