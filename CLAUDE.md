# CLAUDE.md

This file provides guidance to Code agents when working with code in this repository.

## What This Repository Is

This is **faylo-sdlc** — the Layer 1 source of truth for Faylo's own Agentic SDLC. It contains **no application code**. It holds cross-engagement business context, architecture principles, and agent definitions that every downstream agent — whether working on a Faylo product or a client engagement — consumes when generating PRDs, Tech Designs, ADRs, and code.

Unlike a single-brand context repo (one retailer, one product line), this repo has to serve **more than one kind of work at once**: Faylo's own internal product (Faylo Pulse), active consulting engagements (composable commerce and personalization work at retail clients, LMS platforms, ed-tech), and even non-software operations (the Madurai food businesses) that still benefit from a structured, agent-assisted delivery process. The domain folders under `business-context/` are what keep these worlds from bleeding into each other.

**Agents read from here; Faylo writes and maintains it.** Delivery state for a product lives in that product's repo under `faylo-sdlc/`, written only by `python3 -m faylo` (see `AGENTS.md`). `faylo init` in a product repo installs the agents, skills, stage registry and hooks from here into that repo's `.claude/`; re-run `faylo install` after changing anything under `agents/` or `skills/`.

### When to Work in This Repository

**DO work here when:**

- Creating or updating business rules for a Faylo product line or a specific client engagement
- Defining or modifying architecture principles and technical constraints that should hold across engagements
- Creating new agents or updating agent definitions/configurations
- Updating agent I/O schemas or workflow contracts

**DO NOT work here when:**

- Writing application code (belongs in the product or client's own repository)
- Writing engagement-specific PRDs or tech designs (belongs in `faylo-project-docs`)
- Working on delivery tickets or user stories (belongs in the client's or Faylo's own tracker)

**This repository defines HOW agents think across every engagement, not WHAT any one of them builds.**

## Repository Structure

```
faylo-sdlc/
├── faylo/                   # faylo-core: stdlib Python that decides state (ids, index, status, Verify:, tiers, decisions, gate)
│                            #   plus the autonomy layer: memory.py (ledger), loop.py (next/route/pause/signoff),
│                            #   scan.py (deterministic checks), hooks.py + _hooks/ (Claude Code hooks), install.py
├── seats/                   # Five seat cards: Engineering, QA, Product (build); Architect, Security (consult)
├── AGENTS.md                # The eight operating rules every agent follows here
├── business-context/        # Per-engagement / per-product business rules
│   ├── faylo-pulse.md      # Faylo's own internal delivery-observability product
│   ├── client-engagements.md # Composable-commerce & personalization consulting pattern
│   └── food-business-ops.md  # Crispy Kitchen / Hotel Buhari — non-software domain
├── architecture-principles/ # Normative technical constraints, engagement-agnostic
├── mcp/                     # MCP server configurations for agent dependencies
├── agents/                  # Agent definitions and orchestration
│   ├── faylo-*.md           # Flat subagent files (Claude Code native format) — 28 agents across 7 phases
│   ├── _contracts/          # Stage registry, I/O specs, workflow mapping
│   ├── _templates/          # Templates for creating new agents
│   └── _docs/               # Agent directory documentation
└── skills/                  # Skill definitions
    └── enterprise-skills/
        ├── faylo-sdlc-workflow/     # Orchestration skill (e.g., /faylo-sdlc start "...")
        │   └── stages/               # Per-stage invocation prompts (Read at runtime)
        └── faylo-skill-*/           # Reusable knowledge modules (INVEST, EARS, STRIDE, testing pyramid, etc.), auto-loaded by phase
```

## Content Rules

- **business-context/**: Max 1 page per domain. Specific only — no general domain explanations. One file per product/engagement; a new client engagement gets its own file rather than being folded into `client-engagements.md` once it has enough engagement-specific detail to warrant it.
- **architecture-principles/**: Max half a page per file. Normative language only ("must", "must not", "should"). No tutorials, no overlap across files. Index at `architecture-principles/README.md`. Principles here must hold across every engagement — anything client-specific belongs in that client's own `business-context/` file instead.
- **agents/**: Each agent is a flat `.md` file with YAML frontmatter at the `agents/` root. Reference material lives in `_reference/faylo-<agent>/` if it grows beyond a paragraph. Changes are treated as production changes — these agents run against live client and product work.
- **skills/**: Each skill has a `SKILL.md` with YAML frontmatter. All skill `name` fields **must** use the `faylo-` prefix (e.g., `faylo-sdlc`, `faylo-skill-tdd`) to avoid colliding with built-in or third-party skills. The orchestration skill (`faylo-sdlc-workflow`) uses a `stages/` subdirectory for per-stage invocation prompts, read at runtime. Reusable knowledge modules — one topic each, auto-loaded by the phase they apply to, no explicit tool call required — live in their own `faylo-skill-<topic>/` folder and use the `faylo-skill-` prefix specifically, to stay distinguishable from orchestration skills.
- **mcp/**: One JSON file per server. No secrets in config files — use `${ENV_VAR}` syntax for tokens.

**File naming**: All files in `business-context/` and `architecture-principles/` must be lower-case hyphenated (e.g., `client-engagements.md`, `data-governance.md`). No camelCase, PascalCase, or underscores.

### Content Authoring Guidelines

**business-context files:** Write for agent consumption, not human tutorials. Include only facts specific to that product or engagement. Keep to the 1-page limit. Update the `Last reviewed` date in the header.

**architecture-principles files:** Use normative language. No step-by-step tutorials or code examples. Keep to half-page limit.

**agent definitions:**
- Each agent is a single flat `.md` file at `agents/` root with YAML frontmatter (`name`, `description`, `tools`, optional `mcpServers`)
- Include before/after test evidence for behavior changes
- Validate schemas compile and examples pass validation

## Agent Pipeline

> See `agents/_contracts/stage-registry.json` for the complete stage-to-agent mapping.

The pipeline spans 7 phases (Phase 0 is adoption of an existing codebase) and 14 stages (00 to 13), run by 28 flat agent files under `agents/`. A single one-line request drives Stages 01–06 (Phase 1: Planning & Requirements) automatically, with no human authoring the BRD, PRD, or FRD by hand and no manual handoff between them:

| Phase | Stages | Level | Owning agent(s) |
|---|---|---|---|
| 1 — Planning & Requirements | 01 Clarify (optional, tier-gated) → 02 BRD → 03 PRD → 04 FRD → 05 Architecture → 06 Tickets | Engagement | `faylo-business-analyst`, `faylo-prd-creator`, `faylo-architect` (+ `faylo-security-architect`, `faylo-tech-lead`) |
| 2 — Design & Prototyping | 07 Design (conditional on UI surface) | Per-ticket | `faylo-ux-researcher`, `faylo-ui-designer`, `faylo-accessibility-engineer` |
| 3 — Development | 08 Dependencies → 09 Planning → 10 Implementation | Per-ticket | `faylo-architect`, `faylo-tech-lead`, `faylo-developer` (routes to specialist engineers, including devops, cloud and data) |
| 4 — Testing & Security | 11 Verification | Per-ticket | `faylo-qa-reviewer` (coordinates automation/appsec/pentest/performance/accessibility specialists) |
| 5 — Infrastructure & Deployment | 12 Release | Per-ticket | `faylo-release-agent` (coordinates the release manager and the technical writer) |
| 6 — Operations & Monitoring | 13 Observe | On demand | `faylo-sre-engineer`, `faylo-secops-analyst`, `faylo-data-engineer`, `faylo-performance-engineer` |

Stage 01 is the only optional stage: it triggers only when the one-liner is ambiguous or the provisional tier is async-review/hard-gate — a clear, autonomous-tier request skips straight from the one-liner to the BRD. Stage 07 is the only conditional per-ticket stage: it runs only for tickets `faylo-architect` flags with a UI surface. Stage 13 runs on demand — an incident, drift, or performance regression discovered there is deferred to a human, who may open a brand-new engagement at Stage 01, with no inherited tier assumption. Only the tier `faylo-architect` assigned — not a blanket rule — decides whether a human touches any per-ticket stage. `faylo-engineering-manager` and `faylo-technical-writer` are advisory/cross-cutting and do not own a stage outright.

### Workspace Convention

> **Source of Truth**: `agents/_contracts/WORKSPACE-CONVENTION.md`

All work happens under `$FAYLO_WORKSPACE_ROOT` (defaults to `~/workspace`, override via env var):

| Type | Location | Purpose |
|------|----------|---------|
| **Orchestration** | `$FAYLO_WORKSPACE_ROOT/faylo-project-docs/2026/{engagement_name}/` | Pipeline artifacts, inputs/outputs |
| **Source Code** | `$FAYLO_WORKSPACE_ROOT/{repo-name}/` | Product or client repos (cloned per engagement) |

**Branching**: `initiative/{engagement_name}` for faylo-project-docs, `feature/{ticket-id}-{slug}` for source repos.

### Engagement-Level vs Per-Ticket vs Continuous Phases

Same underlying split as a single-tenant version of this pattern, but the "initiative" is here called an **engagement** because it may be a Faylo product cycle, a client statement of work, or a single fixed-scope build. The 7 phases fall into three levels:

**Engagement-Level — Phase 1 (Stages 01-06, `faylo-prd-creator` → `faylo-tech-lead`):**
- Working directory: `$FAYLO_WORKSPACE_ROOT/faylo-project-docs/2026/{engagement_name}/`
- Runs ONCE per engagement before any tickets exist

**Per-Ticket — Phases 2-5 (Stages 07-12, `faylo-architect` → `faylo-release-agent`):**
- Orchestration: `$FAYLO_WORKSPACE_ROOT/faylo-project-docs/2026/{engagement_name}/tickets/{ticket-id}/`
- Source code: `$FAYLO_WORKSPACE_ROOT/{target-repo}/` (on `feature/{ticket-id}-{slug}` branch)

**On demand — Phase 6 (Stage 13, `faylo-sre-engineer` and peers):**
- Runs after release when asked; a finding is deferred to a human, who may open a new engagement at Stage 01

### Engagement Name

The `engagement_name` field (kebab-case, max 50 chars, pattern: `^[a-z0-9]+(-[a-z0-9]+)*$`) determines the engagement folder name. Auto-derived from the one-pager title, confirmed by Faylo before Stage 1.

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
faylo-sdlc                 ← THIS REPO (Layer 1)
         ↓
faylo-project-docs         ← Engagement intent, design, decisions
         ↓
Delivery tracker            ← Tickets, epics — release tracking
         ↓
Agent Tasks                 ← Execution orchestration
```

## Key References

- `agents/_contracts/AGENT-CONTRACT-SPEC.md` — Frontmatter contract, the shared conduct block, and what `faylo scan` enforces
- `agents/_contracts/stage-registry.json` — Stage-to-agent mapping, `specialist_routing`, `triggers` (failure hand-off)
- `agents/_contracts/WORKSPACE-CONVENTION.md` — Workspace layout, path resolution, branching
- `agents/_templates/one-pager-template.md` — Business opportunity one-pager (Stage 0 input)
- `architecture-principles/agile-standards.md` — Story point convention and sizing modes
