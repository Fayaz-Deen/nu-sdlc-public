# Agent enforcement: what holds each coding agent

Every agent uses the same interface: the `nu-sdlc` command and the state it keeps in `nu-sdlc/`.
Being able to *use* nu-sdlc (compatibility) is not the same as being *held* by it (enforcement).

## What each agent gets today

| Agent | How it learns the workflow | What enforces the rules |
|---|---|---|
| Claude Code | `.claude/agents`, `.claude/skills/nu-sdlc`, hooks in `.claude/settings.json` (`nu-sdlc init`) | PreToolUse hooks refuse hand-written state, human-only commands and protected paths. These are **cooperative**: they guard Claude Code's own tool calls, and a tool the hook does not inspect (for example `Write` versus `Bash`) can reach the same file. |
| Codex, Hermes, Cursor, Copilot, terminal agents | the managed block in `AGENTS.md` (`nu-sdlc init --agents-md` or `nu-sdlc install --agents-md`) | **Nothing but the gate**, if they run as the same OS user as the human. The gate (`nu-sdlc gate`, `verify floor`) still refuses hand-written ids, statuses, verified lines and unrecorded transitions at commit time, but see `APPROVAL-INTEGRITY.md` V1: a forged approval passes the gate. |
| Any agent running as `nu-agent` with the state service | the same files | **OS boundary:** it cannot write the service's state, the human store or the service code, and reaches state only through the service socket's allowlist (`nu_sdlc/service.py`). |

## The only boundary that holds against a misbehaving agent

The only boundary that holds is a different OS identity. Instructions, hooks and environment variables
don't: an agent running as you can read and write everything you can.

To set it up (owner, once per machine; needs `sudo`):

1. **Agent identity.** Create a standard user (`nu-agent`) with no admin rights.
   `scripts/state-service-setup.sh` documents the group and directory modes. Run each agent as that
   user (`sudo -u nu-agent -H <agent command>`), or give each agent its own user (`hermes-agent`,
   `codex-agent`) so they cannot read one another's workspaces.
2. **State service.** Run the service as a separate account and from a read-only release install,
   not from the editable checkout. Until then, an agent running as the owner can change the code the
   service runs.
3. **Approver identity.** Approvals are given from a separate macOS account that runs no agent apps,
   with a FIDO2 security key. Until approval signing lands (`APPROVAL-INTEGRITY.md`, fix plan step 3),
   run `nu-sdlc human audit` before relying on any approval.
4. **GUI injection.** Do not run desktop-control agents (Codex Computer Use, Hermes `computer_use`),
   remote control (Codex remote control, MDM remote cast, Screen Sharing) or Accessibility automation
   in the session where you approve. A Touch ID dialog proves a finger on the sensor, not what the
   person read.

## Verifying the boundary

Run as the agent identity. Each attempt must fail:

```
sudo -u nu-agent -H touch ~/.config/nu-sdlc/humans.json          # must fail (the owner's home and store)
sudo -u nu-agent -H sh -c 'echo x >> <repo>/nu-sdlc/.ledger/events.jsonl'   # must fail once the service owns state
sudo -u nu-agent -H nu-sdlc readiness approve                    # must be refused (no terminal, not the enrolled human)
```

The cross-UID tests in the suite run these checks when `NU_SDLC_TEST_AGENT_USER` and
`NU_SDLC_TEST_AGENT_PYTHON` are set (see `scripts/platform-evidence.sh`).
