# Gap register

Status 2026-12-11, baseline `main` `01035e8`. Severity: **Critical** blocks a trusted-autonomy claim;
**High** blocks 100/100; **Medium** weakens a criterion; **Low** is hygiene. Status values: open,
in progress (this effort), blocked (owner or external), accepted (documented residual).

## Critical

| Id | Gap | Evidence | Status | Needs |
|---|---|---|---|---|
| G1 | Same-OS-user ledger forgery: any process of the agent's user can append a correctly linked event; the chain has no secret | `test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain` passes, i.e. the forgery is accepted [Fact: code] | built on audit branch; blocked: boundary tests need a second OS user | Owner: create an agent OS user and run the service (sudo). Without it, HB3 stays failing. |
| G2 | HB3 fails: its second named test does not exist | readiness on `01035e8`: 1 missing [Fact: observed] | built; blocked on G1 (HB3 test exists, skips) | G1 |
| G3 | The readiness scorer awards level 5 for any non-empty `sustained` field | `scripts/readiness.py` `level()` [Fact: code] | done on audit branch | none |
| G4 | The headline score compensates: 77.1 with a failing hard blocker and a level-1 security criterion; no separate qualification status | `scripts/readiness.py` `score()` [Fact: code] | done on audit branch (v2 proposal) | Owner approves the versioned scoring change |
| G5 | Verify and floor results are produced by agent-authored commands running as the agent's user; after S5 the service must not run them with the owner's rights | `security-hardening/03` Option B [Fact: docs] | done on audit branch: programs run as the agent UID through the runner | — |

## High

| Id | Gap | Evidence | Status | Needs |
|---|---|---|---|---|
| G6 | D3: smoke evidence does not check that the environment runs the released commit or artifact; no environment class, health or staleness | `release.smoke` passes `NU_SDLC_COMMIT` in and never checks it [Fact: code] | done on audit branch (mechanism) | A real environment for a live demonstration |
| G7 | D4: commit statuses (StatusContext) count as CI evidence, though any token with write access can post them; no app, run or timestamp identity | `pr.ci_summary` reads `statusCheckRollup` items of both kinds [Fact: code] | done on audit branch | — |
| G8 | D4: branch protection or rulesets are never read | `pr.py` [Fact: code] | done on audit branch (fixtures only) | Private repo: a paid plan, or use the public repo |
| G9 | No real remote CI run: Actions on the private repo is billing-blocked | earlier sessions [Fact: observed] | blocked | Owner: run CI on `nu-sdlc-public` (free) or another route |
| G10 | Level-5 evidence does not exist for any criterion | readiness: 0 criteria at level 5 [Fact: observed] | blocked | Weeks of real, pre-registered operation; owner spend |
| G11 | Independence: the same AI agent wrote code, tests and adversarial tests, and set each criterion's `state` | git history; the matrix has no `reviewer` field [Fact: code] | open | Owner: independent reviewers (another model or vendor, a human, an external assessor) |
| G12 | Only Claude Code is integrated; Codex, Gemini and Hermes are unsupported | `runtime-compatibility.md` | open (plan exists) | Phases in `MULTI-AGENT-PLAN.md` |
| G13 | Windows is unsupported; Linux is unverified in this audit | `runtime-compatibility.md` | open | A Linux and a Windows test machine |
| G14 | Human first enrollment is open while no human is enrolled on a machine | `human.py` docstring; `09-REMAINING-RISKS` RR3 [Fact: code] | accepted with a process rule | S5 closes it (the store is not the agent's) |
| G15 | Agents can edit the CLI, the guard and the hooks (same user) | RR5 [Fact: docs] | built via S5; blocked on G1 | G1 |

## Medium

| Id | Gap | Evidence | Status |
|---|---|---|---|
| G16 | No mutation testing of critical validation paths (chain, floor, gate, human, guard) | no tool or script [Fact: code] | done 2026-12-16: `scripts/mutation.py` (stdlib, runs in a throwaway copy); survivors found were closed with tests (`_producible`, `_recorded`, `release_problems`, `human_record`, `_auth_events`, `_changes_remote`); every one of the 13 targets now has 0 survivors |
| G17 | No backup, restore or disaster-recovery procedure for the state folder and ledger; no retention policy | no code or docs found [Fact: code] | done 2026-12-16: `nu-sdlc backup create|verify` (manifest of sha256 + chain head; verify checks files, the chain, `--expect-head`, and the relation to the live ledger); restore is a human-only manual procedure, and the guard refuses an agent copying a backup's state back or `git checkout/restore` of `nu-sdlc/` from another revision. `docs/platform/BACKUP-AND-RECOVERY.md`, `test_backup.py`. Open: the manifest is unsigned (use `--expect-head`); a rewind needs the human store's checkpoint removed by hand |
| G18 | No alerting: the supervisor logs, but nothing notifies a human on a stop or failure | [Fact: code] | done 2026-12-16: opt-in `NU_SDLC_NOTIFY` (read from the human's environment only, run as argv with a timeout, never blocks the run) on awaiting_human, done, paused, failed, stopped and usage_limit; `test_supervisor_notify.py`. Open: no notice when the supervisor itself is killed by a signal |
| G19 | Several criteria rest on one adversarial test (A1, A2, V3, E5, C3; R5 and U4 have few) | readiness.json counts [Fact: code] | done 2026-12-16: matrix 1.7.0 names 2 to 4 more adversarial tests for A1, A2, A3, E5, C2, C3, V3, V4, S3, O1, O2, R2, R5, U4, U5, M2, M5, D2, S7 (`test_adversarial_gap_*.py`); they found G28 to G36 |
| G20 | Hard blockers HB4 to HB7 each rest on a single test | readiness.json [Fact: code] | done 2026-12-16: 3 to 5 tests each |
| G21 | Prompt injection: agents read repository content; only the guard and the CLI checks limit the effect | no specific control [Fact: code] | accepted residual; S5 narrows the impact |
| G22 | Live evals are stale or fake-runner only; O4 gate tested with fake runners | `08-LIVE-EVALUATION-REPORT.md`, O4 tests [Fact: docs] | blocked (owner spend) |
| G23 | Python 3.10 to 3.12 not run in this audit | [Fact: observed] | done 2026-12-16: full suite PASS on macOS py3.12 (3,263 passed) and py3.13 (3,283 passed, cross-UID on), Linux py3.10 in docker (3,239 passed), 0 failed (`scripts/platform-evidence.sh`) |
| G24 | Configured commands run with `shell=True`: correct for POSIX `sh`, untested on Windows `cmd` | [Fact: code] | open |

## Low

| Id | Gap | Status |
|---|---|---|
| G25 | The readiness headline prints one decimal, which overstates its precision | done: the v2 headline is a whole number |
| G26 | The handover document drifts from reality between sessions | process: regenerate on each merge |

## Found and fixed 2026-12-16 (adversarial gap tests, `nu_sdlc/tests/test_adversarial_gap_*.py`)

| Id | Severity | Gap | Fix |
|---|---|---|---|
| G27 | High | A detect record (no secret) appended by a script put any new config key on record (`sensitive_paths: []`) | `profile._producible`: only a key and value `detect` could write here count; any other detect record fails the gate |
| G28 | High | Blast-Radius widened, or first written, by editing the story file reached Done | `gate.radius_problem`: the file must hold the radius the CLI recorded (`new story` and `adopt`, also when empty: `gate.record_created`; `field`) |
| G29 | High | Tier raised by the floor, or set when the story was created, and lowered again after deleting or editing `tier-ledger.json` (outside the chain) | `tier._chained_tiers`: the chained creation and `tier=` events set the floor too |
| G30 | Medium | A pause lifted by a resume authorization copied from another project's ledger | `human.cited_problem`: the authorizer must be enrolled here |
| G31 | Medium | A plan task with `paths` as a bare string was read one character at a time, so a sensitive path did not raise the tier | `graph.validate`: a string is one path; anything else but a list is an error |
| G32 | Medium | A stored `codemap.json` stamped with HEAD could hide a forbidden import from the floor's architecture check | `codemap.boundary_problems` reads the tree (`build`), never the stored file |
| G33 | Medium | A check weakened under one of two criteria with the same text went to no human | `verify.criteria_map` keys each criterion by its text and occurrence, so two criteria with one text keep two entries and `_guard_changed_checks` sees either change (also when one is reworded) |
| G34 | Medium | A spliced `usd=nan` or negative usage line lifted a spent budget | `usage.parse`: non-finite or negative numbers count as nothing |
| G35 | Medium | A supervisor folder swapped for a symlink made an agent's log `source=provider` | `usage.record_run` refuses a symlinked ledger or supervisor folder |
| G36 | Medium | A FIFO named like a manifest hung detection and the gate; a symlinked manifest read a file outside the commit | `profile._read` reads regular files only |

A story created before its creation was recorded is judged by G28 and G29 only from its first recorded radius or raise.

| G37 | Medium | G30's enrollment check let a script lift a real pause by dropping its human from config.json | `loop.paused`: the enrollment check no longer voids a pause, only a resume (`test_review_regressions.py`) |
| G38 | Low | G31 fixed one check; the overlap check still read a bare-string `paths` one character at a time | `graph._task_paths` used by both checks |
| G39 | Low | Any agent could log a `tier=` note that tightens a story's tier floor for good (`tier._chained_tiers`) | `nu-sdlc log` refuses a note that reads as a tier record |
| G40 | Medium | IG5: interview and provider-usage evidence could be hand-logged under the same names | the CLI writes them under the reserved name; `log` refuses look-alikes and the `usage` stage (`test_reserved_evidence_names.py`) |

Open from the same tests: a forged authorization under an *enrolled* name still passes `cited_problem` (the gate holds
no secret; `human audit` sees it). With no human enrolled, the enrolment check does not apply.
