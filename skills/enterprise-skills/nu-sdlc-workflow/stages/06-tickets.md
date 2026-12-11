# Stage 06 — Tickets

`nu-sdlc log 06-tickets nu-prd-creator <EP-id> started`.

Invoke `nu-prd-creator` to produce the ticket breakdown and the requirement-to-story traceability
mapping (`artifacts/06-tickets/requirement-to-story-mapping.v1.json`). After the breakdown it invokes `nu-tech-lead` (order and size check, and the review of the breakdown with `nu-skill-doc-review`: blocking findings go back to `nu-prd-creator` once, at most two rounds, as at Stages 02 to 04), `nu-technical-writer` (a documentation stub per story, filled in at Stage 12), `nu-product-manager` (the build order) and `nu-estimator` (story points, with the sizing mode in the invocation: `strict` when the epic is a client engagement, `relaxed` otherwise) in one message. Open the stories in the product manager's order, with the estimator's size as `--field Points=<n>`; a story the estimator returns as over 13 points is split first.

Then open the work under the engagement's epic (created at Stage 01 or 02) — ids come only from the CLI:

```
nu-sdlc new story "<title>" --epic <EP-id> --tier <tier from Stage 05> \
    --body "**As a** <role>
**I want** <capability>
**So that** <benefit>" \
    --ac "When <trigger>, the <system> shall <response>" --verify "shell <command>" \
    [--ac ... --verify ...] [--field Depends-On=<US-id>,<US-id>]
```

`--body` is the story's user story from `prd.md`, on those three lines. Without it the story file
keeps the template's `...` placeholders. Each `--ac` is the EARS criterion from `prd.md`, copied word for word.

One `--verify` per `--ac`, positionally paired; `manual` only when no command can decide it. Each
`shell` check must fail on the code as it is today and pass once the story is done: name the new
behaviour (one test, one grep), not the whole suite, which passed before the change too. The verify
floor runs each check on the story's start commit, and one that already passes there raises the story
to hard-gate, so a human signs it off. Put
`Depends-On` on any story that must wait for another — `nu-sdlc next` will not offer it until those
are Done. Every story must map to at least one requirement in the traceability file.

If `nu-sdlc new story` is refused: `nu-sdlc route 06-tickets <EP-id> --note "<error text>"`.

Before the `ok`, every story carries its file scope and the requirements it delivers:
`nu-sdlc field <US-id> Blast-Radius "<paths>"` and `nu-sdlc field <US-id> Traces "<FRD ids or doc#id>"` (each id must appear in a document the `ok` of Stage 02, 03 or 04 named).
The CLI's ticket check refuses the `ok` for an orphan story, a story without acceptance criteria,
Blast-Radius or Traces, a `Depends-On` that names no story, a dependency cycle, or an open decision;
fix what it names and log again.

`nu-sdlc log 06-tickets nu-prd-creator <EP-id> ok --note "<n> stories"`. This closes Phase 1.
Continue into plain `run` (`nu-sdlc next` picks the first story). Not `run --parallel`: the stories
are not Ready and have no ticket `blast_radius` until Stages 08 and 09 have run (SKILL.md, "You are
the orchestrator").
