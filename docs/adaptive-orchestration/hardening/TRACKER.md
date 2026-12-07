# Tracker of the hardening mission

Read this first when the work is resumed. Status words: `implemented and verified` (code and
deterministic tests pass in this checkout), `implemented, unverified`, `partial`, `prompt-only`,
`not implemented`, `blocked`. "Verified" here never means a live-agent eval passed. Nothing in this
mission is committed or pushed: the owner did not authorize a commit.

Last update: 2026-12-07. Branch `main`, HEAD `8a1d537` plus uncommitted changes (see `FINAL-REPORT.md`
section 16).

## Baseline (recorded before any change)

| Item | Value |
|---|---|
| HEAD | `8a1d5375c03d4791d99c13876087ddcd97354cad` on `main`; `origin/main` and `public/main` at the same commit |
| Uncommitted at start (owner's, left untouched) | `.claude/settings.json` (guard check line, MCP matcher), `docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`, `stages/07-design.md`, `nu-skill-visual-design/SKILL.md` |
| Untracked at start | `.ledger/` and `stage-registry.json` at the repo root (stray output of an earlier run, not the state folder), `completion/HANDOVER-REPORT.md`, three eval cases never run: `stage10-content-draft`, `stage11-environment-running-build`, `stage12-integrator-merges` |
| CI at `8a1d537` | `public` run 47903933613: success (3.10, 3.13). `origin` run 47903895708: failure in the convergence step, `1 failed, 2086 passed` under `env -u CLAUDECODE`, `2087 passed` under `CLAUDECODE=1` on the same runner (a flaky test, not reproduced) |
| Local test baseline | Not reproducible from a second checkout: a `git worktree` of `8a1d537` gave `18 failed, 2038 passed, 31 errors`, all from `nu-sdlc install` treating that checkout's assets as "outside assets" (a human-only action) because the installed package is `~/nu-sdlc`. CI is the baseline of record |
| Scan / gate at start | `scan: PASS (0)`, `gate: PASS (0)` |
| Eval history | 41 case files: 38 tracked, run in round 2 at `b1a705c` (35 pass, 3 fail; the 3 reran and passed at `bb4e811`); 3 untracked, never run. No eval ran at `8a1d537` or later |

## Phases

| Phase | What | Status | Evidence |
|---|---|---|---|
| 1 | Baseline and security audit | done | this file; audit findings in `FINAL-REPORT.md` section 4 |
| 2 | Fail-closed guard | implemented and verified | `nu_sdlc/_hooks/fallback.py`, guard `main()`, `hooks._PRE_TOOL_USE_CMD`; `test_fail_closed.py` (50) |
| 2 | Human authorization: narrowed first enrollment | implemented and verified | `human.enroll` vouch; `test_ledger_chain.py` (2) |
| 3 | Ledger hash chain | implemented and verified | `memory.chain_report`, gate; `test_ledger_chain.py` |
| 3 | Rollback checkpoint (keyed, outside the repo) | implemented and verified | `human._checkpoint_problems`, `_save_checkpoint`; `test_ledger_chain.py` (3) |
| 3 | State folder redirection | implemented and verified | `artifacts._foreign_state`; `test_ledger_chain.py` (6) |
| 4 | Evidence provenance and clean verification | implemented and verified (partial scope) | `nu_sdlc/evidence.py`, `floor.run(clean=)`, `release_problems`; `test_evidence.py` (8) |
| 5 | Review coverage: every changed path named | implemented and verified | `reviews._checked_problem`; existing review tests adjusted |
| 6 | Parallel execution and release isolation | existing, verified by existing tests | `test_parallel.py`, `test_release_isolation.py`, `test_plan.py` (93) |
| 7 | Execution graph validation and replan | implemented and verified | `nu_sdlc/graph.py`, `nu-sdlc graph`; `test_graph.py` (26) |
| 8 | Strategy-based recovery | implemented and verified | `loop.FAILURE_STRATEGY`, `route --category`; `test_recovery_strategy.py` |
| 9 | Agent performance intelligence | implemented and verified (ledger data only) | `memory.performance`, `history --summary` |
| 10 | Plugin independence; prompt alignment | implemented and verified; prompts updated | `test_plugin_independence.py`; SKILL.md, stage 11, code reviewer |
| 11 | Full regression | implemented and verified | `2212 passed`, scan and gate PASS (`FINAL-REPORT.md` section 17); two eval setups name the test file in `Checked:`; ledger `prev` key written last |
| 11 | Fresh clone | implemented and verified | Python 3.13 venv, clean env: `validate.sh` 0 findings, `2212 passed` in both `CLAUDECODE` modes (`FINAL-REPORT.md` section 20) |
| 11 | Live-agent evals | blocked: needs the owner's budget approval | `FINAL-REPORT.md` section 18 |

## Next actions

1. Owner: review the diff, then run `python3 -m nu_sdlc hooks install` in this checkout so the repo's
   own `.claude/settings.json` gets the fail-closed PreToolUse command (an agent may not rewrite its own
   hooks). Commit if satisfied.
2. Owner: approve a budget for the live-agent evals (section 18 lists which cases and why).
3. Then: rerun the evals at the committed SHA and record them here.
