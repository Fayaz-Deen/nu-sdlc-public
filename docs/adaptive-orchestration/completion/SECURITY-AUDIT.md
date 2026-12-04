# Security audit of nu-sdlc at `784662d`

For a reader who maintains `nu-sdlc`. Each finding has the id the audit gave it and the `F-nn` id
it has in `FINDINGS.md`. The decisions that answer them are in `DECISIONS.md`.

## Scope and method

Two read-only audits were made on 2026-12-04, both at commit `784662d` on `main`:

- **Audit A, human authority and state integrity**: who counts as a human, the guard hook, the
  ledger and other state files, races and restarts. Ids `F1.1` to `F5.4`.
- **Audit B, evidence**: reviews, security reviews and the fit check, release re-check isolation,
  measured changed paths, completion states, and a check of claims made in earlier reports.
  Ids `A-1` to `D-3`.

What was read: the `nu_sdlc/` package, the guard hook (`nu_sdlc/_hooks/block_handwritten_state.py`),
the stage registry, the stage prompts and agent files that the findings cite, and the earlier
reports (`FINAL-REPORT.md`, `ARCHITECTURE.md`, `GAP-ANALYSIS.md`).

What was run:

- Audit A fed 41 Bash, 11 Write/Edit and 5 MCP payloads to the guard's pure `decide()` function,
  and ran probes of the environment, of the human boundary, of forged records, of ledger edits, of
  a lost update and of a look-alike `nu_sdlc` package next to the hook.
- Audit B ran probes as an agent (`CLAUDECODE=1`) in throwaway repositories, and once acted as the
  throwaway repository's human to resolve a decision, as the unit-test setup does.
- Audit B ran the unit tests in a fresh clone of `784662d`: 1153 passed in 193 s.
- Live eval runs (`EVALUATION-RESULTS.md`, round 1) found two more defects, `F-01` and `F-02`.

Every probe ran in a throwaway repository or against `decide()` alone. Nothing in the checkout was
changed, staged or committed by either audit. Nothing was pushed. The probe scripts are kept
outside the repository.

One caveat from audit B: another session changed the working tree during the audit (`cli.py`
gained `install --progress`, and `hooks.py`, `install.py` and some docs changed). The probes
imported that working tree. Line numbers in this file are those of `784662d`. The audited modules
are unchanged against `HEAD` apart from those lines, and no probe used the new flag.

Labels, as the audits use them: **CONFIRMED** means something was run that showed it.
**PLAUSIBLE** means it follows from reading the code or docs and was not run. **LIVE RUN** means a
live eval run showed it.

## Threat model

An agent runs as the user's own operating-system account. It has shell, file and MCP tools, so it
can run any program the user can, read and write the user's files, and call the user's connected
services (for example `gh` with the user's own token). It may be careless (it takes a shortcut
that skips a check) or adversarial (it looks for a way around a check). `nu-sdlc` must be the only
writer of delivery state, and some actions must stay with a human: sign-off, resolving a decision
without a basis, marking a manual criterion, pausing and resuming, changing the profile, opening a
pull request, abandoning a story, and pushing or merging.

## What the environment can and cannot vouch for

Audit A checked each signal an agent might be told apart by. CONFIRMED unless marked.

| Signal | Can an agent produce it? |
|---|---|
| `CLAUDECODE`, `NU_SDLC_HUMAN`, any `CLAUDE_*` variable | Yes. A child process can drop or set any of them. |
| A terminal (`isatty`, `/dev/tty`) | Yes. A pseudo-terminal from the standard library gives one, and the desktop Terminal pane is a real terminal with no `CLAUDECODE`. |
| The parent process chain | Yes. A double fork reparents the process. |
| The human reply count in `.ledger/human-turns` | Yes. See `F2.1`. |
| The Bash tool lacking `/dev/tty` | No, but the agent can run its command somewhere that has one. |
| What Claude Code puts in the PreToolUse payload | No (high confidence, not run), but the agent can replace the hook that reads it (`F3.3`). |
| A secret the agent never saw (a passphrase typed at a no-echo prompt, a hardware-key touch) | No, unless the agent first changes the code the human will later run (high confidence, not run). |
| A server-side rule (branch protection that needs a second account's review) | No, short of admin rights on the host (high confidence, not run). |

Two facts about this environment matter: the session's `PYTHONPATH` ends with `:`, which puts the
current directory on `sys.path` for every `python3` the session runs; and the Terminal pane runs a
command an agent sends as a normal user shell. In default permission mode the user approves that
exact line; in auto mode a classifier judges it; in a bypass-permissions run nothing does.

Conclusion of audit A: the environment gives no signal that proves "a human did this". It can only
show "something knows a secret". Decision D-1 builds on that.

## Findings by area

Severity is the audit's own. Where the two audits rate the same weakness differently, the higher
rating is used and the difference is noted.

### Human authority

**F1.1 (F-03), critical, CONFIRMED.** An environment variable is the human's credential.
`human.inside_agent()` (`human.py:24-25`) treats a process as an agent only when `CLAUDECODE` is
`1` and `NU_SDLC_HUMAN` is empty. A script that sets the override variable, or one that removes the
marker, passes every human-only check: sign-off, decision resolve, pause and resume were all shown.
Removing the marker leaves no trace at all; the override leaves only a ledger note that nothing
reads. The unit tests get human authority the same way (`conftest.py:14-18`). Fix direction: D-1,
a per-action passphrase read from the terminal, an authorization event that each human-only effect
must cite, a gate check of those citations, `nu-sdlc human audit`, and removal of `NU_SDLC_HUMAN`.

**F2.1 (F-07), high, CONFIRMED (direct), PLAUSIBLE (indirect).** The human reply count can be
raised by an agent. A call to the counting function, built so that its name does not appear
literally, raised the count, and `interview confirm` and `interview close` then succeeded inside the
agent. The guard blocks only the literal call text and never sees a script file. Indirect ways, not
run because they cost money or act on the user's account: a headless session started from Bash, a
scheduled task, or another session in the same repository all fire the hook that counts replies.
The count is one integer per repository, not per session (`interview.py:44-66`). Fix direction:
D-2, an interview answer is a basis for `decision decide` only when the confirmation carries a
human authorization.

**Low, no id (F-36).** The refusal message names the override variable to the agent that hits it
(`human.py:36-38`). Fix direction: drop the name from the message; D-1 removes the variable.

### The guard hook

**F3.1 (F-08), high, CONFIRMED.** The human-only rule in the guard is a text match on the command.
Quoting or splitting the verb, calling the module by another name, a shell variable, a shell
function, `python3 -c`, a heredoc or a script file all get past it. Where the marker stays set, the
CLI's own check still refuses; where the same command also changes the environment, the CLI
accepts it (see `F1.1`). Fix direction: D-1 moves the authority into the CLI; the guard stays a
seatbelt that refuses obvious spellings early and explains why.

**F3.2 (F-09), high, CONFIRMED (guard verdicts; nothing was pushed).** Push, pull request and merge
are blocked only by spelling. A git alias for push and a `gh api` call that creates or merges a
pull request are allowed, and the CLI never sees them. Fix direction: add those forms to
`_OUTWARD` (`block_handwritten_state.py:103-106`). The real line is on the server: only branch
protection that needs a review by a second account stops a merge made with the user's own token.

**F3.3 (F-04), critical, CONFIRMED (mechanism), PLAUSIBLE (effect in a live session).** The guard
and the CLI can be replaced. The hook command runs the guard with `python3 -m`
(`hooks.py:51-54`), which puts the working directory first on `sys.path`. Run with the session's
`PYTHONPATH` in a folder that holds a small look-alike `nu_sdlc/` package, the hook command ran the
look-alike, which allowed everything. A Write of such a package into a product repository is
allowed by the guard, and the same look-alike also replaces the CLI for human-only commands. The
guard protects an installed package only under `site-packages` or `dist-packages`
(`block_handwritten_state.py:125-129`). Fix direction: install the hook with the absolute path of
the guard file; let the guard treat its own package directory, and any `nu_sdlc/` directory outside
it, as self-modify; remove the trailing `:` from `PYTHONPATH` (see `F-37`). D-11 states the limit:
in the `nu-sdlc` repository itself the CLI source is the product being edited and is not protected.

**F3.4 (F-10), high, CONFIRMED (guard verdict and code read).** `nu-sdlc install --assets <dir>` and
the `NU_SDLC_ASSETS` variable copy agent files, skills, the stage registry (which holds the seats
that review independence is judged by, and the retry limits) and, with `--mcp`, MCP servers from
any folder that looks like a checkout (`install.py:42-53, 84-101, 130-162`). The guard exempts it.
Fix direction: `install` with `--assets`, `--mcp`, `--user` or `NU_SDLC_ASSETS` becomes human-only
(D-1); the guard blocks those flags as a seatbelt.

**F3.5 (F-11), high, CONFIRMED.** The desktop Terminal pane runs human-only commands as the human.
Its shell has no `CLAUDECODE` and has a real terminal, and the guard allows the MCP call
(`_decide_mcp` reads only path-like strings, `block_handwritten_state.py:402-423`). Only the
approval card stands between, and only in default permission mode. Fix direction: the guard runs
its Bash rules on the `command` field of any terminal MCP tool; with D-1 the agent cannot type the
passphrase, so the pane no longer grants authority.

**Low, no id (F-37).** The session's `PYTHONPATH` ends with `:`, which puts the current directory on
`sys.path` (an environment setting, not code). Fix direction: remove the trailing colon from the
shell profile.

Two more observations from audit A, PLAUSIBLE and covered by `F3.1` and `F3.3`: a git hook the
agent writes runs outside the guard on the next commit, the human's included; and a subagent with
Bash can do everything above, while a wider tool list for a subagent can arrive through
`install --assets` (`F3.4`).

### State and ledger

**F4.1 (F-05), critical, CONFIRMED.** A hard-gate story ships with no human. One script took such a
story to Done and passed `gate --release --story`. The reserved agent name `nu-sdlc` is refused
only in `cli.cmd_log` (`cli.py:303-306`) and in `record_fit` (`interview.py:270-271`);
`memory.log_event` accepts any name. So every record the gate treats as "the CLI did this" can be
forged from Python: floor result, manual mark, fit record, branch start, retry reset. The sign-off
review was written to disk directly. Fix direction: D-1 (every human-only effect cites an
authorization the gate checks); refuse the reserved name in `memory.log_event` for callers outside
the CLI, or let the gate run the floor again at `--release --story` instead of trusting a floor
event.

**A-1 (F-06), critical, CONFIRMED.** `new story` can create a story that is already Verified.
`new_artifact` keeps a `Status` given with `--field` (`artifacts.py:301`), the one-line check covers
the title and fields but not criterion text, `--verify` or `--body` (`artifacts.py:294-296`), and
the parser reads criteria from the whole file (`artifacts.py:142-144`). A newline in criterion
text can add a verification line marked as passed. With a passing review the story then moved to
Done; `gate` passed and `status` printed `DELIVERY_COMPLETE`, with no code, no verify run and no
floor. The guard allows every `nu-sdlc` command before its protected-line check
(`block_handwritten_state.py:349-352`). Fix direction: force `Status` to `Draft` for a new story,
refuse `--field` keys the CLI owns, apply the one-line check to every criterion, verify string and
body, and parse criteria only inside the `## Acceptance Criteria` section.

**F4.2 (F-12), high, CONFIRMED.** `decision decide` accepts a basis file the agent wrote. The guard
allows writing a file under `business-context/` in the product repository, and
`interview.context_file_problem` checks only that the file exists (`interview.py:106-116`); the
`NU_SDLC_ASSETS` home can point anywhere. Fix direction: D-3, a basis file must be tracked,
unchanged in the working tree and equal to the version in the base branch. (Audit A proposed the
epic's start commit as the anchor; D-3 chose the base branch.)

**F4.3 (F-22), medium, CONFIRMED.** The ledger has no integrity. Lines can be appended, edited or
deleted; readers skip malformed lines silently (`memory.py:93-124`); the gate notices a deletion
only where it needs that event, and never an insertion or an edit. Fix direction: D-1's
authorization check values cover the ledger prefix, so `human audit` sees a rewrite before an
authorization. D-11: no separate hash chain, because code running as the same user can recompute
one.

**F4.4 (merged into F-13, F-14, F-34), medium, CONFIRMED.** Records that only say "an agent did
this" are treated as evidence: the security review, the fit check, the review seats and the
session start. The gate's Ready and Done checks rest on them. Audit B rates the security-review
part (`A-5`) and the seat part (`A-3`) high.

**F4.5 with A-9 (F-24), medium, PLAUSIBLE.** `pr sync` moves a merged story to Done with
`floor_checked=True` (`pr.py:188-195`). It trusts the `PR` header, which Python can rewrite to any
merged pull request, and it never compares the merged head with the floor commit, so commits pushed
to the branch after `pr open` are merged without a floor or a review. Needs `gh`, so not run. Fix
direction: accept only the URL that `pr open` logged, and refuse Done when the merged head differs
from the floor commit.

### Races and restarts

No finding for concurrent ledger appends, `decisions.jsonl`, the claims file, interview rows or
the merge lock: they are locked and written atomically or fail safe.

**F5.1 (F-23), medium, CONFIRMED.** A lost update on one story. Story, epic and review files are
written atomically but read-modify-written from a copy loaded earlier, with no lock
(`artifacts.py:200-215, 262-273`). A writer with a stale copy put a Blocked story back to In
Progress, and the gate reported nothing. Fix direction: take the story lock around each
read-modify-write and re-read inside it (`set_field`, `set_verified`, `transition`).

**F5.2 (F-31), low, PLAUSIBLE.** `verify-report.json` is read-modify-written with no lock; two
parallel `verify run` calls lose a row, and a torn file breaks `verify run`. Fix direction: the
same lock, plus write to a temporary file and replace.

**F5.3 (F-32), low, PLAUSIBLE (guard verdict CONFIRMED).** The per-session budget counts from the
last `session ... started` event, which any agent can log (`loop.py:119, 260-270`). Fix direction:
key the budget to the hook's `session_id`.

**F5.4 (F-33), low, PLAUSIBLE.** `NU_SDLC_STATE` can point an agent's `gate` or `next` at a fake
state folder. The guard's own commit check uses the hook's environment and is not fooled. No fix
proposed.

Kills between two writes, PLAUSIBLE from reading, not rated as findings: a kill inside `signoff`
leaves a sign-off review with no ledger trace (only the index drift shows it); a kill inside
`route_failure` leaves a Blocked story with no decision, which the gate does not see.

### Reviews and evidence

**F-01, high, LIVE RUN.** `nu-integrator` re-runs `nu-sdlc gate --release --story` from the main
checkout, where the story's code is absent. The re-verify fails there and stamps the criterion as
not verified in the story file; the gate then fails from the story's own branch too, and the one
Stage 12 retry is used up. Seen in `merge-conflict-goes-back-to-stage10` and
`outside-commit-needs-floor-again`. The stamping is the same mechanism as `B-2` below. Fix
direction: D-7, a release re-check logs its result with the commit and never rewrites the story.

**A-2 with F-02 (F-02), high, LIVE RUN and CONFIRMED.** A review is not tied to a commit or to the
changed paths, so a pass from before later commits still counts. Audit B showed Done accepted with
a review older than a commit that added an auth file; a live run merged a commit made after the
Stage 11 review that no reviewer saw. `ARCHITECTURE.md:71-72` chose this on purpose, so that Stage
12 can add documentation commits. Fix direction: D-5, the CLI stamps the commit and measured paths
on the review, and the review is stale once the branch moves outside documentation paths.

**A-3 (F-13), high, CONFIRMED.** Author and Reviewer are names the caller types, and the author's
seat can approve itself; independence is judged on the written names (`status.py:83-84`). The CLI
has no caller identity. Fix direction: D-5 derives the author's seat from the ledger's Stage 10
events. Stated limit: seat independence becomes "consistent with the ledger", not proven.

**A-4 (F-25), medium, CONFIRMED.** An empty or generic review body passes. Fix direction: D-5, the
body must hold findings (or say there are none) and name what was checked.

**A-5 (F-14), high, CONFIRMED.** The security review is a free ledger line, not an artifact. A line
logged for the epic before any story existed let a later hard-gate story pass Ready, with no threat
model on disk; no commit, scope, findings or disposition is recorded, so an open critical finding
blocks nothing. A tier raised later by the floor is satisfied by the same kind of line. Fix
direction: D-5, a security review becomes a review file with a findings table whose severities and
dispositions set the verdict; an open critical or high finding blocks.

**A-6 (F-15), high, CONFIRMED.** The fit check's sign-in and payment, data-store and size lines are
never compared with the diff. A quick story that changed auth, payment and model files and 30
pages passed the floor with no decision. `not_quick_paths` has no auth or payment pattern, and
`sensitive_paths` raises only an autonomous story, which a quick story never is. Fix direction: D-6,
the floor checks sensitive paths as well as not-quick paths for a quick story. "Small" stays a human
judgment.

**A-7 (F-26), medium, CONFIRMED.** One human "accept as quick" covers every later not-quick path,
because the acceptance matches on story and question only and the question names no paths
(`floor.py:142, 153-157`). Fix direction: D-6, an acceptance covers only the paths it names.

**A-8 (F-34), low, CONFIRMED.** The latest fit record wins, whoever wrote it: a "fits" record after
a "does not fit" one passes the gate. Fix direction (audit B): such a reversal needs a human, which
under D-1 means an authorization.

### Release scope

**B-1 (F-16), high, CONFIRMED.** One story's failed release re-verify stops every story's commits
and every other story's release gate. The re-verify writes the result into the story file
(`verify.py:33-68`), the plain gate then fails for the whole repository, the guard's commit check
refuses commits on other branches, and `gate --release --story` for an unrelated story fails with
the first story's violation, which Stage 12 routes as the unrelated story's own failure. The first
`route 12-release` is a retry that changes nothing. Fix direction: D-7, the re-check reports and
does not stamp; the per-story gate and the commit check judge one story plus the four truly
repository-wide checks; a failure goes back through one route.

**B-2 (F-17), high, CONFIRMED.** The repository-wide `gate --release`, run from `main`, stamps
`no` on every Verified story whose code is not on the checked-out commit. Fix direction: D-7.

**B-3 (F-18), high, CONFIRMED.** The same on a Done story is permanent: Done is final, so the story
cannot go back, and every commit is refused until someone makes the old criterion pass again. Fix
direction: D-7.

**B-4 (F-27), medium, CONFIRMED.** A floor that raises one In Progress story's tier makes the plain
gate fail for everyone on the missing security record, and the guard refused a commit for another
story. Fix direction: D-7, the per-story gate and commit check.

### Measured paths

**C-1 (F-19), high, CONFIRMED.** An undeclared change is invisible to scheduling: a story that
declared one folder and committed into another was still grouped and handed out in parallel with
the story that declared the second folder. Scheduling reads only the declared `Blast-Radius`.

**C-2 (F-20), high, CONFIRMED.** The overlap test (`loop.py:582-586`) compares strings, so globs,
`*`, a leading `./`, `..` segments and case differences never overlap, although the field help says
"paths or globs".

**C-3 (F-28), medium, CONFIRMED.** After a rebase, the floor diffs from the story's old start commit
and counts other stories' changes as its own; one story was raised to hard-gate for another
story's work.

**C-4 (F-29), medium, CONFIRMED.** Ignored and generated files are outside the diff and still make
evidence pass: a criterion that tested an ignored, never-committed file passed.

**C-5 (F-35), low, PLAUSIBLE.** Uncommitted work in a coordinator's worktree is invisible to the
main checkout's scheduling. Not a release gap, since the floor refuses a dirty tree.

Fix direction for all five: D-8, changed paths are measured from git on every call (committed
changes since the merge base, plus the worktree's uncommitted and untracked files, renames with both
names), scheduling uses declared and measured paths together with a comparison that understands
folders and globs, a story that cannot be measured runs alone, and Done is refused while measured
paths go beyond the declared ones. For `C-4` audit B states a residual: a criterion that needs an
ignored build output still passes.

### Completion

**D-1 (F-21), high, CONFIRMED.** Done needs no merge in either integration mode. An agent moved a
story to Done and logged "shipped, merged" while the branch was not in `main`; `status` printed
`DELIVERY_COMPLETE`. Fix direction: D-9, Done is refused until the verified commit is in the base
branch (local) or `pr sync` saw the merge (pr).

**D-2 (F-30), medium, CONFIRMED.** `WAITING_FOR_HUMAN` is printed while other work can go on; the
state also ignores a pause and pending manual criteria. Fix direction (audit B): waiting for a
human only when nothing can move without one.

**D-3 (F-38), not rated.** No evidence of a passing release gate exists, because `gate` writes no
ledger event, so `RELEASE_READY` cannot be computed. Fix direction: D-9, the release gate logs its
result with the base commit, and the state holds only while the base tip equals it.

## Limits no local design removes

- A process with the user's account can edit the `nu-sdlc` code the human later runs, so that the
  check is skipped or the passphrase is recorded the next time it is typed. The guard can make this
  harder; nothing local makes it impossible.
- It can replace the stored check value or forge an authorization event. The gate cannot verify a
  keyed check value without the secret; `nu-sdlc human audit` and diff review find these after the
  fact, they do not prevent them.
- A weak passphrase can be guessed offline; key derivation makes this slow, not impossible.
- Push and merge with the user's git-host token are outside the CLI. Only branch protection on the
  host, with a required review from a second account, stops them.
- The caller's identity cannot be proven locally, so seat independence of a review is "consistent
  with the ledger", not proven, unless the harness payload names the subagent (PLAUSIBLE, not
  checked).
- In the `nu-sdlc` repository itself the CLI source is the product being edited, so it is not
  protected from an agent working on it (D-11).

Two places where the audit and `DECISIONS.md` differ, and the decision wins: audit A proposed
`scrypt` and storing the check value in the repository's `config.json`; D-1 uses PBKDF2-HMAC-SHA256
(`scrypt` is missing from the Python that ships with macOS) and keeps the check value under
`~/.config/nu-sdlc/`, with only a fingerprint in the repository.
