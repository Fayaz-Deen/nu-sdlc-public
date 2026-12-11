# Current state

Baseline: branch `feature/phase1-oracle-and-enrollment`, commit `9ba34d7` (the audit's Phase 1, committed by the
owner on 2026-12-10), plus the uncommitted work listed in `FINAL-ENGINEERING-REPORT.md`. Every claim below was
checked in code, not in documentation.

## What nu-sdlc is

A Python 3.10+ standard-library CLI (`nu_sdlc/`, about 11 000 lines, 50+ test files) that owns delivery state for
**one product repository at a time** (`<repo>/nu-sdlc/`), plus 42 agent prompts, 43 skills and a stage registry
that tell a Claude Code session how to drive it. It does not run models. It decides what may happen next and refuses
what may not.

## Historical audit findings, re-checked

| Audit item | Status now | Evidence |
|---|---|---|
| X1/X2 checks written by the same pipeline (G1) | Fixed: a Verify line that passes on the start commit raises the tier to hard-gate; fewer assertions raise it too | `floor.passing_without_change`, `floor.weakened_tests`; `test_floor.py` |
| X7 first enrollment unguarded (G3) | Reduced: `next` hands out no work until a human enrolls. Still a speed bump, not a boundary | `cli.no_human_yet`; `test_loop.py` |
| G2 unkeyed chain | Open by design. Only `human audit` (keyed) catches a full rewrite | `memory.py` chain comment |
| G4 reviewer identity is a typed name | Open | `reviews.py` |
| G5 no server-side gate | Open (owner decision, plan limits) | — |
| G6 guard reads command text | Open by design | `_hooks/` |
| G7 forged Status shows in `status` | Detected by `gate`, as before | `status.record_problem` |
| S1 NU-AURA `bypassPermissions` | NU-AURA repo, not nu-sdlc. Out of this repo's scope | — |
| S2 no SAST/dependency evidence | Fixed: `commands.sast`, `commands.deps`, required from async-review in new repos | `floor.missing_security_checks` |
| R1–R4 NU-AURA lanes, leads, stores, dirty tree | NU-AURA repo. Not changed here | — |
| R5 watchdog only alerts | NU-AURA. nu-sdlc has leases that expire and `next` resumes stale runs | `claims.py`, `loop._stale` |
| R6 test isolation | Fixed in `9ba34d7` (conftest clears `NU_SDLC_ASSETS`) | `conftest.py` |
| R7 floor reason not on stdout | Fixed earlier: reasons are in the floor output | `floor.run` |
| R8 torn ledger line silent | Fixed: `gate` prints `[WARN] ledger line N is not an event` | `test_gate_names_a_torn_ledger_line` |
| No cost record (5.1), no budget (5.2) | Fixed: `usage record`, `usage show`, `budget.*` keys, `next` stops | `usage.py`, `test_usage.py` |
| Flaky tests (4.1) | Fixed: a failed test command runs once more; `flaky` raises the tier | `test_floor.py` |

## Found in this pass

- **Cross-project replay (new defect, fixed).** Two projects initialised alike had identical ledger starts, so an
  event copied byte-for-byte from one ledger into the other kept a valid hash chain. Each new project now starts
  its chain from its own `ledger_id`. `test_evidence_replayed_from_another_project_breaks_the_ledger` failed before
  the fix and passes after.
- **No NU-AURA assumptions in the core.** `grep -i aura nu_sdlc/ agents/ skills/` finds nothing.

## Ten questions from the mission

| | Finding |
|---|---|
| Exists and works | State, gate, floor, evidence, leases, route, reviews, human authorization, ledger chain, dashboard |
| Exists, incomplete | Stack detection (no Gradle/Maven lint, no .NET, no IaC); rollback is a record only; agent performance has no cost until runs record it |
| Duplicated | Two engines (nu-sdlc rules, NU-AURA runner), as the audit said; not merged here |
| Unsafe | Same-OS-user trust: any process of the user can rewrite state and the whole chain |
| Unreliable | Eval cases ran once each; no measured pass rates |
| Hard-coded to one project | None found in the core |
| Documented, not implemented | Option B trust boundary (separate OS user) |
| Implemented, not documented | Before this pass: retry categories had no doc page (`SELF-HEALING-AND-RECOVERY.md` now) |
| Unnecessary complexity | 42 agents with 14 never run live; not consolidated here (needs eval data first) |
| Missing at the start of this pass | Supervisor and provider-limit handling (`scripts/run.sh` from another session, merged as `1ab4a29`), lease fencing (added here); still missing: model routing, deploy/smoke execution, codebase index, cross-repo registry |
