# 100-point readiness matrix

Computed by `python3 scripts/readiness.py` from `docs/platform/readiness.json` v1.3.0 on 2026-12-11, on local branch `feat/adversarial-and-eval-gate` at `e152b9c`. Re-run the script to reproduce; do not edit the numbers here by hand.

Levels: 0 missing, 1 designed, 2 built but not shown by a passing named test (or `partial`), 3 named tests pass, 4 adversarial tests also pass, 5 sustained-operations evidence (none exists, so nothing is above 4). Points per dimension = 10 x mean level / 5. The ceiling without sustained evidence is therefore 80.

**Total: 77.1 / 100. 100/100 denied by: HB3, score below 100.**

| Dimension | Points | Mean level |
|---|---:|---:|
| Universal project support | 8.0 | 4.0 |
| Requirements and planning | 8.0 | 4.0 |
| Architecture and project intelligence | 8.0 | 4.0 |
| Execution and orchestration | 8.0 | 4.0 |
| Independent verification and quality | 8.0 | 4.0 |
| Security and trust boundaries | 7.1 | 3.57 |
| Recovery and resilience | 8.0 | 4.0 |
| AI intelligence and cost governance | 8.0 | 4.0 |
| Release, deployment and operations | 6.0 | 3.0 |
| Observability, governance and continuous improvement | 8.0 | 4.0 |

Named tests: 192 passed, 0 failed, 1 missing.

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

HB3 fails on purpose: its second test names behaviour that does not exist. The ledger chain has no secret, so a process running as the same OS user can append a correctly linked event. Only a separate OS user for the state (gap S5, an owner decision that needs sudo) can make it hold.

## Criteria

| Id | Criterion | Level | Why |
|---|---|---:|---|
| U1 | Register any git repo: init writes per-repo state, adopt inventories stack, tests, docs, CI | 4 | adversarial tests pass; no sustained-operations evidence |
| U2 | Project profile detected from manifests, never by running anything; a missing command is not a pass | 4 | adversarial tests pass; no sustained-operations evidence |
| U3 | Multi-project isolation: separate state, claims, ledger chain identity; no cross-project acts | 4 | adversarial tests pass; no sustained-operations evidence |
| U4 | Detection beyond Makefile, package.json, pyproject, Cargo, go.mod: Maven, Gradle (Android), .NET, Terraform, Flutter, SwiftPM, pnpm/yarn/bun; build and licence check keys | 4 | adversarial tests pass; no sustained-operations evidence |
| U5 | Machine-wide project registry: names and paths only, identity by ledger id, a replaced project is reported, never shown under the old name (no credential store: each project's commands read their own environment) | 4 | adversarial tests pass; no sustained-operations evidence |
| R1 | Interview with bounded questions; read-back closes it; quick-lane fit record | 4 | adversarial tests pass; no sustained-operations evidence |
| R2 | Stage contracts: BRD, PRD, FRD trace back; every stage has a contract | 4 | adversarial tests pass; no sustained-operations evidence |
| R3 | Execution graph validated against policy (risk, capability, reviews, path overlap) | 4 | adversarial tests pass; no sustained-operations evidence |
| R4 | Acceptance contract frozen when Stage 10 starts (branch start) and after each run: a changed Verify line or reworded criterion goes to a human | 4 | adversarial tests pass; no sustained-operations evidence |
| R5 | AC prose change (Verify line unchanged) goes to a human | 4 | adversarial tests pass; no sustained-operations evidence |
| A1 | Blast-Radius declared and measured; undeclared paths refused at release; late overlaps fail the floor | 4 | adversarial tests pass; no sustained-operations evidence |
| A2 | Sensitive paths raise the tier; tier never lowers | 4 | adversarial tests pass; no sustained-operations evidence |
| A3 | Incremental codebase index (imports, test map, dependents) with freshness | 4 | adversarial tests pass; no sustained-operations evidence |
| A4 | Architecture rules read from the code: forbidden imports and import cycles through changed files fail the floor; a new dependency in a changed manifest raises the story to async-review | 4 | adversarial tests pass; no sustained-operations evidence |
| E1 | One authoritative next/plan from CLI state; exit codes for stop reasons | 4 | adversarial tests pass; no sustained-operations evidence |
| E2 | Claims with leases; no double claim under real concurrency; expiry frees work | 4 | adversarial tests pass; no sustained-operations evidence |
| E3 | Parallel groups never share paths; merges serialised by a lease | 4 | adversarial tests pass; no sustained-operations evidence |
| E4 | Supervisor scripts/run.sh drives next and launches sessions, owning no state | 4 | adversarial tests pass; no sustained-operations evidence |
| E5 | Fencing of late writes from a worker whose lease expired; log renews the lease | 4 | adversarial tests pass; no sustained-operations evidence |
| V1 | Verify floor on the exact commit; evidence bound to commit and commands; stale evidence refused | 4 | adversarial tests pass; no sustained-operations evidence |
| V2 | Test-guard: deleted, skipped, weakened tests and checks that pass without the change raise the tier | 4 | adversarial tests pass; no sustained-operations evidence |
| V3 | Independent code review by another seat; self review refused | 4 | adversarial tests pass; no sustained-operations evidence |
| V4 | Flaky test detection raises the tier and is never a pass | 4 | adversarial tests pass; no sustained-operations evidence |
| V5 | Reviewer identity bound to a recorded agent run (not a typed name) | 4 | adversarial tests pass; no sustained-operations evidence |
| S1 | Human-only actions need a terminal and passphrase; agent process refused | 4 | adversarial tests pass; no sustained-operations evidence |
| S2 | Guard hook fails closed when it cannot run | 4 | adversarial tests pass; no sustained-operations evidence |
| S3 | Hash-chained ledger; edits, deletions, reorders fail the gate | 4 | adversarial tests pass; no sustained-operations evidence |
| S4 | Secrets scan and SAST/dependency commands required from async-review | 4 | adversarial tests pass; no sustained-operations evidence |
| S5 | OS-level separation: CLI and state under another OS user, so an agent cannot rewrite the whole chain | 1 | designed |
| S6 | Licence-policy check key (commands.license) the floor runs and security_checks may require; an SBOM per recorded release (release.sbom, CycloneDX or SPDX) kept with its sha256, tag and commit in the ledger, and the gate fails a changed or missing SBOM | 4 | adversarial tests pass; no sustained-operations evidence |
| S7 | Verification policy (config.json) held to the policy a human last recorded; a scripted edit that weakens a check fails the gate | 4 | adversarial tests pass; no sustained-operations evidence |
| C1 | Failure classification picks the recovery strategy; bounded retries; exhaustion blocks and asks a human | 4 | adversarial tests pass; no sustained-operations evidence |
| C2 | Crash safety: torn ledger lines reported and survived; stale runs resume | 4 | adversarial tests pass; no sustained-operations evidence |
| C3 | Merge conflict routes the story back to Stage 10 | 4 | adversarial tests pass; no sustained-operations evidence |
| C4 | Provider usage limit: fallback model, then sleep until reset; fast deaths give up (run.sh) | 4 | adversarial tests pass; no sustained-operations evidence |
| M1 | Usage record per run (model, tokens, cost, source); unknown cost is not zero | 4 | adversarial tests pass; no sustained-operations evidence |
| M2 | Budgets (total, per story) stop next for a human; human-only to raise | 4 | adversarial tests pass; no sustained-operations evidence |
| M3 | Agent performance from the ledger (first-pass rate, failures by category) | 4 | adversarial tests pass; no sustained-operations evidence |
| M4 | Provider-independent model classes from tier, size and retry; a human maps each to a provider model; `usage suggest-models` suggests the map from measured rework and cost (a human applies it) | 4 | adversarial tests pass; no sustained-operations evidence |
| M5 | Usage from provider data: record-run reads a supervisor session log only; an agent cannot write source provider; spend split by source | 4 | adversarial tests pass; no sustained-operations evidence |
| D1 | Release gate: floor on tip, review, sign-off for hard-gate; Released only from a human record | 4 | adversarial tests pass; no sustained-operations evidence |
| D2 | Rollback is a human-only record that says it reverts nothing; verified only by a passing smoke of the release rolled back to | 4 | adversarial tests pass; no sustained-operations evidence |
| D3 | Post-deploy smoke against a named environment after a human deploys; a failure turns RELEASED into RELEASE_FAILED and holds all but hotfix work (nu-sdlc runs no deploy itself) | 2 | partial: capped at 2 |
| D4 | Remote CI status at the PR head as evidence for Done (server-side branch protection is the owner's GitHub setting, not checked here) | 2 | partial: capped at 2 |
| O1 | Dashboard from CLI state only; escapes text; loads nothing | 4 | adversarial tests pass; no sustained-operations evidence |
| O2 | Gate: one command checks every invariant, names torn lines | 4 | adversarial tests pass; no sustained-operations evidence |
| O3 | Readiness score computed from tests, reproducible | 4 | adversarial tests pass; no sustained-operations evidence |
| O4 | Evals as a gated release check with repeat runs and pass rates | 4 | adversarial tests pass; no sustained-operations evidence |

## Known limits of the framework

- A criterion's `state` and its test list are the matrix author's claim; the script checks only that the named tests exist and pass. A reviewer should read the named tests.
- Unknown or unbuilt capabilities count 0 or 2, never more. No criterion is marked n/a.
- Weighting is equal across criteria inside a dimension, as the mission's equal dimension weights.
