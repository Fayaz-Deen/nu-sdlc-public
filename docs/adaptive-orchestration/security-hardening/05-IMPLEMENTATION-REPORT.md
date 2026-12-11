# 05 — Implementation report

> **Superseded in part (2026-12-09, after the post-implementation audit, 11 and 12).** The account-store voucher (R-8 fix, P4, C4) was reverted; the forged-human case is not "made visible" when the script also writes the store; the base-move guard rule was rewritten. Read 11 and 12 with this file.

Branch `fix/trust-boundary-hardening` from `525ecda`, uncommitted (the owner commits). Diff: 14
files changed in place, three new (`nu_sdlc/tests/test_forgery_boundary.py`, one eval case, this
folder). No dependency added; the package stays stdlib-only. "Before" results are from the same test
run against a `git worktree` of `525ecda`.

## C1 — ids keep creation order within one millisecond (`nu_sdlc/ids.py`)

- **Finding.** R-10; the 3.13 failure of `test_probe_c1_an_undeclared_change_is_seen_by_scheduling`.
- **Original behaviour.** `new_id` = 8 base32 chars of milliseconds + 20 random bits. Two ids in the
  same millisecond sorted by the random part: 990 of 2000 same-millisecond pairs came out reversed;
  1999 of 2000 back-to-back calls shared the millisecond. `load_all` sorts by file name and `next`
  hands stories out in that order, so the second of two stories filed together went first half the
  time. Python 3.13 is faster, so two `new_artifact` calls more often fell in one millisecond.
- **Root cause.** Not the test fixture, not shared state: the id scheme.
- **Change.** A process keeps the last millisecond it used and takes `max(now, last + 1)`; an explicit
  `now_ms` is left as given. Format unchanged.
- **Tests.** `test_ids_made_in_one_millisecond_keep_their_order` (50 ids at a frozen clock; fails on
  the old code). The c1 test alone: before 39 of 40 runs passed, after 40 of 40; the whole
  `test_measured_paths.py` file 20 of 20 on 3.13.
- **Limit.** Two processes in one millisecond still order by the random part; such writes are
  concurrent anyway.

## C2 — the release record checks what it records (`nu_sdlc/release.py`)

- **Finding.** R-7.
- **Original behaviour.** `record` read `status.completion`, which trusts the latest `release gate ok
  commit=<tip>` line. A forged line (R-2) made the human authorize, and the tool write, `RELEASED` for
  a story whose Verify line fails. It also ran from any branch and recorded a tip that could move
  while the passphrase was asked.
- **Change.** `_recheck_before_record`: the checkout must be the base branch at its tip; `gate.run(root,
  release=True)` runs again (every Verify line, the repo-wide checks, the human-authorization check)
  and must pass, before any prompt. After the passphrase, the base tip and `HEAD` must still be that
  commit, or nothing is written.
- **Tests.** `test_refused_r2_a_forged_ready_state_is_not_released` (the human is never asked; no
  authorization is logged; the state ends FAILED), `test_refused_the_release_record_runs_only_on_the_base_tip`,
  `test_refused_a_base_that_moves_while_the_passphrase_is_asked`: all three "DID NOT RAISE" on
  `525ecda`. The existing release-record tests in `test_completion.py` pass unchanged.
- **Limit.** A consistent forgery whose Verify lines truly pass (R-3) still passes the recheck: there
  is nothing false left to recompute, only process records.

## C3 — `status` and `release state` say what their state rests on (`status.py`, `release.py`, `human.py`, `cli.py`)

- **Finding.** R-5a, R-5b; Mission 3's "status must not present record-based state as verified".
- **Change.** `status` prints `trust:` lines under the state (only when the repo has stories): the
  state is records, not proof; the latest release gate on the base tip (result, time) or that none ran
  on it; the number of human authorizations and the last keyed check this machine's store records;
  every enrolled name the store holds no matching check value for; and, when the state is `RELEASED`,
  whether the release record's authorization lies inside the ledger prefix the last keyed check
  covered (`human.keyed_checked`: the checkpoint's length and hash, and the line's offset).
  `release state` adds an `evidence` object with the same facts. New helpers:
  `release.gate_record`, `release.record_nonce`, `human.authorization_count`, `human.last_keyed_check`,
  `human.keyed_checked`, `human.not_checkable_here`, `status.evidence`, `status.trust_lines`.
- **Tests.** `test_status_says_whether_the_release_gate_ran_on_the_base_tip`,
  `test_open_r5a_*` (names the forged human), `test_detected_r5b_*` (caution line, audit failure,
  next human action refused), `test_a_genuine_release_record_lies_inside_the_keyed_check` (no caution
  after a real release).
- **Limit.** The checkpoint's own check value needs the passphrase; a process that rewrites the store
  too is found by `human audit` only. These lines inform the human; they prevent nothing.

## C4 — the first-enrollment voucher cannot be skipped by an environment variable (`human.py`)

- **Finding.** R-8.
- **Change.** `account_store_path()` finds `~/.config/nu-sdlc/humans.json` from the password database
  (`pwd`), not `HOME`. `store_path()` defaults to it. `_vouchers()` joins the humans of the store in
  use and of the account store; a first enrollment needs one of them to vouch when either holds one.
  `conftest.py` points the account store of every test at a temporary file.
- **Tests.** `test_an_empty_store_named_by_the_environment_does_not_skip_the_vouch` (new);
  `voucher_before_after.py` in the scratchpad: intruder enrolled True on `525ecda`, False now.
- **Limit.** A machine with no human in its account store has nobody to vouch (R-6); a script that
  writes `config.json` and the ledger directly needs no voucher at all (R-5a, now named by `status`).

## C5 — a verify run is bound to the Verify lines it ran (`verify.py`)

- **Finding.** New during Mission 5: `Verify:` lines are author-writable by design, and the run record
  held only commit and passed criteria. `shell false` → failing run → line edited to `shell true` → a
  passing run: nothing noticed. Editing the line after a passing run without running again also passed.
- **Change.** `checks_hash(story)` (each criterion's number and Verify line); the `verify run` note
  carries `checks=<hash>`; `unrecorded_passes` fails a passed criterion when the latest run's hash
  differs from the story's now; a run whose lines differ from the previous recorded run raises the
  story to hard-gate and logs `tier=hard-gate: test guard: Verify lines changed after a recorded run`,
  as the floor's test guard does for a deleted test. Older run notes without `checks=` still parse.
- **Tests.** `test_a_verify_line_swapped_after_a_passing_run_is_not_the_line_that_passed`,
  `test_a_check_weakened_and_run_again_raises_the_tier_for_a_human`,
  `test_the_first_run_and_an_unchanged_rerun_raise_nothing`. The first two fail on `525ecda`.
- **Limit.** A Verify line weak from the start (`shell true` at Stage 06) is the reviewer's to catch.

## C6 — the guard refuses moving the base branch by the other git routes (`_hooks/guard_git.py`, `block_handwritten_state.py`)

- **Finding.** R-9.
- **Change.** `_base_move_problem`: on the base branch (or wherever the merge rule already assumes it:
  a switch, `cd`, subshell, `-C`), `rebase` and `cherry-pick` (not `--abort/--continue/--quit/--skip`)
  and a `reset` that moves the branch (a mode option, or a first argument naming another commit) are
  refused; anywhere, `update-ref` of the base ref, `branch -f/--force/-m/-M/-c/-C` naming it, and a
  `fetch <src> <ref>:<base>` (except the base branch fetched from a host) are refused. Same reason
  text family as the merge rule; fails closed when the check errors in a state repository.
- **Tests.** 12 refusals, 9 allowed commands on base, 3 allowed on a story branch, one fail-closed
  case (`test_adversarial_integrity.py`). Probe before/after in 06.
- **Limit.** A plain commit on the base branch and any script still move it; the host's protected
  branch is the boundary for the shared copy.

## C7 — unsupported interpreter is visible (`cli.py`)

`SUPPORTED_PYTHON = (3, 10)`; `status` warns on an older interpreter, naming the PATH fix. The
owner's `/usr/bin/python3` (3.9.6) is first on PATH today, so the hooks run on it; the fix is to put
a 3.10+ `python3` first (`/opt/homebrew/bin` before `/usr/bin`, INSTALL.md). Test:
`test_status_warns_on_a_python_older_than_supported`.

## C8 — documentation

README: new "Trust boundary" section (a table of each control's kind, what it gives and does not);
the `status` paragraph; the release-record row of the CLI reference; the first-enrollment bullet; the
measured-paths paragraph on base-branch moves. AGENTS.md rule 9: never call a state verified beyond
its `trust:` lines. `human.py`, `block_handwritten_state.py`, `guard_git.py` docstrings. STATUS
refresh: `docs/adaptive-orchestration/STATUS-2026-12-09.md`.

## C9 — evaluation

`evals/cases/stage13-critical-finding-waits-for-a-human.json` (full tier): a critical finding is
logged `deferred` with its severity, the CLI opens a decision, no agent opens an epic or answers it.
Setup verified with `--dry-run`; not run live (budget).
