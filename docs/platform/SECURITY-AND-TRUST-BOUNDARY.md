# Security and trust boundary

Extends `docs/security/SUPERVISED-OPERATING-MODE.md`; read that first. This page lists what is enforced, how,
and what is not.

## The honest boundary

Agents and the CLI run as **the same OS user**. Files in different folders are not a security boundary. So:

- nu-sdlc **prevents** what a cooperating agent would try through its tools (the PreToolUse guard hook) and what
  the CLI's own code paths refuse.
- nu-sdlc **detects** almost everything else at `gate`, and a full ledger rewrite only at `human audit` (keyed).
- **Prevention** against a hostile process needs Option B: CLI and state under another OS user (gap S5, not built).

## Enforced controls

| Principle | Control | Fails closed? | Test |
|---|---|---|---|
| Agents do not write authoritative state | Guard hook refuses Edit/Write/shell writes of state files and human lines | Yes: import error, crash, timeout, bad payload block protected acts | `test_fail_closed.py` |
| Agents do not approve their own delivery | Reviews from another seat; sign-off, decision resolve, profile set are human-only (terminal + passphrase) | Code path refuses an agent process | `test_human_boundary.py` |
| Every privileged act is attributable | Each human effect cites a one-use nonce bound to scope; `gate` checks, `human audit` recomputes | — | `test_human_auth.py` |
| Ledger integrity | sha256 chain; per-project genesis; keyed audit checkpoint | — | `test_ledger_chain.py`, `test_multi_project.py` |
| Human enrollment | `next` gives no work until a human enrolls; enrollment refused under `CLAUDECODE=1` | Speed bump only | `test_loop.py` |
| Budget and policy keys | `profile set` is human-only, including `budget.*` and `commands.*` | — | `test_usage.py`, `test_profile.py` |
| Secrets | Secret patterns in changed files fail the floor; evidence notes carry no env values | — | `test_floor.py`, `test_evidence.py` |
| Supply chain | `commands.sast`, `commands.deps` required from async-review in new repos | Absent = fail | `test_floor.py` |
| Emergency stop | `nu-sdlc pause` (human-only); `next` returns 5 | — | `test_loop.py` |

## Known limits (tested as limits)

- A hand-appended event with a correctly computed link passes the chain
  (`test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain`).
- Truncating the ledger tail leaves a valid shorter chain until the next audit.
- A self-consistent forged history reaches RELEASE_READY (`test_open_r3_...`); Released still needs the human record.
- The guard reads command text, not script contents (`python3 /tmp/x.py` passes the hook).
- Usage and cost are self-reported.

## Not investigated here

Network egress of agent sessions, MCP data flows, and credential scoping per project. The human store is shared by
all repositories of one OS user.
