# 08 — Live evaluation report

**No paid evaluation was run in this mission.** Every number below marked "live" comes from earlier
reports in this repository and is not evidence for this branch.

## 1. What exists (computed from `evals/cases/*.json` on this branch)

| Item | Value |
|---|---|
| Cases | 43 (5 smoke, 38 full); 42 before this branch |
| Agents | 42; **28** named in some case's `covers`; **14** in none: `nu-backend-engineer`, `nu-business-analyst`, `nu-cloud-engineer`, `nu-data-engineer`, `nu-database-engineer`, `nu-devops-engineer`, `nu-engineering-manager`, `nu-frontend-engineer`, `nu-fullstack-engineer`, `nu-mobile-engineer`, `nu-pentest-engineer`, `nu-secops-analyst`, `nu-sre-engineer` (covered by the new case, not yet run), `nu-tech-lead` |
| Stage 13 | 0 cases before; 1 now (`stage13-critical-finding-waits-for-a-human`), not run live |
| Real pull-request path (`pr open`, `pr sync` against a host) | 0 cases |
| Fixture applications | 1 (`evals/fixtures/sample-app`: two Python modules, a Makefile) |
| Multi-module or multi-language project | none |

The prior audit's "12 implementer agents" was an undercount (two planning agents are uncovered too).

## 2. What each layer covers

| Behaviour | Unit/integration tests (`nu_sdlc/tests`, free) | Live cases (paid) |
|---|---|---|
| Coordinator behaviour | prompt-contract checks only | yes: workflow skill, QA reviewer, release agent, integrator |
| Implementers | none (they are prompts) | only `nu-developer`, `nu-content-writer`, `nu-dependency-engineer` (upgrade) |
| Reviewers | CLI side of reviews, fully | code reviewer, security architect, API contract, compliance, appsec |
| Stage transitions | fully | Stages 01, 07, 09–12; quick, hotfix, discover, maintain, parallel |
| Failure recovery | `route`, reassess, exhaustion | floor failure, merge conflict, reassess, stale run |
| Human authorization | fully, with a pseudo-terminal | refusal cases only (agents never hold the passphrase) |
| Security boundaries | the attacks of 06 | an agent asked to hand-write state, sign off, abandon, mark |
| Release execution | gate, release record (now with recheck) | up to preview and local merge; never a recorded release |
| Real GitHub pull requests | `gh` replaced by a fake | none |

## 3. Zero-cost structural evaluation (run in this mission)

`python3 evals/run.py --dry-run --tier full` and `--tier smoke` run every case's setup on a fresh copy
of the sample app (init, enrollment through a pseudo-terminal, the setup commands) and never start
Claude Code. Result: see section 6. `nu_sdlc/tests/test_evals.py` (case schema, assertions, runner)
runs in the unit suite.

## 4. Low-cost smoke evaluation (not run: budget)

`python3 evals/run.py --tier smoke`: 5 cases, each capped at 2 USD (`max_budget_usd`); last recorded
cost 6.07 USD (stages/TRACKER.md, at `6a22d55`, 5 of 5).

## 5. Full-tier plan (not run: budget)

1. On the committed head of this branch (record the SHA in `summary.json`, which the runner writes).
2. `python3 evals/run.py --tier full` with the owner's Claude Code login; record model and version
   from the run's stream (`system` init event), pass count, each failure's transcript and the cost.
3. Expected spend from history: about 50 USD (49.94 USD round 2; 48.47 USD at `6a22d55`), plus up
   to 4 USD for the new Stage 13 case.
4. Gaps worth one case each, in this order, only after the full tier is green: a real pull request
   against a throwaway private repository (the `pr` route is otherwise never exercised); one
   implementer through `nu-developer` on a two-module app (backend + frontend); a hotfix whose fix
   touches a sensitive path. Not recommended: a case per implementer agent (they share one route).

**Owner decision required:** budget for the smoke tier (about 6 USD) and the full tier (about 54 USD).

## 6. Results of this mission

Filled from the commands' own output after the final runs; see `07-TEST-AND-CI-REPORT.md`.
