---
name: nu-skill-doc-review
description: Independent review of a BRD, PRD, FRD or ticket breakdown before the next stage uses it: one checklist, findings with severity, at most two rounds. Used by the reviewer of a Phase 1 document, never by its author.
---

# nu-skill-doc-review

## Applies to
Auto-loads for `nu-business-analyst` (the BRD and PRD at Stages 02 and 03) and `nu-tech-lead` (the FRD at Stage 04, the tickets at Stage 06).
The reviewer is never the agent that wrote the document.

## Method
1. Read the document and the inputs it was written from: the interview answers
   (`nu-sdlc interview show <EP-id>`), the `business-context/` file, and the document of the stage
   before (the BRD for a PRD, the PRD for an FRD, the FRD for tickets).
2. Check every line of the checklist below that applies to the document. Each failed check is a finding.
3. Give each finding a severity:
   - `blocking`: the next stage would build the wrong thing or could not start (a missing source,
     an invented fact, an untestable criterion, a requirement with no story).
   - `minor`: unclear wording, a missing example, an ordering problem. It does not stop the next stage.
4. Return the findings to the main session. The main session sends the blocking ones back to the
   author once. After the author's fix, review again: round 2.
5. After round 2, a blocking finding that is still open is a question for a human:
   the main session runs `nu-sdlc decision defer <EP-id> "<finding>" --option fix --option accept`.
   Never start a round 3.

Checklist:

| Check | Applies to |
|---|---|
| Every requirement or rule names its source: an interview answer `<EP-id>#Q<nn>`, a `business-context/` line, or an earlier document's id. | all |
| Nothing is stated as fact that no source gives. An unknown is an open question, not a guess. | all |
| Every item traces to an item of the document before (BRD objective, PRD feature, FRD requirement). | PRD, FRD, tickets |
| Every acceptance criterion is one EARS sentence a command can check. | PRD, FRD, tickets |
| Scope and out-of-scope are both stated, and they do not overlap. | BRD, PRD |
| Error, empty, limit and permission cases are covered for every behavior. | FRD |
| Every non-functional need names the principle under `architecture-principles/` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`) it meets. | PRD, FRD |
| Every story maps to at least one requirement, and every requirement to at least one story. | tickets |
| Story order respects `Depends-On`; no story is over 13 points. | tickets |

## Checklist
- [ ] The reviewer is not the author.
- [ ] Every applicable check was run.
- [ ] Every finding has a severity and quotes the line it is about.
- [ ] No more than two rounds.
- [ ] Open blocking findings after round 2 went to a human as a decision.

## Output
Returned in the reply, not written into the document:

```
Review of <path>, round <1|2>: <n> blocking, <n> minor
- blocking | <check> | "<quoted line>" | <what is wrong>
- minor | <check> | "<quoted line>" | <what is wrong>
```

`0 blocking` means the document passes. The main session logs the result:
`nu-sdlc log <stage> <reviewer> <EP-id> info --note "review round <n>: <b> blocking, <m> minor"`.

## Do not
- Do not edit the document. Only the author changes it.
- Do not raise style preferences as blocking.
- Do not pass a document whose facts have no source because they look right.
- Do not review your own document.
