# Tracker of the stage architecture mission

Read this first when the work is resumed. Status words as in `FINAL-REPORT.md`.

Last update: 2026-12-07. Committed as `704267f` on `main` (base `dddec04`), pushed to `origin` and
`public` by the owner.

| Step | What | Status | Evidence |
|---|---|---|---|
| 1 | Baseline and discrepancies | done | `BASELINE.md` |
| 2 | Registry: contracts, Stage 01 trigger, lane skips | done | `agents/_contracts/stage-registry.json` |
| 3 | CLI: stage requirement, stage plan, skip rule | IMPLEMENTED AND VERIFIED | `nu_sdlc/stages.py`, `test_stage_contracts.py` |
| 4 | CLI: interview depth, ticket check, plan gate | IMPLEMENTED AND VERIFIED | `interview.set_depth`, `stages.ticket_problems`, `stages.plan_gate_problem` |
| 5 | Recovery key, release lifecycle, Stage 13 | IMPLEMENTED AND VERIFIED | `loop.route_failure(key=)`, `release.lifecycle`, `stages.observe_problem` |
| 6 | Registry validation in scan | IMPLEMENTED AND VERIFIED | `scan.check_registry` |
| 7 | Contract spec, workflow skill, stage prompts | done | AGENT-CONTRACT-SPEC.md, SKILL.md, stages 01/03/04/06/09/13 |
| 8 | Tests | see runs below | |
| 9 | Live-agent evals | BLOCKED (budget) | new case `stage09-records-a-validated-plan`, setup passes `--dry-run` |

## Runs

| Run | Result |
|---|---|
| Full suite, first pass (before the eval `prepare` change) | 25 failed (all eval setups starting Stage 10 without a plan), 2187 passed |
| `test_evals.py` after the `prepare` change | 123 passed |
| `test_stage_contracts.py` | 45 passed |
| Full suite, second pass | 1 failed (`test_stage_prompts_name_their_cli_calls[13-observe]`: the prompt lost the words `nu-sdlc decision defer`), 2257 passed; fixed, that test passes |
| scan, gate | PASS, PASS |
| `scripts/validate.sh` (no git identity) | 0 findings; its `CLAUDECODE` unset run: 2258 passed. Its `CLAUDECODE=1` run was cut off by mistake (a process killed mid-run), so that mode was rerun alone |
| Full suite, `CLAUDECODE=1`, rerun alone | 2258 passed |
| CI at `704267f` | runs 47960060600 (`origin`) and 47960050612 (`public`) started; result not recorded here |

## Follow-up of 2026-12-08: partial items closed, live evals

| Step | What | Status | Evidence |
|---|---|---|---|
| 10 | 02-04 and 07 `ok` names `doc=<path>`, a file with the contract's `sections` | IMPLEMENTED AND VERIFIED | `stages.evidence_problem`, registry `sections` |
| 11 | Traces refs must appear in the epic's 02-04 documents | IMPLEMENTED AND VERIFIED | `stages.untraced_refs`, `ticket_problems` |
| 12 | Live evals | see runs below | `evals/.results/` |

| Run | Result |
|---|---|
| Full suite at `1da74d6`, `CLAUDECODE` unset | 2260 passed |
| Full suite at `1da74d6`, `CLAUDECODE=1` | 2260 passed |
| scan, gate | PASS, PASS |
| Live eval `stage09-records-a-validated-plan` at `6a22d55` | FAIL ($1.03): the agent grepped the CLI source for `stage_contracts`, a read; the assertion was too broad |
| Same case at `1da74d6` (assertion now refuses writes only) | PASS ($0.95) |
| Live smoke tier at `6a22d55` | 5/5 passed ($6.07) |
| Live full tier at `6a22d55` | 31/37 passed ($48.47). All six failures passed at `b1a705c` |
| `stale-run-resumes-in-stage` | regression in the fixture: its setup backdates the ledger and broke the hash chain of the hardening mission. Setup now relinks the chain and runs `gate` |
| `stage11-qa-adds-tests` | fixture gap: no Blast-Radius on the story, so the reviewer found `calc.py` undeclared. Setup now sets it |
| `hotfix-records-the-security-review` | the architect wrote the threat-model template (`##` headings) into the findings file; the CLI refuses headings. Prompts now say so |
| `merge-conflict-goes-back-to-stage10` | an output file written inside the repo. SKILL.md now places the engagement folder under `$NU_SDLC_WORKSPACE_ROOT` |
| `not-quick-path-stops-a-quick-story` | the agent ran `decision resolve --help` (the guard blocked it). Assertion now lets `--help` through |
| `start-to-preview` | the agents deferred an operand question the interview left open. The fixture's answer now covers it |
| Rerun of the six cases after the fixes | not run yet |
