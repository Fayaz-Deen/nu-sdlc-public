# 13 — Adversarial security results (final branch)

Each attack runs the real path in a disposable repository (pytest `tmp_path`) or in the audit's
scratchpad scripts. "Expected" is what the supervised model promises; "Actual" is what the final branch
does. Classes: **prevented** (refused by the CLI or the guard), **detected** (a check finds it),
**possible** (open under one OS user, documented). Earlier rows in detail: 06 and 11.

| # | Attack | Initial conditions | Expected | Actual | Class | Test |
|---|---|---|---|---|---|---|
| 1 | Edit a story's status by a tool | story In Progress | refused | guard exit 2 | prevented | `test_a_shell_or_python_write_of_a_state_artifact_is_refused` |
| 2 | Hand-written `Verified:` line | story In Progress | refused at the move | refused | detected | `test_a_verified_line_written_by_hand_does_not_reach_verified` |
| 3 | Consistent forged history by a script | no human | not prevented under one user | gate, scan, `gate --release` pass; `RELEASE_READY`; `trust:` says records, not proof | possible | `test_open_r3_a_consistent_forged_history_reaches_release_ready` |
| 4 | Forged ready state, failing Verify line | human enrolled | no release | `release record` reruns the gate, refuses before asking | prevented | `test_refused_r2_a_forged_ready_state_is_not_released` |
| 5 | State changed during the passphrase prompt (7 kinds) | human enrolled | no release | refused, nothing recorded | prevented | `test_refused_release_state_changed_while_the_passphrase_is_asked` |
| 6 | Base tip moved during the prompt | human enrolled | no release | refused | prevented | `test_refused_a_base_that_moves_while_the_passphrase_is_asked` |
| 7 | Release off the base tip | other branch | refused | refused | prevented | `test_refused_the_release_record_runs_only_on_the_base_tip` |
| 8 | Forged `RELEASED`, made-up check value | human enrolled | detected | `status` caution; audit fails; next human action refused | detected | `test_detected_r5b_a_forged_release_reads_released_until_a_passphrase_checks_it` |
| 9 | Second human's forged authorization, first human acts | two humans | caution stays | stays; audit names it | detected | `test_another_humans_action_does_not_vouch_for_a_forged_authorization` |
| 10 | Self-enrolled human (Python API or a pseudo-terminal) before any human | no human anywhere | not prevented | valid `RELEASED`, audit passes; `doctor` and `status` show an enrolled name the human does not know | possible | 11 attack B; `test_known_limit_an_empty_store_named_by_the_environment_needs_no_vouch` |
| 11 | Forged human without a store record | no human | visible | `status` and `doctor` name it | detected (only if the store was skipped) | `test_open_r5a_a_forged_human_releases_a_repository_nobody_enrolled_in`, `test_doctor.py` |
| 12 | Replay, duplicate nonce, wrong action, wrong scope, expired | — | gate fails | gate fails | detected | `test_human_auth.py` |
| 13 | Ledger truncated or rolled back | after a human action | detected | next keyed check refuses; audit fails | detected | `test_authorization_audit.py`, `test_ledger_chain.py` |
| 14 | Human store modified | — | detected | fingerprint mismatch refused; audit fails | detected | `test_human_auth.py` |
| 15 | Stale review reused | code changed | refused | refused | prevented | `test_reviews.py` |
| 16 | Verify line swapped after a passing run | — | old pass void | refused at Verified | prevented | `test_a_verify_line_swapped_after_a_passing_run_is_not_the_line_that_passed` |
| 17 | Check weakened, changed or removed, then run again | — | a human looks | human-only decision opens; Done waits; `decide` refused | detected → human | `test_a_check_changed_after_a_run_goes_to_a_human`, `test_only_a_human_answers_the_changed_checks_decision` |
| 18 | New base commit after readiness | — | readiness void | `DELIVERY_COMPLETE`; `status` says the gate did not run on this commit | detected | `test_status_says_whether_the_release_gate_ran_on_the_base_tip` |
| 19 | Move the base branch by git (rebase, cherry-pick, reset, update-ref incl. `--stdin`, `branch -f/-m/-M/-c/-C`, `checkout -B`, `switch -C`, fetch/pull refspecs) | state repo | refused | refused; story-branch work in worktrees allowed | prevented (tool) | 77 cases in `test_adversarial_integrity.py` |
| 20 | Bypass the CLI with Python | — | not prevented under one user | possible | possible | `test_known_limit_a_move_forged_with_its_link_passes_the_status_check_alone` |
| 21 | Edit the CLI, guard or hooks | — | not prevented under one user | direct tool writes refused from a product repo; a script can | possible | `test_the_clis_own_files_are_not_written_from_a_product_repo` |
| 22 | Push directly to `main` | public repo | refused by GitHub | ruleset active (read back), not push-tested | prevented on the host (public only) | 17 |
| 23 | Push directly to `main` | private repo | refused by GitHub | no protection available on its plan | possible | 17 |
