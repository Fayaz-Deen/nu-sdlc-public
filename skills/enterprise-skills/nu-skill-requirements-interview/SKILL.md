---
name: nu-skill-requirements-interview
description: How to pick the next batch of interview questions for a new request, across the eight areas, and how to tell when an area is already answered. Use at Stage 01, each time a batch is proposed.
---

# nu-skill-requirements-interview

## Applies to
Auto-loads for `nu-interviewer`. Use it whenever a batch of interview questions is proposed for an epic.

## Method
1. Know the eight areas and what each must settle:

   | Area | Must settle |
   |---|---|
   | `users` | Who uses it, and in which role |
   | `scope` | The engagement name, and what is built in this request |
   | `data` | What data is read, written or kept, and for how long |
   | `security` | Auth, payments, personal data, who may see what |
   | `quality` | Performance, accessibility, devices, test depth |
   | `success` | The measure that says the request worked |
   | `constraints` | Dates, budget, stack, systems it must fit |
   | `out-of-scope` | What is left out on purpose |

2. For each area, look for the answer in this order: the answers so far, a sentence of the request, a `business-context/` file. Found in a file: return the area as covered, with the file path and the sentence. Found in the request: return it as a question with the request's own wording as the first option, so the human confirms it.
3. Write a question only for what is still open. One question settles one thing.
4. Give each question 2 to 4 options. Options must differ in what gets built, and the first is the one the request and the context point to. The main session's ask tool adds a free-text choice; do not add "other".
5. Order the batch: the engagement name first (first batch only, kebab-case options derived from the request), then the questions whose answers decide which later questions exist.
6. Adapt. Read every answer before the next batch. An answer that opens a new point gets a follow-up; an answer that closes a branch drops its questions. A small, clear request ends after few questions.
7. Stop when every area is answered or covered and no answer leaves an open point, or when 40 answers are recorded.

## Checklist
- [ ] At most 4 questions in the batch.
- [ ] Each question has 2 to 4 options and one of the eight areas.
- [ ] No question repeats an earlier answer or a business-context file.
- [ ] Each covered area names an existing `business-context/<file>.md`.
- [ ] The first batch starts with the engagement name.
- [ ] `done` is true only when no area is open.

## Output
The reply to the main session:

```
covered:
  - area: data
    by: business-context/nu-pulse.md
    because: "<the sentence that answers it>"
questions:
  - area: scope
    question: "What is the engagement name?"
    options: ["saved-carts", "cart-save-and-resume"]
  - area: users
    question: "Who saves a cart?"
    options: ["Signed-in customers only", "Guests and signed-in customers"]
done: false
handoff: ""
```

With nothing left: `questions: []` and `done: true`.

## Do not
- Do not answer a question yourself, and do not treat a guess as covered.
- Do not ask what a business-context file or the request already states as a rule.
- Do not ask how to build it (framework, schema, pattern). That is Stage 05.
- Do not ask two things in one question.
- Do not pad a batch to 4, or the interview to 40.
- Do not invent an area or leave one out.
