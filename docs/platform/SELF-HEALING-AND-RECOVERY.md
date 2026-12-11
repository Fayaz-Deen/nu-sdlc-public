# Self-healing and recovery

## Failure routing (`nu-sdlc route <stage> <story> --category <c> [--key <k>]`)

`loop.FAILURE_STRATEGY` maps a category to an agent and a strategy:

| Category | Strategy | Agent |
|---|---|---|
| requirements | escalate to a human at once | — |
| authorization | stop, ask a human | — |
| architecture | reassess | nu-architect |
| implementation | retry | stage owner |
| test-defect | investigate the test | nu-qa-automation-engineer |
| environment, tool | repair the environment | nu-environment-engineer |
| dependency | replan | nu-architect |
| integration | integrate one at a time | nu-integrator |
| security | security review | nu-appsec-engineer |
| insufficient-evidence | re-verify | nu-qa-reviewer |

Bounds: `triggers[stage].max_retries` in `stage-registry.json`. The last retry is preceded by a reassess. The same
category twice in a row changes strategy. At the bound the story goes to Blocked and a decision waits for a human.
`--key` makes a route idempotent. An agent cannot reset the count by logging. Tests: `test_recovery.py`,
`test_recovery_strategy.py`, `test_loop.py`.

## Crash recovery

- Ledger writes are one fsynced line under a lock; a torn last line is skipped, reported by `gate`, and the next
  event links past it.
- A stage left at `started` is a stale run; `next` returns it with `stale: true` and `resume_at`.
- A lease expires (`claim_ttl_minutes`); the story returns to the pool. A restart under the same claimant gets its
  stories back. `log --claimant <name>` renews the lease and is refused once the lease expired or moved, so a
  late worker cannot write over the new holder's work.
- A merge conflict routes a Verified story back to Stage 10 and clears its verified lines.
- Flaky tests: one re-run; a pass is recorded as `flaky` and raises the tier, never as `pass`.

## Provider limits (`scripts/run.sh`)

At a usage limit on the default model the next launch uses the fallback model until the reset; refused on the
fallback too, it sleeps until the reset (at most 8 hours). A run that does not count is not counted. Five runs in a
row that die within 120 s end the supervisor. A story keeps its lease, so a restart with the same run id resumes it.

## Missing

- No fallback beyond one model, and no detection of a provider outage that answers slowly rather than failing.
- A human can reset a retry count repeatedly; no global cap across resets.
