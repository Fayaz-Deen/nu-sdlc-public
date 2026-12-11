# CLAUDE.md

This file provides guidance to Code agents when working with code in this repository.

## What This Repository Is

This is **nu-sdlc** — the Layer 1 source of truth for Nu's own Agentic SDLC. It contains **no application code**. It holds cross-engagement business context, architecture principles, and agent definitions that every downstream agent — whether working on a Nu product or a client engagement — consumes when generating PRDs, Tech Designs, ADRs, and code.

Unlike a single-brand context repo (one retailer, one product line), this repo has to serve **more than one kind of work at once**: Nu's own internal product (Nu Pulse), active consulting engagements (composable commerce and personalization work at retail clients, LMS platforms, ed-tech), and even non-software operations (the Madurai food businesses) that still benefit from a structured, agent-assisted delivery process. The domain folders under `business-context/` are what keep these worlds from bleeding into each other.

**Agents read from here; Nu writes and maintains it.** Delivery state for a product lives in that product's repo under `nu-sdlc/`, written only by `python3 -m nu_sdlc` (see `AGENTS.md`). `nu-sdlc init` in a product repo installs the agents, skills, stage registry and hooks from here into that repo's `.claude/`; the savvy-progress display is opt-in with `nu-sdlc install --progress`; re-run `nu-sdlc install` after changing anything under `agents/` or `skills/`.

### When to Work in This Repository

**DO work here when:**

- Creating or updating business rules for a Nu product line or a specific client engagement
- Defining or modifying architecture principles and technical constraints that should hold across engagements
- Creating new agents or updating agent definitions/configurations
- Updating agent contracts or the stage registry

**DO NOT work here when:**

- Writing application code (belongs in the product or client's own repository)
- Writing engagement-specific PRDs or tech designs (belongs in `nu-project-docs`)
- Working on delivery tickets or user stories (belongs in the client's or Nu's own tracker)

**This repository defines HOW agents think across every engagement, not WHAT any one of them builds.**

## Repository Structure

```
nu-sdlc/
├── nu_sdlc/                   # nu-core: stdlib Python that decides state (ids, index, status, Verify:, tiers, decisions, gate)
│                            #   plus the autonomy layer: memory.py (ledger), loop.py (next/plan/agents/route/pause/signoff),
│                            #   interview.py (the interview and the quick lane's fit record), floor.py (verify floor),
│                            #   scan.py (deterministic checks), hooks.py + _hooks/ (Claude Code hooks), install.py
├── seats/                   # Five seat cards: Engineering, QA, Product (build); Architect, Security (consult)
├── AGENTS.md                # The nine operating rules every agent follows here
├── evals/                   # Eval cases, the sample app they run on, and the runner; run by hand, never in CI
├── business-context/        # Per-engagement / per-product business rules
│   ├── nu-pulse.md      # Nu's own internal delivery-observability product
│   ├── client-engagements.md # Composable-commerce & personalization consulting pattern
│   └── food-business-ops.md  # Crispy Kitchen / Hotel Buhari — non-software domain
├── architecture-principles/ # Normative technical constraints, engagement-agnostic
├── mcp/                     # MCP server configurations for agent dependencies
├── agents/                  # Agent definitions and orchestration
│   ├── nu-*.md           # Flat subagent files (Claude Code native format) — 42 agents across 7 phases
│   ├── _contracts/          # Stage registry, agent contract spec, workspace convention
│   ├── _templates/          # Templates for creating new agents
│   └── _docs/               # Agent directory documentation
└── skills/                  # Skill definitions
    └── enterprise-skills/
        ├── nu-sdlc-workflow/     # Orchestration skill (e.g., /nu-sdlc start "...")
        │   └── stages/               # Per-stage invocation prompts (Read at runtime), plus discover, hotfix, quick, maintain, run-parallel
        └── nu-skill-*/           # 43 reusable knowledge modules (INVEST, EARS, STRIDE, testing pyramid, etc.), auto-loaded by phase
```

## Content Rules

- **business-context/**: Max 1 page per domain. Specific only — no general domain explanations. One file per product/engagement; a new client engagement gets its own file rather than being folded into `client-engagements.md` once it has enough engagement-specific detail to warrant it.
- **architecture-principles/**: Max half a page per file. Normative language only ("must", "must not", "should"). No tutorials, no overlap across files. Index at `architecture-principles/README.md`. Principles here must hold across every engagement — anything client-specific belongs in that client's own `business-context/` file instead.
- **agents/**: Each agent is a flat `.md` file with YAML frontmatter at the `agents/` root. Reference material lives in `_reference/nu-<agent>/` if it grows beyond a paragraph. Changes are treated as production changes — these agents run against live client and product work.
- **skills/**: Each skill has a `SKILL.md` with YAML frontmatter. All skill `name` fields **must** use the `nu-` prefix (e.g., `nu-sdlc`, `nu-skill-tdd`) to avoid colliding with built-in or third-party skills. The orchestration skill (`nu-sdlc-workflow`) uses a `stages/` subdirectory for per-stage invocation prompts, read at runtime. Reusable knowledge modules — one topic each, auto-loaded by the phase they apply to, no explicit tool call required — live in their own `nu-skill-<topic>/` folder and use the `nu-skill-` prefix specifically, to stay distinguishable from orchestration skills.
- **mcp/**: One JSON file per server. No secrets in config files — use `${ENV_VAR}` syntax for tokens.

**File naming**: All files in `business-context/` and `architecture-principles/` must be lower-case hyphenated (e.g., `client-engagements.md`, `data-governance.md`). No camelCase, PascalCase, or underscores.

### Content Authoring Guidelines

**business-context files:** Write for agent consumption, not human tutorials. Include only facts specific to that product or engagement. Keep to the 1-page limit. Update the `Last reviewed` date in the header.

**architecture-principles files:** Use normative language. No step-by-step tutorials or code examples. Keep to half-page limit.

**agent definitions:**
- Each agent is a single flat `.md` file at `agents/` root with YAML frontmatter (`name`, `description`, `tools`, `skills`, `model`, `maxTurns`; optional `mcpServers`), as `agents/_contracts/AGENT-CONTRACT-SPEC.md` sets out
- Include before/after test evidence for behavior changes
- Run `python3 -m nu_sdlc scan` and the unit tests; both must pass

## Agent Pipeline

> See `agents/_contracts/stage-registry.json` for the complete stage-to-agent mapping.

The pipeline spans 7 phases (Phase 0 is adoption of an existing codebase) and 14 stages (00 to 13), run by 42 flat agent files under `agents/`. A single one-line request starts Phase 1 (Planning & Requirements): Stage 01 interviews the human, then Stages 02–06 run automatically, with no human authoring the BRD, PRD, or FRD by hand and no manual handoff between them:

| Phase | Stages | Level | Owning agent(s) |
|---|---|---|---|
| 1 — Planning & Requirements | 01 Clarify (the interview, always run) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | Engagement | `nu-interviewer`, `nu-prd-creator` (+ `nu-business-analyst`), `nu-architect` (+ `nu-security-architect`, `nu-compliance-reviewer`, `nu-tech-lead`, `nu-product-manager`, `nu-estimator`) |
| 2 — Design & Prototyping | 07 Design (conditional on UI surface) | Per-ticket | `nu-ux-researcher`, `nu-ui-designer`, `nu-accessibility-engineer` |
| 3 — Development | 08 Dependencies → 09 Planning → 10 Implementation | Per-ticket | `nu-architect`, `nu-tech-lead`, `nu-developer` (routes to specialist engineers, including devops, cloud, data, `nu-dependency-engineer` for upgrade stories and `nu-content-writer` for surface `content`) |
| 4 — Testing & Security | 11 Verification | Per-ticket | `nu-qa-reviewer` (coordinates `nu-code-reviewer` on every story, and the automation/appsec/pentest/performance/accessibility/api-contract/environment/compliance specialists) |
| 5 — Infrastructure & Deployment | 12 Release | Per-ticket | `nu-release-agent` (coordinates the release manager, the technical writer and `nu-finops-engineer` for new infrastructure); `nu-integrator` merges when `integration: local` |
| 6 — Operations & Monitoring | 13 Observe | On demand | `nu-sre-engineer`, `nu-secops-analyst`, `nu-data-engineer`, `nu-performance-engineer`, `nu-finops-engineer`, `nu-incident-commander` |

Stage 01 always runs in the full pipeline; a hotfix or quick epic is exempt. `nu-interviewer` proposes the questions and the human is asked one question per message, across 8 areas, 40 answers at most. The human confirms a read-back, then `nu-sdlc interview close` runs. Stage 02 starts only when `nu-sdlc interview status <EP-id>` prints `closed`; a hotfix or quick epic prints `exempt` and never enters Stages 02 to 06. `nu-business-analyst` no longer owns Stage 01. `nu-decision-maker` may answer a deferred decision with `nu-sdlc decision decide`, only with a written basis (an interview answer `<EP-id>#Q<nn>`, or a file under `business-context/` or `architecture-principles/`); otherwise the decision waits for a human.

`/nu-sdlc quick "<request>"` is the short path for a small request (`nu-prd-creator`; an epic with `Origin: quick`, a fit check, at most 4 questions, at most 3 stories, tier never below async-review and enforced by the CLI, answers not a basis for `decision decide`, no BRD, PRD, FRD or architecture document; it skips Stages 02 to 06, 08 and 09, and Stage 07 runs for a story with a UI surface); `start` runs the same fit check first and takes the quick lane by itself when every line holds; `start --full` forces the full pipeline. Three more workflows sit beside `start`: `/nu-sdlc discover "<idea>"` (`nu-product-manager`, with `nu-market-researcher` and `nu-estimator`; ends in a decision a human resolves), `/nu-sdlc hotfix "<problem>"` (`nu-incident-commander`; an epic with `Origin: hotfix`, exempt from the interview, at most 4 triage questions asked one per message, tier never below async-review, a security review of the fix every time; the fix story skips Stages 02 to 09 and enters at Stage 10, and the root-cause story opened after release enters at Stage 08) and `/nu-sdlc maintain` (`nu-dependency-engineer`; one upgrade story per dependency group). `/nu-sdlc run --parallel N` works up to N stories at once: one git worktree per story, coordinators set `NU_SDLC_STATE=<main>/nu-sdlc`, `nu-integrator` merges locally one at a time (also in a serial run when `integration: local`), and nobody pushes.

The main session is an orchestrator: it starts the owning agents, independent ones in one message, checks their results and runs the `nu-sdlc` commands; it writes no document or code itself and only talks to the human. After `quick` (or `start` in the quick lane) it runs `nu-sdlc plan` and continues as `run --parallel 3` when `plan` puts more than one Ready story in one `parallel_groups` entry (the CLI checks: no `Depends-On`, `Blast-Radius` lists that do not overlap); after Stage 06 of the full pipeline it continues as plain `run` (`SKILL.md`, "You are the orchestrator").

Stage 07 is the only conditional per-ticket stage: it runs only for tickets `nu-architect` flags with a UI surface, on the quick lane too. `nu-ui-designer` chooses a visual direction per page and explores it in Google Stitch when `nu-sdlc install --mcp` connected it, or specs from a linked Figma design read through Figma's MCP server; without either it writes the spec from text. Stage 13 runs on demand — an incident, drift, or performance regression discovered there is deferred to a human, who may open a brand-new engagement at Stage 01, with no inherited tier assumption. Only the tier `nu-architect` assigned — not a blanket rule — decides whether a human touches any per-ticket stage. `nu-engineering-manager` and `nu-technical-writer` are advisory/cross-cutting and do not own a stage outright.

### Workspace Convention

> **Source of Truth**: `agents/_contracts/WORKSPACE-CONVENTION.md`

All work happens under `$NU_SDLC_WORKSPACE_ROOT` (defaults to `~/workspace`, override via env var):

| Type | Location | Purpose |
|------|----------|---------|
| **Orchestration** | `$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/{engagement_name}/` | Pipeline artifacts, inputs/outputs |
| **Source Code** | `$NU_SDLC_WORKSPACE_ROOT/{repo-name}/` | Product or client repos (cloned per engagement) |

**Branching**: `initiative/{engagement_name}` for nu-project-docs, `feature/{ticket-id}-{slug}` for source repos.

### Engagement-Level vs Per-Ticket vs Continuous Phases

Same underlying split as a single-tenant version of this pattern, but the "initiative" is here called an **engagement** because it may be a Nu product cycle, a client statement of work, or a single fixed-scope build. The 7 phases fall into three levels:

**Engagement-Level — Phase 1 (Stages 01-06, `nu-interviewer` → `nu-tech-lead`):**
- Working directory: `$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/{engagement_name}/`
- Runs ONCE per engagement before any tickets exist

**Per-Ticket — Phases 2-5 (Stages 07-12, `nu-architect` → `nu-release-agent`):**
- Orchestration: `$NU_SDLC_WORKSPACE_ROOT/nu-project-docs/2026/{engagement_name}/tickets/{ticket-id}/`
- Source code: `$NU_SDLC_WORKSPACE_ROOT/{target-repo}/` (on `feature/{ticket-id}-{slug}` branch)

**On demand — Phase 6 (Stage 13, `nu-sre-engineer` and peers):**
- Runs after release when asked; a finding is deferred to a human, who may open a new engagement at Stage 01

### Engagement Name

The `engagement_name` field (kebab-case, max 50 chars, pattern: `^[a-z0-9]+(-[a-z0-9]+)*$`) determines the engagement folder name. Auto-derived from the one-pager title, confirmed by Nu before Stage 1.

## Git Workflow

- Branch naming:
  - `principles/<domain>/<description>` — architecture principle changes
  - `agent/<agent-name>/<description>` — single agent changes
  - `feature/<description>` — cross-cutting changes (workspace, sizing, new agents, etc.)
  - `fix/<description>` — bug fixes, doc corrections
- PR title format: `feat(principles/<domain>): <what changed>` or `feat(agent/<name>): <what changed>`
- Conventional commits: `feat`, `fix`, `docs`, `chore`, etc.
- One agent per PR; include before/after test evidence for config changes

## Source-of-Truth Hierarchy

```
nu-sdlc                 ← THIS REPO (Layer 1)
         ↓
nu-project-docs         ← Engagement intent, design, decisions
         ↓
Delivery tracker            ← Tickets, epics — release tracking
         ↓
Agent Tasks                 ← Execution orchestration
```

## Key References

- `agents/_contracts/AGENT-CONTRACT-SPEC.md` — Frontmatter contract, the shared conduct block, and what `nu-sdlc scan` enforces
- `agents/_contracts/stage-registry.json` — Stage-to-agent mapping, `specialist_routing`, `triggers` (failure hand-off)
- `agents/_contracts/WORKSPACE-CONVENTION.md` — Workspace layout, path resolution, branching
- `agents/_contracts/CONTEXT-ENGINEERING.md` — What goes in an agent, a skill or a stage prompt; templates in `agents/_templates/`
- `agents/_templates/one-pager-template.md` — Business opportunity one-pager (Stage 0 input)
- `architecture-principles/agile-standards.md` — Story point convention and sizing modes
