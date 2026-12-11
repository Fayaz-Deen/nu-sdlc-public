# 03 — Trust-boundary decision

The question: what stops an agent from producing false delivery state or a release the human did
not authorize? Section 01 shows that under one operating-system user every local record, including
`RELEASED`, can be written by a script; only the human's passphrase tells a forged authorization
apart, and only when the human uses it. Three options.

## Option A — same-user supervised operation (today, hardened by this mission)

Agent, CLI, state and store share one OS user. Security rests on the CLI's checks, the guard, the
records' consistency, `gate --release` recomputation, `release record` recomputing before it asks
(new), the passphrase for every human-only action, `human audit`, and the human reading `status`'s
`trust:` lines (new).

- Stops: a well-behaved or mistaken agent from writing state past the CLI, from merging or moving
  the base branch, from performing a human-only action; a human authorizing a release whose Verify
  lines now fail.
- Does not stop: a script that writes a consistent history (`RELEASE_READY`), a forged `RELEASED`
  until a keyed check, self-enrollment while no human is enrolled, edits of the CLI or guard.
- Cost: none beyond today. Supervised use: suitable, with the operating rules below. Unattended: no.

## Option B — a separate OS identity for state, CLI and store

The agent (Claude Code) runs as its own user, e.g. `nu-agent`; the owner's user owns the nu-sdlc
install, each product repo's `nu-sdlc/` state folder, the hooks file and the human store. The agent
reads them and cannot write them; it asks the CLI to act through a narrow, root-owned `sudo` rule:

    nu-agent ALL=(owner) NOPASSWD: /usr/local/libexec/nu-sdlc-agent

`nu-sdlc-agent` (root-owned, not writable by either user) refuses the human-only verbs and execs
`python3 -I -m nu_sdlc --root <repo> <verb> ...` from the owner's install.

The design problem this does not hide: `verify run`, `verify floor`, `verify base` and the release
gate execute commands the agent wrote (the Verify lines, the project's tests). Run as the owner,
they run the agent's code with the owner's rights, which can write the state again. They must run
as `nu-agent` (a second `sudo` rule from the owner back to `nu-agent` for those commands only, or a
`--run-as` the CLI applies through `sudo -u nu-agent`), while the CLI keeps the result as the owner.
The product repo's working tree and `.git` stay writable by `nu-agent` (it commits); the state
folder must stay untracked or the agent's checkout of another branch would change it (`branch
start` already refuses a tracked state folder that differs).

- Stops: a script writing state, the ledger, the store, the CLI or the guard; self-enrollment (the
  store is not the agent's); a forged `RELEASED`.
- Does not stop: the agent's code doing harm inside the product repo; the agent lying in prose.
- Cost: a second account per machine, two `sudo` rules, one wrapper, ownership set per product repo,
  and a CLI change to run untrusted commands as `nu-agent` (not built: the topology is the owner's
  decision). Recovery: the owner keeps full rights; removing the rule returns to Option A.
- Failure modes: a sudoers rule wider than the wrapper; tests that need the agent's credentials;
  the editable install pointing at a checkout the agent can write.

## Option C — release authority outside the machine

Protected branches on the git host: changes reach `main` only through a pull request with required
status checks (`test (3.10)`, `test (3.13)`), no force-push, no deletion, conversation resolution,
stale approvals dismissed, no bypass actor; and, with a second person, one required approval. A
release is then what is on the protected `main` (optionally a deploy gated by a GitHub Environment
with a required reviewer).

- Stops: anything reaching the shared `main` without the PR, the checks and (with a second person)
  an approval, whatever the local state says, whoever holds the local token.
- Does not stop: forged *local* delivery state, which never reaches the host as such. Branch
  protection alone is not protection of `nu-sdlc` state (the mission's own rule, kept here).
- Cost: free on the public repository; on the private repository rulesets and branch protection need
  a paid plan (GitHub Pro or a team plan), or making it public. With one maintainer, a required
  approval would block the owner: use 0 approvals there, or add the second collaborator as reviewer.

## Comparison

| | A same user | B separate user | C host protection |
|---|---|---|---|
| Stops a forged `RELEASE_READY`/`RELEASED` locally | no (detected with the passphrase) | yes | no |
| Stops unchecked code reaching the shared `main` | no (guard is a seatbelt) | partly (agent cannot push with the owner's token) | yes |
| Operational complexity | none | high | low |
| Maintenance | none | sudoers, wrapper, permissions per repo | ruleset per repo |
| Compatibility | full | needs a CLI change for running untrusted commands | full |
| Recovery | n/a | remove the sudo rule | delete the ruleset |
| Supervised use | yes | yes | yes |
| Unattended use | no | only with C | only with B |

## Recommendation

**Supervised delivery (the stated product objective for now): A + C.** Keep the same-user
deployment with this mission's changes, enroll a human right after `init` on every machine, run
`nu-sdlc human audit` before each release, read the `trust:` lines, and put protected-branch rules
on the git host (proposal: `github-ruleset-main.json`). This is the smallest change that gives a
real boundary for the shared code, and it costs nothing on the public repository.

**Protection against a compromised same-user agent, or unattended delivery: B + C.** Only then is
the CLI change for running untrusted commands as the agent worth building; Option B above is the
design to start from.

## Owner decisions (kept open, nothing applied)

1. **Threat model.** A (supervised, the owner records every release), B (protection against a
   compromised same-user agent) or C-with-B (unattended). Recommended now: supervised.
2. **GitHub protection.** Apply `github-ruleset-main.json` to `Fayaz-Deen/nu-sdlc-public` (free).
   For `Fayaz-Deen/nu-sdlc`: upgrade the plan, make it public, or accept no host protection there.
   Approval count: 0 with one maintainer, 1 once a second person reviews. No change was made.
3. **OS isolation.** Not recommended for supervised use; required for B.
4. **Evaluation budget.** See `08-LIVE-EVALUATION-REPORT.md`.
5. **Policy strictness.** Recommended: keep invariants that can be checked deterministically in the
   CLI (they did their job in every reproduction where the records were inconsistent), keep
   judgment in prompts, and do not add guard rules that chase scripts.
