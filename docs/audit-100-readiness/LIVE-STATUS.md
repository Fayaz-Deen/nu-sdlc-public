# nu-sdlc readiness — live status and execution backlog (2026-12-16)

Overall: **ACTIVE, not complete.** Score 80/100 (all 48 criteria at L4, 0 at L5). Qualification: PENDING.
A contract is "measurable" only when its code, selectors and tests are merged on `main`. Measurable is not
level 5: level 5 needs an active contract, a real window with zero failures, anchored snapshots and an
independent reviewer sample.

## State of main
- `main` 999196b (pushed). Full suite on 999196b: 3,961 passed / 0 failed / 1 skipped / 1 xfailed
  (py3.13, cross-UID on), 0 lines added to the checkout's own ledger by tests.
- Governance digest on main: `c6b99d8bcb6453541c5f3cb8e6f790231431f3fee6b6270e1827f96eff36f47e`,
  **NOT approved** (H1). Last approved: 20dbff66 (2ea8ae1); it does not cover this code.
- **40 of 48 contracts measurable**; all `proposed` (none active). The other 8: V2, S7, O2, S2, S3, M3, O1, O3.
- The checkout's ledger holds genuine, uncommitted records from Claude Code sessions in the worktrees
  (guard refusals, session starts): kept, not discarded, not committed.
- State service: running against ~/nu-sdlc-ops (code e02e64a, own ledger), `service check` PASS.

## Contract map

| Contract | Status | Commit | Focused tests |
|---|---|---|---|
| V1, D3, D4 | measurable, main | earlier | test_level5_contracts |
| R4, A2, S4, V3, V5 | measurable, main | 26a8aad | test_level5_instrumentation |
| S1, S5, S6, E2, D1 | measurable, main | 5340b89, 59ee8cb, f56244a, 71661e1, 9753826 | test_trust_evidence etc. |
| R1, R3, E5 | measurable, main | 7af66f6, a343a9d, fd2861e | test_level5_plan_exec |
| M1, M2 | measurable, main | 07715e7, dbe2f46 | test_usage |
| E1, C2, A1, D2 | measurable, main | 52bccde, a7de88e, 1126baa, 687586e | test_level5_next/c2/a1/d2 |
| A4, V4, C3, O4 | measurable, main | 2e21b15, 7fe7cc8, 897d708, d8b32ce | test_level5_a4/v4/c3/o4 |
| C1 | measurable, main; decision D-C1 made (PR send-back = `implementation`), on c/c1pr 94a19f8 | b96b40e | test_level5_c1, test_pr |
| U1, E3, R2, U3, M4 | measurable, main | dadd09a, 55e3112, d5fca04, fe7c7f5, 148f7d6 | test_level5_u1/e3/r2/u3/m4 |
| R5 | measurable, main; decision D-R5 made (shares R4's event, declared) | 7cf72d7 | test_level5_r5 |
| A3 | measurablemain (floor's architecture check only; Blast-Radius suggestion is read-only) | 64c6255 | test_level5_a3 |
| U5 | measurablemain (failure is a self-check of `listing`) | cbd1a4b | test_level5_u5 |
| M5 | measurablemain (record re-read against the supervisor log) | 2e80f52 | test_level5_m5 |
| E4, C4 | measurablemain (`nu-sdlc supervisor record`; "owns no state" half of E4 needs a separate OS user) | 99fcdad, 5cb89f9 | test_level5_e4, test_level5_c4 |
| U2, U4 | measurable, main (detection judged at its first floor run; shared evidence, declared) | a6fad69 | test_level5_u2, test_level5_u4 |
| V2, S7, O2 | BLOCKED (H6): service-run canaries designed in canary-design.md; need owner approval and agent sessions under `nu-agent` | 64fee81 (design) | – |
| S2, S3 | BLOCKED: owner decision | – | – |
| M3, O1, O3 | BLOCKED: owner decision (not runtime controls: not_applicable or a defined failure) | – | – |

Decisions made by documented analysis: docs/audit-100-readiness/decisions-2026-12-16.md (D-C1, D-R5).

## Execution backlog (priority order)
1. DONE: integ/w3, integ/w5, integ/w6 merged; main 999196b, 40 of 48 measurable, full suite 0 failures.
2. H1: owner approves digest c6b99d8b (BLOCKED on the owner).
3. Update ~/nu-sdlc-ops to 999196b (bundle hand-over), restart the service, then H2 (BLOCKED on the owner).
4. Re-score with readiness.py after H1 (core-sdlc / security-enforcement qualification at 80).
5. After H6: implement `canary.run` and the scenario set (canary-design.md).
6. After H3/H4: weekly snapshots, anchored by the owner; 30-day checkpoint report.

## Blocked by human action (owner)
- Approve the governance digest main has after step 2 (passphrase / Touch ID). Never an older approval.
- Approval inside ~/nu-sdlc-ops (its ledger holds only the 6b110624 approval).
- Decisions: S2, S3, D4 without GitHub Actions (redefine or n/a), M3/O1/O3, IG4 canaries.
- Contract activation (status, declared, window_start) and naming independent reviewers.
- Launchd/unattended service: not proposed.

## Requires real operational evidence (calendar time; cannot be produced by code)
- Active windows with zero failures: process 30 d / 60 opportunities; critical + security 60 d / 150;
  operations + release 90 d / 30 and ≥10 releases. Weekly anchored snapshots; reviewer samples.
- Level 5 earliest ≈ day 46 (process), 76 (critical/security), 106 (operations) after activation.
