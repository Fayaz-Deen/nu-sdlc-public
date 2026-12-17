<div align="center">
  <h1>nu-sdlc</h1>
  <p><strong>A gate-checked software delivery lifecycle that AI coding agents run, with you in control of the decisions that matter</strong></p>
  <p>
    <img src="https://img.shields.io/badge/python-3.10+%20·%20stdlib%20only-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+, stdlib only" />
    <img src="https://img.shields.io/badge/runs_on-Claude_Code%20·%20Codex%20·%20Cursor%20·%20Hermes-D97757.svg?style=for-the-badge" alt="Claude Code, Codex, Cursor, Hermes" />
  </p>
</div>

You type one line, `/nu-sdlc start "Let customers export invoices as CSV"`, and 42 specialist agents
interview you once, write the requirements and the design, split the work into stories, build, test,
review and release each one. They stop only for what an agent must not decide alone, and tell you with
a desktop popup when they do.

- **Agents work, code decides.** Only the `nu-sdlc` CLI writes delivery state, and it checks the evidence
  first: "tests pass" counts only if `nu-sdlc verify run` ran them on that commit.
- **You approve what matters,** with Touch ID or your passphrase. No agent can approve for you.
- **Everything leaves a trail:** an append-only, hash-chained ledger inside your repository.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/Fayaz-Deen/nu-sdlc-public/main/install.sh | bash
exec $SHELL -l
```

macOS or Linux, Python 3.10+ and git. Details and updates: [INSTALL.md](INSTALL.md).

## Set up a project (once)

```bash
cd your-project
nu-sdlc init --product your-project --agents-md   # --agents-md: also for Codex, Cursor, Hermes
nu-sdlc adopt --product your-project              # only for an existing codebase
nu-sdlc human enroll --name <you>                 # Touch ID / passphrase: you become the approver
git add AGENTS.md .claude nu-sdlc && git commit -m "Adopt nu-sdlc"
```

## Use it

Open Claude Code in the project and type:

| Command | For |
|---|---|
| `/nu-sdlc start "<request>"` | a feature; it picks the right depth itself |
| `/nu-sdlc quick "<request>"` | a small, clear change |
| `/nu-sdlc hotfix "<problem>"` | a production fix |
| `/nu-sdlc run` · `/nu-sdlc run --parallel 3` | continue all ready stories |
| `/nu-sdlc ticket US-…` | one specific story |
| `/nu-sdlc review-pr <PR>` | review a pull request |

Your Claude Code main session is an orchestrator: it hands each stage to the right specialist and runs
the CLI, and writes no code itself. Codex, Cursor and Hermes follow the same workflow through the
`AGENTS.md` block.

## When you are needed

The agent pauses that work, keeps going on everything else, and a popup appears with the project, the
task, why it needs you, the exact command and what it changes:

- **Approve & Execute** runs that exact command in a Terminal window, where you confirm with Touch ID.
  The agent resumes only after the CLI has verified your approval.
- **Remind Me Later** keeps it pending, with reminders.
- **Decline** records your "no"; the dependent work stays blocked.

The click itself never approves anything. See what is waiting at any time with `nu-sdlc attention list`,
or work through it in a terminal with `nu-sdlc attention centre`.

## How it works

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    subgraph REQ["Once per request"]
        A["Clarify<br/>(interview)"] --> B["BRD · PRD · FRD"] --> C["Architecture<br/>+ risk tier"] --> D["Stories"]
    end
    subgraph STORY["Per story, in parallel"]
        E["Design<br/>(UI only)"] --> F["Plan"] --> G["Build"] --> H["Verify<br/>tests · scans · review"] --> I["Release"]
    end
    D --> E
    I -.-> J["Observe<br/>(on demand)"]
```

14 stages in 7 phases, owned by 42 agents and 43 reusable knowledge modules. Each story gets a risk
tier: `autonomous`, `async-review` (an independent review) or `hard-gate` (your sign-off). Anything
touching auth, payments, personal data or shared contracts is never `autonomous`. The full picture,
with diagrams: [docs/GUIDE.md](docs/GUIDE.md).

## Everyday commands

| I want to… | Run |
|---|---|
| see where everything stands | `nu-sdlc status` |
| see what happens next | `nu-sdlc next` · `nu-sdlc plan` |
| see what waits for me | `nu-sdlc attention list` |
| sign off a hard-gate story | `nu-sdlc signoff US-…` |
| pause or resume all agent work | `nu-sdlc pause` · `nu-sdlc resume` |
| check the project's commands | `nu-sdlc profile show` |
| check the approval records | `nu-sdlc human audit` |

## Releases and upgrades

- **Releasing.** A story is Done only once it is merged: the integrator checks it with `--check`, merges,
  and runs the base-branch check, `verify base`, on the result. Deploying is yours; afterwards run
  `nu-sdlc release record --tag v1.4.0`. Never say a story was released or deployed unless `nu-sdlc status` prints `RELEASED`.
- **Measured paths.** git measures what every story actually changed; a change outside the area the
  story declared fails the gate.
- **Upgrading an existing repository.** Run `~/nu-sdlc/install.sh --update`, then `nu-sdlc init` in the
  project. Stories that are already Done stay valid.

## Security, honestly

The gate fails hand-written state, approvals need Touch ID or your passphrase, and reviewers can never
be the authors. Known limit: a process running as your own OS user can still append a forged approval
that only `nu-sdlc human audit` (or the approval centre's checkpoint check) catches; signed approvals and a
separate OS user for agents are the planned fix. Details:
[APPROVAL-INTEGRITY](docs/security/APPROVAL-INTEGRITY.md) ·
[AGENT-ENFORCEMENT](docs/security/AGENT-ENFORCEMENT.md) ·
[HUMAN-ATTENTION](docs/security/HUMAN-ATTENTION.md).

## Documentation

| Read | For |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | how it all works, in plain language, with diagrams |
| [docs/REFERENCE.md](docs/REFERENCE.md) | every command, rule, gate and design decision |
| [INSTALL.md](INSTALL.md) | install, update, uninstall |
| [docs/security/](docs/security/) | the trust model and its limits |
