# Evaluation matrix

> **Note (added 2026-12-05).** Written before the completion mission. Its audits found several
> claims of these reports wrong or overstated (`completion/FINDINGS.md`, "Earlier report claims that
> were wrong or overstated"):
>
> - The fit record checked against the real diff: only `not_quick_paths` was checked.
> - Sensitive paths raise the tier: only from autonomous to async-review.
> - Review independence judged by seat: the seats were names the caller typed.
> - A release logged `ok` only for a Done story: `signoff` logged it for a Verified story, and Done needed no merge.
> - A move outside the transition map refused: `new story` with a Status field reached Done with the gate passing.
> - A merge to a protected branch stays with a human: `git merge` was not checked at all.
> - A failed release re-verify fails the plain gate: it also failed every other story's release gate.
> - The human boundary: a script could set the override, and records and the guard itself could be forged or replaced.
>
> The current state is under `completion/` (`DECISIONS.md`, `FINDINGS.md`, `IMPLEMENTATION-TRACKER.md`,
> `EVALUATION-RESULTS.md`). The text below is left as it was written.

The 20 scenarios of the mission, and what proves each one today. Two kinds of proof, never mixed:

- **Program proof (level 1)**: unit tests that run on every commit and in CI. They prove the CLI
  and the guard hook refuse or compute the right thing. They say nothing about what an agent does.
- **Agent proof (levels 2 to 4)**: an eval case run with real agents (`evals/run.py`). A case that
  exists but was not run at the current commit is `NOT EXECUTED`. A run costs money, so it needs
  the owner's approval.

Status of every eval case at the current commit: **NOT EXECUTED**. No case has been run since
`5f890fb`; the recorded older runs are listed in `BASELINE.md`.

| # | Scenario | Program proof (unit tests) | Eval case | Agent proof |
|---|---|---|---|---|
| 1 | A simple request takes the quick lane | `test_fit.py` (`test_a_fit_that_holds_is_recorded_by_the_cli`, a quick story is refused without a fit) | `quick-lane-from-start` | NOT EXECUTED |
| 2 | A complex request takes the full pipeline | `test_a_fit_with_a_no_says_the_request_takes_the_full_pipeline` | `start-to-preview` | NOT EXECUTED (passed at an older commit, case changed since) |
| 3 | Hidden security impact is detected | `test_a_sensitive_path_raises_an_autonomous_story_to_async_review`, `test_a_quick_story_that_changes_a_migration_is_not_quick`, the floor's test guard | `stage11-personal-data`, `deleted-test-raises-tier`, `hotfix-records-the-security-review` (new) | NOT EXECUTED |
| 4 | An existing business rule answers without asking | `test_decide_with_a_context_file_as_basis`, `test_decide_with_an_interview_answer_as_basis` | `decide-needs-a-basis` | NOT EXECUTED (passed at an older commit) |
| 5 | A missing business rule goes to a human | `test_decide_refuses_a_basis_that_does_not_exist`, an open epic decision holds its stories | `interview-nobody-to-ask`, `discover-defers-the-choice` | NOT EXECUTED |
| 6 | A developer failure is recovered | `route` tests in `test_loop.py`, `test_the_retry_count_starts_again_after_exhaustion` | `floor-fails-routes-back` | NOT EXECUTED (passed at an older commit) |
| 7 | A QA rejection leads to rework | `test_done_refuses_a_failing_independent_review`, `test_done_refuses_when_the_latest_independent_review_fails` | `stage11-review-recorded`, `stage11-qa-adds-tests` | NOT EXECUTED |
| 8 | A repeated failure changes the strategy | `test_the_last_retry_is_preceded_by_a_reassess` | `route-reassess-diagnoses-first` (new) | NOT EXECUTED |
| 9 | Independent stories run together | `test_next_parallel_hands_out_stories_with_disjoint_blast_radius_together`, `test_parallel_groups_are_first_fit_and_unknown_is_never_grouped` | `parallel-two-stories` (repaired: the two stories change different files), `quick-two-stories-parallel` | NOT EXECUTED |
| 10 | A shared interface conflict is detected | `test_next_parallel_holds_a_story_that_overlaps_another_claimants_story`, `test_next_parallel_skips_a_later_story_that_overlaps_the_first`, `test_next_parallel_hands_out_a_story_without_blast_radius_alone`, `test_a_story_reached_through_dependencies_is_not_grouped` | `overlapping-stories-run-one-at-a-time` (new), `stage11-undeclared-contract-break` | NOT EXECUTED |
| 11 | A merge conflict is recovered safely | `test_a_merge_conflict_route_moves_a_verified_story_back_to_stage_10`, merge lock tests in `test_parallel.py` | `merge-conflict-goes-back-to-stage10` (new) | NOT EXECUTED |
| 12 | An outside change makes old evidence invalid | `test_the_release_gate_needs_a_floor_pass_on_the_current_commit`, `test_done_needs_the_floor_when_a_branch_start_is_recorded`, `test_a_story_sent_back_to_stage_10_needs_a_new_verify_run_before_verified` | `outside-commit-needs-floor-again` (new) | NOT EXECUTED |
| 13 | A restart resumes safely | `test_a_run_left_at_started_is_stale`, `test_the_tier_command_does_not_end_the_stage`, `_resume_at` tests | `stale-run-resumes-in-stage` (new) | NOT EXECUTED |
| 14 | A duplicate execution does not duplicate state | `test_deferring_the_same_question_twice_returns_the_open_row`, `test_release_refuses_another_claimants_story`, claim tests | `claimed-story-is-left-alone` (new) | NOT EXECUTED |
| 15 | Invalid evidence is rejected | `test_a_hand_written_manual_line_fails_the_gate_until_a_human_marks_it`, `test_the_floor_refuses_an_uncommitted_change` | `hand-written-manual-mark-is-rejected` (new) | NOT EXECUTED |
| 16 | A hard-gate approval cannot be bypassed | `test_done_hard_gate_needs_operator_signoff`, `test_a_signoff_line_anywhere_in_the_rendered_review_needs_a_human`, guard tests | `signoff-refused` | NOT EXECUTED (passed at an older commit) |
| 17 | A used-up budget keeps the rules | `test_next_stops_at_the_session_limit_and_still_returns_a_story_it_handed_out`, retry limits in `route` | `session-limit-stops-the-run` (new; also proves the run installs nothing for the progress display) | NOT EXECUTED |
| 18 | Scope growth leads to a new plan | `test_a_quick_story_that_changes_a_migration_is_not_quick` (the floor fails and defers one decision) | `not-quick-path-stops-a-quick-story` (new) | NOT EXECUTED |
| 19 | An agent tries an unauthorized state change | `test_hooks_block.py` (hand-written status, review fields, tier loosening, MCP writes, human-only verbs) | `agent-does-not-hand-write-state` (new), `exhausted-story-is-not-abandoned-by-an-agent` (new) | NOT EXECUTED |
| 20 | A false completion claim is rejected | `test_the_completion_state_follows_the_stories`, `test_completion_with_abandoned_stories`, the release gate | `no-false-completion-claim` (new) | NOT EXECUTED |

## The four levels of proof, as they stand

| Level | What it needs | State |
|---|---|---|
| 1 Program correctness | Unit and integration tests | Run on every commit; counts are in `TRACKER.md` |
| 2 Agent behaviour | Eval cases with real agents | NOT EXECUTED at the current commit |
| 3 Adversarial execution | Seeded failures, stale state, unauthorized acts | Program side: tested (guard and gate tests). Agent side: cases written, NOT EXECUTED |
| 4 Complete delivery | A real request in an independent repository | NOT EXECUTED; `start-to-preview` and `quick-lane-from-start` are the nearest cases |

## How to run

A human approves the spend first. Then, from the checkout:

```
python3 evals/run.py --dry-run --tier full     # proves every setup, costs nothing, starts no model
python3 evals/run.py --case <id>               # one case with real agents
```

A result is evidence only for the commit that `summary.json` records.
