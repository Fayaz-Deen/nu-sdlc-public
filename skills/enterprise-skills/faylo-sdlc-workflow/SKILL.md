---
name: faylo-sdlc
description: Runs an engagement or ticket through the faylo-sdlc pipeline — 6 phases, 13 stages, ~28 agents — orchestrating requirements, design, development, testing, deployment, and operations in stage order.
---

# faylo-sdlc

Orchestrates the agents in `agents/` against `agents/_contracts/stage-registry.json`. Per-stage invocation prompts live in `stages/` and are read at runtime, keeping this file lean.

**Phase 1 — Planning & Requirements (Stages 01-06, engagement-level).** BRD → PRD → FRD → Architecture → Tickets run automatically, back to back, from a single one-line request — no human authors the BRD, PRD, or FRD by hand, and no manual handoff happens between them. Stage 01 (Clarify) is the one exception to "runs automatically": it's skipped by default and only triggers when the request is ambiguous or looks tier-heavy.

**Phase 2 — Design & Prototyping (Stage 07, per-ticket, conditional).** Runs only for tickets flagged with a UI surface at Stage 08/09 sizing; skipped entirely for backend-only or infra-only tickets.

**Phases 3-5 — Development, Testing & Security, Infrastructure & Deployment (Stages 08-12, per-ticket).** Run per ticket, gated only where the tier `faylo-architect` assigned actually requires a human (async-review or hard-gate). `faylo-developer` and `faylo-qa-reviewer` and `faylo-release-agent` each coordinate a bench of specialists rather than doing every check or every surface themselves.

**Phase 6 — Operations & Monitoring (Stage 13, continuous).** Runs after release for the life of the engagement, closing the loop by feeding new work items back into Stage 01 with no inherited tier assumption.

A human reviews and can amend at any point, but the default path never stalls waiting for one.

## Usage

`/faylo-sdlc start "{one-line request}"` — begins Stage 01 for a new engagement (skipping straight to Stage 02 if the request is clear) and cascades through Stage 06 automatically.
`/faylo-sdlc ticket {ticket-id}` — begins Stage 07 for an existing engagement's ticket (or Stage 08 if the ticket has no UI surface).
`/faylo-sdlc observe {engagement-name}` — runs a Stage 13 pass on demand, outside its normal continuous cadence.

See `stages/` for the full per-stage prompt content.

## State is decided by faylo-core, never by hand

Every stage that creates or changes delivery state goes through `python3 -m faylo` (package at
`faylo/`, stdlib only). Agents write prose and code; the scripts allocate ids, keep the index,
execute acceptance criteria and enforce the gates.

| Stage | Command |
| --- | --- |
| 06 Tickets | `faylo new epic "..."`, then `faylo new story "..." --epic EP-... --tier <tier> --ac "..." --verify "shell <cmd>"` |
| 05 Architecture | the tier goes on the story (`--tier`, or later `faylo`-free edit of the `Tier:` line: it may only tighten) |
| 09 Planning | `faylo transition US-... Ready` (fails unless every AC has a `Verify:` line) |
| 10 Implementation | `faylo transition US-... "In Progress"`; a judgment call -> `faylo decision defer US-... "question" --option a --option b` and keep going |
| 11 Verification | `faylo verify run US-...` (writes `Verified:`), then `faylo new review "..." --story US-... --author <seat> --reviewer <other seat> --verdict pass|fail`, then `faylo transition US-... Verified` |
| 12 Release | `faylo gate --release`; a hard-gate story needs a review carrying `Operator-Signoff: <name> <date>`, written by a human |
| any | `faylo gate` before every commit; `faylo status`; `faylo decision list` |

Never write an id, a `Verified:` line, a `Status:` value or an `Operator-Signoff:` line by hand. The gate catches all four.

## Failure hand-off and event log

`agents/_contracts/stage-registry.json`'s `triggers` block is the single source of truth for what
happens when a stage's `faylo` command exits non-zero: it names the agent to re-invoke (`on_fail`),
instead of the orchestrating skill stalling or guessing. `13-observe`'s `on_new_work_item` trigger is
how a finding there re-enters Stage 01 as a new engagement, concretely, rather than as prose.

Every stage transition — success, failure, or a deferred decision — is recorded with
`python3 -m faylo log <stage> <agent> <artifact-id> <started|ok|fail|deferred>`, so
`faylo-engineering-manager` and `faylo-qa-reviewer` can query real cycle-time and rework data with
`python3 -m faylo history --summary` instead of citing an audit trail that doesn't exist.
