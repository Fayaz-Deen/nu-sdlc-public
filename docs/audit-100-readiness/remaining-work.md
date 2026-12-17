# Remaining work and blockers

Everything here is incomplete. Nothing on this page is claimed as done.

## Needs the owner (cannot be done by an agent)

| Item | Why only the owner can do it | Unblocks |
|---|---|---|
| Create an agent OS user and the sudoers rules (`sh scripts/state-service-setup.sh` prints them); run the cross-UID tests with `NU_SDLC_TEST_AGENT_USER` set | Needs sudo; agents must not change system or security settings | S5 above level 2; HB3 (the only honest way it passes) |
| Run the state service for real product repos (launchd or systemd unit printed by the setup script) | Machine setup | Trusted state for every other criterion |
| Approve the qualification thresholds in `readiness.json` (`qualification.status: proposed`) | Governance decision; an agent setting its own gates is not independent | v2 qualification becoming binding |
| Capture real GitHub answers into `nu_sdlc/tests/fixtures/gh_ci.json` (commands in `deployment-ci.md` section 4) | The agent guard refuses `gh api` and `gh pr` | D4 tests against real shapes |
| A real passing and a real failing remote CI run through `pr sync`, on the public mirror or a scratch public repo (Actions and rulesets are free there) | Remote CI is billing-blocked on the private repo; pushing is human-only | D4 to `implemented` |
| Read the real branch protection of the target repo; decide `pr_ci_enforcement` | Owner's GitHub settings and plan | D4 enforcement evidence |
| One `release smoke` against a real environment with `release.version_probe` and `release.health` set | Needs a deployed environment | D3 live demonstration |
| Pre-register and run level-5 evidence windows; write anchors outside the repo | Weeks of real operation; spend; a human-only step | Any criterion at level 5 |
| Independent review: another model or vendor, a human reviewer, and an external security assessor for S5 and HB3 | Independence cannot be produced by the same agent | G11; a security-assured claim |
| Live evals | Spend | O4 evidence; agent consolidation |

The consolidated, ordered list is `owner-actions.md` (batches A, B and C).

## Engineering still open (no owner decision needed)

- **Instrumentation for level 5** (`evidence-model.md`, IG1 to IG8). The two biggest:
  - log the gate result per run (IG1);
  - log refusals from the CLI, the guard and the service (IG2).

  Together they would make about 15 more criteria measurable. Not done in this pass: both add ledger
  events on every gate run and need their own change, with a review of how much they grow the ledger.
- **D4 notes record the app's name, not its id.** The app id is checked only at merge time.
- **`artifact=unverified` records drop the probe's digest.**

- **Mutation testing** of the chain, floor, gate, human and guard paths (G16). The plan is a small stdlib
  mutation script, not a dependency.
- **Backup, restore and retention** for the state folder (G17). Under S5 this belongs to the service
  owner.
- **Alerting** on supervisor stops (G18).
- **More adversarial tests** for single-test criteria (G19) and single-test blockers HB4 to HB7 (G20).
- **Runtime adapters** for Codex, Hermes, Gemini or Antigravity: `MULTI-AGENT-PLAN.md` phases 1 to 6.
- **Windows support** (portable locks, a Python supervisor) and Linux and Windows test runs.
- **Python 3.10 to 3.12** test runs.
- **State service hardening:**
  - prune the request and session tables;
  - check ACLs as well as mode bits;
  - roll back the files a crashed request changed;
  - read protection for the PR's own base branch;
  - more than 100 check runs per commit;
  - compare a ruleset's required app id against the app that made each run.
- **A CLI helper to append evidence anchors.** It needs a new human-only action and a guard rule.

## Not achievable as asked, and why

- **Distinguishing individual agent sessions that share one OS UID.** Any same-UID process can read a
  sibling's token, environment and files, so the service cannot authenticate a process against a hostile
  sibling. The design binds sessions for accounting and scope only. The security property is agent UID
  versus owner UID. Telling sessions apart for real needs one OS user per concurrent agent.
- **Protection against root or the state owner's own account.** Out of scope by definition.
- **Proving that an agent-written check is meaningful.** Ledger integrity is not verification. Review, the
  floor's guards, human sign-off on hard-gate tiers, and evals stay the controls for this.
