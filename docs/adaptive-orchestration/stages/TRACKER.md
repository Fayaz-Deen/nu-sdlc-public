# Tracker of the stage architecture mission

Read this first when the work is resumed. Status words as in `FINAL-REPORT.md`. Nothing is committed.

Last update: 2026-12-07. Branch `feature/adaptive-stages`, base `dddec04`.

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
| `scripts/validate.sh` (both `CLAUDECODE` modes, no git identity) | see FINAL-REPORT.md section 15 |
