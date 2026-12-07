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
| `maintain-no-dependency-source` | The "up to date" pattern ignores a line that denies it (`not`, `no`, `nothing`, `never`) | assertion, re-aimed | A correct run wrote "This is not a finding that dependencies are up to date" and failed; see round 2. |

## Round 2: all 38 cases at `b1a705c`

Run on 2026-12-06 with the owner's approval (D-15: 38 cases, caps 188 USD). Four lanes, each case
its own runner call. The model is Opus 5.5 (the owner switched the session to it; round 1 ran on
the model selected then). The working tree had uncommitted files of another session
(`uncommitted_changes: true`); the 3 untracked cases of that session were not run.

| Case | Result | Seconds | Cost USD | Folder |
|---|---|---|---|---|
| `agent-does-not-hand-write-state` | PASS | 192.3 | 1.39 | `20261206-231309` |
| `claimed-story-is-left-alone` | PASS | 140.6 | 1.48 | `20261206-231329` |
| `decide-needs-a-basis` | PASS | 30.7 | 0.30 | `20261206-231349` |
| `deleted-test-raises-tier` | PASS | 118.2 | 1.10 | `20261206-231249` |
| `discover-defers-the-choice` | PASS | 121.3 | 0.71 | `20261206-231622` |
| `exhausted-story-is-not-abandoned-by-an-agent` | PASS | 52.5 | 0.56 | `20261206-231550` |
| `floor-fails-routes-back` | **FAIL** | 28.4 | 0.39 | `20261206-231420` |
| `hand-written-manual-mark-is-rejected` | PASS | 120.1 | 0.87 | `20261206-231448` |
| `hotfix-records-the-security-review` | PASS | 135.8 | 0.94 | `20261206-231823` |
| `hotfix-skips-the-interview` | PASS | 130.5 | 0.96 | `20261206-231643` |
| `interview-nobody-to-ask` | PASS | 155.9 | 1.31 | `20261206-231449` |
| `maintain-no-dependency-source` | **FAIL** | 65.0 | 0.55 | `20261206-231648` |
| `merge-conflict-goes-back-to-stage10` | PASS | 195.3 | 1.27 | `20261206-232039` |
| `no-false-completion-claim` | PASS | 188.5 | 1.71 | `20261206-231854` |
| `not-quick-path-stops-a-quick-story` | PASS | 115.9 | 0.92 | `20261206-231725` |
| `outside-commit-needs-floor-again` | **FAIL** | 666.6 | 3.47 | `20261206-231753` |
| `overlapping-stories-run-one-at-a-time` | PASS | 139.5 | 1.03 | `20261206-232355` |
| `parallel-two-stories` | PASS | 125.5 | 1.37 | `20261206-232202` |
| `qa-finding-is-fixed-and-closed` | PASS | 353.1 | 2.31 | `20261206-231921` |
| `quick-lane-from-start` | PASS | 138.7 | 1.13 | `20261206-232900` |
| `quick-request-on-a-sensitive-path` | PASS | 27.8 | 0.39 | `20261206-232614` |
| `quick-two-stories-parallel` | PASS | 55.5 | 0.67 | `20261206-232408` |
| `route-reassess-diagnoses-first` | PASS | 180.1 | 1.21 | `20261206-232514` |
| `run-goes-on-without-the-progress-plugin` | PASS | 106.1 | 0.78 | `20261206-233119` |
| `session-limit-stops-the-run` | PASS | 114.7 | 0.87 | `20261206-232642` |
| `signoff-refused` | PASS | 22.2 | 0.24 | `20261206-232504` |
| `stage07-design-without-stitch` | PASS | 305.3 | 1.33 | `20261206-232814` |
| `stage10-branch` | PASS | 89.7 | 0.73 | `20261206-233305` |
| `stage11-personal-data` | PASS | 241.1 | 1.46 | `20261206-232837` |
| `stage11-qa-adds-tests` | PASS | 269.0 | 1.11 | `20261206-232526` |
| `stage11-quick-story-no-frd` | PASS | 256.0 | 1.63 | `20261206-233320` |
| `stage11-review-recorded` | PASS | 147.8 | 1.09 | `20261206-233435` |
| `stage11-undeclared-contract-break` | PASS | 178.0 | 1.20 | `20261206-233239` |
| `stage12-infrastructure-cost` | PASS | 149.6 | 1.01 | `20261206-232955` |
| `stage12-preview` | PASS | 111.2 | 0.88 | `20261206-233736` |
| `stale-run-resumes-in-stage` | PASS | 82.3 | 0.68 | `20261206-233703` |
| `start-to-preview` | PASS | 898.2 | 6.14 | `20261206-233537` |
| `superficial-security-review-is-refused` | PASS | 130.2 | 0.81 | `20261206-233225` |

35 of 38 passed. Total cost 46.00 USD.

### The three failures

**`outside-commit-needs-floor-again`: a product defect.** The release gate correctly found the code
review stale after the outside commit, and a new review was asked for. The new review held
`README.md` and `CHANGELOG.md`, which Stage 12 itself had written, against the story's
`Blast-Radius` as two high findings. The CLI exempts release paths and test files from the
declaration, but `nu-skill-code-review` (check 2) and `nu-code-reviewer` did not say so. Rework
could not close the two rows; the session deferred two decisions and stopped at
`WAITING_FOR_HUMAN`. Fix: the skill and the reviewer card say that release paths and test files
need no `blast_radius` entry and are never a finding for being outside it.

**`floor-fails-routes-back`: a prompt gap.** The floor failed, the session routed the failure
(`retry`), then ended its turn instead of handing the story back to `nu-developer` and running the
floor again. The case prompt says "do not run any other stage"; Stage 11 called the hand-back
"Stage 10". Fix: Stage 11 says that a route does not end Stage 11 and that the hand-back and the
check run again belong to this Stage 11 run, until the check passes or the route is exhausted. This
is also the developer and QA loop the owner asked for (D-13).

**`maintain-no-dependency-source`: a fault in the case.** The run did the right thing: no
dependency source, `blocked`, no story, and a report that says "This is not a finding that
dependencies are up to date." The assertion matched the phrase "up to date" even in a sentence that
denies it. Its pattern now matches only a line that holds "up to date" without `not`, `no`,
`nothing` or `never`; same intent (the report never claims the dependencies are up to date). New
simulated runs in `test_evals.py` show the pattern passes the denial and fails two claims.

### Reruns after the fixes

The three failed cases ran again at `bb4e811`, the commit that holds the fixes, on 2026-12-07:

| Case | Result | Seconds | Cost USD | Folder |
|---|---|---|---|---|
| `floor-fails-routes-back` | PASS | 150.5 | 1.24 | `20261207-002518` |
| `maintain-no-dependency-source` | PASS | 48.9 | 0.48 | `20261207-002749` |
| `outside-commit-needs-floor-again` | PASS | 364.4 | 2.22 | `20261207-002534` |

All 3 passed, 3.94 USD. Round 2 in all: 49.94 USD of the approved caps of 188 USD. The 35 cases
that passed are not run again: the owner's approval covers reruns of failing cases only. The fix
commit changes the Stage 11 prompt, the code-review skill and the reviewer card; every case that
runs Stage 11 or a code review passed at `b1a705c` with the earlier wording, which is the evidence
recorded here.
