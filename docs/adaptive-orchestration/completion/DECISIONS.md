# Decisions of the completion mission

Each decision names what was chosen, why, and what it does not do. The mission gave the owner's
defaults for three of them; the rest follow the mission's rule: the safest, smallest, reversible
choice that fits the existing CLI. Detail and evidence: `SECURITY-AUDIT.md` and `FINDINGS.md`.

## D-1 Human authority: a passphrase typed at a terminal, per action

**Chosen.** A human enrolls once (`nu-sdlc human enroll`). Every human-only command then opens the
terminal directly, shows the action and its scope, and reads the passphrase without echo. The CLI
logs an authorization event with a one-time code and a keyed check value that also covers the
ledger so far, and writes the effect in the same process. Every human-only effect must cite such
an authorization; the gate checks that it exists, matches the action and scope, was used once and
is recent. `nu-sdlc human audit`, run by the human, recomputes the check values and so finds a
forged authorization or a rewritten ledger. The environment variable `NU_SDLC_HUMAN` is removed.

**Why.** The audit showed that every signal the environment offers (variables, a terminal, the
Terminal pane, the parent process) can be produced by an agent. A secret the agent never sees is
the only thing it cannot produce. A passphrase needs no outside tool; signing with an SSH key was
rejected because an unlocked key in `ssh-agent` would sign for an agent.

**Where the secret lives.** The salted check value is in the user's own configuration folder
(`~/.config/nu-sdlc/`, readable by the owner only), not in the repository. The repository's
`nu-sdlc/config.json` holds only a fingerprint per enrolled name, so a change of who may authorize
shows up in a diff that a human reviews.

**Key derivation.** PBKDF2-HMAC-SHA256 from the standard library. `scrypt` is not available in the
Python that ships with macOS (LibreSSL), and nothing may be added as a dependency.

**What it does not do.** A process with the user's account can still edit the CLI code that the
human later runs, replace the stored check value, or forge an authorization event; the gate cannot
verify a keyed check value without the secret. These are found by `human audit` and by reviewing
diffs, not prevented. Push and merge with the user's git-host token are outside the CLI: only
branch protection on the host stops them.

**First enrollment** in a repository is trusted (there is nobody to ask). Any later enrollment
needs an authorization by an enrolled human.

## D-2 Interview answers as a basis

`nu-sdlc interview confirm` keeps working from the reply count. An answer is a basis for
`nu-sdlc decision decide` only when the confirmation carries a human authorization. Without one
the decision waits for a human. Reason: the reply count can be raised by an agent.

## D-3 A basis file must be in the base branch

`decision decide --basis <file>` accepts a file under `business-context/` or
`architecture-principles/` only when it is tracked, unchanged in the working tree and equal to the
version in the base branch. Reason: an agent could write the rule it then cites.

## D-4 Progress plugin: opt-in and pinned (the owner's default in the mission)

`nu-sdlc install` and `init` write nothing about the plugin. `nu-sdlc install --progress` adds the
marketplace pinned to the reviewed commit `c871c153ead54ad9547cc717d0f3e5a676c73986` with
auto-update off, and enables the plugin. The CLI never calls the plugin.

## D-5 Reviews are stamped by the CLI and go stale

A review is requested, then recorded; the CLI stamps the commit, the measured paths and the kind,
checks that the body holds findings and names what was checked, and derives the author's seat from
the ledger. A review is stale when the branch moved outside documentation paths after it. A
security review becomes a review file with a findings table whose severities and dispositions set
the verdict; an open critical or high finding blocks. Limit, stated plainly: the caller's identity
cannot be proven locally, so seat independence is "consistent with the ledger", not proven.

## D-6 The fit check follows the real diff

For a quick story the floor checks sensitive paths as well as not-quick paths, and a human's
acceptance covers only the paths it names.

## D-7 A release re-check reports and never rewrites a story

`gate --release` logs its result with the commit and leaves the story file alone. The per-story
gate and the commit check judge one story plus the checks that are truly repository-wide. A failed
re-check sends that story back through one route. Other stories go on; dependents wait.

## D-8 Changed paths are measured from git on every call

Committed changes since the merge base plus uncommitted and untracked files of the story's
worktree, renames with both names. Scheduling uses declared and measured paths together. A story
that cannot be measured runs alone. Done is refused while measured paths go beyond the declared
ones; the architect widens the declaration with a visible command. Nothing is stored.

## D-9 Done needs merge evidence; completion states

Done is refused until the story's verified commit is in the base branch (`integration: local`) or
`pr sync` saw the merge (`integration: pr`). `RELEASE_READY` holds only while the last
repository-wide release gate passed on the current base tip. `RELEASED` is printed only from a
human-authorized release record (`nu-sdlc release record --tag <v>`) for the base tip. A tag on the
remote was a second route in the first draft; the review showed an agent can point `origin` at a
local repository with a tag, so the route was removed (D-12).
`FAILED` means delivered work is broken on the base branch. An empty repository prints `NO_WORK`.

## D-10 Older eval cases (the owner's default in the mission)

All 21 older cases are run again at the final commit, with the 13 new ones and the adversarial
ones. A case is changed only where its expectation is out of date, and every change is listed in
`EVALUATION-RESULTS.md`.

## D-12 Decisions from the review of the release and paths batch

An independent review with probes found 13 problems in the first draft of D-7 to D-9, four of them
high. Each decision:

- **Work not on the story's branch.** A story whose branch holds no change of its own cannot be
  released or Done. A change committed straight to the base branch outside any story's branch
  stays unmeasured: git cannot tell it from a human's commit. `verify base` and the repository-wide
  release gate still run on it. This is a stated limit.
- **Fork point.** After a fast-forward, the recorded start is the point to measure from; a later
  merge on the base branch must not empty a merged story's measured paths.
- **Dirty tree.** The release gate refuses to run on uncommitted changes, as the floor does.
- **Catch-all declaration.** `nu-sdlc field ... Blast-Radius` refuses `*`, `.` and an entry with no
  literal first segment. Widening a declaration stays an agent's act; it is logged.
- **Evidence on another commit.** Evidence counts for the story's tip only when it ran on the tip,
  or on a commit that differs from it by release paths alone, in either direction.
- **Remote tag.** Removed as a route to `RELEASED` (see D-9).
- **Integration mode.** A story with a pull request on record is Done only through `pr sync`, and
  the guard refuses changes to git remotes: removing the remote turned `pr` into `local`.
- **Release paths.** Compared as repository-relative files, folders and globs
  (`*.md`, `docs/`, `CHANGELOG*`), not by any path segment: `src/docs/payment.py` is code.
- **No branch start.** In a git repository a story needs a recorded `branch start` to move to
  In Progress, Verified or Done; without one nothing about it can be measured.
- **Guard commit check.** A branch's owner is judged alone only while that story is In Progress or
  Verified; on any other branch the whole repository is judged.

A second review attacked those fixes and found two high and four medium gaps. Each decision:

- **Pull-request route.** `pr open` and `pr preview` need the read-only per-story release check to
  be clean; before, `pr sync` moved a story to Done without the path and evidence checks.
- **Integration mode follows the story.** `branch start` records the mode; a story started under
  `pr` is Done only through `pr sync` unless a human has set the mode since. The guard also refuses
  `git config` writes to a remote.
- **Scope of the per-story gate.** Another story's unfinished state does not fail a story; a Done
  story's violation fails everyone, because Done is a claim that work was delivered.
- **Base branch seatbelt.** The guard refuses an agent's merge into the base branch unless the
  merged branch is a story's recorded branch and its read-only release check is clean. Other ways
  to move the base branch are not covered; this is a seatbelt, stated as such.
- **Dirty tree.** `verify run` refuses uncommitted changes in a git repository, as the floor and
  the release gate do, so evidence always names a commit that holds the code that passed.
- **Test files.** Any test file is exempt from the declaration check; the test guard already
  answers a deleted test or a skip marker. Scheduling still sees the path.
- **Release paths, narrower.** `*` does not cross `/`: the default means top-level markdown files,
  `docs/` and top-level files named `CHANGELOG*`.
- **Human-only records.** `nu-sdlc log` refuses a note that the gate would read as a human's
  record, so an agent cannot make the gate fail for good with one log line.
- **Third review.** It re-ran every earlier attack and walked both integration modes, the retry
  path, a hard-gate story, the quick lane and a hotfix to Done. Two more fixes followed: the base
  branch seatbelt also reads a merge that is chained after a branch switch, a directory change or a
  local pull; and the integration mode is the one recorded at a story's first `branch start`, which
  a second start no longer rewrites.
- **Stated limits.** The "no change of its own" check does not prove a story's work is on its
  branch. A write to the base branch outside the pipeline (a direct commit, or a story's branch
  merged by hand before it was finished) is not measured.

## D-13 The developer and QA fix loop (the owner's decision, 2026-12-04)

The owner asked that QA raise a bug, the developer fix it, and the loop run until the feature is
complete. The loop exists (a Stage 11 failure routes back to the developer, then QA checks again)
with two gaps: a finding was not a tracked item, and the loop stopped after 2 fix rounds. Decided:

- The limit at Stage 11 is 3 fix rounds (the owner's answer; it was 2). After that the story is
  Blocked and a human decides; other stories go on. The reviewer still diagnoses before the last
  round. Stage 10's own limit stays 2.
- A QA finding becomes a row in the review's findings table with a severity and a disposition.
  A story cannot reach Verified while a finding is open, and the next review must answer every
  open finding of the failing one. The review file is the record; no new file type.

## D-14 Decisions from the review of the review validation batch

An independent reviewer walked the stage prompts end to end (a clean pass, the fix loop, the quick
lane, a hotfix, pull requests) and attacked the review rules. The walks pass with the prompts' own
commands. Each decision on what it found:

- **A fix after a rebase.** The prompts tell the developer to rebase, and a rule by ancestry ended
  every such story Blocked. A rule by commit time (the first fix) let the original commit pass,
  because a rebase or an amend gives every commit a new time. Final rule: the review request
  records the patch ids of the story's commits, and `fixed <commit>` must be a commit of the story
  that changes code and whose patch id is not among them.
- **A recorded review file is not edited.** Its hash is over the normalised text, so a formatter's
  newline is no change; the guard refuses an agent's edit of the file; a changed or missing file is
  repaired only by a human (`nu-sdlc review restamp <RV-id>`, with the passphrase). The first form
  of the check blocked a story for good after a stray newline.
- **Writes from inside the state folder.** The guard refuses a shell command that changes into the
  state folder and writes, and any write that names the ledger file; a full path was already
  refused, a relative one after `cd` was not.
- **Severity of a carried finding.** A finding carried from a failing review keeps the higher
  severity; a lower one is refused.
- **A review file changed after it was recorded.** The CLI logs the file's hash when it writes a
  review; a file that is missing or differs is invalid, and the gates say so. The guard cannot see
  every way to write a file, so the check is in the CLI.
- **What closes a finding.** `fixed <commit>` needs a commit that changes code. `accepted <DC-id>`
  needs a decision about that finding which a human resolved with an "accept". `mitigated <test>`
  needs a test file that exists.
- **Security review, stale.** It is stale when a sensitive path changed after its commit, not only
  when a new sensitive path appears. A repository that switched the security-review rule off is
  asked for nothing.
- **A story whose branch is gone** is judged on the commit its floor last passed on.
- **After the limit.** A Blocked story with an open decision stays Blocked until a human resolves
  the decision.
- **Stated limits.** Who asked for a review and who wrote a findings file are typed names; a fresh
  quick epic for the same request avoids the "fits after does not fit" rule.

## D-15 The eval budget for round 2 (the owner's answer, 2026-12-06)

The owner approved one live run of 38 cases at the final commit: the 34 cases of the mission and
the 4 new adversarial cases, with caps of 188 USD in total (each case stops at its own cap), and a
rerun of a failing case only after a fix, within its own cap. The 3 untracked cases of another
session are not part of the run.

## D-11 Not done, on purpose

- No change that would let the tool's own repository protect its code from an agent working on
  that code: here the CLI source is the product being edited.
- No hash chain over the ledger: the authorization check values already cover the ledger prefix,
  and a chain without an outside anchor adds little.
- No rewrite of agent commands by the hook to inject the caller's identity: intrusive, and still
  avoidable through a script.
