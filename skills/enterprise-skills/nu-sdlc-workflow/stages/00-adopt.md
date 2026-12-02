# Stage 00 — Adopt (existing codebases only)

Runs once per existing application, before the first `start`. Skip entirely for a greenfield
repo (no source files beyond `nu-sdlc/`). Re-run `nu-sdlc adopt` alone whenever the baseline
should be refreshed (new branches, a large merge); the documents below are then updated, not
rewritten.

**1. The deterministic half.** `nu-sdlc adopt --product <name>` — writes `nu-sdlc/baseline.json`
(stack, test command guess, docs/CI present, source shape, git state: current branch, commits
ahead of the default branch, uncommitted changes, every unmerged branch), opens the adoption epic
`<EP-id>` (`Origin: adopt`), and creates one **in-flight story per unmerged branch / dirty tree**
(`Origin: in-flight`, `Branch:` field, one manual AC). Those stories come first in `nu-sdlc next`.

`nu-sdlc log 00-adopt nu-architect <EP-id> started`.

**2. The as-is documents**, under `artifacts/00-adopt/` in the engagement folder — written from the
code and `baseline.json`, never from assumption; every claim cites a file path:

Invoke `nu-business-analyst` (both of its files), `nu-architect` (`as-is-architecture.md`) and `nu-technical-writer` in one message so they run at the same time. Then invoke `nu-architect` for `in-flight.md`, which needs `as-is-requirements.md`.

| File | Author | Contains |
|---|---|---|
| `as-is-product.md` | `nu-business-analyst` | What the application does and for whom, as it exists: users, workflows, integrations, the success metric it evidently serves. Open questions the code cannot answer are listed under `## For a human` in the file; you run `nu-sdlc decision defer <EP-id> "<question>" --option ...` for each. |
| `as-is-requirements.md` | `nu-business-analyst` | The existing behaviour as EARS sentences (`nu-skill-ears`), one per observable feature, each citing where it is implemented and whether a test covers it. This is the baseline every later PRD is a delta against. |
| `as-is-architecture.md` | `nu-architect` | Modules and boundaries, data stores, external integrations and shared contracts, the test command and its current result (`baseline.json.test_command_guess` — run it), the invariants a change must not break, and a provisional blast-radius map (which areas need a Security review under AGENTS.md rule 3: auth, payments, PII, shared contracts; their provisional tier is async-review or above). |
| `in-flight.md` | `nu-architect` | For every `Origin: in-flight` story: what the branch/diff actually changes (`git diff <default>...<branch>`), which as-is requirements it touches, its provisional tier, and a recommendation (ship / re-scope / drop) for the human to decide on AC1. |
| `business-context-draft.md` | `nu-technical-writer` | A draft of the `business-context/<product>.md` page for the nu-sdlc repo (1 page, agent-consumable, specific only). A human copies it into nu-sdlc; until then, you run `nu-sdlc decision defer <EP-id> "adopt business-context-draft.md into nu-sdlc/business-context/?" --option yes --option edit-first`. |

**3. Tier the in-flight work.** For each in-flight story, `nu-sdlc tier <US-id> <tier> --stage 00-adopt
--by nu-architect` per `in-flight.md`. Never loosen.

`nu-sdlc log 00-adopt nu-architect <EP-id> ok --note "<n> in-flight, <stack>"`. If the code
cannot be understood well enough to write `as-is-architecture.md` (no build, no entry point):
`nu-sdlc route 00-adopt <EP-id> --note "..."`.

**Then:** hand to `run`. `nu-sdlc next` returns the in-flight stories first; each one's Stage 10 is
"finish, re-scope or drop per the human's AC1 decision", not a fresh implementation. A new request
after adoption is `/nu-sdlc start "<change>"`, and its Stages 02–05 are **deltas** against the
as-is documents: the BRD states what changes and why, the PRD adds or amends EARS statements by
reference to `as-is-requirements.md`, and Stage 05 sizes blast radius against
`as-is-architecture.md`.
