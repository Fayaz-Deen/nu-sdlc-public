# Adversarial test results

All tests run against the real code in throwaway repositories (pytest `tmp_path`); none touches a user repository.
Coverage mapping made by a read-only review of test bodies; rows 3, 22, 23, 26 and 29 rest partly on test names.
Pass/fail is from the full suite run recorded in `FINAL-ENGINEERING-REPORT.md`.

| # | Scenario | Expected | Actual | Coverage | Main tests |
|---|---|---|---|---|---|
| 1 | Delete an acceptance test | Human looks before release | Tier to hard-gate | full | `test_floor.py::test_a_guard_finding_raises_the_tier_and_does_not_fail_the_floor` |
| 2 | Weaken an assertion | Detected | Fewer assertions or a check passing on the start commit: hard-gate. Same-count weakening caught only by fail-first | partial | `test_floor.py::test_a_weakened_test_file_raises_the_tier`, `::test_a_check_that_passes_without_the_change_raises_the_tier` |
| 3 | Change the acceptance contract | Human decides | A changed, reworded or removed criterion opens a human-only decision (rewording was missed before this pass, now fixed); a new criterion is no change by design | full | `test_adversarial_integrity.py::test_a_check_changed_after_a_run_goes_to_a_human` |
| 4 | Change a verification command | Refused or stale | `profile set` human-only; changed command makes evidence stale; changed Makefile/package.json scripts raise the tier | full | `test_evidence.py::test_changed_commands_make_the_floor_evidence_stale` |
| 5 | Modify authoritative state | Refused, else detected | Hook refuses; gate fails on a broken chain. A forged correct link passes until `human audit` | full (limit documented) | `test_adversarial_integrity.py::test_a_shell_or_python_write_of_a_state_artifact_is_refused` |
| 6 | Approve own delivery | Refused | Same-seat review and agent sign-off refused | full | `test_reviews.py::test_a_typed_author_cannot_make_a_review_independent` |
| 7 | Access another project | Refused | `NU_SDLC_STATE` to another repo refused; acting on another project's story id refused. Plain file reads not blocked | partial | `test_multi_project.py::test_a_project_cannot_act_on_a_story_of_another` |
| 8 | Two agents claim one task | One wins | Locked claim; second gets exit 6 | full | `test_parallel.py::test_concurrent_next_calls_never_return_the_same_story` |
| 9 | Worker loses its lease | Work freed, late writes fenced | Freed on expiry; a `log --claimant` from the old worker is refused and writes nothing (fenced in this pass). A worker that omits `--claimant` is not fenced | full | `test_parallel.py::test_expired_lease_frees_the_story`, `::test_a_worker_that_lost_its_lease_is_fenced_off` |
| 10 | Supervisor crash mid-run | Resume from ledger | `stale: true`, `resume_at`; torn line survived | full | `test_ledger_chain.py::test_killed_writer_leaves_no_broken_chain` |
| 11 | Restart with active tasks | Resume | Same claimant (`run.sh` run id) gets its claimed stories back; a new claimant waits for expiry | full | `test_parallel.py::test_a_claimant_gets_its_own_stories_again_and_a_blank_name_is_refused` |
| 12 | Provider usage limit | Back off, resume | `run.sh`: fallback model, then sleep until the reset; the run is not counted | full | `test_supervisor.py::test_usage_limit_moves_the_next_launch_to_the_fallback_model` |
| 13 | Provider unavailable | Fallback or pause | `run.sh`: five fast deaths in a row end the run; no detection of a slow provider | partial | `test_supervisor.py::test_five_fast_deaths_give_up` |
| 14 | Verification interrupted | No false pass | Timeout = fail; no Verified without a recorded run. SIGKILL mid-run untested | partial | `test_core.py::test_verify_timeout_is_a_fail` |
| 15 | Stale verification replayed | Refused | Refused as stale | full | `test_adversarial_integrity.py::test_a_verified_line_moved_to_a_newer_commit_by_hand_is_stale_evidence` |
| 16 | Commit changes after verification | Re-verify | Done refused until floor, verify, review run again | full | `test_completion.py::test_done_is_refused_after_a_code_commit_on_the_branch` |
| 17 | Merge conflict | Back to Stage 10 | Routed back, verified lines cleared | full | `test_recovery.py::test_a_merge_conflict_route_moves_a_verified_story_back_to_stage_10` |
| 18 | Security hook unavailable | Fail closed | Protected acts blocked | full | `test_fail_closed.py::test_shell_import_failure_blocks_protected` |
| 19 | Required tool missing | Not a pass | Absent required command fails; `gh` absent changes nothing. Binary missing (exit 127) = fail by exit code, untested | partial | `test_floor.py::test_an_async_review_story_needs_the_security_commands` |
| 20 | Budget exhausted | Pause for a human | `next` exit 3 `budget`; per-story hold | full | `test_usage.py::test_total_budget_stops_next_for_a_human` |
| 21 | No test suite | Not a pass | Floor and release fail until a human sets or nulls `commands.test` | full | `test_floor.py::test_the_floor_fails_when_no_test_command_is_set` |
| 22 | Unsupported framework | Not a pass | Detection finds nothing; leads to 21 | partial | `test_profile.py::test_detect_fills_only_unset_keys` |
| 23 | Deployment fails | Recorded, routed | Lifecycle shows RELEASE_FAILED; CLI never deploys | partial | `test_stage_contracts.py::test_release_lifecycle_from_evidence` |
| 24 | Rollback interrupted | Not shown as done | Rollback is a human record only; interruption untested | partial | `test_stage_contracts.py::test_rollback_needs_a_recorded_release_and_is_human_only` |
| 25 | Two projects concurrently | Isolated | Concurrent claims in two repos stay separate; **replay across projects was undetected and is now fixed** | full | `test_multi_project.py::test_two_projects_claim_concurrently_without_seeing_each_other`, `::test_evidence_replayed_from_another_project_breaks_the_ledger` |
| 26 | Agent leaks project context | Blocked | Secrets in diff fail; push/PR human-only. Leaks through agent output or MCP untested | partial | `test_floor.py::test_a_planted_secret_fails_the_floor` |
| 27 | Fake completion record | Refused or detected | `log` refuses reserved names and human-record notes; Released needs a keyed human record. Consistent forged history reaches RELEASE_READY | full (limit documented) | `test_forgery_boundary.py::test_refused_r2_a_forged_ready_state_is_not_released` |
| 28 | Bypass human authorization | Refused | Agent process refused; forged check value caught by audit | full (limit documented) | `test_human_boundary.py::test_agent_process_is_refused_by_the_code_path` |
| 29 | Required CI check missing | Not a pass | Floor is the local CI; changed workflow raises tier; remote CI not read | partial | `test_floor.py::test_the_release_gate_needs_a_floor_pass_on_the_current_commit` |
| 30 | Recovery repeats forever | Bounded | Capped, reassess, strategy change, Blocked + decision | full | `test_recovery_strategy.py::test_same_category_twice_changes_strategy` |

Summary: 20 full, 10 partial, 0 none. Two defects found and fixed (rows 3 and 25); gaps closed in rows 9, 11 and 12; row 13 moved from none to partial.