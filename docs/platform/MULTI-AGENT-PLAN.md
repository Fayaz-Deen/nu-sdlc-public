# Multi-agent, any-platform plan

Revised 2026-12-11 after an architecture and security review. A plan only: nothing in it is built yet.

## How to read this document

Every claim that matters carries one of these labels:

- **[Fact: code]**: read in this repository at `main` `e59131f`.
- **[Fact: docs]**: stated in the runtime's official documentation, read on 2026-12-11 (URLs in Sources).
- **[Fact: observed]**: seen happen on this machine, with the version named.
- **[Assumption]**: believed but not checked; the plan says how it gets checked.
- **[Open question]**: not known; listed again under "Open questions".

No runtime other than Claude Code has been run against nu-sdlc. No statement about Codex, Gemini CLI or
Hermes is experimentally verified.

## Goal

One orchestrator that drives any coding agent (Claude Code, Codex CLI, Gemini CLI, Hermes Agent, later
others) on macOS, Linux and Windows. The state, the gate and the evidence are the same whichever agent
does the work, and the security of the state does not depend on which agent runs.

## Decision kept: no Rust rewrite now

- [Fact: code] The package is about 14,400 lines and the tests about 18,200. The tests import the
  Python modules directly; they test this implementation, not a CLI contract.
- [Fact: code] Speed is not the limit: a CLI call answers in milliseconds; an agent session takes minutes.
- A rewrite does not fix hard blocker HB3. A binary running as the agent's OS user can be forged the
  same way. Only the state service (A1) does.
- The gain of a native binary is distribution without Python. A8 gets most of it without a rewrite.
- The language question is reopened only after black-box CLI tests exist (A9). The S5 state service is
  the one component where Rust is worth considering from the start: small, privileged, long-running.

## Current state

### Already agent-neutral [Fact: code]

The core decides state from files and the ledger and runs no agent: ids and index, status, `Verify:`,
tiers, decisions, the gate, the verify floor, `next` / `plan` / `next --parallel`, claims and leases,
release records, smoke and SBOM evidence, usage and the scorecard, the codemap and architecture rules.
Any agent that can run a shell command can call it with `python3 -m nu_sdlc ...`.

### Tied to Claude Code today [Fact: code]

| Area | Where | What is Claude-specific |
|---|---|---|
| Guard hooks | `nu_sdlc/_hooks/*`, `hooks.py`, `cli.py` | Reads Claude's PreToolUse payload (`tool_name`, `tool_input`); answers exit 2 with a stderr reason; installed in `.claude/settings.json` |
| Agent and skill files | `install.py`, `scan.py`, `loop.py`, `agents/*.md`, `skills/` | `.claude/agents/*.md`, `.claude/skills/<name>/SKILL.md`; frontmatter `tools`, `model`, `maxTurns`, `mcpServers`, `Agent(...)` grants |
| Sub-agents | orchestration skill, `nu-developer`, `nu-qa-reviewer`, `nu-prd-creator`, ... | Stages start specialists with Claude's Agent tool |
| Supervisor | `scripts/run.sh` | Launches `claude -p ... --output-format stream-json --permission-mode ...`; fallback model is a Claude id |
| Usage | `usage.py` (`record_run`) | Parses Claude's stream-json `result` line (`total_cost_usd`, `usage.input_tokens`, ...) |
| Session identity | `human.py`, `_hooks/human_turn.py`, `_hooks/agent_run.py` | `CLAUDECODE=1` marks an agent process; human turns and agent runs come from Claude hook events |
| Own paths | `gitio.py`, `adopt.py`, `release.py` | `.claude/` is the pipeline's own folder, left out of measurements |

### Locking outside POSIX [Fact: code; not run on Windows]

- `locks.py` and `decisions.py` import `fcntl` inside a `try`; on `ImportError` they `yield` without a
  lock. On a platform without `fcntl` these locks do nothing. The branch is marked `# pragma: no cover`,
  so no test exercises it.
- `locks.locked(root, "events")` guards every ledger append (`memory.log_event`), so on such a platform
  two concurrent writers are not serialised. [Assumption] They can then break the hash chain; this is
  what the Windows concurrency tests in A7 must show or refute.
- `projects.py` imports `fcntl` with no `try`. On a platform without `fcntl` the `projects` commands
  raise `ImportError`: they fail rather than run unlocked.
- Nothing has been run on Windows. These are readings of the code, not observed behaviour.

## Runtime evidence (verified 2026-12-11)

Capability states used below and in the adapters:

- **supported**: documented, and the adapter's compatibility and adversarial tests pass on the named version.
- **partial**: works with a documented gap.
- **unsupported**: the runtime does not offer it.
- **unverified**: documented or assumed, not yet tested against the named version.

No runtime is "supported" for any capability yet: no adapter exists. The table records what is known.

| Runtime | Version on this machine | Pre-tool hook | State |
|---|---|---|---|
| Claude Code | 2.1.332 [Fact: observed] | PreToolUse | Current integration. Bash-path refusals observed in this session (commands naming protected paths, `git push`, `gh pr`). Write/Edit refusals tested with synthetic payloads only. Not yet behind an adapter. |
| Codex CLI | codex-cli 0.139.0 [Fact: observed] | PreToolUse (and others) | unverified. The docs describe "the current release"; the changelog shows releases up to 0.177.0, so the installed 0.139.0 may differ from the docs. |
| Gemini CLI | not installed [Fact: observed] | BeforeTool | unverified. The docs site carries a banner that Gemini CLI was replaced by Antigravity CLI on 2026-06-18 for some account tiers [Fact: docs]. |
| Hermes Agent | v0.16.0 (2026.6.5) [Fact: observed] | `pre_tool_call` | unverified. The docs state no release version for hook features. |

### Codex CLI

Documented [Fact: docs]:

- Events: PreToolUse, PermissionRequest, PostToolUse, PreCompact, PostCompact, UserPromptSubmit,
  SubagentStart, SubagentStop, Stop, SessionStart, SessionEnd, PreModelRequest, PostModelRequest, Interrupt.
- PreToolUse coverage table:
  - shell commands (matched as `Bash`);
  - unified exec `exec_command` (as `Bash`), but `write_stdin` to a running session does not run
    PreToolUse again;
  - `apply_patch` (matched as `apply_patch`, `Edit` or `Write`, reported as `apply_patch`);
  - MCP tools by name;
  - other local function tools; `spawn_agent` also matches `Agent`.
- Not covered: hosted tools such as WebSearch.
- The docs warn that "some specialized tool paths can opt out of the default hook path". They call hooks
  "a useful guardrail, not a complete enforcement boundary".
- Blocking: exit 2 with the reason on stderr, or JSON `permissionDecision: "deny"`.
  - `allow` with `updatedInput` rewrites the call.
  - `ask` is parsed but not supported: the hook run is marked failed and the call continues.
- Timeout default 600 seconds.
- For managed and MCP hooks the docs say an error, timeout or malformed response "can let the tool run".
- Configuration: `~/.codex/hooks.json`, a trusted project's `.codex/hooks.json`, `[hooks]` in
  `config.toml`, system and managed layers. Hooks are enabled by default.
- A non-managed hook runs only after its exact definition is reviewed and trusted (`/hooks`). A changed
  hook is skipped until trusted again. `--dangerously-bypass-hook-trust` skips trust for one run.

Not documented: fail-open or fail-closed for a local PreToolUse command hook that times out, crashes or
exits non-zero other than 2. [Assumption] fail-open, by analogy with the managed-hook wording.

Must be verified against the exact installed version before any capability is marked supported:

- shell commands;
- unified exec, including `write_stdin`;
- file edits;
- `apply_patch`;
- MCP calls;
- spawned agents: does the parent's hook see a sub-agent's tool calls?
- the opt-out paths;
- trust skipping;
- failure on timeout and crash.

### Gemini CLI

Documented [Fact: docs]:

- BeforeTool uses a regex matcher on the tool name. Built-in names include `run_shell_command`,
  `write_file` and `replace`; MCP tools are named `mcp_<server>_<tool>`.
- Hooks live in `hooks` in `settings.json`. Layers: project `.gemini/settings.json`, user
  `~/.gemini/settings.json`, system `/etc/gemini-cli/settings.json`, then extensions.
- `hooksConfig.enabled` defaults to true. This was read from a summary of a truncated page: verify it.
- Project hooks are fingerprinted: a changed name or command is treated as a new, untrusted hook and warned
  about before it runs.
- In an untrusted folder the CLI does not load the project `.gemini/settings.json`.
  - A headless run in an untrusted folder exits with `FatalUntrustedWorkspaceError`, unless
    `--skip-trust` or `GEMINI_CLI_TRUST_WORKSPACE=true` is given.
  - Trust is stored in `~/.gemini/trustedFolders.json`.
  - The trusted-folders page says folder trust is disabled by default, while the configuration page gives
    `security.folderTrust.enabled` a default of true. The docs conflict.
- Decisions:
  - exit 0 parses stdout as JSON;
  - exit 2 blocks, with stderr as the reason;
  - any other exit is a warning, and the call proceeds with the original input;
  - JSON `decision: "deny"` (alias `block`) needs a `reason`;
  - `hookSpecificOutput.tool_input` merges over the model's arguments.
- Failure: a crash, another exit code, or stdout that is not valid JSON defaults to allow (fail-open).
  The timeout default is 60,000 ms; what happens on timeout is not documented.

A configured hook is not an executing hook. A hook in project settings does not run in an untrusted
folder, nor after a fingerprint change until it is re-trusted. A hook that runs does not block if it
crashes. The adapter must show all three, separately: configured, executed, blocked.

### Hermes Agent

Documented [Fact: docs]:

Hermes has two kinds of tool hook, with opposite failure defaults.

| | Python plugin hook | External shell hook |
|---|---|---|
| Declared in | `register()` of a plugin under `~/.hermes/plugins/<name>/`, enabled by name in `plugins.enabled` | `hooks:` in `~/.hermes/config.yaml` |
| Runs | in-process | as a subprocess, any language |
| Block | return `{"action": "block", "message": ...}` | stdout `{"decision": "block", "reason": ...}` or `{"action": "block", ...}`, or exit 2 |
| Modify | `{"action": "modify", "args": {...}}`, shallow-merged | `{"action": "modify", "args": {...}}` |
| Timeout | `plugins.hook_callback_timeout`, default 30 s | per-entry `timeout`, default 60 s, capped at 300 |
| On timeout or error | fails closed: a timed-out, still-running or raising `pre_tool_call` callback blocks | fails open by default; per-entry `fail_closed: true` (pre_tool_call only) makes command-not-found, timeout, non-zero exit without a directive, and non-JSON stdout block |
| Consent | plugins are disabled by default; enabled by name | first use of each `(event, command)` pair prompts once; saved in `~/.hermes/shell-hooks-allowlist.json` |

More documented facts:

- Editing an approved shell-hook script is "silently trusted": the allowlist keys on the command string,
  not a hash. `hermes hooks doctor` flags changed modification times.
- Gateway, cron, `hermes acp` and CI never prompt for consent. Without an allowlist entry or a bypass
  (`--accept-hooks`, `HERMES_ACCEPT_HOOKS=1`, `hooks_auto_accept: true`), the hook stays unregistered.
- Approval hooks (`pre_approval_request`, `post_approval_response`) are observer-only and cannot veto.
- Gateway hooks under `~/.hermes/hooks/` cannot block tool calls.

`execute_code` [Open question]:

- `pre_tool_call` fires before every tool, so it should see an `execute_code` call. Whether `args` carries
  the script body is not documented.
- Even if it does, a hook judging a script by its text cannot see what the script does once it runs. The
  adapter must treat `execute_code` as unrestricted unless the hook refuses it outright.

Source note: the official URLs (`hermes-agent.nousresearch.com`) redirect (301) to `hermesagent.com`. The
GitHub copy of the hooks page returned 404.

## Architecture changes

### A1. S5: a separate state-owning service

**Reason.** Today any process running as the agent's OS user can write the state folder and append a
correctly linked ledger event (HB3). Agent hooks are the only barrier, and three of four runtimes document
fail-open paths or say hooks are not a complete boundary.

**Risk addressed.** A malicious or compromised process under the agent's identity forges state:

- events, stage transitions, verify results and reviews;
- human sign-offs and release records;
- or it rewrites history.

**Design.**

- **Ownership.** A service runs as a dedicated OS user and owns the state folder: the ledger, the index,
  decisions, interviews, plans, SBOMs and config.
  - Agent processes have read access, or none, to the state folder, and no write access.
  - On macOS and Linux this is a dedicated user, reached over a Unix socket whose peer credentials
    (`SO_PEERCRED` / `getpeereid`) the service checks.
  - On Windows it is a service account, with ACLs on the folder, reached over a named pipe with
    client-identity checks.
- **IPC protocol.** Narrow and versioned: `protocol: 1`, refused if unknown.
  - One request type per domain operation: `story.transition`, `verify.record`, `review.record`,
    `decision.defer`, `release.record`, `smoke.record`, `sbom.record`, `usage.record`, `claim.take`, and
    so on.
  - No raw `ledger.append`, no "write this file" and no generic command execution. Any new operation needs
    a protocol version bump and an ADR.
- **Independent validation.** The service validates each request itself and never trusts the CLI's own
  checks:
  - **Event schema:** fields, types, lengths, allowed characters.
  - **State transition:** the story's current status allows it; the tier never lowers.
  - **Evidence:** a verify result names a commit that exists, and the service re-hashes any file it
    stores.
  - **Policy:** the recorded config applies; a weakened check needs a human record.
  - **Authorization:** who may request this operation, given the caller's session identity (A6).
  - **Replay protection:** every request carries a nonce and the session's monotonically increasing
    sequence number; a nonce seen before, or a sequence number not greater than the last accepted, is
    refused.
  - **Concurrency:** the service is the single writer. Requests are serialised, and each states the
    ledger head it expects, so a stale request fails rather than forking the chain.
- **Human-only actions.** A human-only action (sign-off, decision resolve, profile set or accept, release
  record, rollback) is accepted only with a human authorization the service checks itself.
  - The authorization is a passphrase-derived or hardware-backed proof entered at a terminal the agent
    does not control.
  - Text an agent writes ("the human approved", a forged `auth=` field, a pasted nonce) is never an
    authorization.
  - Agent session credentials (A6) cannot carry human authority.

**Threat model: a malicious process running under the agent's OS identity.**

| Capability of the attacker | Today | With A1 |
|---|---|---|
| Write or delete files in the state folder | possible (HB3) | denied by the OS |
| Append a linked ledger event | possible | only through a protocol operation, validated |
| Replay an earlier valid request | n/a | refused (nonce, sequence) |
| Claim to be a human | blocked only by the passphrase check in the CLI | refused unless a human proof verifies in the service |
| Impersonate another agent session | possible (an environment variable) | needs that session's credential (A6) |
| Kill or starve the service | n/a | possible: denial of service, never forgery. Writes fail closed. |
| Read state | possible | allowed only if the operator grants read access |
| Tamper with the repository and tests | possible | still possible: see "Ledger integrity is not verification" |
| Get the human to approve something misleading | possible | still possible: a social attack. The service shows the exact scope a human approves. |

**Ledger integrity is not verification.**

- The service guarantees that a recorded event is the one the service accepted, in order, unchanged. It
  does not show that the engineering work is correct.
- Tests an agent wrote can be weak, a review can be superficial, and a passing smoke check can check the
  wrong thing.
- Independent verification stays with the existing layers:
  - the verify floor;
  - the acceptance freeze;
  - reviews by a different agent;
  - human sign-off on hard-gate tiers;
  - evals.
- Readiness must keep the two apart: HB3 is closed by A1, while the quality criteria are not.

**Dependencies.** A6 (session identity), Phase 0 ADRs, and an owner decision on machine setup.

**Acceptance criteria.**

- An agent-user process cannot open any state file for writing.
- Every forged, replayed, out-of-sequence, wrong-schema or wrong-transition request is refused and logged.
- A human-only operation without a valid human proof is refused.
- HB3's named test exists and passes.

**Tests needed.**

- Protocol fuzzing: malformed, oversized and unknown-version requests.
- Replay of each operation; concurrent writers with stale heads; a forged human proof.
- A request from a non-agent, non-registered process.
- The service killed mid-write: no torn ledger line.
- Peer-credential spoofing on each OS.
- The existing `scripts/adversarial.sh` forgery cases, run against the service.

**Unresolved decisions.**

- The service's language (Python or Rust).
- Whether agents may read the state folder directly or only through the service.
- How the human proof is held: the current passphrase, a hardware key, or the OS keychain.
- Install and upgrade with admin rights on each OS.

### A2. Runtime adapters: three responsibilities, explicit capabilities

**Reason.** The first draft had one adapter object doing everything and assumed every runtime maps to a
neutral `ToolCall`. The runtimes differ in failure semantics, trust and coverage. A neutral object that
drops those differences would hide gaps.

**Risk addressed.**

- A runtime is reported as guarded when its hook never runs, fails open, or misses a tool path.
- A security decision is made on a lossy translation of the payload.

**Design.**

- **Three components per runtime:**
  - `lifecycle`: detect the runtime and its version; launch a non-interactive session; stop it and its
    process tree; read the session result and usage.
  - `hooks`: parse the runtime's payload; produce the runtime's reply; declare the failure semantics.
  - `installer`: write the runtime's config and agent files; check trust and activation state; uninstall.
- **The raw payload is kept.**
  - The hook component passes the guard both a normalised `ToolCall` and the original payload, unchanged.
  - The guard logs the raw payload's hash with every decision.
  - Runtime-specific fields (Codex `updatedInput`, Gemini `tool_input` merge, Hermes `modify`) are mapped
    explicitly, never dropped.
  - A payload the adapter does not recognise is refused, not guessed.
- **Capabilities, each declared with a state and the version it was tested on:**
  - Mandatory, without which nu-sdlc refuses to run the runtime:
    - `launch`: non-interactive run with a prompt;
    - `stop`: the process tree can be stopped;
    - `exit_status`;
    - `session_registration` (A6).
  - Optional, whose absence lowers the guard level and is shown in `doctor`:
    - `pre_tool_hook.shell`, `pre_tool_hook.file_write`, `pre_tool_hook.patch`, `pre_tool_hook.mcp`,
      `pre_tool_hook.subagent`;
    - `hook_fail_closed`;
    - `model_select`;
    - `usage_report`;
    - `subagents`;
    - `skills`.
- **Hook state is checked at runtime, not only configured.** `doctor` and the start of each `run` show
  three separate facts per hook:
  - configured (the file is written);
  - active (trust and enable state allow it to run);
  - blocking (a canary refusal was seen).
- **A runtime whose hook is inactive runs with that hook marked `unsupported` for the session.**

**Dependencies.** Phase 0 contract ADR; A6.

**Acceptance criteria.**

- A capability manifest per runtime and version.
- The Claude integration moved behind the three components, with no behaviour change: the full suite and
  `scripts/adversarial.sh` pass unchanged.
- `doctor` shows configured, active and blocking per hook.

**Tests needed.**

- A payload fixture per runtime version, recorded from a real run, not hand-written.
- Unknown payload shape is refused.
- Each failure mode the runtime documents (timeout, crash, invalid output) is reproduced; the result
  matches the declared semantics.
- A canary refusal per tool path.

**Unresolved decisions.**

- Minimum supported version per runtime.
- How long an older runtime version stays supported.

### A3. Codex adapter

**Reason.** The first draft said PreToolUse covers Bash, edits and MCP. The docs add limits: hosted tools
are not covered, `write_stdin` is not re-checked, some tool paths opt out, and hook failure handling for
local hooks is not documented. The installed version (0.139.0) is older than the release the docs describe.

**Risk addressed.** A claim of equivalent coverage to Claude without evidence.

**Design.**

- Each tool path is a separate capability, tested on the exact version:
  - `pre_tool_hook.shell` (`Bash`);
  - unified exec, including `write_stdin`;
  - `pre_tool_hook.patch` (`apply_patch`);
  - `pre_tool_hook.file_write` (if any path other than `apply_patch` exists);
  - `pre_tool_hook.mcp`;
  - `pre_tool_hook.subagent` (`spawn_agent`, and whether a sub-agent's own calls reach the parent's hook).
- Hosted tools are recorded as `unsupported`.
- The installer checks hook trust state. A hook that needs `/hooks` review is reported inactive.
  nu-sdlc never passes `--dangerously-bypass-hook-trust`.

**Dependencies.** A2; Codex installed at a pinned version.

**Acceptance criteria.**

- Every capability above is in a known state for the pinned version, backed by a recorded fixture and a
  canary.
- Codex is not called supported until all mandatory capabilities pass and the optional ones are stated.

**Tests needed.**

- A canary per tool path.
- A hook that times out, a hook that crashes, and a hook with invalid JSON: record whether the call ran.
- A changed hook after trust.
- A spawned agent attempting a protected write.

**Unresolved decisions.**

- Pin the minimum version (0.139.0 installed; the docs describe later releases).

### A4. Gemini CLI adapter

**Reason.** Gemini hooks depend on folder trust and fingerprint trust, and they fail open on crash and on
invalid output. The docs conflict on the trust default. The product may be replaced by Antigravity CLI for
some users.

**Risk addressed.** A hook configured in `.gemini/settings.json` that never runs (untrusted folder, changed
fingerprint) or never blocks (crash), while nu-sdlc reports the runtime as guarded.

**Design.**

- The installer writes the hook. It then shows three states separately:
  - configured;
  - executed: the folder is trusted and the fingerprint accepted;
  - blocked: a canary deny is seen.
- Headless runs in an untrusted folder exit (`FatalUntrustedWorkspaceError`). nu-sdlc never passes
  `--skip-trust` and never sets `GEMINI_CLI_TRUST_WORKSPACE`. Trusting a folder is a human action.
- The guard always answers in a form the runtime treats as a decision, either exit 2 or valid deny JSON.
  It writes nothing else to stdout, because polluted stdout means allow.

**Dependencies.** A2; a decision on Gemini CLI vs Antigravity CLI.

**Acceptance criteria.** Same as A3, plus the trust states are shown in `doctor` and checked before each
run.

**Tests needed.**

- An untrusted folder: the hook does not run, and nu-sdlc refuses to start.
- A fingerprint change after `git pull`.
- A hook crash: the call proceeds, and nu-sdlc must notice and stop.
- A timeout, whose behaviour is undocumented: record it.
- Polluted stdout.

**Unresolved decisions.**

- Target Gemini CLI, Antigravity CLI, or both.
- Minimum version.

### A5. Hermes adapter

**Reason.** Plugin hooks fail closed and shell hooks fail open by default. Shell-hook consent trusts later
script edits silently. `execute_code` hides what runs.

**Risk addressed.**

- An adapter built on a shell hook without `fail_closed` lets calls through on any hook error.
- An edited hook script keeps its approval.
- `execute_code` bypasses path rules.

**Design.**

- Prefer a Python plugin hook, which fails closed, when the deployment allows enabling a plugin.
- Otherwise use a shell hook with `fail_closed: true`, and have `doctor` check that setting.
- The installed hook command embeds a content hash of the hook script, and the hook checks it on start.
  An edit then changes the command string, which needs fresh consent, or the hook refuses to run.
- `execute_code` is refused by default for nu-sdlc sessions. A human may allow it per repository, and
  `doctor` then shows the guard as partial.
- Unattended contexts (gateway, cron, `hermes acp`, CI) need the allowlist entry made by a human
  beforehand. nu-sdlc never sets `--accept-hooks`, `HERMES_ACCEPT_HOOKS` or `hooks_auto_accept`.

**Dependencies.** A2.

**Acceptance criteria.**

- Both hook kinds behave as documented on the pinned version.
- `execute_code` is refused unless allowed.
- An edited hook script is detected.

**Tests needed.**

- Plugin hook timeout and raise: blocked.
- Shell hook timeout, crash and invalid JSON, with and without `fail_closed`.
- An edited script.
- An `execute_code` call carrying a protected write.

**Unresolved decisions.**

- Whether plugins may be enabled in the owner's Hermes setups.

### A6. Session identity

**Reason.** Today `CLAUDECODE=1` decides whether a process is an agent. Any process can set or unset an
environment variable, and other runtimes set different ones or none.

**Risk addressed.**

- An agent unsets the variable and passes as a human.
- One agent session acts as another.
- A process with no session acts at all.

**Design.**

- **Explicit registration.** `nu-sdlc run`, or the adapter's launch, registers each session before it
  starts. The record holds:
  - session id;
  - runtime and version;
  - story and stage;
  - model;
  - the launching process id;
  - the start time.
- **Process correlation.** The service (A1), or until then the CLI, checks that a calling process is a
  descendant of a registered session's process tree, using the peer process id over the socket. The
  runtime's own session id from the hook payload is recorded with it.
- **Short-lived credentials.** Each session gets a credential:
  - bound to session, story and stage;
  - with an expiry;
  - passed through a file descriptor or a file readable only by the session, never on the command line.
  - It is revoked when the session ends.
- **No session means no write.** Once A1 exists, a call with no registered session is refused.
- **Human authorization is separate.** A human proof (A1) is never derived from, stored with, or
  delegable to a session credential. A human acting at a terminal is not a session.
- Environment variables stay only as hints for the friendly early refusal the CLI already gives.

**Dependencies.** A1 for enforcement; Phase 1 can register sessions and record them without enforcing.

**Acceptance criteria.**

- Every ledger event names its session.
- A process outside any registered tree is refused once enforcement is on.
- Unsetting `CLAUDECODE` changes nothing.

**Tests needed.**

- An unset variable.
- A forged session id; an expired credential; a credential copied to another process tree.
- A human action attempted with a session credential.

**Unresolved decisions.**

- Credential format: signed token or opaque handle.
- Process-tree checks on Windows (job objects).

### A7. Agent definitions: one canonical schema

**Reason.** Agent files are written for Claude today: `tools`, `maxTurns`, `mcpServers` and `Agent(...)`
grants. Other runtimes read other formats and lack some features.

**Risk addressed.**

- A definition installed on a runtime silently loses a restriction, for example a tool limit or a
  sub-agent grant.
- The agent then runs with more power than intended.

**Design.**

- **Canonical, runtime-neutral fields:**
  - `name`, `description`, `role`, `stage`;
  - `capabilities` (shell, read, write, network, mcp:<server>, spawn:<agent>);
  - `model_class`;
  - `max_turns`;
  - `skills`.
- **Per-runtime extensions** live under `runtime.<name>`.
- **Each adapter's installer maps each canonical field, or declares it unsupported.** An unsupported
  restriction stops installation, unless the definition marks it `optional`.
  - A capability limit that a runtime cannot enforce is never dropped silently.
- `nu-sdlc scan` checks every installed form against the canonical source.

**Dependencies.** A2.

**Acceptance criteria.**

- The 42 agents and 44 skills validate against the schema.
- Each runtime's installed form round-trips.
- Every unsupported field is listed per runtime.

**Tests needed.**

- A definition with a restriction a runtime cannot express: installation refused.
- Drift between source and installed form.

**Unresolved decisions.**

- Skill equivalents on runtimes without auto-loaded skills.

### A8. Orchestration in the CLI: a separate decision

**Reason.** The first draft moved orchestration into `nu-sdlc run` for runtimes without sub-agents. That
changes who decides what runs next, how failures are handled, and how many sessions a story costs. It is
an architecture change, not a porting detail.

**Risk addressed.** Losing the current, tested orchestration behaviour while porting:

- the main session as orchestrator;
- parallel specialists;
- retry and escalation.

**Design.**

- Write an ADR comparing two options:
  - (a) sub-agents inside one session, where the runtime supports them;
  - (b) the CLI starts one session per stage or specialist.
- Build a proof of concept of (b) on one quick-lane story, on Claude first, then on one other runtime.

**Dependencies.** A2, A6, A7.

**Acceptance criteria.**

- The ADR is accepted by the owner.
- The proof of concept completes a quick-lane story with the same gate result as the current path.
- Cost and duration are recorded for both.

**Tests needed.**

- A stage failure mid-run; a retry with model escalation; a parallel group.

**Unresolved decisions.** Whether (b) replaces (a) on Claude or only fills in where (a) is missing.

### A9. Windows platform

**Reason.** Locks fall back to no lock or to an import error, and the supervisor is bash. Process groups,
paths and shells differ.

**Risk addressed.**

- A broken ledger chain from unserialised writers.
- Orphaned agent processes.
- Wrong results from shell commands.

**Design.**

- A portable lock: `msvcrt.locking` or `LockFileEx` on Windows, `fcntl` elsewhere. No silent no-op on any
  platform: a missing lock primitive is an error.
- Atomic replacement with `os.replace`, with retries for Windows sharing violations.
- Process trees through job objects.
- `commands.*` run through an explicitly named shell per platform.

**Dependencies.** None for the lock; Phase 4 (the portable supervisor) for process trees.

**Acceptance criteria.** The full suite passes on Windows, plus the tests below.

**Tests needed (on Windows, and on macOS and Linux where the behaviour applies):**

- **Locking:** two and more processes contending; a lock holder killed.
- **Concurrent writers:** N writers appending to the ledger; the chain stays unbroken (the existing
  `test_concurrent_writers_keep_one_unbroken_chain`, run on Windows).
- **Atomic replacement:** a reader holds the file open while a writer replaces it; antivirus or indexer
  locks.
- **Process termination:** stopping a supervisor kills the whole tree; a timeout kills it; no zombie
  holds a lock.
- **Orphan recovery:** a crashed supervisor leaves leases and claims that expire and are taken over.
- **Paths:** backslashes, drive letters, UNC paths, long paths over 260 characters, case-insensitive
  collisions, reserved names (`CON`, `NUL`).
- **Unicode paths:** non-ASCII repository and story paths; normalisation (NFC and NFD) between macOS and
  Windows.
- **Git:** CRLF and `core.autocrlf`, file mode bits, symlinks, worktrees, hooks.
- **Shell execution:** `cmd`, PowerShell and Git Bash; quoting; exit codes; environment passing.
- **Filesystem limits:** sharing violations, read-only attributes, max path, network drives.

**Unresolved decisions.**

- The Windows test machine: a local VM, or a free runner. GitHub Actions is billing-blocked on the
  private repo.

### A10. Distribution

**Reason.** The system `python3` here is 3.9.6 [Fact: observed]. nu-sdlc needs Python 3.10 or later
(`requires-python = ">=3.10"` [Fact: code]), and agents on other runtimes may have no Python at all.

**Risk addressed.**

- The CLI or its hooks run on an unsupported interpreter.
- Hooks call a different `python3` than the CLI was installed with.

**Design.**

- **Supported range.** Python 3.10 to 3.13 are tested; 3.13 is the default. The lower bound stays as
  `requires-python`. The upper bound moves only after the suite passes on a new version.
- **Managed install with uv (0.11.1 on this machine [Fact: observed]).**
  - `uv tool install --python 3.13 nu-sdlc` installs into an isolated environment with a uv-managed
    interpreter. uv downloads that interpreter if it is missing.
  - `uv tool upgrade` upgrades it.
  - [Assumption] This works the same on Windows; checked in A9.
- **Hooks call one interpreter.** Hooks and the supervisor call the CLI by the absolute path of the
  installed entry point, never a bare `python3` from PATH. `doctor` reports the interpreter it runs on.
- **Binaries are optional.** PyInstaller or Nuitka builds per OS remain an optional future choice, made
  only if uv proves insufficient.

**Dependencies.** A9 for Windows.

**Acceptance criteria.** On clean macOS, Linux and Windows machines with no Python, `uv tool install`
then `nu-sdlc init` and `nu-sdlc doctor` work, and the hooks run on the same interpreter.

**Tests needed.**

- An install with no Python present.
- PATH containing an older `python3` first.
- An upgrade while a session holds a lock.

**Unresolved decisions.**

- Where the package is published (PyPI or a private index).

### A11. Testing strategy

**Reason.** The first draft implied the 2,759 tests could be turned into a language-neutral suite. Most of
them test internals and must stay as they are.

**Risk addressed.** Losing coverage, or promising a reuse that cannot happen.

**Design.**

- **Keep every existing Python test.** They remain the specification of this implementation.
- **Add black-box CLI compatibility tests incrementally,** in a separate folder:
  - they call `nu-sdlc` as a process and compare JSON output and exit codes;
  - each new runtime or platform feature adds its own;
  - each change to a CLI contract adds one.
- The black-box suite grows toward the CLI surface the runtimes use, not toward all 2,759 cases. Only that
  suite applies to another implementation.
- **Runtime tests** use payload fixtures recorded from real runs of a pinned version, plus live canary
  runs where the runtime is installed. Live runs cost money and need the owner's go-ahead, as evals do.

**Dependencies.** None to start.

**Acceptance criteria.**

- A black-box suite exists and runs in `validate.sh`.
- The existing suite is unchanged in count, or larger.

**Tests needed.** The black-box suite itself, run against the current Python CLI.

**Unresolved decisions.** None.

### A12. Readiness

**Reason.** Runtime and platform support needs its own evidence. Mixing it into the current criteria would
let a Claude-only pass look like multi-runtime support.

**Risk addressed.**

- Over-claiming support.
- Losing the history of the current score.

**Design.**

- **Existing dimensions and criteria stay as they are.** Historical totals stay on record: 54.4, 66.5,
  68.3, 68.9.
- **Add a separate dimension, "Runtimes and platforms",** scored on its own. It is reported next to the
  100-point total, not inside it, until the owner decides on a weighting. That keeps the total comparable
  over time.
- **Criteria:**
  - one per runtime and version (launch, stop, session registration, each hook path, failure semantics,
    agent-file install);
  - one per OS (suite, locks, concurrent writers, process trees, paths, install);
  - one for the state service (A1).
- **What each level needs:**
  - **Level 3:** compatibility tests on recorded fixtures pass.
  - **Level 4:** in addition, negative tests (refusals), adversarial tests (forged payloads, replay,
    impersonation) and bypass tests (opt-out tool paths, untrusted folders, fail-open errors,
    `execute_code`, `write_stdin`) pass on the named version.
  - **Sustained evidence** (level 5) as today.
- **A runtime is called supported only when all its mandatory capabilities reach level 4.**

**Dependencies.** A2.

**Acceptance criteria.**

- `readiness.json` gains the dimension, with a version bump.
- `scripts/readiness.py` prints it separately.
- The old totals are unchanged when recomputed.

**Tests needed.** A readiness test that the existing total does not move when the new dimension is added.

**Unresolved decisions.** Whether, and how, the new dimension ever joins the total.

## Roadmap

The intent of the original eight phases is kept. The order changes: contracts and the threat model come
first, and the state service before more runtimes, so each new integration lands on the security model
instead of being retrofitted. Sizes: S under 1 day, M 1 to 3 days, L 1 to 2 weeks.

| New phase | Was | Work | Size | Needs an owner decision |
|---|---|---|---|---|
| 0 | new | Contracts and threat model: ADRs for the adapter contract (A2), the state-service protocol and threat model (A1), session identity (A6), the agent schema (A7); the readiness dimension design (A12). Documents only. | M | Accept the ADRs |
| 1 | 1 | Adapter contract; Claude behind lifecycle, hooks and installer; capability manifest; session registration recorded (not enforced); black-box CLI suite started (A11) | M | No |
| 2 | 6 | State service (A1) and enforced session identity (A6) on macOS and Linux | L | Yes: machine setup, service language, human proof |
| 3 | 5 | Windows platform (A9): locks, process trees, paths, the test matrix | M | Test machine |
| 4 | 4 | Portable supervisor `nu-sdlc run` replacing `scripts/run.sh` (kept as a wrapper) | M | No |
| 5 | 2 | Runtime adapters, one at a time: Codex (A3), then Hermes (A5), then Gemini or Antigravity (A4); each pinned, fixtures recorded, canaries passing | M each | Minimum versions; Gemini vs Antigravity |
| 6 | 3 | Canonical agent schema (A7); orchestration ADR and proof of concept (A8) | M + M | Accept the orchestration ADR |
| 7 | 7 | Distribution through uv (A10); binaries optional | S | Package index |
| 8 | 8 | Language decision, made only on the black-box suite and the service's experience | — | Yes |

**If the owner defers phase 2,** phases 3 to 5 may go ahead. Every runtime then carries the label "no OS
layer: hook-only guard", and none can reach the readiness level for supported.

## Owner decisions

1. Accept the Phase 0 ADRs.
2. Machine setup for the state service: a dedicated user (sudo) on macOS and Linux, a service account on
   Windows.
3. The state service's language.
4. How the human proof is held.
5. Minimum versions for Codex and Hermes. Whether to target Gemini CLI, Antigravity CLI, or both.
6. Whether Hermes plugins may be enabled.
7. The Windows test machine.
8. The package index.
9. The orchestration ADR (A8).
10. Whether the runtime dimension ever joins the readiness total.

## Open questions

- Codex:
  - whether a local PreToolUse hook that times out or crashes fails open;
  - which tool paths opt out of hooks;
  - whether a sub-agent's tool calls reach the parent's hook;
  - how 0.139.0 differs from the documented release.
- Gemini:
  - the folder-trust default (the docs conflict);
  - timeout behaviour;
  - whether `hooksConfig.enabled` is the current key;
  - whether Antigravity CLI keeps the same hook model.
- Hermes:
  - whether `pre_tool_call` for `execute_code` carries the script body;
  - whether the documented behaviour matches v0.16.0.
- Windows:
  - whether unlocked concurrent appends actually break the chain (A9 tests).
- State service:
  - peer-credential support on every target OS version;
  - the upgrade path while sessions are running.

## Sources

Read 2026-12-11. Documentation only; no runtime behaviour was tested for this revision except where marked
[Fact: observed].

| Runtime | Version here | Official source | Notes |
|---|---|---|---|
| Codex CLI | 0.139.0 | [Hooks](https://learn.chatgpt.com/docs/hooks) (redirected from developers.openai.com), [config reference](https://learn.chatgpt.com/docs/config-file/config-reference), [changelog](https://learn.chatgpt.com/codex/changelog), schemas in [`codex-rs/hooks`](https://github.com/openai/codex/tree/main/codex-rs/hooks) | Config reference read only in part; schemas named but not read |
| Gemini CLI | not installed | [Hooks](https://geminicli.com/docs/hooks/), [hooks reference](https://geminicli.com/docs/hooks/reference/), [writing hooks](https://geminicli.com/docs/hooks/writing-hooks/), [configuration](https://geminicli.com/docs/reference/configuration/), [trusted folders](https://geminicli.com/docs/cli/trusted-folders/), [tools](https://geminicli.com/docs/reference/tools/) | Configuration page truncated; hook and trust keys read from a summary |
| Hermes Agent | v0.16.0 (2026.6.5) | [Event hooks](https://hermesagent.com/docs/user-guide/features/hooks), [observer hooks](https://hermesagent.com/docs/developer-guide/observer-hooks), [plugins](https://hermesagent.com/docs/user-guide/features/plugins) | Redirected (301) from hermes-agent.nousresearch.com; GitHub copy 404 |
| Claude Code | 2.1.332 | This repository's hooks and tests | Bash-path refusals observed in this session |

Third-party guides used for the first draft are no longer relied on for any claim above.
