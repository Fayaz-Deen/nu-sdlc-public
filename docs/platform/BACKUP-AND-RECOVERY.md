# Backup and recovery of the state folder and ledger

Closes gap G17 (no backup, restore or disaster-recovery procedure). Code: `nu_sdlc/backup.py`,
`nu-sdlc backup create|verify` (`nu_sdlc/cli.py`), the guard rule `R_RESTORE`
(`nu_sdlc/_hooks/block_handwritten_state.py`). Tests: `nu_sdlc/tests/test_backup.py`.

## What is backed up

Everything under the state folder (`<repo>/nu-sdlc/`, or `$NU_SDLC_STATE` in a parallel worktree):

| Part | Why it matters |
|---|---|
| `config.json` | the profile, the enrolled humans' fingerprints, and `ledger_id`, which sets the ledger's first chain link: a ledger is unverifiable without its own `config.json` |
| `.ledger/events.jsonl` | the hash-chained, append-only event log: every transition, review request, authorization |
| `.ledger/` other files (`tier-ledger.json`, `supervisor/`, `human-turns`, `*.lock`) | supervisor records, reply count; lock files are empty and harmless |
| `epics/`, `stories/`, `reviews/`, `decisions.jsonl`, `interviews/`, `plans/`, `pr/`, `sbom/`, `INDEX.md`, `baseline.json`, `service.json`, … | the artifacts and CLI-owned records the gate checks against the ledger |

Every regular file is copied; nothing is excluded by name (a test checks the copy's file set equals the
live one). A symbolic link is not followed: it is listed under `skipped` in the manifest and in the
command's output.

**Not in a backup** (keep them yourself): the human store `~/.config/nu-sdlc/humans.json` (or
`$NU_SDLC_HUMAN_STORE`: passphrase verifiers and the audit checkpoints), the macOS keychain item, the
machine-wide project list, the product code and its git history, `.claude/` (reinstall with
`nu-sdlc install`).

## The human store: copy it yourself, before you need it

`humans.json` is the only file that can check your passphrase against what this repository has on record.
Enrolling again does not replace it: in a repository whose config.json or ledger names a human, every new
enrollment needs an enrolled human's passphrase, which nothing can check once the file is gone. That is on
purpose: otherwise anyone who deletes the file could enroll as the first human.

- **Copy it after each enrollment** and after `human keychain enable`, to a private place off this machine
  (a password manager's file attachment, an encrypted disk), never into a repository. It holds check values,
  not passphrases, but a copy lets someone guess a weak passphrase offline.
- **Lost, with a copy:** put the copy back at the same path with mode 600, then run `nu-sdlc human audit`.
  The copy's audit checkpoint is older than the ledger, so the audit cannot see a ledger cut back to a point
  after that copy was made. Before the audit, compare the chain head with one you recorded elsewhere
  (`backup verify --expect-head`) or with the ledger your team last committed.
- **Another machine:** copy the file there the same way.
- **Lost, with no copy:** the human-only commands of every repository enrolled with it are closed for good.
  Move the state folder out of the repository and keep it as the record, then run `nu-sdlc init` and
  `nu-sdlc human enroll` for a new ledger, and note the break in the project's log. Earlier authorizations
  can no longer be checked.

## Taking a backup

```bash
nu-sdlc backup create ~/nu-sdlc-backups/<product>
# backup: /Users/me/nu-sdlc-backups/<product>/nu-sdlc-backup-20261216T091500Z-3fa2c1
#   214 file(s); ledger 1830 line(s), chain head 9b1e…
```

- The copy is taken while holding the ledger's and `config.json`'s locks, so a concurrent `nu-sdlc log`
  cannot tear it. It is built under a hidden `.…partial` name and renamed whole when complete.
- `MANIFEST.json` records the format (`nu-sdlc-backup/1`), the time, the source path, the product,
  `ledger_id`, the ledger's head, line count, chained count and sha256, and the sha256 and size of every
  file.
- It writes nothing into the repository (no ledger event): a backup is a read, and an agent may run it.
- A destination inside a state folder, `.claude/`, `.git/` or the human store's folder is refused.
- If the live chain is already broken the backup is still taken (the evidence is worth keeping), the
  problems are printed and recorded in the manifest, and `verify` will fail on it.
- **Record the printed chain head somewhere the backup's writer cannot change** (a ticket, the release
  notes, a message to yourself). The manifest is not signed: whoever can write the backup folder can
  rewrite a file and its manifest entry together. `verify --expect-head <head>` catches that.
- In a state-service-owned repository (`docs/platform/STATE-SERVICE-PROTOCOL.md`) run it as the state
  owner; the service routes no backup operation.

## Verifying a backup

```bash
nu-sdlc backup verify <archive> [--expect-head <head>] [--json]
```

Fails (exit 1) when: a listed file is missing, changed (sha256 or size), a link or a folder; a file is
present that the manifest does not list; a manifest path is absolute or contains `..`; `config.json` or
the ledger is absent; the copy's ledger chain does not link from its own `ledger_id`; the copy's head,
line count, chained count or sha256 differ from the manifest (this is what catches a ledger cut back to
a valid shorter chain); the head is not `--expect-head`.

It also reports, for the repository at `--root`:

| `relation` | Meaning | Restore? |
|---|---|---|
| `same` | the live ledger is the backup's, byte for byte | nothing to recover in the ledger |
| `ahead` | the backup's ledger extends the live one: the live ledger was cut back | restoring recovers the missing events |
| `behind` | the live ledger extends the backup's (`dropped_lines`) | restoring **rewinds** history; see below |
| `diverged` | neither is a prefix of the other | the live ledger was edited, or another history; investigate first |
| `other-project` | different `ledger_id` | wrong backup |
| `no-live-ledger` | the live ledger is gone | restore |

and `checkpoint`: what this machine's human store says about the last keyed check (an authorized
action or `human audit` saves one): `holds` (the restored ledger starts with what that check saw),
`would-trip` (after the restore every human-only command and `human audit` refuse: "the ledger no
longer starts with what the audit … saw"), or `none`. The store's value is read without the passphrase,
so this is a forecast, not a proof.

Verify every new backup once, and every backup again before you prune older ones or restore from it.

## Restore: human-only, manual — and why there is no restore command

A restore replaces the ledger, the record of every human authorization. A restore from a backup that is
`behind` deletes authorizations and transitions; that is exactly the cut-back the chain cannot see and
the keyed audit checkpoint exists to catch. So:

- **No `restore` command.** A CLI restore would have to be a new human-only verb whose own authorization
  is logged into the very ledger it replaces (lost if logged before, unauthenticated if after), and it
  would need a sanctioned way to override the audit checkpoint. That machinery is larger than the gap,
  and a restore is rare and deliberate. It is a documented operator procedure instead.
- **Agents cannot do it.** The guard hook refuses (`R_RESTORE`) any non-read command that names a
  backup's state copy (`nu-sdlc-backup-…/nu-sdlc`: `cp`, `rsync`, …), any `rm`/`mv` of a backup, and
  `git checkout <rev> -- nu-sdlc…` / `git restore --source … nu-sdlc…` (the same rewind from git);
  writes into `nu-sdlc/.ledger/` and `rm`/`mv` of `nu-sdlc/` were already refused. Like every Bash rule
  of the guard it is a seatbelt: a renamed copy or a script is not seen. The real control is the keyed
  audit checkpoint, which detects a rewound ledger at the next human action.

### Procedure (a human, at a terminal, outside Claude Code)

1. **Stop writers.** End agent sessions and `scripts/run.sh`; in a parallel run, wait for or release the
   claims. Stop the state service if the repository runs one.
2. **Choose and verify the backup.**
   `nu-sdlc backup verify <archive> --expect-head <recorded head>` must PASS. Read `relation` and
   `checkpoint`.
   - `ahead`, `no-live-ledger`, or a damaged non-ledger file with `same`: a straightforward restore.
   - `behind`: restoring drops `dropped_lines` events. Prefer restoring **only the damaged files** (an
     artifact, `config.json`) from the backup's copy and keeping the live ledger — the ledger is the
     record, and the gate then tells you whether the files agree with it. Rewind the ledger only when
     the later events are themselves the damage (for example a forged or corrupted tail), and write
     down why.
   - `diverged` or `other-project`: stop and investigate; do not restore blindly.
3. **Keep the damaged state.** If `nu-sdlc backup create` still runs, take a backup of the current state
   first; otherwise `mv nu-sdlc ~/nu-sdlc-damaged-$(date -u +%Y%m%dT%H%M%SZ)` (outside the repository).
4. **Copy the backup back**: `cp -Rp <archive>/nu-sdlc ./nu-sdlc` (or the single files from step 2).
   Use `-p` so modes survive. Compare: `diff -r <archive>/nu-sdlc nu-sdlc`.
5. **Check.** `nu-sdlc gate` (chain, transitions, reviews, scan) and `nu-sdlc status`.
6. **The audit checkpoint.** If step 2 said `would-trip`, `human audit` and every human-only command now
   refuse with "the ledger no longer starts with what the audit … saw". That refusal is the evidence of
   your rewind. Accept it deliberately: in the human store (`~/.config/nu-sdlc/humans.json` or
   `$NU_SDLC_HUMAN_STORE`) delete the entry for this repository under `_checkpoints` (the key is the
   first 32 hex characters of the sha256 of the state folder's absolute path). This weakens rollback
   detection until the next keyed check, so do it only for the restore you just made.
7. **Re-establish trust.** `nu-sdlc human audit` (passphrase): it re-checks every authorization in the
   restored ledger and saves a fresh checkpoint.
8. **Record the restore** with a human-authorized event, then lift it:
   `nu-sdlc pause --note "restored nu-sdlc/ from <archive> head=<head>; prior head=<head>; dropped=<n>; reason=<…>"`
   then `nu-sdlc resume`.
9. **Commit** the restored, tracked state the way your team normally commits `nu-sdlc/`, and take a new
   backup.

Git is a second, partial source: `git log -- nu-sdlc/` holds the committed state (never the ignored
lock files or `human-turns`, never uncommitted events). `git checkout <rev> -- nu-sdlc` is the same kind
of rewind as step 4 and follows the same procedure; the guard refuses it for agents.

## Retention

| Schedule | Keep |
|---|---|
| Before a human-only change of consequence (`release record`, `profile set`, `human enroll`) and before any restore | one ad-hoc backup, kept until the next weekly one is verified |
| Daily (while agents run) | 14 days |
| Weekly | 8 weeks |
| Monthly | 12 months |
| Each release (`release record`) | as long as the release is supported |

- Keep at least one copy off the machine (another disk or a backup service), with the same access
  control as the repository: a backup holds story text, review findings and `config.json`.
- Keep backups outside the repository and outside the agent's workspace; the guard refuses an agent's
  `rm`/`mv` of `nu-sdlc-backup-…` folders, but a folder the agent cannot reach is the stronger control.
- Prune by hand, oldest first, and only after `backup verify` passes on the newest you keep. Never prune
  the newest verified backup or the one whose head you last recorded.
- A backup folder is self-contained: `tar czf <archive>.tgz <archive>` is fine for transport; un-tar it
  before `verify` (verify reads the folder).
- Keep the recorded heads (they are 64 hex characters) next to your release notes or in your ticket
  system; they are what makes a backup trustworthy after it has been stored somewhere writable.

## Limits

- The manifest is unsigned; integrity against a deliberate rewrite rests on `--expect-head` with a head
  recorded elsewhere.
- The copy is consistent for the ledger and `config.json` (locks); an artifact written by a concurrent
  command without those locks may be caught mid-change — take backups while no agent is writing, or
  verify the restored state with `gate`.
- No scheduling is built in (no background service by design): run `backup create` from cron/launchd
  or the supervisor's wrapper if you want it periodic.
- `checkpoint` in `verify` reads the human store without the passphrase: a forecast, not a proof.
