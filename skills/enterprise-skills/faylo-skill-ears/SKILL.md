---
name: faylo-skill-ears
description: The five EARS sentence patterns for acceptance criteria a command can decide. Used when criteria are written (Stages 00, 03, 04) and when they are checked (Stage 11).
---

# faylo-skill-ears

## Applies to
Auto-loads for `faylo-prd-creator`, `faylo-business-analyst` and `faylo-qa-reviewer`. Use it whenever an acceptance criterion or an as-is requirement is written or checked.

## Method
1. Write each criterion as one sentence in one of the five patterns:
   - Ubiquitous: "The <system> shall <response>."
   - Event-driven: "When <trigger>, the <system> shall <response>."
   - State-driven: "While <state>, the <system> shall <response>."
   - Unwanted behaviour: "If <condition>, then the <system> shall <response>."
   - Optional feature: "Where <feature is included>, the <system> shall <response>."
2. A complex criterion joins them in the order While, When, If: "While <state>, when <trigger>, the <system> shall <response>."
3. Name the system by its real name (the service, the page). Never "it" or "the app".
4. Give the response a value a command can observe: a status code, a field value, a row count, a visible text.
5. Write what must not happen as an unwanted-behaviour sentence with the safe response: "If the token is expired, then the API shall return 401."
6. Pair each criterion with the command that decides it. If no command can decide it, mark it `manual` and say why.

## Checklist
- [ ] One "shall" per criterion.
- [ ] The sentence starts with The, When, While, If or Where.
- [ ] None of these words: should, may, fast, user-friendly, correctly, properly, etc.
- [ ] A command can observe the response, or the criterion is marked `manual` with a reason.
- [ ] Every number has a unit.

## Output
One criterion per line, in the document that asks for it:

`AC<n>: <EARS sentence>`, then on the next line `Verify: shell <command>` or `Verify: manual (<reason>)`.

## Do not
- Do not write "shall not" as a pattern of its own. EARS has no such pattern. Use the unwanted-behaviour form.
- Do not put two responses in one sentence. Split it.
- Do not use Given/When/Then. The pipeline checks EARS sentences.
- Do not describe how the system is built. A criterion states what can be observed.
