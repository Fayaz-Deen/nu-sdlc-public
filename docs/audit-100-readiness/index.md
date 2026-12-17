# nu-sdlc: 100/100 readiness audit

2026-12-11. Local branch `audit/100-readiness` from `main` `01035e8`. **All changes are uncommitted and
nothing was pushed.**

## Qualification

**NOT QUALIFIED.** nu-sdlc is not ready for a trusted-autonomy claim, and it does not have 100/100 in any
scope.

| | Before (`01035e8`) | Now (audit branch) |
|---|---|---|
| v1 score (historical model) | 77.1 | 78.4 (matrix v1.4.0) |
| v2 score (equal weight per criterion, whole numbers) | 77 | 78 |
| Core SDLC | NOT QUALIFIED | NOT QUALIFIED: HB3 fails; D4 at level 2 |
| Security enforcement | NOT QUALIFIED | NOT QUALIFIED: HB3 fails; S5 at level 2 |
| Runtime and platform | not assessed | not assessed (only Claude Code on macOS has ever run) |
| Criteria at level 5 | 0 | 0 |
| Full suite | 2,804 passed | 2,913 passed, 21 skipped (cross-UID tests), 0 failed |

v1 is kept so the trend stays comparable: 54.4, 66.5, 68.3, 68.9, 77.1, 78.4. Approved scoring changes
belong to v2, which is a proposal until the owner approves its thresholds.

## Batch A done (2026-12-11): HB3 holds against a real second OS user

**What was set up.** The owner ran A1 and A2. The result:

- a hidden user `nu-agent`, uid 401, with group `nu-agents`;
- the sudoers rule `<owner> ALL=(nu-agent) NOPASSWD: ALL`, validated by `visudo` before install;
- `nu-agent` has no sudo of its own.

**Results.**

- The preflight passes on every line.
- The cross-UID boundary tests and the HB3 test pass: **21 passed, 0 skipped**. The attacks ran as uid 401
  against a service and state owned by uid 504.

**Two real deployment defects, found by the first real run and fixed.**

- **`HOME` under sudo.** `sudo -u` on macOS kept the owner's `HOME`, so agent programs read the owner's git
  config and dotfiles.
  - The runner is now `sudo -n -H -u <agent> --`.
  - The service refuses to start with a sudo runner that lacks `-H`.
- **Dubious ownership.** Git, run as the agent, refused the owner-owned repo folder.
  - The setup script now adds the repo to the agent's own `safe.directory`.
  - The test harness adds its temporary repo and removes it at teardown.

**Readiness with the agent user set** (`NU_SDLC_TEST_AGENT_USER=nu-agent`): v1 **79.0**.

- All eight hard blockers hold.
- S5 reaches level 4.
- Only D4 is below level 4, at 2.

**Still NOT QUALIFIED:**

- governance not approved;
- thresholds still proposed;
- D4 at level 2, for core SDLC.

Security enforcement now fails only on governance and thresholds.

**Machine-dependent result.** Without `NU_SDLC_TEST_AGENT_USER` (CI, another machine), the boundary tests
skip, count as missing, and HB3 fails again. That is intended: a skip is never a pass.

## Fast-track pass (after `1658152`, uncommitted)

**Readiness after this pass:**

- v1 is 78.4 (matrix v1.5.0) and v2 is 78.
- Full suite: 3,028 passed, 23 skipped, 0 failed.
- Both scopes are NOT QUALIFIED, with four gates failing:
  - governance not approved;
  - thresholds still proposed;
  - HB3;
  - S5 and D4 at level 2.
- Every remaining action is in `owner-actions.md`, in three batches.

**Changes in this pass:**

- **Readiness governance.** QUALIFIED now needs a human-approved digest of the blockers, the thresholds
  and each criterion's state and evidence, anchored outside the repository, plus `status: approved`.
  Before this, the matrix author could qualify their own claims.
- **Portable locks.** `locks.file_lock` uses `fcntl` on POSIX and `msvcrt` on Windows, and raises when
  neither exists. Before this, the decisions and ledger locks did nothing without `fcntl`, and the
  projects lock crashed.
- **D3.**
  - Probe output is parsed strictly, and the commit is compared in full.
  - A digest with no SBOM on record is recorded as `artifact=unverified`.
  - A pass in one environment no longer lifts a failure held in another.
- **D4.**
  - Protection is read for the PR's own base branch.
  - A required check that names an app counts only runs of that app.
  - All pages of check runs are read.
  - A CI pass on one head is never reused after a force push.
- **S5.**
  - Session and request pruning that keeps replay refused.
  - Mode-bit and ACL checks on macOS and Linux.
  - Crash detection: the gate names the files an interrupted request changed.
  - Text and line-break hardening.
  - A per-request symlink recheck, a single-service lock, a client check against symlinked sockets.
  - `service check --preflight`.
  - 21 new same-UID tests.
- **Level 5.**
  - Proposed contracts for all 48 criteria; only V1, D3 and D4 are measurable today (IG1 to IG8 list the
    gaps).
  - `scripts/evidence_report.py`.
  - Review checklists that say which items need a non-AI or other-vendor reviewer.

## What changed (first pass, commit `1658152`)

1. **Scorer.**
   - Level 5 can no longer come from typed text.
   - It needs an active evidence contract, met by a snapshot the evaluator recomputes from the source and
     finds anchored outside the repository.
   - The v2 qualification model adds non-compensable gates, minimum dimension levels, per-scope status, a
     sensitivity analysis and criterion metadata.

   See `scoring-model.md` and `evidence-model.md`.
2. **D3.** Post-deploy evidence is recorded per human-classified environment: version probe, artifact
   check, health, staleness, and a production class that test evidence can never fill. D3 moves to
   `implemented` (level 4). No live environment has been verified yet. See `deployment-ci.md`.
3. **D4.**
   - Only check runs from allowlisted apps count; commit statuses that a token can post count only when a
     human allowlists them.
   - Nine CI states.
   - Branch protection and rulesets are read and recorded, and can be required.

   D4 stays `partial` (level 2): it is tested only against fixtures. See `deployment-ci.md`.
4. **S5.**
   - The state service, protocol v1, client routing and a setup script that prints the commands.
   - 27 same-UID tests pass; 21 cross-UID boundary tests are written and skipped.
   - S5 moves from level 1 to 2. HB3 still fails, on purpose, until the boundary tests run against a real
     second user.

   See `threat-model.md` and `security-validation.md`.

## Not achieved, and why

See `remaining-work.md`. The short version:

- **HB3 and S5** need an agent OS user (owner sudo) and a run of the cross-UID tests.
- **D4** needs a real remote CI run and a real protection read.
- **Level 5** needs pre-registered real operation over weeks.
- **Independence** needs reviewers who are not this model.
- **Runtimes and platforms:** Codex, Gemini and Hermes are unsupported; Windows is unsupported; Linux is
  unverified.

## Files in this report

- `baseline.md`
- `gap-register.md`
- `threat-model.md`
- `scoring-model.md`
- `evidence-model.md`
- `level5-contracts.proposed.json` and `level5-evidence-report.md`
- `decisions-2026-12-16.md` (instrumentation decisions: C1 pull-request send-backs, R5 shared evidence)
- `canary-design.md` (proposed IG4 canaries for V2, S7, O2, S2; not implemented)
- `security-validation.md`
- `deployment-ci.md`
- `runtime-compatibility.md`
- `test-results.md`
- `remaining-work.md`

## Files changed in the repository

**Modified:**

- `README.md`
- `docs/platform/readiness.json`
- `nu_sdlc/cli.py`
- `nu_sdlc/pr.py`
- `nu_sdlc/profile.py`
- `nu_sdlc/release.py`
- `scripts/readiness.py`
- tests: `test_completion.py`, `test_ledger_chain.py`, `test_pr.py`, `test_readiness.py`,
  `test_readiness_model.py`, `test_release_smoke.py`

**New:**

- `nu_sdlc/ci.py`
- `nu_sdlc/deploy.py`
- `nu_sdlc/service.py`
- `nu_sdlc/service_client.py`
- `scripts/evidence_snapshot.py`
- `scripts/readiness_v2.py`
- `scripts/state-service-setup.sh`
- `docs/platform/STATE-SERVICE-PROTOCOL.md`
- tests: `test_pr_ci.py`, `test_readiness_model.py`, `test_state_service.py`,
  `test_state_service_boundary.py`, `crossuid.py`, `crossuid_agent.py`
- fixtures: `fixtures/gh_ci.json`, `fixtures/readiness-1.3.0.json`

**Dependencies added:** none (stdlib only).

## Changes to existing tests

| Test | Change | Why |
|---|---|---|
| `test_readiness.py` | `sustained` text now gives level 4 | Closes the scorer hole |
| `test_pr.py` | Expects the richer CI note and the state `passing`; the stub answers `gh api` | D4 records check-run identity |
| `test_completion.py` | Stub answers `gh api`; one fixture gains the `status` field every real check run has | D4 reads check runs; a run without a status is pending, the safe reading |
| `test_readiness_model.py` | Historical check pinned to the v1.3.0 matrix; current-matrix expectations updated (78) | Matrix v1.4.0 |

Known regressions: none in the suite.
