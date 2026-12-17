# Test results

Every row is a command that was actually executed in this audit. Rows are appended as phases complete.

## Environment

- macOS Darwin 27.0.0 arm64.
- Python 3.13.12 (a venv; the system python3 3.9.6 is unsupported).
- pytest from the venv.
- Each run uses an rsync snapshot of the tree under test. `CLAUDECODE`, `NU_SDLC_ASSETS` and
  `NU_SDLC_STATE` are unset.

Shard command (8 parallel processes over `nu_sdlc/tests/test_*.py`, round-robin by file):

    env -u CLAUDECODE -u NU_SDLC_ASSETS -u NU_SDLC_STATE "PATH=<venv>/bin:$PATH" \
      python -m pytest <files of shard i> -q -rfE -p no:cacheprovider

## Runs

| Date | Tree | What | Result |
|---|---|---|---|
| 2026-12-11 | `01035e8` (main) | full suite, 8 shards | 2,804 passed, 0 failed |
| 2026-12-11 | `01035e8` (main) | `scripts/readiness.py --json` | 77.1; matrix tests 192 passed, 0 failed, 1 missing (HB3) |
| 2026-12-11 | audit branch, first merge | full suite, 8 shards | 2,909 passed, 21 skipped, 4 failed: 2 readiness-model tests pinned to matrix v1.3.0; 2 completion tests whose `gh` stub did not answer the new `gh api` calls. All 4 fixed in the tests (see index.md), with no code change. |
| 2026-12-11 | audit branch, after fixes | full suite, 8 shards | **2,913 passed, 21 skipped, 0 failed** (skipped: 20 cross-UID boundary tests and the HB3 test; no second OS user) |
| 2026-12-11 | audit branch | `scripts/readiness.py --json --sensitivity` | v1 78.4 (matrix v1.4.0); matrix tests 213 passed, 0 failed, 9 missing (the cross-UID tests); v2 78, both scopes NOT QUALIFIED, runtime not assessed, 0 at level 5 |

| 2026-12-11 | audit branch | `python -m nu_sdlc scan` | PASS, 0 violations |
| 2026-12-11 | audit branch | `scripts/adversarial.sh` (same-UID live scenarios) | 15 passed, 0 failed |

| 2026-12-11 | fast-track pass (uncommitted, on `1658152`) | full suite, 8 shards | **3,028 passed, 23 skipped, 0 failed** (skipped: 20 cross-UID boundary tests, the HB3 test, and 2 live-capture CI tests waiting for the owner's capture) |
| 2026-12-11 | fast-track pass | `python -m nu_sdlc scan` | PASS, 0 violations |
| 2026-12-11 | fast-track pass | `scripts/adversarial.sh` | 15 passed, 0 failed |
| 2026-12-11 | fast-track pass | `scripts/readiness.py --json --sensitivity` | v1 78.4 (matrix v1.5.0); matrix tests 225 passed, 0 failed, 11 missing (cross-UID and live-capture); v2 78; core-sdlc and security-enforcement NOT QUALIFIED (governance not approved, thresholds proposed, HB3, S5 at 2, D4 at 2); runtime not assessed; 0 at level 5 |
| 2026-12-11 | fast-track pass | `service check --preflight` (run by the S5 hardening track) | 4 to fix: the agent user `nu-agent` does not exist |

| 2026-12-11 | pre-qualification pass (uncommitted) | full suite, 8 shards | **3,047 passed, 23 skipped, 0 failed** |
| 2026-12-11 | pre-qualification pass | scan; `scripts/adversarial.sh` | PASS, 0 violations; 15 passed, 0 failed |
| 2026-12-11 | pre-qualification pass | `scripts/readiness.py` | v1 78.4 (matrix v1.5.0); 225 passed, 11 missing; v2 78; NOT QUALIFIED (governance, thresholds, HB3, S5 and D4 at level 2) |
| 2026-12-11 | pre-qualification pass | `service check --preflight` through uv | 4 to fix: no `nu-agent` user, as expected |

| 2026-12-11 | Batch A (agent user `nu-agent`, uid 401) | `service check --preflight` | all ok |
| 2026-12-11 | Batch A | cross-UID boundary tests + HB3 test, run from `~/nu-sdlc` | first run: 21 errors, git "dubious ownership" (a real deployment defect, fixed); after the fix: **21 passed, 0 skipped** |
| 2026-12-11 | Batch A | `scripts/readiness.py` with `NU_SDLC_TEST_AGENT_USER` set | v1 **79.0**; matrix tests 234 passed, 0 failed, 2 missing (the live-capture CI tests); **all 8 hard blockers hold**; only D4 is below level 4 |
| 2026-12-11 | Batch A | full suite, 8 shards, agent user set | 3,047 passed, 2 skipped, 21 errors: every cross-UID test, because the agent could not enter the test snapshot's working folder (a harness defect) |
| 2026-12-11 | Batch A, after the harness fix | the cross-UID, ledger-chain and state-service files from that same snapshot folder | **97 passed**, 21 cross-UID included. Other shards are untouched by the fix (`crossuid.py` is used only by these tests). |

| 2026-12-11 | `main` `32aedf0` + follow-ups (uncommitted) | full suite, 8 shards, agent user set | **3,069 passed, 2 skipped (live-capture CI), 0 failed**: the 21 cross-UID tests ran and passed |

## Not executed

- Python 3.10 to 3.12.
- Linux and Windows.
- `scripts/validate.sh` (its serial suite runs duplicate the shards).
- Live evals (owner spend).
- Remote CI (billing-blocked).
