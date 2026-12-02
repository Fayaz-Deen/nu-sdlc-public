# Agent Directory

28 agents across 7 phases (Phase 0 is adoption of an existing codebase). See `agents/_contracts/stage-registry.json` for the machine-readable stage mapping, including which stages are optional (01) or conditional (07, and several Stage 10-12 specialists).

## Phase 1 — Planning & Requirements (Engagement-level, Stages 01-06)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-business-analyst` | 00 (as-is documents), 01 (Clarify, conditional), 04 (FRD edge cases) | Writes the as-is product and requirements documents; answers scoping questions from written context; lists FRD edge cases |
| `faylo-prd-creator` | 02 (BRD), 03 (PRD), 04 (FRD), 06 (Tickets, co-owner) | Drafts all three requirements documents automatically |
| `faylo-security-architect` | 05 (conditional), 09 (conditional) | Threat-models work at async-review tier or above |
| `faylo-architect` | 00, 05, 08, 09 | Assigns autonomy tier; owns per-ticket dependency/planning |
| `faylo-tech-lead` | 06 (Tickets, co-owner), 09 (Planning, conditional) | Sanity-checks ticket breakdown and sequencing |
| `faylo-engineering-manager` | *(advisory, no stage)* | Rolling delivery health metrics |
| `faylo-technical-writer` | 00 (business-context draft), 06 (doc stub), 12 (doc finalize) | Documentation |

## Phase 2 — Design & Prototyping (Per-ticket, Stage 07, conditional on UI surface)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-ux-researcher` | 07 | User journeys / personas |
| `faylo-ui-designer` | 07 | Component/wireframe spec |
| `faylo-accessibility-engineer` | 07, 11 | WCAG review of spec and implementation |

## Phase 3 — Development (Per-ticket, Stages 08-10)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-architect` | 08, 09 | Dependencies, planning |
| `faylo-developer` | 10 | Routes ticket to the right specialist engineer |
| `faylo-frontend-engineer` | 10 (specialist) | Client-side implementation |
| `faylo-backend-engineer` | 10 (specialist) | Server/API implementation |
| `faylo-fullstack-engineer` | 10 (specialist) | Small tickets spanning both |
| `faylo-database-engineer` | 10 (specialist) | Schema and migrations |
| `faylo-mobile-engineer` | 10 (specialist) | Mobile client implementation |
| `faylo-devops-engineer` | 10 (conditional specialist) | CI/CD pipeline and containers |
| `faylo-cloud-engineer` | 10 (conditional specialist) | Infrastructure-as-code |
| `faylo-data-engineer` | 10 (conditional specialist), 13 | Instrumentation; pipeline health |

## Phase 4 — Testing & Security (Per-ticket, Stage 11)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-qa-reviewer` | 11 | Coordinates verification specialists; can raise tier |
| `faylo-qa-automation-engineer` | 11 (specialist) | Automated tests for the story's criteria |
| `faylo-appsec-engineer` | 11 (conditional specialist) | OWASP-style app-sec review |
| `faylo-pentest-engineer` | 11 (hard-gate only) | Adversarial testing on new attack surfaces |
| `faylo-performance-engineer` | 11, 13 | Performance budgets; production perf monitoring |

## Phase 5 — Infrastructure & Deployment (Per-ticket, Stage 12)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-release-agent` | 12 | Enacts the tier; coordinates the release manager and the technical writer |
| `faylo-release-manager` | 12 (specialist) | Version bump and changelog |

## Phase 6 — Operations & Monitoring (On demand, Stage 13)

| Agent | Stage(s) | Role |
|---|---|---|
| `faylo-sre-engineer` | 13 | SLOs, runbooks; defers findings to a human |
| `faylo-secops-analyst` | 13 | Production security/anomaly monitoring |
| `faylo-data-engineer` | 13 | Pipeline freshness / data-quality drift |
| `faylo-performance-engineer` | 13 | Production performance regressions |

---

Stages 01–06 run automatically from a single one-line request, with no manual document authoring in between — `faylo-prd-creator` drafts the BRD, PRD, and FRD itself, `faylo-business-analyst` only steps in at Stage 01 when the request is ambiguous or looks tier-heavy. Stage 07 runs only for UI-surfaced tickets. Stages 08–12 then run per ticket, gated only where the tier `faylo-architect` assigned actually requires a human. Stage 13 runs on demand; a finding is deferred to a human, who may open a new engagement at Stage 01.
