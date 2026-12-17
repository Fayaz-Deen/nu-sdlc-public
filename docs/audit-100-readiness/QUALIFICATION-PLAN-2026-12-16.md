# Qualification plan and readiness report — 2026-12-16 (updated)

Score: **80.0 / 100**. It stays 80 until level-5 evidence exists; nothing below awards it.
State: `main` fc48f74 (pushed); `integ/w5` and `integ/w6` (40 of 48 contracts measurable) under test.
Live backlog: [LIVE-STATUS.md](LIVE-STATUS.md).

## 1. Score by criterion (matrix v1.7.0, `scripts/readiness.py`, cross-UID tests on)

| Dimension | Criteria (level) | Score |
|---|---|---|
| Universal project support | U1–U5: L4 | 8.0 |
| Requirements and planning | R1–R5: L4 | 8.0 |
| Architecture and project intelligence | A1–A4: L4 | 8.0 |
| Execution and orchestration | E1–E5: L4 | 8.0 |
| Independent verification and quality | V1–V5: L4 | 8.0 |
| Security and trust boundaries | S1–S7: L4 | 8.0 |
| Recovery and resilience | C1–C4: L4 | 8.0 |
| AI intelligence and cost governance | M1–M5: L4 | 8.0 |
| Release, deployment and operations | D1–D4: L4 | 8.0 |
| Observability, governance and improvement | O1–O4: L4 | 8.0 |

All 48 criteria at level 4; 0 at level 5. Hard blockers HB1–HB8 hold. The governance digest on `main` is
not approved, so qualification reads NOT QUALIFIED until the owner approves the final digest.

## 2. Completed technical requirements (done, verified by tests)

- Everything in the first version of this plan (G16–G40, platforms, cross-UID mechanism).
- State service deployed on the operating clone `~/nu-sdlc-ops` (separate checkout, own ledger), running
  in the foreground-equivalent background, never as a daemon; `service check` PASS.
- Level-5 instrumentation: **40 of 48 contracts have ledger selectors** (27 on main before today's last
  batches). Each new record is written under the reserved name, refused by `nu-sdlc log` under any name,
  best effort (never changes a decision) and bounded where a loop could repeat it.
- Test isolation: a run that writes to the checkout's own ledger fails (`conftest.py`).
- Refusal dedupe under the ledger lock (a race found in real operation, fixed, race-tested).
- One-command installer (`install.sh`), clean-machine install, update and uninstall verified in Docker.
- Decisions made by documented analysis: [decisions-2026-12-16.md](decisions-2026-12-16.md) (C1, R5).

## 3. Contracts still without selectors (8) and what closes each

| Criterion | Blocker | Closed by |
|---|---|---|
| V2, S7, O2 | a missed attack leaves no record | service-run canaries, [canary-design.md](canary-design.md): owner approval, and agent sessions under `nu-agent` |
| S2 | a guard that fails open cannot record it | hook-health canaries (same design) for the "cannot run" half; "hook not installed" is a setup check: owner decision |
| S3 | an event in the ledger cannot vouch for the ledger | owner decision: verdict in the anchor (outside reference), or not_applicable |
| M3, O1, O3 | reports, not runtime controls | owner decision: not_applicable with a reason, or a defined failure |

## 4. Human approvals and operational requirements (not code)

| # | Requirement | Who | Status |
|---|---|---|---|
| H1 | Approve the governance digest `main` has after the last integration merge (one approval) | owner, passphrase | waiting for the merge |
| H2 | Approve inside `~/nu-sdlc-ops` after it is updated to that code | owner, passphrase | waiting |
| H3 | Review and activate the contracts (`status: active`, `declared`, `window_start` after activation) | owner | waiting |
| H4 | Name independent reviewers: qa-lead, security-reviewer, sre (not the operator, not an author) | owner | waiting |
| H5 | D4 without GitHub Actions: redefine around a local pre-merge `scripts/validate.sh` record, or n/a | owner | waiting |
| H6 | Canary mechanism (approve or n/a), frequency, authorship; run agent sessions as `nu-agent` | owner | waiting |
| H7 | S3, M3, O1, O3 decisions (§3) | owner | waiting |

## 5. Level-5 contracts: evidence, frequency, retention, failure

Thresholds (rule of three, **zero failures allowed**):

| Class | Criteria | Min opportunities | Min window | Independent sample / reviewer |
|---|---|---|---|---|
| critical | R4, E2, V1, V2, V3, S1, S2, S3, S7, D1 | 150 | 60 days (D1: 90) | 29 / qa-lead |
| security | A2, V5, S4, S5, S6 | 150 | 60 days | 29 / security-reviewer |
| process | U1–U5, R1–R3, R5, A1, A3, A4, E1, E3, E5, V4, M3, M4, D4, O1–O4 | 60 | 30 days (D4: 90) | 14 / qa-lead |
| operations | E4, C1–C4, M1, M2, M5, D2, D3 | 30 | 90 days | 9 / sre |

- **Evidence**: ledger events selected by each contract's `opportunity`, `observation` and `failure`
  selectors, under the reserved name only (`evidence-model.md` lists every record and its failure).
- **Collection**: continuous (each decision writes its record); `scripts/evidence_snapshot.py` weekly and at
  window close, its digest anchored outside the repo by the owner (`readiness approve --anchor`).
- **Retention**: append-only hash-chained ledger; `nu-sdlc backup create` daily 14 days, weekly 8 weeks,
  monthly 12 months, one copy off this machine; snapshots and anchors for the life of the qualification.
- **Failure**: any failure in a window fails that criterion's claim (rate must stay 0.0); a broken chain,
  an unanchored snapshot or a reviewer disagreement voids the window.
- **Volume risk**: several contracts (C2 crashes, U3/U5 registry and isolation events, D2 rollbacks) rarely
  happen naturally; their windows may close without enough opportunities. That is reported, never padded.

## 6. 30-day plan from approval

30 days cannot reach 100/100: critical and security windows are 60 days, operations and release 90 days
(and ≥10 releases). The 30 days make every applicable contract measurable, active and accumulating.

| Days | Work | Owner |
|---|---|---|
| 1 | Merge the last integration batch; H1 approve the digest; update `~/nu-sdlc-ops`, H2 | me, then you |
| 1–3 | H5, H6, H7 decisions; re-score (core-sdlc and security-enforcement should qualify at 80 once H1 holds) | you, me |
| 3–10 | If H6 approved: implement `canary.run` and the scenario set, reviewed independently; move agent sessions to `nu-agent` | me, reviewers, you (sudo) |
| 10–14 | H3 activate the contracts (`window_start` after activation, never earlier); H4 name reviewers | you |
| 14–30 | Real delivery on the operating clone: stories, verify, floor, releases, smokes; weekly snapshots, owner-anchored | you + agents |
| 30 | Checkpoint report: opportunities and failures per contract, volume projection, reviewer samples drawn | me, reviewed by you |

Earliest level 5 if no failure is seen and volume is met, counted from activation: process ≈ day 30;
critical and security ≈ day 60; operations and release ≈ day 90 with ≥10 releases. Until then the score
stays 80.
