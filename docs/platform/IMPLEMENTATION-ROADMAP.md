# Implementation roadmap

Continues `docs/audit-2026-12-10/IMPLEMENTATION-ROADMAP.md`. Done items keep their audit numbers.

## Done

| Item | Where | Commit |
|---|---|---|
| 1.1 checks must fail first, 1.2 weakened tests, 1.3 no work before enrollment | `floor.py`, `cli.py` | `9ba34d7` |
| 3.2 security commands by tier (`commands.sast`, `commands.deps`) | `floor.missing_security_checks`, `profile.py` | uncommitted |
| 4.1 flaky test re-run raises the tier | `floor._run_checks` | uncommitted |
| 4.4 (R8) gate names torn ledger lines | `cli.cmd_gate` | uncommitted |
| 5.1 usage record, 5.2 budgets stop `next` | `usage.py`, `loop.py`, `profile.py` | uncommitted |
| New: per-project ledger genesis (cross-project replay) | `memory._genesis`, `cli.cmd_init` | uncommitted |
| New: readiness score computed from tests | `scripts/readiness.py`, `docs/platform/readiness.json` | uncommitted |
| New: dashboard model-usage panel | `dashboard.py` | uncommitted |
| 2.1 supervisor | `scripts/run.sh` (other session), now calls `usage record-run` | `1ab4a29` + uncommitted |
| 5.1 provider usage from a session log | `usage record-run` | uncommitted |
| New: a reworded criterion goes to a human like a changed Verify line | `verify._guard_changed_checks` | uncommitted |
| 2.4 lease heartbeat and fencing: `log --claimant` renews, or refuses a lost lease | `claims.heartbeat`, `cli.cmd_log`, `run-parallel.md` | uncommitted |

## Next, in order

1. **V5 reviewer run identity (M).** Audit 3.1.
2. **One supervised live trial of `run.sh`** on the sample app at a small `budget.usd_total`.
3. **A3 codebase index (M)**, then **A4 architecture rules (M)**.
4. **D3 smoke evidence (M)**, **D4 CI evidence (M)**.
5. **S5 separate OS user (L).** The only change that turns detection into prevention.

Each step: tests first, then `scripts/validate.sh`, then `python3 scripts/readiness.py`.
