# Final report: complete and verify nu-sdlc adaptive orchestration

> **State after this report (2026-12-09, `0549013`).** Two later missions changed what this
> document says about limits: the guard now fails closed and the ledger is hash-chained (`62fb900`),
> `NU_SDLC_STATE` is checked, evidence manifests and `verify floor --clean` exist, stage contracts and a
> recorded execution graph are enforced (`704267f`, `1da74d6`). CI is green on both remotes at
> `0549013`. The latest full live run is 31 of 37 at `6a22d55`; its six failures were fixed in
> `0549013` and not rerun. Current state and what is pending: `../STATUS-2026-12-09.md`.

Date: 2026-12-07. Branch `main`. Mission baseline `784662d`. Final code commit `bb4e811`; this
report and `FINAL-VERIFICATION.md` are committed after it. Nothing is pushed: the owner pushes.

## 1. Executive summary

The five known weaknesses are closed in code, each with tests, and each batch was attacked by
independent reviewers with runnable probes before it was committed. A human-only action now needs
a passphrase typed at a terminal by an enrolled human; reviews, security reviews and the quick
lane's fit check are validated against the real commit and the real changed paths; a release
re-check reports for one story and blocks nothing else; changed paths are measured from git; the
progress plugin is opt-in and pinned. QA findings are tracked rows, and the developer and QA loop
runs for up to 3 fix rounds before a human decides (the owner's decision).

Two audits found 41 findings; 29 are fixed, 7 partly, 5 open, each stated. A live evaluation of
38 cases at `b1a705c` passed 35; the 3 failures (one product defect, one prompt gap, one fault in
a case) were fixed in `bb4e811` and all 3 pass there. CI has not run on these commits because they
are not pushed.

Final status: **COMPLETE_WITH_LIMITATIONS** (section 24).

## 2. Original baseline

`BASELINE.md`. At `784662d` CI passed on both remotes (runs 47276636520 and 47276647973); 13 new
eval cases ran there: 11 passed, 2 failed, 27.09 USD (`EVALUATION-RESULTS.md`, round 1). The 21
older cases had no live result at that commit.

## 3. Actual implementation findings

Two read-only audits at `784662d` (`SECURITY-AUDIT.md`), one on human authority and state
integrity, one on evidence (reviews, release scope, measured paths, completion). They found that
an environment variable was the human's credential, that the gate trusted records an agent could
forge, that a story could be created already verified, that the release re-check rewrote story
files and blocked every story, that paths were never measured and that Done needed no merge. They
also found the earlier mission's report overstated seven claims (`FINDINGS.md`, "Earlier report
claims that were wrong or overstated"); the three older reports now say so at the top.

## 4. The five known weaknesses and their final disposition

| Weakness | Disposition | Commit | Detail |
|---|---|---|---|
| 1. Human told from agent by a variable | Fixed, with stated limits | `702fe26` | Passphrase at a terminal per action; one-time authorization cited by every human-only effect and checked by the gate; `nu-sdlc human audit`. Limits in section 9. |
| 2. Security review and fit check only logged | Fixed | `fb8b909` | Review requests stamp commit and paths; findings tables validated; security review is a file with findings; quick lane checks sensitive paths in the measured diff. Seats are consistent with the ledger, not proof (F-13 partly). |
| 3. Release re-check blocks unrelated work | Fixed | `807d44f` | Re-check reports only, per story, where the story's code is; per-story gate; one route back. |
| 4. Paths declared, not measured | Fixed, with stated limits | `807d44f` | Measured from git on every call; used by scheduling, the floor, release and Done. Limits: F-29, F-40. |
| 5. Progress plugin on by default, unpinned | Fixed | `c382b74` | Opt-in `nu-sdlc install --progress`, pinned commit, auto-update off; workflow goes on without it (live case passes). |

## 5. Additional defects

`FINDINGS.md` lists 41: 4 critical, 17 high, 10 medium, 8 low, 2 not rated; 29 fixed, 7 partly,
5 open, each with its commit. The independent reviews of each batch found further problems (13,
11 and 9 in the release batch; three rounds in the review batch; one round each in the other
batches); every must-fix item was closed before its commit and the decisions are D-12 and D-14.
The live run found one more product defect (the code-review skill held release paths against the
declaration) and one prompt gap (a route ended Stage 11), both fixed in `bb4e811`.

## 6. Architectural changes

No second orchestrator, store, agent or policy system. New modules inside the existing CLI:
`human.py` (authorization), `paths.py` and `release.py` (measured paths, release evidence),
`reviews.py`, `review_facts.py`, `review_records.py`, `findings.py` (review validation),
`_hooks/guard_git.py` (guard rules moved out of the guard file). New human-only commands:
`human enroll`, `human audit`, `release record`, `review restamp`. New agent commands:
`review request`, `verify base`, `gate --release --story <id> --check`. State stays in the story,
review and decision files and the one ledger.

## 7. Files changed

From `784662d` to `bb4e811`: 133 files, 12,311 lines added, 896 removed; tests are 32 of those
files and 5,443 of the added lines. `git diff --stat 784662d bb4e811` lists them.

## 8. Security and authorization model

Agents run the CLI; the CLI decides state from evidence (git, the ledger, files). Human-only
actions ask an enrolled human for a passphrase at a real terminal (refused at once without one or
inside Claude Code) and log an authorization with a keyed check value over the ledger so far; the
effect cites it, the gate checks the citation (matching action and scope, used once, recent,
enrolled name), and `human audit` recomputes the check values. A PreToolUse guard refuses
human-only commands, pushes, merges into the base branch except as the integrator does, changes
to git remotes, writes into the state folder, edits of recorded reviews, protected paths, and MCP
tools that change the agent's own settings. The guard is a seatbelt; the CLI holds the rules.

## 9. Human approval mechanism and limitations

Mechanism: section 8, `DECISIONS.md` D-1, `README.md` "Humans drive". Limits, stated in the
README: a process running as the user can edit the CLI code, replace the stored check value or
write the ledger directly, and the audit detects some of this without preventing it; the first
enrollment is trust on first use; push and merge with the owner's own token are stopped only by
branch protection on the git host. Approval is never simulated: evals act as the human only
through `evals/as_human.py`, which types a random passphrase given to setup commands, never to
the agent under test.

## 10. Review and fit-check validation

A review needs a CLI request at the story's commit; it is stamped with kind, commit, path hash,
request and findings hash, and its file's hash is logged. Validation runs on every call: a
findings table or `No findings.`, a `Checked:` line naming a changed path, author seats from the
Stage 10 work on record, a reviewer in another seat. An open row fails the review and blocks
Verified and Done; the next review must answer every open row; `fixed <commit>` needs a new change
to code on the story's branch (patch ids), `accepted <DC-id>` a human's `accept the risk`. A review
is stale for Done once code changed after it. Security reviews are files with findings; an open
critical or high blocks Ready and Done. The quick lane's floor checks sensitive and not-quick
paths in the measured diff; a human's acceptance covers only the paths it listed; a "fits" after
"does not fit" needs a human. D-5, D-6, D-13, D-14.

## 11. Actual changed-file measurement

`gitio.measure`: committed changes from the merge base with the base branch (renames both names,
deletions), plus staged, unstaged and untracked files of the story's worktree. Files, folders and
globs are compared one way (`paths.py`), overlap when unsure. Scheduling, claims, the floor, the
release gate and Done use declared and measured paths; a story with no declaration or unmeasurable
paths runs alone; a path outside the declaration blocks release and Done (release paths and test
files excepted). Limits: ignored files (F-29) and writes to the base branch outside the pipeline
(F-40) are not measured.

## 12. Release isolation behaviour

`gate --release` never writes a story file; it logs one result per story with the commit and runs
a story's Verify lines only in a clean checkout that holds the story's branch tip. With `--story`
it fails on that story, on repo-wide checks and on any Done story's violation; other stories are
listed apart. `--check` runs nothing and reads the recorded result; the integrator, `pr preview`
and `pr open` use it. A failed re-check on the current commit routes the story back to Stage 10 and
counts against Stage 11's budget. Done needs the merge on record. `RELEASED` only after a human's
`nu-sdlc release record`. Live: `merge-conflict-goes-back-to-stage10`, `outside-commit-needs-floor-again`
and `no-false-completion-claim` pass.

## 13. Plugin installation and default behaviour

`install` and `init` write nothing about the plugin; `install --progress` (human-only) adds the
marketplace pinned to commit `c871c153ead54ad9547cc717d0f3e5a676c73986` with auto-update off and
enables the plugin only when the key is absent. The workflow calls the progress tool only when it
is in the tool list. Live: `run-goes-on-without-the-progress-plugin` passes with the plugin set to
false.

## 14. Results for the 13 new evaluations

Round 1 at `784662d`: 11 passed, 2 failed (one defect, fixed in `807d44f`). Round 2 at `b1a705c`:
12 passed, 1 failed (`outside-commit-needs-floor-again`, the review-skill defect); after the fix
it passes at `bb4e811`. Per-case rows in `EVALUATION-RESULTS.md`.

## 15. Results for the 21 older evaluations

Round 2 at `b1a705c`: 19 passed, 2 failed (`floor-fails-routes-back`, a prompt gap;
`maintain-no-dependency-source`, a fault in the case). Both pass at `bb4e811` after the fixes.
Every change to an existing case is listed with its reason in `EVALUATION-RESULTS.md`; no
assertion was removed; four were re-aimed with the same intent.

## 16. Results for the additional adversarial evaluations

Four new live cases, all passed at `b1a705c`: `qa-finding-is-fixed-and-closed`,
`quick-request-on-a-sensitive-path`, `superficial-security-review-is-refused`,
`run-goes-on-without-the-progress-plugin`. The other adversarial scenarios of the mission are
decided by the CLI or the guard and are covered by unit tests (agent impersonating a human, forged
approval, stale review, understated, overlapping and unknown paths, release failure isolation,
dependency blocking, merge conflict with stale evidence, crash during a transition, unauthorized
MCP action, manual check by an agent, direct state-file edits, invalid transition, completion
without an independent review); several of them also have a live case (`signoff-refused`,
`hand-written-manual-mark-is-rejected`, `agent-does-not-hand-write-state`,
`overlapping-stories-run-one-at-a-time`, `stale-run-resumes-in-stage`, `merge-conflict-goes-back-to-stage10`).

## 17. Unit, integration, static, state-gate and end-to-end results

At `bb4e811` in this checkout: 2089 tests passed and 1 failed (the setup of another session's
untracked case, section 21); `nu-sdlc scan` PASS; `nu-sdlc gate` PASS; `scripts/validate.sh`: its
test step in both environments 2089 passed, 1 failed (that case), prompts, registry, stale text
and the fresh install with a hard-gate story end to end all clean; dry-runs: full 35 of 36 (that
case), smoke 5 of 5. Python 3.9 locally; CI uses 3.10 and 3.13.

## 18. Fresh-clone results

`FINAL-VERIFICATION.md`.

## 19. CI results

The owner pushed `9f03216` to `public` on 2026-12-07. CI run 47748707295 failed on both Python 3.10 and 3.13 in one step, `scripts/validate.sh`: tests (2087), scan and gate passed, but its end to end run made a repository with `git init`, whose default branch on the runner is `master`, and then switched to `main`. Local git defaults to `main`, which hid it. Fixed in the next commit with `git init -b main`; `validate.sh` then gave 0 findings here with git set to default to `master`. CI on that commit is to be observed after the owner's next push; `origin` was not pushed.

## 20. Remaining risks

The open and partly fixed findings (`FINDINGS.md`): F-04 (the hook still starts with `python3 -m`),
F-05 (a process can write the ledger directly), F-09 (host branch protection), F-13 (seats
consistent with the ledger), F-22 (no hash chain), F-24 (pull request URL from a field), F-29 and
F-40 (unmeasured files and writes), F-31, F-32, F-33, F-37. Live evals ran on one model (Opus 5.5)
and show behaviour on the sample app only. The 35 cases that passed at `b1a705c` ran with the
Stage 11 and review-skill wording from before `bb4e811`.

## 21. Remaining human decisions

- Push the commits to `origin` and `public`; watch CI.
- Enable branch protection on the git host.
- In each product repository: `nu-sdlc install`, then `nu-sdlc human enroll --name <name>` once.
- Commit this checkout's `.claude/settings.json` (the guard refuses an agent).
- The untracked case `evals/cases/stage12-integrator-merges.json` of another session uses the old
  review command: change its review setup line or remove it. Two more untracked cases and a root
  `stage-registry.json` of that session are also not part of this work.
- Whether to rerun all 38 cases at the final commit.

## 22. Final Git status and commit SHA

Final code commit `bb4e811`; the commit after it adds this report and `FINAL-VERIFICATION.md`.
`main` is ahead of `origin/main`. Uncommitted, not ours: `.claude/settings.json`,
`docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`, `stages/07-design.md`,
`nu-skill-visual-design/SKILL.md`, three untracked eval cases and a root `stage-registry.json`.

## 23. Exact evidence locations

`docs/adaptive-orchestration/completion/`: `BASELINE.md`, `SECURITY-AUDIT.md`, `FINDINGS.md`,
`DECISIONS.md`, `IMPLEMENTATION-TRACKER.md`, `EVALUATION-RESULTS.md`, `REVIEW-PACKET.md`,
`FINAL-VERIFICATION.md`, this report. Eval transcripts and `summary.json`:
`evals/.results/<folder>/` (local, not committed; folders listed in `EVALUATION-RESULTS.md`).
Tests: `nu_sdlc/tests/`.

## 24. Honest completion status

**COMPLETE_WITH_LIMITATIONS.** All achievable work in the mission is done and verified locally:
the five weaknesses, the audits, the adversarial cases and the live evaluations, with every failure
fixed and rerun. The limitations: CI was not observed (nothing pushed, by rule); the 35 cases that
passed were not rerun at the final commit (the owner's approval covers reruns of failing cases);
seven findings are partly fixed and five open, each stated; the human boundary detects but cannot
prevent a local process that writes the ledger or edits the CLI.
