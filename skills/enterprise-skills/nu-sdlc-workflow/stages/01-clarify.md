# Stage 01 — Clarify (the interview, always run)

Every request is interviewed once, here, before anything is drafted. After this stage the run
does not stop to ask. `nu-interviewer` proposes the questions; you ask the human and record the
answers. A subagent cannot ask a user, so the asking is yours.

An epic with an `Origin` field (a hotfix or quick epic) never matches a request here. If no other
Draft epic matches the request (`nu-sdlc status`), run
`nu-sdlc new epic "<one-line request>"` and use the id it prints as `<EP-id>`.
**Resume first.** When the epic already exists, run `nu-sdlc interview status <EP-id>`. If it
prints `closed` or `exempt`, skip this stage and go to Stage 02. If it prints `open`, read
`nu-sdlc interview show <EP-id>` and `nu-sdlc decision list`: for each question of this epic that
a human has resolved since the last run and that has no recorded answer, record the resolved
answer with `nu-sdlc interview record` under its area, then go on with the loop below.

`nu-sdlc log 01-clarify nu-interviewer <EP-id> started`.

**Depth.** The interview asks all eight areas (`detailed`) unless you set a depth first with
`nu-sdlc interview depth <EP-id> <depth>`: `minimal` (scope, success, out-of-scope; refused unless the
epic's fit check holds), `targeted` (users, scope, success, constraints, out-of-scope, plus data and
security unless the fit check rules them out) or `integration` (all eight; data, security and
constraints answered by the human, never covered by a file). Pick the smallest depth the request's risk
allows; a depth change needs a new read-back. A failed interview routes with
`nu-sdlc route 01-clarify <EP-id> --note "<why>"` (trigger: `nu-interviewer`, one retry).

The loop:

1. Invoke `nu-interviewer` with the request, `<EP-id>`, the relevant `business-context/` files,
   `nu-sdlc/baseline.json` when present, and the output of `nu-sdlc interview show <EP-id>`.
2. For each area it returns as covered:
   `nu-sdlc interview cover <EP-id> --area <area> --by business-context/<file>.md`.
3. It returns at most 4 questions, in the order to ask them, each with 2 to 4 options. Ask the
   human **one question per message**: show one question with its options, wait for the reply,
   record it, and only then show the next. Never show two questions together. In Claude Code use
   the AskUserQuestion tool with one question per call. The very first question is the engagement
   name.
4. Record each answer, in the human's words:
   `nu-sdlc interview record <EP-id> --area <area> --q "<question>" --a "<answer>"`.
5. When the returned questions are used up, or an answer makes the rest of them pointless, go back
   to step 1. Stop when the agent returns no further question, or 40 answers are recorded.

What to do with each kind of reply:

| The human | Do |
|---|---|
| picks an option | Record the option's text. |
| answers in own words | Record those words, not the nearest option. |
| says "you decide" | Record `left to Nu` as the answer. A later question on it is deferred with `nu-sdlc decision defer`; `nu-decision-maker` answers it only with a written basis, otherwise a human does. |
| says "none" or "not needed" | Record that. It is an answer and it covers the area. |
| says "I do not know yet" | Do not record an answer. `nu-sdlc decision defer <EP-id> "<question>" --option ... --option ...`, then go on. The area stays open until something answers it. |
| asks a question back | Answer it from the request, the `business-context/` files or the code, then ask the same question again. Record nothing yet. |
| changes an earlier answer | `nu-sdlc interview record ... --replaces Q<nn>` with the new answer. |
| answers several questions in one reply | Record one answer for each question it settles, each under its own area, and skip those questions. |
| contradicts a `business-context/` file | Say which file and which sentence. Ask which one holds. Record the human's reply; do not edit the file. |
| says "stop for now" | Stop. The interview stays open. A later `/nu-sdlc start` on the same request resumes from `nu-sdlc interview show <EP-id>`. |

The read-back:

6. Print `nu-sdlc interview show <EP-id>` and ask the human to confirm it or to correct an answer.
7. A correction is recorded as a new answer that replaces the old one
   (`nu-sdlc interview record ... --replaces Q<nn>`), and step 6 repeats.
8. On a yes, and only on the human's own yes in this session, run
   `nu-sdlc interview confirm <EP-id> --by <the human's name>`. Never confirm for the human: no
   reply, or a reply that is not a yes, is not a confirmation.
   The command refuses when the human has not replied since the last recorded answer, and when
   the interview has no answer at all. Do not retry a refused confirm and do not count a reply
   yourself: show the read-back, ask, and wait for the reply. A correction after a yes needs a
   new yes. This confirmation closes the interview, but its answers are not yet a basis for
   `nu-sdlc decision decide` (an agent can raise the reply count). Tell the human that for that
   they run `nu-sdlc interview confirm <EP-id>` in a terminal, where it asks for the passphrase.
9. Then run `nu-sdlc interview close <EP-id>`. It fails while an area is open or the
   confirmation is missing or stale, and it logs `01-clarify ok` itself. Do not log `ok` by hand.

Rules:

- An answer has three sources and no other: the human in this session, a sentence of the request,
  or a `business-context/` file. Never answer for the human, and never record an option the human
  did not choose.
- When no human can be asked (a run with no one at the keyboard), invoke `nu-interviewer` once.
  Run `nu-sdlc decision defer <EP-id> "<question>" --option ... --option ...` for each question it
  returned (at most 4), do not invoke it again, and stop before Stage 02. The interview stays
  open; the next `start` with a human asks the rest.
- A question that comes up after the interview is closed is a `nu-sdlc decision defer`, not a new
  interview answer.

Stage 02 starts only after `close` succeeded.
