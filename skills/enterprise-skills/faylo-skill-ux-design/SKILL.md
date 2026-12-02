---
name: faylo-skill-ux-design
description: How to build a user journey at Stage 07 from what the BRD and PRD say, with gaps left as open questions. Used by the UX researcher for tickets with a user-facing surface.
---

# faylo-skill-ux-design

## Applies to
Auto-loads for `faylo-ux-researcher`. Use it when you write the user journey for a ticket with a user-facing surface.

## Method
1. Check the ticket has a user-facing surface (`ui_surface: true` in the architect output). If not, write no journey and report `result: not-run` with the reason.
2. Read the BRD, the PRD story and its EARS criteria. Build the journey only from what they say.
3. Write the sections in this order:
   - Persona: only when the BRD names a user segment. Use the BRD's words.
   - Goal: what the user wants to get done.
   - Entry point: where the user starts (page, link, notification).
   - Steps: each a user action and the system's response.
   - Decision points: where the user chooses, and the options.
   - Failure paths: what goes wrong at each step and what the system shows.
   - Exit: where the user ends up when done.
4. Tie each step to the EARS criterion it serves, where one exists.
5. Every gap in the source is an open question in the file. Never fill it with an invented detail.

## Checklist
- [ ] Every section is present, or Persona is left out because the BRD names no segment.
- [ ] Every step has a user action and a system response.
- [ ] Every step has a failure path, or says why none can occur.
- [ ] Every detail comes from the BRD or PRD.
- [ ] Every gap is an open question.

## Output
`artifacts/07-design/user-journey.md`:

```
# Journey: <story id> <title>
## Persona        (only if the BRD names a segment)
## Goal
## Entry point
## Steps
1. User <action> -> system <response> (AC<n>)
## Decision points
## Failure paths
- Step <n>: <what fails> -> system <shows what>
## Exit
## Open questions
```

## Do not
- Do not invent research, quotes, numbers or personas.
- Do not write a journey for a story with no user-facing surface.
- Do not design components here. That is the component spec.
