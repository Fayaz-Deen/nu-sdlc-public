# Gap and dependency matrix

P0 blocks a hard blocker in `readiness.json`. Size: S under 1 day, M 1 to 3 days, L 1 to 2 weeks.

| Id | Gap | Pri | Size | Depends on | Needs a human decision |
|---|---|---|---|---|---|
| M5b | Make `usage record` supervisor-only (agents cannot write usage) | P2 | S | S5 | No |
| S5 | State and CLI under a separate OS user, so an agent cannot rewrite the chain (blocker HB3) | P0 | L | — | Yes: machine setup, sudo |
| V5 | Reviewer identity from a recorded agent run, not a typed name (audit G4) | P1 | M | hook change | No |
| D4 | Remote CI status as release evidence; branch protection | P1 | M | — | Yes: plan/visibility of the GitHub repo |
| D3 | Deploy, smoke and health evidence (`commands.smoke` against a named environment) | P2 | M | — | Yes: environments, credentials |
| A3 | Incremental codebase index (imports, test map, dependents) | P2 | M | — | No |
| A4 | Architecture rules (module boundaries, cycles, unapproved deps, ADR required) | P2 | M | A3 | No |
| M4 | Model registry and routing from measured quality and cost | P2 | M | M5, evals | No |
| U4 | Detection for Gradle/Maven lint, .NET, Terraform, mobile | P2 | S | — | No |
| U5 | Cross-repo project registry | P3 | S | — | No |
| S6 | SBOM, licence, provenance | P3 | M | D4 | No |
| O4 | Evals as a release gate with repeats and pass rates | P2 | M | budget | Yes: spend |
| — | Agent consolidation (42 agents) | P3 | M | O4 data | Yes |

Closed in this pass: E5 (lease fencing), R5 (reworded criteria), M5 in part (`usage record-run`), E4 and C4 (`scripts/run.sh`, merged). Dependency order: V5 stands alone. M4 needs measured runs. S5 stands alone but is the largest.
