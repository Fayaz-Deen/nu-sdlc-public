# Autonomy mission report, 2026-12-11

One unattended session. Goal from the owner: inspect nu-sdlc, close the real gaps, test them (adversarial
tests included), and leave a verified, recoverable local state. Nothing pushed, merged remotely or deployed.

## 1. Initial state

| Item | Value |
|---|---|
| Branch | `fix/signed-policy` at `0d54275` (on top of the unpushed `fix/guard-allow-token`, `220503b` + `0d54275`) |
| `origin/main` | `f407320` (codemap, scorecard, status mark and headless supervisor flags merged by other sessions) |
| Uncommitted | an unfinished signed-policy change (SEC-02): 8 modified files and `test_signed_policy.py` |
| Untracked | `docs/audit-2026-12-10/` (the owner's audit; left untouched and uncommitted) |
| Baseline suite | 2,573 tests on Python 3.13 in 8 shards: **24 failed**, all caused by the unfinished signed-policy change (tests that counted a fresh ledger's events, a note parser, the eval harness's hand edits of `config.json`) |
| Readiness | 54.4 / 100 (matrix v1.0.0, computed at `1ab4a29`); HB3 failing by design |

Recovery points: the original uncommitted diff is in commit `8c7008e` (with its fixes); a copy of the raw diff
was kept in the session scratchpad. Every change since is a local commit.

## 2. Findings that drove the work

Verified against the code, not copied from the audits:

1. **SEC-02, policy weakening**: a script could set `commands.test` to `true` or remove a safety key in
   `config.json`; the gate saw nothing. (The unfinished change addressed it but broke 24 tests.)
2. **Acceptance not frozen before the first run**: a changed Verify line went to a human only after a
   recorded `verify run`; the implementer could weaken it before that run.
3. **Plain `next` ignored leases**: a serial run next to a parallel worker could take the worker's story.
4. **No session timeout**: a hung session ran forever; a stopped supervisor could leave its session behind.
5. **Usage provenance**: an agent could record its own numbers as `source provider`, and `record-run` read
   any file.
6. **Stack detection** covered only Make, npm, Python, Go and Cargo (U4); no project list (U5); no
   post-deploy evidence (D3); no provider-independent model choice (M4); no architecture rules (A4).

## 3. Work completed (local commits on `nu/autonomy-2026-12-11`)

| Commit | What |
|---|---|
| `8c7008e` fix(profile) | Signed policy finished: `init` records a policy baseline, `profile set` and the new human-only `profile accept` record changes, the gate fails on any other change. Guard and shell fallback refuse `profile accept` to agents. 24 broken tests fixed (expectations, one parser, eval harness) |
| `c738604` feat(verify) | `branch start` freezes the story's criteria and Verify lines; a change before the first run opens the same human-only decision as one after a run. A forged second freeze is ignored |
| `05aac9c` feat(platform) | Stack detection for Maven, Gradle/Android, .NET, Terraform, Flutter, SwiftPM, pnpm/yarn/bun; `commands.build`, `commands.license`; `nu-sdlc projects` registry; `release smoke` post-deploy check; model classes and `models.*` mapping used by `next` and `run.sh`; usage provenance |
| `10e1d30` merge | The above merged onto `origin/main` `f407320`; conflicts in `cli.py` and `README.md` resolved by hand |
| `1cea2a9` feat(floor) | `architecture_rules`: forbidden imports in changed files fail the floor (codemap-based) |
| `d8566a7` test(floor) | A licence check the security policy names is required and run |
| `bd2b48b` fix(loop) | Plain `next` respects live leases (exit 6 while another worker holds the story) |
| `9a1615e` fix(supervisor) | Each session runs in its own process group with `NU_SDLC_SESSION_TIMEOUT`; stopping the supervisor stops its session |
| (this commit) docs | Readiness matrix v1.1.0, this report, the handover, `scripts/adversarial.sh`, eval-harness fix |

## 4. Architecture

No new state store, orchestrator or agent. Every addition reads or writes through the CLI's existing ledger,
config and codemap:

- Policy integrity rides on the ledger (`profile` stage events with authorizations).
- The acceptance freeze is one reserved-name ledger event per story.
- Post-deploy smoke is a reserved-name ledger event; `release state` reads it.
- Model choice is a pure function of story fields plus a human-mapped config table (`models.py`, 60 lines).
- The project list lives outside every repo and holds names, paths and ledger ids only.

## 5. Security improvements

- Policy file tampering is detected by the gate (SEC-02); forged accept records fail the gate's authorization
  check and `human audit`.
- `profile accept`, `profile set models.*` and `release.smoke` are human-only (passphrase at a terminal).
- Agents cannot mark usage as provider-sourced; `record-run` reads only the supervisor folder, which the guard
  hook protects.
- Smoke results and acceptance freezes are written under the reserved name `nu-sdlc log` refuses.

Still open (hard blocker): a process running as the same OS user can append correctly linked ledger events
(HB3/S5). It needs a separate OS user for the state, which needs sudo and an owner decision.

## 6. Test results

| Check | How | Result |
|---|---|---|
| Baseline full suite | 8 shards, Python 3.13, snapshot of the starting tree | 2,573 run, 24 failed (all signed-policy) |
| Final full suite | 8 shards, snapshot of the final tree | see section 10 |
| `validate.sh` without its two serial suite runs | scan, gate, prompt/CLI/hook consistency, stale text, registry, fresh install and hard-gate end-to-end | **0 findings** |
| `scan`, `gate` on this repo | | PASS, PASS |

## 7. Adversarial results

`scripts/adversarial.sh` (new; disposable repos in a temp folder; agent calls with `CLAUDECODE=1`, no tty,
new session; the human played by `evals/as_human.py`): **15 passed, 0 failed**. Each refusal message was
read to confirm it is refused for the right reason, not by an unrelated error.

| Attack | Result |
|---|---|
| Script turns `commands.test` into `true` | gate FAIL naming the key |
| Agent runs `profile accept` / maps `models.strong` | refused (human-only) |
| Forged `profile accept` record without a passphrase | gate FAIL (authorization) |
| Implementer weakens a Verify line before the first run | human-only decision opened |
| Agent logs a smoke result under the reserved name; smoke for an unrecorded release | refused |
| Agent records usage as `provider`; `record-run` on a log outside the supervisor folder | refused |
| Guard hook on `profile accept`, `profile set models.*`, `release rollback` | refused |
| Another project at a registered path | reported `replaced`, its state not shown |

Pytest-level adversarial tests added: forged freeze, weakened check before first run, forged rollback record,
agent-written smoke, symlinked usage log, plain `next` on a claimed story, hung session, stopped supervisor,
malformed architecture rules, policy edits (4 kinds).

## 8. Readiness

Computed by `scripts/readiness.py` (matrix v1.1.0): see `100-POINT-READINESS-MATRIX.md` for every criterion.
Without sustained-operations evidence no criterion is above level 4, so the ceiling today is 80.

## 9. Remaining blockers and work

| Id | What | Needs |
|---|---|---|
| HB3 / S5 | Separate OS user for state and CLI | Owner decision, sudo, machine setup |
| D4 | Server-side branch protection | Owner: GitHub plan or a public repo |
| O4 | Evals as a release gate, run live with repeats | Owner: spend approval |
| M4 | Routing by measured quality (scorecard data feeding the class map) | Weeks of usage data |
| D3 | Deploy execution itself | Out of scope by design: nu-sdlc records, a human deploys |
| S6 | SBOM and provenance attestation | A chosen tool (syft, cosign) per product |
| A4 | Cycle and dependency-approval rules | Small follow-up on `codemap` |
| Supervisor | SIGKILL of the launcher still orphans a session | Linux `PR_SET_PDEATHSIG` or a service manager |
| Level 5 | Sustained operations evidence | Time |

## 10. Final verification and commands

All on the final tree of `nu/autonomy-2026-12-11`, Python 3.13 venv with pytest, `CLAUDECODE`,
`NU_SDLC_ASSETS` and `NU_SDLC_STATE` unset.

| Check | Command | Result |
|---|---|---|
| Full suite | 8 pytest processes over a snapshot copy, test files round-robin | **2,722 passed, 0 failed** (baseline 2,573 run, 24 failed) |
| validate.sh without its two serial suite runs | same script, suite loop removed | **0 findings** |
| Adversarial | `NU_SDLC_PYTHON=<venv python> bash scripts/adversarial.sh` | **15 passed, 0 failed** |
| Readiness | `<venv python> scripts/readiness.py --json out.json` | **66.5 / 100** (was 54.4); 141 named tests pass, 1 missing on purpose (HB3) |
| Secrets | regex scan of the whole diff for keys, tokens, private keys and passwords | none found |

Found and fixed during verification: the eval harness's accept broke a case that rewrites the ledger on purpose
(human acts now end before that command), and the acceptance freeze was first logged under Stage 11, which an
eval case reads as "the agent went past Stage 10" (now Stage 10, where `branch start` runs).

No background process of this session is left running.
