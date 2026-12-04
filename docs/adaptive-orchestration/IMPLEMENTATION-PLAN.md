# Implementation plan

Four batches, one writer at a time, in dependency order. Every item is test-first. Each batch
ends with the four checks (`pytest`, `scan`, `gate`, `scripts/validate.sh`) and one commit on
`main`. Nothing is pushed by an agent. Gap numbers refer to `GAP-ANALYSIS.md`.

## Batch 1: CLI state (the base everything else trusts)

Gaps A1, A2, A3, B1 to B10, C8. Files: `status.py`, `verify.py`, `artifacts.py`, `loop.py`,
`cli.py`, `tier.py`, `gate.py`, `floor.py`, `claims.py`, `decisions.py`, `memory.py`, tests.

Check: each gap has a test that failed before the fix.

## Batch 2: guard, review independence, deterministic risk and fit checks

Gaps A4 to A8, C1, C2, and the scan reading installed agents. Files: `hooks.py`, `_hooks/`,
`artifacts.py`, `gate.py`, `floor.py`, `scan.py`, `stage-registry.json` (seat table), tests.

Order reason: the guard is live in this checkout, so it is changed only while no eval runs and
only after Batch 1 is committed.

Check: guard tests for every newly blocked case and for the cases that must stay allowed.

> Changed on 2026-12-03 after Batch 2: Batch 3 is code only (`plan`, `agents`, the session
> limit, stale runs, the reassess step, Abandoned, the security-review record). The prompt and
> policy text of gaps A10, D1 to D5 and section E moves to Batch 4, because a prompt change comes
> with an eval case in the same commit.

## Batch 3: plan, registry, recovery, budget, policy conflicts

Gaps A10, B11, C3 to C7, C9, D1 to D5, section E. Files: `loop.py`, `cli.py`, `scan.py`,
`stage-registry.json`, `AGENTS.md`, stage prompts, the coordinator and security agents,
`nu-skill-architecture`, tests, `CLAUDE.md`, `README.md`.

Check: phrase tests for every prompt change; CLI tests for `plan`, `agents`, reassess, the
session limit and Abandoned.

## Batch 4: proof

Section F. The eval runner captures the full transcript. New eval cases for the scenarios with
none, modelled on the scripted setups that exist. Cases are written and loaded, not run: a run
with live agents costs money and needs the owner's approval.

Check: every case loads; each new assertion fails on a seeded wrong state and passes on a
seeded right one, without a model.

## Then

Ask the owner once for an eval budget. Run the changed and new cases, fix what fails, rerun.
Write the final report from the tracker and the recorded results.

## Out of scope, with the reason

- A9 (the human override variable): changing how a human is told from an agent changes an
  established security boundary. It is a decision for the owner.
- The three eval cases and the three edited files that belong to other sessions.
