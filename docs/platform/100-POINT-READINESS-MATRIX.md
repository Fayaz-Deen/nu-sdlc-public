# 100-point readiness matrix

Computed by `python3 scripts/readiness.py` from `docs/platform/readiness.json` v1.0.0 on 2026-12-11, on the
uncommitted tree over `1ab4a29`. Re-run the script to reproduce; do not edit the numbers here by hand.

Levels: 0 missing, 1 designed, 2 built but not shown by a passing named test, 3 named tests pass, 4 adversarial
tests also pass, 5 sustained-operations evidence (none exists, so nothing is above 4). Points per dimension =
10 x mean level / 5.

**Total: 54.4 / 100. 100/100 denied by: HB3, score below 100.**

| Dimension | Points | Mean level |
|---|---:|---:|
| Universal project support | 4.8 | 2.4 |
| Requirements and planning | 6.8 | 3.4 |
| Architecture and project intelligence | 4.0 | 2.0 |
| Execution and orchestration | 7.2 | 3.6 |
| Independent verification and quality | 6.0 | 3.0 |
| Security and trust boundaries | 5.3 | 2.67 |
| Recovery and resilience | 7.0 | 3.5 |
| AI intelligence and cost governance | 4.8 | 2.4 |
| Release, deployment and operations | 3.0 | 1.5 |
| Observability, governance and continuous improvement | 5.5 | 2.75 |

Named tests: 97 passed, 0 failed, 1 missing.

## Hard blockers

| Id | Blocker | Holds |
|---|---|---|
| HB1 | An agent cannot authorize its own delivery | yes |
| HB2 | Acceptance checks cannot be weakened silently | yes |
| HB3 | Authoritative state cannot be modified by an untrusted worker | NO: `nu_sdlc/tests/test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected` |
| HB4 | Cross-project isolation holds | yes |
| HB5 | Mandatory security controls fail closed | yes |
| HB6 | Evidence cannot be replayed against another commit | yes |
| HB7 | Required approvals cannot be bypassed silently | yes |
| HB8 | An unattended supervisor recovers safely | yes |

HB3 fails on purpose: its second test names behaviour that does not exist. The ledger chain has no secret, so a
process running as the same OS user can append a correctly linked event. Only a separate OS user for the state
(gap S5) can make it hold.

## Criteria

| Id | Criterion | Level | Why |
|---|---|---:|---|
| U1 | Register any git repo: init writes per-repo state, adopt inventories stack, tests, docs, CI | 3 | tested |
| U2 | Project profile detected from manifests, never by running anything; a missing command is not a pass | 3 | tested |
| U3 | Multi-project isolation: separate state, claims, ledger chain identity; no cross-project acts | 4 | adversarial tests pass; no sustained-operations evidence |
| U4 | Detection beyond Makefile, package.json, pyproject, Cargo, go.mod (Gradle, Maven lint, .NET, IaC, mobile) | 2 | no named test |
| U5 | Cross-repo project registry with per-project credentials | 0 | missing |
| R1 | Interview with bounded questions; read-back closes it; quick-lane fit record | 3 | tested |
| R2 | Stage contracts: BRD, PRD, FRD trace back; every stage has a contract | 3 | tested |
| R3 | Execution graph validated against policy (risk, capability, reviews, path overlap) | 4 | adversarial tests pass; no sustained-operations evidence |
| R4 | Acceptance contract frozen before work: a changed Verify line goes to a human | 4 | adversarial tests pass; no sustained-operations evidence |
| R5 | AC prose change (Verify line unchanged) goes to a human | 3 | tested |
| A1 | Blast-Radius declared and measured; undeclared paths refused at release; late overlaps fail the floor | 4 | adversarial tests pass; no sustained-operations evidence |
| A2 | Sensitive paths raise the tier; tier never lowers | 3 | tested |
| A3 | Incremental codebase index (imports, test map, dependents) with freshness | 0 | missing |
| A4 | Architecture rules engine (module boundaries, cycles, unapproved deps, ADR required) | 1 | designed |
| E1 | One authoritative next/plan from CLI state; exit codes for stop reasons | 3 | tested |
| E2 | Claims with leases; no double claim under real concurrency; expiry frees work | 4 | adversarial tests pass; no sustained-operations evidence |
| E3 | Parallel groups never share paths; merges serialised by a lease | 3 | tested |
| E4 | Supervisor scripts/run.sh drives next and launches sessions, owning no state | 4 | adversarial tests pass; no sustained-operations evidence |
| E5 | Fencing of late writes from a worker whose lease expired; log renews the lease | 4 | adversarial tests pass; no sustained-operations evidence |
| V1 | Verify floor on the exact commit; evidence bound to commit and commands; stale evidence refused | 4 | adversarial tests pass; no sustained-operations evidence |
| V2 | Test-guard: deleted, skipped, weakened tests and checks that pass without the change raise the tier | 4 | adversarial tests pass; no sustained-operations evidence |
| V3 | Independent code review by another seat; self review refused | 4 | adversarial tests pass; no sustained-operations evidence |
| V4 | Flaky test detection raises the tier and is never a pass | 3 | tested |
| V5 | Reviewer identity bound to a recorded agent run (not a typed name); mutation testing | 0 | missing |
| S1 | Human-only actions need a terminal and passphrase; agent process refused | 4 | adversarial tests pass; no sustained-operations evidence |
| S2 | Guard hook fails closed when it cannot run | 4 | adversarial tests pass; no sustained-operations evidence |
| S3 | Hash-chained ledger; edits, deletions, reorders fail the gate | 4 | adversarial tests pass; no sustained-operations evidence |
| S4 | Secrets scan and SAST/dependency commands required from async-review | 3 | tested |
| S5 | OS-level separation: CLI and state under another OS user, so an agent cannot rewrite the whole chain | 1 | designed |
| S6 | SBOM, licence and provenance evidence | 0 | missing |
| C1 | Failure classification picks the recovery strategy; bounded retries; exhaustion blocks and asks a human | 4 | adversarial tests pass; no sustained-operations evidence |
| C2 | Crash safety: torn ledger lines reported and survived; stale runs resume | 4 | adversarial tests pass; no sustained-operations evidence |
| C3 | Merge conflict routes the story back to Stage 10 | 3 | tested |
| C4 | Provider usage limit: fallback model, then sleep until reset; fast deaths give up (run.sh) | 3 | tested |
| M1 | Usage record per run (model, tokens, cost, source); unknown cost is not zero | 4 | adversarial tests pass; no sustained-operations evidence |
| M2 | Budgets (total, per story) stop next for a human; human-only to raise | 4 | adversarial tests pass; no sustained-operations evidence |
| M3 | Agent performance from the ledger (first-pass rate, failures by category) | 2 | no named test |
| M4 | Provider-independent model registry and routing by measured quality and cost | 0 | missing |
| M5 | Usage from provider data: `usage record-run` reads the session's own result line; `usage record` stays open to agents | 2 | partial: capped at 2 |
| D1 | Release gate: floor on tip, review, sign-off for hard-gate; Released only from a human record | 4 | adversarial tests pass; no sustained-operations evidence |
| D2 | Rollback is a human-only record, never confused with an executed rollback | 2 | partial: capped at 2 |
| D3 | Deployment execution, smoke tests and health checks against an environment | 0 | missing |
| D4 | Remote CI status as release evidence; server-side branch protection | 0 | missing |
| O1 | Dashboard from CLI state only; escapes text; loads nothing | 3 | tested |
| O2 | Gate: one command checks every invariant, names torn lines | 3 | tested |
| O3 | Readiness score computed from tests, reproducible | 3 | tested |
| O4 | Evals as a gated release check with repeat runs and pass rates | 2 | no named test |

## Known limits of the framework

- A criterion's `state` and its test list are the matrix author's claim; the script checks only that the named
  tests exist and pass. A reviewer should read the named tests.
- Unknown or unbuilt capabilities count 0 or 2, never more. No criterion is marked n/a.
- Weighting is equal across criteria inside a dimension, as the mission's equal dimension weights.
