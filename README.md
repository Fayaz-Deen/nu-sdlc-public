<div align="center">
  <h1>Faylo ADLC</h1>
  <p><strong>An autonomous, gate-checked software delivery lifecycle for Claude Code</strong></p>
  <p>
    <a href="https://python.org"><img src="https://img.shields.io/badge/python-3.10+%20stdlib%20only-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+, stdlib only" /></a>
    <a href="https://docs.claude.com/en/docs/claude-code"><img src="https://img.shields.io/badge/runs_on-Claude_Code-D97757.svg?style=for-the-badge" alt="Claude Code" /></a>
    <img src="https://img.shields.io/badge/status-active-success.svg?style=for-the-badge" alt="Status" />
  </p>
</div>

---

## What it is

**Faylo ADLC (Autonomous Development Life Cycle)** turns a one-line request into a BRD, PRD, FRD,
architecture tier, tickets, implementation, verification and release — run by 28 specialised Claude
Code subagents across 13 stages, with humans signing only the gates that need a human.

It rests on one separation of concerns, enforced in code rather than asked for in prose:

- **Scripts decide state.** `faylo/` is a stdlib-only Python package that allocates every id, owns
  every `Status:` / `Verified:` / `Operator-Signoff:` line, keeps the index, executes acceptance
  criteria, and runs the gate. Agents never write those lines; a hook blocks them if they try.
- **Agents write prose and code.** `agents/faylo-*.md` are plain Claude Code subagent definitions —
  YAML frontmatter (name, description, tools) plus the persona and its stage rules.
- **Humans sign what matters.** A hard-gate story ships only with a human-written
  `Operator-Signoff:` line; `faylo gate --release` refuses otherwise.

There is no daemon. Autonomy comes from three things that outlive a single session: a persistent
event ledger, native Claude Code hooks, and deterministic checks in the gate.

---

## Architecture

```mermaid
graph TD
    A["One-line request<br/>/faylo-sdlc start &quot;...&quot;"] --> S[skills/faylo-sdlc-workflow<br/>13 stage prompts]
    S -->|"stage-registry.json:<br/>owner, specialists, on_fail"| AG[agents/faylo-*.md<br/>28 subagents]
    AG -->|"python3 -m faylo new / transition / verify / log"| CORE[(faylo/ state core<br/>epics · stories · reviews<br/>.ledger/events.jsonl)]
    CORE -->|faylo status| H1[SessionStart hook]
    H1 -.->|context| AG
    AG -.->|Bash / Edit / Write| H2{PreToolUse hook}
    H2 -->|hand-written state line| X[blocked, exit 2]
    CORE --> G[faylo gate<br/>invariants + scan]
    G -->|hard-gate tier| HUMAN[Operator-Signoff]
    HUMAN --> R[faylo gate --release]
    CORE -->|faylo history --summary| EM[faylo-engineering-manager<br/>cycle time · rework rate]
```

### The pieces

| Layer | Where | What it guarantees |
|---|---|---|
| Orchestration | `skills/enterprise-skills/faylo-sdlc-workflow/` + `agents/_contracts/stage-registry.json` | Which agent owns each stage, which specialists it may route to (`specialist_routing`), and who is re-invoked when a stage's `faylo` command fails (`triggers.on_fail`). The JSON is the single source of truth; agent files point at it instead of keeping copies. |
| Agents | `agents/faylo-*.md` | 28 flat Claude Code subagents. Each declares its tools, inputs, outputs and the specific `AGENTS.md` rule and `faylo` command it is responsible for. |
| State core | `faylo/` | Ids, status transitions with invariants, `Verify:` execution, tier monotonicity, decisions, the index, the gate. Python 3.10+, no dependencies. |
| Memory | `faylo/memory.py` → `faylo log`, `faylo history` | Append-only JSONL event ledger under `faylo-sdlc/.ledger/`. Backs real cycle-time and rework-rate numbers; survives sessions. |
| Hooks | `faylo/hooks.py` → `.claude/settings.json` (installed by `faylo init`) | `SessionStart` injects `faylo status`; `SessionEnd` closes the session event; `PreToolUse` (Bash/Edit/Write/MultiEdit) blocks any hand-written id, `Status:`, `Verified:` or `Operator-Signoff:` line and any edit to a CLI-owned file. |
| Scan | `faylo/scan.py` → `faylo scan` (also inside `faylo gate`) | Every agent's `tools:` covers the files its own `## Outputs` promises; no state line outside a state root; no common secret pattern in tracked files. Deterministic, tested, git-scoped. |
| Context | `business-context/`, `architecture-principles/`, `seats/`, `AGENTS.md` | What agents ground PRDs in, cite in designs, and the eight operating rules. |

---

## The pipeline

Six phases, thirteen stages. Stages 01–06 run back to back from the one-liner with no manual
document authoring; 07–12 run per ticket, gated only where the tier `faylo-architect` assigned
requires a human; 13 runs continuously and feeds new work back into 01.

| Phase | Stages | Owner |
|---|---|---|
| 1 Planning & Requirements | 01 Clarify (optional) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | `faylo-business-analyst`, `faylo-prd-creator`, `faylo-architect` (+ `faylo-security-architect`, `faylo-tech-lead`) |
| 2 Design | 07 Design (UI tickets only) | `faylo-ux-researcher`, `faylo-ui-designer`, `faylo-accessibility-engineer` |
| 3 Development | 08 Dependencies → 09 Planning → 10 Implementation | `faylo-architect`, `faylo-tech-lead`, `faylo-developer` → specialist engineer |
| 4 Testing & Security | 11 Verification | `faylo-qa-reviewer` → qa-automation / appsec / pentest / performance / accessibility |
| 5 Release | 12 Release | `faylo-release-agent` → devops / cloud / release-manager / data |
| 6 Operations | 13 Observe (continuous) | `faylo-sre-engineer`, `faylo-secops-analyst`, `faylo-data-engineer` |

Every state change goes through the CLI, and every stage logs itself:

| Stage | Command |
|---|---|
| 06 | `faylo new epic "..."`, `faylo new story "..." --epic EP-… --tier <tier> --ac "..." --verify "shell <cmd>"` |
| 09 | `faylo transition US-… Ready` (fails unless every AC has a `Verify:` line) |
| 10 | `faylo transition US-… "In Progress"`; a judgment call → `faylo decision defer US-… "question" --option a --option b` |
| 11 | `faylo verify run US-…`, then `faylo new review ... --author <seat> --reviewer <other seat>`, then `faylo transition US-… Verified` |
| 12 | `faylo gate --release` — a hard-gate story needs a review carrying a human-written `Operator-Signoff:` |
| any | `faylo log <stage> <agent> <id> started\|ok\|fail\|deferred`; `faylo gate` before every commit; `faylo status`; `faylo history --summary` |

---

## Getting started

**Prerequisites:** Python 3.10+ and Claude Code. Nothing to `pip install`.

```bash
# make `faylo` importable from any product repo
export PYTHONPATH=/path/to/faylo-sdlc

cd your-product
python3 -m faylo init --product your-product
# → creates faylo-sdlc/{epics,stories,reviews,.ledger}, config.json, INDEX.md
# → installs .claude/settings.json hooks (idempotent; merges with an existing file; --no-hooks to skip)

python3 -m faylo new epic "Feature: User authentication via OAuth"
```

Then, in Claude Code inside that repo:

```
/faylo-sdlc start "User authentication via OAuth"
```

The workflow skill walks the stages, each owning agent uses the CLI to move state, the hooks keep
the session grounded and the state lines honest, and `faylo gate` refuses anything that breaks an
invariant.

### Day-to-day

```bash
python3 -m faylo status              # one-screen summary of epics, stories, ACs
python3 -m faylo history --summary   # cycle time and rework rate per stage, from the ledger
python3 -m faylo history --stage 11-verification --limit 20
python3 -m faylo scan                # agent contracts, state lines, secrets
python3 -m faylo gate                # every invariant (includes scan); run before each commit
python3 -m faylo gate --release      # + re-verify and operator sign-off
python3 -m faylo decision list       # what an agent deferred to you
python3 -m faylo decision resolve <id> "your answer" --by <name>
python3 -m faylo hooks install       # (re)install hooks in an existing repo
python3 -m pytest faylo/tests -q     # 89 tests
```

---

## Working in this repository

This repo is the source of truth for **how** agents think, not **what** any one of them builds.
Delivery state lives in each product repo under `faylo-sdlc/`. See `CLAUDE.md` for the content
rules and `AGENTS.md` for the eight operating rules; `faylo scan` enforces the ones that can be
checked mechanically, and `faylo/tests/test_memory_scan.py::test_real_repo_passes_scan` fails CI if
any agent file regresses.

<div align="center">
  <p><i>State is decided by code. Agents write prose and code. Humans sign what matters.</i></p>
</div>
