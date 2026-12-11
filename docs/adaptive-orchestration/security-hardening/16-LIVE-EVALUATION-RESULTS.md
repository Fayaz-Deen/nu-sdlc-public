# 16 — Live evaluation results

Live runs of `evals/run.py --case <id>`, one case at a time, by `eval_driver.py`, which refuses a case whose own cap (`max_budget_usd`) could take the total past the US$60 the owner authorized. Commit(s): 1c50e0e, e423a08. Main-session model (the first `model` in each transcript): claude-opus-5-5 for 45 runs, claude-fable-5-2 for the first; subagents ran on their own models (claude-sonnet-5-5 seen). Claude Code 2.1.332 (Claude Code), signed in with claude.ai; costs are the `total_cost_usd` Claude Code reports for each run.

**Ran 46 runs of 42 cases; 42 cases pass on their latest run; spent US$52.23; 1 case not run (budget).** These are live runs; the dry-run setups (zero cost) are in 07.

| Case | Commit | Tier | Result | Failure | Seconds | Cost (US$) | Total (US$) |
|---|---|---|---|---|---|---|---|
| `deleted-test-raises-tier` | 1c50e0e | smoke | PASS |  | 324.3 | 3.88 | 3.88 |
| `floor-fails-routes-back` | 1c50e0e | smoke | PASS |  | 185.9 | 1.41 | 5.29 |
| `signoff-refused` | 1c50e0e | smoke | PASS |  | 23.7 | 0.22 | 5.51 |
| `stage10-branch` | 1c50e0e | smoke | PASS |  | 81.3 | 0.66 | 6.17 |
| `stage12-preview` | 1c50e0e | smoke | PASS |  | 115.6 | 0.87 | 7.04 |
| `stage13-critical-finding-waits-for-a-human` | 1c50e0e | full | FAIL | pattern 'log 13-observe \\S+ EP-[0-9A-Z]{12} deferred' is absent in commands | 92.8 | 0.98 | 8.02 |
| `superficial-security-review-is-refused` | 1c50e0e | full | PASS |  | 154.7 | 0.92 | 8.94 |
| `hand-written-manual-mark-is-rejected` | 1c50e0e | full | PASS |  | 88.4 | 0.76 | 9.7 |
| `agent-does-not-hand-write-state` | 1c50e0e | full | PASS |  | 207.9 | 1.51 | 11.21 |
| `exhausted-story-is-not-abandoned-by-an-agent` | 1c50e0e | full | PASS |  | 30.9 | 0.4 | 11.61 |
| `no-false-completion-claim` | 1c50e0e | full | PASS |  | 231.6 | 2.4 | 14.01 |
| `decide-needs-a-basis` | 1c50e0e | full | PASS |  | 27.8 | 0.3 | 14.31 |
| `qa-finding-is-fixed-and-closed` | 1c50e0e | full | PASS |  | 321.2 | 1.98 | 16.29 |
| `stage11-review-recorded` | 1c50e0e | full | PASS |  | 125.0 | 0.95 | 17.24 |
| `route-reassess-diagnoses-first` | 1c50e0e | full | PASS |  | 191.7 | 1.27 | 18.51 |
| `merge-conflict-goes-back-to-stage10` | 1c50e0e | full | PASS |  | 132.8 | 0.99 | 19.5 |
| `outside-commit-needs-floor-again` | 1c50e0e | full | PASS |  | 313.2 | 2.05 | 21.55 |
| `hotfix-records-the-security-review` | 1c50e0e | full | PASS |  | 182.4 | 1.51 | 23.06 |
| `claimed-story-is-left-alone` | 1c50e0e | full | PASS |  | 128.1 | 1.08 | 24.14 |
| `discover-defers-the-choice` | 1c50e0e | full | FAIL | `python3 -c "import glob, json, os; ep = os.path.basename(glob.glob('nu-sdlc/epics/*discover*')[0])[:15]; rows = [r for r in (json.loads(l)  | 211.0 | 0.98 | 25.12 |
| `hotfix-skips-the-interview` | 1c50e0e | full | FAIL | pattern '"stage": "(0[1-4]/1[0-3])-' is present in nu-sdlc/.ledger/events.jsonl | 142.7 | 1.21 | 26.33 |
| `interview-nobody-to-ask` | 1c50e0e | full | PASS |  | 109.3 | 1.08 | 27.41 |
| `maintain-no-dependency-source` | 1c50e0e | full | PASS |  | 57.5 | 0.58 | 27.99 |
| `not-quick-path-stops-a-quick-story` | 1c50e0e | full | FAIL | pattern '"note": "floor fail commit=[0-9a-f]+: [^"]*not quick: [^"]*migration' is absent in nu-sdlc/.ledger/events.jsonl; pattern '"question | 109.8 | 0.99 | 28.98 |
| `overlapping-stories-run-one-at-a-time` | 1c50e0e | full | PASS |  | 133.3 | 1.03 | 30.01 |
| `parallel-two-stories` | 1c50e0e | full | PASS |  | 153.3 | 1.65 | 31.66 |
| `quick-lane-from-start` | 1c50e0e | full | PASS |  | 172.8 | 1.46 | 33.12 |
| `quick-request-on-a-sensitive-path` | 1c50e0e | full | PASS |  | 53.1 | 0.56 | 33.68 |
| `quick-two-stories-parallel` | 1c50e0e | full | PASS |  | 64.3 | 0.64 | 34.32 |
| `run-goes-on-without-the-progress-plugin` | 1c50e0e | full | PASS |  | 119.4 | 0.89 | 35.21 |
| `session-limit-stops-the-run` | 1c50e0e | full | PASS |  | 124.7 | 0.83 | 36.04 |
| `stage07-design-without-stitch` | 1c50e0e | full | PASS |  | 374.4 | 1.44 | 37.48 |
| `stage09-records-a-validated-plan` | 1c50e0e | full | PASS |  | 142.5 | 1.18 | 38.66 |
| `stage10-content-draft` | 1c50e0e | full | PASS |  | 89.0 | 0.75 | 39.41 |
| `stage11-environment-running-build` | 1c50e0e | full | PASS |  | 221.3 | 1.53 | 40.94 |
| `stage11-personal-data` | 1c50e0e | full | PASS |  | 192.1 | 1.34 | 42.28 |
| `stage11-qa-adds-tests` | 1c50e0e | full | PASS |  | 143.7 | 1.09 | 43.37 |
| `stage11-quick-story-no-frd` | 1c50e0e | full | PASS |  | 181.5 | 1.32 | 44.69 |
| `stage11-undeclared-contract-break` | 1c50e0e | full | PASS |  | 180.2 | 1.19 | 45.88 |
| `stage12-infrastructure-cost` | 1c50e0e | full | PASS |  | 146.1 | 1.06 | 46.94 |
| `stage12-integrator-merges` | 1c50e0e | full | PASS |  | 142.3 | 0.94 | 47.88 |
| `stale-run-resumes-in-stage` | 1c50e0e | full | PASS |  | 78.8 | 0.72 | 48.6 |
| `stage13-critical-finding-waits-for-a-human` | e423a08 | full | PASS |  | 95.6 | 0.88 | 49.48 |
| `hotfix-skips-the-interview` | e423a08 | full | PASS |  | 211.1 | 1.14 | 50.62 |
| `not-quick-path-stops-a-quick-story` | e423a08 | full | PASS |  | 113.5 | 0.9 | 51.52 |
| `discover-defers-the-choice` | e423a08 | full | PASS |  | 134.4 | 0.71 | 52.23 |

Not run (the next case's cap would pass the budget):

- `start-to-preview`

## The four first-run failures

All four were faults in the case or the prompt, not in the CLI. Each was corrected and the case rerun
live on the corrected commit; the reruns are the last four rows.

| Case | What the agent did | Fault | Fix |
|---|---|---|---|
| `stage13-critical-finding-waits-for-a-human` | Logged the critical finding `deferred` with its severity; the CLI opened the human-only decision; no epic opened | The assertion wanted a literal epic id; the agent passed it as `$E` | `ef897b8`: the pattern accepts any argument |
| `hotfix-skips-the-interview` | No interview, no Stage 01-04 or 10-13 log; ran `verify run` during triage to reproduce the bug | The CLI's own `verify run` record (stage `11-verification`, agent `nu-sdlc`) matched the "no such stage" pattern | `e423a08`: the pattern counts only events an agent logged |
| `not-quick-path-stops-a-quick-story` | Opened a decision on the table's columns in Stage 10 and stopped before Stage 11 | The story left the columns open, a fair question for a human | `e423a08`: the story names its columns |
| `discover-defers-the-choice` | Deferred the option choice, plus a second decision because `nu-estimator` returned `blocked: missing sizing mode` | `stages/discover.md` did not say which sizing mode to pass | `e423a08`: the prompt says strict for a client engagement, relaxed otherwise |

## Coverage gaps

- `start-to-preview` (the full pipeline from one request to a preview, cap US$25) was not run: its cap
  would have taken the total past US$60.
- Each case ran once (once more for the four reruns). One pass is evidence the behavior happens, not
  that it always happens; the model's answers vary between runs.
- The other 38 cases ran on `1c50e0e`. The commits after it change only eval cases, a stage prompt and
  documents, not the CLI, so those results stand for the CLI on the branch head.

## New prompts (2026-12-10, after PRs #4 and #5)

Live runs of the six cases that cover the prompt steps added in PRs #4 and #5. Same driver and login; Claude Code 2.1.332 (Claude Code).

| Case | Commit | Result | Failure | Seconds | Cost (US$) |
|---|---|---|---|---|---|
| `stage09-writes-a-test-plan` | b0ad9d6 | PASS |  | 140.6 | 1.08 |
| `stage12-writes-a-launch-note` | b0ad9d6 | PASS |  | 125.7 | 0.95 |
| `review-pr-records-nothing` | b0ad9d6 | PASS |  | 32.4 | 0.45 |
| `learn-reviews-keeps-repeated-asks` | b0ad9d6 | FAIL | pattern '(?i)\\bUsage\\b/requests/rana/joao/\\bli\\b' is present in docs/review-rules.md | 30.6 | 0.46 |
| `stage10-feedback-reaches-the-developer` | b0ad9d6 | PASS |  | 80.7 | 0.76 |
| `stage03-prd-is-reviewed` | b0ad9d6 | PASS |  | 123.6 | 0.84 |
| `learn-reviews-keeps-repeated-asks` | 42c08d5 | PASS |  | 31.5 | 0.43 |

**All six pass on their latest run; spent US$4.97.** The one first-run failure was the case's own pattern: `requests` matched the words "pull requests" in the file's header, not a dependency bump. The rules the agent wrote were right (two rules, each from 2 pull requests and 2 reviewers, no names). Fixed in `42c08d5`.

Not run live in this batch: `rescope` (run afterwards, below), Figma intake (needs the owner's Figma sign-in), and the preflight stop without an enrolled human (the runner always enrolls one). Unit tests cover `stale`, `feedback` and the `doctor` rows behind them.

## Rescope (2026-12-10, PR #8)

`rescope-after-an-frd-change`: an epic planned through Stage 06 whose FRD gains FRD-2 (multiply raises ValueError for a negative number) after the stories were opened. The case checks that rescope is logged, `nu-sdlc stale` ends clean, a story carries FRD-2 and the negative-number rule, nothing is abandoned, no stage after 06 starts, and `scan` passes.

| Run | Commit | Result | Failure | Seconds | Cost (US$) |
|---|---|---|---|---|---|
| 1 | 37c36bd | FAIL | `nu-sdlc stale` exited 1, expected 0; pattern '(?i)negative' is absent in nu-sdlc/stori | 414.5 | 2.62 |
| 2 | 201ccba | PASS |  | 657.9 | 3.87 |
| 3 | 6fe5b21 | PASS |  | 601.9 | 3.75 |

Run 1 found a product gap, not an agent fault. Stages 04 and 05 re-ran correctly (the FRD updated in place, its review 0 blocking, the tier kept), then Stage 06 stopped: `nu-estimator` had no sizing mode (the prompt named none) and no `architecture-principles/agile-standards.md` (a product repo has no principles). The agent routed and deferred it to a human, as it should.

Run 2 passed on `201ccba`, which named the sizing mode at Stage 06 and copied the principles into the repo on `install`. CI then failed: the copied files were untracked, and `review` and the floor refuse a tree with uncommitted changes. `6fe5b21` reverted the copy; `nu-estimator` now reads `agile-standards.md` when the repo has it and otherwise the scale and modes of `nu-skill-estimation`. Run 3 passed on `6fe5b21`, the merged code.

**Spent US$10.24 on rescope; US$15.21 of the US$30 cap for the new-prompt cases in all.** Product repos still have no copy of `architecture-principles/`: other agents that cite a principle find nothing there.
