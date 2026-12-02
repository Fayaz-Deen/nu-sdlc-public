---
name: faylo-skill-code-standards
description: The code standards and the pre-report checks (lint, format, tests, secret scan, faylo gate) every implementation specialist meets at Stage 10 before a diff goes to Stage 11.
---

# faylo-skill-code-standards

## Applies to
Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer` and `faylo-mobile-engineer`. Use it for every change you write and before you report.

## Method
While writing:
1. Follow the style of the code around the change: its naming, layout, error style and test style.
2. Name things for what they are. A reader knows what `unpaidInvoices` holds; not `data2`.
3. Handle an error where it happens: recover, or pass it up with context. Never swallow it.
4. Validate input at the boundary where it enters (request, file, message, form).
5. Leave no dead code and no commented-out code.
6. Put no secret in any file. Read secrets from the environment or the secret store.
7. Document public functions the way the project already does (docstring, JSDoc, KDoc), no more.

Before reporting, run these in this order. If one fails, make one fix and run it again. If it still fails, return `blocked` with the command and the last lines of its output:
8. The project's lint and format command (find it in the README, `package.json`, `Makefile`, `pyproject.toml` or the CI file).
9. The project's tests.
10. `python3 -m faylo gate`. It includes the secret scan. A secret finding blocks the ticket at any tier, including autonomous.

## Checklist
- [ ] Lint and format are clean.
- [ ] Tests pass.
- [ ] `faylo gate` passes.
- [ ] No secret in any file.
- [ ] The diff touches only what the story needs.
- [ ] No debug output (`print`, `console.log`, `dump`) left behind.

## Output
Reply fields:

| Field | Value |
|---|---|
| `result` | `done` or `fail` |
| `changed_files` | list of paths |
| tests added | test names, one per acceptance criterion they decide |
| `breaking` | `true` or `false`, with the reason |
| `handoff` | who is needed next and for what, or empty |

## Do not
- Do not "clean up while here". Unrelated changes go in their own story.
- Do not add a dependency for a few lines of code.
- Do not leave debug output.
- Do not report done with lint, tests or `faylo gate` failing.
- Do not disable a lint rule or a check to make it pass.
