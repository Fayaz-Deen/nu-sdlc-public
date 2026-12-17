# Threat model: the state service and the agent/owner boundary (S5, HB3)

Scope: one machine, macOS or Linux, running the nu-sdlc state service (`nu_sdlc/service.py`, protocol v1 in
`docs/platform/STATE-SERVICE-PROTOCOL.md`). Earlier analysis: `docs/adaptive-orchestration/security-hardening/02-THREAT-MODEL.md`,
`03-TRUST-BOUNDARY-DECISION.md` (this is its Option B), `09-REMAINING-RISKS.md`.

The rule this page keeps: **the service gives ledger and state integrity against the agent's OS user. It
does not show that the engineering work is correct, and it gives nothing against root or the state
owner's own account.**

## Assets

| Asset | Where | Who may change it |
|---|---|---|
| Ledger (hash chain of events) | `<repo>/nu-sdlc/.ledger/events.jsonl` | the service; the owner's CLI at a terminal |
| Delivery state (epics, stories, reviews, decisions, interviews, plans, config) | `<repo>/nu-sdlc/` | the same |
| Request log and sessions | service folder, sqlite | the service |
| Role map, runner | service config (owner's file, outside every repo) | the owner |
| Human store (passphrase check values) | the owner's home | the owner, at a terminal |
| Product code and `.git` | `<repo>` | the agent (it is the agent's work) |

## Actors

- **Owner / state user**: the human's account, or a dedicated `nu-state` user. Runs the service and the
  human-only commands at a terminal with the passphrase. Fully trusted.
- **Agent user** (`nu-agent`): every agent runtime and every program it starts. Untrusted: assumed
  compromised or prompt-injected.
- **Other local users**: not mapped to a role; refused by the service.
- **root**: out of scope; it can do anything.

## Trust boundaries

1. **Agent UID to owner UID, enforced by the OS.** The agent cannot write the state folder, the service
   folder, the config or the socket folder. This is the only real boundary.
2. **The socket**: the agent reaches the owner's process only through the protocol's allowlist, each
   argument checked, each operation run through the CLI's own state model.
3. **The runner**: the owner's processes start the agent's code only as the agent.
4. **The terminal**: human authority is the passphrase at the owner's terminal; never a session token,
   never text an agent wrote, never a request.

## Same-UID analysis

"Same UID" means several processes running as the agent user. Status: **mitigated**, **partial**, or
**residual** (accepted and stated).

| Threat | Status | Why |
|---|---|---|
| Several agents under one UID act as each other | **residual** | Sessions separate accounting and story scope only. Any process of the UID can read every session file of that UID. The service can tell UIDs apart, not processes. Separate agents that must not impersonate each other need separate UIDs, each in the role map. Even one session is not bound to an agent name: `session.open` takes no agent and `stage.log` takes the agent as an argument, so one session logs as `nu-developer` and then as `nu-code-reviewer`. The strict xfail `test_one_session_cannot_log_as_two_different_agents` pins this residual (model review R11); it is not scored. |
| Token theft | **residual within a UID, mitigated across UIDs** | A token is bound to its session id and to the UID that opened it; a stolen token is refused from another UID. Within the UID it works until expiry or revocation (`service revoke`). Only its sha256 is stored. |
| Process inspection (`ptrace`, `/proc/<pid>/environ`, memory) | **residual within a UID** | Same as theft. The owner's processes are another UID: an agent cannot inspect the service on a default kernel (Yama or macOS SIP; **assumption**). |
| Environment manipulation (`CLAUDECODE`, `NU_SDLC_STATE`, `NU_SDLC_SERVICE`, `PATH`) | **mitigated** | The service ignores the caller's environment; it names callers by kernel peer credentials. The client refuses `NU_SDLC_STATE` in a service-owned repo, and an agent that removes the client's routing still meets the OS. The service refuses to start with `NU_SDLC_STATE` set. |
| PID and ancestry spoofing | **mitigated by not relying on it** | The peer PID is recorded for the audit trail only. No decision rests on it, since PIDs are reused and any same-UID process can claim to be a descendant. |
| Socket permissions | **mitigated** | The socket folder is the owner's and writable by no one else (checked at start, and its ancestry again before every operation); who connects is that folder's mode, who is served is the role map. Unmapped UIDs are refused. |
| Service impersonation (a socket squatted before the service starts, a second service) | **mitigated** | The agent cannot create entries in the socket folder. The service refuses to start if anything but its own stale socket is at the path, or if another service holds the lock of the same state folder or service folder (`service.lock` in each, mode 0600 so a reader cannot hold it). The client refuses a socket path reached through a symlink, a socket not owned by the state owner, and a peer whose UID is not the state owner. |
| Restart | **mitigated** | Request ids persist in sqlite: a replay is refused after a restart. A request cut by a crash is `interrupted`, never replayed, and reported. The ledger chain holds (one write per event). Before each operation the service records the ledger head and the state folder's file list (size, mtime) in `service-inflight.json` in the ledger folder; at the next start a crashed request's differing files are named by `service status` (`interrupted_changes`) and by the gate, which fails until a human checks them and removes `service-interrupted.json` there. Nothing is rolled back (**partial**): a rollback could undo the owner's own terminal writes made in between, and a copy per write costs more than it buys. A change of the same size within one mtime tick is missed; a write by the owner's terminal during the request is attributed to it. |
| Request and session tables | **mitigated** | Sessions that expired more than 24 h ago are pruned with their request ids (at start and on every `session.open`). A replay of a pruned request names a session the service no longer knows and is refused before its id is looked at; ids of a live or recently expired session, and interrupted requests, are never pruned. Session-less requests (`session.open`, `service.status`, `session.revoke`) older than the same cut are pruned: repeating one gains nothing. |
| Direct filesystem access (append, rewrite, delete, chmod, new files) | **mitigated** | OS permissions. The service refuses to start unless everything in the state folder is the owner's and writable by no one else. |
| Swapping the state folder or a folder above it | **mitigated** | Every component above the state, service and socket folders must be the owner's or root's, and its parent writable by no one else unless sticky. The repo folder itself is the owner's and sticky, so the agent can work in it but cannot rename `nu-sdlc/`. The state and socket folders' ancestry is checked again before every operation: a folder swapped for a symlink after start is refused. |
| Symlink attacks | **mitigated** | No symlink is allowed inside the state folder or on the configured paths. The service never opens a path an agent names: findings and plan files arrive as content and are written to its own folder with `O_EXCL|O_NOFOLLOW`. |
| Hard links | **mitigated** | A hard link shares the inode's permissions: the agent gains no write. Linux `protected_hardlinks` also refuses the link. |
| Temp-file attacks | **mitigated** | The service's temp files live in `nu-sdlc/.ledger/service-tmp` (mode 0700) and in the state folder, both the owner's. |
| Concurrency | **mitigated** | One lock serialises every operation; the CLI's file locks still serialise with the owner's terminal. Each session's `seq` must rise, so a request cannot be reordered within a session. |
| Administrative access | **residual** | root, `sudo` rules wider than the runner rule, or the agent user being an admin defeat everything. The setup gives the agent no sudo rule; the owner's rule only lets the owner act as the agent. |
| The agent's code running as the owner (Verify lines, tests, git hooks and config, `gh`) | **mitigated** | Every program the service or the owner's CLI starts in a service-owned repo runs through the runner as the agent. The service refuses to start without a runner that runs as an agent-mapped UID. |
| A passphrase prompt as a lure | **mitigated** | The terminal is switched off inside the service; human-only verbs are not operations. |
| Reads of the agent's repo by the owner's process | **partial** | Some operations read repo files in Python as the owner (profile detection, path checks). A symlink the agent commits could make the service read an owner file and put part of it into state the agent reads. A dedicated `nu-state` owner with no other files removes the value of this; the human's account as owner does not. |
| ACLs granting write beyond mode bits | **mitigated** | `service check` and the start read ACLs on the state folder, everything in it, the service and socket folders and every folder above them. macOS: `ls -lde`; an allow entry with write, append, delete, add_file, add_subdirectory, delete_child, writeattr, writeextattr, writesecurity or chown for anyone but the owner is a problem. Linux: the `system.posix_acl_access` xattr (and, on folders, `system.posix_acl_default`); a named user or group entry with write is a problem (the mask is not applied: strict); no xattr support means no ACL. An ACL that cannot be read is a problem, never assumed safe. Not read: the service config file's ACL. |
| Text that breaks a line or an encoding (NUL, ` `, `\x85`, lone surrogates) | **mitigated** | Single-line values refuse every control character and the Unicode line breaks `str.splitlines` honours; a request holding a lone surrogate is refused whole. Other Unicode, bidi controls included, is kept as text. |
| Resource exhaustion (many sessions, requests, connections; a slow client) | **residual: denial of service, never forgery** | Sizes are bounded, a slow client holds only its own thread (30 s timeout), the listen backlog is 128 (100 simultaneous clients are tested), and the tables are pruned. Opening sessions without limit still grows the table within one ttl. A stopped service makes writes fail closed. |

## What the service guarantees, and what it does not

Guaranteed, given the deployment checks pass and the assumptions hold:

- An event in the authoritative ledger was written by the service (an accepted operation) or by the owner's
  CLI. The agent user cannot add, edit, remove or reorder one.
- A state change went through the CLI's own checks: transitions, stage contracts, reserved names, tier
  rules, the floor's rules.
- Human-only effects come only from the owner's terminal with the passphrase.
- Each accepted request ran once, in a known session, in order.
- A recorded check result is the exit status the service observed, not one the agent typed.

**Ledger integrity is not verification.** The service cannot show that:

- the tests the agent wrote test the right thing;
- the checkout was not changed while a check ran;
- a review was thorough, or a smoke check checked the right environment;
- the product works.

Those stay with the verify floor, the acceptance freeze, reviews by a different agent, the human sign-off
on hard-gate tiers, and evals. Readiness must keep them apart: HB3 closes with this boundary, while the
quality criteria do not.

## Residual risks

| Risk | Why it stays |
|---|---|
| root, or a compromised owner account | Outside any OS user boundary. |
| Agent code harming the product repo (deleting work, planting a backdoor, leaking secrets the agent can read) | The repo is the agent's to write. Review, host branch protection and the human sign-off are the controls. |
| Prompt injection steering an agent within its rights | The agent may still use every allowed operation; the state model and the human gates limit what that achieves. |
| Social engineering of the human (asking for a sign-off on something misleading) | The CLI shows the exact scope before the passphrase; the human still decides. |
| Denial of service (stopping the service, filling the disk, a runaway command left by a timeout) | Availability is not protected; integrity fails closed. |
| Same-UID agents impersonating each other | Sessions are not process authentication. |
| Mis-deployment (a wide sudo rule, an editable install the agent can write) | `service check` covers paths, modes, ACLs and identities; sudoers and the install location are checked by hand. `service check --preflight` (read-only) checks what the cross-UID tests need. |
| A crashed request's changes | Named, and the gate fails on them, but not undone: a human decides. |

## How the claims are tested

- **Same UID** (`nu_sdlc/tests/test_state_service.py`, always run): protocol checks, the allowlist, sessions,
  replay across restarts, sequence, roles, the single writer, the state model through the service, the
  deployment checks, the runner, the client. `test_state_service_hardening.py` adds pruning and a replay
  after it, the ACL parsers on captured `ls -lde` text and POSIX ACL bytes (and a real macOS ACL), a
  service killed mid-request, oversized values in every argument of every operation, path and id
  injection in every argument type, NUL, line breaks and lone surrogates, state and socket folders
  swapped for symlinks after start, a second service, a squatted socket and a peer of the wrong UID,
  100 concurrent requests, requests after `session.close` and `session.revoke`, and the preflight. They
  do **not** show the boundary: the test's UID owns the state, and the identity checks are replaced,
  with a comment saying so.
- **Cross UID** (`nu_sdlc/tests/test_state_service_boundary.py` and
  `test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected`): run only with a real
  agent account (`NU_SDLC_TEST_AGENT_USER` and a passwordless `sudo -n -u <agent>` for the test user).
  The agent tries direct append, temp-file replace from its own folder and from the ledger folder, symlink
  swap, renaming the state folder, hard links, chmod, unlink, `NU_SDLC_STATE` with a git worktree holding
  a shadow copy, an edited copy of the CLI, human-only operations, another session's token, a replay and
  a forbidden transition. They are skipped, never passed, without that account. A skip counts as
  missing for readiness. `scripts/state-service-setup.sh` prints the account setup, the preflight and the
  exact command; the expected result is 21 passed (20 boundary tests and the HB3 test), 0 skipped.
