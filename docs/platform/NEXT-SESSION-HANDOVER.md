# Next-session handover (2026-12-11)

## Where things are

- **`main`:** `e59131f` holds the autonomy mission (PRs #31-#35), A4 / M4 / 6.3 and the readiness docs
  (PRs #36-#39) and S6, the SBOM per recorded release (PR #40). Branch `feat/adversarial-and-eval-gate`
  adds the adversarial tests for the 17 level-3 criteria (with nine fixes) and the O4 eval gate.
- **Nothing deployed.** `docs/audit-2026-12-10/` is still untracked, as found.
- **Verified:** full suite on `feat/adversarial-and-eval-gate` 2,803 passed, 0 failed.
- **Readiness:** 77.1 / 100, see `100-POINT-READINESS-MATRIX.md` (computed, matrix v1.3.0). The 17
  criteria at level 3 (U1 U2 U4 R1 R2 R5 A2 E1 E3 V4 S4 C3 C4 M3 O1 O2 O3) now name adversarial tests and reach
  level 4; the attacks found and fixed nine bugs (listed in commit `fix(core): Close nine gaps ...`). O4 (evals
  as a release gate) reaches level 4. History: 68.9 with S6, 68.3 at `98a0347`, 66.5 at matrix v1.1.0, 54.4 at
  `1ab4a29`.
  100/100 is denied by hard blocker HB3 (same-OS-user ledger forgery) and by the absence of
  sustained-operations evidence (ceiling 80 until then).
- **Full report:** `AUTONOMY-MISSION-REPORT-2026-12-11.md`.

## What was done

1. Finished the signed policy (SEC-02): the gate fails a `config.json` changed outside `profile set` /
   `profile accept` (both human-only). Fixed the 24 tests the unfinished change had broken.
2. Acceptance frozen at `branch start`: weakening a check before the first run goes to a human.
3. Stack detection for Maven, Gradle/Android, .NET, Terraform, Flutter, SwiftPM, pnpm/yarn/bun;
   `commands.build`, `commands.license`.
4. `nu-sdlc projects add|list|remove`: machine-wide project list, identity by ledger id.
5. `nu-sdlc release smoke --tag --env`: post-deploy evidence; a failure makes `release state` RELEASE_FAILED;
   rollback verified only by a passing smoke of the release rolled back to.
6. Model classes (`models.py`): light/standard/strong from tier and points, strong on the last retry;
   `models.*` (human-only) maps them to provider model ids; `next` and `run.sh` use it.
7. Usage provenance: `provider` only from a supervisor log; `usage show` splits spend by source.
8. `architecture_rules`: forbidden imports in changed files fail the floor.
9. Plain `next` respects live leases; `run.sh` session timeout and process-group stop.
10. `scripts/adversarial.sh`: 15 live attack scenarios in throwaway repos.

## How to check it yourself

```bash
cd ~/nu-sdlc && git log --oneline origin/main..nu/autonomy-2026-12-11
```

```bash
NU_SDLC_PYTHON=<a python 3.10+ with pytest> bash scripts/adversarial.sh
```

```bash
<python 3.10+> scripts/readiness.py
```

The full suite is slow serially on this Mac; run it in shards (one pytest process per group of test files)
with `CLAUDECODE` and `NU_SDLC_ASSETS` unset.

## Decisions waiting for you

- Push `feat/sbom-recipe` and open its PR (title only). CI is billing-blocked; the local gate is `validate.sh`.
- Set `release.sbom` with `nu-sdlc profile set` in each product repo (`profile show` suggests a recipe:
  npm, cyclonedx-py, cyclonedx-gomod or syft); nu-sdlc installs none of these tools.
- This repo's own `.claude/settings.json` guard command: run `nu-sdlc hooks install` yourself if `doctor`
  says it is outdated (agents cannot write it).
- HB3 / S5: a separate OS user for the state (sudo). Design: `docs/adaptive-orchestration/security-hardening/`.
- Live evals (spend) to move O4 and give level-5 evidence over time.
- Map `models.light/standard/strong` with `nu-sdlc profile set` in each product repo if you want the
  supervisor to pick models; until then nothing changes.

## Next engineering steps (no decision needed)

Done since (branches `feat/architecture-cycles-deps`, `feat/scorecard-model-suggestion`,
`feat/smoke-failure-decision`, plus `docs/readiness-a4-m4-smoke`; readiness 68.3 with all four merged):
cycle and new-dependency rules (A4), `usage suggest-models` (M4), and a failing post-deploy smoke now
holds all but hotfix work (6.3).

1. S6 merged (PR #40): `nu-sdlc release sbom --tag <v>` keeps the CycloneDX or SPDX JSON of a
   recorded release with its sha256, tag and commit in the ledger; the gate fails a changed or missing SBOM.
   Still open: a signed attestation (cosign), which needs a key a human holds.
2. Multi-agent, any-platform work: see `MULTI-AGENT-PLAN.md` (runtime adapters for Codex, Gemini and
   Hermes, a portable `nu-sdlc run`, Windows locks; no Rust rewrite now).
3. Stage 13 telemetry through a logs/metrics MCP for one live product (6.4).
4. Agent consolidation study (42 agents) once eval data exists.
