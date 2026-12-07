# Review packet: nu-sdlc completion mission (status 2026-12-07)

This packet is for an outside reviewer. It states what was asked, what was built, how it was
checked, what failed, and what is still open. Every number below comes from a run that was
observed; nothing here is predicted. The final report (`FINAL-REPORT.md`) is not written yet.

## 1. What nu-sdlc is

`nu-sdlc` is a software delivery lifecycle for Claude Code. A stdlib-only Python CLI
(`nu_sdlc/`) owns all delivery state: story, epic and review files under `nu-sdlc/`, an
append-only event ledger, ids, status transitions and gates. 42 agent prompts
(`agents/nu-*.md`) and a workflow skill (`skills/enterprise-skills/nu-sdlc-workflow/`, one prompt
per stage) tell AI agents what to do; agents change state only by running CLI commands. A
`PreToolUse` guard hook blocks an agent's hand-written state, human-only commands, pushes, merges
into the base branch and edits to protected files. Some actions are human-only (resolve a
decision, sign off a hard-gate story, mark a manual criterion, open a pull request, record a
release).

The pipeline: Stage 01 interviews a human, Stages 02 to 06 write BRD, PRD, FRD, architecture and
tickets, then each story runs Stages 07 to 12 (design, planning, build, verify, release), and
Stage 13 observes on demand. `nu-sdlc next` hands out the next story and stage; `nu-sdlc route`
records a failure and answers retry, reassess or exhausted.

## 2. The mission

The owner asked to complete and verify the adaptive orchestration: audit the code, close five
known weaknesses, add adversarial evaluations, run all live evaluations at the final commit, check
a fresh clone and report honestly. Binding rules: no push, no pull request, no merge, no
destructive git, no weakened guard or assertion to make a test pass, never simulate human
approval, never claim a live evaluation passed unless it ran, mark anything not run NOT EXECUTED.

The five weaknesses:
1. A human was told from an agent by an environment variable.
2. A security review and the quick lane's fit check were records that a step was logged, not
   validated content.
3. One story's failed release re-check blocked unrelated stories and all commits.
4. A story's changed files were declared, never measured.
5. A third-party progress plugin was on by default and not pinned.

## 3. Commits (local on `main`, not pushed; base `784662d`, which CI passed on both remotes)

| Commit | What it does |
|---|---|
| `c382b74` | Progress plugin opt-in (`nu-sdlc install --progress`), pinned to a reviewed commit, auto-update off (weakness 5). |
| `702fe26` | Human authorization: an enrolled human types a passphrase at a real terminal for each human-only action; PBKDF2 check value in `~/.config/nu-sdlc/`, fingerprint in the repo; every human-only effect cites a one-time authorization that the gate checks; `nu-sdlc human audit` recomputes keyed check values over the ledger. The environment variable is gone. Also: `new story` can no longer create an already-verified story; installs from other asset sources are human-only; guard covers git aliases, `gh api` writes, the desktop terminal pane, `.git/config` and hooks (weakness 1). |
| `807d44f` | Release isolation and measured paths (weaknesses 3 and 4): the release re-check only reports and logs its result with the commit, never rewrites a story file, and runs only where the story's code is; a per-story gate judges one story plus repo-wide checks; changed paths are measured from git (merge base plus worktree) and used for scheduling, the floor and release; a path outside the declared `Blast-Radius` blocks release and Done; Done needs merge evidence; a story needs `branch start` in git; nine completion states (`NO_WORK` to `RELEASED`), `RELEASED` only from a human's `nu-sdlc release record`; story files written under a lock; Stage 11 fix limit 3 (owner's decision); README diagrams. |
| `b882ed4` | Findings table statuses with commit ids. |
| `fb8b909` | Review validation (weakness 2) and QA findings as rows: `nu-sdlc review request` then `new review`, stamped with commit, paths and hashes; findings table with severity and disposition (`open`, `fixed <commit>`, `accepted <DC-id>`); an open row fails the review and blocks Verified and Done; a fix must be a new change (patch ids recorded at request time, so a rebased or reworded copy does not count); `accepted` only through a human's `accept the risk`; a recorded review cannot be edited, a human repairs it with `nu-sdlc review restamp`; security reviews are files with findings, open critical or high blocks Ready and Done; quick lane checks sensitive paths in the real diff; guard blocks writes from inside the state folder. |
| `08129c7` | Every prompt aligned with the CLI (a test checks every command and flag the prompts name), one wording per fact pinned by tests, "stage by path, never `git add -A`", guard split into `guard_git.py`, MCP tools that change the agent's own settings refused, four new adversarial eval cases. |
| `b1a705c` | Tracker update; the round 2 eval run was made at this commit. |

Size of the change since `784662d`: 131 files, about 12,000 lines added, 900 removed (Python
CLI about 9,800 of the added lines, most of them tests).

Uncommitted at the time of writing: fixes for the three round 2 eval failures (section 7), the
round 2 results, and finding statuses. They are checked and will be committed next.

## 4. Owner decisions on record (`DECISIONS.md`)

- D-1: human authority is a passphrase typed at a terminal per action (not an environment
  variable).
- D-4: progress plugin opt-in and pinned.
- D-7 to D-9: release re-check reports only; paths measured each call; Done needs merge evidence.
- D-12, D-14: decisions from the independent reviews of the release and review batches.
- D-13: Stage 11 allows 3 developer and QA fix rounds (owner changed it from 2); then the story is
  Blocked and a human decides.
- D-15: owner approved the round 2 eval budget: 38 cases, caps 188 USD, reruns of failing cases
  after a fix.
- D-11: not done on purpose: hook started by file path (still `python3 -m`), a ledger hash chain.

## 5. How the code was checked

- Test-first for each behaviour (exceptions are listed in worker reports where a red run was not
  seen; they concern prompt phrase pins and tests that pin behaviour that already worked).
- Independent adversarial reviews with runnable probes after each batch: authorization batch 1
  review (8 points, all fixed); release batch 3 reviews (13, 11 and 9 findings); review batch 3
  reviews (with end-to-end walks of the stage prompts: clean pass, fix loop, fix loop with a
  rebase, three failing rounds then a human decision, hard-gate with a sensitive path, quick lane,
  hotfix, pull requests); prompt batch 1 review. Every must-fix item was closed before its commit.
- Deterministic checks at `b1a705c` plus the uncommitted eval fixes (run 2026-12-07):
  `pytest` 2089 passed, 1 failed; `nu-sdlc scan` PASS; `nu-sdlc gate` PASS. The one failure is
  the setup of `evals/cases/stage12-integrator-merges.json`, an untracked file of another session
  that still uses the old review command (one setup line to change; not part of this mission).
  `scripts/validate.sh` and the dry-runs were still running when this packet was written; at
  `08129c7` they gave 2 findings (that same test, once per environment), full dry-run 35 of 36
  (that same case) and smoke 5 of 5.
- Fresh clone of `b882ed4`: 1497 tests passed, scan and gate PASS. A fresh clone of the final
  commit is still to do.

## 6. Findings (`FINDINGS.md`): 41 in all

29 fixed, 7 partly fixed, 5 open. Not fully fixed:

| Id | Severity | State |
|---|---|---|
| F-04 | critical | partly: the guard refuses a look-alike `nu_sdlc` package in a product repo; the hook still starts with `python3 -m`, so the tool's own repo is not covered. |
| F-05 | critical | partly: human-only effects cite checked authorizations and `nu-sdlc log` refuses notes that read as human records; a process that calls the library directly can still write a reserved-name event; `human audit` detects a forged authorization, it does not prevent it. |
| F-09 | high | partly: push and merge spellings blocked; real protection is branch protection on the git host (owner). |
| F-13 | high | partly: review seats come from the ledger, consistent with it, not proof of who called. |
| F-22 | medium | partly: authorization check values cover the ledger; no hash chain. |
| F-24 | medium | partly: `pr open` needs a clean release check, `pr sync` compares merged head; the URL still comes from the `PR` field. |
| F-29 | medium | open, stated limit: an ignored file can still decide a criterion. |
| F-31 | low | partly: verify report written under the lock, not via a temporary file. |
| F-32 | low | open: session budget restarts on any logged session start. |
| F-33 | low | open: `NU_SDLC_STATE` can point a gate at another state folder. |
| F-37 | low | open: the owner's shell `PYTHONPATH` ends with `:` (environment, not code). |
| F-40 | medium | open, stated limit: a write to the base branch outside the pipeline is not measured as any story's change. |

## 7. Live evaluations

Round 1, at `784662d` (before this mission's code): 13 new cases, 11 passed, 2 failed, 27.09 USD.
Both failures were one product defect (the integrator re-ran the release gate where the story's
code is absent), fixed in `807d44f`.

Round 2, at `b1a705c`, 2026-12-06: 38 cases (34 of the mission plus 4 new adversarial ones),
35 passed, 3 failed, 46.00 USD, model Opus 5.5. Per-case table in `EVALUATION-RESULTS.md`.
The three failures:

1. `outside-commit-needs-floor-again`, a product defect: the code reviewer held the README and
   changelog that Stage 12 wrote against the story's `Blast-Radius` as high findings; rework could
   not close them, so the story stopped for a human. The CLI exempts release paths and test files,
   the review skill did not. Fixed: the skill and the reviewer card say the same as the CLI.
2. `floor-fails-routes-back`, a prompt gap: after routing a floor failure the session ended its
   turn instead of handing back to the developer and running the floor again. Fixed: Stage 11 says
   a route does not end Stage 11; the hand-back and the check repeat until pass or exhausted.
3. `maintain-no-dependency-source`, a case fault: the run correctly wrote "This is not a finding
   that dependencies are up to date"; the assertion matched the phrase. Re-aimed to match only an
   un-negated claim; new simulated runs show it passes the denial and fails a claim.

Every change to an existing case is listed with its reason in `EVALUATION-RESULTS.md` (setup
lines for new CLI rules; four re-aimed assertions, none removed).

Not yet done: rerun of the three failed cases at the fix commit. The 35 passing cases ran with
the earlier Stage 11 and review-skill wording; the owner's approval covers reruns of failing cases
only, so they will not be rerun unless the owner asks.

## 8. Not verified or not done

- CI: not observed for any of the 7 local commits (nothing is pushed; the owner pushes).
- The three reruns, a fresh clone of the final commit, `FINAL-VERIFICATION.md` and
  `FINAL-REPORT.md`.
- Python 3.10 and 3.13 (CI versions): only 3.9 ran locally.
- The usage window of the owner's account was at 93 percent of its seven-day limit during round 2;
  further live runs may stop on that limit.

## 9. Known limits, stated in the README

A process running as the user can edit the CLI code or write the ledger directly; the audit
detects some of this, nothing local prevents it. First enrollment is trust on first use. Branch
protection on the git host is the only real stop for a push or merge with the owner's token. Guard
rules on shell text are a seatbelt and cannot be complete. Seats and who asked for a review are
typed names, consistent with the ledger. `fixed <commit>` proves a new change to code, not that it
fixes the finding; QA re-checking each row is the safeguard. Ignored files and writes to the base
branch outside the pipeline are not measured.

## 10. Owner actions

- Push the commits: `git -C ~/nu-sdlc push origin main`, then `git -C ~/nu-sdlc push public main`.
  Note: `FINDINGS.md` and `SECURITY-AUDIT.md` go to the public mirror; they describe weaknesses,
  some still open, without runnable bypass text.
- In each product repo after pulling: `nu-sdlc install`, then `nu-sdlc human enroll --name <name>`
  once in a terminal. Stories in git now need `nu-sdlc branch start` before In Progress; in-flight
  stories need one new review recorded with the new commands.
- Turn on branch protection on the git host.
- Change one setup line of the other session's case `stage12-integrator-merges.json`, or remove it.

## 11. Questions for the reviewer

1. Is a passphrase typed at a terminal per action, with an audit that detects but cannot prevent a
   local process forging records, an acceptable human boundary for this tool?
2. Is "35 passed at `b1a705c`, the 3 failures fixed and rerun at the next commit" acceptable
   evidence for the final commit, or should all 38 run again there?
3. Are the five open and seven partly fixed findings acceptable as stated limits?
4. Does the 3-round developer and QA fix loop, with Blocked and a human decision after it, match
   the intended process?

## 12. Where the evidence is

`docs/adaptive-orchestration/completion/`: `BASELINE.md`, `SECURITY-AUDIT.md`, `FINDINGS.md`,
`DECISIONS.md`, `IMPLEMENTATION-TRACKER.md`, `EVALUATION-RESULTS.md`, this packet. Eval transcripts
and `summary.json` files: `evals/.results/<folder>/` (local, not committed). Tests:
`nu_sdlc/tests/`. README diagrams: top of "How it works" in `README.md`.
