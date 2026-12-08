# NU-SDLC — Final independent review handover (security hardening mission)

Prepared 2026-12-07 (22:05–22:10 UTC) by the Claude Code session that did the work, for an
independent technical review. Read-only audit: while writing this report no code, state, commit or
push was changed, and no live-agent evaluation was run. This file is the only file written, and it is
not committed. Evidence comes from the repository (`~/nu-sdlc`), Git, the GitHub Actions API, local
test runs and the eval result files under `evals/.results/`.

Words used in this report:
- **Prevented**: the action fails because the code refuses it.
- **Detected**: the action succeeds, but a later check (the gate, the audit, the release check) reports it.
- **Documented**: neither prevented nor detected; it is a known limitation that is only written down.
- **CLI**: the `nu-sdlc` Python CLI (`python3 -m nu_sdlc`). It is the only writer of state.
- **LLM**: the main Claude Code session and its subagents, which follow the prompts.

---

## 0. One-paragraph summary

The mission hardened an existing CLI-driven delivery pipeline:
- The PreToolUse guard now fails closed.
- The ledger is hash-chained, with a keyed rollback checkpoint.
- State-folder redirection is restricted.
- First enrollment needs a voucher.
- The verify floor records evidence provenance and has an opt-in clean worktree run.
- Code reviews must name every changed path.
- New: a CLI validator for execution graphs (`nu-sdlc graph`), category-based failure routing (`route --category`), and per-agent statistics.

Deterministic tests on the final tree:
- Locally and in a fresh clone: 2212 passed, 0 failed.
- Remote CI: 2211 passed, 1 failed. One new test needs a git identity that the CI runner does not have.

The final verdict is **INCOMPLETE** because:
- No live-agent evaluation has run on the final code.
- Remote CI on the final SHA **failed**: 1 failed, 2211 passed on both Python versions. One new test commits without a git identity, which the CI runner lacks (section 5).
- Neither remote has branch protection.
- Orchestration is **partially adaptive**: the CLI enforces the floor and the gates, but choosing the
  workflow and the specialists, and writing an execution graph at all, are still decisions the LLM
  makes from prompts.

---

## 1. Actual current state

| Item | Value |
|---|---|
| Local branch | `feature/security-hardening` |
| Local HEAD | `ca4b9c16f0c655798c090c4e6b959467f47df44c` |
| Previous baseline | `8a1d5375c03d4791d99c13876087ddcd97354cad` (`fix(ci): Create the end-to-end repository of validate.sh on branch main`) |
| Local `main` | `8a1d537` (behind `origin/main`; not pulled) |
| `origin/main` (private repo `Fayaz-Deen/nu-sdlc`) | `1e1c8e86eb27bc0ac5cab7cd779b372257ba253b`: merge of PR #1, merged 2026-12-07 22:02:24 UTC by the owner |
| `origin/feature/security-hardening` | `ca4b9c1` |
| `public/main` (public repo `Fayaz-Deen/nu-sdlc-public`) | `8a1d537`; the mission is **not** pushed to the public remote |
| Tree identity | `1e1c8e8^{tree}` = `ca4b9c1^{tree}` = `7542f0b0adf9c10a0971e661e14d669d74a7b22f`. The merge commit adds no content. |
| Final changes committed | Yes. All mission code, tests, evals and docs are in `ca4b9c1` / `1e1c8e8`. |
| Working tree clean | No. Untracked: `.ledger/` and `stage-registry.json` at the repo root (stray output of an earlier run, not the state folder, deliberately not committed), and this report file. |
| Ignored (relevant) | `evals/.results/` (eval logs), `nu-sdlc/.ledger/` (this repo's own state ledger), `nu_sdlc.egg-info/`, `__pycache__/`, `.pytest_cache/`, `.DS_Store` |
| Remote CI on final SHA | **Failed** (completed by 22:09 UTC). Run 47929618856 (`main`, push, `1e1c8e8`) and runs 47929475553 / 47929459740 (`ca4b9c1`): on Python 3.10 and 3.13, `1 failed, 2211 passed`. Failing test: `test_ledger_chain.py::test_state_override_from_a_worktree_of_the_same_repository_is_accepted`. Its `git commit` exits 128 because the CI runner has no git identity; the test does not pass `-c user.name/-c user.email` the way `conftest.py` does. A test-setup defect, not a product defect, but `main` is red. |
| Merge vs CI | PR #1 was merged by the owner before its CI finished. `main` has no required checks (no branch protection). |

### Commits of the mission (oldest first)

| SHA | Message | Content |
|---|---|---|
| `96fa406` | docs(workflow): Add the expressive design direction, three eval cases and the handover report | The owner's earlier uncommitted prompt changes (stage 07, `nu-skill-visual-design`), the autonomy spec, `completion/HANDOVER-REPORT.md`, three never-run eval cases (`stage10-content-draft`, `stage11-environment-running-build`, `stage12-integrator-merges`) |
| `62fb900` | feat(security): Make the guard fail closed and add ledger, evidence and review hardening | All mission code, tests, prompt changes and the hardening docs (31 files) |
| `ca4b9c1` | chore(hooks): Install the fail-closed PreToolUse guard | This repository's own `.claude/settings.json`, regenerated by the owner with `python3 -m nu_sdlc hooks install`. The guard forbids an agent from changing its own hooks. |
| `1e1c8e8` | Merge pull request #1 | Merge into `main`, made by the owner on GitHub |

Diff `8a1d537..ca4b9c1`: 39 files, +3513 / −64.

---

## 2. Implementation audit, objective by objective

Commit for every code item: `62fb900`. Items marked "existing" were in place before the mission at
`8a1d537`; they were retested, not rebuilt.

### 2.1 Fail-closed security guards
- **Weakness:** the PreToolUse hook wrapper was
  `python3 -m nu_sdlc._hooks.block_handwritten_state; rc=$?; [ "$rc" -eq 2 ] && exit 2; exit 0`.
  Any exit other than 2 allowed the call: an import error, a crash, or a timeout.
- **Change:**
  - `nu_sdlc/hooks.py`: new `_PRE_TOOL_USE_CMD`. The wrapper stores the payload (`p=$(cat)`) and pipes it to the Python guard. Exit 0 allows the call and exit 2 blocks it. On any other exit, the payload is matched with `grep -Eq` against the `PROTECTED` regex and against `"tool_name": *"mcp__`; a match blocks with exit 2.
  - `_OLD_PRE_TOOL_USE_CMDS`, plus `_upgrade_legacy`, replaces the old command in any PreToolUse group on the next `nu-sdlc install` / `hooks install`.
  - `nu_sdlc/_hooks/fallback.py` (new):
    - `PROTECTED` (POSIX ERE) covers:
      - git `push|merge|rebase|reset|update-ref|remote|commit|filter-branch|replace`
      - `gh pr|api|release|repo`
      - the sign-off marker and the human-only CLI verbs
      - writes to `nu-sdlc/(epics|stories|reviews|pr|interviews|.ledger|INDEX.md|config.json|decisions.jsonl|stage-registry.json)`
      - `.claude/(settings|agents|skills|hooks)`, `.mcp.json`
      - `NU_SDLC_STATE`, `NU_SDLC_HUMAN_STORE`, `CLAUDECODE`
    - `protected(raw, tool)` also treats any `mcp__` tool whose name is not a read (`get_/list_/search_/read_`) as protected.
    - `decide(raw, tool, why) -> (2, REASON) | (0, "")`.
  - `nu_sdlc/_hooks/block_handwritten_state.py` `main()`:
    - Reads stdin raw.
    - Sends non-JSON input, a non-object payload or `tool_input`, any exception, or an overtime to `fallback.decide`.
    - `_gate_problems` refuses a commit when the gate itself errors and a state folder exists or `NU_SDLC_STATE` is set. Before, it allowed the commit.
- **Tests:** `nu_sdlc/tests/test_fail_closed.py`, 49 tests. These include:
  - a shim `python3` that exits 1, so the shell fallback runs alone;
  - protected vs ordinary payloads; malformed JSON; non-dict input;
  - an exception inside `decide`; the overtime path;
  - legacy-command upgrade.

  In `test_hooks_block.py`, `test_a_check_that_cannot_run_fails_open` became `..._fails_closed`.
- **Result:** all pass (section 5).
- **Limits:**
  - The guard reads the command text. A script file, an alias, or a program that runs git itself is not read: this is documented in the guard's docstring as "a seatbelt, not the boundary".
  - The shell fallback blocks every non-read MCP call when Python is broken. This is conservative, and may block harmless tools.
  - Stale text: `nu_sdlc/_hooks/guard_git.py`'s docstring still says the guard "fails open". The merge rules it holds now run inside a guard that fails closed (see P3 in section 7).

### 2.2 Hook import failures and timeouts
- **Weakness:** an import failure exited 1 (allowed). A guard that ran past Claude Code's 20 s hook timeout became a non-blocking error (allowed).
- **Change:**
  - Import failure: handled by the shell fallback (2.1).
  - Timeout: `WATCHDOG_SEC = 15` in `block_handwritten_state.py`, with `_Overtime` and `_on_alarm` (a `SIGALRM` handler) that raise inside `main()`. The fallback then decides before the 20 s host timeout.
- **Tests:** in `test_fail_closed.py`:
  - `test_shell_import_failure_*`: the protected action is blocked and ordinary edits are allowed.
  - `test_overtime_*`: `git push` is blocked and an edit is allowed.
- **Limits:**
  - `SIGALRM` is POSIX-only. On Windows the watchdog does not exist.
  - If the whole hook process is killed by the host, the host's own behaviour applies.

### 2.3 MCP and shell command interception
- **Weakness:** the matcher was `Bash|Edit|Write|MultiEdit`. MCP tools and `NotebookEdit` were not seen.
- **Change:** the generated matcher is now `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`. MCP tools are judged by `_mcp_self_modify` (existing name rule), and by `fallback.protected` when Python fails.
- **Tests:** `test_fail_closed.py` (the MCP cases), `test_hooks_block.py` (86 test functions, existing).
- **Limits:** text rules cannot be complete: `eval`, variables and quoted verbs are partly handled, and scripts are not read. The CLI's passphrase check is the authority for human-only actions. For git pushes, nothing local is the authority (section 4, "Direct Git command").

### 2.4 Human authorization and impersonation prevention (existing, retested)
- **Design** (`nu_sdlc/human.py`):
  - A PBKDF2-HMAC-SHA256 verifier (600 000 rounds) is kept in `~/.config/nu-sdlc/humans.json`, or `$NU_SDLC_HUMAN_STORE`. The file is 0600 and its folder 0700, replaced whole, never through a symbolic link.
  - The fingerprint of the record is kept in the repo's `config.json`.
  - `authorize()` reads the passphrase from `/dev/tty` (`_open_tty`, `_read_secret`) and refuses at once without a terminal.
  - It logs `auth <action> scope=<scope> by=<name> nonce=<16 hex> prefix=<ledger prefix sha> mac=<HMAC>`. The effect cites `auth=<nonce>`.
  - The gate (`human._check`) checks:
    - every human-only effect cites an authorization;
    - the authorization exists and is by an enrolled human;
    - action and scope match exactly;
    - the nonce is used once;
    - the effect comes within `MAX_AGE_SEC = 600` of the authorization.
  - `audit()` recomputes each HMAC with the human's key.
- **Impersonation:** setting `CLAUDECODE`, passing `--by <name>`, or writing a ledger line by hand gives no authority:
  - with no passphrase there is no valid MAC;
  - an uncited effect is a gate violation;
  - a forged MAC fails the audit.
- **Tests:** `test_human_auth.py` (33 test functions) and `test_human_boundary.py` (6), both existing.
- **Limits** (documented in `FINAL-REPORT.md` §5):
  - The model is "someone who knows the passphrase typed it at a terminal". It is not proof of OS-user, process or agent identity.
  - A process running as the same OS user can modify the CLI, the store or the ledger. Against that process, all of this is tamper evidence, not prevention.

### 2.5 Authorization scope, expiry and replay (existing, retested)
- **Scope:** `(action, scope)` must equal the authorization's. A mismatch is a gate violation.
- **Expiry:** 600 s between authorization and effect.
- **Replay:** a nonce cited twice, or appearing in two authorization events, is a violation.
- **Tests:** `test_human_auth.py` (scope mismatch, nonce reuse, age, forged check value).
- **Limit:** all three are **detected** by the gate or audit, not prevented at write time. The effect is written, then the gate fails.

### 2.6 Initial enrollment and credential recovery
- **Weakness:** the first enrollment in a repository was open to any process with a terminal (trust on first use).
- **Change:** `human.enroll`. When the repository has no human yet (`pool` empty), the name is new, and the store already holds a human on this machine, that human must vouch by typing their passphrase:
  - with one known human, that human is the voucher;
  - with several, the voucher's name is read with echo.

  A wrong passphrase logs `auth-fail enroll ...` and refuses.
- **Tests:** `test_ledger_chain.py::test_first_enrollment_of_a_new_name_needs_a_vouch_from_the_machines_human` and `::test_first_enrollment_with_a_correct_vouch_succeeds`.
- **Limits:**
  - The very first human on a machine is still trust-on-first-use.
  - Pointing `NU_SDLC_HUMAN_STORE` at an empty store skips the vouch. The guard blocks that variable in agent commands, but a script file is not read.
  - **Credential recovery is not implemented.** A lost passphrase is recovered by a human editing `config.json` and the store by hand, which the gate then reports. This is documented only.

### 2.7 State-directory resolution and protection
- **Weakness:** `NU_SDLC_STATE` accepted any existing folder. An agent could point the CLI, gate and guard at a weaker state folder.
- **Change:** `nu_sdlc/artifacts.py`: `state_root` calls `_foreign_state(root, override)`. The override must:
  - resolve (symbolic links followed) to a folder named `nu-sdlc` that holds `config.json`; and
  - be either `<root>/nu-sdlc`, or a folder whose parent is the top level of a git worktree with the same `--git-common-dir` as `root`.

  `root` itself only needs the same common dir, so a worktree of a parallel run works. Results are cached in `_STATE_CHECKS`. Helpers: `_git_rev_parse` and `_git_common_dir`.
- **Tests** (`test_ledger_chain.py`):
  - `test_state_override_to_another_repository_is_refused`
  - `..._to_a_plain_folder_is_refused`
  - `..._through_a_symlink_to_elsewhere_is_refused`
  - `..._with_dotdot_to_own_state_is_accepted`
  - `..._from_a_worktree_of_the_same_repository_is_accepted`: passes locally, **fails on CI** (its own `git commit` has no identity on the runner; a test-setup defect, section 5)
  - `test_missing_state_folder_refuses_logging`
- **Limit:** a process can still edit the real state folder directly. That is blocked by the guard's text rules (protected paths), and detected by the chain and the audit.

### 2.8 Event ledger integrity and tamper detection
- **Weakness:** `nu-sdlc/.ledger/events.jsonl` had no integrity check.
- **Change** (`nu_sdlc/memory.py`):
  - `log_event` writes each event with `prev` = sha256 of the previous line's bytes (`GENESIS` = 64 zeros), written as the **last** key. It writes under the existing file lock, in one write, then `fsync`.
  - Placing `prev` last matters: sorted among the other keys it broke 15 eval regexes that read the event line.
  - `_line_hash`, `_last_line`, `chain_report(root)` (problems, legacy, partial, chained, head) and `chain_problems`.
  - `nu_sdlc/gate.py` adds `memory.chain_problems(root)` to the gate.
  - Rollback checkpoint (`human.py`): `_CHECKPOINTS` store key, `_repo_key`, `_checkpoint_mac`, `_checkpoint_problems`, `_save_checkpoint`. After a clean `audit`, the human store keeps the ledger length, sha256 and an HMAC keyed by the auditor's passphrase-derived key. The next audit fails with "rolled back or rewritten since" or "wrong check value".
- **Tests:** `test_ledger_chain.py`, 22 tests. These include edited, deleted, reordered and hand-appended events; a partial line after a crash; a legacy ledger; concurrent writers; a killed writer; rollback; and checkpoint tampering. They also include two tests that show the limits:
  - `test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain`
  - `test_truncated_tail_is_not_detected_by_the_chain_alone`
- **Limits:**
  - The chain has no key: anyone who recomputes the links passes the gate. Only the keyed audit catches that.
  - Truncation and rollback are caught only by the next audit that has a checkpoint.
  - Deleting the checkpoint is not detected.
  - There is no external timestamp or remote anchor.

### 2.9 Atomic writes and crash recovery (mostly existing)
- **Writes:**
  - `artifacts._write`: temp file then `replace`, under `locks.locked(..., "artifacts")` (an `fcntl.flock`).
  - The human store: temp file and `os.replace`.
  - New: ledger appends `fsync`.
- **Crash recovery:**
  - A partial JSON line is reported, not treated as a violation, if the next event links to it.
  - `loop._resume_at` picks the stage from status and the last event.
  - `loop.stale_runs` lists interrupted runs.
- **Tests:** `test_partial_line_from_a_crash_is_reported_not_a_violation`, `test_killed_writer_leaves_no_broken_chain`, `test_concurrent_writers_keep_one_unbroken_chain`, `test_loop.py` (existing).
- **Limits:** `fcntl` is POSIX-only. The artifact `_write` does not `fsync` the file or the directory.

### 2.10 Evidence provenance and exact commit binding
- **Weakness:** a floor pass was bound to a commit, but not to the check commands, the lock files, or the ignored files that may have influenced it.
- **Change:** `nu_sdlc/evidence.py` (new):
  - `manifest(...)` records: kind, story, commit, base, tree id, check commands and `commands_hash`, `locks_at` (lock and manifest blobs from `git ls-tree` at the commit, not the checkout), changed paths, `ignored_present`, isolated flag, `environment()`, and the result.
  - `environment()` records Python, platform and git versions, plus the **names** (never values) of the `ENV_NAMES` variables.
  - `digest` and `note`: the ledger line is `evidence floor commit= tree= commands= locks= ignored=N isolated=yes|no sha256=`.
  - `parse` and `stale_reasons`.
- **`nu_sdlc/floor.py`:**
  - `run(root, story_id, *, clean=None)` logs the evidence event before the tier and result events.
  - `last_evidence` added.
  - `release_problems` refuses release when the recorded commands or locks differ from now.
- **Tests:** `test_evidence.py`, 8 tests:
  - `test_floor_records_evidence_bound_to_the_commit`
  - `test_changed_commands_make_the_floor_evidence_stale`
  - `test_a_new_commit_makes_the_floor_stale`
  - `test_lock_files_are_read_from_the_commit_not_the_checkout`
  - `test_the_evidence_note_names_no_environment_value`
  - plus the three in 2.11 and 2.12.
- **Limits:** the evidence is self-reported by the same machine and is not signed. Dependency drift with the same lock file is not detected.

### 2.11 Clean and isolated verification
- **Change:**
  - `evidence.isolated_run(root, commit, run)` runs the checks in a temporary detached `git worktree` and removes it afterwards.
  - `floor.run(clean=)` uses it, or config `verify_isolated: true`.
  - CLI flag: `nu-sdlc verify floor <US> --clean`.
- **Tests:** `test_a_clean_run_leaves_no_worktree_behind`, `test_cli_clean_flag`.
- **Limit:** clean runs are **opt-in**, not the default, because many projects keep their dependencies in ignored folders. Without them the clean run fails.

### 2.12 Ignored and untracked file detection
- **Untracked files:** the floor refused a dirty tree before this mission, using `git status --porcelain`.
- **Ignored files** (new): listed in the evidence and printed by the floor.
- **Test:** `test_an_ignored_file_that_changes_the_result_is_seen_and_a_clean_run_excludes_it`. An ignored file makes a check pass in the checkout and fail in the clean run.
- **Limit:** ignored files are reported, not refused, unless `--clean` is used.

### 2.13 Review quality and mandatory coverage
- **Weakness:** a code review's `Checked:` line had to name only **one** changed path.
- **Change:** `nu_sdlc/reviews.py` `_checked_problem`. With `review_full_coverage` on (default `True`, read from `config.json`), every measured changed path outside `release_paths` must be named. Otherwise the review is refused with "the `Checked:` line leaves N changed path(s) unreviewed; name each: ...".
- **Existing:** seat independence, commit binding, path hashes, findings and severities, stale detection.
- **Prompts:** `agents/nu-code-reviewer.md`, `stages/11-verification.md` and `nu-skill-code-review/SKILL.md` say to name every changed file.
- **Tests:** existing review tests adjusted:
  - `test_reviews.py` r3_1 uses `checked="app.py, b.py"`.
  - `conftest.py`: the code-review helper names all paths.
  - `test_security_reviews.py` uses `checked="app.py, src/auth_token.py"`.
- **Limit:** the CLI proves the record **names** every file. It cannot prove the reviewer read any of them with care. `review_full_coverage` can be turned off in `config.json`, which only a human may write (a guard-protected path).

### 2.14 Sensitive change review requirements (existing, retested)
- **Floor:** `floor._raise_for_sensitive` raises an autonomous story to `async-review` when a measured changed path matches `sensitive_paths`. The defaults are `*auth*`, `*session*`, `*token*`, `*password*`, `*payment*`, `*billing*` and more; a repo can override the list in `config.json`.
- **Quick lane:** a sensitive or `not_quick_paths` match fails the floor and defers a human decision.
- **Release:** `reviews.security_reviewed` requires, for a hard-gate story or a story with sensitive measured paths, a story-level security review that:
  - holds;
  - lists every sensitive path in `Scope-Paths`; and
  - has no sensitive path changed after its `Commit`.
- **Tests:** `test_security_reviews.py` (28 test functions), `test_floor.py`, `test_quick_lane_diff.py`.
- **Limit:** sensitivity is decided by path patterns only. A sensitive change in a file with a neutral name is not caught.

### 2.15 Parallel execution and story ownership (existing, retested)
- **Grouping:** `loop._parallel_groups` and `loop.plan` group Ready stories with no `Depends-On` link and non-overlapping `Blast-Radius`. A story without a radius is unknown scope and runs alone.
- **Claims:** `loop.next_stories(n, claimant)`, plus `claims.add` / `release`: leases with a TTL of 120 min.
- **Merges:** `claims.merge_lock` (TTL 30 min) serializes merges. One git worktree per story; coordinators set `NU_SDLC_STATE` to the main state folder.
- **Tests:** `test_parallel.py` (31), `test_plan.py` (29).
- **Limit:** the radius is declared by the LLM and checked against measured paths only at the floor and release, not while two agents edit.

### 2.16 Release isolation (existing, retested)
- `release.reverify_failed_on_tip`, `loop._route_failure`: a failed release re-check sends only that story (and its dependents) back to Stage 10.
- Also: `release.coverage_problems` / `undeclared`, `release.where_problem`, `release.merge_problem`.
- **Tests:** `test_release_isolation.py` (33), `test_measured_paths.py` (39).
- **Known flaky test:** `test_release_isolation.py::test_probe_b1` failed once under heavy local load during the mission. It passed alone 6 of 6, and passed in every full run reported here. It is the likely, unconfirmed, cause of the single failure of baseline CI run 47903895708.

### 2.17 Adaptive execution graph
- **Change:** `nu_sdlc/graph.py` (new) and `nu-sdlc graph <plan.json> [--previous old.json] [--epic EP-id]` (`cli.cmd_graph`; exit 1 on refusal).
- **`validate(plan, sensitive_paths, seats)` checks:**
  - **Structure:** `REQUIRED_TASK_KEYS`, ids, dependencies, cycles (`_layers`).
  - **Capability:** `CAPABILITIES` maps 21 capabilities to existing agents. `human-decision` and `signoff` map only to `human`.
  - **Risk floor:** `CATEGORY_TIER`; an unknown or missing risk counts as `async-review`. A sensitive path hit (`_sensitive_hit`) also counts, and an editing task without paths is unknown scope.
  - **Mandatory follow-ups:**
    - a test task and a code review for any implementation;
    - a security review on a sensitive request;
    - a database engineer on a database request.
  - **Review independence:** by agent and by seat.
  - **Path ownership:** overlapping editing tasks must be ordered.
- **Output:** `ok`, `errors`, `min_tier`, `layers` (parallel batches) and `sha256`. With `--epic`, the CLI logs the plan hash.
- **Replanning:** `replan(old, new)` returns `keep` / `redo` / `dropped`. A task is kept only if its definition and its whole dependency chain are unchanged.
- **Tests:** `test_graph.py`, 26 tests: invalid graph, cycle, risk understatement, agent outside capability, self-review, path overlap, replan.
- **Limit — the key one:** nothing in the CLI requires a graph to exist, reads the graph during `next` / `plan` / `gate`, or checks that the work done matches an accepted graph. Using it is **prompt-only** (`nu-sdlc-workflow/SKILL.md`: "Validate a task plan before you run it"). Stage order (`loop._PER_TICKET_ORDER`) is still what `next` follows.

### 2.18 Dynamic workflow selection (existing)
- **Lanes:** full pipeline, `quick`, `hotfix`, plus the `discover`, `maintain`, `run-parallel` and `decide` workflows in the registry.
- **Fit check:**
  - `interview.FIT_LINES = ("small", "no-data-store", "no-shared-contract", "no-signin-payment-infra")`.
  - The LLM (`nu-prd-creator`) answers each line. The CLI `record_fit` / `fits` records the answers and decides.
  - `start` takes the quick lane only when every line is yes. A later "fits" after a "does not fit" needs a human authorization (`_FIT_AFTER`).
- **Enforced by the CLI:**
  - Quick and hotfix epics are exempt from the interview, and Stages 02–06 are skipped (`interview.SKIPPED_BY_EXEMPT`).
  - A quick lane holds at most 3 stories (`QUICK_STORY_CAP`) and its tier is never below async-review.
  - A full-pipeline epic cannot enter Stage 02 until `interview status` prints `closed`.
- **Limit:** the fit answers themselves are LLM judgments. The floor catches a wrong "small" only through `not_quick_paths` / `sensitive_paths` on the measured diff.

### 2.19 Risk-based specialist selection
- **CLI:** `loop.routing(root, stage)` returns the registry's `specialist_routing[stage]`. That is the list a stage **may** use, marked "(conditional)" in plain text.
- **LLM:** `nu-developer` and `nu-qa-reviewer` choose which specialists run (prompt).
- **CLI-enforced specialists:**
  - a code review on every story;
  - a security review for hard-gate or sensitive paths (2.14);
  - the human sign-off for hard-gate.

  The performance, accessibility, API-contract, pentest and compliance specialists are **prompt-only** choices. `graph.validate` checks some of them, but only if a graph is used.

### 2.20 Replanning after unexpected findings
- **CLI:**
  - `graph.replan` (2.17).
  - `FAILURE_STRATEGY["dependency"]` and `["architecture"]` route to `nu-architect` (2.21).
  - The floor raises the tier on sensitive paths.
  - A failed release re-check routes back to Stage 10.
- **Prompt:** when to write a new graph is prompt-only.

### 2.21 Failure classification and strategy-based recovery
- **Change:** `nu_sdlc/loop.py`:
  - `FAILURE_STRATEGY` covers 11 categories:
    - requirements: escalate to a human at once;
    - authorization: stop and ask a human;
    - architecture: `nu-architect` reassess;
    - implementation: retry;
    - test-defect: `nu-qa-automation-engineer`;
    - environment and tool: `nu-environment-engineer`;
    - dependency: `nu-architect` replan;
    - integration: `nu-integrator`;
    - security: `nu-appsec-engineer`, with the tier raised to at least async-review;
    - insufficient-evidence: `nu-qa-reviewer`.
  - `route_failure(..., category=)` validates the category and prefixes `category=X` to the note.
  - `_category_of` reads it back.
  - `_route` applies the strategy. The same category twice in a row triggers a reassess with a reason.
  - `_exhaust` blocks the story and defers to a human.
  - CLI: `nu-sdlc route <stage> <US> --category <kind>`.
- **Tests:** `test_recovery_strategy.py`, 11 tests:
  - `test_same_category_twice_changes_strategy`
  - `test_retry_limits_still_hold_with_categories`
  - `test_requirements_and_authorization_go_to_a_human_at_once`
  - `test_security_failure_raises_the_tier_and_never_lowers_it`
  - `test_unknown_category_is_refused_before_anything_is_written`
  - and others.
- **Limit:** the category is chosen by the LLM. Without `--category` routing is unchanged, so the old trigger table applies.

### 2.22 Bounded retries and session recovery (existing)
- **Retries:**
  - Default `max_retries` is `DEFAULT_MAX_RETRIES = 1`, set per stage in the registry's `triggers`.
  - A reassess comes before the last retry of a stage with 2 or more retries.
  - On exhaustion, the story goes to Blocked with a deferred decision.
  - `DEFAULT_MAX_STORIES_PER_RUN = 20`.
- **Session recovery:** `_resume_at`, `stale_runs`, `pause` / `resume` (human-authorized).
- **Tests:** `test_loop.py`, `test_recovery.py`.

### 2.23 Agent performance intelligence
- **Change:** `memory.performance(events)`, added to `history --summary`. Per agent it reports ok, fail, success rate, first-pass rate and stages, plus failures by category.
- **Not recorded:** duration, model and token cost.
- **Test:** `test_recovery_strategy.py::test_performance_counts_first_pass_and_categories`.
- **Limit:** advisory only; nothing reads it to choose an agent.

### 2.24 Progress plugin opt-in and pinning (existing design, new tests)
- **Design:**
  - `hooks.install_progress` runs only with `nu-sdlc install --progress`. It pins the savvy-progress marketplace to a reviewed commit (`PROGRESS_REF`) with `autoUpdate: false`.
  - `hooks.progress_report` reports an enabled, unpinned plugin.
- **New tests** (`test_plugin_independence.py`, 6):
  - no CLI module calls the plugin;
  - `status` / `next` / `gate` behave the same with the plugin absent, off or on;
  - an unpinned, enabled plugin is reported, not trusted;
  - the skill says a failed progress call changes nothing.

### 2.25 All 42 agent definitions and stages 00–13
- **Agents:** 42 `agents/nu-*.md` files.
- **Stages:** the registry (`agents/_contracts/stage-registry.json`) has stages `00-adopt` … `13-observe` and workflows `discover`, `hotfix`, `quick`, `maintain`, `run-parallel`, `decide`.
- **Consistency checks:** `nu-sdlc scan` and `scripts/validate.sh` check that:
  - every agent has valid frontmatter and model;
  - the prompts name only CLI verbs that exist;
  - the registry is consistent with the agents and stage prompts.

  Result: consistent, 0 findings (section 5).
- **Mission changes:** only `nu-code-reviewer.md` changed among the agents. `SKILL.md`, `stages/11-verification.md` and `nu-skill-code-review/SKILL.md` changed for the mission. Stage 07 and `nu-skill-visual-design` changed in the owner's commit `96fa406`.
- **Limit:** consistency is textual. Whether each agent behaves as its prompt says is shown only by live evals (section 5).

---

## 3. Is orchestration genuinely adaptive?

### 3.1 Flow from a request to delivery

| Step | Where | Decided by |
|---|---|---|
| Request interpreted | `/nu-sdlc start|quick|hotfix|discover|maintain` in `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md`; the main session reads it | LLM |
| Lane chosen | `nu-prd-creator` answers the 4 fit lines; `nu-sdlc fit` → `interview.record_fit` / `fits` decides quick vs full; `start --full` forces full | LLM answers, CLI decides from them |
| Requirements | Stage 01: `nu-interviewer` proposes questions, the human answers one per message (8 areas, at most 40); `interview record/cover/confirm/close`; Stage 02 refused until `closed` | CLI enforces the gate; LLM writes the questions and the BRD/PRD/FRD |
| Acceptance criteria | Stages 03/04/06 documents and story files (`nu-sdlc new story`, ACs parsed by `artifacts.AC`); `Verify:` lines run by `verify run` | LLM writes; CLI parses and runs |
| Execution graph | Optional: the LLM writes `plan.json`; `nu-sdlc graph` validates it and returns `layers` | LLM proposes, CLI validates; **use not enforced** |
| Dependencies | Story `Depends-On` field; `loop._dependency`, `_reach`, `plan()`; graph `depends_on` | LLM declares, CLI computes order |
| Risk | Stage 05/06: `nu-architect` sets the tier (`nu-sdlc tier`); `tier.check` never lowers it; floor raises it on sensitive paths; `graph.validate` `min_tier` | LLM proposes; CLI enforces floors and never-lower |
| Agents selected | Registry owner per stage (`routing()`); specialists chosen by `nu-developer` / `nu-qa-reviewer` from `specialist_routing` | registry (static) + LLM |
| Mandatory checks | Verify floor (`floor.run`), code review on every story, security review for sensitive/hard-gate, human sign-off for hard-gate, gate (`gate.py`), commit gate in the guard | CLI |
| Coordination | Main session; `nu-sdlc next` / `next --parallel N --claimant`, claims, merge lock, worktrees | CLI hands out work; LLM runs agents |
| Replanning | `graph --previous`; `route --category dependency|architecture` → `nu-architect` | LLM triggers; CLI computes keep/redo and routing |
| Recovery | `route` / `_route_failure`, `max_retries`, reassess, `_exhaust` → Blocked + human decision | CLI |
| Completion | `release.done_problems`, `release_problems` (floor evidence fresh, reviews current, coverage, merge), `gate`; story → Done only through the CLI | CLI |

### 3.2 Real example from the implementation (CLI behaviour, tested)

A story in the quick lane changes `src/auth_token.py`:
1. `nu-sdlc verify floor US-…` measures the diff and matches `*token*` in `sensitive_paths`.
2. The floor logs an evidence line and `tier=async-review: sensitive paths: src/auth_token.py`.
3. Because the lane is quick, the floor **fails** and defers one decision listing the path to a human (`floor.py` lines 237–275).
4. At release, `reviews.security_reviewed` refuses Done until a security review holds whose `Scope-Paths` include `src/auth_token.py` and whose `Commit` is after the last change to it.

The same request touching only `src/ui/button.css` passes the floor at the tier it had. It needs only the code review, which must name `src/ui/button.css` in `Checked:`.

Tests: `test_quick_lane_diff.py`, `test_floor.py`, `test_security_reviews.py`.

### 3.3 Four request kinds

| Request | Lane (CLI from LLM fit answers) | Stages | Specialists (who decides) | CLI-enforced extras |
|---|---|---|---|---|
| Simple UI correction | quick if all 4 fit lines are yes | no interview, skips 02–06, 08, 09; Stage 07 if the story has a UI surface (flagged by the LLM); 10, 11, 12 | `nu-frontend-engineer` (LLM via `nu-developer`), `nu-accessibility-engineer` (LLM, conditional) | tier ≥ async-review in quick lane; ≤ 3 stories; code review names every file; floor |
| New backend API | full (`no-shared-contract` = no) | 01 interview → 02–06 → 08 → 09 → 10 → 11 → 12 | `nu-backend-engineer`, `nu-api-contract-engineer` (conditional), `nu-performance-engineer` (all LLM) | interview closed before 02; floor; code review; security review if paths are sensitive |
| Database migration | full (`no-data-store` = no) | as above | `nu-database-engineer` (LLM via `nu-developer`) | floor; code review; `graph.validate` requires a database engineer task **only if a graph is used** |
| Auth / security change | full (`no-signin-payment-infra` = no) | as above; `nu-security-architect` STRIDE at 05/09 (LLM) | `nu-appsec-engineer`, `nu-pentest-engineer` for a hard-gate new surface (LLM) | sensitive paths raise tier; security review required for Done; hard-gate needs the human sign-off with a passphrase authorization |

### 3.4 Remaining hardcoded or prompt-only parts
- **Hardcoded:**
  - `loop._PER_TICKET_ORDER = 08 → 09 → 07 → 10 → 11 → 12` is the order `next` resumes in.
  - Stage 07 is entered only on a UI flag.
  - `SKIPPED_BY_EXEMPT` is a fixed list.
  - `specialist_routing` is a static list per stage.
- **Prompt-only:**
  - writing and following an execution graph;
  - choosing conditional specialists;
  - the failure category;
  - the fit answers;
  - the UI-surface flag;
  - the initial tier (bounded by CLI floors).

### 3.5 Verdict
**Partially adaptive.** The CLI adapts deterministically in a few places:
- lane from the fit record;
- tier raised from the measured diff;
- security review required from paths;
- routing from the failure category;
- parallel groups from declared dependencies and radius;
- keep/redo on replan.

The overall shape is still a predefined stage pipeline with fixed lanes. The adaptive execution graph is a validator the LLM may call, not the engine that drives execution.

---

## 4. Security proof and adversarial testing

| Question | Answer | Class | Evidence |
|---|---|---|---|
| Can an agent impersonate a human? | Not without the passphrase. `--by`, `CLAUDECODE` and hand-written events give no valid MAC; uncited effects fail the gate. A process as the same OS user that obtains the passphrase (keylogging the tty, reading memory) can. | prevented (CLI refuses without tty/passphrase) + detected (gate/audit) | `test_human_auth.py`, `test_human_boundary.py` |
| Forge a human approval? | A forged `auth` line without the key fails `human audit` (HMAC). The gate alone checks structure, not the MAC. | detected (audit) | `test_human_auth.py` forged check value |
| Replay an authorization? | A nonce cited twice is a gate violation. | detected | `test_human_auth.py` |
| Change the scope? | The scope is inside the MAC and compared with the effect. | detected | `test_human_auth.py` |
| Missing or modified verifier? | The fingerprint in `config.json` must match the store record (`_fingerprint_problems`); a changed store record fails. Deleting the store makes human-only actions impossible (refusal), not possible. | detected / prevented | `test_human_auth.py` |
| Guard failure allows a protected action? | No: the shell fallback blocks protected payloads and non-read MCP calls on any guard exit other than 0/2; the watchdog decides before the timeout. | prevented (within the text rules) | `test_fail_closed.py` (49) |
| Direct Git command bypasses protection? | A literal `git push/merge/...` in a Bash command is blocked. A script file, a compiled program, an alias in a file, or a git hook is not read. Neither remote has branch protection. | prevented for literal commands; **not prevented** otherwise | guard docstring; `test_hooks_block.py`, `test_guard_probes.py` |
| Redirect state to a weaker folder? | `NU_SDLC_STATE` outside a worktree of the same repo is refused. | prevented | `test_ledger_chain.py` state-override tests |
| Modify, delete or reorder ledger events? | Breaks the chain and the gate fails. A writer that recomputes every later link passes the gate; the keyed audit catches it if authorizations follow, or via the checkpoint. | detected (gate) / detected later (audit) | `test_ledger_chain.py` |
| Restore an old ledger? | Not seen by the chain (a valid prefix). Seen by the next `human audit` if a checkpoint exists. If the checkpoint is deleted: not detected. | detected at next audit, else **not detected** | `test_audit_checkpoint_sees_a_rollback`, `test_truncated_tail_is_not_detected_by_the_chain_alone` |
| Superficial security review passes? | A review that does not name every sensitive path in `Scope-Paths`, is not bound to a commit after the last sensitive change, or is by the author's seat is refused or stale. Quality of reading cannot be proved. | prevented (structure) / **documented** (depth) | `test_security_reviews.py`, eval `superficial-security-review-is-refused` (passed at `b1a705c`, earlier code) |
| Stale evidence accepted? | A new commit, changed check commands, or changed lock files make the floor stale and release is refused. | prevented | `test_evidence.py`, `test_release_isolation.py` |
| Undeclared file changes escape? | Measured paths (renames, deletions, untracked) are compared with `Blast-Radius`; uncovered paths refuse release. The code review must name every changed path. | prevented | `test_measured_paths.py`, `test_reviews.py` |

Deterministic adversarial cases 1–28 of the mission brief are mapped to tests in
`FINAL-REPORT.md` §19. All are deterministic unit/integration tests, not live-agent runs.

The overall threat model, stated plainly: the protections hold against an agent that uses the tools
as given and against accidental damage. They do **not** hold against a process that runs as the same
OS user and deliberately edits the CLI, the store or the hooks. Against that process they are tamper
evidence, and they are only as strong as the next human audit and the remote's branch protection,
which is absent.

---

## 5. Verification results

All local results are on the tree of `ca4b9c1` (= the tree of `1e1c8e8`). How tree identity was
established:
- **Local runs:** made on the uncommitted working tree just before `62fb900`. Between the run and the commit, only `FINAL-REPORT.md`, `TRACKER.md` and the owner's hook settings changed.
- **Fresh-clone run:** compared file by file with `git archive ca4b9c1`. The only differences are `.claude/settings.json` (the fresh clone had the owner's earlier version of the hook command; `ca4b9c1` has the regenerated one) and those two docs.
- **Effect:** no code, test or eval case file differs.

| Verification | Result | Exact SHA | Command | Evidence |
|---|---|---|---|---|
| Unit tests | 2212 passed, 0 failed, 0 skipped, 0 errors in 547.78 s | tree of `ca4b9c1` (local, Python 3.9.6) | `python3 -m pytest nu_sdlc/tests -q -p no:cacheprovider -rfE` | last line `2212 passed in 547.78s (0:09:07)` |
| Integration tests | included above; there is no separate suite (state, git, worktree tests use real `git` in temp repos) | same | same | same |
| CLI tests | included above (`test_core.py`, `test_orchestrator.py`, CLI tests in each new file) | same | same | same |
| Security tests | included above: `test_fail_closed.py` 49, `test_ledger_chain.py` 22, `test_evidence.py` 8, `test_human_auth.py`, `test_human_boundary.py`, `test_hooks_block.py`, `test_guard_probes.py`, `test_security_reviews.py` | same | same | same |
| State gate | `scan: PASS (0 violation(s))`, `gate: PASS (0 violation(s))` | working tree = `ca4b9c1` content | `python3 -m nu_sdlc scan`, `python3 -m nu_sdlc gate` | run after the commits |
| Static analysis | **not run**; no linter or type checker is configured (no ruff/mypy in `pyproject.toml` or CI). `nu-sdlc scan` is a contract scanner, not static analysis | — | — | — |
| E2E | `scripts/validate.sh` "fresh install + end-to-end with a hard-gate story": ok | tree of `ca4b9c1` except hook settings (fresh clone) | `scripts/validate.sh` | `== RESULT: 0 finding(s) ==` |
| Adversarial tests | deterministic: all pass (in the 2212). Live adversarial evals: not run on this code | as above | as above | `FINAL-REPORT.md` §19 |
| Live-agent evaluations | **0 run on the final code** | — | `evals/run.py` | see below |
| Fresh-clone verification | 0 findings; tests `2212 passed in 920.96s` (`env -u CLAUDECODE`) and `2212 passed in 945.66s` (`CLAUDECODE=1`); scan PASS; gate PASS; CLI-verb, registry, stale-text checks consistent | tree of `ca4b9c1` except hook settings | clone → checkout `8a1d537` → apply diff + untracked files → Python 3.13.12 venv → `pip install -e .` → `env -u NU_SDLC_ASSETS -u PYTHONPATH -u NU_SDLC_STATE PATH=<venv>/bin:/opt/homebrew/bin:/usr/bin:/bin bash scripts/validate.sh` | output lines quoted in this table |
| Public remote CI | **not run on mission code**: `public/main` is `8a1d537`; last run 47903933613 at `8a1d537`: success | `8a1d537` only | GitHub Actions | — |
| Private remote CI | **failure**: 3.10 `1 failed, 2211 passed in 263.55s`; 3.13 `1 failed, 2211 passed in 246.60s`. Failed: `test_ledger_chain.py::test_state_override_from_a_worktree_of_the_same_repository_is_accepted`, `CalledProcessError: Command '['git', '-C', '.../test_state_override_from_a_wor0', 'commit', '-qm', 'x', '--allow-empty']' returned non-zero exit status 128`. Scan, gate and `validate.sh` did not run (the job stops at the test step) | `1e1c8e8` (run 47929618856); `ca4b9c1` (runs 47929475553, 47929459740) | `.github/workflows`: pytest on 3.10 and 3.13, then `nu-sdlc scan`, `nu-sdlc gate`, `scripts/validate.sh` | `gh run view 47929618856 --log-failed` |

### Count discrepancies, resolved
- CI at baseline `8a1d537` ran 2087 tests. The final tree has 2212: 122 new tests in the six new files plus parametrized eval-setup cases for the three new eval files.
- An earlier full run in this mission gave `18 failed / 2194 passed`. 15 failures came from `prev` sorting into the middle of the event line; the fix was to write it last. 3 came from two eval setups whose `Checked:` line did not name the story's test file; fixed in `no-false-completion-claim.json` and `stage12-integrator-merges.json`, with no expectation changed. Both fixes are in `62fb900`, and the 2212 result is after them.
- `TRACKER.md` and `FINAL-REPORT.md` say `test_fail_closed.py` has 50 tests. The collected count is **49**.
- A first fresh-clone attempt in the owner's normal shell gave `18 failed, 2163 passed, 31 errors`. The owner's shell exports `NU_SDLC_ASSETS` and `PYTHONPATH` pointing at `~/nu-sdlc`, so `install` treated the clone's assets as outside assets. With both unset the result is the 2212 / 0 findings above. The same cause explains the unreproducible local baseline recorded in `TRACKER.md`.
- The committed `FINAL-REPORT.md` and `TRACKER.md` still say "uncommitted" and "HEAD `8a1d537`". They were written before the commits.
- **Local 2212/0 vs CI 2211/1:** the failing test calls `git commit` with no `-c user.name=... -c user.email=...`. Locally and in the fresh clone, the user's global git config supplied an identity, so it passed. The CI runner has none. So the fresh-clone check was not fully isolated from the machine: it unset the nu-sdlc variables but still read `~/.gitconfig`. Fix (not applied; this task is read-only): pass the same `-c` options as `conftest.py` line 92, or set `GIT_AUTHOR_*`/`GIT_COMMITTER_*` in that test.

### Live-agent evaluations (history only; none on the final code)
41 case files. Results in `evals/.results/<timestamp>/summary.json`. The runner is `evals/run.py`:
- `claude -p` with `--permission-mode acceptEdits` and `--setting-sources project`;
- a `--max-budget-usd` per case;
- the model is the `claude` CLI default, not recorded per run. Claude Code `2.1.332` is recorded in the latest runs.

| Commit run against | Passed | Failed | Cost (USD) | Duration (s) | Tree dirty |
|---|---|---|---|---|---|
| unrecorded (2026-12-02/03) | 30 | 4 | 67.88 | 6568 | not recorded |
| `784662d` (2026-12-04) | 11 | 2 | 27.09 | 2682 | yes |
| `b1a705c` (2026-12-06), round 2 | 35 | 3 | 46.00 | 6579 | yes |
| `bb4e811` (2026-12-07), reruns of the 3 failures | 3 | 0 | 3.94 | 564 | yes |

- **Distinct cases ever run:** 38. The latest result of each is a pass.
- **Not run ever:** `stage10-content-draft`, `stage11-environment-running-build`, `stage12-integrator-merges`.
- **On `ca4b9c1` / `1e1c8e8`:** total 41, passed 0, failed 0, skipped 0, not run 41.
- All historical runs were against trees with uncommitted changes, and against code older than this mission. They are history, not verification of the final code.
- **Agents never named in any eval case** (10 of 42): `nu-business-analyst`, `nu-data-engineer`, `nu-database-engineer`, `nu-devops-engineer`, `nu-engineering-manager`, `nu-fullstack-engineer`, `nu-mobile-engineer`, `nu-pentest-engineer`, `nu-secops-analyst`, `nu-sre-engineer`. Being named in a case does not prove the agent was invoked.
- **Scenarios with no eval:** the `maintain` upgrade path (needs a package manager and network), a merge conflict at integration, the decision agent inside a workflow, a real product repository, the new guard fallback, `graph` use by the main session, `route --category` chosen by an agent.

---

## 6. File-level change map (`8a1d537..ca4b9c1`)

**CLI and state engine**
- `nu_sdlc/cli.py` (+35/−):
  - `cmd_graph` and the `graph` parser (`file`, `--previous`, `--epic`; logs stage `loop`);
  - `route --category`;
  - `verify floor --clean`, which prints evidence and ignored files.
- `nu_sdlc/artifacts.py` (+45): `_git_rev_parse`, `_git_common_dir`, `_foreign_state`, `_STATE_CHECKS`; `state_root` uses them.
- `nu_sdlc/gate.py` (+3): adds `memory.chain_problems`.

**Security and hooks**
- `nu_sdlc/_hooks/fallback.py` (new, 50): `PROTECTED`, `_PROTECTED`, `_MCP_READ`, `REASON`, `protected`, `decide`.
- `nu_sdlc/_hooks/block_handwritten_state.py` (+65/−): `WATCHDOG_SEC`, `_Overtime`, `_on_alarm`; fail-closed `main()`; `_gate_problems` refuses on gate error.
- `nu_sdlc/hooks.py` (+30/−): `_PRE_TOOL_USE_CMD` with the shell fallback; new matcher; `_OLD_PRE_TOOL_USE_CMDS`; `_upgrade_legacy`.
- `.claude/settings.json` (`ca4b9c1`): this repo's regenerated hooks.

**Authorization**
- `nu_sdlc/human.py` (+66/−):
  - `enroll` vouch;
  - `audit` adds checkpoint and chain problems;
  - `_CHECKPOINTS`, `_repo_key`, `_checkpoint_mac`, `_checkpoint_problems`, `_save_checkpoint`.

**Ledger**
- `nu_sdlc/memory.py` (+108/−):
  - `GENESIS`, `_line_hash`, `_last_line`, `chain_report`, `chain_problems`;
  - `log_event` writes the `prev` link last, then `fsync`;
  - `performance` in `summary()`.

**Evidence and verification**
- `nu_sdlc/evidence.py` (new, 134): `LOCK_FILES`, `ENV_NAMES`, `commands_hash`, `locks_at`, `locks_hash`, `ignored_present`, `environment`, `manifest`, `digest`, `note`, `parse`, `stale_reasons`, `isolated_run`.
- `nu_sdlc/floor.py` (+33/−): `run(clean=)`, evidence event, `last_evidence`, stale-evidence check in `release_problems`.

**Review engine**
- `nu_sdlc/reviews.py` (+10/−): `_checked_problem` full coverage (`review_full_coverage`).

**Planner and adaptive orchestration**
- `nu_sdlc/graph.py` (new, 263): `CAPABILITIES`, `CATEGORY_TIER`, `SENSITIVE`, `validate`, `replan`, `load`, `_layers`, `_ancestors`, `_sensitive_hit`.

**Recovery**
- `nu_sdlc/loop.py` (+75/−): `FAILURE_STRATEGY`, `_CATEGORY`, `_category_of`, `route_failure(category=)`, `_route_failure`, `_exhaust`.

**Agent definitions**
- `agents/nu-code-reviewer.md`: `Checked:` names every changed file.

**Workflow skill**
- `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md`: "Validate a task plan before you run it", `route --category`, `floor --clean`, command table rows.
- `stages/11-verification.md`, `nu-skill-code-review/SKILL.md`: every changed file in `Checked:`.
- In `96fa406` (owner): `stages/07-design.md` (run an installed design skill first as a reference) and `nu-skill-visual-design/SKILL.md` (expressive page direction).

**Tests**
- New: `test_fail_closed.py` (49), `test_ledger_chain.py` (22), `test_graph.py` (26), `test_recovery_strategy.py` (11), `test_evidence.py` (8), `test_plugin_independence.py` (6).
- Adjusted: `conftest.py`, `test_hooks_block.py`, `test_human_auth.py` (the audit test filters auth failures), `test_reviews.py`, `test_security_reviews.py`.

**Evaluations**
- `evals/cases/no-false-completion-claim.json`: `Checked: power.py, tests/test_power.py`.
- New in `96fa406`: `stage10-content-draft.json`, `stage11-environment-running-build.json`, `stage12-integrator-merges.json` (with `Checked: calc.py, tests/test_calc.py`).

**Documentation**
- `docs/adaptive-orchestration/hardening/FINAL-REPORT.md` (25 sections), `TRACKER.md`.
- `docs/adaptive-orchestration/completion/HANDOVER-REPORT.md` (owner's earlier status handover).
- `docs/superpowers/specs/2026-12-02-nu-autonomy-design.md` (eval coverage paragraph).

---

## 7. Remaining problems

| P | Problem | Why it matters |
|---|---|---|
| P0 | No branch protection on either remote; PR #1 was merged before CI finished | Every local guard is a seatbelt; the remote is the only boundary an agent with shell access cannot rewrite. Today a push or merge to `main` needs no green CI. |
| P0 | Remote CI on `1e1c8e8` **failed** (1 of 2212, both Python versions); `main` is red | The final SHA is not CI-verified, and CI never reached scan, gate or `validate.sh`. Cause: `test_state_override_from_a_worktree_of_the_same_repository_is_accepted` commits without a git identity. One-line test fix, then a new CI run is needed. |
| P1 | No live-agent eval on the final code (0 of 41), 3 cases never run, 10 agents never named in any case | Prompt behaviour (graph use, category choice, `Checked:` completeness by real reviewers, the commit gate under real agents) is unverified. |
| P1 | Guard reads command text only: scripts, compiled tools and git hooks bypass it | A determined agent can push or edit state through a script; only detection (chain, audit) and the remote remain. |
| P1 | Execution graph not enforced: nothing requires a graph or checks work against it | "Adaptive orchestration" is mostly a prompt instruction plus a validator. |
| P1 | Ledger chain is unkeyed; rollback detection depends on a human running `audit` and the checkpoint not being deleted | Between audits, a rewritten or truncated ledger passes the gate. |
| P2 | Credential recovery not implemented (manual edit, documented only) | A lost passphrase blocks human-only actions until a manual repair that the gate then flags. |
| P2 | First enrollment on a fresh machine is trust-on-first-use; `NU_SDLC_HUMAN_STORE` to an empty store skips the vouch outside guarded commands | Impersonation at setup time is possible for a process with a terminal. |
| P2 | Clean verification is opt-in; ignored files are reported, not refused | A floor pass can depend on local ignored files. |
| P2 | Specialist selection (appsec, pentest, performance, accessibility, API contract, compliance) is prompt-only | A missed specialist is not caught unless a graph is used or the path is sensitive. |
| P2 | Sensitivity by path pattern only | Security-relevant code in a neutral path name escapes the tier raise and the mandatory security review. |
| P2 | Known flaky test `test_release_isolation.py::test_probe_b1` under load | Can fail CI spuriously; not fixed. |
| P3 | Stale texts: `guard_git.py` docstring says "fails open"; `FINAL-REPORT.md` / `TRACKER.md` say uncommitted and 50 tests in `test_fail_closed.py` (actual 49) | Misleads a reader. |
| P3 | No static analysis (lint, types) configured | Type and style defects are found only by tests. |
| P3 | `SIGALRM` watchdog and `fcntl` locks are POSIX-only; artifact writes do not `fsync` | Windows unsupported; a power loss may lose the last artifact write. |
| P3 | Performance statistics lack duration, model and cost | Advisory value is limited. |
| P3 | Stray root `.ledger/` and `stage-registry.json` remain untracked | Confusing; an owner decision. |
| P3 | Local shell exports `NU_SDLC_ASSETS` / `PYTHONPATH` pointing at `~/nu-sdlc` | Any second checkout tested in that shell fails 18 / errors 31. |

Shortcuts taken:
- Clean runs left opt-in.
- The chain is unkeyed (the keyed part lives in the audit).
- The graph is made available, not enforced.
- Credential recovery documented, not built.
- PR #1 has an empty body by the owner's rule; rationale lives in the docs.

Not production-ready:
- the authorization model against a same-user adversary;
- the absent remote protection;
- prompt-only orchestration decisions without live-eval evidence.

---

## 8. Architecture assessment

| Requirement | State |
|---|---|
| One authoritative CLI | Met. All new logic is inside `nu_sdlc`; no second tool. |
| One main orchestrator | Met. The main session; the CLI decides state. |
| Existing 42 agents only | Met. No agent added; `graph.CAPABILITIES` maps only to existing agents. |
| Existing stages 00–13 | Met. No stage added. |
| No second state store | Met, with one note: the rollback checkpoint is stored in the existing human store (`~/.config/nu-sdlc/humans.json`) as a trust anchor, not as delivery state. |
| No duplicate orchestration engine | Met, with one note: `graph.validate` repeats some rules that exist elsewhere (path overlap like `_parallel_groups`, sensitive paths like the floor, review independence like `reviews`) in a second form for task plans. This is duplicated policy in code, though not a second engine. |
| Deterministic enforcement | Met for floor, reviews, gate, authorization checks, routing. Not for graph use or specialist choice. |
| Adaptive planning | Partial (section 3.5). |
| Evidence-driven completion | Met for the floor and release (evidence manifest, staleness); evidence is unsigned. |
| Safe parallel execution | Met within declared radius; measured at floor/release, not during editing. |
| Intelligent recovery | Partial: a deterministic strategy table, but the category is LLM-chosen. |
| Human authority | Met against the agent's tools; tamper-evident only against a same-user process. |
| Durable resumability | Met (`_resume_at`, `stale_runs`, ledger with `fsync`). |

Drift and complexity:
- `graph.py` (263 lines) is the largest addition and is not wired into `next` / `gate`, so its value depends on prompt compliance.
- The guard now has three layers: shell wrapper, Python guard, fallback regex. The regex in `fallback.PROTECTED` duplicates the intent of the Python rules in a weaker form. It must be kept in step by hand; `test_fail_closed.py` covers it.

---

## 9. Final verdict

**INCOMPLETE.**

Reasons:
- Live-agent evaluations on the final code: none.
- Remote CI on the final SHA: failed (1 test, a missing git identity in the test setup).
- Branch protection: absent.
- Several key behaviours: prompt-only.

The deterministic work is complete and passes locally and in a fresh clone (2212 / 0, scan and gate
PASS). Remote CI is red on one test-setup defect.

| Dimension | Rating | Evidence |
|---|---|---|
| Security | 5/10 | Fail-closed guard, passphrase authorization and checks are solid against tool-using agents (`test_fail_closed.py`, `test_human_auth.py`); script bypass, no remote protection, and a same-user adversary keep it low. |
| State integrity | 6/10 | Chain plus keyed checkpoint, state-dir check, atomic writes; chain unkeyed and rollback only seen at audit. |
| Evidence reliability | 6/10 | Commit, commands, locks and ignored files bound and invalidated; unsigned; clean run opt-in. |
| Adaptive orchestration | 4/10 | CLI adapts lane, tier, security review and routing; the graph is advisory; stage order fixed. |
| Recovery | 6/10 | Bounded retries, reassess, category strategies, resume; category is LLM-chosen; no live eval. |
| Parallel execution | 7/10 | Claims, merge lock, worktrees, radius and dependency checks, 93 tests; radius self-declared. |
| Agent coordination | 5/10 | Registry and contracts consistent (validate.sh); 10 agents never in any eval; no eval on this code. |
| Test confidence | 6/10 | 2212 deterministic tests on two Python versions and a fresh clone, but CI shows one new test depends on the machine's git identity (the local isolation was incomplete); no static analysis; one flaky test; no live evals. |
| Operational reliability | 5/10 | Install/upgrade path tested; POSIX-only parts; environment-variable sensitivity seen on the owner's machine; `main` CI red. |
| Overall production readiness | 4/10 | Not production-ready: P0 items (remote protection, failing CI on the final SHA) and P1 items (no live evals, text-only guard, graph not enforced) remain. |

---

## 10. How to reproduce

```
git clone https://github.com/Fayaz-Deen/nu-sdlc.git && cd nu-sdlc && git checkout 1e1c8e8
python3.13 -m venv .venv && .venv/bin/pip install -e . pytest
env -u NU_SDLC_ASSETS -u PYTHONPATH -u NU_SDLC_STATE PATH="$PWD/.venv/bin:/usr/bin:/bin" \
    python -m pytest nu_sdlc/tests -q -p no:cacheprovider          # 2212 passed with a global git identity; 1 failed without one (as on CI)
env -u NU_SDLC_ASSETS -u PYTHONPATH -u NU_SDLC_STATE PATH="$PWD/.venv/bin:/usr/bin:/bin" \
    bash scripts/validate.sh                                       # expect 0 finding(s)
gh run list --repo Fayaz-Deen/nu-sdlc --limit 5                    # CI on 1e1c8e8
```

Evidence locations:
- `docs/adaptive-orchestration/hardening/FINAL-REPORT.md` and `TRACKER.md` (mission record; their commit/status lines predate the commits);
- `evals/.results/*/summary.json` (live eval history, ignored by git);
- GitHub Actions runs 47929618856, 47929475553, 47929459740 (final), 47903895708 and 47903933613 (baseline).
