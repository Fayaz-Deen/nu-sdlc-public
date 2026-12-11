# Final engineering report — universal-platform pass, 2026-12-10

Branch `feature/phase1-oracle-and-enrollment`, now at `1ab4a29` (`9ba34d7` plus the fast-forwarded `run.sh` commit).
**Nothing committed or pushed by Claude**; every change below is in the working tree.

## 1. Original state versus now

Start: the audit's Phase 1 (fail-first checks, weakened-test guard, no work before enrollment), committed by the
owner as `9ba34d7` during this pass. Now, in addition: security commands by tier, flaky detection, usage and
budgets, `usage record-run` for the supervisor, lease fencing, per-project ledger identity, reworded-criterion detection, torn-line warning,
a computed readiness score. Details: `CURRENT-STATE.md`.

## 2. Architecture changes

No new state store and no second control plane. New code consumes or extends the CLI's own state:
`usage.py` (ledger events), `claims.heartbeat`. The supervisor is `scripts/run.sh` from another session (owner's
choice, 2026-12-10); this pass removed its own `nu_sdlc/supervisor.py`.
`UNIVERSAL-ARCHITECTURE.md`.

## 3. Universal project capabilities

Any git repository: `init`, `adopt`, `profile detect`. Two projects run side by side with separate state, claims and
ledger identity (`test_multi_project.py`). No NU-AURA code or assumption in the core. Detection still covers few
stacks (gap U4); a missing command is never a pass.

## 4. Implemented features (this pass)

| Feature | Files | Tests |
|---|---|---|
| `commands.sast`, `commands.deps`; required from async-review where `init` wrote `security_checks` | `profile.py`, `floor.py`, `cli.py`, `artifacts.py` | `test_floor.py` (4 new) |
| Flaky test: one re-run, `flaky` raises the tier | `floor.py` | `test_floor.py` (2 new) |
| `usage record` / `usage show`; unknown cost is not zero | `usage.py`, `cli.py` | `test_usage.py` (17 in all) |
| Budgets `budget.usd_total`, `budget.usd_per_story` (human-only); `next` stops | `profile.py`, `loop.py` | `test_usage.py` |
| Dashboard model-usage panel | `dashboard.py` | `test_dashboard.py` (1 new) |
| `usage record-run <log>`: provider usage from a session's own result line, for `run.sh` | `usage.py`, `cli.py` | `test_usage.py` (3 new) |
| `log --claimant`: renew lease, fence a lost lease | `claims.py`, `cli.py`, `run-parallel.md` | `test_parallel.py` (2 new) |
| Per-project ledger genesis (`ledger_id`) | `memory.py`, `cli.py` | `test_multi_project.py` (4) |
| Reworded criterion opens the human decision | `verify.py` | `test_adversarial_integrity.py` (1 new case) |
| `gate` warns on torn ledger lines | `cli.py` | `test_ledger_chain.py` (1 new) |
| Readiness score from tests | `scripts/readiness.py`, `docs/platform/readiness.json` | `test_readiness.py` (4) |

## 5–9. Security, verification, recovery, cost, CI/CD

See `SECURITY-AND-TRUST-BOUNDARY.md`, `ACCEPTANCE-VERIFICATION-STRATEGY.md`, `SELF-HEALING-AND-RECOVERY.md`,
`MODEL-AND-COST-GOVERNANCE.md`. CI/CD and deployment: unchanged in this pass. The CLI does not deploy; remote CI
is not read (gaps D3, D4).

## 10. Adversarial results

`ADVERSARIAL-TEST-RESULTS.md`: 20 of 30 scenarios fully covered, 10 partly, 0 not at all. Two real defects found
and fixed (cross-project replay, reworded criterion).

## 11. Readiness

`100-POINT-READINESS-MATRIX.md`, computed by `scripts/readiness.py`.

## 12. Remaining limitations

- Same OS user for agents and state: detection, not prevention (hard blocker HB3 fails on purpose).
- Usage is self-reported unless it comes from `usage record-run`; `usage record` is open to agents.
- No model routing by measured quality, one fallback model only, no deploy or smoke execution, no remote CI evidence, no
  codebase index or architecture rules engine, no SBOM.
- **Supervisor decision (owner, 2026-12-10): keep `scripts/run.sh`.** Merged into this branch as a fast-forward to
  `1ab4a29` (2026-12-11, at the owner's word). `run.sh` now calls `nu-sdlc usage record-run` after every session.
  The lease change on `claude/phase2-lease-heartbeat-89b9ea` (renew on every log) is not merged; it and this pass's
  `log --claimant` fencing both edit `cmd_log` and will need a small manual merge.
- Evals not run live (cost). No sustained-operations evidence, so no criterion is above level 4.

## 13. Files changed

Tracked files modified (code, tests, README, `run-parallel.md`, `validate.sh`, two eval cases: `signoff-refused.json`
sets `sast`/`deps` to null as the human, `stale-run-resumes-in-stage.json` re-chains from the project's genesis) and new: `nu_sdlc/usage.py`,
`scripts/readiness.py`, 3 test files (plus 2 tests added to `run.sh`'s `test_supervisor.py`, and one call added to `scripts/run.sh`), `docs/platform/` (12 docs and `readiness.json`). `docs/audit-2026-12-10/` was
already untracked.

## 14. Commits

None by Claude. The owner committed `9ba34d7` during the pass. At the owner's word the branch was fast-forwarded to
`1ab4a29` (another session's `run.sh` commit); `README.md` was stashed for the fast-forward and restored with no conflict.

## 15–16. Commands run and evidence

See "Test results" below. Scratch outputs are not kept in the repo.

## 17. Is 100/100 achieved?

No. **54.4 / 100**, and hard blocker HB3 fails: a process running as the same OS user can still append a
correctly linked ledger event. Only a separate OS user for the state (gap S5) closes it.

## Test results

All on the working tree, Python 3.13 venv with pytest 9.2, 2026-12-10/11.

| Check | How | Result |
|---|---|---|
| Full unit suite | one pytest process per test file, 14 at a time, agent environment variable unset | **2579 passed, 0 failed, 0 errors, 56 files** (before removing `supervisor.py` and its 6 tests) |
| After that change | the 8 files it touches (`test_usage.py` with 3 new tests, CLI, prompt-contract, hook, install, dashboard, doctor, readiness) | **950 passed, 0 failed** |
| After merging `run.sh` | `test_supervisor.py` (its 5 tests + 2 new for usage recording) | **7 passed, 0 failed** |
| `validate.sh` without its two full-suite runs | scan + gate, prompt/CLI/hook consistency, stale text, registry, fresh install + hard-gate end-to-end | **0 findings** |
| Scan and gate on this repo | `python3 -m nu_sdlc scan`, `gate` | PASS, PASS |
| Readiness | `python3 scripts/readiness.py` | **54.4 / 100**; 97 named tests pass, 1 missing on purpose (HB3) |

Not run: the suite with the agent environment variable set (validate.sh's second environment), live evals (paid),
any real `claude` session under `run.sh` (its tests use a fake `claude`).
