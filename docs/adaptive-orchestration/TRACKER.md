# Tracker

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

Read this first when the work is resumed. Status words: `todo`, `in progress`, `done` (code and
tests committed), `live-verified` (an eval with real agents passed at that commit), `not executed`,
`blocked`. "done" never means live-verified.

Last update: 2026-12-04. Branch `main`. Baseline commit `5f890fb`.

## Phases

| Phase | Status | Commit | Note |
|---|---|---|---|
| Audit (three read-only audits, probes) | done | n/a | Results in `IMPLEMENTATION-INVENTORY.md` and `GAP-ANALYSIS.md` |
| Batch 1: CLI state | done | `f172aa8` | 843 unit tests pass; `nu_sdlc/tests/test_state_guards.py` (48 tests) and three in `test_pr.py` |
| Batch 2: guard, reviews, deterministic checks | done | `e6789bf` | 959 unit tests pass; `test_hooks_block.py`, `test_seats.py`, `test_fit.py`, `test_floor.py`, `test_memory_scan.py` |
| Batch 3: plan, registry, recovery, budget (code only) | done | `57876af` | 1007 unit tests pass; `test_plan.py`, `test_recovery.py`; a probe in a throwaway repo |
| Batch 4: prompt and policy text, eval runner, new cases, progress display | done | `c2d73fb` | 1156 unit tests pass; 34 eval cases load; `test_prompt_contract.py`, `test_evals.py`; `evals/run.py --dry-run` proves every setup |
| Live-agent evaluation | not executed | | Needs the owner's budget approval |
| Final report | done | `c2d73fb` | `FINAL-REPORT.md` |

## Gap status

| Gap | Status | Proof |
|---|---|---|
| A1 Done with a failing review or no floor | done | `test_done_refuses_a_failing_independent_review`, `test_done_needs_the_floor_when_a_branch_start_is_recorded` |
| A2 hand-written manual mark | done | `test_a_hand_written_manual_line_fails_the_gate_until_a_human_marks_it` |
| A3 sign-off through a field | done | `test_a_newline_in_a_title_or_a_field_is_refused`, `test_a_signoff_line_anywhere_in_the_rendered_review_needs_a_human` |
| A4 free-text seats | done | `test_seats.py`; seat table in the registry, checked against the spec by the scan |
| A5 MCP tools unguarded | done | `test_hooks_block.py` (git-host write tools, pull-request tools, state paths) |
| A6 review fields, deleted tier line | done | `test_hooks_block.py` |
| A7 guard fails open | done | `test_hooks_block.py` (SessionStart line, subprocess with a broken import) |
| A8 gate before commit | done | `test_hooks_block.py` (broken story refused, clean repo passes, no state folder passes) |
| A9 human override in a script | blocked | owner decision |
| A10 security-review rule | done | One rule (AGENTS.md rule 3) in every prompt; `init` writes `security_review_required: true` (an old config without the key stays off). The record is a ledger event an agent can write: it shows the step was logged, not that the review was good |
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
| B11 Abandoned | done | `test_recovery.py`, `test_hooks_block.py` |
| C1 fit record and diff check | done | `test_fit.py`, `test_floor.py` |
| C2 sensitive paths | done | `test_floor.py` |
| C3 plan | done | `test_plan.py`; the prompts run it at the start of a run and after any stop |
| C4 agents registry | done | `test_plan.py` |
| C5 reassess | done | `test_recovery.py`; Stages 10 and 11 and the four agents describe the action |
| C6 session limit | done | `test_recovery.py` |
| C7 stale started | done | `test_recovery.py` |
| C8 completion state | done | `test_the_completion_state_follows_the_stories` |
| C9 order of authority | done | `AGENTS.md`, section "Order of authority"; `test_prompt_contract.py` |
| D1 serial local merge | done | prompts (`12-release.md`, `nu-integrator.md`); `test_prompt_contract.py` |
| D2 merge conflict goes to Stage 10 | done | `test_a_merge_conflict_route_moves_a_verified_story_back_to_stage_10`, `test_a_story_sent_back_to_stage_10_needs_a_new_verify_run_before_verified` |
| D3 overlap check, tests on the merged base | done | `next --parallel` hands out one `plan` group per call (`test_parallel.py`); the integrator runs the test command after a merge (prompt, `test_prompt_contract.py`) |
| D4 stable claimant name | done | prompt (`run-parallel.md`); `test_next_parallel_returns_a_claimants_own_stories_even_when_they_overlap` |
| D5 pull-request rounds share the Stage 10 retry budget | not implemented | left as it is |
| G progress display by default | done | `test_install.py` (settings entries, a `false` stays), `test_the_orchestrator_shows_progress_only_when_the_tool_is_there` |
| E conflicting statements | done | `test_prompt_contract.py` (40 phrase checks), `test_orchestrator.py` |
| F eval runner, new cases | done | `test_evals.py`: the runner keeps the whole run, assertion views `transcript`, `commands`, `agents`, `summary.json` names the commit, `--dry-run`; 13 new cases, each with a right and a wrong fake-runner test. No case was run with a model |

## Migration notes (Batch 1)

- A manual mark made before Batch 1 has no ledger event: a human runs `nu-sdlc verify mark` again.
- A Done story whose independent review is not `Verdict: pass`, or whose only review is a sign-off
  review, now fails the gate.
- A move outside the transition map is refused (Draft to Done, Done to anything).
- An open decision on an epic holds the stories of that epic.
- `release-claim` takes `--claimant`; `log` refuses a stage name the registry does not know.
- Prompt and README text that still describes the old behaviour is corrected in Batch 3.

## Migration notes (Batch 2)

- A review whose Author and Reviewer sit in the same seat fails the gate. An unknown name in an old
  review counts as a seat of its own.
- A quick epic opened before Batch 2 needs `nu-sdlc fit` before a new story can be opened under it.
- `nu-sdlc install` must run again in each repo to get the new hook matcher (NotebookEdit and MCP
  tools). This checkout's own `.claude/settings.json` still has the old matcher: only the owner
  changes it.
- `README.md`, `AGENTS.md` and `AGENT-CONTRACT-SPEC.md` still describe the old matcher, free-text
  review names and a hand-logged fit; Batch 4 corrects them.

## Migration notes (Batch 4)

- `nu-sdlc init` writes `security_review_required: true`: in a new repo a story at async-review or
  above is refused at Ready without the security-review event. An existing repo is unchanged until
  the key is added to `nu-sdlc/config.json`.
- `next --parallel` returns stories together only when each has a `Blast-Radius` and none overlaps.
- With `integration: local` the release agent no longer moves a story to Done; the main session does,
  after `nu-integrator` merged it.
- A move from Verified back to In Progress clears the shell `Verified:` lines.
- `nu-sdlc log 12-release ... ok` is refused for a story that is not Done.
- With another run's live claim, `next --parallel` holds a story whose paths overlap it or are unknown.
- `nu-sdlc install` adds the progress plugin entries to the project settings file; run it again in
  each repo (this checkout too, by the owner). Set the entry to `false` to switch it off.

## Known limits left as they are

- The session count starts again at a `session` `started` event, which an agent could log; the
  limit stops a runaway loop, it is not a safety boundary.
- A story's `Blast-Radius` is what the architect wrote (`nu-sdlc field`), not what the code later
  changes: two stories with a too narrow radius can still conflict, and the merge then catches it.
- The security-review record and the fit record are ledger events an agent writes: they show a
  step was logged, not that the review was good.
- The progress plugin (`savvy-progress@claude-kit`) is third-party and not pinned to a version;
  the settings entry enables it, a person installs it once.
- `plan` does not know which claimant asks: it lists a wait for another run's paths against every
  live claim, also for the run that holds it. `next --parallel` gives a run its own stories back.
- `nu-sdlc field` accepts letters, digits and `. / * , - _` only: a glob with `?` or `[...]` is refused.
- After a failed release re-verify the story stays Verified with `no` lines, so the plain gate and
  the commit check fail for the whole repo until the second `route 12-release` (Blocked) or a
  passing re-verify. Stage 12 failures go to `nu-release-agent`, which cannot change code.
- `nu-sdlc signoff` writes a `12-release ok` event for a Verified story: it records the sign-off,
  not a shipment. The check on `log 12-release ... ok` does not cover it.
- A manual criterion keeps its mark when a story is sent back from Verified; only shell criteria
  are cleared.
- Completion states `RELEASE_READY`, `RELEASED` and `FAILED` are not computed. The tool never says
  released; a human runs `nu-sdlc gate --release`.
- The commit check runs the plain gate inside the hook's 20 second limit; when it takes longer the
  commit is allowed (the hook fails open).
- The path patterns are name patterns (`*auth*` also matches `author`): they err on the strict side.

- `next` in an initialised repo with no stories still exits 4 with reason `no-stories`.
- `nu-sdlc status` prints `IN_PROGRESS` for a repo with no stories.
- `verify.run_story` called with a stale story object writes the old status back (callers outside
  the CLI only).

## Open decisions for the owner

1. Budget for live-agent eval runs (cases cost 2 to 25 USD each by their caps).
2. A9: how a human is told from an agent (environment variable today).

## Not ours, left untouched

`.claude/settings.json` (changed by the owner's `nu-sdlc install`; the owner commits it),
`docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`, `stages/07-design.md` and
`nu-skill-visual-design/SKILL.md` (uncommitted edits by other sessions), three untracked eval
cases, the root-level `stage-registry.json`.
