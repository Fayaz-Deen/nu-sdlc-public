# 14 — Release race validation (F-8)

`nu-sdlc release record` waits up to 120 s for the passphrase. Anything that changes the state the
human is authorizing in that window must void the record.

## Flow (`nu_sdlc/release.py`, `record`)

1. Tag syntax; base branch and tip.
2. `_recheck_before_record`: checkout must be the clean base branch at its tip; `gate --release` runs
   again (every Verify line) and must pass.
3. Completion must be `RELEASE_READY` or `RELEASED`.
4. **Snapshot** (`_snapshot`): base tip, checkout commit, hashes of `nu-sdlc/epics|stories|reviews/*.md`,
   `config.json`, `decisions.jsonl`, `stage-registry.json`; and the ledger bytes.
5. `human.authorize`: the prompt; the authorization event is appended (sealed with the ledger prefix).
6. **Snapshot again** and compare; the ledger must be the old bytes plus only `auth …` events of
   stage `human` by the reserved name.
7. Any difference: refuse, name what changed, write no release record. Else the record cites the
   authorization.

## Tests (`nu_sdlc/tests/test_forgery_boundary.py`)

A wrapper around `human.authorize` makes the change after the passphrase was accepted and before
`record` continues, as a second process would during the prompt.

| Change during the prompt | Result | Test |
|---|---|---|
| Story status | refused | `test_refused_release_state_changed_while_the_passphrase_is_asked[story status]` |
| Acceptance criterion text | refused | `…[acceptance criterion]` |
| Verify line | refused | `…[verify line]` |
| Review record | refused | `…[review record]` |
| `config.json` (release configuration, profile) | refused | `…[release configuration]` |
| Decisions file | refused | `…[decision]` |
| Another ledger event | refused | `…[ledger event]` |
| A commit on the base branch (tip and checkout move) | refused | `test_refused_a_base_that_moves_while_the_passphrase_is_asked` |
| An unrelated file outside the state folder | recorded | `test_no_change_or_an_unrelated_file_records_the_release[unrelated]` |
| Nothing | recorded | `test_no_change_or_an_unrelated_file_records_the_release[None]` |

Against `main` before the fix (a detached worktree of `dad517a` with the new tests): 7 failed (every
state change except the tip was recorded), 2 passed (no change, unrelated file).

## Limits

- The authorization event stays in the ledger when the record is refused; it is cited by nothing, and
  the gate does not require an authorization to be used.
- A process that rewrites the snapshot's inputs back to their old bytes before the compare is not
  seen; under one OS user that is the same limit as every other record (README, "Trust boundary").
