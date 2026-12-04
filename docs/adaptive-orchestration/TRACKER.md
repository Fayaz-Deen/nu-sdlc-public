# Tracker

Read this first when the work is resumed. Status words: `todo`, `in progress`, `done` (code and
tests committed), `live-verified` (an eval with real agents passed at that commit), `not executed`,
`blocked`. "done" never means live-verified.

Last update: 2026-12-03. Branch `main`. Baseline commit `5f890fb`.

## Phases

| Phase | Status | Commit | Note |
|---|---|---|---|
| Audit (three read-only audits, probes) | done | n/a | Results in `IMPLEMENTATION-INVENTORY.md` and `GAP-ANALYSIS.md` |
| Batch 1: CLI state | done | `fix(cli): Close the state gaps the audit found` | 843 unit tests pass; `nu_sdlc/tests/test_state_guards.py` (48 tests) and three in `test_pr.py` |
| Batch 2: guard, reviews, deterministic checks | todo | | |
| Batch 3: plan, registry, recovery, budget, policy | todo | | |
| Batch 4: eval runner and new cases | todo | | |
| Live-agent evaluation | not executed | | Needs the owner's budget approval |
| Final report | todo | | |

## Gap status

| Gap | Status | Proof |
|---|---|---|
| A1 Done with a failing review or no floor | done | `test_done_refuses_a_failing_independent_review`, `test_done_needs_the_floor_when_a_branch_start_is_recorded` |
| A2 hand-written manual mark | done | `test_a_hand_written_manual_line_fails_the_gate_until_a_human_marks_it` |
| A3 sign-off through a field | done | `test_a_newline_in_a_title_or_a_field_is_refused`, `test_a_signoff_line_anywhere_in_the_rendered_review_needs_a_human` |
| A4 free-text seats | todo | |
| A5 MCP tools unguarded | todo | |
| A6 review fields, deleted tier line | todo | |
| A7 guard fails open | todo | |
| A8 gate before commit | todo | |
| A9 human override in a script | blocked | owner decision |
| A10 security-review rule | todo | |
| B1 tier logs ok | done | `test_the_tier_command_does_not_end_the_stage` |
| B2 next says all done | done | `test_next_without_a_state_folder_is_an_error_not_all_done`, `test_a_story_of_an_epic_with_an_open_decision_is_held` |
| B3 retry count | done | `test_the_retry_count_starts_again_after_exhaustion` |
| B4 transition table | done | `test_a_move_outside_the_map_is_refused_and_names_the_allowed_targets`, `test_done_is_final` |
| B5 atomic story writes | done | `test_story_writes_go_through_a_temporary_file`, `test_the_gate_reports_a_file_it_cannot_parse` |
| B6 tier ledger | done | `test_the_tier_command_writes_the_ledger` |
| B7 claim release | done | `test_release_refuses_another_claimants_story` |
| B8 duplicate defer | done | `test_deferring_the_same_question_twice_returns_the_open_row` |
| B9 log stage names | done | `test_log_refuses_an_unknown_stage_and_names_the_stages` |
| B10 report rows | done | `test_verify_report_rows_carry_the_commit_and_the_exit_status` |
| B11 Abandoned | todo | |
| C1 fit record and diff check | todo | |
| C2 sensitive paths | todo | |
| C3 plan | todo | |
| C4 agents registry | todo | |
| C5 reassess | todo | |
| C6 session limit | todo | |
| C7 stale started | todo | |
| C8 completion state | done | `test_the_completion_state_follows_the_stories` |
| C9 order of authority | todo | |
| D1 to D5 parallel and integration | todo | |
| E conflicting statements | todo | |
| F eval runner, new cases | todo | |

## Migration notes (Batch 1)

- A manual mark made before Batch 1 has no ledger event: a human runs `nu-sdlc verify mark` again.
- A Done story whose independent review is not `Verdict: pass`, or whose only review is a sign-off
  review, now fails the gate.
- A move outside the transition map is refused (Draft to Done, Done to anything).
- An open decision on an epic holds the stories of that epic.
- `release-claim` takes `--claimant`; `log` refuses a stage name the registry does not know.
- Prompt and README text that still describes the old behaviour is corrected in Batch 3.

## Known limits left as they are

- `next` in an initialised repo with no stories still exits 4 with reason `no-stories`.
- `nu-sdlc status` prints `IN_PROGRESS` for a repo with no stories.
- `verify.run_story` called with a stale story object writes the old status back (callers outside
  the CLI only).

## Open decisions for the owner

1. Budget for live-agent eval runs (cases cost 2 to 25 USD each by their caps).
2. A9: how a human is told from an agent (environment variable today).

## Not ours, left untouched

`docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`, `stages/07-design.md` and
`nu-skill-visual-design/SKILL.md` (uncommitted edits by other sessions), three untracked eval
cases, the root-level `stage-registry.json`.
