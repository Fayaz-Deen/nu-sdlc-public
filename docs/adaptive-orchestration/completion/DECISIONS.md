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
human-authorized release record or a tag on the remote; in local mode without either, never.
`FAILED` means delivered work is broken on the base branch. An empty repository prints `NO_WORK`.

## D-10 Older eval cases (the owner's default in the mission)

All 21 older cases are run again at the final commit, with the 13 new ones and the adversarial
ones. A case is changed only where its expectation is out of date, and every change is listed in
`EVALUATION-RESULTS.md`.

## D-11 Not done, on purpose

- No change that would let the tool's own repository protect its code from an agent working on
  that code: here the CLI source is the product being edited.
- No hash chain over the ledger: the authorization check values already cover the ledger prefix,
  and a chain without an outside anchor adds little.
- No rewrite of agent commands by the hook to inject the caller's identity: intrusive, and still
  avoidable through a script.
