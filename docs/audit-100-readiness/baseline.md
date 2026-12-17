# Baseline (Phase 0)

Recorded 2026-12-11. Everything below was executed or read in this audit; nothing is carried over from
earlier reports without re-running it.

## 1. Commit and branch

- `origin/main` = `01035e8` (Merge PR #44). Its code is identical to `2f92775`. The only files that differ
  are `docs/platform/MULTI-AGENT-PLAN.md` and `docs/platform/NEXT-SESSION-HANDOVER.md`.
- The audit works on a local branch `audit/100-readiness`, created from `01035e8`. Nothing is committed or
  pushed.

## 2. Working tree

At the start: clean except for two untracked items. `docs/audit-2026-12-10/` is the owner's earlier audit,
untouched. `docs/platform/READINESS-TO-100-REVIEW.md` is the brief written for an outside review, not
committed.

## 3. Test results (executed)

- **Full suite:** 2,804 passed, 0 failed, 0 errors. Run on a snapshot of `01035e8` in 8 parallel pytest
  shards with Python 3.13.12 on macOS (Darwin 27.0.0, arm64).

  | Shard | Passed |
  |---|---|
  | 0 | 696 |
  | 1 | 304 |
  | 2 | 76 |
  | 3 | 606 |
  | 4 | 317 |
  | 5 | 272 |
  | 6 | 267 |
  | 7 | 266 |

  The command is in `test-results.md`.
- **Readiness tests:** `scripts/readiness.py` on `01035e8` ran the 193 tests the matrix names: 192 passed,
  0 failed, 1 missing (`test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected`, which
  does not exist).
- **Not run in this audit:**
  - Python 3.10 to 3.12;
  - Linux;
  - Windows;
  - `scripts/adversarial.sh` (last run in the mission session: 15/15);
  - `scripts/validate.sh`;
  - live evals.

## 4. Score and calculation

`points per dimension = 10 x mean(level) / 5`, rounded to 0.1, summed.

| Dimension | Levels | Mean | Points |
|---|---|---|---|
| Universal project support | U1-U5 = 4 | 4.0 | 8.0 |
| Requirements and planning | R1-R5 = 4 | 4.0 | 8.0 |
| Architecture and project intelligence | A1-A4 = 4 | 4.0 | 8.0 |
| Execution and orchestration | E1-E5 = 4 | 4.0 | 8.0 |
| Independent verification and quality | V1-V5 = 4 | 4.0 | 8.0 |
| Security and trust boundaries | S1-S4 = 4, **S5 = 1**, S6-S7 = 4 | 3.57 | 7.1 (7.143) |
| Recovery and resilience | C1-C4 = 4 | 4.0 | 8.0 |
| AI intelligence and cost governance | M1-M5 = 4 | 4.0 | 8.0 |
| Release, deployment and operations | D1-D2 = 4, **D3 = 2**, **D4 = 2** | 3.0 | 6.0 |
| Observability, governance and improvement | O1-O4 = 4 | 4.0 | 8.0 |
| **Total** | 48 criteria: 45 at L4, 2 at L2, 1 at L1, 0 at L5 | | **77.1** (77.14 unrounded) |

The historical claim of 77.1, 45 at level 4, S5 = 1, D3 = D4 = 2 and 2,804 tests is confirmed.

## 5. Criteria and evidence

Each criterion's evidence is the pytest node ids under `tests` and `adversarial` in
`docs/platform/readiness.json` v1.3.0.

- **Below level 4:**
  - **S5 (level 1, `designed`):** no code and no tests.
  - **D3 (level 2, `partial`):** 4 tests and 2 adversarial tests pass; it is capped by its state.
  - **D4 (level 2, `partial`):** 2 tests and 1 adversarial test pass; it is capped by its state.
- **Thin evidence:** several level-4 criteria rest on a single adversarial test (A1, A2, V3, E5, C3).
  See `gap-register.md` G19.
- **Not recorded for any criterion:** reviewer, provenance, last-verified date. See G11.

## 6. Hard blockers (executed)

| Blocker | Result | Tests |
|---|---|---|
| HB1 An agent cannot authorize its own delivery | holds | 2 |
| HB2 Acceptance checks cannot be weakened silently | holds | 2 |
| **HB3 Authoritative state cannot be modified by an untrusted worker** | **fails** | 1 of 2 missing |
| HB4 Cross-project isolation holds | holds | 1 |
| HB5 Mandatory security controls fail closed | holds | 1 |
| HB6 Evidence cannot be replayed against another commit | holds | 1 |
| HB7 Required approvals cannot be bypassed silently | holds | 1 |
| HB8 An unattended supervisor recovers safely | holds | 2 |

A blocker that "holds" means its named tests pass. HB4 to HB7 rest on one test each, which is narrow
evidence for a whole security property (G20).

## 7. Known security limitations [Fact: code and docs]

- **Same-user forgery.** Any process of the user can append a correctly linked ledger event. The
  passing test `test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain` demonstrates
  this.
- **Rollback.** A truncated ledger tail is not detected by the chain. Only a human audit checkpoint
  outside the repository sees it.
- **Human authorization.** Before any human enrolls, an agent can enroll itself. A forged authorization
  passes the gate until `nu-sdlc human audit` runs. The passphrase can be guessed offline from the
  store (PBKDF2 slows this, it does not stop it).
- **Self-modification.** Agents can edit the CLI, guard and hooks, because they run as the same user.
- **Agent-authored checks.** Verify and floor commands are written by the agent. The CLI can bind a
  result to a commit; it cannot judge whether the check is meaningful.
- **Forgeable CI evidence.** Commit statuses count as CI evidence, and any token with write access can
  post them.
- **Hooks.** The guard hook is a seatbelt, not a boundary.

## 8. Implemented vs planned

**Implemented** (with tests): everything at level 4 above, including:

- signed policy;
- acceptance freeze;
- SBOM;
- smoke hold;
- O4 eval gate (fake runners only);
- the nine attack-test fixes;
- the history-scan fix.

**Planned only:**

- S5 state service;
- runtime adapters (Codex, Gemini, Hermes);
- Windows support;
- a level-5 evidence system;
- mutation testing;
- backup and restore;
- alerting.

## 9. Unsupported runtime and OS combinations

See `runtime-compatibility.md`:

- **Runtimes.** Only Claude Code is integrated, and even it lacks an adapter or a live lifecycle test.
  Codex, Gemini CLI and Hermes are unsupported.
- **Operating systems.** Windows is unsupported. Linux is unverified in this audit.
