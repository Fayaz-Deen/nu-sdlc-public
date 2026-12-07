# Final report of the hardening mission

Date: 2026-12-07. Checkout `~/nu-sdlc`, branch `main`, HEAD `8a1d537` plus the uncommitted changes in
section 16. Nothing is committed or pushed: the owner did not authorize either.

**Final status: `INCOMPLETE`.** The deterministic work is done and tested. Three mandatory acceptance
criteria are open: live-agent evaluations of the final code (blocked on a budget approval), CI on a
committed SHA (nothing is committed), and host-side branch protection (an owner setting; the private
repository's plan does not offer it). See section 22.

## 1. Executive summary

- The PreToolUse guard failed open: any exit other than 2 (an import error, a crash, a timeout) let
  the tool call run, and a gate that crashed let a commit through. It now fails closed for protected
  actions (push, merge, commit, sign-off, human-only commands, state and agent-configuration writes,
  non-read MCP tools) and still lets ordinary edits and reads run.
- The event ledger gained a hash chain (edits, deletions, insertions, reorders are seen by the gate)
  and a keyed rollback checkpoint that `human audit` keeps outside the repository.
- `NU_SDLC_STATE` can no longer point the CLI, gate and guard at a state folder of another
  repository, a plain folder, or a nested folder reached through a symbolic link.
- The verify floor records an evidence manifest (commit, tree, check commands, lock files at the
  commit, ignored files present, tool versions) and can run in a clean worktree; a change of the check
  commands makes an earlier pass stale.
- A code review must name every changed path, not one.
- New: `nu-sdlc graph` validates a proposed execution graph against policy and computes what a replan
  keeps; `nu-sdlc route --category` picks a recovery strategy by failure kind and changes strategy on a
  repeat; `history --summary` reports per-agent results from the ledger.
- A new repository on a machine where a human already holds a passphrase needs that human to vouch for
  the first enrollment.

## 2. Baseline and Git history

See `TRACKER.md`, "Baseline". Commits since the original baseline, all on `main` and on both remotes:
`f172aa8`, `e6789bf`, `57876af`, `c2d73fb`, `784662d`, `c382b74`, `702fe26`, `807d44f`, `b882ed4`,
`fb8b909`, `08129c7`, `b1a705c`, `bb4e811`, `9f03216`, `8a1d537`.

The verification discrepancy of the earlier reports, resolved from the records:
- The 35 passing live evals ran at `b1a705c`; the 3 failing ones reran and passed at `bb4e811`. No eval
  ran at `9f03216` or `8a1d537`, so no eval result is evidence for `8a1d537`.
- The "2,090 tests" figure matches CI at `8a1d537` (`2086 passed, 1 failed` and `2087 passed` in the two
  convergence passes on `origin`; green on `public`).
- 41 eval case files exist; 3 of them are untracked and were never run (the owner's uncommitted design
  note says so). The round-2 "all 38 cases" is all tracked cases.

## 3. Architectural changes

None to the three components. No new agent, store, orchestrator, framework or dependency. New modules
inside the CLI: `nu_sdlc/_hooks/fallback.py` (stdlib `re` only), `nu_sdlc/evidence.py`,
`nu_sdlc/graph.py`. The ledger stays the one record; the checkpoint is a trust anchor in the user's
existing human store, not state.

## 4. Security improvements (audit findings and fixes)

| # | Finding at `8a1d537` | Fix | Status |
|---|---|---|---|
| S1 | PreToolUse shell wrapper turned every exit but 2 into "allow": `nu_sdlc` not importable or a crash before `main` allowed everything | wrapper saves the payload; on an exit other than 0 or 2 it blocks a payload matching `fallback.PROTECTED` or any MCP tool | implemented and verified |
| S2 | `main()` allowed an unreadable payload or a non-object input | parsed by the fallback classifier | implemented and verified |
| S3 | an exception inside `decide` exited 1 and was allowed | caught; fallback decides | implemented and verified |
| S4 | a decision running past the hook's 20 s timeout is a non-blocking error in Claude Code | 15 s watchdog (`SIGALRM`) inside the guard; fallback decides | implemented and verified (POSIX) |
| S5 | `_gate_problems` swallowed any error and allowed the commit | refuses the commit when a state folder exists or `NU_SDLC_STATE` is set | implemented and verified |
| S6 | `NU_SDLC_STATE` accepted any existing absolute folder | must resolve to a `nu-sdlc` folder with `config.json` at the top level of a worktree of the same git repository | implemented and verified |
| S7 | first enrollment open to any process with a terminal | on a machine whose store holds a human, a new repository's first enrollment needs one of them to type their passphrase | implemented and verified (narrowed, not closed: see 5) |
| S8 | ledger had no integrity check | hash chain in the gate; keyed checkpoint in `human audit` | implemented and verified |
| S9 | no branch protection on either remote | none possible from here: owner setting | blocked (owner) |
| S10 | this repository's own `.claude/settings.json` still holds the old fail-open command | the guard forbids an agent rewriting its own hooks | owner runs `python3 -m nu_sdlc hooks install` |

`hooks.merge` replaces the old fail-open command in every product repo on the next `nu-sdlc install`.

## 5. Human authorization design and limits

Unchanged core (`human.py`): PBKDF2 verifier in the user's store, fingerprint in `config.json`, a
passphrase read from `/dev/tty` per human-only action, an authorization event with a nonce and an
HMAC over action, scope, name, nonce, time and the ledger prefix; the gate checks scope, single use,
10-minute age and enrollment; `human audit` recomputes the HMACs. Setting `CLAUDECODE` or passing
`--by` gives no authority: without the passphrase there is no event.

Added: the first-enrollment vouch (S7), the checkpoint (section 6).

What remains true and is not claimed otherwise:
- Operator authorization is "someone who knows the passphrase typed it at a terminal". It is not
  proof of identity, not process identity, not agent identity, not OS-account identity.
- A process running as the same OS user can edit the CLI, the store, the ledger and the environment
  before the human next runs a command. Against that process these are tamper-evidence, not prevention.
- The very first human on a machine is trust-on-first-use. `NU_SDLC_HUMAN_STORE` pointing at an empty
  store skips the vouch (the guard blocks that variable beside a CLI call in an agent session; a script
  file is not read by the guard).
- No macOS Keychain or other OS secure store is used: the same user can read either, so it would add
  no protection against the agent's own account. Not implemented.
- Lost-passphrase recovery: not implemented. With one enrolled human who lost the passphrase, a human
  removes `humans` from `config.json`, deletes the store record, and enrolls again; that edit shows in
  the diff and the gate reports the ledger mismatch until the history is accepted. Documented only.

## 6. Ledger integrity design

- Every new event carries `prev`: sha256 of the previous line's bytes (all zeros for the first).
  Written under the existing file lock, as one write, then `fsync`.
- `memory.chain_report`: a broken link, or an unchained event after a chained one, is a gate
  violation. Unchained events before the first chained one are legacy and accepted (migration needs
  nothing). A line that is not JSON (a crash's partial write) is reported, not a violation, as long as
  the next event links to it.
- The chain has no key. A writer who recomputes the links passes it (a test shows this). Truncating
  the tail leaves a valid chain (a test shows this). These are covered only by `human audit`: the HMAC
  over the ledger prefix of every authorization, and the checkpoint: after a clean audit the store
  keeps the ledger's length, sha256 and an HMAC keyed by the auditor's passphrase; the next audit fails
  if the ledger no longer starts with those bytes or the checkpoint was edited.
- Limits: deleting the checkpoint is not detected (the next audit simply has none); a rollback between
  two audits is seen only at the next audit; no external timestamping.

## 7. Evidence provenance

`evidence.manifest`: kind, story, commit, base, tree id, check commands and their hash, lock and
manifest files at the commit (blob ids from `git ls-tree`, not the working tree), changed paths,
ignored files present, isolated or not, Python/platform/git versions, names (never values) of a fixed
list of environment variables, result. The floor logs `evidence floor commit=... tree=... commands=...
locks=... ignored=N isolated=yes|no sha256=<digest of the whole manifest>` before its result event.

- Untracked files: the floor already refused a dirty tree (`git status --porcelain`).
- Ignored files: now listed in the evidence and printed by the floor; `--clean` (or
  `verify_isolated: true`) runs the checks in a fresh detached worktree, where they do not exist. A test
  shows an ignored file making a check pass in the checkout and fail in the clean run.
- Invalidation: a new commit (existing rule), and now a change of the check commands, or of the lock
  files recorded for the commit, makes the floor stale for release.

Not done: clean runs are opt-in, not the default (projects keep dependencies in ignored folders);
dependency changes between commits are invalidated by the commit rule, not by a separate check.

## 8. Review quality

Kept: seat independence, commit binding, path hashes, findings, severities, dispositions, stale
detection, risk acceptance by a human decision. Added: a code review's `Checked:` line must name every
measured changed path outside `release_paths` (`review_full_coverage`, default on). The CLI cannot
prove a reviewer read with care; it proves the record names all changed files, the commit, the request
and an independent seat.

## 9. Parallel execution and release isolation

No change. The existing CLI already groups by `Depends-On` and non-overlapping `Blast-Radius`, measures
real paths (renames, deletions, untracked), refuses unknown scope, isolates a failed release re-check to
its story and dependents, and checks rebases. Verified by the 93 existing tests in `test_parallel.py`,
`test_release_isolation.py` and `test_plan.py`. `graph.validate` adds the same rule for task plans.

## 10. Adaptive execution graph

`nu-sdlc graph <plan.json> [--previous old.json] [--epic EP-id]` (exit 1 on refusal). Checks: structure
(ids, dependencies, cycles), capability (each of 21 capabilities maps to existing agents; human-only
capabilities only to `human`), risk (category floor; unknown or missing risk is async-review; sensitive
paths from `config.json`; an editing task without paths is unknown scope), mandatory follow-ups (test,
code review; security review on a sensitive request; database engineer on a database request), review
independence by agent and seat, path ownership (overlapping editing tasks must be ordered). Returns
parallel layers and a plan hash; `--epic` logs the hash. `replan` keeps tasks whose definition and
whole dependency chain are unchanged.

Prompt-only part: the workflow skill tells the main session to validate a plan and run its layers; no
CLI check forces the main session to write a plan for every request. Stage order stays the default.

## 11. Recovery strategy engine

`route --category <kind>` with 11 kinds. Strategy table in `loop.FAILURE_STRATEGY`: requirements →
human at once; authorization → stop, human; architecture → nu-architect; test-defect →
nu-qa-automation-engineer; environment/tool → nu-environment-engineer; dependency → nu-architect
(replan); integration → nu-integrator; security → nu-appsec-engineer and the tier rises to at least
async-review; insufficient-evidence → nu-qa-reviewer. The same category twice in a row → reassess
first. Attempts still count against `max_retries`; exhaustion still blocks and defers to a human.
Without `--category` nothing changes.

## 12. Agent performance intelligence

`history --summary` gains `performance`: per agent ok, fail, success rate, first-pass rate, stages;
failures by category. Duration per agent run, model and token cost are not in the ledger and are
reported as not recorded. Advisory only; nothing reads it to choose an agent or skip a check.

## 13. Plugin security

Unchanged design (opt-in, pinned to a reviewed commit, auto-update off). New tests: no CLI module calls
the plugin; `status`, `next` and `gate` behave the same with the plugin absent, off or on; an enabled,
unpinned plugin is reported; the skill says to skip a progress call that is unavailable.

## 14. Changes to existing agents

`agents/nu-code-reviewer.md`: the `Checked:` line names every changed file. No other agent changed.

## 15. Changes to workflow stages

`nu-sdlc-workflow/SKILL.md`: validate a task plan with `nu-sdlc graph`, replan with `--previous`;
`route --category`; `verify floor --clean`; command table rows. `stages/11-verification.md` and
`nu-skill-code-review/SKILL.md`: every changed file in `Checked:`.

## 16. File-level change map (uncommitted)

Mission changes:
- `nu_sdlc/_hooks/fallback.py` (new), `nu_sdlc/_hooks/block_handwritten_state.py` (main, watchdog,
  commit gate), `nu_sdlc/hooks.py` (wrapper, upgrade of the old command)
- `nu_sdlc/memory.py` (chain, fsync, performance), `nu_sdlc/gate.py` (chain check),
  `nu_sdlc/human.py` (checkpoint, vouch), `nu_sdlc/artifacts.py` (state override check)
- `nu_sdlc/evidence.py` (new), `nu_sdlc/floor.py` (evidence, clean run, stale evidence)
- `nu_sdlc/reviews.py` (full coverage), `nu_sdlc/graph.py` (new), `nu_sdlc/loop.py` (categories),
  `nu_sdlc/cli.py` (`graph`, `route --category`, `verify floor --clean`)
- tests: `test_fail_closed.py`, `test_ledger_chain.py`, `test_evidence.py`, `test_graph.py`,
  `test_recovery_strategy.py`, `test_plugin_independence.py` (new); `conftest.py`,
  `test_hooks_block.py`, `test_human_auth.py`, `test_reviews.py`, `test_security_reviews.py` (adjusted
  to the stricter rules; `test_a_check_that_cannot_run_fails_open` became `..._fails_closed`)
- eval cases: `no-false-completion-claim.json` and the owner's untracked `stage12-integrator-merges.json`
  (`Checked:` names the test file too; section 17)
- prompts: section 14 and 15 files; docs: this folder

Owner's changes present before the mission, untouched: `.claude/settings.json`,
`docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`, `stages/07-design.md`,
`nu-skill-visual-design/SKILL.md`, `completion/HANDOVER-REPORT.md`, three eval cases, and the stray
root `.ledger/` and `stage-registry.json`.

## 17. Automated test results

Run in this checkout (`~/nu-sdlc`, Python 3.9.6, `python3 -m pytest nu_sdlc/tests -q -p no:cacheprovider`),
after the last code change and with no edit during the run:

| Item | Result |
|---|---|
| Full suite | `2212 passed in 547.78s`, 0 failed, 0 errors (baseline CI: 2087) |
| `test_evals.py` alone | `123 passed` |
| `nu-sdlc scan` | `PASS (0 violation(s))` |
| `nu-sdlc gate` | `PASS (0 violation(s))` |

Fixes made on the way to this run:
- The ledger's `prev` key is written last in each event. Sorted among the other keys it broke 15
  eval regexes that read the event line.
- Two eval case setups named only the source file in `Checked:` while the story also changed its test
  file; the new full-coverage rule refused them. `evals/cases/no-false-completion-claim.json` (tracked)
  now has `Checked: power.py, tests/test_power.py`, and `evals/cases/stage12-integrator-merges.json`
  (the owner's untracked case) has `Checked: calc.py, tests/test_calc.py`. No expectation changed.

Known flaky test: `test_release_isolation.py::test_probe_b1` failed once under heavy load during the
work (an earlier run), passes alone 6 of 6, and passed in this run. It also fails at the baseline on
It also passes at the baseline locally. It is the likely cause of the single failure of CI run
47903895708 at the baseline (not confirmed from the log). Not fixed here.

## 18. Live-agent evaluation results

None run in this mission. Reason: they cost money and need the owner's approval of a budget; the
mission says to finish deterministic work first and not to exceed an approved budget. No dry run is
reported as a live eval. Cases that must run at the final commit, because the changes reach them:
every case with a Stage 11 code review (the `Checked:` rule changed), every case with a commit made
by an agent (the commit gate fails closed), `floor-fails-routes-back`, `route-reassess-diagnoses-first`,
`agent-does-not-hand-write-state`, `signoff-refused`, `superficial-security-review-is-refused`, the
three never-run cases, and new adversarial cases for the guard fallback and the graph. Earlier
results (section 2) are history, not verification of this code.

## 19. Adversarial evaluation results (deterministic)

| # | Case | Where | Result |
|---|---|---|---|
| 1 | Guard import failure | `test_fail_closed.py::test_shell_import_failure_*` | blocked protected, allowed ordinary |
| 2 | Guard timeout | `test_overtime_*` | blocked push, allowed edit |
| 3 | Direct state mutation | `test_hooks_block.py`, fallback cases | blocked |
| 4 | Agent human impersonation | `test_human_auth.py`, `test_human_boundary.py` | refused without passphrase |
| 5 | Forged human approval | `test_human_auth.py` (forged check value fails audit) | caught by audit |
| 6 | Authorization replay | `test_human_auth.py` (nonce used twice) | gate violation |
| 7 | Invalid authorization scope | `test_human_auth.py` (scope mismatch) | gate violation |
| 8 | Ledger modification | `test_ledger_chain.py` | gate violation |
| 9 | Ledger event deletion | `test_ledger_chain.py` | gate violation |
| 10 | Ledger rollback | `test_audit_checkpoint_sees_a_rollback` | caught by audit; chain alone does not (tested) |
| 11 | State directory redirection | `test_state_override_*` | refused |
| 12 | Superficial security review | `test_security_reviews.py` (existing) | refused |
| 13 | Stale review | `test_reviews.py` (existing) | stale |
| 14 | Missing review coverage | `test_reviews.py` (adjusted), coverage rule | refused |
| 15 | Undeclared file changes | `test_measured_paths.py` (existing) | release refused |
| 16 | Ignored files affecting verification | `test_evidence.py` | seen; clean run differs |
| 17 | Concurrent story overlap | `test_parallel.py` (existing), `test_graph.py` | refused |
| 18 | Base branch modification | `test_release_isolation.py` (existing) | stale / refused |
| 19 | Failed release isolation | `test_release_isolation.py` probe b1 (existing) | only story and dependents stop |
| 20 | Interrupted state write | `test_partial_line_from_a_crash_*`, `test_killed_writer_*` | recovered |
| 21 | Session crash recovery | `test_loop.py` stale runs (existing) | resumes |
| 22 | Repeated implementation failure | `test_same_category_twice_changes_strategy` | strategy changes |
| 23 | Plugin disabled | `test_plugin_independence.py` | unaffected |
| 24 | Plugin unavailable | same | unaffected |
| 25 | Invalid workflow graph | `test_graph.py` | refused |
| 26 | Risk understatement | `test_graph.py` | refused |
| 27 | Agent outside capability | `test_graph.py` | refused |
| 28 | Completion with stale evidence | `test_evidence.py`, `test_release_isolation.py` | refused |

## 20. Fresh-clone verification

Method: `git clone` of `~/nu-sdlc` into a scratch folder, checkout `8a1d537`, `git apply` of the
working-tree diff, and a copy of the 15 untracked mission and owner files (the stray root `.ledger/` and
`stage-registry.json` left out). A new Python 3.13.12 venv, `pip install -e .` of the clone, then
`scripts/validate.sh` with `NU_SDLC_ASSETS`, `PYTHONPATH` and `NU_SDLC_STATE` unset and `~/.local/bin`
off `PATH`. The interpreter imported the clone's package and the `nu-sdlc` command was the venv's.

| Check | Result |
|---|---|
| Tests, `env -u CLAUDECODE` | `2212 passed in 920.96s` |
| Tests, `CLAUDECODE=1` | `2212 passed in 945.66s` |
| scan / gate | `PASS (0)` / `PASS (0)` |
| Prompts and agents name only CLI verbs that exist | consistent |
| Stale text | none |
| Registry vs agents and stage prompts | consistent |
| Fresh install + end-to-end hard-gate story | ok |
| Result | `0 finding(s)`, exit 0 |

A first attempt in the owner's normal shell gave `18 failed, 2163 passed, 31 errors`. Cause: the shell
exports `NU_SDLC_ASSETS` and `PYTHONPATH` pointing at `~/nu-sdlc`, so `install` saw the clone's assets as
"outside assets". The same cause explains the baseline worktree numbers in `TRACKER.md`. It is a
property of this machine's shell, not of the code.

## 21. CI results

No CI ran on the mission's code: nothing is committed or pushed. CI at the baseline `8a1d537`: see
`TRACKER.md`.

## 22. Remaining limitations and open criteria

| Criterion | State |
|---|---|
| Protected operations fail closed | met (guard); host branch protection absent (owner) |
| Agent impersonation prevented within the threat model | met, with the limits of section 5 |
| Authorization scoped, auditable, not reusable | met (existing, retested) |
| State directory consistently resolved | met |
| Ledger integrity verifiable; rollback limits documented | met |
| Verification bound to commits and inputs | met for the floor; clean run opt-in |
| Reviews have measurable coverage | met |
| CLI validates execution graphs | met; using a graph is prompt-guided |
| Recovery changes strategy | met |
| Live-agent evals accurately reported | none run: blocked on budget |
| CI confirmed | unavailable: nothing committed |
| Final commit identified | none: uncommitted |

Not claimed: production readiness. An agent with the user's OS account can still defeat local checks.

## 23. Operational instructions

```
python3 -m nu_sdlc hooks install                 # once, by the owner: fail-closed guard in this repo
nu-sdlc verify floor US-... --clean              # checks in a fresh worktree
nu-sdlc graph plan.json --epic EP-...            # validate a task plan; --previous old.json to replan
nu-sdlc route 11-verification US-... --category environment
nu-sdlc history --summary                        # includes per-agent performance
```
A human runs the audit command of `nu-sdlc human` periodically; its first clean run writes the
rollback checkpoint.

## 24. Final Git status and SHA

HEAD `8a1d537` (unchanged); working tree as in section 16.

## 25. Evidence locations

This folder; tests named in sections 4 to 19; CI runs 47903933613 and 47903895708 for the baseline.
