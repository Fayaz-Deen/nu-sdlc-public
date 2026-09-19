<div align="center">
  <h1>Faylo ADLC</h1>
  <p><strong>An autonomous, gate-checked software delivery lifecycle for Claude Code</strong></p>
  <p>
    <a href="https://python.org"><img src="https://img.shields.io/badge/python-3.10+%20·%20stdlib%20only-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+, stdlib only" /></a>
    <a href="https://docs.claude.com/en/docs/claude-code"><img src="https://img.shields.io/badge/runs_on-Claude_Code-D97757.svg?style=for-the-badge" alt="Claude Code" /></a>
    <img src="https://img.shields.io/badge/tests-89_passing-success.svg?style=for-the-badge" alt="89 tests" />
  </p>
</div>

One line in — `/faylo-sdlc start "User authentication via OAuth"` — and 28 specialised Claude Code
subagents take it through BRD, PRD, FRD, architecture tier, tickets, implementation, verification
and release across 13 stages. A human signs only the gates that need a human. Every id and every
state line is written by code, not by an agent, and a hook blocks the agent that tries.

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

Three responsibilities, kept strictly apart and enforced in code:

| Who | Does | Never does |
|---|---|---|
| **Scripts** (`faylo/`) | Allocate ids. Own every `Status:`, `Verified:` and `Operator-Signoff:` line. Keep the index. Execute acceptance criteria. Run the gate. Keep the event ledger. | Write prose or product code. |
| **Agents** (`agents/faylo-*.md`) | Write the BRD/PRD/FRD, assign the tier, break down tickets, write and review code, run the CLI to move state. | Hand-write an id or a state line. A `PreToolUse` hook blocks the attempt. |
| **Humans** | Answer deferred decisions in batch. Sign hard-gate releases with an `Operator-Signoff:` line. | Author the BRD/PRD/FRD by hand or hand off between stages — the default path never waits. |

There is **no daemon**. Autonomy comes from three things that outlive any single session: a
persistent event ledger, native Claude Code hooks installed into every product repo, and
deterministic checks inside the gate.

---

## Architecture

```mermaid
graph TD
    A["One-line request<br/>/faylo-sdlc start &quot;...&quot;"] --> S["skills/faylo-sdlc-workflow<br/>13 stage prompts"]
    S -->|"stage-registry.json<br/>owner · specialist_routing · triggers.on_fail"| AG["agents/faylo-*.md<br/>28 Claude Code subagents"]
    AG -->|"python3 -m faylo<br/>new · transition · verify · decision · log"| CORE[("faylo/ state core<br/>epics · stories · reviews<br/>.ledger/events.jsonl")]
    CORE -->|"faylo status"| H1["SessionStart hook"]
    H1 -.->|"injected as context"| AG
    AG -.->|"Bash · Edit · Write · MultiEdit"| H2{"PreToolUse hook"}
    H2 -->|"hand-written id / state line,<br/>or edit to a CLI-owned file"| X["blocked · exit 2"]
    H2 -->|"anything else"| OK["allowed"]
    CORE --> G["faylo gate<br/>invariants + scan"]
    G -->|"hard-gate tier"| HUMAN["human Operator-Signoff"]
    HUMAN --> R["faylo gate --release"]
    CORE -->|"faylo history --summary"| EM["faylo-engineering-manager<br/>cycle time · rework rate"]
```

### Layers

| Layer | Where | Guarantees |
|---|---|---|
| **Orchestration** | `skills/enterprise-skills/faylo-sdlc-workflow/` + `agents/_contracts/stage-registry.json` | Which agent owns each stage; which specialists it may route to (`specialist_routing`); who is re-invoked when a stage's `faylo` command fails (`triggers.on_fail`). The JSON is the single source of truth — agent files point at it instead of keeping copies. |
| **Agents** | `agents/faylo-*.md` | 28 flat Claude Code subagents. Each declares its tools, inputs, outputs, and the specific `AGENTS.md` rule and `faylo` command it is responsible for. |
| **State core** | `faylo/` | Ids, status transitions with invariants, `Verify:` execution, tier monotonicity, deferred decisions, the index, the gate. Python 3.10+, zero runtime dependencies. |
| **Memory** | `faylo/memory.py` → `faylo log`, `faylo history` | Append-only JSONL event ledger under `faylo-sdlc/.ledger/`. Backs real cycle-time and rework-rate numbers. Survives sessions. |
| **Hooks** | `faylo/hooks.py` → `.claude/settings.json`, installed by `faylo init` | `SessionStart` injects `faylo status`; `SessionEnd` closes the session event; `PreToolUse` blocks hand-written state and edits to CLI-owned files. |
| **Scan** | `faylo/scan.py` → `faylo scan`, also inside `faylo gate` | Agent tool grants cover their declared outputs; no state line outside a state root; no secret pattern in tracked files. Deterministic, git-scoped, tested. |
| **Context** | `business-context/`, `architecture-principles/`, `seats/`, `AGENTS.md` | What agents ground PRDs in, cite in designs, and the eight operating rules. |

---

## Repository layout

```
faylo-sdlc/                        ← this repo: HOW agents think (Layer 1). No application code.
├── faylo/                         # faylo-core — stdlib Python, decides state
│   ├── cli.py                     #   python3 -m faylo <command>
│   ├── artifacts.py               #   epics / stories / reviews: parse, create, set fields
│   ├── ids.py · index.py          #   id allocation; INDEX.md regenerated from the files
│   ├── status.py · tier.py        #   transition invariants; tier monotonicity + ledger
│   ├── verify.py · gate.py        #   run Verify: lines; every invariant, one exit code
│   ├── decisions.py               #   defer / list / resolve human decisions
│   ├── memory.py                  #   event ledger: log, history, cycle time, rework rate
│   ├── scan.py                    #   deterministic agent-contract / state-line / secret checks
│   ├── hooks.py                   #   canonical Claude Code hooks + idempotent installer
│   ├── _hooks/block_handwritten_state.py   # the PreToolUse hook itself
│   └── tests/                     #   89 tests (pytest)
├── agents/
│   ├── faylo-*.md                 # 28 subagents (Claude Code native format)
│   ├── _contracts/stage-registry.json      # stage → owner, specialist_routing, triggers
│   ├── _contracts/WORKSPACE-CONVENTION.md
│   ├── _templates/                # brd / prd / frd / one-pager templates
│   └── _docs/                     # audit + requirements, decision records
├── skills/enterprise-skills/
│   ├── faylo-sdlc-workflow/       # the orchestration skill: SKILL.md + stages/01..13
│   └── faylo-skill-*/             # 21 knowledge modules (EARS, INVEST, TDD, STRIDE, …)
├── business-context/              # per-product / per-engagement rules agents ground in
├── architecture-principles/       # normative, engagement-agnostic constraints
├── seats/                         # five seat cards: engineering, qa, product, architect, security
├── AGENTS.md                      # the eight operating rules
├── CLAUDE.md                      # content rules for this repo
├── .claude/settings.json          # this repo's own hooks (generated by faylo hooks install)
└── pyproject.toml                 # pip install -e .  → `faylo` importable anywhere

your-product/                      ← any product repo (Layer 2). Delivery state lives here.
├── faylo-sdlc/                    # created by `faylo init` — written only by python3 -m faylo
│   ├── epics/ · stories/ · reviews/
│   ├── .ledger/events.jsonl · .ledger/tier-ledger.json
│   ├── decisions.jsonl · config.json · INDEX.md
└── .claude/settings.json          # hooks installed by `faylo init`
```

---

## The pipeline

Six phases, thirteen stages. Stages 01–06 run back to back from the one-liner with no manual
document authoring; 07–12 run per ticket, gated only where the tier `faylo-architect` assigned
requires a human; 13 runs continuously and feeds new work back into 01.

| Phase | Stages | Owner |
|---|---|---|
| 1 Planning & Requirements | 01 Clarify (optional) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | `faylo-business-analyst`, `faylo-prd-creator`, `faylo-architect` (+ `faylo-security-architect`, `faylo-tech-lead`) |
| 2 Design | 07 Design (UI tickets only) | `faylo-ux-researcher`, `faylo-ui-designer`, `faylo-accessibility-engineer` |
| 3 Development | 08 Dependencies → 09 Planning → 10 Implementation | `faylo-architect`, `faylo-tech-lead`, `faylo-developer` → one specialist engineer |
| 4 Testing & Security | 11 Verification | `faylo-qa-reviewer` → qa-automation / appsec / pentest / performance / accessibility |
| 5 Release | 12 Release | `faylo-release-agent` → devops / cloud / release-manager / data |
| 6 Operations | 13 Observe (continuous) | `faylo-sre-engineer`, `faylo-secops-analyst`, `faylo-data-engineer` |

### Autonomy tiers

`faylo-architect` assigns one of three tiers at Stage 05; a tier may later **tighten**, never loosen
(`faylo tier-gate` enforces it):

| Tier | Ships when |
|---|---|
| `autonomous` | Acceptance criteria pass. No human touch. |
| `async-review` | A review by a seat other than the author exists (`faylo new review`, Author ≠ Reviewer). |
| `hard-gate` | The above **and** a human-written `Operator-Signoff: <name> <date>` line in a review. |

Anything touching auth, payments, PII or a shared contract is never `autonomous`.

### Every state change is a CLI call

| Stage | Command |
|---|---|
| 06 | `faylo new epic "..."` · `faylo new story "..." --epic EP-… --tier <tier> --ac "..." --verify "shell <cmd>"` |
| 09 | `faylo transition US-… Ready` — fails unless every AC has a `Verify:` line |
| 10 | `faylo transition US-… "In Progress"` · a judgment call → `faylo decision defer US-… "question" --option a --option b`, and work continues |
| 11 | `faylo verify run US-…` → `faylo new review "..." --story US-… --author <seat> --reviewer <other seat> --verdict pass` → `faylo transition US-… Verified` |
| 12 | `faylo gate --release` |
| every stage | `faylo log <stage> <agent> <id> started\|ok\|fail\|deferred` · `faylo gate` before each commit |

---

## The autonomy layer

### Memory — the event ledger

Every stage logs itself. The ledger is append-only JSONL at `faylo-sdlc/.ledger/events.jsonl`; a
partially written line from a crashed process can never corrupt the history before it, and the
reader skips any line that isn't a well-formed event rather than failing.

```jsonc
{"ts": "2026-09-19T21:40:55Z", "stage": "10-implementation", "agent": "faylo-developer",
 "artifact_id": "US-2FWMQ211J8JH", "outcome": "ok", "note": ""}
```

| Field | Values |
|---|---|
| `outcome` | `started` · `ok` · `fail` · `deferred` |
| `ts` | UTC, RFC 3339. Durations use `calendar.timegm`, so a DST boundary never shifts a number. |

```bash
faylo log 11-verification faylo-qa-reviewer US-… fail --note "AC2 failed: timeout"
faylo history --stage 11-verification --limit 20
faylo history --summary      # {"events": N, "cycle_time_seconds_by_stage": {...}, "rework_rate_by_stage": {...}}
```

`faylo-engineering-manager` reports from `faylo history --summary` and is instructed to say
"insufficient history" rather than estimate when the ledger is thin. Logging refuses to run in a
directory that `faylo init` has not initialised — logging never creates delivery state on its own.

### Hooks — native Claude Code, installed by `faylo init`

Defined once in `faylo/hooks.py`; `faylo init` (and `faylo hooks install`) merges them into the
product repo's `.claude/settings.json` idempotently — an existing file keeps every hook it already
had, invalid JSON is refused rather than clobbered, and running install twice changes nothing.

| Hook | Matcher | Does |
|---|---|---|
| `SessionStart` | — | Logs a `session … started` event and prints `faylo status`, which Claude Code injects as context. Every session opens knowing the delivery state. |
| `SessionEnd` | — | Logs the matching `ok`, so `faylo history --summary` reports session durations too. |
| `PreToolUse` | `Bash\|Edit\|Write\|MultiEdit` | Runs `faylo._hooks.block_handwritten_state`. **Exit 2 blocks the tool call** and the reason is shown to the agent. |

What the `PreToolUse` hook blocks — and only this:

| Tool | Blocked | Allowed |
|---|---|---|
| Bash | A command that mentions a protected line (`Status:`, `Verified:`, `Operator-Signoff:`, in plain or `**bold**` form) or an artifact id header **and** contains a write idiom (`>`, `>>`, `tee`, `sed -i`, `perl -pi`, heredoc into a file). | `grep Status story.md`, `cat story.md`, `echo` with no redirection, and any `python3 -m faylo …` call. |
| Edit / Write / MultiEdit | Any write to a CLI-owned file under a state root (`INDEX.md`, `config.json`, `decisions.jsonl`, `.ledger/`). Under `epics/ stories/ reviews/`: new content carrying a protected line or an id header. | The story body. `- **Verify:** …` lines (author-written by design). `> **Tier:** …` (AGENTS.md rule 2 gives Tier to the Architect seat). Any file outside a state root. |

Anything unexpected — unknown tool, unreadable payload, `faylo` not importable — **fails open**
(exit 0), so a hook can never wedge a session.

### Scan — deterministic checks inside the gate

`faylo scan` runs three checks and `faylo gate` includes them, so they block exactly like every
other invariant:

1. **Tool-grant coverage.** Every `agents/faylo-*.md` whose `## Outputs` names a file path grants
   a tool that can write it (`Write`, `Edit`, `MultiEdit` or `Bash`). This is the bug class that
   had left five agents unable to produce their own declared outputs.
2. **Hand-written state lines.** A `Status:` / `Verified:` / `Operator-Signoff:` line — plain or
   in the real `> **Status:**` form — outside a product's `faylo-sdlc/` state root, in any agent,
   skill, seat, business-context or architecture-principles file. `_docs/` and `_templates/` are
   exempt.
3. **Secret patterns.** OpenAI/Anthropic-style keys, GitHub classic and fine-grained tokens, AWS
   access key ids, Google API keys, Slack tokens, private-key blocks.

Scope is `git ls-files` (tracked + untracked-not-ignored) when in a checkout, else a walk with a
fixed exclusion list; files over 2 MiB or with a NUL in the first 8 KiB are skipped. `faylo gate`
runs before every commit, so this stays proportional to source, not to the checkout.

### Triggers — failure hand-off without a daemon

`agents/_contracts/stage-registry.json`:

```json
"specialist_routing": {
  "10-implementation": ["faylo-frontend-engineer", "faylo-backend-engineer", "faylo-fullstack-engineer", "faylo-database-engineer", "faylo-mobile-engineer"],
  "11-verification":   ["faylo-qa-automation-engineer", "faylo-appsec-engineer (conditional)", "faylo-pentest-engineer (hard-gate only)", "faylo-performance-engineer", "faylo-accessibility-engineer (conditional)"],
  "12-release":        ["faylo-devops-engineer", "faylo-cloud-engineer (conditional)", "faylo-release-manager", "faylo-data-engineer (conditional)"]
},
"triggers": {
  "05-architecture":   {"on_fail": "faylo-tech-lead"},
  "10-implementation": {"on_fail": "faylo-developer"},
  "11-verification":   {"on_fail": "faylo-developer"},
  "12-release":        {"on_fail": "faylo-release-agent"},
  "13-observe":        {"on_new_work_item": "faylo-prd-creator"}
}
```

When a stage's `faylo` command exits non-zero, the orchestrating skill re-invokes `on_fail` and
logs a `fail` event instead of stalling. Stage 13's findings re-enter the pipeline through
`on_new_work_item`. Agent files reference this block; they do not keep their own copies.

---

## Getting started

### 1. Install `faylo` once per machine

```bash
git clone https://github.com/Fayaz-Deen/ADLC.git faylo-sdlc
cd faylo-sdlc
pip install -e .          # zero runtime dependencies; gives you `python3 -m faylo` and `faylo` everywhere
python3 -m pytest faylo/tests -q    # 89 passed
```

Prefer no install? `export PYTHONPATH=/path/to/faylo-sdlc` works for a shell, but hooks and CI won't
see it — `pip install -e .` is the supported path
(`agents/_docs/decision-0001-packaging.md`).

### 2. Initialise a product repo

```bash
cd your-product
faylo init --product your-product
# initialised faylo-sdlc
# installed .claude/settings.json          ← the three hooks, merged with anything already there
```

### 3. Put a request at the top of the funnel

```bash
faylo new epic "Feature: user authentication via OAuth"
```

### 4. Run the pipeline in Claude Code

Open Claude Code in `your-product` (the skill and agents are read from this repo — see
`CLAUDE.md` → "Workspace Convention") and:

```
/faylo-sdlc start "User authentication via OAuth"
```

What happens next, with no hand-offs: `faylo-prd-creator` drafts BRD → PRD → FRD;
`faylo-architect` assigns the tier (pulling in `faylo-security-architect` if auth/payments/PII/a
shared contract is touched); tickets are opened with `faylo new story`; per ticket,
`faylo-developer` routes to one specialist, `faylo-qa-reviewer` runs `faylo verify run`, and
`faylo-release-agent` runs `faylo gate --release`. Every step logs to the ledger. A judgment call is
deferred with `faylo decision defer` and work continues on everything else.

### 5. What you do

```bash
faylo status                       # where is everything
faylo decision list                # what agents deferred to you
faylo decision resolve <id> "your answer" --by fayaz
faylo history --summary            # cycle time and rework rate per stage
```

For a `hard-gate` story, add a review with a human-written `Operator-Signoff: <name> <date>` line
— that is the only line in the system a human writes by hand, and the only one an agent can't.

---

## CLI reference

`python3 -m faylo [--root DIR] <command>` — `--root` is the product repo (default `.`).

| Command | Purpose |
|---|---|
| `init [--product NAME] [--no-hooks]` | Create `faylo-sdlc/` and install the Claude Code hooks. Idempotent. |
| `new epic\|story\|review "title" [...]` | Create an artifact. Ids are allocated here, never by hand. Stories need `--epic`, `--tier`, ≥1 `--ac` (paired positionally with `--verify "shell <cmd>"` or `manual`). Reviews need `--story --author --reviewer --verdict`. |
| `status` | One-screen summary: epics, stories by status, AC pass counts, open decisions. |
| `transition <id> <status>` | Move a story (`Draft → Ready → In Progress → Verified → Done`, or `Blocked`), enforcing invariants. |
| `verify run <id>` · `verify mark <id> --ac N --by <who>` | Execute every `Verify:` line and write `Verified:`; or record a manual AC. |
| `decision defer <story> "q" --option a --option b` · `list [--all]` · `resolve <id> "answer" --by <who>` | Deferred human decisions. |
| `log <stage> <agent> [<id>] <started\|ok\|fail\|deferred> [--note …]` | Append to the event ledger. |
| `history [--stage S] [--agent A] [--artifact-id ID] [--limit N]` · `history --summary` | Query the ledger; or cycle-time and rework-rate per stage. |
| `scan` | Agent tool-grant coverage, hand-written state lines, secret patterns. |
| `tier-gate` | Tier monotonicity only. |
| `gate [--release]` | Every invariant including `scan`. `--release` re-runs every `Verify:` on Verified/Done stories and requires operator sign-off wherever the tier needs one. Exit 1 on any violation. |
| `index [--check]` | Regenerate `INDEX.md` from the files, or fail if it is stale. |
| `hooks install` | (Re)install the hooks into `.claude/settings.json`. |

---

## Agents

28 flat Markdown files in `agents/`, in Claude Code's native subagent format:

```markdown
---
name: faylo-architect
description: Assesses blast radius and assigns an autonomy tier …
tools: Read, Grep, Glob, Write, Bash
---

# faylo-architect
**Stage 05 (Architecture).** …

## Inputs
## Outputs
## Rules
- … cites the specific AGENTS.md rule and `faylo` command it is responsible for
```

| Phase | Agents |
|---|---|
| Planning | `faylo-business-analyst` · `faylo-prd-creator` · `faylo-architect` · `faylo-security-architect` · `faylo-tech-lead` |
| Design | `faylo-ux-researcher` · `faylo-ui-designer` · `faylo-accessibility-engineer` |
| Development | `faylo-developer` → `faylo-frontend-engineer` · `faylo-backend-engineer` · `faylo-fullstack-engineer` · `faylo-database-engineer` · `faylo-mobile-engineer` |
| Testing & Security | `faylo-qa-reviewer` → `faylo-qa-automation-engineer` · `faylo-appsec-engineer` · `faylo-pentest-engineer` · `faylo-performance-engineer` |
| Release | `faylo-release-agent` → `faylo-devops-engineer` · `faylo-cloud-engineer` · `faylo-release-manager` · `faylo-data-engineer` |
| Operations | `faylo-sre-engineer` · `faylo-secops-analyst` |
| Advisory (no stage) | `faylo-engineering-manager` · `faylo-technical-writer` |

`faylo scan` fails, and so does the test suite, if any agent's `tools:` stops covering the files
its own `## Outputs` promises.

---

## Operating rules

`AGENTS.md`, in one line each — the file is the source of truth:

1. State is decided by `python3 -m faylo`. Never hand-write an id, `Status:`, `Verified:` or `Operator-Signoff:`.
2. Every story carries a tier set by the Architect seat. Tier only tightens.
3. Async-review or above, or anything touching auth / payments / PII / a shared contract: the Security seat reviews first.
4. Ground the PRD in `business-context/`; cite `architecture-principles/`. Never invent a business rule.
5. A judgment call is deferred with `faylo decision defer`, not guessed. Work continues.
6. A seat never reviews its own work.
7. Release is `faylo gate --release`. A hard-gate story ships only with a human-written `Operator-Signoff:`.
8. Python 3.10+ and nothing else for `faylo/`. No dependency without a decision record.

Rules 1, 2 and 7 are enforced mechanically (hook + gate); the others are cited inside the agent
that carries them.

---

## Testing and quality gates

```bash
python3 -m pytest faylo/tests -q     # 89 tests: state core, ledger, scan, hooks, hook installer
python3 -m faylo scan                # this repo's agents/skills/seats + secrets
python3 -m faylo gate                # everything
```

`faylo/tests/test_memory_scan.py::test_real_repo_passes_scan` runs `scan` against this repo's own
`agents/` — any agent file that regresses fails the suite. Suggested CI: the three commands above,
in that order.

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

- The earlier `faylo/orchestrator.py` experiment on the `google.antigravity` SDK was found never to
  have run against the real SDK and was removed; this Claude-Code-native path is the system.
- Event ledger, hooks, scan, triggers, packaging, and the tool-grant fixes on the five agents the
  scan caught.

**Open:**

- REQ-6: a concrete `faylo new epic` call in Stage 13's prompt, beyond the `on_new_work_item` pointer.
- REQ-7: reconcile `stages/12-release.md` ("ships silently") with `faylo-release-agent.md` ("logs the decision"); make `faylo-skill-*` auto-load bindings bidirectional.
- REQ-8: move the per-agent Chain-of-Thought / output-constraints boilerplate into one shared reference.
- A rule-citation pass over the agent files `faylo scan` had no reason to touch.

<div align="center">
  <p><i>State is decided by code. Agents write prose and code. Humans sign what matters.</i></p>
</div>
