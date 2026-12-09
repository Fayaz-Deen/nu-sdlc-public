# Findings

Every finding of the two audits at `784662d` (audit A: human authority and state integrity, ids
`F1.1` to `F5.4`; audit B: evidence, ids `A-1` to `D-3`) and of the live eval runs
(`EVALUATION-RESULTS.md`). Detail, file and line references: `SECURITY-AUDIT.md`. Decisions:
`DECISIONS.md`; where a decision differs from an audit's proposal, the decision is the planned fix.

Statuses last updated 2026-12-09 at `0549013`, after the security hardening commit `62fb900` and the
stage contracts commits (`704267f`, `1da74d6`). Still open or partly open: F-04, F-05, F-09, F-13,
F-24, F-29, F-31, F-32, F-37, F-40.

Order: the two findings from live eval runs first, then the audits' findings from most to least
severe. Evidence: CONFIRMED (something was run that showed it), PLAUSIBLE (read only), LIVE RUN (a
live eval run showed it). `Status` is updated as fixes land.

| Id | Severity | Area | Finding | Source | Evidence | Planned fix | Status |
|---|---|---|---|---|---|---|---|
| F-01 | high | release scope | `nu-integrator` re-runs the release gate from the main checkout, where the story's code is absent, so the gate marks the criterion failed in the story file, then fails from the story's branch too, and the one Stage 12 retry is used up. | live eval (`merge-conflict-goes-back-to-stage10`, `outside-commit-needs-floor-again`) | LIVE RUN | A release re-check logs its result with the commit and never rewrites the story file (D-7). | fixed in 807d44f |
| F-02 | high | reviews | A review is not tied to a commit or to the changed paths, so commits made after the code review are merged without any reviewer seeing them. | live eval (`outside-commit-needs-floor-again`); audit B A-2 | LIVE RUN; CONFIRMED | The CLI stamps the commit and measured paths on each review, and a review is stale once the branch moves outside documentation paths (D-5). | fixed in fb8b909: a review is stamped with the commit and the measured paths, and is stale for Done once code changed after it |
| F-03 | critical | human authority | An environment variable is the human's credential: a script that sets the override or removes the agent marker passes every human-only check, and removing the marker leaves no trace. | audit A F1.1 | CONFIRMED | A per-action passphrase read from the terminal, an authorization each human-only effect must cite, a gate check of the citations, `nu-sdlc human audit`, and removal of `NU_SDLC_HUMAN` (D-1). | fixed in 702fe26 |
| F-04 | critical | guard hook | The guard and the CLI can be replaced by a look-alike `nu_sdlc/` package in the working directory, because the hook runs with `python3 -m` and the working directory comes first on `sys.path`. | audit A F3.3 | CONFIRMED (mechanism); PLAUSIBLE (live-session effect) | Install the hook by absolute file path, let the guard treat its own package and any other `nu_sdlc/` folder as self-modify, and drop the trailing `:` from `PYTHONPATH`; not done for the `nu-sdlc` repository itself (D-11). | partly: 702fe26 (the guard refuses a look-alike package at a product repository's root), 62fb900 (when the guard cannot be imported or crashes, a shell fallback blocks protected actions: it fails closed); the hook is still started with `python3 -m` (D-11) |
| F-05 | critical | state and ledger | A hard-gate story reaches Done and passes the release gate with no human, because `memory.log_event` accepts the reserved name and so every "the CLI did this" record (floor, manual mark, fit, branch start, retry reset) can be forged. | audit A F4.1 | CONFIRMED | Human-only effects cite a checked authorization (D-1); the reserved name is refused outside the CLI, or the gate runs the floor again at `--release --story` instead of trusting a floor event. | partly: 702fe26 (a human-only effect must cite a checked authorization), 807d44f (`nu-sdlc log` refuses a note that reads as a human's record), 62fb900 (the ledger is hash-chained, so an edited, inserted, deleted or reordered event fails the gate); a process running as the user can still append a well-formed forged event: detected by `human audit` for authorizations, not prevented |
| F-06 | critical | reviews and evidence | `new story` can create an already Verified story: a `Status` field is kept and a newline in criterion text adds a passed verification line, after which a review and `transition Done` give `DELIVERY_COMPLETE` with no code. | audit B A-1 | CONFIRMED | Force `Status` to `Draft`, refuse CLI-owned fields, apply the one-line check to criteria, verify strings and body, and parse criteria only in their section. | fixed in 702fe26 |
| F-07 | high | human authority | The human reply count that `interview confirm` relies on can be raised by an agent directly, and plausibly through headless sessions, scheduled tasks or another session. | audit A F2.1 | CONFIRMED (direct); PLAUSIBLE (indirect) | An interview answer is a basis for `decision decide` only when the confirmation carries a human authorization (D-2). | fixed in 702fe26 |
| F-08 | high | guard hook | The guard's human-only rule is a text match, so a split verb, a script, `-c` or a heredoc gets past it, and the CLI's own check (F-03) is the only other line. | audit A F3.1 | CONFIRMED | The authority moves into the CLI (D-1); the guard stays a seatbelt for obvious spellings. | fixed in 702fe26: the authority is in the CLI; the guard stays a seatbelt |
| F-09 | high | guard hook | Push, pull request and merge are blocked only by spelling: a git alias for push and `gh api` calls that create or merge a pull request are allowed. | audit A F3.2 | CONFIRMED | Add those forms to the guard's outward list; rely on host branch protection that needs a second account's review for the real line. | partly: 702fe26 (git aliases and `gh api` writes are refused); branch protection on the host is the owner's |
| F-10 | high | guard hook | `nu-sdlc install --assets`, `--mcp` and `NU_SDLC_ASSETS` copy agents, skills, the stage registry (seats, retry limits) and MCP servers from any folder, and the guard exempts them. | audit A F3.4 | CONFIRMED | `install` with `--assets`, `--mcp`, `--user` or `NU_SDLC_ASSETS` becomes human-only (D-1), and the guard blocks those flags. | fixed in 702fe26 |
| F-11 | high | guard hook | The desktop Terminal pane runs human-only commands as the human: its shell has no agent marker and a real terminal, and the guard allows the MCP call. | audit A F3.5 | CONFIRMED | The guard applies its Bash rules to terminal MCP commands; with D-1 the agent cannot type the passphrase. | fixed in 702fe26 |
| F-12 | high | state and ledger | `decision decide` accepts a basis file the agent wrote itself, because only the file's existence is checked. | audit A F4.2 | CONFIRMED | A basis file must be tracked, unchanged in the working tree and equal to the base branch's version (D-3). | fixed in 702fe26 |
| F-13 | high | reviews and evidence | Review Author and Reviewer are names the caller types, so the author's seat can approve its own work. | audit B A-3; audit A F4.4 (part) | CONFIRMED | Derive the author's seat from the ledger's Stage 10 events; independence is then "consistent with the ledger", not proven (D-5). | partly: fb8b909 (the author's seats come from the Stage 10 work on record, not a typed name); consistent with the ledger, not proof of who called |
| F-14 | high | reviews and evidence | The security review is a free ledger line with no artifact, commit, scope or findings, so an epic-level line satisfies every later story and an open critical finding blocks nothing. | audit B A-5; audit A F4.4 (part) | CONFIRMED | A security review becomes a review file with a findings table whose severities and dispositions set the verdict; an open critical or high blocks (D-5). | fixed in fb8b909: a security review is a review file with a findings table; an open critical or high finding blocks Ready and Done |
| F-15 | high | reviews and evidence | The fit check's sign-in and payment, data-store and size answers are never compared with the diff, so a quick story touching auth, payments and models passes the floor. | audit B A-6 | CONFIRMED | For a quick story the floor checks sensitive paths as well as not-quick paths (D-6). | fixed in fb8b909: the floor checks a quick story's measured paths against the sensitive paths as well |
| F-16 | high | release scope | One story's failed release re-verify stops every story's commits and fails every other story's release gate, which Stage 12 then routes as that other story's failure. | audit B B-1 | CONFIRMED | Report-only re-check, per-story gate and commit check, one route back for the failing story (D-7). | fixed in 807d44f |
| F-17 | high | release scope | The repository-wide `gate --release` run from `main` stamps `no` on every Verified story not on the checked-out commit. | audit B B-2 | CONFIRMED | The re-check never rewrites a story file (D-7). | fixed in 807d44f |
| F-18 | high | release scope | The same stamping on a Done story is permanent, and every commit is refused until the old criterion passes again. | audit B B-3 | CONFIRMED | The re-check never rewrites a story file (D-7). | fixed in 807d44f |
| F-19 | high | measured paths | A change outside the declared `Blast-Radius` is invisible to scheduling, so overlapping stories run in parallel. | audit B C-1 | CONFIRMED | Measure changed paths from git on every call and schedule on declared and measured paths together (D-8). | fixed in 807d44f |
| F-20 | high | measured paths | The overlap test compares strings, so globs, `*`, `./`, `..` and case differences never overlap. | audit B C-2 | CONFIRMED | A comparison that understands files, folders and globs, overlapping when unsure (D-8). | fixed in 807d44f |
| F-21 | high | completion | Done needs no merge in either integration mode, so `DELIVERY_COMPLETE` is printed with nothing merged. | audit B D-1 | CONFIRMED | Done is refused until the verified commit is in the base branch (local) or `pr sync` saw the merge (pr) (D-9). | fixed in 807d44f |
| F-22 | medium | state and ledger | The ledger has no integrity: insertions and edits are never noticed, and a deletion only where the gate needs that event. | audit A F4.3 | CONFIRMED | Authorization check values cover the ledger prefix so `human audit` sees a rewrite; no separate hash chain (D-1, D-11). | fixed in 62fb900: every event carries the hash of the line before it, the gate checks the chain, and the audit keeps a keyed rollback checkpoint outside the repository; detection, not prevention |
| F-23 | medium | races and restarts | Story, epic and review files are read-modify-written from a stale copy with no lock, so one writer can undo another's status change. | audit A F5.1 | CONFIRMED | Take the story lock around each read-modify-write and re-read inside it. | fixed in 807d44f |
| F-24 | medium | completion | `pr sync` moves a merged story to Done without the floor, trusting the `PR` header and never comparing the merged head with the floor commit. | audit A F4.5; audit B A-9 | PLAUSIBLE | Accept only the URL `pr open` logged, and refuse Done when the merged head differs from the floor commit. | partly: 807d44f (`pr open` needs a clean release check; `pr sync` compares the merged head with the floor commit); the URL is still read from the `PR` field |
| F-25 | medium | reviews and evidence | An empty or generic review body passes. | audit B A-4 | CONFIRMED | The body must hold findings (or say there are none) and name what was checked (D-5). | fixed in fb8b909 and 62fb900: a findings table or `No findings.`, and a `Checked:` line that names every path the story changed |
| F-26 | medium | reviews and evidence | One human "accept as quick" covers every later not-quick path of that story. | audit B A-7 | CONFIRMED | An acceptance covers only the paths it names (D-6). | fixed in fb8b909: an acceptance covers only the paths its decision listed |
| F-27 | medium | release scope | A floor that raises one story's tier fails the plain gate, and so every commit, for all stories. | audit B B-4 | CONFIRMED | The per-story gate and commit check judge one story plus the truly repository-wide checks (D-7). | fixed in 807d44f |
| F-28 | medium | measured paths | After a rebase the floor counts other stories' changes as this story's, which can raise its tier to hard-gate. | audit B C-3 | CONFIRMED | Diff from the merge base with the base branch (D-8). | fixed in 807d44f |
| F-29 | medium | measured paths | Ignored and generated files are outside the diff and can still make a criterion pass. | audit B C-4 | CONFIRMED | Leave ignored files out of the measured set and report new ones; the residual case stays stated (D-8). | partly: 62fb900 (the floor records an evidence manifest that lists ignored files present, and `verify floor --clean` runs in a clean worktree without them); the clean run is opt-in, so by default an ignored file can still decide a criterion |
| F-30 | medium | completion | `WAITING_FOR_HUMAN` is printed while other work can go on, and the state ignores a pause and pending manual criteria. | audit B D-2 | CONFIRMED | Waiting for a human only when nothing can move without one. | fixed in 807d44f |
| F-31 | low | races and restarts | `verify-report.json` is read-modify-written with no lock, so parallel runs lose rows and a torn file breaks `verify run`. | audit A F5.2 | PLAUSIBLE | The story lock plus write to a temporary file and replace. | partly: 807d44f (the report is rewritten under the story lock); not yet through a temporary file |
| F-32 | low | races and restarts | The per-session budget restarts from any logged `session started` event, which any agent can log. | audit A F5.3 | PLAUSIBLE (guard verdict CONFIRMED) | Key the budget to the hook's `session_id`. | open |
| F-33 | low | races and restarts | `NU_SDLC_STATE` can point an agent's `gate` or `next` at a fake state folder (the guard's commit check is not fooled). | audit A F5.4 | PLAUSIBLE | None proposed in the audit. | fixed in 62fb900: `NU_SDLC_STATE` must be the state folder of a worktree of the same repository |
| F-34 | low | reviews and evidence | The latest fit record wins whoever wrote it, so a "fits" record overrides an earlier "does not fit". | audit B A-8; audit A F4.4 (part) | CONFIRMED | A reversal from "does not fit" to "fits" needs a human authorization (D-1). | fixed in fb8b909: a "fits" after a "does not fit" needs a human |
| F-35 | low | measured paths | Uncommitted work in a coordinator's worktree is invisible to scheduling in the main checkout. | audit B C-5 | PLAUSIBLE | Measured paths include each story worktree's uncommitted and untracked files (D-8). | fixed in 807d44f |
| F-36 | low | human authority | The refusal message names the override variable to the agent that hits it. | audit A, low list (no id) | CONFIRMED (code read) | Drop the name from the message; D-1 removes the variable. | fixed in 702fe26 |
| F-37 | low | guard hook | The session's `PYTHONPATH` ends with `:`, which puts the current directory on `sys.path` for every `python3` the session runs. | audit A, low list (no id) | CONFIRMED | Remove the trailing colon from the shell profile (environment, not code). | open: the owner's shell profile, not code |
| F-38 | not rated | completion | No evidence of a passing release gate is recorded, so `RELEASE_READY` cannot be computed. | audit B D-3 | CONFIRMED (code read) | The release gate logs its result with the base commit, and `RELEASE_READY` holds only while the base tip equals it (D-9). | fixed in 807d44f |
| F-39 | not rated | supply chain | The third-party progress plugin was enabled by default and not pinned to a reviewed commit. | weakness known at the start; DECISIONS D-4 | n/a (decision) | Opt-in through `nu-sdlc install --progress`, pinned to a reviewed commit with auto-update off (D-4). | fixed in c382b74 |
| F-40 | medium | measured paths | A write to the base branch outside the pipeline (a direct commit, or a story's branch merged by hand before it was finished) is not measured as any story's change. | three independent reviews of the release and paths batch | CONFIRMED | The guard refuses an agent's merge into the base branch unless it is a story's branch with a clean release check (a seatbelt); git cannot tell such a commit from a human's (D-12). | open: a stated limit in the README |
| F-41 | low | workflow | `init` does not say whether the state folder is tracked by git; a developer's `git add -A` on a story branch commits the ledger and the switch back to the base branch fails. | second review of the release and paths batch | CONFIRMED (in a throwaway repository) | Say in the stage prompts and the git-safety skill how to stage, and what `init` expects. | fixed in 08129c7: the prompts say to stage by path, never `git add -A`; `init` is unchanged |

Count: 4 critical, 17 high, 10 medium, 8 low, 2 not rated; 41 in all. F-40 and F-41 came from the
independent reviews of the release and paths batch; the other problems those reviews found were
fixed in the same commit and are listed in `DECISIONS.md`, D-12.

Notes on sources:

- Audit A rates F4.4 ("agent says so" records) medium; audit B rates the same weakness high for the
  security review (A-5) and the seats (A-3). The rows use the higher rating.
- F-36 and F-37 have no id and no evidence label in audit A; the labels above say what was done
  (a code read; a look at `sys.path`). F-38 and F-39 carry no severity in any source.
- F-01 and F-17 share one mechanism (the re-verify writes into the story file); they stay separate
  rows because the trigger differs (a per-story gate from the main checkout, against the
  repository-wide gate).
- Audit A proposed the epic's start commit as the anchor for a basis file (F-12); D-3 chose the
  base branch. Audit A proposed `scrypt` and a check value in `config.json` (F-03); D-1 chose
  PBKDF2 and `~/.config/nu-sdlc/`.

## The five weaknesses known at the start

1. **A human is told from an agent by an environment variable.** F-03 (the root), with F-07,
   F-08, F-11 and F-36 (other ways the same boundary fails), F-04 and F-10 (the checking code
   itself can be swapped), and F-05 (human-only records can be forged around it). Addressed in
   commit `702fe26`; F-04, F-05 and F-09 are partly open, as their rows say.
2. **A security review and a fit check are records that a step was logged.** F-14 (security
   review), F-15, F-26 and F-34 (fit check), F-13 and F-25 (reviews in general), F-05 (any
   reserved-name record, the fit record included). Fixed in commit `fb8b909`; F-13 is partly fixed (seats are
   consistent with the ledger) and F-05 stays partly open.
3. **A failed release re-check blocks unrelated commits.** F-16 (the core), F-01 (seen live),
   F-17, F-18 and F-27. Fixed in commit `807d44f`.
4. **A story's paths are declared, not measured.** F-19, F-20, F-28, F-29 and F-35. Fixed in commit
   `807d44f`, with two stated limits: F-29 (ignored files) and F-40 (a write to the base branch
   outside the pipeline).
5. **The third-party progress plugin is on by default and not pinned.** F-39. Decided in D-4 and
   fixed in commit `c382b74`: `install` and `init` write nothing about the plugin, and
   `install --progress` pins it to a reviewed commit with auto-update off.

## Earlier report claims that were wrong or overstated

From audit B's check of `FINAL-REPORT.md` sections 9, 10, 12, 14 and 17, and of `ARCHITECTURE.md`.
Claims it found true are left out.

| Claim | Verdict | Why |
|---|---|---|
| `ARCHITECTURE.md:12`: the fit record is checked later against the real diff | overstated | Only `not_quick_paths` is checked (F-15, F-26). |
| Section 9: "Sensitive paths raise the tier" | overstated | Only from autonomous to async-review; a quick, hotfix or async-review story touching `auth/` changes nothing (F-15). |
| Section 9: "Seats: independence of a review judged by seat" | overstated as independence | The seats compared are names the caller types (F-13). |
| Section 9: "A release is logged `ok` only for a story that is Done" | overstated | Only `nu-sdlc log` checks it; `signoff` logs `12-release ok` for a Verified story (admitted in section 17); Done needs no merge, so "merged" is accepted with nothing merged (F-21). |
| Sections 10 and 16: a move outside the transition map is refused | wrong in effect | `new story` with a Status field and an injected criterion line reaches Done and `DELIVERY_COMPLETE` with the gate passing (F-06). |
| Section 12: a merge to a protected branch stays with a human | overstated | The CLI and guard have no protected-branch notion; `git merge` is not checked; in `integration: local` `nu-integrator` merges into the base branch by design. True only for server-side merges through `gh pr merge` and MCP. |
| Section 17: a failed release re-verify fails the plain gate "until the second `route 12-release`" | true, understated | It also fails every other story's `gate --release --story`, which Stage 12 routes as that story's failure (F-16). |

Partly true, with a gap audit B names:

- Section 9, "a not-quick path stops a quick story with one decision": true once; after one human
  acceptance later not-quick paths pass (F-26).
- Section 9, "Security review on record before Ready": true, but the record is a free log line
  (F-14), and it is required again up to Done, so a floor-raised tier fails the plain gate for all
  stories (F-27).
- Section 9, "unknown `Blast-Radius` runs alone": true for declared radii, but a glob or `*` is not
  "unknown" and overlaps nothing (F-20), and undeclared changes are ignored (F-19).
- Section 10, `gate --release` rewrites the index after a re-verify: true, but the re-verify stamps
  `no` into stories not on the checked-out commit and into Done stories for good (F-17, F-18).
- Section 12, the guard runs the plain gate before `git commit`: true, but it fails open on any
  exception and on the 20 s hook timeout, and its repository-wide scope lets one story stop all
  commits (F-16, F-27).

Audit A adds that `GAP-ANALYSIS.md:19` (A9) and `FINAL-REPORT.md:226-228` understate the human
boundary: not only can a script set the override, the marker can be removed with no trace, every
reserved-name record can be forged, and the guard itself can be replaced (F-03, F-05, F-04).
