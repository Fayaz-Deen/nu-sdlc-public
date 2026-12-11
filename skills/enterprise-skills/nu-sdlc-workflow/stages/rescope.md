# rescope — when the requirements change after planning

`/nu-sdlc rescope <EP-id> "<what changed>"` brings an epic's plan back in line after the human changes
a requirement, or when `nu-sdlc stale` reports a planning document that changed after a later stage
used it. It never deletes work: a story that is no longer wanted is a decision for a human.

1. Run `nu-sdlc stale <EP-id>` and `nu-sdlc status`. Note the first stage whose document changed (or, for
   a change the human describes, the first document it touches: a new goal is the BRD, a new feature
   the PRD, a new rule or edge case the FRD).
2. Log `nu-sdlc log rescope nu-prd-creator <EP-id> started --note "<what changed>"`.
3. Re-run that stage and every Phase 1 stage after it, in order, as their stage prompts say, each
   updating its document in place rather than drafting a new one; the document review of each stage
   runs again. A new interview question goes through `nu-sdlc interview` first.
4. At Stage 06, `nu-prd-creator` compares the stories with the updated documents and returns three lists:
   - unchanged: no action;
   - changed: update `Traces`, `Blast-Radius` and the criteria through `nu-sdlc field` and the story's
     own commands; a story past Ready goes back through Stage 09 (`nu-sdlc route 09-planning <US-id>`);
   - no longer wanted: `nu-sdlc decision defer <US-id> "Abandon <US-id>: <reason>" --option abandon --option keep`.
     Only a human abandons a story.
   New requirements get new stories with `nu-sdlc new story`.
5. Run `nu-sdlc stale <EP-id>`; it prints `stale: none` once every later stage has logged `ok` again.
6. Log `nu-sdlc log rescope nu-prd-creator <EP-id> ok --note "<n> changed, <n> new, <n> to abandon"` and
   continue with `run`.
