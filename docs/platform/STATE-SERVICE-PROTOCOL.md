# State service protocol, version 1

The state service (`nu_sdlc/service.py`) is the only writer of a product repo's `nu-sdlc/` state folder
when the repo is set up for it. Agents run as another OS user and send it requests over a Unix socket.
This page is the wire protocol and the behaviour behind it. Threat model:
`docs/audit-100-readiness/threat-model.md`. Setup: `scripts/state-service-setup.sh` (prints commands, runs none).

Labels: **[fact]** what the code does today and a test checks; **[assumption]** what the design relies on
and nothing here can check; **[open]** a question the owner decides.

## Topology

- **[fact]** The service runs as the state owner (the human's account, or better a dedicated `nu-state`
  user) and owns the state folder, the service folder (sqlite: sessions and the request log) and the socket
  folder. `nu-sdlc service run --config <path>`.
- **[fact]** It refuses to start when: a folder above the state folder, the socket or the service folder can be
  swapped by someone else (writable by group or others and not sticky, or owned by another user, or a
  symlink); anything inside the state folder is a symlink, another user's, or group/other-writable; the
  service folder is open to group or others; the socket folder is writable by group or others; the socket
  path holds anything but a stale socket of its own; `NU_SDLC_STATE` is set; the platform has no peer
  credentials; the owner is mapped to role `agent`; there is no runner, or the runner does not run as a
  UID mapped to `agent`; an ACL grants write (below); another service holds the state folder's or the
  service folder's lock (`service.lock`, mode 0600, flock). `nu-sdlc service check` prints the same list.
- **[fact]** ACLs are read on the state folder, everything in it, the service and socket folders and
  every folder above them. macOS: one `ls -lde` per 200 paths; an `allow` entry with `write`, `append`,
  `delete`, `add_file`, `add_subdirectory`, `delete_child`, `writeattr`, `writeextattr`, `writesecurity` or
  `chown` for anyone but `user:<owner>` is a problem. Linux: `os.getxattr` of `system.posix_acl_access`
  (and `system.posix_acl_default` on folders); a named user (not the owner) or named group entry with
  write is a problem, the mask not applied; no xattr support (ENOTSUP, or no `os.getxattr`) means no ACL.
  An ACL that cannot be read or parsed is a problem, never assumed safe. **[assumption]** The service
  config file carries no ACL (its mode is checked, its ACL is not).
- **[fact]** Before every operation the service checks the state folder's and the socket folder's
  ancestry again (no symlink, owners, modes): a folder swapped after start refuses the operation.
- **[fact]** `nu-sdlc service check --preflight [--agent <user>] [--python <path>]` is a read-only check the
  owner runs before the cross-UID tests: the agent user exists (and is neither root nor the owner),
  `sudo -n -u <agent> /usr/bin/id -u` works without a password, the agent's python is 3.10+ as the
  agent, the checkout is readable by the agent, and the state folder under `--root` is the owner's and
  writable by no one else. One line per check, `ok` or the fix; exit 1 when anything is to fix. It runs
  no sudo when the agent user does not exist.
- **[fact]** Platforms: Linux (`SO_PEERCRED`) and macOS (`LOCAL_PEERCRED` and `LOCAL_PEERPID` at level 0, which is
  `SOL_LOCAL`; Python's `socket` module lacks the constant there). Anything else, Windows included, is
  refused: out of scope.
- **[fact]** The service config is a JSON file the owner holds, never in a repo, writable by no one else:
  `repo`, `socket`, `service_dir`, `roles` (`{"<uid>": "agent" | "owner"}`), `runner` (a command prefix such as
  `["sudo", "-n", "-u", "nu-agent", "--"]`), `session_ttl_sec` (60 s to 7 days, default 8 h).
- **[fact]** At start the service writes `nu-sdlc/.ledger/service.json`: the socket, the owner's UID and the
  runner. It is how a CLI knows the repo is service-owned.

## Wire format

One request per connection: one JSON object on one line, at most 1 MiB, answered by one JSON line.

```json
{"protocol": 1, "op": "story.transition", "request_id": "<uuid4>", "session": "s-<16 hex>",
 "token": "<token>", "seq": 12, "args": {"id": "US-...", "status": "Ready"}}
```

Answer: `{"protocol": 1, "request_id": ..., "ok": true|false, "rc": <exit code>, "stdout": ..., "stderr": ...}`
for an operation, or `{"protocol": 1, "request_id": ..., "ok": false, "error": "<why>"}` for a refusal.

**[fact]** Refused before anything is kept: a line over the limit or without a newline, not JSON, not an
object, `protocol` not the integer 1, an unknown field, a `request_id` that is not a lowercase uuid4, a
missing `op` or a `seq` that is not a non-negative integer, an unknown `op`, an op the caller's role may
not use, an unknown argument, an argument that fails its check (ids, names, stages, enums, single-line
text of at most 2,000 characters, bodies of at most 16,000, file content of at most 256 KiB, lists of at
most 50), and a positional value starting with `-`. Options are passed to the CLI as `--flag=value`, so no
value is read as an option. Text refuses NUL and every control character but the newline (bodies only),
and the Unicode line breaks `str.splitlines` honours (`\x85`, ` `, ` `), so a one-line value
cannot start a line of its own; a request holding a lone surrogate is refused whole. Other Unicode is
kept as sent. No argument is ever a path the service opens: file arguments arrive as content.

## Identity, roles and sessions

- **[fact]** Each connection is named by the peer UID and PID the kernel reports. A UID not in `roles` is refused.
- **[fact]** Role `agent` may use the operations below and `session.open`, `session.close`, `service.status`.
  Role `owner` may use `session.revoke` and `service.status`, nothing else: the owner writes state with
  the CLI at a terminal, where human-only verbs ask for the passphrase.
- **[fact]** `session.open {runtime, story?, stage?}` records runtime, story, stage, peer PID, peer UID and
  time, and returns `session`, an opaque random `token` (256 bits; only its sha256 is stored) and `expires`.
  Every later agent request carries `session`, `token` and a `seq` strictly greater than the session's last.
  The service refuses: an unknown session, a token that is not that session's, a session opened by another
  UID, a revoked or expired session, a `seq` that does not rise. A session opened with a `story` may not
  name another story id in its requests.
- **[fact]** `nu-sdlc service open --runtime ... --out <file>` writes the session to a 0600 file; the CLI reads
  it from `NU_SDLC_SESSION_FILE` and raises `seq` under a file lock.
- **What a session token is not.** **[fact]** Any process of the same agent UID can read that UID's session
  files and memory, so a token binds a request to a session for accounting and scoping; it does not
  authenticate one process against a hostile sibling of the same UID. **[fact]** The peer PID is recorded,
  not trusted: a PID can be reused and a process can be started by anything of that UID. The security
  property is agent UID versus owner UID, enforced by the OS.

## Replay, ordering, concurrency, crashes

- **[fact]** Every accepted `request_id` is written to sqlite before the operation runs (`begin`) and marked
  `done` with its exit code and the ledger's size before and after. A `request_id` seen before is refused,
  also after a restart.
- **[fact] Pruning.** At start and on every `session.open`, sessions whose `expires` is more than 24 h
  (`PRUNE_GRACE_SEC`) in the past are deleted with their request ids, and so are session-less request ids
  (`session.open`, `service.status`, `session.revoke`) older than the same cut. Replay stays closed: a
  request naming a pruned session is refused as an unknown session before its id is looked at, and
  session ids are random and never reused. Ids of a live session, of one expired within the grace, and of
  an interrupted request are never pruned.
- **[fact]** Requests run one at a time under one lock; the CLI's own file locks still apply, so the owner's
  CLI at a terminal and the service never interleave a ledger write. The ledger stays one chain.
- **[fact]** A request found `begin` at start was cut by a crash: it becomes `interrupted`, stays consumed
  and is listed by `service status`. The ledger append is one write and fsync, so a crash leaves at most a
  partial last line the chain links over (the CLI's existing behaviour).
- **[fact]** Before an operation runs, the service writes `service-inflight.json` in the ledger folder: the
  request id, the op, the ledger head (sha256 of its last line) and every state file's size and mtime
  (its own files, temp files and locks left out); it is removed when the request ends. At the next start a
  snapshot whose request is `interrupted` is compared with the folder; the files that differ are written
  to `service-interrupted.json` there. `service status` returns them as `interrupted_changes`, and the gate
  fails, naming the request and the files, until a human has checked them and removed that file. A
  snapshot of a request that did end (a crash after `done`) is dropped.
- **[fact] Not rolled back:** a file the interrupted operation changed before the crash. Chosen, not
  missing: a rollback would also undo the owner's terminal writes made meanwhile, and a full copy per
  write is the cost. Limits: size and mtime, not content (a same-size rewrite within one mtime tick is
  missed); a write by the owner's terminal during the request is attributed to it. The gate's record
  checks still flag a status or Verified line the ledger does not hold.
- **[fact]** A request does not state the ledger head it expects; serialisation makes that unneeded for
  integrity. **[open]** add `expect_head` if a client needs to detect that others wrote in between.

## Operations (the allowlist)

Each maps onto an existing CLI command and runs the CLI's own code inside the service, so status
transitions, stage contracts, reserved names, the floor's rules and the tier rules are the CLI's, not copies.

| op | CLI | notes |
|---|---|---|
| `stage.log` | `log` | the CLI refuses the reserved agent `nu-sdlc`, notes that read as human records, unknown stages, broken stage contracts |
| `artifact.new` | `new epic\|story\|review` | `findings_file` is sent as content; the service writes it to a temp file in its own folder |
| `story.transition` | `transition` | `Abandoned` refused (a human's) |
| `story.tier`, `story.depends`, `story.field` | `tier`, `depends`, `field` | |
| `branch.start` | `branch start` | |
| `verify.run`, `verify.floor`, `verify.base` | `verify run\|floor\|base` | programs run as the runner |
| `review.request` | `review request` | |
| `decision.defer`, `decision.decide` | `decision defer\|decide` | `decide` needs a written basis (CLI) |
| `interview.record\|cover\|depth\|close` | `interview ...` | `confirm` is a human's: not an op |
| `fit.record` | `fit` | a fit after a no-fit needs a human: refused (no terminal in the service) |
| `route.failure` | `route` | |
| `claim.next`, `claim.release` | `next`, `release-claim` | `claimant` required for `claim.release` |
| `merge_lock.acquire\|release` | `merge-lock ...` | |
| `graph.validate` | `graph` | plan files sent as content |
| `usage.record` | `usage record` | `--source provider` refused (CLI) |
| `pr.preview`, `pr.sync` | `pr preview\|sync` | `gh` runs as the runner |
| `release.smoke`, `release.sbom` | `release smoke\|sbom` | programs run as the runner |
| `index.write` | `index` | |
| `gate` | `gate [--release] [--story] [--check]` | the release gate writes its result |

**Not operations, on purpose:** every human-only verb (`decision resolve`, `verify mark`, `signoff`,
`pause`, `resume`, `profile set|accept`, `pr open`, `human enroll|audit|keychain`, `install --assets|--mcp|--user|--progress`,
`release record|rollback`, `review restamp`, `interview confirm`, `transition ... Abandoned`); setup
(`init`, `adopt`, `codemap build`, `install`, `hooks`, `projects`); `feedback` (a person's); `usage record-run`
(it reads a path). There is no append, no file write and no command execution of the caller's choosing. A
new operation needs a protocol version bump.

**[fact]** Inside the service no passphrase is ever asked: the terminal is switched off while an operation
runs, so an agent cannot make a prompt appear on the owner's terminal.

## Programs the agent wrote

**[fact]** The service starts no program as the state owner. Every child process of an operation (the
Verify lines, the floor's checks, smoke and SBOM commands, and git itself, whose hooks and config live in
the agent-writable `.git`) starts through the configured runner, e.g. `sudo -n -u nu-agent --`. The owner's
own CLI does the same in a service-owned repo, so a human's `release record`, which runs the release gate
again, never runs the agent's code with the owner's rights. Without a runner the service does not start.

Why not "refuse to run them": nearly every operation calls git, and git runs the agent's hooks; refusing
would refuse almost everything.

**Trust level of the evidence.** **[fact]** A verify, floor, smoke or gate result recorded through the
service is what the service observed: the exit status of agent-controlled code, run as the agent, on a
checkout the agent controls (also while it runs). The agent cannot write a pass record without a process
exiting 0 under the service's watch; it can still write a test that passes whatever the product does, or
change files during the run. This is the same trust as before for the result, and better for the record.
Independent verification stays with the floor, the acceptance freeze, reviews by another agent, the
human sign-off and evals.

**[assumption]** sudo's `env_reset` drops most variables: a smoke command that needs one must be listed with
`--preserve-env=<names>` in the runner. **[fact]** A timed-out command is killed through sudo; a child it
left running keeps running as the agent (denial of service only). **[open]** `pr open` (human) runs `gh`
as the runner, so the runner identity needs the git host login.

## The CLI as a client

- **[fact]** Service-owned: the marker exists, or `NU_SDLC_SERVICE` names a socket. For a caller that is not
  the state owner, a state-writing command becomes one request; a read (`status`, `history`, `plan`, ...)
  runs locally against the state folder (the deployment grants read access); every other command is
  refused with a pointer to this page. `NU_SDLC_STATE` is refused, so the CLI cannot be pointed at a shadow copy.
- **[fact]** Before sending, the client checks that the socket path is reached through no symlink and the
  socket file is a socket owned by the state owner, and after connecting that the peer UID is the state
  owner: a socket someone else placed, or a socket folder swapped for a link, is refused.
- **[fact]** This routing is a convenience. An edited CLI that skips it still meets the OS: the state folder is
  not writable by the agent user. What the service, the gate and the owner read is the authoritative folder.

## Open questions for the owner

1. Dedicated `nu-state` user or the human's own account as state owner (the dedicated user keeps the
   service's reads away from the owner's other files; see the threat model, "Reads of the agent's repo").
2. Full rollback of an interrupted request (a copy per write) instead of the current name-and-block
   (the changed files are named and the gate fails until a human clears them).
3. Session enforcement for reads (today reads need only file read access) and a process-ancestry check
   against the registered launcher PID (A6; not built: a PID does not authenticate under one UID).
4. Windows: not supported; a named pipe with client identity and folder ACLs would be a separate design.
