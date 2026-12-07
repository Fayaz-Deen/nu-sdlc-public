# Implementation tracker of the completion mission

Read this first when the work is resumed. Status words: `todo`, `in progress`, `done` (code and
tests committed locally), `verified` (checks rerun by the orchestrating session at that commit),
`live-verified` (an eval with real agents passed at that commit). "done" never means
live-verified. Nothing here is pushed.

Last update: 2026-12-04. Branch `main`. Mission baseline `784662d`.

| Step | What | Status | Commit | Evidence |
|---|---|---|---|---|
| 0 | Baseline, CI at `784662d` | verified | `784662d` | `BASELINE.md`; CI success on both remotes (runs 47276636520, 47276647973) |
| 1 | The 13 new eval cases at `784662d` | done | n/a | `EVALUATION-RESULTS.md` round 1: 11 pass, 2 fail, 27.09 USD |
| 2 | Two read-only audits | done | n/a | `SECURITY-AUDIT.md`, `FINDINGS.md` |
| C1 | Progress plugin opt-in and pinned (weakness 5) | verified | `c382b74` | `test_install.py`; 1162 tests, scan, gate, validate, dry-runs |
| C2 | Forged-story hole; human authorization by passphrase (weakness 1) | verified | `702fe26` | `test_human_auth.py`, `test_new_artifact_fields.py`, `test_guard_probes.py`; an independent review found 8 points, all fixed; 1303 tests, scan, gate, validate, dry-runs |
| C3 | Release re-check isolation (weakness 3), measured paths (weakness 4), merge evidence, completion states, no lost update, Stage 11 limit of 3, README diagrams | verified | `807d44f` | `test_release_isolation.py`, `test_measured_paths.py`, `test_completion.py`, `test_story_writes.py`, `test_guard_probes.py`; three independent reviews with probes (13, 11 and 9 findings; every must-fix closed, the rest are stated limits, `DECISIONS.md` D-12); 1500 tests, scan, gate, validate, dry-runs |
| C4 | Reviews, security reviews, fit check validated (weakness 2); QA findings as tracked rows (D-13) | verified | `fb8b909` | `test_reviews.py`, `test_security_reviews.py`, `test_quick_lane_diff.py`, `test_guard_probes.py`, `test_prompt_contract.py`; three independent reviews with probes and end-to-end prompt walks (every must-fix closed; `DECISIONS.md` D-14); 1694 tests pass, scan, gate; the one failing test, the full dry-run's 31 of 32 and validate's 2 findings are all the setup of another session's untracked case `stage12-integrator-merges` |
| C5 | Prompt and agent alignment; adversarial tests and eval cases | verified | `08129c7` | `test_prompt_contract.py` (every command and flag the prompts name, one wording per fact), `test_hooks_block.py`, `test_install.py`, `test_evals.py` (simulated right and wrong runs of the four new cases); one independent review with probes, every must-fix closed |
| E | All eval cases at the final commit (13 new, 21 older, 4 adversarial; budget approved, D-15) | live-verified | `b1a705c`, reruns at `bb4e811` | `EVALUATION-RESULTS.md` round 2: 35 of 38 passed at `b1a705c`; the 3 failures fixed in `bb4e811` and passed there; 49.94 USD |
| V | Fresh-clone check, final verification, final report | verified | `bb4e811` | `FINAL-VERIFICATION.md` (fresh clone: 2087 tests, scan, gate, validate 0 findings, dry-runs 33 of 33 and 5 of 5; fresh product install), `FINAL-REPORT.md` |

## How to resume

- Worker briefs are in the session's scratch folder (not in the repository) and are restated in
  `DECISIONS.md` and `FINDINGS.md`; those two files are enough to rebuild a brief.
- One writer at a time in this checkout. No code, agent or skill edit while an eval runs: an eval
  reads them from this checkout.
- Eval results are kept under `evals/.results/` (local). A result counts only for the commit in
  its `summary.json`. Do not rerun a case that has a result at the commit under test.
- Left alone on purpose: see `BASELINE.md`, "Working tree, not part of this mission".

## Open points for the owner (none blocks the work)

- Branch protection on the git host is the only real stop for a push or merge made with the
  owner's own token; the tool cannot provide it.
- After C2 a human enrolls once per repository (`nu-sdlc human enroll`) before any human-only
  action.
