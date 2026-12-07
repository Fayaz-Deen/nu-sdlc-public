# Agent Directory

42 agents across 7 phases (Phase 0 is adoption of an existing codebase). See `agents/_contracts/stage-registry.json` for the machine-readable stage mapping, including which stages are conditional (07, and several Stage 05 and 10-13 specialists) and the three workflows beside `start` (discover, hotfix, maintain). No stage is optional: Stage 01 always runs.

## Phase 1 — Planning & Requirements (Engagement-level, Stages 01-06)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-interviewer` | 01 (Clarify, always run) | Proposes the next batch of interview questions for a new request; names the areas a business-context file already answers |
| `nu-business-analyst` | 00 (as-is documents), 04 (FRD edge cases) | Writes the as-is product and requirements documents; lists FRD edge cases |
| `nu-prd-creator` | 02 (BRD), 03 (PRD), 04 (FRD), 06 (Tickets, co-owner), quick (owner) | Drafts all three requirements documents automatically; scopes a small request in the quick workflow |
| `nu-security-architect` | 05 (conditional), 09 (conditional) | Threat-models work at async-review tier or above |
| `nu-compliance-reviewer` | 05 (conditional), 11 (conditional specialist) | Privacy review of the design and the built change when the work touches personal data |
| `nu-architect` | 00, 05, 08, 09 | Assigns autonomy tier; owns per-ticket dependency/planning |
| `nu-tech-lead` | 06 (Tickets, co-owner), 09 (Planning, conditional) | Sanity-checks ticket breakdown and sequencing |
| `nu-product-manager` | 06, discover (owner) | Puts an epic's stories in order; writes two or three options for an idea |
| `nu-estimator` | 06, discover | Story points for an epic's stories; T-shirt sizes for an idea's options |
| `nu-market-researcher` | discover | Gathers what already exists for an idea, with a source for every claim |
| `nu-decision-maker` | *(any stage that ends with an open decision)* | Answers a deferred decision when a written basis exists; leaves it for a human when none does |
| `nu-engineering-manager` | *(advisory, no stage)* | Rolling delivery health metrics |
| `nu-technical-writer` | 00 (business-context draft), 06 (doc stub), 12 (doc finalize) | Documentation |

## Phase 2 — Design & Prototyping (Per-ticket, Stage 07, conditional on UI surface)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-ux-researcher` | 07 | User journeys / personas |
| `nu-ui-designer` | 07 | Component/wireframe spec |
| `nu-accessibility-engineer` | 07, 11 | WCAG review of spec and implementation |

## Phase 3 — Development (Per-ticket, Stages 08-10)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-architect` | 08, 09 | Dependencies, planning |
| `nu-developer` | 10 | Routes ticket to the right specialist engineer |
| `nu-frontend-engineer` | 10 (specialist) | Client-side implementation |
| `nu-backend-engineer` | 10 (specialist) | Server/API implementation |
| `nu-fullstack-engineer` | 10 (specialist) | Small tickets spanning both |
| `nu-database-engineer` | 10 (specialist) | Schema and migrations |
| `nu-mobile-engineer` | 10 (specialist) | Mobile client implementation |
| `nu-devops-engineer` | 10 (conditional specialist) | CI/CD pipeline and containers |
| `nu-cloud-engineer` | 10 (conditional specialist) | Infrastructure-as-code |
| `nu-data-engineer` | 10 (conditional specialist), 13 | Instrumentation; pipeline health |
| `nu-dependency-engineer` | 10 (specialist, upgrade stories), maintain (owner) | Lists outdated and vulnerable dependencies and opens upgrade stories; makes the upgrade |
| `nu-content-writer` | 10 (specialist, surface `content`) | Drafts menu text, captions and campaign copy; always a draft for a human to review |

## Phase 4 — Testing & Security (Per-ticket, Stage 11)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-qa-reviewer` | 11 | Coordinates verification specialists; can raise tier |
| `nu-qa-automation-engineer` | 11 (specialist) | Automated tests for the story's criteria |
| `nu-appsec-engineer` | 11 (conditional specialist) | OWASP-style app-sec review |
| `nu-pentest-engineer` | 11 (hard-gate only) | Adversarial testing on new attack surfaces |
| `nu-performance-engineer` | 11, 13 | Performance budgets; production perf monitoring |
| `nu-code-reviewer` | 11 (specialist, every story) | Reviews the story's diff and records the independent review with its verdict |
| `nu-api-contract-engineer` | 11 (conditional specialist) | Checks a change to a shared contract for breaking changes |
| `nu-environment-engineer` | 11 (conditional specialist) | Starts the build locally before pentest, performance or accessibility testing, and hands over its address |
| `nu-compliance-reviewer` | 11 (conditional specialist) | Privacy review of the built change when it touches personal data |

## Phase 5 — Infrastructure & Deployment (Per-ticket, Stage 12)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-release-agent` | 12 | Enacts the tier; coordinates the release manager and the technical writer |
| `nu-release-manager` | 12 (specialist) | Version bump and changelog |
| `nu-finops-engineer` | 12 (conditional specialist), 13 | Running cost of new infrastructure; real spend against the estimate |
| `nu-integrator` | 12 (`integration: local`) | Merges a story's branch, once its release gate passed, into the base branch in the local repo, one at a time; never pushes |

## Phase 6 — Operations & Monitoring (On demand, Stage 13)

| Agent | Stage(s) | Role |
|---|---|---|
| `nu-sre-engineer` | 13 | SLOs, runbooks; defers findings to a human |
| `nu-secops-analyst` | 13 | Production security/anomaly monitoring |
| `nu-data-engineer` | 13 | Pipeline freshness / data-quality drift |
| `nu-performance-engineer` | 13 | Production performance regressions |
| `nu-finops-engineer` | 13 | Real spend against the estimate |
| `nu-incident-commander` | 13, hotfix (owner) | Commands an incident; triages a production problem and opens the hotfix epic and its story |

---

In the full pipeline Stage 01 always runs (a hotfix or quick epic is exempt): `nu-interviewer` proposes the questions and the human answers them, one question per message, until the read-back is confirmed and `nu-sdlc interview close` passes. Stages 02–06 then run automatically, with no manual document authoring in between; `nu-prd-creator` drafts the BRD, PRD, and FRD itself. Stage 07 runs only for UI-surfaced tickets. Stages 08–12 then run per ticket, gated only where the tier `nu-architect` assigned actually requires a human. Stage 13 runs on demand; a finding is deferred to a human, who may open a new engagement at Stage 01.
