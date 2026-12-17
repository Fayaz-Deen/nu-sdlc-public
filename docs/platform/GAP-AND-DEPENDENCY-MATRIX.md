# Gap and dependency matrix

**Status 2026-12-11** (local branch `nu/autonomy-2026-12-11`, `AUTONOMY-MISSION-REPORT-2026-12-11.md`):
closed or narrowed: M5b (provider usage only from supervisor logs), V5 (on main, PR #17), D4 in part (CI at
the PR head, PR #21; branch protection still the owner's), D3 in part (`release smoke`), A3 (codemap, PR #28),
A4 in part (forbidden-import rules), M4 in part (model classes, no measured routing), U4, U5, S6 in part
(licence check key), plus SEC-02 (signed policy), plain `next` leases and the supervisor session timeout.
Since, on `main` (PRs #36-#38): A4 cycles and new-dependency review, M4 `usage suggest-models`, 6.3 smoke hold.
On local `feat/sbom-recipe`: S6 SBOM per recorded release (sha256, tag and commit in the ledger; unsigned).
Open: S5 (hard blocker HB3), O4, agent consolidation, the rest of D3/D4, S6 signed attestation.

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
| S6 | Signed provenance attestation (SBOM and licence check done) | P3 | S | a human-held key | Yes: key |
| O4 | Evals as a release gate with repeats and pass rates | P2 | M | budget | Yes: spend |
| — | Agent consolidation (42 agents) | P3 | M | O4 data | Yes |

Closed in this pass: E5 (lease fencing), R5 (reworded criteria), M5 in part (`usage record-run`), E4 and C4 (`scripts/run.sh`, merged). Dependency order: V5 stands alone. M4 needs measured runs. S5 stands alone but is the largest.
