# 01 — Forensic review (security-hardening mission, 2026-12-09)

> **Superseded in part (2026-12-09, after the post-implementation audit, 11 and 12).** The account-store voucher (R-8 fix, P4, C4) was reverted; the forged-human case is not "made visible" when the script also writes the store; the base-move guard rule was rewritten. Read 11 and 12 with this file.

Baseline: `main` at `525ecda4ea7acd629a94988ba8dc152e3a95a86c`, clean tree. Work branch:
`fix/trust-boundary-hardening`, created from that commit before any edit. Every reproduction below
ran in a disposable repository under the session scratchpad, against this checkout, on CPython
3.13.12 (`uv` venv, `pip install -e .`), with `CLAUDECODE` unset and a scratch human store.

The prior audit (`~/nu-sdlc-independent-review-2026-12-09/`) was treated as claims. Its PoC
`forge.py` was read, then re-run unchanged; new PoCs were written where its claims did not reach.

## 1. The prior audit, challenged

| Prior claim | Verdict | Evidence |
|---|---|---|
| R-3: a consistent forged history (no state command) passes `gate`, `scan`, `gate --release --story`, `gate --release`, reads `RELEASE_READY` | **Confirmed** | re-run: all four PASS, `status` RELEASE_READY; now pinned as `test_open_r3_a_consistent_forged_history_reaches_release_ready` |
| R-2: a forged Done with a failing Verify line passes the plain gate and reads RELEASE_READY; only `gate --release` catches it | **Confirmed** | re-run: `gate` PASS, `status` RELEASE_READY, `gate --release` FAIL, `status` then FAILED |
| R-4: the guard allows `python3 script.py` that writes state | **Confirmed** (by design; the guard does not read script contents) | probe matrix of the prior audit; `test_adversarial_integrity.py` documents the same |
| "RELEASED is the one state a forger cannot reach" | **Refuted** | R-5a and R-5b below: a forged release record reads `RELEASED` and passes the gate |
| "12 implementer agents have no live case" | **Undercounted** | 14 agents have no case (adds `nu-business-analyst`, `nu-tech-lead`); 0 Stage 13 cases; 0 pull-request cases (computed from `evals/cases/*.json`) |
| "Branch protection is off" | **Incomplete** | private `nu-sdlc`: protection and rulesets are **not available** on the account's plan (HTTP 403 "Upgrade to GitHub Pro"); `nu-sdlc-public`: none set (404, rulesets `[]`) |
| The 3.13 failure is "an order-dependent test-isolation flake" | **Wrong root cause** | it is a product bug in `ids.new_id`: two ids in one millisecond sort by their random tail (990 inversions in 2000 pairs); it fails in isolation too (1 of 40 runs) |

## 2. New confirmed findings

**R-5a — forged human and forged RELEASED, no human enrolled.** `forge_release.py --enroll` writes a
`humans` entry into `config.json`, an `enroll` event, an `auth release-record` event with a made-up
check value and a `release recorded` event, all with correct chain links. Before: `gate` PASS,
`status` RELEASED, `release state` RELEASED. Nothing in the tool detects it: no store holds the
name and no human exists to run an audit.

**R-5b — forged RELEASED, a real human enrolled.** Same, without the enrollment, citing the real
human's name. Before: `gate` PASS, `status` RELEASED. `human audit` with the real passphrase:
`the check value is wrong; it was not made with owner's passphrase` (detected). The human's next
human-only command is refused for the same reason (`_own_audit`).

**R-6 — self-enrollment through a pseudo-terminal.** With no human enrolled and an empty store,
`evals/as_human.py --enroll <name>` (a script driving a pseudo-terminal) enrolls a name with a
passphrase the script chose; from then on its authorizations carry valid check values and pass even
the audit. Conceded in `human.py`; reproduced as the setup step of R-5b.

**R-7 — the release record trusted a stored gate result.** `release.record` read
`status.completion`, which reads the latest `release gate ok commit=<tip>` record. On the R-2 state
the human would have been asked to authorize, and `RELEASED` written, for a story whose Verify line
fails. Also: it ran from any branch, and did not notice the base tip moving during the passphrase
prompt (up to 120 s). All three reproduced as failing tests on `525ecda` ("DID NOT RAISE").

**R-8 — the first-enrollment voucher could be skipped.** The voucher read only the store named by
`NU_SDLC_HUMAN_STORE`; pointing it at an empty file let a process with a pseudo-terminal become the
first human of a new repository although the machine's own store held a human. Reproduced with
`voucher_before_after.py`: before `intruder enrolled: True`, after `False`.

**R-9 — the base branch moved by routes the merge rule did not read.** On the base branch of a
state repository the guard allowed `rebase`, `cherry-pick`, `reset --soft`, `update-ref
refs/heads/main`, `branch -f main`, `fetch . side:main` (probe in `06-ADVERSARIAL-TEST-REPORT.md`),
while it refused `git merge` for exactly that reason.

**R-10 — the id order bug.** See section 1; it is also why `next` could hand out the second of two
stories filed in one millisecond first.

## 3. Release authority, traced

| Step | Command | Files | Ledger (reserved `nu-sdlc` unless noted) | Checked by | Recomputed | Record only | Needs the passphrase |
|---|---|---|---|---|---|---|---|
| Draft→Ready | `transition` | story `Status` | `status Draft -> Ready` | gate (`record_problem`, `problems`) | AC/Verify lines present | security review record | no |
| Ready→In Progress | `transition` (after `branch start`) | story | move; `branch … from …`, `integration …` | gate | branch exists in git | branch-start record | no |
| In Progress→Verified | `verify run`, `new review`, `transition` | story `Verified`, review file | `verify run …`, `review requested …`, `review file … sha256` | gate (`unrecorded_passes`, `verified_problems`) | review file hash vs record; Commit behind tip | who reviewed, who worked | no |
| Verified→Done | `verify floor`, merge, `transition` | story | `floor ok commit=…`, evidence, move | move-time checks; gate (`completed_problems`) | merge ancestry in git; paths vs Blast-Radius at the move | floor ran, branch start | hard-gate: sign-off (yes) |
| Done→RELEASE_READY | `gate --release` | — | `release gate ok commit=<tip>` | `status.completion` reads the record | Verify lines re-run by `gate --release` | the gate record itself | no |
| RELEASE_READY→RELEASED | `release record` (human) | — | `auth …` (keyed), `release recorded …` | `released()` checks the nonce exists, action and scope match | **now**: the full release gate, immediately before the prompt | check value (only `human audit` checks it) | yes |

Externally enforced: nothing locally. A git host with protected branches enforces only what reaches
the host.

## 4. Human authorization, audited

- First enrollment: open to any process with a (pseudo-)terminal while no human is enrolled (R-6);
  voucher from the machine's humans otherwise (R-8 fixed).
- Storage: PBKDF2-HMAC-SHA256, 600 000 rounds, 16-byte salt, store file 0600, folder 0700, never
  written through a link. Offline guessing of a weak passphrase stays possible.
- Nonce: 64 random bits, single use (`human.problems` reports a nonce cited twice or present twice),
  action and scope must match, the effect within 600 s after its authorization.
- Check value: HMAC-SHA256 over action, scope, name, nonce, time and the sha256 of the ledger before
  it. Proves the holder of the passphrase made that authorization at that ledger prefix. Does not
  prove anything to a reader without the passphrase: the gate and `status` cannot check it (R-5).
- Rollback: a keyed checkpoint in the store; the next keyed check sees a cut-back. A process that
  also rewrites the store defeats it until the human's passphrase checks the checkpoint's own value.
- Lockout: 5 wrong passphrases pause the name for 10 minutes at the prompt; no effect offline.

Existing tests already covered: wrong passphrase, missing terminal, `CLAUDECODE`, expired effect,
replayed nonce, wrong scope, forged check value, edited ledger, swapped check value, cut-back
ledger, tampered checkpoint, vouch (`test_human_auth.py`, `test_authorization_audit.py`,
`test_ledger_chain.py`).

## 5. Review independence

Author seats come from `10-implementation` events, the reviewer from `--reviewer`; both are names
any caller types (R-1 of the prior audit, re-confirmed by `forge_done` in the new tests). What is
proven: two different *names*, in different *seats*, consistent with the ledger, on the reviewed
commit and paths. Not proven: two sessions, two OS identities, two authenticated reviewers, or that
a review was read at all. Only `Operator-Signoff` (hard-gate) carries a human's passphrase.

## 6. Classification of every control (same-user deployment)

| Control | Class |
|---|---|
| CLI commands and their refusal checks | prevention for work through the CLI only |
| PreToolUse guard | deterrence |
| Hash chain | detection (edits, deletions, reorders; not consistent appends, not a cut tail) |
| Plain gate, `status` | detection of inconsistent records |
| `gate --release`, `release record` | recomputation of Verify lines |
| Passphrase authorizations, `human audit`, keyed checkpoint | detection with a secret; human process control |
| Protected branches on the host | operational boundary outside the machine (not configured; unavailable on the private repo's plan) |
| Separate OS user for state, CLI and store | operational boundary on the machine (not deployed) |

What a compromised same-user agent can still do after this mission: write any state, including
`RELEASE_READY` and `RELEASED`; enroll itself when no human is enrolled; edit the CLI, the guard and
the store. What changed: it can no longer get a human to authorize a release on unchecked state; it
can no longer skip the voucher with an environment variable; it can no longer move the base branch
through the git routes listed in R-9 by a direct command; and `status` no longer presents records
as verified state.
