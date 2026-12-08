# Baseline of the stage architecture mission

Recorded before any change of this mission. Branch `feature/adaptive-stages`, created from
`dddec04` (`fix/test-git-identity`: `origin/main` `1e1c8e8` plus the CI fix of the ledger-chain test).

## What existed

| Area | State at baseline |
|---|---|
| Registry | `agents/_contracts/stage-registry.json`: 7 phases, 14 stages (00 to 13), `specialist_routing` for 10, 11 and 12, `triggers` for every stage except 01, six workflows, five seats covering the 42 agents. Each stage's `gate` was free text that no code read |
| Stage 01 | `interview record/cover/confirm/close`; all eight areas had to be answered or covered; one depth for every request. Quick and hotfix epics exempt (`EXEMPT_ORIGINS`) |
| Lanes | The quick and hotfix origins were written three times: `artifacts.SHORT_PATH_ORIGINS`, `interview.EXEMPT_ORIGINS` (an alias) and `loop._LANES` (a separate tuple) |
| Stages 02 to 06 | No CLI check. `interview.log_problem` refused `02-brd started` before `interview close` and refused 02 to 06 for a lane epic |
| Stage 05 | `nu-sdlc tier` raises a tier and refuses to lower it; `tier-gate` and the gate check it |
| Stage 06 | No ticket check. `nu-sdlc depends` refused an unknown story and a cycle at write time |
| Stage 08 | `Blast-Radius` declared by the architect; `release.coverage_problems` compares it with the files actually changed |
| Stage 09 | `nu-sdlc graph` validated an execution graph (structure, capability, risk, mandatory tests and reviews, independence, ownership) but nothing waited for it: `next`, `log` and the gate never read it |
| Stage 10 | Bounded retries through `nu-sdlc route`; `reassess` before the last retry; strategy by failure category |
| Stage 11 | `verify run` binds results to a commit; reviews checked for independence, freshness and full coverage; security review required by `security_review_required` |
| Stage 12 | Repo-wide `status.completion`: RELEASE_READY, RELEASED (a human's `release record`), FAILED. No in-progress state, no rollback record |
| Stage 13 | `log 13-observe` accepted any note; no severity, no human decision |
| Skips | No `skipped` outcome; a stage that did not run left no record |
| Decisions | `decision decide` refused a decision `route` raised; nothing else was human-only |
| Scan | Checked agent files, the seat table against the spec, `decision decide` ownership, eval coverage. No check of the registry itself |
| Tests | CI baseline of record: 2212 passed at `dddec04` (see the hardening `FINAL-REPORT.md`) |

## Discrepancies found

1. No trigger for `01-clarify`: a failed interview had no route.
2. Stage gates were prose; the CLI enforced none of the per-stage contracts except the interview close.
3. The validated execution graph was advisory: Stage 10 could start without it.
4. No way to record that a stage was skipped, or why.
5. Lane origins defined in two independent places.
6. No Stage 06 ticket check: orphan stories, missing acceptance criteria, missing file scope and missing traceability went through.
7. Conditional specialists (accessibility for UI, API contract for a public API, compliance for PII, rollback analysis for a migration, threat model for auth) were prompt-only.
8. No release lifecycle beyond ready, released and failed; no rollback record.
9. Stage 13 findings had no severity and did not reach a human.
10. A duplicate `route` call (a crash and a re-run) counted a second attempt.
11. Nothing checked the registry itself for unknown agents, missing triggers, bad retry numbers or seat overlaps.
