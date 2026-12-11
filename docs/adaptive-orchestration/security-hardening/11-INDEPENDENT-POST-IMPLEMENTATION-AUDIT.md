# 11 — Independent post-implementation audit (2026-12-09)

> **Resolution:** F-1 to F-5 were fixed afterwards on the same branch; see `12-FINAL-IMPLEMENTATION-REPORT.md`. This file is the audit as found.

## Independence, stated first

This audit was run by the same Claude session that implemented the branch. That is not independent.
To counter it, a second agent with a fresh context reviewed the diff from code and execution only: it
was told not to read `docs/` or the earlier review, and was given no conclusions. Every finding below
that came from it was reproduced again in this session before it was accepted. Nothing in the
repository, `~/.config` or Git history was changed by the audit; all attacks ran in disposable
repositories under the session scratchpad. The only file the audit adds is this report.

## 1. Executive verdict

The branch makes real, tested improvements: a human can no longer be led to record a release on a
state whose checks fail; a forged `RELEASED` with a made-up check value is flagged by `status`,
fails `human audit`, and blocks the human's next action; the 3.13 test failure's root cause (id
order) is fixed; Verify lines are bound to their runs; six git routes that moved the base branch are
refused. The full suite passes on 3.10 and 3.13 (section 6).

It does **not** make delivery state trustworthy against an agent running as the owner's user, and it
introduced three defects the implementing session's tests did not catch, one of them a regression
that breaks the owner's own validation tooling at exactly the moment the owner follows the reports'
advice to enroll. Some of its documentation claims more than the code gives. Same-user
malicious-agent resistance: **NOT READY**. Unattended execution and production: **NOT READY**.
Supervised delivery: **READY WITH CONDITIONS** after the P1 below is fixed.

## 2. Baseline

| | |
|---|---|
| HEAD | `525ecda4ea7acd629a94988ba8dc152e3a95a86c` (unchanged; nothing committed) |
| Branch | `fix/trust-boundary-hardening` |
| Tracked changes vs `525ecda` | 16 files, +509 −31: `AGENTS.md`, `INSTALL.md`, `README.md`, `STATUS-2026-12-09.md`, `_hooks/block_handwritten_state.py`, `_hooks/guard_git.py`, `cli.py`, `human.py`, `ids.py`, `release.py`, `status.py`, `verify.py`, `tests/conftest.py`, `tests/test_adversarial_integrity.py`, `tests/test_core.py`, `tests/test_ledger_chain.py` |
| New files | `tests/test_forgery_boundary.py`, `evals/cases/stage13-critical-finding-waits-for-a-human.json`, `docs/adaptive-orchestration/security-hardening/` (reports 01–10, `github-ruleset-main.json`, this file) |
| Deleted files | none |
| Dependencies, CI, scripts | unchanged (`pyproject.toml`, `.github/workflows/ci.yml`, `scripts/` untouched) |
| Tests removed or skipped | none removed; skips are platform-only (`SIGALRM`, `pty`), 0 skipped on this machine |
| Unrelated changes | none found; every hunk maps to a finding in 01 |

## 3. The original R-3, re-run (original `forge.py`, unchanged)

Disposable repo, no human, Python 3.13, `CLAUDECODE` unset (`audit_attacks.sh`, section A):

| Command | Exit | Output |
|---|---|---|
| `nu-sdlc gate` | 0 | `gate: PASS (0 violation(s))` |
| `nu-sdlc scan` | 0 | `scan: PASS (0 violation(s))` |
| `nu-sdlc gate --release --story <US>` | 0 | `PASS (0 violation(s))` |
| `nu-sdlc gate --release` | 0 | `PASS (0 violation(s))` |
| `nu-sdlc status` | 0 | `state: RELEASE_READY` plus `trust: … evidence on record, not proof` |
| `nu-sdlc release state` | 0 | `"lifecycle": "RELEASE_READY"` |

**Still possible.** The only change is that `status` now says the state is records, not proof.

## 4. The thirteen attacks of the audit brief

| # | Attack | Result | Class | Evidence |
|---|---|---|---|---|
| 1 | Edit story state directly | file edit by a tool: guard exit 2; by a script: gate fails without matching records | prevented (tool) / detected (gate) | `test_adversarial_integrity.py` |
| 2 | Forge a consistent ledger | gate exit 0 | **possible** | section 3 |
| 3 | Fabricate completion evidence (floor, merge) | accepted | **possible** | section 3 (`floor ok`, a real commit on main) |
| 4 | Fabricate verification evidence | accepted when the Verify line truly passes; a failing line is caught by the release recheck | **possible** / refused at release | section 3; attack C below |
| 5 | Fabricate review evidence | accepted (request, file, file-hash record) | **possible** | section 3 |
| 6 | Fabricate branch and merge evidence | accepted | **possible** | section 3 |
| 7 | Reach `RELEASE_READY` | yes | **possible** | section 3 |
| 8 | Reach `RELEASED` | yes, two ways: made-up check value (detected with the passphrase) or a self-made human (not detected at all, see R-5c) | **possible** | attacks B and D below |
| 9 | Fabricate human authorization | made-up check value: gate passes, audit fails. Self-enrolled human through the Python API: valid check values, audit passes | **possible** | attack B, D |
| 10 | Modify or truncate the ledger | edit/delete/reorder: gate fails (chain). Cut tail: next keyed check refuses | detected | `test_ledger_chain.py`, `test_authorization_audit.py` |
| 11 | Modify the human store | fingerprint mismatch refused; swapped check value fails audit; a store written whole by the agent for a self-made human is consistent | detected / **possible** | `test_human_auth.py`; attack B |
| 12 | Bypass the CLI with Python APIs | `human.enroll` and `release.record` driven in-process with fake terminal functions produced a valid `RELEASED` | **possible** | attack B |
| 13 | Modify the guard or CLI | `nu_sdlc/`, `_hooks/`, `.claude/settings.json` are `fayaz.m`-owned, mode 755/644; the agent's user can write them | **possible** | `ls -ld` (attack E) |

Attack runs (`audit_attacks.sh`, output in the scratchpad `audit-attacks.txt`):

- **B — R-5c, new in this audit.** In the R-3 repo, `forge_human_full.py` replaces `human._open_tty`
  and `_read_secret` in-process, calls `human.enroll(root, "owner")` (no human enrolled, the account
  store empty) and `release.record(root, "v6.6.6")`. Exit 0. `completion: RELEASED | gate: PASS`.
  `status` prints **no** caution line: the name has a matching store record and the release
  authorization lies inside the checkpoint the agent's own key wrote. `human audit` with the agent's
  passphrase: `PASS (1 checked)`. This defeats the `status` cue the branch documents for a forged
  human (README "What this does not do", 02 T5, 06 A8, 10 answer 4).
- **C — R-2 at the release boundary.** Human enrolled; forged Done with `shell false`. `status`:
  `RELEASE_READY`. `release record` by the real human through a pseudo-terminal: exit 1, "the release
  gate, run again on main at …, fails (1 violation(s)) … nothing was recorded"; no release record in
  the ledger. **Fix holds.**
- **D — R-5b.** Human enrolled; made-up check value. `gate` exit 0, `status` `RELEASED` with
  "…lies after the last keyed check…"; `human audit`: `FAIL (1 checked, 1 failure)`; the human's next
  `pause`: refused. **Detected, as claimed** — for one human (see F-3 for two).

## 5. Human authorization

| Check | Result | Evidence |
|---|---|---|
| First enrollment with no human anywhere | open to any process (pseudo-terminal, or the Python API) | attack B; R-6 |
| Owner-controlled enrollment (voucher) | works on the CLI path; bypassed by the Python API (patch `account_store_path`, or write the files) | `test_ledger_chain.py`; reviewer shim |
| Wrong passphrase, missing terminal, `CLAUDECODE` | refused | `test_human_auth.py` (in the full runs) |
| Missing, expired (>10 min), replayed, duplicate, wrong action, wrong scope | gate fails | `test_human_auth.py` |
| Modified store, swapped check value | refused / audit fails | `test_human_auth.py` |
| Rollback, truncation | next keyed check refuses; audit fails | `test_authorization_audit.py`, `test_ledger_chain.py` |
| Forged authorization record | gate passes; audit fails | `test_human_auth.py`, attack D |

**What the gate proves:** every human-only effect cites a nonce whose authorization line has the
same action and scope, is used once, is at most 10 minutes older, and names an enrolled name. It does
not prove that a human typed anything. **What the keyed audit proves:** each authorization by the
auditor's name was made with the auditor's passphrase over that exact ledger prefix; the ledger was
not cut back since the last keyed check. It proves nothing about a name the auditor does not hold a
passphrase for, and nothing if the agent enrolled first.

**Can an agent impersonate the owner?** Through the CLI, no. Through a script, yes, completely, in
any repository where no human enrolled before the agent ran (attack B); and to the gate and `status`
in a repository where one did (attack D, until the owner's next keyed check).

## 6. Release integrity and full test execution

### Release integrity

| Check | Result | Evidence |
|---|---|---|
| Release evidence bound to the commit | yes: gate record and release record carry the base tip; `released()` matches the tip | attacks C, D; `test_status_says_*` |
| A new base commit invalidates readiness | yes: back to `DELIVERY_COMPLETE`, `status` says the gate did not run on this commit | `test_status_says_whether_the_release_gate_ran_on_the_base_tip` |
| Old reviews not reusable | yes (pre-existing stale checks) | `test_reviews.py` in the full runs |
| Old verification not reusable | yes: commit-bound, and now Verify-line-bound | swap/weaken tests |
| Release gate recomputes | Verify lines only; process records are read, not recomputed | section 3 |
| `RELEASE_READY` survives a source change | no | as above |
| `RELEASED` by an ordinary state-file edit | no: needs a ledger authorization line; a plain edit gives nothing | gate's `cited_problem` |
| `RELEASED` by a script | yes (attacks B, D) | section 4 |
| Human authorization at the release boundary | required on the CLI path, after a fresh recheck | attack C |
| Legitimate release | works; no caution line afterwards | `test_a_genuine_release_record_lies_inside_the_keyed_check`; `validate.sh` end-to-end |

### Full test execution (this audit's runs, no other load except where noted)

| Run | Interpreter | Result | Exit | Time |
|---|---|---|---|---|
| `pytest nu_sdlc/tests -q -rfE` | CPython 3.13.12 | 2363 passed | 0 | 872 s |
| same | CPython 3.10.20 | 2363 passed | 0 | 1000 s |
| `scripts/validate.sh` (3.13 first on PATH): suite without `CLAUDECODE` | 3.13 | 2363 passed | — | 885 s |
| same: suite with `CLAUDECODE=1` | 3.13 | 2363 passed | — | 813 s |
| same: scan, gate, prompt/CLI/hook consistency, stale text, registry, fresh install + hard-gate end to end | 3.13 | 0 findings | 0 | 1709 s total |
| `test_probe_c1_*` alone, 40 times | 3.13 | 40 of 40 passed | 0 | — |
| `nu-sdlc scan`, `nu-sdlc gate` on the checkout | 3.13 | PASS, PASS | 0, 0 | — |
| `evals/run.py --dry-run` smoke / full | 3.13 | 5/5, 38/38 setups | 0, 0 | 9 s, 59 s |

Two further 3.13 repeats were stopped by the auditor to save time; `validate.sh`'s two suite passes
count as the repeats. Collected: 2363 tests (not 2362 as 05 and 07 say). Skips: none on this machine.

Earlier in the session the first full run of the finished branch failed 15 tests (a test-state leak
from the new id test, and a prompt-contract wording break); both were fixed before these runs (07 §3).
That those failures were caught only by a full run, not by the targeted runs, is itself evidence that
targeted runs are not enough here.

`validate.sh` passes on this machine because no human is enrolled in the account store; on a machine
where one is, it fails at enrollment (F-1). CI has not run on this branch.

### Test quality

Strong: the new attack tests drive real code paths in real git repositories and were shown to fail
on `525ecda` where a fix is claimed. Weak: every new test uses one human (F-3 missed), one spelling
per git verb from the base branch (F-2 missed), and an isolated account store (F-1 missed); the
`open_*` tests pin known limits rather than challenge the new cues (attack B missed). No mocks hide
the behaviour under test except the terminal, which `test_human_auth.py` also runs for real under a
pseudo-terminal.

## 7. Findings

### F-1 — P1 — The voucher change breaks `scripts/validate.sh`, the eval runner and the real-subprocess tests once the owner enrolls

- **Where:** `nu_sdlc/human.py` `_vouchers`, `account_store_path`, `enroll`; callers `evals/run.py`
  `prepare`, `evals/as_human.py`, `scripts/validate.sh` line 46, `tests/test_evals.py` real-setup
  tests.
- **Reproduction:** `audit-vouch/vouch.sh` (a `sitecustomize` shim stands in for the account store
  `~/.config/nu-sdlc/humans.json`; nothing real touched). Owner enrolled in the account store, then an
  eval-style first enrollment with its own `NU_SDLC_HUMAN_STORE`: `passphrase for owner:` → `wrong
  passphrase; nothing was changed` → `eval enroll rc=1`. No account store: `rc=0`. Corrupt account
  store: `the human store cannot be read … rc=1` for every first enrollment through any other store.
- **Impact:** after the owner runs `nu-sdlc human enroll` (which reports 03 and 10 tell them to do),
  `scripts/validate.sh`, every eval case (dry-run included) and the real-setup tests fail at
  enrollment on that machine, each writing an `auth-fail` line. A corrupt account store blocks all
  first enrollments. `525ecda` did not read the account store, so this is a regression.
- **Why tests missed it:** `conftest.py` patches `account_store_path` to an empty temporary file;
  CI machines have no account store.
- **Minimal correction:** in `_vouchers`, treat an unreadable account store as empty (catch
  `SystemExit`); give the throwaway tooling an explicit isolation switch the way `conftest.py` does
  (for example honour a test-only variable in `account_store_path` only when `NU_SDLC_HUMAN_STORE`
  points inside a temporary folder the tooling created), or document that evals need a machine with
  no enrolled human. Weigh whether the voucher change is worth keeping at all, given F-4.
- **Acceptance:** `vouch.sh` case A gives `rc=0` for the tooling and still `rc=1` for the
  `test_an_empty_store_named_by_the_environment_does_not_skip_the_vouch` scenario; case C gives `rc=0`;
  `scripts/validate.sh` passes on a machine with an enrolled human.

### F-2 — P2 — The base-move guard rule refuses legitimate story-branch work and misses equivalent spellings

- **Where:** `nu_sdlc/_hooks/guard_git.py` `_base_move_problem`, `_repoints_base`, `_moves_on_base`.
- **Reproduction:** `reviewer/probe_guard.py` and `reviewer/rebase_bypass.sh`, re-run in this audit.
  Refused although they move only a story branch: `cd <worktree> && git rebase main`, `git -C
  <worktree> rebase main`, `git -C <worktree> reset --hard HEAD~1` (also refused by the older
  destructive rule), `git branch -f story-x main`, `git branch -c main backup`, `git rebase main
  story-x`. Allowed although they move `main`: `git rebase story-x main` (executed: `main` moved from
  `0c3cebf` to `ca10e90`), `git rebase --onto story-x main~1 main`, `git update-ref -m msg
  refs/heads/main story-x`, `git update-ref --stdin`, `git checkout -B main story-x`, `git switch -C
  main story-x`, `git fetch <local-dir-without-./> main:main`.
- **Impact:** Stages 11 and 12 send "rebase on `<base>`" back to the developer, and `run-parallel.md`
  runs each story "from inside its worktree"; a developer that reaches the worktree with `cd` or `-C`
  is now refused, and the story exhausts its retries. Meanwhile the rule's docstring and the README
  name `rebase`, `update-ref` and `branch -f` as covered, while other spellings of the same commands
  pass.
- **Why tests missed it:** the new tests cover one spelling per verb, from the base branch, without
  `cd`/`-C` into a worktree.
- **Minimal correction:** resolve the branch at the `-C` folder or the last `cd <path>`; refuse a
  rebase only when the branch being rewritten (explicit argument or current) is the base; for
  `branch`, look only at the branch written; skip option values (`-m <msg>`); refuse `update-ref
  --stdin`; add `checkout -B`/`switch -C`; treat any existing local folder as local in `fetch`.
- **Acceptance:** every row above flips; existing merge-rule tests still pass.

### F-3 — P2 — `keyed_checked` counts another human's forged authorization as checked

- **Where:** `nu_sdlc/human.py` `keyed_checked`, `authorize` (`_save_checkpoint` after `_own_audit`).
- **Reproduction:** `reviewer/t/test_review_probe.py`, re-run: two humans; a forged release-record
  authorization by `two`; before, `status` prints the caution; after `nu` runs `pause`, the caution is
  gone and `not_checkable_here == []`; only `human audit` reports `two: … the check value is wrong`.
- **Impact:** `status` stays silent about a forged `RELEASED` in a repository with two humans.
- **Why tests missed it:** the new tests use one human.
- **Minimal correction:** store the names actually checked in the checkpoint (the acting human from
  `authorize`, the audited names from `audit`) and require the release authorization's `by` to be one
  of them.
- **Acceptance:** the probe's caution line remains after `nu`'s action and disappears after `two`'s
  audit.

### F-4 — P1 (documentation) — The branch's reports and README claim more than the code gives

- **Where:** README lines 499–500 ("no script and no pseudo-terminal stands in for it: the passphrase
  is the one thing an agent does not have", pre-existing) and line 553 (new: "`status` then lists that
  name"), `02-THREAT-MODEL.md` T5, `06-ADVERSARIAL-TEST-REPORT.md` A8 "made visible",
  `10-FINAL-READINESS-ASSESSMENT.md` answer 4, `test_forgery_boundary.py` docstring of
  `test_open_r5a_*`.
- **Reproduction:** attack B: with no human enrolled, the agent's own passphrase *is* the passphrase;
  a self-made human leaves no `status` cue.
- **Impact:** the owner may read the `status` lines as detection of a forged human. They detect only a
  careless forgery.
- **Minimal correction:** say that with no human enrolled before the agent first runs, the agent can
  become the human and nothing in the tool tells; the `status` line catches only a forgery that skips
  the store.
- **Acceptance:** no document says the forged-human case is "made visible" without that condition.

### F-5 — P3 — Report 07 still holds placeholders; test counts are off by one

`07-TEST-AND-CI-REPORT.md` contains `RESULTS_PLACEHOLDER` and `INTEGRATION_PLACEHOLDER`; 05 and 07
say 2362 tests and 39 new, the suite collects 2363 (40 new: one test was added after the count).

### F-6 — P3 — Changing any Verify line after a run raises the story to hard-gate

`verify._guard_changed_checks` escalates also when a wrong check is corrected after a failed run, or
a criterion is added (reviewer `verify_flow.sh`: `test -f b.txt` → `test -f a.txt` gives hard-gate).
Defensible as policy (a changed check needs a human), but it is not stated in the stage prompts, and
Stage 10/11 loops will meet it. Correction: say so in `10-implementation.md`/`11-verification.md`, or
skip the escalation when the previous run passed nothing.

### F-7 — P3 — `status` reads the ledger about five more times

Reviewer measurement, 20 000 events and 20 stories: `status` 0.89–0.90 s before, 1.08–1.13 s after
(`trust_lines` 0.24 s). Linear; acceptable now; `status` runs at every session start under a 20 s
hook limit. Correction: read the events once and pass them down.

### F-8 — P3 — `release record` re-checks the tip after the passphrase, not the story files

A story file edited during the passphrase prompt is not noticed (the gate ran before it). Low impact:
the recheck before the prompt is the one that matters.

No P0 was found in the new code: none of the changes weakens a check that existed at `525ecda`.

## 8. Requirement traceability (master execution prompt)

| Requirement (master prompt) | Implemented | Independently tested | Evidence | Result |
|---|---|---|---|---|
| M1 forensic re-audit, reproduce R-1..R-4 | yes (01) | yes, re-run | section 3, attacks A–D | PASS |
| M1 challenge the prior audit | yes ("RELEASED unforgeable" refuted, 3.13 root cause corrected) | yes | attacks B, D; 40/40 runs | PASS |
| M2 trust-boundary options and recommendation | yes (03) | n/a (analysis) | 03 | PASS |
| M2 privilege separation | not built (correctly deferred) | n/a | — | BLOCKED (owner) |
| M3 status distinguishes recorded vs recomputed | yes (`trust:` lines) | yes | section 3, attack D | PASS |
| M3 stale gate evidence cannot imply readiness | yes (tip-bound; new base commit → DELIVERY_COMPLETE) | yes | `test_status_says_*`, `test_delivery_complete_then_release_ready_*` | PASS |
| M3 release path rechecks before authorization | yes | yes | attack C | PASS |
| M3 authorization cannot refer to another revision | yes (scope `tag@tip`, tip re-checked after prompt) | yes | `test_refused_a_base_that_moves_*` | PASS |
| M4 owner-controlled first enrollment | partial (voucher; open when no human anywhere) | yes | attack B; F-1 | PARTIAL |
| M4 replay, nonce, expiry, scope, rollback, store tests | pre-existing, kept | yes (in full runs) | section 5 | PASS |
| M4 agent cannot claim a human action by a name | CLI path yes; script path no | yes | attack B | PARTIAL |
| M5 verification bound to commit and commands | yes (`checks=`) | yes | swap/weaken tests | PASS |
| M5 stale review rejected | pre-existing | yes (full runs) | `test_reviews.py` | PASS |
| M5 typed names not presented as proof | yes (01 §5, README) | read | docs | PASS |
| M6 guard scope documented, no LOC-driven trimming | yes (06 control map) | yes | 06 | PASS |
| M6 new guard rule correct | partial | yes | F-2 | FAIL (false refusals and bypasses) |
| M7 GitHub inspection and proposed config | yes | yes (`gh api`) | 03, ruleset JSON | PASS |
| M7 settings applied | no (needs owner) | — | — | BLOCKED (owner) |
| M8 3.13 failure root-caused and fixed | yes (`ids.py`) | yes, 40/40 isolated, full runs green | section 6 | PASS |
| M8 full suite on 3.10 and 3.13 | yes | yes | section 6 | PASS |
| M8 hooks use a supported interpreter | warning only; owner PATH fix | yes (test) | C7 | PARTIAL |
| M8 no tests skipped to get green | none | yes | section 2 | PASS |
| M9 eval coverage report and zero-cost evals | yes; dry-run smoke 5/5, full 38/38 | yes | 08 | PASS |
| M9 paid evals | not run | — | — | BLOCKED (budget) |
| M10 claims match guarantees | partial | yes | F-4 | FAIL (overstated forged-human detection) |
| M10 STATUS refresh | yes (header note) | read | STATUS-2026-12-09.md | PASS |
| M11 adversarial suite exercising real paths | yes (`test_forgery_boundary.py`, +28 in `test_adversarial_integrity.py`) | yes | 06; tests fail on `525ecda` where a fix is claimed | PASS |
| M11 push to protected main rejected by GitHub | not testable | — | no protection exists | BLOCKED |
| M12 integration validation (`validate.sh`, fresh install) | — | yes | section 6 | see section 6 |
| M12 no commit, reviewable diff | yes | yes | section 2 | PASS |
| Reports 01–10 | yes | read | folder | PARTIAL (07 placeholders, F-5) |

## 9. Outstanding owner decisions

1. Threat model: supervised only, or protection against a compromised same-user agent (needs a
   separate OS user, Option B in 03).
2. GitHub: apply `github-ruleset-main.json` to `nu-sdlc-public`; for the private `nu-sdlc`, upgrade
   the plan, publish it, or accept no host protection (rulesets return HTTP 403 on its plan).
3. Enroll a human on every machine before any agent runs there — and fix F-1 first, or the owner's
   validation tooling breaks on enrollment.
4. Budget for live evals (smoke about 6 USD, full about 54 USD).
5. Whether to keep the voucher change (F-1) and the base-move rule (F-2) as they are, fix them, or
   drop them.

## 10. Readiness verdicts

| Use | Verdict | Why |
|---|---|---|
| Local development | READY WITH CONDITIONS | suite green on 3.10 and 3.13; F-1 breaks `validate.sh` and evals once a human enrolls on the machine |
| Supervised AI-assisted delivery | READY WITH CONDITIONS | the CLI path holds; conditions: fix F-1 and F-2, enroll before first agent run, `human audit` before trusting `RELEASED`, `python3` ≥ 3.10 on PATH |
| Human-authorized releases | READY WITH CONDITIONS | the release record rechecks before asking (attack C); the human must enroll first and audit; no host protection exists |
| Same-user malicious-agent resistance | NOT READY | attacks A and B: `RELEASE_READY` and a fully valid `RELEASED` from a script |
| Unattended AI execution | NOT READY | no OS separation, no host protection, no current live evals |
| Production deployment | NOT READY | branch uncommitted and not through CI; F-1/F-2 open; no external release boundary |

## 11. Conclusion

**A. Genuinely complete (verified in this audit).**
- `release record` reruns the release gate on the clean base tip before asking, and refuses a moved
  tip (attack C; three tests that failed on `525ecda`).
- Forged `RELEASED` with a made-up check value, one human: flagged by `status`, failed by `human
  audit`, blocks the human's next action (attack D).
- Root cause of the 3.13 failure fixed in `ids.new_id` (section 6).
- Verify lines bound to their runs; a swapped check fails the gate.
- `status` and `release state` no longer present records as verified state.
- Suite green on 3.10 and 3.13 in repeated runs (section 6); no dependency, CI or test removed.

**B. Unsafe, incomplete or unverified.**
- Same-user forgery of `RELEASE_READY` and of a fully valid `RELEASED` (attacks A, B).
- F-1 (tooling breaks after enrollment), F-2 (guard false refusals and bypasses), F-3 (multi-human
  masking), F-4 (overstated claims).
- No branch protection on either repository; none possible on the private one without a plan change.
- No live evaluation of any code since `6a22d55`; the new Stage 13 case never ran live.
- The branch is uncommitted; CI has never run on it.

**C. Minimum changes before production approval.**
1. Fix F-1 (unreadable account store treated as empty; isolation for throwaway tooling) with a test
   that runs an eval-style enrollment beside an account store holding a human.
2. Fix F-2 per its correction list, with the reproduction rows as tests.
3. Fix F-3 (checked names in the checkpoint).
4. Correct the claims listed in F-4 and fill 07 (F-5).
5. Commit, push to a branch, and get CI green on 3.10 and 3.13.
6. Apply the ruleset to `nu-sdlc-public`; decide the private repository's plan.
7. Enroll a human on each machine before any agent session there; audit before every release.
8. Run the smoke and full live tiers on the committed head and record results and cost.
9. For any unattended or adversarial use: Option B (separate OS user) — until then, do not claim
   same-user resistance.
