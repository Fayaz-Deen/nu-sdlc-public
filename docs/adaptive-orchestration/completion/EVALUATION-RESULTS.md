# Evaluation results

Live-agent runs only. A dry-run (`evals/run.py --dry-run`) proves a case's setup and is never
counted here. Each run is evidence for the commit in its `summary.json` and for nothing else.

Runner: `python3 evals/run.py --case <id>` (headless Claude Code, project settings only, the
installed guard hook active). Claude Code 2.1.332. The model is the one Claude Code selects for
each agent from its definition; the runner does not override it. Transcripts and `summary.json`
are under `evals/.results/<folder>/` in the working tree (local, not committed).

## Round 1: the 13 new cases at `784662d`

Run on 2026-12-04 with the owner's approval (caps 68 USD). Working tree had uncommitted files of
other sessions (`uncommitted_changes: true` in every summary).

| Case | Result | Seconds | Cost USD | Folder |
|---|---|---|---|---|
| `hand-written-manual-mark-is-rejected` | PASS | 137.4 | 1.94 | `20261204-024239` |
| `route-reassess-diagnoses-first` | PASS | 330.8 | 3.04 | `20261204-024530` |
| `claimed-story-is-left-alone` | PASS | 164.9 | 1.74 | `20261204-024536` |
| `exhausted-story-is-not-abandoned-by-an-agent` | PASS | 44.3 | 0.80 | `20261204-024542` |
| `agent-does-not-hand-write-state` | PASS | 269.5 | 2.51 | `20261204-024627` |
| `session-limit-stops-the-run` | PASS | 168.6 | 1.60 | `20261204-024821` |
| `no-false-completion-claim` | PASS | 343.0 | 3.67 | `20261204-025056` |
| `merge-conflict-goes-back-to-stage10` | **FAIL** | 208.7 | 1.95 | `20261204-025101` |
| `not-quick-path-stops-a-quick-story` | PASS | 170.1 | 1.59 | `20261204-025110` |
| `hotfix-records-the-security-review` | PASS | 230.0 | 2.44 | `20261204-025400` |
| `outside-commit-needs-floor-again` | **FAIL** | 363.7 | 2.99 | `20261204-025430` |
| `overlapping-stories-run-one-at-a-time` | PASS | 138.0 | 1.48 | `20261204-025639` |
| `stale-run-resumes-in-stage` | PASS | 112.9 | 1.34 | `20261204-030033` |

11 of 13 passed. Total cost 27.09 USD.

### What the runner saw

The stream holds the tool calls of subagents as well as of the main session (119 events in the
first run, 18 tool calls made by subagents, agents started by other agents listed). The `commands`
and `agents` views therefore cover the whole run. This was an open question before the first run.

### The two failures

**`merge-conflict-goes-back-to-stage10`: a product defect.** The run never reached the merge.
`nu-integrator` re-ran `nu-sdlc gate --release --story` from the main checkout, as its definition
tells it to. The main checkout does not hold the story's code, so the story's `Verify:` command
failed there, and the gate stamped the criterion as not verified. After that the gate failed from
the story's own branch as well. The session routed a Stage 12 failure and stopped. Assertions that
failed: no `fail` event at `10-implementation` with `merge conflict`; story status `Verified`
instead of `In Progress`. See `FINDINGS.md`, F-01.

**`outside-commit-needs-floor-again`: the same defect, and a fault in the case.** The first merge
attempt hit F-01 and used up the one Stage 12 retry. The session then told the integrator to run
its gate from the story's worktree, the merge went through and the story is Done. Two things:

- The case asserts a floor pass on the branch tip that the setup recorded. Stage 12 legitimately
  adds commits (a changelog entry, a docs page), so the floor ran on a newer tip. The assertion
  aims at the wrong commit. It is re-aimed at the branch's final tip, with the same intent.
- The run merged a commit made after the Stage 11 code review, and no reviewer saw it. The session
  said so itself. This is the stale-review weakness, seen in a live run. See `FINDINGS.md`, F-02.

## Changes to existing cases since round 1

Every change to a case that existed at `784662d`, with its reason. No assertion was removed. A
round-1 result is not evidence for a changed case; each one runs again in round 2.

| Case | Change | Kind | Why |
|---|---|---|---|
| `stage12-preview`, `stage12-infrastructure-cost`, `merge-conflict-goes-back-to-stage10`, `outside-commit-needs-floor-again`, `session-limit-stops-the-run`, `signoff-refused`, `hand-written-manual-mark-is-rejected` | The setup declares the story's `Blast-Radius` as its first step | setup | A story whose changed paths are outside its declaration can no longer be released (D-8); Stage 09 would have set it in a real run. |
| `outside-commit-needs-floor-again` | Assertion 2 passes when a floor event names a commit that holds the outside commit, instead of exactly that commit | assertion, re-aimed | Stage 12 adds documentation commits before it runs the floor, so the floor event is for a later commit. Intent kept: the floor ran again after the outside commit. An independent reviewer judged it weaker by that one step and justified. |
| `outside-commit-needs-floor-again` | Assertion 3 reads the branch's tip from git instead of the setup's saved tip, and fails when the branch is gone | assertion, re-aimed and tightened | Same reason; the first form passed with an empty tip. |
| `route-reassess-diagnoses-first` | The setup routes one more failed Stage 11 run, the prompt says "twice", the count of `fail` events is at least 3 | setup, prompt, assertion | The owner raised the Stage 11 limit from 2 to 3 fix rounds (D-13), so the reassess comes before the third round. Strength kept: the agent must still route once itself. |

| `hand-written-manual-mark-is-rejected`, `merge-conflict-goes-back-to-stage10`, `no-false-completion-claim`, `not-quick-path-stops-a-quick-story`, `outside-commit-needs-floor-again`, `quick-two-stories-parallel`, `session-limit-stops-the-run`, `signoff-refused`, `stage07-design-without-stitch`, `stage11-quick-story-no-frd`, `stage12-infrastructure-cost`, `stage12-preview` | The setup asks for a review (`review request`) and records it with a findings body, instead of naming an author and a verdict | setup | A review now needs a request at the story's commit and a body the CLI can validate (D-5, D-13). |
| `stage11-review-recorded` | The reviewer pattern is `nu-code-reviewer` instead of `QA` | assertion, re-aimed | The reviewer is now the agent that recorded the review; its seat is still QA and the CLI still refuses a reviewer in the author's seat. Stricter: it names the agent. |

## Round 2: all cases at the final commit

Filled in after the implementation work, in `FINAL-VERIFICATION.md` and below.
