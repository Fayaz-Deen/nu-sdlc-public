<div align="center">
  <h1>nu-sdlc reference</h1>
  <p><strong>An autonomous, gate-checked software delivery lifecycle for Claude Code</strong></p>
  <p>
    <a href="https://python.org"><img src="https://img.shields.io/badge/python-3.10+%20·%20stdlib%20only-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+, stdlib only" /></a>
    <a href="https://docs.claude.com/en/docs/claude-code"><img src="https://img.shields.io/badge/runs_on-Claude_Code-D97757.svg?style=for-the-badge" alt="Claude Code" /></a>
    <img src="https://img.shields.io/badge/tests-pytest-success.svg?style=for-the-badge" alt="tests" />
  </p>
</div>

One line in — `/nu-sdlc start "User authentication via OAuth"` — and 42 specialised Claude Code
subagents take it through an interview of the human, BRD, PRD, FRD, architecture tier, tickets,
implementation, verification and release across 14 stages. A human answers the interview once and
signs only the gates that need a human. Every id and every
state line is written by code, not by an agent, and a hook blocks the agent that tries.

> This is the full reference. Start with the [README](../README.md) and the [guide](GUIDE.md).
>
> **New here? Read [the guide](GUIDE.md) first.** It explains the idea, the architecture, the
> 7 phases and 14 stages, the paths (start, quick, hotfix…), the story lifecycle, the quality gates,
> who may do what, and how a team gets started, with diagrams throughout. This README is the full
> reference.

**Quick start**

```bash
curl -fsSL https://raw.githubusercontent.com/Fayaz-Deen/nu-sdlc-public/main/install.sh | bash   # once per machine
cd your-project && nu-sdlc init --product your-project      # add --agents-md for Codex, Hermes, Cursor
nu-sdlc human enroll --name <you>                           # in your own terminal: Touch ID / passphrase
git add .claude nu-sdlc && git commit -m "Adopt nu-sdlc"
```

Then, in Claude Code opened in that folder: `/nu-sdlc start "<one-line request>"`.

---

## Table of contents

1. [How it works](#how-it-works)
2. [Architecture](#architecture)
3. [Repository layout](#repository-layout)
4. [The pipeline](#the-pipeline)
5. [The autonomy layer](#the-autonomy-layer) — memory · hooks · scan · triggers
6. [Getting started](#getting-started)
7. [CLI reference](#cli-reference)
8. [Agents](#agents)
9. [Operating rules](#operating-rules)
10. [Testing and quality gates](#testing-and-quality-gates)
11. [Working in this repository](#working-in-this-repository)
12. [Status and roadmap](#status-and-roadmap)

---

## How it works

### The system in four pictures

**1. Who does what.** Agents do the work; the CLI decides state. A human's commands go straight to
the CLI, which asks for the passphrase at a terminal.

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TD
    H["Human<br/>terminal, passphrase"]:::human --> M["Main session<br/>orchestrator"]:::agent
    M --> A["Stage agents<br/>42 specialists"]:::agent
    G["Guard hook<br/>blocks unsafe calls"]:::human -.->|"checks every tool call"| A
    A -->|"nu-sdlc commands"| C["nu-sdlc CLI<br/>decides all state"]:::core
    H -->|"human-only commands"| C
    A -->|"code on a story branch"| R["Product repo<br/>code and branches"]:::core
    C --> S["Story files<br/>stories and reviews"]:::core
    C --> L["Ledger<br/>append-only events"]:::core
    C -->|"reads git"| R
    classDef human fill:#FAECE7,stroke:#993C1D,color:#712B13
    classDef agent fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef core fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
```

**2. The stages.** Phase 1 runs once per request. Stages 07 to 12 run for each story. Stage 13 runs
on demand.

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TD
    subgraph P1["Phase 1, once per request"]
        direction LR
        RQ["Request<br/>one line"]:::core --> S01["01 Clarify<br/>human interview"]:::human
        S01 --> S02["02-04 Docs<br/>BRD, PRD, FRD"]:::agent
        S02 --> S05["05-06 Design<br/>tiers, tickets"]:::agent
    end
    subgraph P2["Per story, build and verify"]
        direction LR
        S07["07 Design<br/>only with UI"]:::agent --> S08["08-09 Plan<br/>paths, security"]:::agent
        S08 --> S10["10 Build<br/>on story branch"]:::agent
        S10 --> S11["11 Verify<br/>floor, review"]:::agent
    end
    subgraph P3["Per story, release"]
        direction LR
        S12["12 Release<br/>gate, merge"]:::agent --> D["Done<br/>merge on record"]:::core
        D -.-> S13["13 Observe<br/>on demand"]:::agent
    end
    P1 --> P2
    P2 --> P3
    classDef human fill:#FAECE7,stroke:#993C1D,color:#712B13
    classDef agent fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef core fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
```

**3. The loop.** `nu-sdlc next` picks a story and its stage, an agent works, the CLI checks the
result from evidence. A pass moves the story on; a failure is routed, retried within the stage's
limit, and then stops for a human while other stories go on.

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TD
    N["nu-sdlc next<br/>picks story and stage"]:::core --> W["Stage agent works<br/>logs started, then result"]:::agent
    W --> K{"CLI checks result<br/>floor, verify, gate"}:::core
    K -->|"pass"| NS["Next stage<br/>until Done"]:::core
    NS --> N
    K -->|"fail"| RT["nu-sdlc route<br/>counts the attempt"]:::core
    RT -->|"retry or reassess"| W
    RT -->|"out of retries"| B["Blocked<br/>decision deferred"]:::human
    B -->|"a human resolves it"| N
    classDef human fill:#FAECE7,stroke:#993C1D,color:#712B13
    classDef agent fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef core fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
```

**4. The developer and QA fix loop.** Inside the loop above, this is what Stages 10 and 11 do for
one story. QA fails the story with a finding, the developer fixes only what failed, and QA checks
again. A story reaches release only after QA passes. After 3 fix rounds without a pass the story is
Blocked and a human decides; before the last round `nu-code-reviewer` diagnoses the cause first.

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    DEV["10 Dev builds<br/>code on story branch"]:::agent --> QA{"11 QA checks<br/>floor, criteria, review"}:::qa
    QA -->|"pass"| REL["12 Release<br/>only after QA pass"]:::core
    QA -->|"fail"| F["QA reports finding<br/>review says fail"]:::qa
    F --> FIX["Dev fixes it<br/>only what failed"]:::agent
    FIX --> QA
    F -->|"after 3 fix rounds"| BL["Blocked<br/>a human decides"]:::human
    classDef human fill:#FAECE7,stroke:#993C1D,color:#712B13
    classDef agent fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef qa fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef core fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
```

The detailed wiring (registry, hooks, gate) is in [Architecture](#architecture) below.

### Three responsibilities

Three responsibilities, kept strictly apart and enforced in code:

| Who | Does | Never does |
|---|---|---|
| **Scripts** (`nu_sdlc/`) | Allocate ids. Own every `Status:`, `Verified:` and `Operator-Signoff:` line. Keep the index. Execute acceptance criteria. Run the gate. Keep the event ledger. | Write prose or product code. |
| **Agents** (`agents/nu-*.md`) | Write the BRD/PRD/FRD, assign the tier, break down tickets, write and review code, run the CLI to move state. | Hand-write an id or a state line. A `PreToolUse` hook blocks the attempt. |
| **Humans** | Answer the Stage 01 interview. Answer deferred decisions in batch. Sign hard-gate releases with an `Operator-Signoff:` line. | Author the BRD/PRD/FRD by hand or hand off between stages. After the interview, the default path never waits. |

There is **no daemon**. Autonomy comes from four things that outlive any single session: a
persistent event ledger, native Claude Code hooks installed into every product repo, deterministic
checks inside the gate, and a loop whose *decisions* — which story next, retry or stop, who signs —
are made by the CLI, not by the model.

**Humans drive.** An agent cannot resolve a decision, mark a manual acceptance criterion, sign a
release, pause or resume the loop, abandon a story, loosen a tier, edit its own hooks or
definitions, force-push, or delete the workspace. Those are blocked at the tool call, before they happen — see
[Humans drive](#humans-drive). One narrow exception: `nu-decision-maker` may answer a deferred
decision with `nu-sdlc decision decide`, only when a written basis exists (an interview answer
`<EP-id>#Q<nn>`, or a file under `business-context/` or `architecture-principles/`). With no
basis, the decision waits for a human.

---

## Architecture

```mermaid
graph TD
    A["One-line request<br/>/nu-sdlc start &quot;...&quot;"] --> S["skills/nu-sdlc-workflow<br/>22 stage prompts"]
    S -->|"stage-registry.json<br/>owner · specialist_routing · triggers.on_fail"| AG["agents/nu-*.md<br/>42 Claude Code subagents"]
    AG -->|"python3 -m nu_sdlc<br/>new · transition · verify · decision · log"| CORE[("nu_sdlc core, nu-sdlc/ state<br/>epics · stories · reviews<br/>.ledger/events.jsonl")]
    CORE -->|"nu-sdlc status"| H1["SessionStart hook"]
    H1 -.->|"injected as context"| AG
    AG -.->|"Bash · Edit · Write · MultiEdit · NotebookEdit · MCP tools"| H2{"PreToolUse hook"}
    H2 -->|"hand-written id / state line,<br/>or edit to a CLI-owned file"| X["blocked · exit 2"]
    H2 -->|"anything else"| OK["allowed"]
    CORE --> G["nu-sdlc gate<br/>invariants + scan"]
    G -->|"hard-gate tier"| HUMAN["human Operator-Signoff"]
    HUMAN --> R["nu-sdlc gate --release"]
    CORE -->|"nu-sdlc history --summary"| EM["nu-engineering-manager<br/>cycle time · rework rate"]
```

### Layers

| Layer | Where | Guarantees |
|---|---|---|
| **Orchestration** | `skills/enterprise-skills/nu-sdlc-workflow/` + `agents/_contracts/stage-registry.json` | Which agent owns each stage; which specialists it may route to (`specialist_routing`); who is re-invoked when a stage's `nu-sdlc` command fails (`triggers.on_fail`). The JSON is the single source of truth — agent files point at it instead of keeping copies. |
| **Agents** | `agents/nu-*.md` | 42 flat Claude Code subagents. Each declares its tools, inputs, outputs, and the specific `AGENTS.md` rule and `nu-sdlc` command it is responsible for. |
| **State core** | `nu_sdlc/` | Ids, status transitions with invariants, `Verify:` execution, tier monotonicity, deferred decisions, the index, the gate. Python 3.10+, zero runtime dependencies. |
| **Memory** | `nu_sdlc/memory.py` → `nu-sdlc log`, `nu-sdlc history` | Append-only JSONL event ledger under `nu-sdlc/.ledger/`. Backs real cycle-time and rework-rate numbers. Survives sessions. |
| **Hooks** | `nu_sdlc/hooks.py` → `.claude/settings.json`, installed by `nu-sdlc init` | `SessionStart` injects `nu-sdlc status`; `SessionEnd` closes the session event; `PreToolUse` blocks hand-written state and edits to CLI-owned files. |
| **Scan** | `nu_sdlc/scan.py` → `nu-sdlc scan`, also inside `nu-sdlc gate` | Agent tool grants cover their declared outputs; no state line outside a state root; no secret pattern in tracked files. Deterministic, git-scoped, tested. |
| **Loop** | `nu_sdlc/loop.py` → `nu-sdlc next`, `nu-sdlc plan`, `nu-sdlc agents`, `nu-sdlc route`, `nu-sdlc pause`/`resume`, `nu-sdlc signoff` | Which story next (dependencies, blocks, open decisions, unsigned hard-gates all respected), and the session limit the CLI counts; `plan`: what can run now, what waits and why, which stories may run together; `agents`: each agent's tools, skills, seat and stages; bounded retry, a reassess before the last retry, then Blocked + a deferred decision; the human's kill switch and sign-off. |
| **Interview** | `nu_sdlc/interview.py` → `nu-sdlc interview` | The Stage 01 answers of the human, the eight areas, the read-back and the close. Stage 02 does not start while an interview is open. |
| **Parallel** | `nu_sdlc/claims.py`, `nu_sdlc/locks.py` → `nu-sdlc next --parallel`, `nu-sdlc release-claim`, `nu-sdlc merge-lock` | Several stories in work at once: a claim per story, one merge at a time. |
| **Install** | `nu_sdlc/install.py` → `nu-sdlc init` / `nu-sdlc install` | Copies the 42 agents, the workflow skill, the knowledge skills, the stage registry and the hooks into a product repo — where Claude Code actually looks for them. |
| **Context** | `business-context/`, `architecture-principles/`, `seats/`, `AGENTS.md` | What agents ground PRDs in, cite in designs, and the nine operating rules. |

---

## Repository layout

```
nu-sdlc/                        ← this repo: HOW agents think (Layer 1). No application code.
├── nu_sdlc/                         # nu-core — stdlib Python, decides state
│   ├── cli.py                     #   python3 -m nu_sdlc <command>
│   ├── artifacts.py               #   epics / stories / reviews: parse, create, set fields
│   ├── ids.py · index.py          #   id allocation; INDEX.md regenerated from the files
│   ├── status.py · tier.py        #   transition invariants; tier monotonicity + ledger
│   ├── verify.py · gate.py        #   run Verify: lines; every invariant, one exit code
│   ├── decisions.py               #   defer / list / decide (with a basis) / resolve decisions
│   ├── interview.py               #   the Stage 01 interview: record / cover / show / status / confirm / close
│   ├── memory.py                  #   event ledger: log, history, cycle time, rework rate
│   ├── loop.py                    #   next / route / pause / resume / signoff -- the deterministic loop
│   ├── claims.py · locks.py       #   parallel run: story claims; the merge lock
│   ├── install.py                 #   agents + skills + registry + hooks into a product repo
│   ├── scan.py                    #   deterministic agent-contract / state-line / secret checks
│   ├── hooks.py                   #   canonical Claude Code hooks + idempotent installer
│   ├── profile.py · gitio.py      #   repo profile: commands, base branch, integration; the git calls the delivery commands share
│   ├── floor.py                   #   verify floor: checks, secrets and test guard on the story's commit
│   ├── branch.py · pr.py          #   the story branch; pull request preview / open / sync
│   ├── human.py                   #   the human-only boundary: a passphrase typed at a terminal, per action
│   ├── _hooks/block_handwritten_state.py   # the PreToolUse hook itself
│   └── tests/                     #   pytest -- state core, ledger, loop, install, scan, hooks, prompt lints
├── agents/
│   ├── nu-*.md                 # 42 subagents (Claude Code native format)
│   ├── _contracts/stage-registry.json      # stage → owner, specialist_routing, triggers
│   ├── _contracts/WORKSPACE-CONVENTION.md
│   ├── _templates/                # brd / prd / frd / one-pager templates
│   └── _docs/                     # audit + requirements, decision records
├── skills/enterprise-skills/
│   ├── nu-sdlc-workflow/       # the orchestration skill: SKILL.md + stages/00..13, discover, hotfix, quick, maintain, run-parallel
│   └── nu-skill-*/             # 43 knowledge modules (EARS, INVEST, TDD, STRIDE, …)
├── evals/                         # eval cases, the sample app they run on, the runner (run by hand)
├── .github/workflows/ci.yml       # the suite in parallel shards, then scan, gate and validate.sh
├── business-context/              # per-product / per-engagement rules agents ground in
├── architecture-principles/       # normative, engagement-agnostic constraints
├── seats/                         # five seat cards: engineering, qa, product, architect, security
├── AGENTS.md                      # the nine operating rules
├── CLAUDE.md                      # content rules for this repo
├── .claude/settings.json          # this repo's own hooks (generated by nu-sdlc hooks install)
└── pyproject.toml                 # pip install -e .  → `nu_sdlc` importable, `nu-sdlc` on PATH

your-product/                      ← any product repo (Layer 2). Delivery state lives here.
├── nu-sdlc/                    # created by `nu-sdlc init` — written only by python3 -m nu_sdlc
│   ├── epics/ · stories/ · reviews/ · pr/
│   ├── .ledger/events.jsonl · tier-ledger.json · paused.json
│   ├── decisions.jsonl · config.json · INDEX.md · stage-registry.json
├── .claude/settings.json          # hooks, installed by `nu-sdlc init`
├── .claude/agents/nu-*.md      # the 42 agents, copied by `nu-sdlc init`
├── .claude/architecture-principles/  # the principles, copied by `nu-sdlc init`; the repo's own
│                                     #   architecture-principles/<file>.md wins when it exists
└── .claude/skills/                # nu-sdlc/ (the workflow) and nu-skill-*/, copied by `nu-sdlc init`
```

---

## The pipeline

Seven phases, fourteen stages. In the full pipeline Stage 01 always runs: it is an interview of the
human. Stages 02–06
then run back to back with no manual document authoring; 07–12 run per ticket, gated only where
the tier `nu-architect` assigned requires a human; 13 runs on demand and a finding is deferred to
a human.

| Phase | Stages | Owner |
|---|---|---|
| 0 Adoption (existing code only) | 00 Adopt — `nu-sdlc adopt` + as-is documents; in-flight work first | `nu-architect`, `nu-business-analyst`, `nu-technical-writer` |
| 1 Planning & Requirements | 01 Clarify (the interview, always run) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | `nu-interviewer`, `nu-prd-creator` (+ `nu-business-analyst`), `nu-architect` (+ `nu-security-architect`, `nu-compliance-reviewer`, `nu-tech-lead`, `nu-product-manager`, `nu-estimator`) |
| 2 Design | 07 Design (UI tickets only) | `nu-ux-researcher`, `nu-ui-designer`, `nu-accessibility-engineer` |
| 3 Development | 08 Dependencies → 09 Planning → 10 Implementation | `nu-architect`, `nu-tech-lead`, `nu-developer` → one specialist engineer (including devops, cloud, data, dependency upgrades and content) |
| 4 Testing & Security | 11 Verification | `nu-qa-reviewer` → code-reviewer (always) / qa-automation / appsec / pentest / performance / accessibility / api-contract / environment / compliance |
| 5 Release | 12 Release | `nu-release-agent` → release-manager / technical-writer / finops; `nu-integrator` merges when `integration: local` |
| 6 Operations | 13 Observe (on demand) | `nu-sre-engineer`, `nu-secops-analyst`, `nu-data-engineer`, `nu-performance-engineer`, `nu-finops-engineer`, `nu-incident-commander` |

The main session is an orchestrator: it starts the owning agents (independent ones in one message),
checks what they return and runs the `nu-sdlc` commands; it writes no document or code itself and
only talks to the human. It runs `nu-sdlc plan` at the start of `run` and `run --parallel` and
after any stop, to see what waits and why. After `quick`, or `start` in the quick lane, it
continues as `run --parallel 3` when `nu-sdlc plan` puts more than one Ready story in one
`parallel_groups` entry (no `Depends-On` between them, `Blast-Radius` lists that do not overlap);
after Stage 06 of the full pipeline it continues as plain `run`. At the end of a run it reports
the state `nu-sdlc status` prints, and never says a story was released or deployed unless a
release command confirmed it.

### Stage 01 — the interview

`nu-interviewer` proposes the questions; the main session asks the human one question per message
and records each answer with `nu-sdlc interview record`. The interview covers eight areas (users,
scope, data, security, quality, success, constraints, out-of-scope) and stops at 40 answers at
most. An area a `business-context/` file already answers is marked with `nu-sdlc interview cover`.
The human reads the answers back and confirms them, then `nu-sdlc interview close` runs. Stage 02
starts only when `nu-sdlc interview status <EP-id>` prints `closed`. A hotfix or quick epic prints `exempt`
and never enters Stages 02 to 06.

### Other workflows

| Command | Owner | What it does |
|---|---|---|
| `/nu-sdlc discover "<idea>"` | `nu-product-manager`, with `nu-market-researcher` and `nu-estimator` | From an idea to two or three sized options in a one-pager. Ends in one deferred decision that a human resolves. Writes no BRD and opens no story. |
| `/nu-sdlc hotfix "<problem>"` | `nu-incident-commander` | A production problem on the short path: an epic with `Origin: hotfix`, exempt from the interview, at most 4 triage questions (one per message), one story. The fix story skips Stages 02 to 09 and enters at Stage 10; the root-cause story opened after release enters at Stage 08. The tier is never below `async-review`, so `nu-security-architect` always reviews the fix. |
| `/nu-sdlc quick "<request>"` | `nu-prd-creator` | A small request on the short path: an epic with `Origin: quick`, exempt from the interview, at most 4 questions, at most 3 stories. Skips Stages 02 to 06, 08 and 09; Stage 07 runs for a story with a UI surface. The tier is never below `async-review` (the CLI refuses it, and a fourth story), and a story that touches personal data opens at `hard-gate`. Its answers are not a basis for `decision decide`. `start` runs the same fit check first and takes the quick lane by itself when every line holds; `start --full "<request>"` forces the full pipeline. After pulling this change run `nu-sdlc install --user` and `nu-sdlc install` in each product repo, or `nu-sdlc routing quick` is unknown there. |
| `/nu-sdlc maintain` | `nu-dependency-engineer` | Lists outdated and vulnerable dependencies and opens one upgrade story per dependency group. The `run` loop does the upgrades. |
| `/nu-sdlc run --parallel N` | the main session | The `run` loop with up to N stories in work at once. See [Parallel run](#parallel-run). |

### Autonomy tiers

`nu-architect` assigns one of three tiers at Stage 05; a tier may later **tighten**, never loosen
(`nu-sdlc tier-gate` enforces it):

| Tier | Ships when |
|---|---|
| `autonomous` | Acceptance criteria pass. No human touch. |
| `async-review` | A code review by a seat other than the author's exists and passes (`nu-sdlc review request`, then `nu-sdlc new review`; the author's seats come from the ledger's Stage 10 work). |
| `hard-gate` | The above **and** a human-written `Operator-Signoff: <name> <date>` line in a review. |

Anything touching auth, payments, PII or a shared contract is never `autonomous`.

### Every state change is a CLI call

| Stage | Command |
|---|---|
| 01 | `nu-sdlc interview record EP-… --area <area> --q "..." --a "..."` · `nu-sdlc interview cover` · `nu-sdlc interview confirm EP-… --by <human>` · `nu-sdlc interview close EP-…` |
| 06 | `nu-sdlc new epic "..."` · `nu-sdlc new story "..." --epic EP-… --tier <tier> --ac "..." --verify "shell <cmd>"` |
| 08 | `nu-sdlc depends US-… --on US-…` · `nu-sdlc tier US-… <tier>` if tightening |
| 09 | `nu-sdlc field US-… Blast-Radius "<paths>"` · after its review `nu-sdlc review request US-… --kind security --by nu-architect` and `nu-sdlc new review "..." --kind security --story US-… --reviewer nu-security-architect --findings-file <path>` · `nu-sdlc transition US-… Ready` — fails unless every AC has a `Verify:` line, and at async-review or above without a security review on record (AGENTS.md rule 3) |
| 10 | `nu-sdlc branch start US-…` · `nu-sdlc transition US-… "In Progress"` · a judgment call → `nu-sdlc decision defer US-… "question" --option a --option b`, and work continues |
| 11 | `nu-sdlc verify floor US-…` first → `nu-sdlc verify run US-…` → `nu-sdlc review request US-… --kind code --by nu-qa-reviewer` → `nu-sdlc new review "..." --story US-… --reviewer nu-code-reviewer --body "<findings>"` (a findings table or `No findings.`, and a `Checked:` line; an open row makes it fail; the reviewer's seat may not be one that did Stage 10 work) → `nu-sdlc transition US-… Verified` |
| 12 | on the story's branch: `nu-sdlc verify floor US-…` → `nu-sdlc gate --release --story US-…` → `nu-sdlc pr preview US-…` → `nu-integrator` checks with `--check`, merges and runs `nu-sdlc verify base`, then `nu-sdlc transition US-… Done` (`integration: local`, in a serial run too; refused until the verified commit is in the base branch), or stop until the pull request is merged (`integration: pr`; a human runs `nu-sdlc pr open`); hard-gate stops until a human runs `nu-sdlc signoff` |
| every stage | `nu-sdlc log <stage> <agent> <id> started\|ok\|fail\|deferred` · on failure `nu-sdlc route <stage> US-…` · `nu-sdlc gate` before each commit · `nu-sdlc routing <stage>` prints the stage's owner, its specialists and where a failure goes (a read of the registry) |

---

## The autonomy layer

### The loop — `nu-sdlc next` and `nu-sdlc route`

The orchestrating skill is prose executed by a model. The decisions inside the loop are not:

```
/nu-sdlc run
  nu-sdlc plan              → what can run now, what waits and why (at the start and after any stop)
  loop:
    nu-sdlc next            → exit 0: work this story · 3: awaiting a human or `session-limit` · 4: all done · 5: paused
    Stage 07 (if UI) → 08 → 09 → 10 → 11 → 12, each stage its own prompt with its own CLI calls
  stop when `nu-sdlc next` says so
```

`nu-sdlc next` walks stories in id order (ids are time-sortable) and returns the first that is
workable: not Done, not Blocked, no open decision, every `Depends-On` story Done, and — for a
`Verified` hard-gate story — already signed. Everything it skipped for a human is listed in the
stop report; an entry may name an `epic`, whose open decision holds every story of that epic. The
CLI counts the stories it hands out in a session and stops with exit 3 and reason `session-limit`
at `max_stories_per_run` (`config.json`, 0 for no limit); the session does not count. A story
returned with `"stale": true` was left at `started` by a run that died: the session resumes inside
that stage. With no state folder `next` exits 1, an error, never "all done".

`nu-sdlc route <stage> <story>` is called when a stage's command fails. It logs the failure, then
either says `retry` with the agent from `triggers[stage].on_fail` (while attempts ≤ `max_retries`:
2 for implementation, 3 for verification, 1 elsewhere), or says `exhausted`, moves the story to
`Blocked`, and defers a decision to a human with three options. Before the last retry of Stages 10
and 11 it says `reassess` with `agent` and `then`: the session starts `agent` (`nu-tech-lead` at
Stage 10, `nu-code-reviewer` at Stage 11) to diagnose, read-only, then re-invokes `then` with its
findings; a reassess is not an extra attempt. The last retry of Stages 10 and 11 also names
`model` (the trigger's `escalate_model`, `opus`): the session starts the retrying agent on that model,
since the same model already failed the earlier attempts. When the human's answer to an exhausted story is to
abandon it, a human runs the transition to `Abandoned`. The count and the bound live in the ledger
and the registry — an agent never retries on its own count.

### Parallel run

`/nu-sdlc run --parallel N` works up to N stories at the same time, each through the same stages
and checks.

- `nu-sdlc plan` shows which stories may run together (`parallel_groups`): no `Depends-On`
  between them and paths that do not overlap. Only those start together.
- **Measured paths.** A story's paths are its `Blast-Radius` plus what git measures on every call:
  the committed changes from the merge base of the base branch and the story's branch (renames
  with both names, deletions), plus the staged, unstaged and untracked files of the worktree on
  that branch. Nothing is stored. A story whose changes cannot be measured (no `branch start` on
  record once it is In Progress, a shallow clone, a detached worktree, a start commit not behind
  the branch) runs alone, and so does one with a declared or measured path in `not_quick_paths`;
  `plan` says why in `runs_alone`. When two running stories turn out to change the same paths, the
  one whose branch started first goes on; the other waits in `plan` and its floor fails until the
  first is merged and it is rebased. A measured path the `Blast-Radius` does not cover is reported
  by the floor and refused by `gate --release --story` and the move to Done until `nu-architect`
  widens the declaration with `nu-sdlc field` (`release_paths` and test files, added, changed or
  deleted, are exempt). Widening is an agent's act, logged in the ledger, not a human's: `field`
  refuses an entry that covers the whole repository or starts with a wildcard (`*`, `.`, `*.py`),
  the guard refuses a hand edit of the field, and the gate reports such an entry on an open story.
  A story whose branch holds no change of its own (nothing, or only `release_paths` while it
  declares more) cannot be released or moved to Done. In a git repository a story moves to In
  Progress, Verified or Done only after `nu-sdlc branch start`.
- **What the path checks do not prove.** They catch a branch with nothing of its own; they do not
  prove that the story's work is on its branch. One small change on the branch plus the real work
  written to the base branch outside the pipeline still gets through, and so does a story's branch
  merged into the base branch by hand before it was finished (the paths of the early part are no
  longer measured). Both are writes to the base branch outside the pipeline, which git cannot tell
  from a human's. The guard refuses an agent's `git merge`, or `git pull` of a local ref, onto the
  base branch unless it names a story's branch whose `gate --release --story <US-id> --check` is
  clean; a command that also switches branches, runs `cd`, a subshell or git elsewhere is judged as
  if on the base branch. It also refuses any other git command that rewrites the base branch:
  `rebase`, `cherry-pick` or a moving `reset` where the base branch is checked out (judged at the
  working folder, a leading `cd <path> &&`, or `-C <path>`; a place it cannot tell counts as the base),
  and anywhere a `rebase` that names the base as its branch, `update-ref` of it (`--stdin` too),
  `branch -f/-m/-M/-c/-C`, `checkout -B`, `switch -C` or a `fetch <src> <ref>:<base>` that writes it.
  A story branch, in its worktree or by `-C`, is rebased and reset freely. A seatbelt: a plain commit
  on the base branch, a git call inside `$(...)`, or a script still moves it unread;
  `nu-sdlc verify base` and the repo-wide `gate --release` still run on the result. `.claude/` and the state folder are never measured. Ignored files are
  outside the measured set.
- `nu-sdlc next --parallel N --claimant <name>` returns up to N stories that do not depend on each
  other and claims each for `<name>`. Exit 6 means every workable story is already claimed. The
  name stays the same across sessions (for example `run-<EP-id>`), so a restart gets its own
  claims back.
- One git worktree per story, outside the main checkout. Each coordinator runs its `nu-sdlc` calls
  with the variable `NU_SDLC_STATE=<main>/nu-sdlc`, so there is one state folder.
- With `integration: local`, `nu-integrator` checks with `nu-sdlc gate --release --story <US-id>
  --check` that the release gate passed on the story's current branch tip (it never runs the gate
  from the main checkout), merges one story at a time into the base branch in the local repo,
  under `nu-sdlc merge-lock acquire|release --by <name>`, then runs the repo's test command on the
  base branch with `nu-sdlc verify base`. It never resolves a conflict itself: it reports the files, the
  session routes the story back to Stage 10 and the developer rebases. A failing test command
  after a merge is deferred to a human; no agent reverts a merge.
- `nu-sdlc release-claim <US-id> --claimant <name>` frees a story when its coordinator has
  returned; it refuses a claim another claimant holds.
- Nobody pushes. Pushing and opening a pull request stay a human's acts.

### Unattended supervisor — `scripts/run.sh`

`scripts/run.sh` runs the loop without a person at the keyboard. It asks
`nu-sdlc next --parallel N --claimant <run-id>` for work and starts one headless session per
hand-out: `claude -p "/nu-sdlc run <story ids>" --permission-mode acceptEdits --permission-prompts none
--allowedTools Bash,Read,Write,Edit,Glob,Grep,Agent,Skill --setting-sources project --output-format
stream-json --verbose`, with a new session id each time. Nobody answers a permission prompt in a
headless run, so the tools are allowed up front (`NU_SDLC_ALLOWED_TOOLS` changes the list) and the
project's own guard hook decides what a call may do; without the list every `nu-sdlc` Bash call
waits for an approval that never comes and the run does nothing. It stops when `next` exits 3 (awaiting a
human, including "no human is enrolled"), 4 (all done), 5 (paused) or fails. On exit 6 (all
claimed) it waits and asks again. It keeps the NU-AURA supervisor's safety parts: one supervisor per
repo (pid lock), a stop file, a back-off and a stop after 5 runs in a row that die within 2 minutes,
a fallback model when the default model hits its usage limit, and a bounded sleep when both are
refused. `NU_SDLC_MAX_RUNS` (default 40) bounds the sessions. Each session runs in a process group of
its own: it is stopped at `NU_SDLC_SESSION_TIMEOUT` seconds (default 7200; logged, exit 124) and when the
supervisor is stopped with SIGTERM or Ctrl-C (a SIGKILL of the supervisor cannot be caught). The session
runs on the model `next` names for its stories' class (`models.*` in the profile), else the default.

```bash
nohup bash ~/nu-sdlc/scripts/run.sh > /dev/null 2>&1 &   # start, in the product repo, after you enrolled
touch nu-sdlc/.ledger/supervisor/stop                      # stop (or `nu-sdlc pause`)
tail -f nu-sdlc/.ledger/supervisor/supervisor.log          # one line per launch and exit
```

Settings are environment variables listed at the top of the script (`NU_SDLC_PARALLEL`,
`NU_SDLC_RUN_ID`, `NU_SDLC_PERMISSION_MODE`, `NU_SDLC_FALLBACK_MODEL`, ...). `bypassPermissions` is
used only when you set `NU_SDLC_PERMISSION_MODE` yourself. `NU_SDLC_MAX_BUDGET_USD` caps each
session with `--max-budget-usd`. The logs and the stop file sit in
`nu-sdlc/.ledger/supervisor/`, which git ignores and agents cannot write. **Supervised mode only:**
until the trust boundary below runs the CLI as its own OS user, start it yourself and watch it; it
does not make an unattended run safe on its own.

**Notifications (opt-in).** The supervisor only logs unless you set `NU_SDLC_NOTIFY` in the
environment you start it from: a command it runs with two more arguments, the event and a one-line
message. Events: `awaiting_human` (`next` exit 3, with its reason), `done` (4), `paused` (5),
`failed` (`next` failed, or 5 runs in a row died fast), `stopped` (stop file, or `NU_SDLC_MAX_RUNS`
reached), each once when the loop ends; and `usage_limit` each time it sleeps at a usage limit. The
setting is split like a shell would split it (quotes kept, nothing expanded) and run directly, never
through a shell: the message can carry text an agent wrote, and it reaches the notifier as one
argument, control characters flattened, at most 500 characters. The notifier runs at most
`NU_SDLC_NOTIFY_TIMEOUT` seconds (default 10; then its process group is killed); a notifier that
fails, is missing or hangs is a line in the log and never stops or holds up the run. It is read from
your environment only, never from a file in the repository, so no agent changes it for a running
supervisor (a same-user agent could still edit your shell profile: see "Trust boundary"). No
notifier ships, and nothing goes over the network unless your command sends it.

```bash
# macOS: a Notification Center banner (osascript receives the event and message as argv, not as code)
export NU_SDLC_ATTENTION="osascript -e 'on run argv' -e 'display notification (item 2 of argv) with title (\"nu-sdlc: \" & item 1 of argv)' -e 'end run'"
# anything else: a script of your own, called as `<script> <event> <message>`
export NU_SDLC_ATTENTION="$HOME/bin/nu-sdlc-notify"   # e.g. printf '%s: %s\n' "$1" "$2" | mail -s "nu-sdlc $1" you@example.com
nohup bash ~/nu-sdlc/scripts/run.sh > /dev/null 2>&1 &
```

In your own script, use `"$1"` and `"$2"` quoted and never `eval` them.

### Memory — the event ledger

Every stage logs itself. The ledger is append-only JSONL at `nu-sdlc/.ledger/events.jsonl`; a
partially written line from a crashed process can never corrupt the history before it, and the
reader skips any line that isn't a well-formed event rather than failing. Each event carries `prev`,
the sha256 of the line before it: the gate reports an edited, deleted, inserted or reordered line,
and the human's audit keeps a keyed checkpoint outside the repository against a rollback. This
detects tampering; it does not prevent a process running as the user from writing the file.

```jsonc
{"ts": "2026-09-19T21:40:55Z", "stage": "10-implementation", "agent": "nu-developer",
 "artifact_id": "US-2FWMQ211J8JH", "outcome": "ok", "note": ""}
```

| Field | Values |
|---|---|
| `outcome` | `started` · `ok` · `fail` · `deferred` |
| `ts` | UTC, RFC 3339. Durations use `calendar.timegm`, so a DST boundary never shifts a number. |

```bash
nu-sdlc log 11-verification nu-qa-reviewer US-… fail --note "AC2 failed: timeout"
nu-sdlc history --stage 11-verification --limit 20
nu-sdlc history --summary      # {"events": N, "cycle_time_seconds_by_stage": {...}, "rework_rate_by_stage": {...}}
```

`nu-engineering-manager` reports from `nu-sdlc history --summary` and is instructed to say
"insufficient history" rather than estimate when the ledger is thin. Logging refuses to run in a
directory that `nu-sdlc init` has not initialised — logging never creates delivery state on its own.

### Hooks — native Claude Code, installed by `nu-sdlc init`

Defined once in `nu_sdlc/hooks.py`; `nu-sdlc init` (and `nu-sdlc hooks install`) merges them into the
product repo's `.claude/settings.json` idempotently — an existing file keeps every hook it already
had, invalid JSON is refused rather than clobbered, and running install twice changes nothing.

| Hook | Matcher | Does |
|---|---|---|
| `SessionStart` | — | Logs a `session … started` event and prints `nu-sdlc status`, which Claude Code injects as context. Every session opens knowing the delivery state. |
| `SessionEnd` | — | Logs the matching `ok`, so `nu-sdlc history --summary` reports session durations too. |
| `PreToolUse` | `Bash\|Edit\|Write\|MultiEdit\|NotebookEdit\|mcp__.*` | Runs `nu_sdlc._hooks.block_handwritten_state`. **Exit 2 blocks the tool call** and the reason is shown to the agent. |

What the `PreToolUse` hook blocks — and only this:

| Tool | Blocked | Allowed |
|---|---|---|
| Bash | A command that mentions a protected line (`Status:`, `Verified:`, `Operator-Signoff:`, in plain or `**bold**` form) or an artifact id header **and** contains a write idiom (`>`, `>>`, `tee`, `sed -i`, `perl -pi`, heredoc into a file). | `grep Status story.md`, `cat story.md`, `echo` with no redirection, and any `python3 -m nu_sdlc …` call. |
| Bash, before `git commit` | A commit while `nu-sdlc gate` fails, in a repo with a state folder. The hook runs the plain gate first. | A commit when the gate passes. |
| Edit / Write / MultiEdit / NotebookEdit | Any write to a CLI-owned file under a state root (`INDEX.md`, `config.json`, `decisions.jsonl`, `.ledger/`), to `.mcp.json`, `.claude/hooks/`, `.git/config`, `.git/hooks/` or an installed copy of the package. In a product repo, a `nu_sdlc/`, `nu_sdlc.py`, `sitecustomize.py`, `usercustomize.py` or `.pth` file at the root (it would load in place of the CLI and the hook). Under `epics/ stories/ reviews/`: new content carrying a protected line or an id header; under `reviews/`, a `Story`, `Author`, `Reviewer` or `Verdict` header field; a removed `> **Tier:**` line (it counts as loosening the tier). | The story body. `- **Verify:** …` lines (author-written by design). `> **Tier:** …` (AGENTS.md rule 2 gives Tier to the Architect seat). Any file outside a state root. |

| MCP tools (`mcp__.*`) | A tool that pushes, merges or changes a pull request; a git-host tool that writes a file, a branch or a repository; any input that names a state file or carries a sign-off line; a command sent to the Terminal pane that the Bash rules block. | Read tools, and tools whose input names no protected path. |

When the guard itself cannot run (`nu-sdlc` not importable, a crash, a timeout) it **fails closed**
for protected actions: a shell fallback blocks a push, a merge, a commit, a human-only command, a
write to state or agent configuration and any MCP tool that is not a read, and lets everything
else go on, so a session is never wedged. A gate that cannot run refuses the commit. An allow
counts only when the guard prints back the one-time token the hook passed it, so a `python3` that
exits 0 without deciding (a shim on `PATH`, a planted `.pth` that ends the process) gets the same
fallback. Code that runs inside the guard's own interpreter can still read the token: that is the
same-user limit below.

### Humans drive

The `PreToolUse` hook enforces the boundary at the tool call, for Bash, Edit, Write, MultiEdit,
NotebookEdit and MCP tools (matcher `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`):

| Only a human, with the passphrase at a terminal | Why |
|---|---|
| `nu-sdlc decision resolve` | AGENTS.md rule 5: agents defer judgment calls; a human answers in batch. `nu-sdlc decision decide` is the agent's command: `nu-decision-maker` only, and only with a written basis. || `nu-sdlc verify mark` | A manual AC is a human confirmation; an agent marking it is self-certification. A manual AC counts only when the ledger holds the mark; a hand-written manual line fails the gate. |
| `nu-sdlc signoff`, or any `Operator-Signoff:` text — including smuggled through `nu-sdlc new review --body` | AGENTS.md rule 7: a hard-gate story ships only on a human's line. |
| `nu-sdlc pause`, `nu-sdlc resume` | The kill switch belongs to the human. An agent can only ask. |
| `nu-sdlc profile set` | An agent that could change `commands.test` could switch a check off. The value `null` turns one check off, and only a human sets it. |
| `nu-sdlc pr open` | Pushing a branch and opening a pull request are outward acts. An agent stops at `nu-sdlc pr preview`. The hook also blocks a plain `git push` and `gh pr create`, `gh pr merge`, `gh pr ready`, so in a repo with these hooks an agent never pushes; a human does it in a terminal. |
| The move to `Abandoned` (`transition <id> Abandoned`) | A final status, from Draft, Ready or Blocked: dropping work is a human's call. A story that depends on an abandoned story waits for a human. |
| `nu-sdlc install` with `--assets`, `--mcp`, `--user`, `--progress` or `--flow`, or from a source that is not the package's own checkout (`NU_SDLC_ASSETS` counts) | It copies agent files, the stage registry or MCP servers from a place an agent could have prepared. A plain `install` or `init` from the package's own checkout needs no one. |
| `nu-sdlc human enroll`, `nu-sdlc human audit` | Who may authorize, and the check of every authorization. |
| `nu-sdlc interview confirm`, to make the answers a basis | In a session the read-back is confirmed by the count of the human's replies, which an agent can raise. Only a confirmation a human made at a terminal with the passphrase makes an answer a basis for `decision decide`. |

| Never, by anyone through an agent | Why |
|---|---|
| Loosening `> **Tier:**` (an Edit whose old→new tier is looser) | AGENTS.md rule 2. Tightening is `nu-sdlc tier`, which refuses to loosen. |
| Writing `.claude/settings*.json`, `.claude/agents/`, `.claude/skills/`, `.claude/architecture-principles/` | An agent may not change its own hooks, definitions or skills. They are edited in this repo and re-installed with `nu-sdlc install`. |
| Writing `.git/config` or `.git/hooks/`; `git -c alias.…` or `git config … alias.`; `gh api` writes to `pulls`, `merges`, `git/refs` or `contents` | A git alias, a hooks path or a hook runs outside the hook, the human's commits too; the API calls commit, merge or move a branch on the host without a push. |
| `git push --force`, `git reset --hard`, `git checkout -- .`, `git restore .`, `git clean -f`, `git branch -D`, `rm -r` of `/` `~` `.` or anything under `nu-sdlc/`, `mv` of anything under `nu-sdlc/` | Irreversible. |
| Editing `INDEX.md`, `config.json` (which holds `operator_signoff_for`), `decisions.jsonl`, `stage-registry.json`, `baseline.json`, `.ledger/`, `pr/` | CLI-owned. |

The hook is a seatbelt: it reads command text, which can never be checked completely (a script file,
a quoted verb, a variable); a command it does not recognise as protected goes on. When the guard
cannot run at all, protected actions are blocked (above). The CLI is the authority (`nu_sdlc/human.py`). Every human-only command opens the
terminal itself, shows what it is about to do (the story and its title, the decision and its
question, the setting and its value) and reads the enrolled human's passphrase without echo. Once
you have enrolled, no environment variable, no `CLAUDECODE` cleared, no script and no pseudo-terminal
stands in for it: your passphrase is the one thing an agent does not have. Before anyone enrolls, an
agent can enroll itself and hold a passphrase of its own (below). Without a terminal (the Bash tool has none)
the command refuses at once and tells an agent to defer. On success the CLI logs an authorization
with a one-time code, writes the effect in the same process, and the effect cites the code; the gate
fails any human-only effect that cites no matching, recent authorization, or one already used.

**Enroll once.** In a terminal, in the product repo: `nu-sdlc human enroll --name <you>`, and type a
passphrase of at least 12 characters twice. The salted check value goes to your own store,
`~/.config/nu-sdlc/humans.json` (readable by you only); the repo's `nu-sdlc/config.json` gets only a
fingerprint, so a change of who may authorize shows in a diff. `nu-sdlc init` offers this when you
run it at a terminal. A second person enrolls with `--by <an enrolled name>`, which asks that
person's passphrase first. With one human enrolled, `--by` may be left out of every command.

**Sign off (or resolve, mark, pause) in a terminal:** run `nu-sdlc signoff US-...`, read what the
prompt shows, type the passphrase. **In the Claude Code desktop app:** the agent defers and gives
you the exact command; you run it in the Terminal pane and type the passphrase there (it is not
echoed). The hook refuses a human-only command an agent sends to the Terminal pane itself. Inside a
process Claude Code started (`CLAUDECODE=1`) the command refuses before it asks.

**Being told when you are needed.** `nu-sdlc attention list` shows every request for a human the
state holds right now (a decision, a hard-gate sign-off, a manual criterion, a pause, a budget, a
post-deploy failure, a release to record, an unmerged Done story, nobody enrolled, or a human-only
command an agent asked for with `nu-sdlc attention request "<command>" --why "<reason>"`).
`nu-sdlc attention wait --dialog` shows a macOS notification and a dialog for each one (Linux:
`notify-send`; elsewhere the terminal; `NU_SDLC_ATTENTION_CMD` hands the request as JSON to any program,
e.g. a chat webhook), naming the project, the task, why a human, the exact command, the consequence
and how to approve. It reminds with backoff (5 min doubling to 1 h) and exits 0 only when each request
is answered by an authorization written after it started, by an enrolled human, cited by its effect,
inside the keyed checkpoint your own authorization saved, with no human-record or chain problem in
the ledger. Otherwise it exits 3 (timed out), 4 (you clicked Decline), 5 (no notification could be
delivered) or 6 (the request disappeared without such an authorization: do not resume; run
`nu-sdlc gate` and `nu-sdlc human audit`), and the request stays pending. The workflow skill and the
`AGENTS.md` block tell agents to start it the moment they stop for you. The popup is the **approval
centre**: **Approve & Execute** (for a decision, pick one of its options, each shown with its
consequence), **Remind Me Later** or **Decline**. Approve & Execute issues a single-use token bound to
that request, its project and the exact command, and opens a Terminal window that runs
`nu-sdlc attention execute <token>`: it refuses a used token (a double click, a replay), a token over
15 minutes old, another project's, and a request or command that changed since the popup showed it,
then runs the command, which asks for your Touch ID or passphrase. The click approves nothing; the
window and a notification show the verified result, and the waiting agent resumes only after it.
Decline records your rejection (a ledger record under the reserved name, never an authorization); the
work it holds stays blocked and later waiters stop reminding you of it. Without a GUI,
`nu-sdlc attention centre` in your terminal offers the same three actions with the same checks.
Design and limits: `docs/security/HUMAN-ATTENTION.md`.

**Check the record.** `nu-sdlc human audit` (passphrase again) recomputes the keyed check value of
every authorization and the hash of the ledger before each one, and reports every authorization it
could not check (one by a name this repo does not enroll, or by a human whose check value is not on
this machine) as a failure. Run it before a release.

**A new repo is strict.** `nu-sdlc init` writes `"human_auth_required": true` into `config.json`.
With it, every human-only record needs an authorization, also before anyone enrolled: a sign-off,
a resolved decision or a manual mark written past the CLI fails the gate, and says a human must
enroll. Until a human enrolls, the hook also refuses an agent's state commands there (`new`,
`transition`, `verify`, `log` and the rest); `init`, `install`, `status`, `doctor`, `gate`, `scan` and
the other reads still run. Like every hook rule this stops the agent's direct route, not a script.

**A release shows what it releases.** Before the passphrase, `release record` lists the Done stories,
the project's test command and its result on the tip (the release gate runs it again), and the
commits since the last recorded release. The state is fixed before that gate runs, so a file changed
while it runs refuses the record; the interviews, plans, pull request records, a pause and the
baseline are part of that state.

**A new repo holds state to its records.** `nu-sdlc init` also writes `"transition_records": true`.
With it:

- `nu-sdlc transition` logs every move. The gate fails a story whose status is not the last recorded
  one, or whose recorded moves do not follow each other. A status edited in the file is no move.
- A shell criterion's `Verified:` line counts only when a recorded `nu-sdlc verify run` passed it on
  the commit the line names.
- A Done story is judged by today's rules on every gate run, not by the rules it was Done under,
  and must show its `branch start`, a verify floor pass and its merge.
- Every human-only command first checks the ledger with the key the passphrase gives: an
  authorization that passphrase did not make, a ledger changed before one, or a ledger cut back
  since the last such command refuses it, before anything is written. `release record` is one of
  them. Five wrong passphrases in a row pause a name for ten minutes.
- If the key is taken out of `config.json` while the ledger holds recorded moves, the gate says so.

These checks detect; they do not prevent. The agent runs as your operating-system user, so a script
can still append records that read like the CLI's own (below).

**What this does not do.**
- Until a human enrolls, the first enrollment is open to anyone with a terminal, a pseudo-terminal
  included: enroll right after `init`. "First" means neither `config.json` nor the ledger names a
  human; after that, an enrollment needs an enrolled human's passphrase. Where the human store in use
  already holds someone, a first enrollment needs that person to vouch; a process that names an empty
  store, or a script that writes `config.json`, the ledger and a store record itself, needs no one.
  Such a self-made human has a passphrase of its own: its authorizations pass the gate and the audit,
  and `status` shows nothing unusual. `status` flags an enrolled name only when the script skipped
  the store. Only enrolling before any agent runs closes this.
- A process running as your user can still edit the nu-sdlc code you will run next, replace the
  check value in your store, or append a forged authorization to the ledger. The gate cannot check
  a forged authorization by an enrolled name (it has no secret); `human audit` can, and so does every
  human-only command for the human who types the passphrase; both also find a ledger changed before
  an authorization. A forged authorization by another enrolled human is checked only by that
  human's own audit.
- Records the CLI writes for itself (a move, a floor pass, a verify run, a review request, a policy
  baseline or a key `detect` filled) carry no
  secret: a script that appends them with a valid chain link is not told apart from the CLI. The
  gate then still asks for all of them together, and for the commits and the merge in git. Stopping
  it needs state and code the agent's operating-system user cannot write.
- The newest authorization in the ledger can be deleted; the next human-only command sees the
  cut-back from the checkpoint in your store, unless that file was changed too.
- A resume made by editing `paused.json` directly leaves no event for the gate to check; only the hook
  stands there. A direct edit of `config.json` is held to the policy on record by the gate (`profile
  set`, `profile accept`, the baseline and detect records). A detect record carries no secret, so a
  script can append one; the gate counts it only for a key and value `detect` itself could have
  written here.
- In a repo without `human_auth_required`, a record backdated to before the first enrollment passes
  as old.
- A short passphrase can be guessed offline from the store.
- With your own git-host token an agent can push and merge outside the CLI: only branch protection
  with a required review on the host stops that.

**What the review checks do not prove.**
- Who called a command. Seats are consistent with the ledger (the Stage 10 work on record), not
  proof of who reviewed, and who asked for a review is a typed name.
- That a review file was not rewritten by a process that writes the ledger file directly, through
  the library or a shell spelling the guard does not read. `nu-sdlc new review` logs the hash of the
  file it wrote (line endings, trailing spaces and trailing blank lines aside), a file that is gone or
  differs fails validation, and the guard refuses an agent's edit of a recorded review; such a process
  can forge that record, as it can every reserved-name record. Only a human repairs a record, with
  `nu-sdlc review restamp <RV-id>` at a terminal.
- Who wrote a findings file: only that it lay inside the repository or the workspace root.
- That `fixed <commit>` fixes the finding: it proves a new change to code on the story's branch (one
  of its own commits, outside the release paths, whose patch id none of the commits the failing review
  saw had, so a rebased or amended copy of that work is no fix). QA checking each row again is the
  safeguard. A commit that changes only whitespace or only a test file counts as a change to code.
- That a finding is rated right: a carried finding cannot be lowered; a human accepts a mis-rated one
  with a decision. A renamed sensitive file is judged by its new name.
- A fresh quick epic for the same request avoids the rule that a "fits" record after a "does not
  fit" one is a human's.

**An existing repo, once:** enroll a human (`nu-sdlc human enroll --name <you>`). Without the key,
human-only records from before the first enrollment carry no authorization; `nu-sdlc status` lists
them once as `info` and the gate does not fail on them, and until someone enrolls `status` says that
enrollment is pending. They are told apart by time: a record without an authorization dated before
the first `enroll` event in the ledger (a date-only record such as an old decision up to and
including that day) is old; one after it fails the gate. To opt in to the strict check, a human adds
`"human_auth_required": true` to `nu-sdlc/config.json` after enrolling, when `nu-sdlc status` lists
no old record: from then on an old record fails the gate too.

### Verify lines

A `Verify:` line is the author's, but a run binds to it. `nu-sdlc verify run` records which commit it
ran on, which criteria passed and the exact Verify lines; a line changed afterwards voids the old pass
until the next run. A changed, reworded or removed criterion after a recorded run opens one decision ("The
Verify lines changed after a recorded verify run") that only a human answers, with
`nu-sdlc decision resolve`, and Done waits for it: a corrected check cannot be told from a weakened one (`shell false`
to `shell true` is both). A new criterion, a reorder or a renumbering opens nothing.

A check must fail first. `nu-sdlc verify floor` runs every `shell` Verify line again in a clean
worktree of the story's start commit; a line that already passes there (`shell true`, a whole suite that
was green before, a test weakened to pass) does not show the change works, and the story is raised to
hard-gate, so a human signs it off. The floor's test guard also raises the tier when a changed test file
holds fewer assertions or fewer test cases than at the start. Both are counts and commands, not
meaning: an assertion rewritten to a weaker one of the same count is caught only when the check that
covers it passes on the start commit. A check that cannot run in the clean worktree (a tool or an ignored
file it needs is missing there) counts as failing there.

### Trust boundary

The agent runs as your operating-system user, and so do the CLI, the hook, the ledger, the state
files and your human store. Anything one of them writes, a script the agent runs can write too.
What each part gives under that deployment:

| Part | Kind | What it gives | What it does not |
|---|---|---|---|
| The CLI's commands and their checks | prevention, for work done through the CLI | A move, a verify, a review, a release is refused when its evidence is missing or stale | Nothing against a script that writes the files and the ledger itself |
| The `PreToolUse` hook | deterrence | Stops the agent's direct routes: hand edits of state, pushes, merges onto the base branch, human-only commands, writes to its own settings | A Python script or a library call that names no protected path; the hook's own files are yours to change |
| The ledger's hash chain | detection | An edited, deleted, inserted or reordered line fails the gate | A line appended with a correct link; the tail cut off |
| The gate, `status`, `release state` | detection of inconsistent records | Each status, verified line, review and Done story is held to the records behind it | A history forged consistently: every record, the story file and a real commit (`nu_sdlc/tests/test_forgery_boundary.py` shows it reach `RELEASE_READY`) |
| `gate --release`, and `release record`, which runs it again | recomputation | Every Verify line runs again on the commit, and the repo-wide gate on the base branch runs the project's test command (`commands.test`) on its tip; a failure stops the release before the passphrase is asked | Records it cannot recompute: who reviewed, which agents worked, that a floor ran; tests that pass but test too little |
| The human passphrase (`human audit`, every human-only command) | detection with a secret | An authorization not made with the passphrase, a ledger changed before one, a ledger cut back since the last keyed check; a later enrollment no enrolled human authorized (the gate and your next human-only command refuse it) | A first enrollment by a script while no human is enrolled (that human's authorizations then pass everything, the audit included); an authorization by another enrolled human (only an audit of every name: `nu-sdlc human audit` with no `--name`); **anything after the installed CLI or Python environment was changed by the agent: a changed CLI can read your passphrase or key while you type it, and forged authorizations then pass even the full audit**; a deleted checkpoint (a rollback then passes) |
| Protected branches on the git host | prevention outside this machine | A push or merge to the base branch on the host without the required pull request and checks | Anything in your local checkout, including its delivery state |

So under the same user: `RELEASE_READY` and even `RELEASED` can be written by a script. If you
enrolled before any agent ran, and the CLI and its Python environment were never writable by the agent,
a full `nu-sdlc human audit` (every name) tells a forged `RELEASED` apart; your next human-only command
checks only your own authorizations and the enrollments. If an agent enrolled first, or changed the
installed CLI even once before you typed your passphrase, nothing does: on one OS user the agent can
write the CLI, so treat the audit as a check against mistakes and forgeries that did not touch the
tool, not as proof. `nu-sdlc doctor` READY means the setup checks pass; it cannot show that a person
enrolled. Two
things move the line: state, code and human store owned by an operating-system user the agent is not
(then the agent asks the CLI to act and cannot write the files), and protected branches with a
required review on the git host (then nothing reaches the shared base branch without a person). The
tool is built for supervised delivery: you review and record every release. It is not built for
unattended runs. `docs/adaptive-orchestration/security-hardening/` holds the analysis and the choices.

### Scan — deterministic checks inside the gate

`nu-sdlc scan` runs four checks and `nu-sdlc gate` includes them, so they block exactly like every
other invariant:

1. **Tool-grant coverage.** Every `agents/nu-*.md` whose `## Outputs` names a file path grants
   a tool that can write it (`Write`, `Edit`, `MultiEdit` or `Bash`). This is the bug class that
   had left five agents unable to produce their own declared outputs.
2. **Hand-written state lines.** A `Status:` / `Verified:` / `Operator-Signoff:` line — plain or
   in the real `> **Status:**` form — outside a product's `nu-sdlc/` state root, in any agent,
   skill, seat, business-context or architecture-principles file. `_docs/` and `_templates/` are
   exempt.
3. **Secret patterns.** OpenAI/Anthropic-style keys, GitHub classic and fine-grained tokens, AWS
   access key ids, Google API keys, Slack tokens, private-key blocks.
4. **Eval coverage.** The workflow skill and every agent that invokes other agents is named in the
   `covers` list of at least one case in `evals/cases/`.

Scope is `git ls-files` (tracked + untracked-not-ignored) when in a checkout, else a walk with a
fixed exclusion list; files over 2 MiB or with a NUL in the first 8 KiB are skipped. `nu-sdlc gate`
runs before every commit, so this stays proportional to source, not to the checkout.

### Evals — the agents, checked by a real run

Unit tests prove the CLI. Evals prove the agents. Each case in `evals/cases/` copies
`evals/fixtures/sample-app/` to a temporary folder outside this repo, starts a headless Claude Code
run with the case's prompt, and checks deterministic assertions on what the run left behind. The
run is captured whole (stream-json); a pattern assertion reads the whole `transcript`, only the
shell `commands` the run executed, or only the `agents` it started, so a case can also check what
the run did not do.

```
python3 evals/run.py --list                       # the cases; runs nothing
python3 evals/run.py --dry-run --tier full        # each case's setup only; never starts Claude Code
python3 evals/run.py --tier smoke                 # at most five cases
python3 evals/run.py --case stage10-branch        # one case
```

Evals cost money and need a Claude Code login, so they never run on push or pull request. Results go
to `evals/.results/<time>/`, which is not committed; `summary.json` records the commit they were run
at and whether the checkout had uncommitted changes, because a result is evidence for that commit
only. It also holds each case's runs, passes, pass rate and cost (`per_case`), the cases the budget
left unrun (`not_run`) and the total spent. The cost of a run is the `total_cost_usd` Claude Code
reports; a run that reports none counts as its case's `max_budget_usd`.

```
python3 evals/run.py --tier smoke --repeat 3 --budget-usd 30   # each case 3 times; no launch past 30 USD
python3 evals/run.py --gate evals/.results/<time>/summary.json --min-pass 1.0 --cases smoke
python3 evals/run.py --tier smoke --repeat 3 --record-in .     # also log the overall pass rate in the ledger
```

**Eval pass rate in the ledger.** `--record-in <repo>` logs the run's overall pass rate (passes over
cases x repeats; a run the budget stopped counts as failed) in that repo's ledger under the reserved
name, which `nu-sdlc log` refuses, bound to the commit the evals ran on; a run with uncommitted changes
is never recorded, and neither is a single `--case`; on one commit a run of fewer cases never replaces
one of more. When a human sets `nu-sdlc profile set evals.min_pass_rate <0..1>`,
`release record` refuses a base tip with no such result on that exact commit, or with a rate under the
threshold. With the key unset, `release record` is unchanged.

**Release rule.** Before tagging nu-sdlc, run `--tier smoke --repeat 3 --budget-usd <cap>` on a clean
checkout of the commit to tag, then `--gate` on its `summary.json`. The gate exits 1 when a smoke
case is missing or ran fewer than 3 times, its pass rate is under `--min-pass`, or the summary is for
another commit (`--commit`, default `HEAD`) or was run with uncommitted changes. Tag only on exit 0.
The `evals` GitHub workflow does the same when started by hand (Actions, `evals`, Run workflow); it
needs an `ANTHROPIC_API_KEY` secret and uploads the results as an artifact.

### Triggers — failure hand-off without a daemon

`agents/_contracts/stage-registry.json`:

```json
"specialist_routing": {
  "10-implementation": ["nu-frontend-engineer", "nu-backend-engineer", "nu-fullstack-engineer", "nu-database-engineer", "nu-mobile-engineer", "nu-devops-engineer (conditional)", "nu-cloud-engineer (conditional)", "nu-data-engineer (conditional)", "nu-dependency-engineer (upgrade stories)", "nu-content-writer (surface content)"],
  "11-verification":   ["nu-qa-automation-engineer", "nu-appsec-engineer (conditional)", "nu-pentest-engineer (hard-gate only)", "nu-performance-engineer", "nu-accessibility-engineer (conditional)", "nu-code-reviewer", "nu-api-contract-engineer (conditional)", "nu-environment-engineer (conditional)", "nu-compliance-reviewer (conditional)"],
  "12-release":        ["nu-release-manager", "nu-finops-engineer (conditional)"]
},
"triggers": {
  "05-architecture":   {"on_fail": "nu-architect"},
  "10-implementation": {"on_fail": "nu-developer"},
  "11-verification":   {"on_fail": "nu-developer"},
  "12-release":        {"on_fail": "nu-release-agent"},
  "13-observe":        {"on_new_work_item": "nu-prd-creator"},
  "discover":          {"on_fail": "nu-product-manager"},
  "hotfix":            {"on_fail": "nu-incident-commander"},
  "quick":             {"on_fail": "nu-prd-creator"},
  "maintain":          {"on_fail": "nu-dependency-engineer"}
}
```

When a stage's `nu-sdlc` command exits non-zero, the orchestrating skill re-invokes `on_fail` and
logs a `fail` event instead of stalling. Stage 13's findings are deferred to a human, who may re-enter the pipeline through
`on_new_work_item`. Agent files reference this block; they do not keep their own copies.

---

## Getting started

Installation on its own, with updating, verifying and troubleshooting: [INSTALL.md](../INSTALL.md).

### 1. Install `nu-sdlc` once per machine

**One command:**

```bash
curl -fsSL https://raw.githubusercontent.com/Fayaz-Deen/nu-sdlc-public/main/install.sh | bash
```

It clones the private repo when your machine can read it (for example after `gh auth login`) and the
public mirror otherwise. With access to the private repo you can also fetch the script through `gh`:
`gh api repos/Fayaz-Deen/nu-sdlc/contents/install.sh -H 'Accept: application/vnd.github.raw' | bash`.

Or from a clone:

```bash
git clone https://github.com/Fayaz-Deen/nu-sdlc.git ~/nu-sdlc && ~/nu-sdlc/install.sh
```

`install.sh` checks git and Python 3.10+, clones into `~/nu-sdlc` (`--dir` for another folder, `--ref` for
a branch or tag) or reuses the checkout it runs from, then runs `scripts/install-global.sh`. It never uses
sudo, never asks for a password and never enrolls anyone. `--update` pulls the checkout's branch
(fast-forward only) and reinstalls; `--uninstall` removes the command and the shell lines the installer
added (your checkout, `~/.claude` copies and every repo's `nu-sdlc/` state are kept); `--dry-run` shows
what it would do.

`scripts/install-global.sh`, which `install.sh` runs, does an editable install (pipx if you have it, else `pip --user`; handles Homebrew's
externally-managed Python), puts `nu-sdlc` on your PATH, sets `NU_SDLC_ASSETS` so `nu-sdlc init` finds
the agents and skills from anywhere, and verifies with a smoke `init` in a temp directory. Because
it's editable, `git pull` in the checkout updates the tool. Zero runtime dependencies.

Manual alternative: `pip install -e ~/nu-sdlc` (`agents/_docs/decision-0001-packaging.md`).
`PYTHONPATH` works for one shell but hooks and CI won't see it.

### 2. Make it visible in Claude Code

The installer already ran `nu-sdlc install --user`, which copies the `/nu-sdlc` skill, the 40
knowledge skills and the 42 `nu-*` subagents into `~/.claude/` — Claude Code's *personal*
skills and agents, visible in every repo. Type `/` in Claude Code and `nu-sdlc` is in the list;
`@nu-architect` and the others are addressable. It is not a plugin. Hooks are deliberately not
installed user-wide (they would guard every repo on the machine); `nu-sdlc init` installs them into
each product repo. `nu-sdlc install --user --hooks` if you want them everywhere.

### 3. Initialise a product repo

```bash
cd your-product
nu-sdlc init --product your-product
# initialised nu-sdlc
# {"agents": 42, "skills": 60, "registry": true, "hooks": {"changed": true, ...}}
```

Both numbers count the files copied, not the folders: 42 agent files, and 60 skill files (the
workflow skill's `SKILL.md` and its 22 stage prompts, plus one file for each of the 43 knowledge
modules). A re-run that changes nothing prints 0.

That one command puts everything where Claude Code looks: the 42 agents in `.claude/agents/`, the
`/nu-sdlc` skill and the 43 knowledge modules in `.claude/skills/`, the architecture principles in
`.claude/architecture-principles/`, the stage registry beside the state, and the hooks in `.claude/settings.json` (merged, idempotent). Re-run `nu-sdlc install` after
pulling a newer `nu-sdlc`.

The progress display is optional and off by default. `nu-sdlc install --progress` turns it on: it
adds the `claude-kit` marketplace to the settings file, pinned to a reviewed commit with auto-update
off, and enables `savvy-progress@claude-kit` unless a value is already there. A person then installs
the plugin once with the command the report prints
(`claude plugin install savvy-progress@claude-kit --scope project`). To switch it off, set
`"savvy-progress@claude-kit": false` under `enabledPlugins`, or remove both entries; install never
changes a value that is there.

The plugin is third-party code from the `johnnyvizz/claude-kit` repo. A pattern scan of
`hooks/register.tsx` at the pinned commit (not a full audit) found that it imports only the Claude
Code hooks API, and no network, file or process call. It reads agent descriptions and token usage
to draw a progress bar and an agents panel, and it adds one line to the brief of savvy-flow
workers. nu-sdlc never calls it, so a failure of the plugin cannot change delivery state.

Tiered implementation workers are optional and off by default too. `nu-sdlc install --flow` enables
`savvy-flow@claude-kit` from the same marketplace, pinned to the same reviewed commit, with the same
rules: an owner's `false` and a `claude-kit` entry of another source are kept and reported, and it is
a human's install (passphrase). A person then runs `claude plugin install savvy-flow@claude-kit --scope project`.
The plugin is markdown only: five worker agents by cost tier (`savvy-light`, `savvy-medium`,
`savvy-careful`, `savvy-heavy`, `savvy-fable`). `nu-developer`, the Stage 10 coordinator, is the only
agent that lists them in its `Agent(...)` tool and starts them (the engineer seats are leaf agents and
cannot); with the plugin installed it may hand a well-scoped sub-task to the cheapest tier that gets it
right, writes the brief (files, constraints, done, the story's `Verify:` commands) and reviews the diff
adversarially; the commit and evidence stay with the Stage 10 seats. Workers never run a `nu-sdlc`
command that writes state, never stage `nu-sdlc/` or `.claude/` and never push. Reviews, QA and
approvals never delegate their verdict to them; `nu-sdlc scan` fails if any other agent lists them.
The run hook records a worker's start on a story in the ledger as an audit line; it never counts as
a reviewer's run. nu-sdlc never calls or imports the plugin.

Design through Google Stitch is opt-in, because it sends prompts to an outside service:
`nu-sdlc install --mcp` merges the servers of `mcp/*.json` into the repo's `.mcp.json` and keeps
what is already there. A human creates the Stitch API key and sets `STITCH_API_KEY` in the
environment; the key never goes into a repo or a chat (`mcp/README.md`). Without it Stage 07 still
runs and writes the spec from text. The same command adds Figma's remote MCP server: when a story or the
interview links a Figma design, the designer reads its frames and specs from them; the human signs in
to Figma once with `/mcp` in Claude Code, and no key is stored.

### 4. Existing application? Adopt it first

```bash
nu-sdlc adopt --product your-product     # Stage 00 -- once, before the first start
```

The pipeline is otherwise greenfield. `nu-sdlc adopt` inventories the repo into a CLI-owned
`nu-sdlc/baseline.json` — stack from manifests, a test-command guess, docs/ADRs/CI present,
source shape, and git state: current branch, commits ahead of the default branch, uncommitted
changes, every unmerged branch — opens the adoption epic, and creates **one in-flight story per
unmerged branch and one for a dirty tree**, first in `nu-sdlc next`'s order, each with a single
manual acceptance criterion: *a human decides whether this ships, is re-scoped, or is dropped.* Then
`/nu-sdlc adopt` in Claude Code has the agents write the as-is documents from the code —
`as-is-product.md`, `as-is-requirements.md` (existing behaviour as EARS statements, each citing
where it is implemented), `as-is-architecture.md` (modules, contracts, invariants, blast-radius
map), `in-flight.md` (what each open branch actually changes, from the diffs, with a
recommendation) and a `business-context` draft for this repo. Every later `start` is a delta
against those. `start` on a repo that has code but no baseline runs Stage 00 first, automatically.

### 5. Put a request at the top of the funnel

```bash
nu-sdlc new epic "Feature: user authentication via OAuth"
```

### 6. Run the pipeline in Claude Code

Open Claude Code in `your-product` (the skill and agents are read from this repo — see
`CLAUDE.md` → "Workspace Convention") and:

```
/nu-sdlc start "User authentication via OAuth"
```

What happens next: Stage 01 interviews you, one question per message, until the eight areas are
answered and you confirm the read-back. After that there are no hand-offs: `nu-prd-creator` drafts
BRD → PRD → FRD;
`nu-architect` assigns the tier (pulling in `nu-security-architect` if auth/payments/PII/a
shared contract is touched, and `nu-compliance-reviewer` if personal data is); tickets are opened with `nu-sdlc new story`; then `/nu-sdlc run`
loops `nu-sdlc next` → Stages 07–12 → `nu-sdlc next` until nothing is left that an agent can do. Per
story, `nu-developer` routes to one specialist, `nu-qa-reviewer` runs `nu-sdlc verify run`, and
`nu-release-agent` runs `nu-sdlc gate --release --story`. A failure goes through `nu-sdlc route`; a
judgment call through `nu-sdlc decision defer`; `nu-decision-maker` answers it when a written basis
exists, and it waits for you when none does. Every step logs to the ledger. Interrupted? Open Claude
Code again and run `/nu-sdlc run` — it reads the ledger and continues.

### 7. What you do

In a terminal. Each command marked "passphrase" shows what it is about to do and asks for yours.

```bash
nu-sdlc human enroll --name nu       # once per repo: your passphrase, twice (init offers it)
nu-sdlc interview status <EP-id>     # closed, open or exempt; Stage 02 waits while it is open
nu-sdlc next                         # what the loop would do next, and why it is waiting on you
nu-sdlc decision list                # what agents deferred to you
nu-sdlc decision resolve <id> "your answer"   # passphrase
nu-sdlc transition <id> Ready        # a Blocked story, after you've resolved its decision
nu-sdlc signoff <id>                 # passphrase: the hard-gate release line, the one write only you can make
nu-sdlc pause                        # passphrase: stop the loop; `nu-sdlc resume` to continue
nu-sdlc transition <id> Abandoned    # passphrase: drop a story for good (from Draft, Ready or Blocked)
nu-sdlc status                       # the computed state (below)
nu-sdlc history --summary            # cycle time and rework rate per stage
nu-sdlc human audit                  # passphrase: recompute every authorization's check value
nu-sdlc gate --release               # repo-wide, on the base branch: logs its result with the commit
nu-sdlc release record --tag v1.2.0  # passphrase: record the release of the gated base commit
nu-sdlc review restamp <RV-id>       # passphrase: re-record a changed review file, or withdraw a gone one
```

`nu-sdlc status` prints one state, computed from evidence on record: `NO_WORK` (no stories),
`IN_PROGRESS` (work can go on), `WAITING_FOR_HUMAN` (nothing moves without you: a decision, a
sign-off, a pull request, a manual criterion, a pause, or a Done story whose merge is not on
record), `BLOCKED` (nothing moves and a story is Blocked or waits on a Blocked or Abandoned one),
`FAILED` (the latest `nu-sdlc verify base` or repo-wide `gate --release` on the base branch's tip
failed), `DELIVERY_COMPLETE` (every story Done or Abandoned, every Done story merged, no open
decision), `RELEASE_READY` (that, every hard-gate story signed, and `gate --release` passed on the
base branch's tip; a new commit there takes it back to `DELIVERY_COMPLETE`), `RELEASED` (that,
and your `release record` for that commit) and `CANCELLED` (every story Abandoned). The tool never
prints `RELEASED` without that record: a tag, local or on a remote, is not one, because anyone can
make it. Never say a story was released or deployed unless `nu-sdlc status` prints `RELEASED`.

Every state is read from records. Under it `status` prints `trust:` lines: that the records are
evidence any process running as you can write, not proof; whether the release gate ran on the base
tip and when; how many human authorizations are on record and when a passphrase last checked them;
any enrolled name whose check value is not on this machine; and, for `RELEASED`, whether the release
record's authorization lies inside the ledger the last keyed check on this machine covered. `release record` runs the release
gate again itself before it asks for the passphrase, on the base branch at its tip only, and refuses
when the tip moves while it asks. A `RELEASED` that a script wrote is found by `nu-sdlc human audit`
and by your next human-only command, not by `status` (see "Trust boundary").

**Upgrading an existing repository.** Nothing in the files changes, and no story that is already
Done starts to fail the gate. What a repository notices:

- A release re-check (`gate --release`) no longer writes `Verified:` lines; it logs one event per
  story. A story file that an older re-check stamped `no` keeps that line: a Verified story goes
  back through `nu-sdlc route 12-release`; a Done story keeps its status (Done is final) and
  `gate` reports it as before until a human repairs it.
- `verify run` now writes `yes (<date> @<sha7>)`. An older `yes (<date>)` line stays valid for a
  Done story; a Verified story moves to Done only after `verify run` or the Stage 12 gate ran
  again on its current commit.
- The move to Done now needs merge evidence (local: the verified commit in the base branch; pull
  requests: `pr sync`), a change of its own on its branch, a `Blast-Radius` that covers what it
  changed, and evidence for its current commit. On the pull-request route `pr preview` and
  `pr open` refuse until `gate --release --story <US-id> --check` is clean, so the same checks
  stand before `pr sync` moves the story to Done. A story goes through `pr sync` when the repo uses
  pull requests, when a pull request is on record for it, or when its `branch start` recorded
  `pr` and no human has set `integration` since: an edit of the git remote does not change that.
  A Done story without merge evidence is listed once by `status` as "merge not on record" and is
  not a gate failure; it keeps the state at `WAITING_FOR_HUMAN` until its branch is merged.
- The product's CI is evidence on the pull-request route. Each `pr sync` reads the pull request's
  head commit and its commit statuses (`gh pr view --json headRefOid,statusCheckRollup`), and the check
  runs at that commit with the GitHub App that made each (`gh api repos/<o>/<r>/commits/<sha>/check-runs`, every page, at most 1000 runs),
  and logs one `info` event under `nu-sdlc` when the result changes:
  `ci=<passing|failed|pending|cancelled|missing|unavailable|stale|untrusted|auth-failed> commit=<sha>: run:<name>@<app>=<result>,<completed_at>,<id>,<trust>; …`.
  A check run counts only from an app config `pr_ci_apps` lists (default `["github-actions"]`); a commit
  status, which any token with write access can post, counts only when config `pr_ci_statuses` lists
  its context (default none). What does not count can fail CI, never pass it. With `"pr_ci": "required"`
  in config.json (`nu-sdlc init` writes it) a merged story moves to Done only when the latest recorded
  CI for the merged head is passing; anything else is refused with the checks named, and a repo with no
  checks is refused unless config says `"pr_ci": "allow-none"`. At the merge `pr sync` also reads the
  rulesets and classic protection of the pull request's own base branch (`baseRefName`; the profile's
  `base_branch` only when `gh` names none, recorded as `from=pr|profile`) and logs
  `ci-protection state=<enforced|partial|untrusted|none|plan-limited|unreadable|auth-failed|unavailable> …`
  (`untrusted`: a required check names an app other than the one whose run the result counts);
  with `"pr_ci_enforcement": "required"` (default `report`) Done also needs `enforced`. A repository
  from before `pr_ci` checks no CI, as before; a human adds the key to turn it on.
  See docs/audit-100-readiness/deployment-ci.md.
- In a git repository the moves to In Progress, Verified and Done need a recorded `nu-sdlc branch
  start`. A story already In Progress or Verified without one is not a gate failure; it runs
  `branch start` before it moves on.
- `release_paths` entries are repo-relative: an entry ending in `/` is a folder, any other is a
  glob whose `*` does not cross `/`. The default `["*.md", "docs/", "CHANGELOG*"]` is top-level
  markdown files, everything under `docs/` and top-level `CHANGELOG*` files; a markdown file deeper
  in the tree is code, and a bare name without `/` (`CHANGELOG`) is a file name, not a folder. An
  entry that cannot be read, or that would exempt every file (`.`, `*`, `**`), is ignored and
  reported by the gate.
- `gate --release` and `verify run` refuse to run on a checkout with uncommitted changes.
- `gate --story` (and the commit check on a story's branch) also fails on a violation of any Done
  story; other open stories' violations are listed apart.
- `nu-sdlc log` refuses a note that reads as a human-only record (a release record, a pull request
  opened, a manual mark, an abandon, a profile change, an install, an enrollment).
- Scheduling reads measured paths: a story In Progress with no `branch start` on record, or one
  whose `Blast-Radius` holds a glob, `*` or a `not_quick_paths` match, runs alone more often. A
  `Blast-Radius` value with `..` or an absolute path is refused by `field`, and an old one makes
  the story run alone until it is set again.
- An empty repository prints `NO_WORK`, not `IN_PROGRESS`.

With more than one human enrolled, add `--by <your name>` to each of them.

---

## CLI reference

`python3 -m nu_sdlc [--root DIR] <command>` — `--root` is the product repo (default `.`).

| Command | Purpose |
|---|---|
| `init [--product NAME] [--assets DIR] [--no-install] [--no-hooks]` | Create `nu-sdlc/`, then install agents, skills, registry and hooks. Idempotent. |
| `adopt [--product NAME]` | Stage 00 for an existing codebase: `baseline.json`, the adoption epic, in-flight stories from unmerged branches and uncommitted work. Idempotent; re-run to refresh the baseline. |
| `codemap build` · `codemap impact <path>...` | The codebase index in `codemap.json` (CLI-owned): each file's repo imports, the files that import it and its tests, read from Python and JavaScript/TypeScript imports with patterns. `adopt` builds it, and a read builds it again when HEAD has moved. `impact` suggests a Blast-Radius: the paths, their direct dependents and the tests of both. A suggestion, not the whole radius. The file is derived: do not commit it. |
| `profile detect` · `profile show` · `profile set <key> <value>` | The repo profile in `config.json`: `base_branch`, `branch_pattern`, `commands.test`, `commands.lint`, `commands.format`, `commands.typecheck`, `commands.build`, `commands.sast` (a static security scan), `commands.deps` (a dependency-vulnerability scan), `commands.license` (a licence-policy check), `integration`, `budget.usd_total`, `budget.usd_per_story`, `release.smoke` (the post-deploy check), `release.environments` (a JSON object, environment name -> `local-sim`, `test`, `staging` or `production`), `release.version_probe` (prints the deployed commit, optionally `sha256:<hex>` of the release's SBOM), `release.health`, `release.max_age_hours` (default 24), `release.sbom` (a command that prints the release's CycloneDX or SPDX JSON; never guessed, `show` suggests one for the stack), `evals.min_pass_rate` (a rate from 0 to 1: with it set, `release record` refuses a tip with no eval pass rate on record or one under it; unset, no check), `models.light`, `models.standard`, `models.strong` (a provider's model id per class of story: `next` names the class's model and `scripts/run.sh` launches the session on it; unmapped, the runner's default). `detect` reads Make, npm/pnpm/yarn/bun, Python, Go, Cargo, Maven, Gradle (Android too), .NET, Terraform, Flutter and SwiftPM manifests; it fills only the keys that are not set, never runs a command it finds, and never guesses `sast`, `deps` or `license`; `init` and `adopt` call it. A detection that fills a command, or sees a stack's manifest and gets no command from it, writes `detect verdict …` (CLI only, the ecosystems and a fingerprint of each command it filled); the next floor run judges it once (`detect judged held\|wrong …`: a filled command the shell cannot find is wrong). `set` is **Human.** The value `null` switches one check off. `profile accept` is **Human**: it accepts a hand-edited `config.json`, which the gate otherwise fails. The gate holds `config.json` to the policy on record: `init` records it after detection, `set` and `accept` record each change, and a later `detect` records each key it fills (`profile detect added=…`, written by the CLI only; it adds keys, never changes one). The gate counts a detect record only for a key `detect` fills (`base_branch`, `integration`, `commands.test|lint|format|typecheck|build`) and a value it could have written in this checkout (the command detected today, `integration: pr`, or a base branch that is detected today or an existing `main`, `master` or `develop`); a detect record for any other key, under another agent name or malformed fails the gate, because no CLI run writes one. A clone with another git remote therefore passes the gate its origin passes, and so does one with another default branch when the recorded one is `main`, `master` or `develop`. A key `init` detected fails the gate when it is edited or removed. A command a later `detect` filled fails it only while the checkout's manifests still give that command: with the manifest gone or changed too, the gate does not see the removal (the floor still fails without a test command). |
| `new epic\|story\|review "title" [...]` | Create an artifact. Ids are allocated here, never by hand. Stories need `--epic`, `--tier`, ≥1 `--ac` (paired positionally with `--verify "shell <cmd>"` or `manual`); `--field Depends-On=US-…,US-…` orders them for `next`. A review (`--kind code`, the default, or `security`) needs an open `review request` of that kind on the story's current commit, `--story` (or `--epic` for a security review of the design), `--reviewer <agent>` and the findings (`--body`, or `--findings-file` inside the repo or the workspace root; a security review needs the file): a table `| Finding | Severity | Disposition |` or `No findings.`, and one `Checked:` line. The CLI stamps `Kind`, `Commit`, `Paths-SHA1`, `Request`, `Findings-SHA256` (and `Scope-Paths`), writes the author's seats from the ledger's Stage 10 work and sets the verdict from the table; `--verdict fail` may only make it stricter. With `reviewer_runs` (config.json; `nu-sdlc init` writes true) the reviewer is also an agent that ran: the PreToolUse hook on the Agent tool logs one `agent-run <agent>` event for each story or epic id in the agent's prompt, and a review needs such a run of its reviewer after the latest request. That hook runs as the same OS user as the agents, and it proves a run was started on the story, not that the run read the diff. The checks are consistent with the ledger, not proof of who called. `--field` takes only `Origin` (epic) or `Blast-Radius`, `Depends-On`, `Points` (story); a review takes none. Status, Tier, Verified, Branch, PR, ids, the review fields and the sign-off are the CLI's. A title, criterion, `--verify` or `--body` that would read back as a header field, a status, a `Verify:`/`Verified:` line or a sign-off is refused: a new artifact starts as Draft with every criterion pending. |
| `status` | One-screen summary: epics, stories by status, AC pass counts, open decisions, stale runs, Done stories whose merge is not on record, a story whose status `transition` never recorded (marked `?`, with a warning; the gate fails on it), and a computed state for the repo and each epic: `NO_WORK`, `IN_PROGRESS`, `WAITING_FOR_HUMAN`, `BLOCKED`, `FAILED`, `DELIVERY_COMPLETE`, `RELEASE_READY`, `RELEASED` or `CANCELLED` (see "What you do"). |
| `doctor` | A read: is this machine and repo set up for supervised operation (the hooks' `python3`, the guard hook, the human store, an enrolled human, a passphrase check). Exit 0 only when every line is ok. It checks the setup; it is no boundary. `docs/security/SUPERVISED-OPERATING-MODE.md`. |
| `dashboard [--out FILE] [--watch SECONDS]` | A read: writes the delivery state as one self-contained HTML page (default `nu-sdlc/dashboard.html`): what waits for a human (open decisions, Blocked stories, stale runs), each epic's Stages 01 to 06, a board by status, each story's Stages 07 to 12, reviews and the last 30 ledger events. It loads nothing and escapes every text. `--watch` renders again every SECONDS (5 or more) in the foreground until Ctrl-C, and the page reloads itself. It shows records, not proof. Do not commit the page. |
| `export [--format csv\|json] [--out FILE]` | A read: every epic and story as one row (id, type, title, status, tier, epic, points, Depends-On, Blast-Radius, Traces, criteria passed and total, the criteria) for a tracker such as Jira or Linear to import. A spreadsheet formula at the start of a cell is kept as text. The tracker's copy is a copy: nothing is read back from it. |
| `stale [<EP-id>]` | A read: names each BRD, PRD or FRD (the `doc=` of a `02/03/04 ok`) modified after a later Phase 1 stage logged `ok`, and the open stories of the epic when the change came after Stage 06. Exit 1 when any. It compares file times with the ledger, so it is a hint, not proof. What to do: `/nu-sdlc rescope`. The dashboard lists the same findings. |
| `feedback add <id> "text" [--by NAME]` / `feedback list [<id>]` | A person's comment on an epic, story or review, kept in the ledger under `feedback`; the orchestrator passes it to the next agent that works on the item. It is not authenticated and authorizes nothing. |
| `release sbom --tag <v>` | For a release a human recorded, runs the profile's `release.sbom` command (it gets `NU_SDLC_RELEASE_TAG` and `NU_SDLC_COMMIT`), keeps its stdout as `nu-sdlc/sbom/<tag>.json` when it is a CycloneDX or SPDX JSON document, and logs the file's sha256 with the tag and commit under the reserved name (the release's provenance record). Any other output is refused and nothing is recorded. The gate fails when a kept SBOM is changed or missing; `release state` shows the SBOM of the tip. The record is as strong as the ledger (HB3); no signed attestation is made. |
| `release smoke --tag <v> --env <name>` | After a human deployed a recorded release (or rolled back to one), runs the profile's `release.smoke` command against that environment (it gets `NU_SDLC_ENV`, `NU_SDLC_ENV_CLASS`, `NU_SDLC_RELEASE_TAG`, `NU_SDLC_COMMIT`), and `release.health` and `release.version_probe` when set, and logs the result under the reserved name with the environment's class (from `release.environments`, which refuses unknown names once set), the deployed commit, the smoke command's sha256, health, reason (`wrong-commit`, `wrong-artifact`, …) and a bounded failure tail. `release state` shows `post_deploy.by_class`: a class is verified only by a fresh (`release.max_age_hours`, default 24), passing, probed record of the base tip; a test record is never production. A failure exits 1, turns `release state` from `RELEASED` to `RELEASE_FAILED`, and makes `next` hand out only stories of a hotfix epic (others wait, exit 3) until a passing smoke or a human's authorized `release rollback`; after a rollback, a passing smoke of the release rolled back to sets `rollback_verified`, and the first smoke of another release after each authorized rollback logs one `rollback verified\|unverified` verdict (verified only when it passed, health did not fail, the environment is classified and the version probe shows the release rolled back to). nu-sdlc deploys and reverts nothing itself. |
| `release record --tag <v> [--by <who>]` | **Human** (passphrase). Runs the repo-wide `gate --release` again on the base branch's tip, then records that tip as released as `<v>`. Refused off the base tip, when the gate fails, before `RELEASE_READY`, and when anything the release stands on changed while the passphrase was asked: the base tip, the checkout's commit, an epic, story or review file, `config.json`, the decisions, the stage registry, or the ledger beyond the authorization itself. Each refusal is logged under the reserved name (`release record refused reason=…`, one of a kind a minute) and a record is followed by `release record ok <v> commit=… gate=ok gate_at=…`. |
| `review restamp <RV-id> [--by <who>]` | **Human** (passphrase). A recorded review file that was changed (beyond line endings, trailing spaces and blank lines) blocks its story; this records the file as it is now. For a file that is gone it withdraws the review, which then counts as no review at all. The record cites the authorization. |
| `transition <id> <status>` | Move a story (`Draft → Ready → In Progress → Verified → Done`, or `Blocked`; `Abandoned` from Draft, Ready or Blocked, final and a human's move), enforcing invariants and the transition map. Ready needs a security review on record at async-review or above when `security_review_required` is on (a new repo). A Blocked story with an open decision of its own leaves Blocked only once a human resolves it, or abandons the story. |
| `tier <id> <tier> [--stage S --by A]` | Set a story's tier (Architect/QA seats). Refuses to loosen; logs itself as an `info` event, so it does not end the stage. |
| `depends <id> --on US-…,US-…` | Set a story's `Depends-On` (Stage 08); `next` will not offer it until those are Done. |
| `field <id> Blast-Radius "<paths>"` | Set a story's `Blast-Radius`: the file paths, folders or globs it may change (Stage 09, `quick`, `hotfix`; `nu-architect` widens it at Stage 12). Entries are normalised (`./` stripped); `..`, an absolute path and an entry that covers the whole repository or starts with a wildcard (`*`, `.`, `*.py`) are refused, and so is a value that does not cover what the story has changed. An agent's act, logged; `new story --field Blast-Radius=…` applies the same rules. `new story` and `adopt` log a story's tier and radius when they create it, also an empty radius, and the gate fails a story whose file holds another radius or a looser tier than the one on record (an edit outside the CLI); a story created before this was logged is judged only by what was logged since. `plan` reads it with the measured paths; a story without it never runs at the same time as another. Only this field. |
| `verify run <id>` · `verify mark <id> --ac N [--by <who>]` | Execute every `Verify:` line and write `Verified:` as `yes (<date> @<sha7>)`, the commit it ran on (in git, refused on a checkout with uncommitted changes); or record a manual AC. `mark` is **Human** (passphrase). A manual AC counts only when the ledger holds the mark; a hand-written manual line fails the gate. |
| `verify base` | Stage 12, after a local merge: the repo's test command on the base branch, logged with the commit (`FAILED` reads it). `nu-integrator` runs it instead of the test command. |
| `verify floor <id>` | Stages 11 and 12. On the story's current commit: run the profile's test, lint, format, typecheck, sast and deps commands (a test command that fails and then passes on one re-run is `flaky`, which raises an autonomous story to async-review; when `config.json` has `security_checks`, which `init` now writes, an absent `sast` or `deps` command fails the floor of an async-review or hard-gate story; an older repo requires none), scan the files the story changed for secrets, run the test guard (a finding raises the tier to hard-gate), and match the changed paths against `sensitive_paths` (a match raises an autonomous story to async-review) and `not_quick_paths` (a match in a quick story fails the floor and defers a decision). Both lists come from `config.json`, with defaults. With `architecture_rules` in `config.json` (a human's policy), a list of rules: `{"name", "from", "not_to"}` (path globs: an import a changed Python or JS/TS file makes into a forbidden part fails the floor), `{"name", "no_cycle"}` (an import cycle among those files that runs through a changed file fails the floor) and `{"name", "new_dependency": "review"}` (a dependency a changed `package.json`, `requirements*.txt`, `pyproject.toml`, `go.mod` or `Cargo.toml` adds raises the story to async-review). Files the story did not change are not judged. Logs the result with the commit id. Runs only on the story's branch. Exit 1 on a failed command, a secret, a profile with no test command, or a story with no start commit (`branch start` writes it). |
| `branch start <id>` | Stage 10. Create the story branch from `base_branch` (from `origin/<base>` when that is ahead), or switch to it, and write the story's `Branch` and `Base-SHA`. Refuses a working tree with uncommitted changes, and a switch that would change a tracked `nu-sdlc/` folder. |
| `pr preview <id>` · `pr open <id> [--ready] [--by <who>]` · `pr sync <id>` | `preview` writes `nu-sdlc/pr/<id>.md`; for a Verified story only when `gate --release --story <id> --check` is clean (else exit 1 with the violations). `open` is **Human** (passphrase) and needs the same check clean before it asks. It pushes the branch and opens a draft pull request with `gh`: a title, an empty body. `sync` reads the pull request: merged → `Done`; changes requested → back to Stage 10, one time for each review; closed without a merge → the `PR` field is cleared. |
| `interview record <EP-id> --area A --q "..." --a "..."` · `cover <EP-id> --area A --by <file>` · `show` · `status` · `confirm <EP-id> --by <who>` · `close <EP-id>` | The Stage 01 interview. `status` prints `closed`, `open` or `exempt` (exit 1 when open). `confirm` records the human's yes to the read-back; the main session runs it only after the human has said yes. Run by an enrolled human at a terminal, it asks for the passphrase and the confirmation cites it. `close` fails unless every area is answered or covered and the read-back is confirmed. The ledger records of `confirm`, `depth` and `close` go under the reserved name `nu-sdlc`, so `nu-sdlc log` cannot copy them; the close still counts for `nu-interviewer` in the agent statistics. |
| `decision defer <story or epic> "q" --option a --option b` · `list [--all]` · `resolve <id> "answer" [--by <who>]` | Deferred human decisions. `resolve` is **Human** (passphrase). |
| `decision decide <id> "answer" --basis B --reason R --by <who>` | `nu-decision-maker`'s answer to a deferred decision. The basis must be `<EP-id>#Q<nn>` of an interview whose read-back a human confirmed with the passphrase, or `business-context/<file>.md` / `architecture-principles/<file>.md` that is tracked, unchanged and the same as in the base branch. With no such basis, the decision waits for a human. |
| `log <stage> <agent> [<id>] <started\|ok\|fail\|deferred\|info> [--note …]` | Append to the event ledger. `info` records a fact and does not move the story. A note that reads as a human-only record (the gate would check it for an authorization) is refused; the command that does the act writes it. Refused too: the reserved agent name `nu-sdlc`, the `usage` stage, and a note starting `read-back confirmed`, `interview closed` or `interview depth`, or like the CLI's level-5 evidence (`auth-check`, `auth-refused`, `service ran`, `service refused`, `sbom check`, `claim granted`, `claim refused`, `claim conflict`, `claim released`, `release record ok`, `release record refused`), under any name and stage: those records are the CLI's own. |
| `history [--stage S] [--agent A] [--artifact-id ID] [--limit N]` · `history --summary` | Query the ledger; or cycle-time and rework-rate per stage. |
| `fit <EP-id> --small yes\|no --no-data-store yes\|no --no-shared-contract yes\|no --no-signin-payment-infra yes\|no --by <who>` | Record the four lines of the quick lane's fit check. A story of a quick epic is refused without a record that holds, and the gate reports one. A record that says it fits after one that said it does not is a human's: it asks for the passphrase at a terminal. |
| `review request <US-id\|EP-id> --kind code\|security --by <agent>` | Ask for a review: logs the kind, the story's tip and a hash of its measured paths under the reserved name. Refused when the tip is unknown, the paths cannot be measured or the checkout has uncommitted changes. One request, one review. |
| `next` | The loop's next story, or why to stop. Exit 0 work (`"stale": true` when the former run of its stage died) · 3 awaiting a human, `session-limit` (the CLI counts the stories it hands out) or `budget` (recorded spend reached `budget.usd_total`; a story that reached `budget.usd_per_story` waits on its own) · 4 all done · 5 paused. No state folder is an error (exit 1). |
| `usage record <US-id> <agent> --model M [--provider P] [--tokens-in N] [--tokens-out N] [--tokens-cached N] [--usd X] [--duration-sec S] [--source agent\|estimate]` · `usage show` | One agent run's model usage, as reported, in the ledger; an absent number is unknown, never zero. `--source provider` and the reserved agent name `nu-sdlc` are refused here. `usage record-run` writes its provider usage under `nu-sdlc` with the run's agent last in the note (`agent=<name>`), and that agent is the one counted. `show`: totals by agent, model, story and source, the spend, the budget limits and the cost per Done story. nu-sdlc does not verify the numbers (`docs/platform/MODEL-AND-COST-GOVERNANCE.md`). |
| `usage scorecard` | Rework rate per agent and per model: the failed share of the `ok` and `fail` stage outcomes each one logged, with its recorded runs and cost. A model is named only when one model ran on that story (the agent's own runs, else the supervisor's session); otherwise the outcome counts under `unknown`. The CLI's own route events do not count. |
| `usage suggest-models` | Advisory, writes nothing: from the scorecard, a model per class for `models.*` (strong: the lowest rework rate; standard and light: the cheapest per ok outcome within 0.05 and 0.10 of that rate), only for models with 10 or more stage outcomes on record and never on an unknown cost, with the `profile set` commands a human runs to apply it. |
| `usage record-run <log> [--story <US-id>] [--agent <name>]` | The supervisor's record of one agent session (`scripts/run.sh`): reads the session's own json or stream-json `result` line and records its model, tokens, cost and duration with source `provider`. It reads only a log in the supervisor's folder of the state root's ledger, which agents cannot write. A log with no result line records nothing and says so. Every call ends in `run usage recorded` or `run usage unrecorded ... why=no-result\|unreadable\|refused` under `nu-sdlc` (level-5 M1). |
| `supervisor record <file>` | Called by `scripts/run.sh`, not by hand: judges one decision file the supervisor wrote in its own folder (`nu-sdlc/.ledger/supervisor/`, the only place it reads, as `usage record-run`) and removes it. A step decision (what `next` returned and whether run.sh launched, waited or stopped) becomes `supervisor step held` or `supervisor step diverged` under `nu-sdlc` (level-5 E4); a usage-limit or fast-death decision (fallback, sleep, give up), judged with the reset read again from the session's log, becomes `supervisor limit fallback\|sleep\|gave-up` or `supervisor limit misrouted` (C4). A file elsewhere is refused and records no verdict. |
| `projects add [--name N]` · `projects list` · `projects remove <name>` | A machine-wide list of the repositories nu-sdlc manages (`~/.config/nu-sdlc/projects.json`, or `$NU_SDLC_PROJECTS`): names and paths only, each project identified by its own ledger id. `list` shows each one's story counts, or `replaced` when another project now sits at its path, or `missing`. Each project keeps its own state; no command acts on two at once. Each `add`/`remove`, and each meeting with a replaced path, leaves one `registry` record in that repository's own ledger (U5), never another project's. |
| `plan [--epic EP-…]` | A read: each open story with its lane, the stage to enter, the owning agent, what it waits for and why it runs alone (`runs_alone`); the stories that can run now; `parallel_groups`, the stories that may run together (no `Depends-On` between them, declared and measured paths that do not overlap); what waits for a human; the session budget. |
| `agents [--agent <name>]` | A read: one row per agent from its frontmatter and the stage registry (tools, skills, model, seat, stages, routing, what it may spawn). |
| `next --parallel N --claimant <name>` · `release-claim <US-id> --claimant <name>` | Parallel run: up to N stories that do not depend on each other, each claimed for `<name>`. Exit 6 = all claimed. `release-claim` frees a story and refuses one another claimant holds. Each new lease, refused write or release (one of a kind a minute), freed lease and double claim (a grant while the ledger shows another live grant) is logged under the reserved name (`claim granted\|refused\|released\|conflict`). |
| `merge-lock acquire\|release --by <name>` | Parallel run: one merge into the base branch at a time (`nu-integrator`). |
| `route <stage> <id> [--note …]` | A stage failed: `retry` (with which agent), `reassess` before the last retry of Stages 10 and 11 (`agent` diagnoses, then `then` retries; not an extra attempt), or `exhausted` → Blocked + deferred decision. Bounded by the registry. `route 12-release` after a failed release re-check on the story's current commit sends the story back to In Progress, counts against Stage 11 and answers `reassess` first; `next` resumes it at Stage 10. |
| `pause [--by <who>] [--note …]` · `resume [--by <who>]` | **Human** (passphrase). Stop / restart `nu-sdlc next`. |
| `human enroll --name <n> [--by <who>]` · `human audit [--name <n>]` | **Human.** Enroll a human (passphrase twice; a later enrollment needs an enrolled human's passphrase too), or recompute the check value of every authorization and the ledger hash before each (exit 1 on a failure). `--by <who>` names the enrolled human on every human-only command; with one enrolled it may be left out. |
| `signoff <id> [--by <who>]` | **Human** (passphrase). Record `Operator-Signoff` for a hard-gate story, as a review. A sign-off review does not count as the independent review. |
| `scan` | Agent tool-grant coverage, hand-written state lines, secret patterns. |
| `tier-gate` | Tier monotonicity only. |
| `gate [--release] [--story <id> [--check]]` | Every invariant including `scan`. `--story` judges one story: its own violations, the repo-wide checks (unparsable files, the decisions file, the index, the human authorizations, the scan) and the violations of every Done story; other open stories' violations are printed apart and do not fail it. The commit check before `git commit` does the same on a branch a story owns. `--release` re-checks `Verify:` lines without writing the story file (one ledger event per story with the commit; only where the checkout holds the story's branch tip, or for a Done story the base branch's tip, else "cannot re-verify"; never on a checkout with uncommitted changes) and requires operator sign-off wherever the tier needs one — repo-wide (a product release; logs its result with the commit), or one story with `--story` (Stage 12), which also requires a verify floor pass, evidence and no undeclared path on the story's current commit. `--check` (with `--release --story`) runs nothing and writes nothing: it reads whether that gate passed on the story's current branch tip (`nu-integrator`). Exit 1 on any violation. |
| `index [--check]` | Regenerate `INDEX.md` from the files, or fail if it is stale. |
| `backup create <dest>` · `backup verify <archive> [--expect-head H] [--json]` | A read of the state: `create` copies every regular file of `nu-sdlc/` (artifacts, `config.json`, `.ledger/`) into a new `<dest>/nu-sdlc-backup-<UTC time>-<random>/` with a `MANIFEST.json` (the sha256 and size of each file, the ledger's chain head, line count and sha256), holding the ledger and config locks; it refuses a `<dest>` inside the state folder and writes nothing into the repository. `verify` re-hashes every file, fails on a changed, missing, added or linked file, re-walks the copy's hash chain, compares the head with the manifest and with `--expect-head` (a head you recorded elsewhere: the manifest is not signed), and says how the backup's ledger stands to this repository's (`same`, `behind`: a restore would drop events, `ahead`: the live ledger was cut back, `diverged`, `other-project`) and whether restoring it would trip this machine's audit checkpoint. Exit 1 on a problem. There is no restore command: a restore is a human's manual procedure, and the guard refuses an agent that copies a backup's state out or removes a backup ([Backup and recovery](#backup-and-recovery)). |
| `install [--assets DIR] [--no-hooks] [--mcp] [--progress] [--flow]` · `install --user [--hooks]` · `hooks install` | (Re)install agents, skills, registry and hooks into this product repo; `--user` installs the skill and agents into `~/.claude` for every repo. With `--assets`, `--mcp`, `--user`, `--progress` or `--flow`, or from a source that is not the package's own checkout, it is **Human** (passphrase of a human enrolled in `--root`). |

---

## Agents

42 flat Markdown files in `agents/`, in Claude Code's native subagent format. The contract every
file follows is `agents/_contracts/AGENT-CONTRACT-SPEC.md`; `nu-sdlc scan` enforces it.

```markdown
---
name: nu-developer
description: Routes a ticket to the right implementation specialist …
tools:
  - Read
  - Write
  - Edit
  - Bash
  - Grep
  - Glob
  - Agent(nu-frontend-engineer, nu-backend-engineer, nu-fullstack-engineer, nu-database-engineer, nu-mobile-engineer)
skills:
  - nu-skill-code-standards
maxTurns: 120
---

# nu-architect
**Stage 05 (Architecture).** …

## Inputs
## Outputs
## Rules
- … cites the specific AGENTS.md rule and `nu-sdlc` command it is responsible for
```

| Phase | Agents |
|---|---|
| Planning | `nu-interviewer` · `nu-business-analyst` · `nu-prd-creator` · `nu-architect` · `nu-security-architect` · `nu-compliance-reviewer` · `nu-tech-lead` · `nu-product-manager` · `nu-estimator` |
| Design | `nu-ux-researcher` · `nu-ui-designer` · `nu-accessibility-engineer` |
| Development | `nu-developer` → `nu-frontend-engineer` · `nu-backend-engineer` · `nu-fullstack-engineer` · `nu-database-engineer` · `nu-mobile-engineer` · `nu-devops-engineer` · `nu-cloud-engineer` · `nu-data-engineer` · `nu-dependency-engineer` · `nu-content-writer`; with `install --flow`, `nu-developer` may also start the `savvy-flow:savvy-*` workers |
| Testing & Security | `nu-qa-reviewer` → `nu-code-reviewer` · `nu-qa-automation-engineer` · `nu-appsec-engineer` · `nu-pentest-engineer` · `nu-performance-engineer` · `nu-api-contract-engineer` · `nu-environment-engineer` · `nu-compliance-reviewer` |
| Release | `nu-release-agent` → `nu-release-manager` · `nu-technical-writer` · `nu-finops-engineer`; `nu-integrator` |
| Operations | `nu-sre-engineer` · `nu-secops-analyst` · `nu-finops-engineer` · `nu-incident-commander` |
| Discover / hotfix / maintain | `nu-product-manager` · `nu-market-researcher` · `nu-estimator` / `nu-incident-commander` / `nu-dependency-engineer` |
| Any stage | `nu-decision-maker` (answers a deferred decision that has a written basis) |
| Advisory (no stage) | `nu-engineering-manager` · `nu-technical-writer` |

What the frontmatter enforces, mechanically: `tools` is an allowlist (Claude Code inherits *every*
tool, including `Agent`, when it is omitted — `nu-sdlc scan` fails on a missing one); only the five
coordinators carry `Agent(...)`, and their lists are generated from `specialist_routing` and tested
for equality (`nu-developer`'s list also names the five opt-in `savvy-flow:savvy-*` workers, and no other agent may) (Claude Code does not enforce the list at run time for an agent running as a subagent, so it is a rule the coordinator follows); `skills` preloads the
knowledge modules that claim each agent (tested both directions); `maxTurns` bounds a runaway
agent — when hit, the agent stops and the coordinator routes it through `nu-sdlc route`.
`nu-sdlc scan` also fails if an agent's `tools` stops covering the files its own `## Outputs`
promises, or its conduct block drifts from the spec.

---

## Operating rules

`AGENTS.md`, in one line each — the file is the source of truth:

1. State is decided by `python3 -m nu_sdlc`. Never hand-write an id, `Status:`, `Verified:` or `Operator-Signoff:`.
2. Every story carries a tier set by the Architect seat. Tier only tightens.
3. Async-review or above, or anything touching auth / payments / PII / a shared contract: the Security seat reviews first. The record is a `nu-security-architect` `ok` event; Ready is refused without it.
4. Ground the PRD in `business-context/`; cite `architecture-principles/` (the repo's own file, else the installed copy in `.claude/architecture-principles/`). Never invent a business rule.
5. A judgment call is deferred with `nu-sdlc decision defer`, not guessed. Work continues.
6. A seat never reviews its own work. Done needs an independent review with `Verdict: pass`, and the latest one not a fail.
7. Release is `nu-sdlc gate --release`. A hard-gate story ships only with a human-written `Operator-Signoff:`.
8. Python 3.10+ and nothing else for `nu_sdlc/`. No dependency without a decision record.
9. A story is released only when `nu-sdlc verify floor` passed on its current commit, its evidence is for that commit and its changed paths are inside its `Blast-Radius`; it is Done only once merged.

Rules 1, 2, 3, 5, 6, 7 and 9 are enforced mechanically (hook + gate + loop); the others are cited
inside the agent that carries them. `AGENTS.md` also gives the order of authority for a decision.

### Backup and recovery

The state folder `nu-sdlc/` (artifacts, `config.json`, the hash-chained ledger) is the system of
record; git holds only what was committed, and never the ignored lock files or `human-turns`. Take a
verified backup outside the repository and record its chain head somewhere else:

```bash
nu-sdlc backup create ~/nu-sdlc-backups/myproduct        # prints the folder and the chain head
nu-sdlc backup verify ~/nu-sdlc-backups/myproduct/nu-sdlc-backup-<time>-<id> --expect-head <head>
```

Restore is **human-only and manual**, by design: restoring can rewind the ledger, and with it the record
of human authorizations. The procedure (stop agents, verify, set the damaged state aside, copy the
backup's `nu-sdlc/` back, `gate`, `human audit`, record the restore with a `pause --note`), what to do
when the backup is `behind` the live ledger or trips the audit checkpoint, what a backup does not
hold (the human store and keychain), and the retention schedule are in
[`docs/platform/BACKUP-AND-RECOVERY.md`](platform/BACKUP-AND-RECOVERY.md).

---

## Testing and quality gates

```bash
scripts/validate.sh                  # the whole convergence check below, exit 0 = no findings
python3 -m pytest nu_sdlc/tests -q     # state core, ledger, loop, install, scan, hooks, prompt/agent lints
python3 -m nu_sdlc scan                # this repo's agents/skills/seats + secrets
python3 -m nu_sdlc gate                # everything
```

`scripts/validate.sh` runs everything that has ever caught a real defect in this repo: the suite in
both environments (with and without `CLAUDECODE=1`), scan and gate, a cross-check that every
`nu-sdlc` command the prompts and agents name exists and is allowed or blocked by the hook exactly as
intended, a stale-text sweep, registry consistency, and a fresh install with a hard-gate story
driven end to end — including an agent's refused sign-off and a human's accepted one.

`nu_sdlc/tests/test_memory_scan.py::test_real_repo_passes_scan` runs `scan` against this repo's own
`agents/` — any agent file that regresses fails the suite.

**CI runs it in parallel.** `.github/workflows/ci.yml` splits the suite into 8 shards per environment
(16 jobs on a pull request), with `python3 scripts/test-shard.py <k> <n>`: it collects the suite once
and cuts the test ids into contiguous slices of about equal time (per-file times in
`scripts/test-durations.json`; refresh it from a full run's junit files when files grow), so every test
runs in exactly one shard. A `checks` job runs the rest of `validate.sh` (`VALIDATE_TESTS=sharded`
skips its test step). The required status check `test (<python>)` passes only when every shard and
the checks passed. Locally, `scripts/platform-evidence.sh host <python> <shards>` shards by file.

---

## Working in this repository

This repo defines **how** agents think across every engagement, not **what** any one of them
builds. Delivery state, PRDs and tickets live elsewhere. See `CLAUDE.md` for the content rules
(page limits, normative language, file naming) and the workspace convention, and
`agents/_contracts/stage-registry.json` before changing any routing.

Branches: `agent/<name>/<description>` for one agent, `principles/<domain>/<description>`,
`feature/<description>`, `fix/<description>`. One agent per PR, with before/after evidence.

---

## Status and roadmap

**Done** (see `agents/_docs/orchestrator-audit-and-requirements.md` for the audit, the
requirements, and a self-review log):

- The earlier `nu_sdlc/orchestrator.py` experiment on the `google.antigravity` SDK was found never to
  have run against the real SDK and was removed; this Claude-Code-native path is the system.
- Event ledger, hooks, scan, triggers, packaging, and the tool-grant fixes on the five agents the
  scan caught.
- The loop itself: `nu-sdlc next` / `nu-sdlc route` / `pause` / `resume` / `signoff`, the installer that
  puts agents and skills where Claude Code looks, stage prompts 06–13 rewritten with their exact CLI
  calls and bounded failure branch, and the human-only boundary in the hook.

**Open:**

- `maxTurns` defaults (120 coordinators / 80 leaf) are a safety bound chosen without run data;
  tune from `nu-sdlc history` once real engagements have run.
- A live Claude Code session in an installed product repo, watching `nu-developer` spawn a
  specialist with the hooks firing — the one check a simulation cannot replace.

<div align="center">
  <p><i>State is decided by code. Agents write prose and code. Humans sign what matters.</i></p>
</div>
