# 04 — Implementation plan (as decided after the forensic review)

> **Superseded in part (2026-12-09, after the post-implementation audit, 11 and 12).** The account-store voucher (R-8 fix, P4, C4) was reverted; the forged-human case is not "made visible" when the script also writes the store; the base-move guard rule was rewritten. Read 11 and 12 with this file.

Each item answers the mission's eight questions in one line: the failure it fixes, why an existing
module holds it, the trust it adds (none unless stated), the migration risk, and the test that proves
it. Order: test reliability first, then the decision points (release record), then authorization,
evidence binding, the guard, documentation, evaluation.

| # | Change | Failure fixed (finding) | Where | New trust dependency | Migration | Proof |
|---|---|---|---|---|---|---|
| P1 | Ids monotonic within a process | creation order lost in one millisecond; the 3.13 "flake" (R-10) | `ids.py` | none | none: ids keep their format | `test_ids_made_in_one_millisecond_keep_their_order` fails on old code; c1 test 40/40 after vs 39/40 before |
| P2 | `release record` runs the release gate again, only on the clean base tip, and refuses when the tip moves during the prompt | the human authorized a release on a stored, possibly forged gate result (R-7) | `release.py` | none | the command now needs the base branch checked out at its tip (it already recorded that commit) | three `test_refused_*` tests fail on old code ("DID NOT RAISE") |
| P3 | `status` and `release state` say what their state rests on (`trust:` lines, `evidence` key) | records presented as verified state; a forged human or release not visible (R-5a, R-5b) | `status.py`, `release.py`, `human.py` | reads the local human store's checkpoint (not a proof; said so) | additive output only | `test_status_says_*`, `test_open_r5a_*`, `test_detected_r5b_*`, `test_a_genuine_release_record_*` |
| P4 | First-enrollment voucher reads the account's own store, found from the password database | `NU_SDLC_HUMAN_STORE` pointed at an empty file skipped the voucher (R-8) | `human.py` | the account store path | default store path now from `pwd`, not `HOME` (same file for a normal account) | `test_an_empty_store_named_by_the_environment_does_not_skip_the_vouch`; `voucher_before_after.py` True→False |
| P5 | A `verify run` is bound to the story's Verify lines; a changed line after a run raises the tier to hard-gate | `shell pytest` swapped for `shell true` passed silently (new finding during Mission 5) | `verify.py` | none | older run records without `checks=` are accepted as before | swap and weaken tests fail on old code |
| P6 | Guard refuses moving the base branch by `rebase`, `cherry-pick`, a moving `reset` (on base), `update-ref`, `branch -f/-m/-M/-c/-C`, `fetch <src> <ref>:<base>` | the merge rule's purpose bypassed by six other git verbs (R-9) | `_hooks/guard_git.py` | none | none; fails closed like the merge rule | 12 refusal cases fail on old code; 12 allowed cases pass on both |
| P7 | Unsupported-interpreter warning in `status` (shown at every session start) | hooks ran `python3` = 3.9.6, below the declared 3.10 | `cli.py` | none | none | `test_status_warns_on_a_python_older_than_supported` |
| P8 | Documentation: README "Trust boundary", corrected claims, AGENTS.md rule 9, `human.py` docstring, guard docstrings, STATUS refresh | claims beyond the guarantees | docs | — | — | `scripts/validate.sh` consistency and stale-text checks |
| P9 | One Stage 13 eval case | Stage 13, a human-escalation boundary, had no case | `evals/cases/` | — | — | dry-run setup passes; live run awaits budget |

Not done, by decision:

- No privilege-separation code (Option B): the topology is the owner's decision (03).
- No GitHub setting changed: external and consequential; proposal in `github-ruleset-main.json`.
- No guard rules for Python scripts or library calls: unwinnable by text rules; the boundary is
  Option B.
- No removal of `transition_records`, `unrecorded_passes`, `completed_problems`: each catches a
  hand edit, a partial forgery or a stale state for the price of a ledger read (section 06 maps them);
  removing them would make R-2-class forgeries pass the plain gate.
- No public-key signatures for authorizations: the stdlib has none; an external tool (`ssh-keygen
  -Y`) adds a dependency, and under one OS user the public key is as writable as everything else.
  Revisit with Option B.
- No fail-closed refusal on Python < 3.10: the owner's `python3` is 3.9.6 today and every repository
  with these hooks would lose its guard at once; a visible warning plus the PATH fix is proportionate.
