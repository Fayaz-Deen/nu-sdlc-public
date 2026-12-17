# Supervised operating mode

How to install and run nu-sdlc so that a human keeps real control of authorization and releases. This
is the only supported mode today. Read the README's "Trust boundary" first: the agent runs as your
operating-system user, so nothing local stops a script it runs from writing the state files. This mode
makes the human steps real and the records honest; it does not make the tool resistant to a malicious
agent.

## 1. What you rely on, and what you do not

| You rely on | You do not rely on |
|---|---|
| Your passphrase: every human-only command asks for it at a terminal | `status` or `gate` alone to tell real state from forged records |
| `release record` running the release gate again and binding the release to the exact state you authorized | the guard hook stopping a script (it reads commands, not scripts) |
| `nu-sdlc human audit` checking every authorization with your passphrase | a typed reviewer name proving an independent review |
| Pull requests and CI on the git host, where protected branches exist | local branch rules to protect a shared branch |

Unattended runs (no human reviewing and recording releases) are not supported under this model.

## 2. Install, human first

1. Put a Python 3.10 or newer first on PATH; the hooks run `python3` from PATH (INSTALL.md).
2. Install the command: `~/nu-sdlc/scripts/install-global.sh`.
3. In the product repository: `nu-sdlc init --product <name>`.
4. **Before any agent session in that repository**, in your own terminal:
   `nu-sdlc human enroll --name <you>`, then `nu-sdlc human audit`. An agent that runs before you
   enroll can enroll itself with a passphrase of its own; nothing in the tool can tell afterwards.
   Until a human is enrolled, `nu-sdlc next` hands out no work (exit 3, `human_before_work`, written
   by `init`), so an orchestrator following the workflow stops instead of starting agents. That is a
   speed bump for an agent that follows the workflow, not a boundary.
5. `nu-sdlc doctor` must print `READY for supervised operation`. It checks the hooks' python, the
   guard hook, the human store, the enrollment and a passphrase check. READY cannot show that a person,
   not an agent, enrolled a name: `doctor` lists each enrollment with its time and who authorized it,
   and notes agent activity before the first one. It is no boundary: a same-user process can still
   change what it reads, and the installed CLI itself.
6. Confirm the enrolled name is yours: `nu-sdlc doctor` lists it; the fingerprint is in
   `nu-sdlc/config.json` and in the `enroll` event of the ledger. A name you do not recognise means
   someone or something enrolled before you: stop and investigate.

A local enrollment is a passphrase check value on this machine. It is not an identity: it proves
that whoever typed the passphrase knew it, nothing about who that was.

## 3. Daily supervised work

- Start agents only after `nu-sdlc doctor` is READY.
- Read the `trust:` lines of `nu-sdlc status`: they say what the state rests on.
- Answer deferred decisions yourself with `nu-sdlc decision resolve`, including the decision that a
  changed Verify line opens (README "Verify lines").
- Merge through pull requests on the git host when the repository has protected branches; otherwise
  review the diff before every merge to the base branch.
- If you run `scripts/run.sh`, set `NU_SDLC_NOTIFY` in the shell you start it from, so you hear when it
  stops, sleeps at a usage limit, waits for you or gives up (README "Unattended supervisor"). Set it
  there, not in a file in the repository: the environment of a running supervisor is out of an
  agent's reach, a repository file is not. The notifier gets the event and message as arguments,
  never through a shell, and a broken or hanging notifier never stops the run; check the supervisor
  log if a notification you expected did not come.

## 4. Releasing

1. On the base branch at its tip, clean tree: `nu-sdlc human audit`. It must pass.
2. `nu-sdlc release record --tag <v>`. It runs the release gate again; it shows what you authorize;
   after your passphrase it compares the base tip, the checkout's commit, every epic, story and review
   file, `config.json`, the decisions, the stage registry and the ledger with what it showed you, and
   records nothing if any of them changed.
3. `nu-sdlc status` prints `RELEASED` with no caution line about the release record.
4. Tag and deploy with your own credentials. A tag is not a release record and the reverse.

## 5. Audit and recovery

- Run `nu-sdlc human audit` before every release and whenever `status` shows a caution line. A
  failure names the authorization the passphrase did not make: treat the repository's delivery state
  as untrusted, find who wrote it (`git log`, the ledger), and restore from a known-good commit.
- A forgotten passphrase, or a lost human store: a new enrollment needs an enrolled human's passphrase.
  Keep a private copy of the store. With no copy and nobody left to authorize, the ledger cannot take a
  human again: start a new state folder, as "The human store" in `docs/platform/BACKUP-AND-RECOVERY.md`
  says, and note it in the project's log; everything authorized before is no longer checkable.
- A passphrase that may be known to someone else: enroll a new name with `--by <old name>`, release
  only with the new one, and audit.
- A rolled-back release: `nu-sdlc release rollback --tag <v>`.

## 6. Moving to a stronger boundary later

The design keeps every state change in the CLI and every human act behind the passphrase, so a later
deployment can move the CLI, the state folder and the human store to an operating-system user the
agent is not, with the agent calling the CLI through one narrow rule. That is Option B in
`docs/adaptive-orchestration/security-hardening/03-TRUST-BOUNDARY-DECISION.md`; nothing in this mode
needs to change for it except running untrusted commands (Verify lines, tests) as the agent's user.
