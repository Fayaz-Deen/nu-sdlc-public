# Universal architecture

What exists, mapped to the mission's target. No new orchestrator and no second state store were added.

## Control plane: the `nu-sdlc` CLI

Single authority for lifecycle state, per repository, in `<repo>/nu-sdlc/`:

| Concern | Module |
|---|---|
| Project registration and profile | `cli.cmd_init`, `adopt.py`, `profile.py` (`config.json`) |
| Requirements, interview, quick-lane fit | `interview.py`, `stages.py` |
| Lifecycle state and transitions | `artifacts.py`, `status.py` (a status is what `transition` recorded) |
| Claims and leases | `claims.py` |
| Policies: tiers, sensitive paths, security checks, budgets | `tier.py`, `floor.py`, `usage.py`, `config.json` |
| Authorization (human-only actions) | `human.py` (passphrase at a terminal, cited nonce per effect) |
| Evidence and verification | `verify.py`, `floor.py`, `evidence.py` |
| Completion and release | `gate.py`, `release.py` (Released only from a human's keyed record) |
| Audit history | `memory.py` (hash-chained ledger, per-project genesis) |

An agent reports results with `nu-sdlc log`. It cannot write a floor result, a human record or a usage event by
`log`; `gate` re-derives every state from evidence.

## Execution engine

Today: a Claude Code session following `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md` calls `next`, starts
agents, and calls `route` on failure. `next --parallel N --claimant X` hands out non-overlapping stories with
leases; `run --parallel` uses one git worktree per story; `merge-lock` serialises merges. The supervisor is
`scripts/run.sh` (merged from `claude/phase2-supervisor-66d122`): it asks `next`, runs one headless
session per hand-out, falls back to another model or sleeps at a usage limit, gives up after repeated fast deaths, and
owns no state, so a restart resumes from the ledger and the claims. After each session it calls
`nu-sdlc usage record-run <log>` to record provider usage. The NU-AURA runner is separate and unchanged.

## Specialists

42 agents in `agents/`, routed by `stage-registry.json` (`specialist_routing`), with seats (`seats/`) that keep
author and reviewer apart. Skills are separate from agent identities (`skills/enterprise-skills/nu-skill-*`).

## Independent verification

Separation is by **seat and evidence**, not by OS identity: the floor runs on the exact commit; a check that passes
without the change goes to a human; a changed Verify line opens a human-only decision; reviews must come from
another seat; hard-gate needs a human sign-off. See `ACCEPTANCE-VERIFICATION-STRATEGY.md`.

## Project adapters

Git is built in (`gitio.py`). GitHub is optional (`pr.py`; without `gh` it prints steps and changes nothing). MCP
servers are optional (`mcp/`). See `PROJECT-ADAPTER-CONTRACT.md`.

## Multi-project model

One state root per repository. Two repositories share only the machine's human store
(`~/.config/nu-sdlc/humans.json` or `NU_SDLC_HUMAN_STORE`). `NU_SDLC_STATE` pointing at another repository is
refused. Each ledger's chain starts from that project's `ledger_id`. Tests: `test_multi_project.py`.
