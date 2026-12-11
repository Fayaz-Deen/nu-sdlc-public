# 07 — Test and CI report

Interpreters: CPython 3.10.20 and 3.13.12, each in a `uv` virtual environment with `pytest` and
`pip install -e .` of this checkout (the declared CI versions). The owner's `/usr/bin/python3` is
3.9.6, below the declared floor; it was not used for the results below.

## 1. Counts

| | Before (`525ecda`) | After (this branch) |
|---|---|---|
| Tests collected | 2323 | 2417 |
| New tests | — | 94: `test_forgery_boundary.py` (12), `test_adversarial_integrity.py` (+80: check swap 3, base-move 77 parametrized cases incl. fail-closed), `test_core.py` (+1), `test_ledger_chain.py` (+1, a known-limit test after the voucher revert in 12) |
| Skipped or quarantined | 0 | 0 |

## 1a. Final branch `fix/supervised-readiness` (F-6 to F-8, `doctor`)

| Run | Interpreter | Result | Exit | Time |
|---|---|---|---|---|
| `pytest nu_sdlc/tests --collect-only` | CPython 3.13.12 | 2440 tests | 0 | — |
| `pytest nu_sdlc/tests -q -rfE` | CPython 3.10.20 | 2440 passed | 0 | 1298 s |
| `scripts/validate.sh` (3.13 first on PATH), at `a1c2fd0`/`ef897b8`: suite without `CLAUDECODE` | CPython 3.13.12 | 2440 passed | — | 1462 s |
| same: suite with `CLAUDECODE=1` | CPython 3.13.12 | 2440 passed | — | 1174 s |
| same: scan, gate, prompt/CLI/hook consistency, stale text, registry, fresh install + hard-gate end to end | CPython 3.13.12 | 0 findings | 0 | 2653 s total |

An earlier `validate.sh` on the same code found one consistency finding (a README command wrapped over
two lines); fixed in `a1c2fd0`. New tests on this branch: 23 (2417 to 2440): F-6 policy matrix, F-8
release races, F-7 one-read scope, `doctor`. Skipped: 0. The live runs on GitHub CI happen after the
owner pushes (19).

## 2. Runs of PR #2 (before this branch; no other load on the machine)

Final branch state (after the audit fixes of 12):

| Run | Interpreter | Result | Exit | Time |
|---|---|---|---|---|
| `pytest nu_sdlc/tests -q -rfE` | CPython 3.10.20 | 2417 passed | 0 | 1044 s |
| `scripts/validate.sh`, suite without `CLAUDECODE` | CPython 3.13.12 | 2417 passed | — | 929 s |
| `scripts/validate.sh`, suite with `CLAUDECODE=1` | CPython 3.13.12 | 2417 passed | — | 1021 s |

Before the audit fixes (11 §6): 2363 passed on 3.13 (872 s) and on 3.10 (1000 s), and twice inside
`validate.sh` on 3.13. Skipped: 0.

Command for each: `env -u CLAUDECODE python -m pytest nu_sdlc/tests -q -rfE -p no:cacheprovider`;
the exit code is pytest's own, captured directly.

## 3. A failure the full run caught, and its fix

The first full run of the finished branch on 3.13 failed 15 tests: 14 in `test_evals.py` and one in
`test_prompt_contract.py`. Both causes were in this branch, and both are fixed:

- `test_ids_made_in_one_millisecond_keep_their_order` froze `time.time` at a 2027 instant; the
  process-wide `ids._last_ms` then stayed in 2027, so every later id made inside the pytest process
  sorted after ids made by CLI subprocesses at real time, and the eval setups that create stories both
  ways saw the wrong story first. `test_evals.py` alone passed (125/125); it failed only after
  `test_core.py`. Fix: the test also sets `ids._last_ms` through `monkeypatch`, which restores it.
  Verified with `test_core.py test_evals.py test_prompt_contract.py` in that order: 517 passed.
- AGENTS.md rule 9's sentence is held verbatim across prompts (one wording per fact); the edit had
  appended a clause to it. Fix: the new rule is a separate sentence.

## 4. The 3.13 failure the mission named

`test_measured_paths.py::test_probe_c1_an_undeclared_change_is_seen_by_scheduling`: root cause in
`ids.new_id` (05, C1). Alone, 40 runs: 39 passed before, 40 after. The file, 20 runs on 3.13: 20 of 20.
In normal suite order it passes in every final run above.

## 5. Static and integration checks

`scripts/validate.sh` with 3.13 first on PATH: scan PASS, gate PASS, prompt/CLI/hook consistency,
no stale text, registry consistent, fresh install and hard-gate end to end ok: **0 findings, exit 0**
(1962 s). Scan and gate on the checkout: PASS. Eval dry-runs (zero cost): smoke 5/5, full 38/38
setups. The test that failed on 3.13, alone: 40 of 40.

## 6. CI

`.github/workflows/ci.yml` is unchanged: 3.10 and 3.13; install, pytest, `nu-sdlc scan`, `nu-sdlc
gate`, `scripts/validate.sh`; each step's exit code fails the job. CI on `525ecda` passed (run
48347425479). This branch is not pushed: CI has not run on it.

## 7. What these runs prove and do not

They prove the CLI, the guard and the hooks behave as the tests say on 3.10 and 3.13, including the
attacks in 06. They do not prove that the agents follow the workflow (only live evals do; 08), nor
that delivery state is trustworthy against a same-user script (10).
