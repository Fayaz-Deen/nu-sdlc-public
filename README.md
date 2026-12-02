<div align="center">
  <h1>Faylo ADLC</h1>
  <p><strong>An autonomous, gate-checked software delivery lifecycle for Claude Code</strong></p>
  <p>
    <a href="https://python.org"><img src="https://img.shields.io/badge/python-3.10+%20·%20stdlib%20only-blue.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+, stdlib only" /></a>
    <a href="https://docs.claude.com/en/docs/claude-code"><img src="https://img.shields.io/badge/runs_on-Claude_Code-D97757.svg?style=for-the-badge" alt="Claude Code" /></a>
    <img src="https://img.shields.io/badge/tests-pytest-success.svg?style=for-the-badge" alt="tests" />
  </p>
</div>

One line in — `/faylo-sdlc start "User authentication via OAuth"` — and 28 specialised Claude Code
subagents take it through BRD, PRD, FRD, architecture tier, tickets, implementation, verification
and release across 14 stages. A human signs only the gates that need a human. Every id and every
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

There is **no daemon**. Autonomy comes from four things that outlive any single session: a
persistent event ledger, native Claude Code hooks installed into every product repo, deterministic
checks inside the gate, and a loop whose *decisions* — which story next, retry or stop, who signs —
are made by the CLI, not by the model.

**Humans drive.** An agent cannot resolve a decision, mark a manual acceptance criterion, sign a
release, pause or resume the loop, loosen a tier, edit its own hooks or definitions, force-push, or
delete the workspace. Those are blocked at the tool call, before they happen — see
[Humans drive](#humans-drive).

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
| **Loop** | `faylo/loop.py` → `faylo next`, `faylo route`, `faylo pause`/`resume`, `faylo signoff` | Which story next (dependencies, blocks, open decisions, unsigned hard-gates all respected); bounded retry then Blocked + a deferred decision; the human's kill switch and sign-off. |
| **Install** | `faylo/install.py` → `faylo init` / `faylo install` | Copies the 28 agents, the workflow skill, the knowledge skills, the stage registry and the hooks into a product repo — where Claude Code actually looks for them. |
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
│   ├── loop.py                    #   next / route / pause / resume / signoff -- the deterministic loop
│   ├── install.py                 #   agents + skills + registry + hooks into a product repo
│   ├── scan.py                    #   deterministic agent-contract / state-line / secret checks
│   ├── hooks.py                   #   canonical Claude Code hooks + idempotent installer
│   ├── human.py                   #   the human-only boundary, enforced in the code paths (CLAUDECODE=1)
│   ├── _hooks/block_handwritten_state.py   # the PreToolUse hook itself
│   └── tests/                     #   pytest -- state core, ledger, loop, install, scan, hooks, prompt lints
├── agents/
│   ├── faylo-*.md                 # 28 subagents (Claude Code native format)
│   ├── _contracts/stage-registry.json      # stage → owner, specialist_routing, triggers
│   ├── _contracts/WORKSPACE-CONVENTION.md
│   ├── _templates/                # brd / prd / frd / one-pager templates
│   └── _docs/                     # audit + requirements, decision records
├── skills/enterprise-skills/
│   ├── faylo-sdlc-workflow/       # the orchestration skill: SKILL.md + stages/00..13
│   └── faylo-skill-*/             # 28 knowledge modules (EARS, INVEST, TDD, STRIDE, …)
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
│   ├── .ledger/events.jsonl · tier-ledger.json · paused.json
│   ├── decisions.jsonl · config.json · INDEX.md · stage-registry.json
├── .claude/settings.json          # hooks, installed by `faylo init`
├── .claude/agents/faylo-*.md      # the 28 agents, copied by `faylo init`
└── .claude/skills/                # faylo-sdlc/ (the workflow) and faylo-skill-*/, copied by `faylo init`
```

---

## The pipeline

Seven phases, fourteen stages. Stages 01–06 run back to back from the one-liner with no manual
document authoring; 07–12 run per ticket, gated only where the tier `faylo-architect` assigned
requires a human; 13 runs on demand and a finding is deferred to a human.

| Phase | Stages | Owner |
|---|---|---|
| 0 Adoption (existing code only) | 00 Adopt — `faylo adopt` + as-is documents; in-flight work first | `faylo-architect`, `faylo-business-analyst`, `faylo-technical-writer` |
| 1 Planning & Requirements | 01 Clarify (optional) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | `faylo-business-analyst`, `faylo-prd-creator`, `faylo-architect` (+ `faylo-security-architect`, `faylo-tech-lead`) |
| 2 Design | 07 Design (UI tickets only) | `faylo-ux-researcher`, `faylo-ui-designer`, `faylo-accessibility-engineer` |
| 3 Development | 08 Dependencies → 09 Planning → 10 Implementation | `faylo-architect`, `faylo-tech-lead`, `faylo-developer` → one specialist engineer (including devops, cloud and data) |
| 4 Testing & Security | 11 Verification | `faylo-qa-reviewer` → qa-automation / appsec / pentest / performance / accessibility |
| 5 Release | 12 Release | `faylo-release-agent` → release-manager / technical-writer |
| 6 Operations | 13 Observe (on demand) | `faylo-sre-engineer`, `faylo-secops-analyst`, `faylo-data-engineer` |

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
| 08 | `faylo depends US-… --on US-…` · `faylo tier US-… <tier>` if tightening |
| 09 | `faylo transition US-… Ready` — fails unless every AC has a `Verify:` line |
| 10 | `faylo transition US-… "In Progress"` · a judgment call → `faylo decision defer US-… "question" --option a --option b`, and work continues |
| 11 | `faylo verify run US-…` → `faylo new review "..." --story US-… --author <seat> --reviewer <other seat> --verdict pass` → `faylo transition US-… Verified` |
| 12 | `faylo gate --release --story US-…` → `faylo transition US-… Done`; hard-gate stops until a human runs `faylo signoff` |
| every stage | `faylo log <stage> <agent> <id> started\|ok\|fail\|deferred` · on failure `faylo route <stage> US-…` · `faylo gate` before each commit |

---

## The autonomy layer

### The loop — `faylo next` and `faylo route`

The orchestrating skill is prose executed by a model. The decisions inside the loop are not:

```
/faylo-sdlc run
  loop:
    faylo next            → exit 0: work this story · 3: awaiting a human · 4: all done · 5: paused
    Stage 07 (if UI) → 08 → 09 → 10 → 11 → 12, each stage its own prompt with its own CLI calls
  stop when `faylo next` says so, or after max_stories_per_run (config.json)
```

`faylo next` walks stories in id order (ids are time-sortable) and returns the first that is
workable: not Done, not Blocked, no open decision, every `Depends-On` story Done, and — for a
`Verified` hard-gate story — already signed. Everything it skipped for a human is listed in the
stop report.

`faylo route <stage> <story>` is called when a stage's command fails. It logs the failure, then
either says `retry` with the agent from `triggers[stage].on_fail` (while attempts ≤ `max_retries`:
2 for implementation and verification, 1 elsewhere), or says `exhausted`, moves the story to
`Blocked`, and defers a decision to a human with three options. The count and the bound live in
the ledger and the registry — an agent never retries on its own count.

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

### Humans drive

The `PreToolUse` hook enforces the boundary at the tool call, for Bash, Edit, Write and MultiEdit:

| Only a human, in a terminal | Why |
|---|---|
| `faylo decision resolve` | AGENTS.md rule 5: agents defer judgment calls; a human answers in batch. |
| `faylo verify mark` | A manual AC is a human confirmation; an agent marking it is self-certification. |
| `faylo signoff`, or any `Operator-Signoff:` text — including smuggled through `faylo new review --body` | AGENTS.md rule 7: a hard-gate story ships only on a human's line. |
| `faylo pause`, `faylo resume` | The kill switch belongs to the human. An agent can only ask. |

| Never, by anyone through an agent | Why |
|---|---|
| Loosening `> **Tier:**` (an Edit whose old→new tier is looser) | AGENTS.md rule 2. Tightening is `faylo tier`, which refuses to loosen. |
| Writing `.claude/settings*.json`, `.claude/agents/`, `.claude/skills/` | An agent may not change its own hooks, definitions or skills. They are edited in this repo and re-installed with `faylo install`. |
| `git push --force`, `git reset --hard`, `git checkout -- .`, `git restore .`, `git clean -f`, `git branch -D`, `rm -r` of `/` `~` `.` or anything under `faylo-sdlc/`, `mv` of anything under `faylo-sdlc/` | Irreversible. |
| Editing `INDEX.md`, `config.json` (which holds `operator_signoff_for`), `decisions.jsonl`, `stage-registry.json`, `baseline.json`, `.ledger/` | CLI-owned. |

The hook is the first line, and it fails open on anything it does not understand so it can never
wedge a session. The second line holds when the first is bypassed: the five human-only code paths
(`faylo/human.py`) refuse in any process Claude Code spawned — Claude Code sets `CLAUDECODE=1` in
every Bash call, hook and subagent — so `python -m faylo.cli signoff`, a `python -c` calling
`loop.signoff()`, or a script all get the same refusal, while your own terminal does not. A human
driving from inside a Claude Code terminal sets `FAYLO_HUMAN=<name>`; it is written into the ledger
next to the action, so an agent that sets it leaves a fingerprint. The gate then re-checks every
invariant before a commit.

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
  "10-implementation": ["faylo-frontend-engineer", "faylo-backend-engineer", "faylo-fullstack-engineer", "faylo-database-engineer", "faylo-mobile-engineer", "faylo-devops-engineer (conditional)", "faylo-cloud-engineer (conditional)", "faylo-data-engineer (conditional)"],
  "11-verification":   ["faylo-qa-automation-engineer", "faylo-appsec-engineer (conditional)", "faylo-pentest-engineer (hard-gate only)", "faylo-performance-engineer", "faylo-accessibility-engineer (conditional)"],
  "12-release":        ["faylo-release-manager"]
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
logs a `fail` event instead of stalling. Stage 13's findings are deferred to a human, who may re-enter the pipeline through
`on_new_work_item`. Agent files reference this block; they do not keep their own copies.

---

## Getting started

Installation on its own, with updating, verifying and troubleshooting: [INSTALL.md](INSTALL.md).

### 1. Install `faylo` once per machine

```bash
git clone https://github.com/Fayaz-Deen/ADLC.git ~/faylo-sdlc
~/faylo-sdlc/scripts/install-global.sh
```

That does an editable install (pipx if you have it, else `pip --user`; handles Homebrew's
externally-managed Python), puts `faylo` on your PATH, sets `FAYLO_ASSETS` so `faylo init` finds
the agents and skills from anywhere, and verifies with a smoke `init` in a temp directory. Because
it's editable, `git pull` in the checkout updates the tool. Zero runtime dependencies.

Manual alternative: `pip install -e ~/faylo-sdlc` (`agents/_docs/decision-0001-packaging.md`).
`PYTHONPATH` works for one shell but hooks and CI won't see it.

### 2. Make it visible in Claude Code

The installer already ran `faylo install --user`, which copies the `/faylo-sdlc` skill, the 21
knowledge skills and the 28 `faylo-*` subagents into `~/.claude/` — Claude Code's *personal*
skills and agents, visible in every repo. Type `/` in Claude Code and `faylo-sdlc` is in the list;
`@faylo-architect` and the others are addressable. It is not a plugin. Hooks are deliberately not
installed user-wide (they would guard every repo on the machine); `faylo init` installs them into
each product repo. `faylo install --user --hooks` if you want them everywhere.

### 3. Initialise a product repo

```bash
cd your-product
faylo init --product your-product
# initialised faylo-sdlc
# {"agents": 28, "skills": 35, "registry": true, "hooks": {"changed": true, ...}}
```

That one command puts everything where Claude Code looks: the 28 agents in `.claude/agents/`, the
`/faylo-sdlc` skill and the knowledge modules in `.claude/skills/`, the stage registry beside the
state, and the hooks in `.claude/settings.json` (merged, idempotent). Re-run `faylo install` after
pulling a newer `faylo-sdlc`.

### 4. Existing application? Adopt it first

```bash
faylo adopt --product your-product     # Stage 00 -- once, before the first start
```

The pipeline is otherwise greenfield. `faylo adopt` inventories the repo into a CLI-owned
`faylo-sdlc/baseline.json` — stack from manifests, a test-command guess, docs/ADRs/CI present,
source shape, and git state: current branch, commits ahead of the default branch, uncommitted
changes, every unmerged branch — opens the adoption epic, and creates **one in-flight story per
unmerged branch and one for a dirty tree**, first in `faylo next`'s order, each with a single
manual acceptance criterion: *a human decides whether this ships, is re-scoped, or is dropped.* Then
`/faylo-sdlc adopt` in Claude Code has the agents write the as-is documents from the code —
`as-is-product.md`, `as-is-requirements.md` (existing behaviour as EARS statements, each citing
where it is implemented), `as-is-architecture.md` (modules, contracts, invariants, blast-radius
map), `in-flight.md` (what each open branch actually changes, from the diffs, with a
recommendation) and a `business-context` draft for this repo. Every later `start` is a delta
against those. `start` on a repo that has code but no baseline runs Stage 00 first, automatically.

### 5. Put a request at the top of the funnel

```bash
faylo new epic "Feature: user authentication via OAuth"
```

### 6. Run the pipeline in Claude Code

Open Claude Code in `your-product` (the skill and agents are read from this repo — see
`CLAUDE.md` → "Workspace Convention") and:

```
/faylo-sdlc start "User authentication via OAuth"
```

What happens next, with no hand-offs: `faylo-prd-creator` drafts BRD → PRD → FRD;
`faylo-architect` assigns the tier (pulling in `faylo-security-architect` if auth/payments/PII/a
shared contract is touched); tickets are opened with `faylo new story`; then `/faylo-sdlc run`
loops `faylo next` → Stages 07–12 → `faylo next` until nothing is left that an agent can do. Per
story, `faylo-developer` routes to one specialist, `faylo-qa-reviewer` runs `faylo verify run`, and
`faylo-release-agent` runs `faylo gate --release --story`. A failure goes through `faylo route`; a
judgment call through `faylo decision defer`. Every step logs to the ledger. Interrupted? Open Claude
Code again and run `/faylo-sdlc run` — it reads the ledger and continues.

### 7. What you do

```bash
faylo next                         # what the loop would do next, and why it is waiting on you
faylo decision list                # what agents deferred to you
faylo decision resolve <id> "your answer" --by fayaz
faylo transition <id> Ready        # a Blocked story, after you've resolved its decision
faylo signoff <id> --by fayaz      # the hard-gate release line — the one write only you can make
faylo pause --by fayaz             # stop the loop; `faylo resume --by fayaz` to continue
faylo history --summary            # cycle time and rework rate per stage
faylo gate --release               # repo-wide: tag a product release (every hard-gate story signed)
```

---

## CLI reference

`python3 -m faylo [--root DIR] <command>` — `--root` is the product repo (default `.`).

| Command | Purpose |
|---|---|
| `init [--product NAME] [--assets DIR] [--no-install] [--no-hooks]` | Create `faylo-sdlc/`, then install agents, skills, registry and hooks. Idempotent. |
| `adopt [--product NAME]` | Stage 00 for an existing codebase: `baseline.json`, the adoption epic, in-flight stories from unmerged branches and uncommitted work. Idempotent; re-run to refresh the baseline. |
| `new epic\|story\|review "title" [...]` | Create an artifact. Ids are allocated here, never by hand. Stories need `--epic`, `--tier`, ≥1 `--ac` (paired positionally with `--verify "shell <cmd>"` or `manual`); `--field Depends-On=US-…,US-…` orders them for `next`. Reviews need `--story --author --reviewer --verdict`. |
| `status` | One-screen summary: epics, stories by status, AC pass counts, open decisions. |
| `transition <id> <status>` | Move a story (`Draft → Ready → In Progress → Verified → Done`, or `Blocked`), enforcing invariants. |
| `tier <id> <tier> [--stage S --by A]` | Set a story's tier (Architect/QA seats). Refuses to loosen; logs itself. |
| `depends <id> --on US-…,US-…` | Set a story's `Depends-On` (Stage 08); `next` will not offer it until those are Done. |
| `verify run <id>` · `verify mark <id> --ac N --by <who>` | Execute every `Verify:` line and write `Verified:`; or record a manual AC. |
| `decision defer <story> "q" --option a --option b` · `list [--all]` · `resolve <id> "answer" --by <who>` | Deferred human decisions. |
| `log <stage> <agent> [<id>] <started\|ok\|fail\|deferred> [--note …]` | Append to the event ledger. |
| `history [--stage S] [--agent A] [--artifact-id ID] [--limit N]` · `history --summary` | Query the ledger; or cycle-time and rework-rate per stage. |
| `next` | The loop's next story, or why to stop. Exit 0 work · 3 awaiting a human · 4 all done · 5 paused. |
| `route <stage> <id> [--note …]` | A stage failed: `retry` (with which agent) or `exhausted` → Blocked + deferred decision. Bounded by the registry. |
| `pause --by <who> [--note …]` · `resume --by <who>` | **Human.** Stop / restart `faylo next`. |
| `signoff <id> --by <who>` | **Human.** Record `Operator-Signoff` for a hard-gate story (as an independent review). |
| `scan` | Agent tool-grant coverage, hand-written state lines, secret patterns. |
| `tier-gate` | Tier monotonicity only. |
| `gate [--release [--story <id>]]` | Every invariant including `scan`. `--release` re-runs `Verify:` lines and requires operator sign-off wherever the tier needs one — repo-wide (a product release), or one story with `--story` (Stage 12). Exit 1 on any violation. |
| `index [--check]` | Regenerate `INDEX.md` from the files, or fail if it is stale. |
| `install [--assets DIR] [--no-hooks]` · `install --user [--hooks]` · `hooks install` | (Re)install agents, skills, registry and hooks into this product repo; `--user` installs the skill and agents into `~/.claude` for every repo. |

---

## Agents

28 flat Markdown files in `agents/`, in Claude Code's native subagent format. The contract every
file follows is `agents/_contracts/AGENT-CONTRACT-SPEC.md`; `faylo scan` enforces it.

```markdown
---
name: faylo-developer
description: Routes a ticket to the right implementation specialist …
tools:
  - Read
  - Write
  - Edit
  - Bash
  - Grep
  - Glob
  - Agent(faylo-frontend-engineer, faylo-backend-engineer, faylo-fullstack-engineer, faylo-database-engineer, faylo-mobile-engineer)
skills:
  - faylo-skill-code-standards
maxTurns: 120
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
| Development | `faylo-developer` → `faylo-frontend-engineer` · `faylo-backend-engineer` · `faylo-fullstack-engineer` · `faylo-database-engineer` · `faylo-mobile-engineer` · `faylo-devops-engineer` · `faylo-cloud-engineer` · `faylo-data-engineer` |
| Testing & Security | `faylo-qa-reviewer` → `faylo-qa-automation-engineer` · `faylo-appsec-engineer` · `faylo-pentest-engineer` · `faylo-performance-engineer` |
| Release | `faylo-release-agent` → `faylo-release-manager` · `faylo-technical-writer` |
| Operations | `faylo-sre-engineer` · `faylo-secops-analyst` |
| Advisory (no stage) | `faylo-engineering-manager` · `faylo-technical-writer` |

What the frontmatter enforces, mechanically: `tools` is an allowlist (Claude Code inherits *every*
tool, including `Agent`, when it is omitted — `faylo scan` fails on a missing one); only the five
coordinators carry `Agent(...)`, and their lists are generated from `specialist_routing` and tested
for equality (Claude Code does not enforce the list at run time for an agent running as a subagent, so it is a rule the coordinator follows); `skills` preloads the
knowledge modules that claim each agent (tested both directions); `maxTurns` bounds a runaway
agent — when hit, the agent stops and the coordinator routes it through `faylo route`.
`faylo scan` also fails if an agent's `tools` stops covering the files its own `## Outputs`
promises, or its conduct block drifts from the spec.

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

Rules 1, 2, 5 and 7 are enforced mechanically (hook + gate + loop); the others are cited inside the
agent that carries them.

---

## Testing and quality gates

```bash
scripts/validate.sh                  # the whole convergence check below, exit 0 = no findings
python3 -m pytest faylo/tests -q     # state core, ledger, loop, install, scan, hooks, prompt/agent lints
python3 -m faylo scan                # this repo's agents/skills/seats + secrets
python3 -m faylo gate                # everything
```

`scripts/validate.sh` runs everything that has ever caught a real defect in this repo: the suite in
both environments (with and without `CLAUDECODE=1`), scan and gate, a cross-check that every
`faylo` command the prompts and agents name exists and is allowed or blocked by the hook exactly as
intended, a stale-text sweep, registry consistency, and a fresh install with a hard-gate story
driven end to end — including an agent's refused sign-off and a human's accepted one.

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
- The loop itself: `faylo next` / `faylo route` / `pause` / `resume` / `signoff`, the installer that
  puts agents and skills where Claude Code looks, stage prompts 06–13 rewritten with their exact CLI
  calls and bounded failure branch, and the human-only boundary in the hook.

**Open:**

- `maxTurns` defaults (120 coordinators / 80 leaf) are a safety bound chosen without run data;
  tune from `faylo history` once real engagements have run.
- A live Claude Code session in an installed product repo, watching `faylo-developer` spawn a
  specialist with the hooks firing — the one check a simulation cannot replace.

<div align="center">
  <p><i>State is decided by code. Agents write prose and code. Humans sign what matters.</i></p>
</div>
