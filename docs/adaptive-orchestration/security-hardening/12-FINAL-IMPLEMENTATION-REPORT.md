# 12 — Final implementation report (findings F-1 to F-8 of 11, onboarding)

F-1 to F-5 were fixed on `fix/trust-boundary-hardening` (commit `557a859`, merged to `main` as PR #2,
`dad517a`). F-6 to F-8, the onboarding check and the supervised operating documents were done on
`fix/supervised-readiness`, cut from that merge. Results of the final branch: 07 and the last section.

## F-1 — voucher change broke throwaway enrollments: reverted

**Decision: revert C4 instead of patching it.** The account-store voucher stopped one route only: a
process with a pseudo-terminal that names an empty `NU_SDLC_HUMAN_STORE`. Any script can skip it
anyway (patch `account_store_path`, or write `config.json`, the ledger and a store record directly;
attack B in 11). Every escape hatch for `validate.sh` and the evals would be an environment variable
the same process can set. Kept, it bought nothing against a script and broke the owner's validation
tooling the moment a human enrolled, and an unreadable account store blocked every first enrollment.

- `human.py`: `account_store_path` and `_vouchers` removed; `store_path` defaults to
  `~/.config/nu-sdlc/humans.json` from `HOME` again; the voucher reads the store in use, as at
  `525ecda`. The module docstring now says a script can enroll itself and make authorizations whose
  check values pass the audit.
- `conftest.py`: the account-store patch removed.
- `test_ledger_chain.py`: the test now pins the limit (`test_known_limit_an_empty_store_named_by_the_environment_needs_no_vouch`).
- Check: the reviewer's `vouch.sh` scenario no longer applies (no account store is read); case C
  (corrupt account store) cannot occur.

## F-2 — base-move guard rule: rewritten

Done by a separate agent (Fable model) on `_hooks/guard_git.py`, the rule's docstring in
`block_handwritten_state.py` and the base-move section of `test_adversarial_integrity.py`; verified
again here.

- Each git call is judged where it runs: the working folder, a leading `cd <literal path> &&`, then
  its own `-C <path>`. An unresolvable place (`cd $X`, a `cd` that is not first, `&` in between, a
  switch or checkout in the same command) counts as the base branch.
- Wherever it runs, a call that writes the base branch is refused: `rebase <upstream> <base>` and
  `--onto … <base>`, `update-ref` (option values skipped; `--stdin` and `-d` of the base refused),
  `branch -f/--force/-m/-M/-c/-C` naming the base as the branch written, `checkout -B`, `switch
  -C/--force-create`, `worktree add -B <base>`, and `fetch`/`pull` refspecs whose destination is the
  base from a local source (an existing folder counts as local). Calls inside `sh -c` and `eval` are
  read. On the base branch, `rebase`, `cherry-pick` and a moving `reset` are refused as before.
- Reviewer probe (`reviewer/probe_guard.py`) re-run: every former false refusal (`cd <wt> && git
  rebase main`, `git -C <wt> rebase main`, `branch -f story-x main`, `branch -c main backup`, `rebase
  main story-x`) is now allowed; every former bypass (`rebase story-x main`, `rebase --onto … main`,
  `update-ref -m`, `update-ref --stdin`, `checkout -B main`, `switch -C main`) is now refused.
  `reviewer/rebase_bypass.sh`: both commands refused.
- Tests: the section now has 77 parametrized cases (every row of 11's F-2, from the main checkout and
  from a worktree), plus the fail-closed case.
- Still open, by design or out of reach of text rules: a git call inside `$(...)` or backticks, or
  behind `env -u X git`; `git -C a -C b` uses the last `-C`; `git switch story-x && git rebase main`
  and `git status && cd <wt> && git rebase main` are refused (the place cannot be told). Pre-existing
  at `525ecda` and untouched: `git -C <wt> reset --hard` is not matched by the destructive rule.

## F-3 — another human's forged authorization read as checked: fixed

- `human._save_checkpoint` stores `checked`: the names the keyed check verified (`authorize`: the
  human who typed the passphrase; `audit`: every name asked). `keyed_checked` also requires the
  authorization's `by` to be in it (an older checkpoint without the list counts only its `by`).
- Tests (`test_forgery_boundary.py`):
  `test_another_humans_action_does_not_vouch_for_a_forged_authorization` (the reviewer's probe: the
  caution stays after `nu`'s action; the audit names `two`), and
  `test_an_audit_of_every_human_clears_the_caution_for_a_genuine_release` (a genuine release by `two`
  shows the caution after `nu`'s action, and not after an audit of both).
- Effect on a genuine release in a two-human repository: conservative — the caution shows until the
  releasing human, or an audit of every human, checks it.

## F-4 — claims corrected

- README: "no script and no pseudo-terminal stands in for it" now holds only once you have enrolled;
  the first-enrollment bullet says a self-made human passes the gate and the audit and leaves no
  `status` cue unless it skipped the store; the trust-boundary summary says the passphrase tells a
  forged `RELEASED` apart only if you enrolled before any agent ran; the table's human-passphrase row
  says so too.
- 02 (T5, T6), 06 (A8, A10), 10 (answers 1 and 4) corrected; 01, 04, 05 carry a "superseded in part"
  note; the docstring of `test_open_r5a_*` qualified.

## F-5 — report 07

Placeholders replaced with the final runs of this branch; counts corrected (see 07).

## F-6 — a changed Verify line: one human decision instead of hard-gate

- **Problem.** Any change of the Verify lines after a run raised the story to hard-gate, which also
  demands an operator sign-off and a story-level security review: heavy for a corrected path, and it
  fired on a new criterion too.
- **Root cause.** One hash over all lines, and the floor's test-guard response reused for it.
- **Policy decided.** A corrected check cannot be told from a weakened one (`shell false` to `shell
  true` is both), so a human must still see it; proportionately. The `verify run` record now carries
  a per-criterion map (text hash to Verify-line hash). A criterion whose Verify line changed, or a
  removed criterion, opens one decision ("The Verify lines changed after a recorded verify run") raised
  by `nu-sdlc verify run`, which `decision decide` refuses (`decisions._HUMAN_ONLY_RAISERS`): a human
  resolves it, and Done waits for it. A new criterion, a reorder or a renumbering opens nothing. The
  old pass is void after any change until `verify run` runs again (unchanged, `checks=` hash).
- **Files.** `verify.py` (`criteria_map`, `_guard_changed_checks`, run note `acs=`), `decisions.py`,
  `stages/10-implementation.md`, `stages/11-verification.md`, README "Verify lines".
- **Tests** (`test_adversarial_integrity.py`): passed command changed, failed command "corrected",
  strengthened, criterion removed, unchanged rerun (no decision), reorder and added criterion (no
  decision), new commit with the same checks (no decision), only a human answers the decision, and the
  existing swap-without-rerun test.

## F-7 — `status` parsed the ledger a dozen times

- **Measured** (20 stories, 20 000 events, CPython 3.13, median of 5): before 2.02 s and 12 parses;
  after 0.39 s and 1 parse. Small repository (20 events): 0.42 s before, 0.46 s after (noise).
  Peak memory of the parsed events at 20 000 events: about 20 MB. Details: 15.
- **Implementation.** `memory.one_read()`, a context-variable scope: inside it, every
  `read_events` of a ledger filters one parse; it is discarded at the end of the block, so nothing
  outlives the command or crosses processes, and a `log_event` inside it drops the copy. Callers get
  copies of the events. `status` and `release state` run inside it. No global cache; malformed and
  partial lines are skipped exactly as before (`_parse` is the old loop).
- **Tests** (`test_ledger_chain.py`): one parse with correct filters and copies; a write inside the
  block is seen and nothing is kept after it; `status` prints the same with and without the scope.

## F-8 — the release record is of exactly the state the human authorized

- **Problem.** After the passphrase, only the base tip was compared; a story, review or setting
  changed during the prompt (up to 120 s) went unnoticed.
- **Implementation.** `release._snapshot`: the base tip, the checkout's commit, the hash of every
  epic, story and review file, `config.json`, `decisions.jsonl` and `stage-registry.json`, taken after
  the release gate ran and before the prompt; and the ledger bytes. After the prompt the snapshot is
  taken again; any difference, or a ledger that grew by anything but the authorization itself, refuses
  the record and names what changed. Files outside the state folder are no part of it (the release
  is of a commit).
- **Tests** (`test_forgery_boundary.py`): story status, criterion, Verify line, review record,
  release configuration, decisions and a ledger event changed during the prompt are refused (7 cases,
  all "DID NOT RAISE" on `main` before the fix); the base tip moving is refused; no change and an
  unrelated file record the release. Details: 14.

## Onboarding — `nu-sdlc doctor`

A read that lists, ok/warn/fail: the hooks' `python3` (version, imports the guard), the guard hook in
`.claude/settings.json`, the human store (readable, how many humans), the enrolled names and whether
this machine's store holds their check values, and whether a passphrase check of this ledger was made
on this machine. Exit 0 and "READY for supervised operation" only when every line is ok; it ends
saying it is no boundary. Nobody is enrolled automatically; no passphrase is shown. Tests:
`test_doctor.py` (fresh repo, enrolled never checked, ready after an audit, unreadable store and old
python, an enrolled name unknown here). On this checkout today: NOT READY (python3 3.9.6, nobody
enrolled). Procedure: `docs/security/SUPERVISED-OPERATING-MODE.md`; checklist:
`docs/security/PRODUCTION-READINESS-CHECKLIST.md`.

## Validation after the fixes

| Check | Result |
|---|---|
| Full suite, CPython 3.10.20 | 2417 passed, exit 0 (1044 s) |
| `scripts/validate.sh`, CPython 3.13.12 first on PATH | both suite passes 2417 passed; scan, gate, consistency, stale text, registry, fresh install + hard-gate end to end: 0 findings, exit 0 |
| Reviewer's guard probe and `rebase_bypass.sh` | every row as required (see F-2) |
| Reviewer's `vouch.sh` (owner in the account store; corrupt account store) | eval-style enrollment rc=0 in every case (was rc=1 twice) |
| Eval real-setup tests, 3.10 | 40 passed |

The rows above are for F-1 to F-5 (PR #2). On the final branch `fix/supervised-readiness`, with
F-6 to F-8 and `doctor`: 2440 tests; full suite on CPython 3.10.20 2440 passed (1298 s);
`validate.sh` on CPython 3.13.12 at `ef897b8`: both suite passes 2440 passed, 0 findings, exit 0 (07).
Live evaluation: 16. GitHub protection: 17. Not done here: the push, the pull request and its CI run
(the guard refuses them from an agent; 19).
