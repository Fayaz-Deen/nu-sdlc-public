# Final verification

Date: 2026-12-07. Final code commit `bb4e811`. Every result below was observed in a run on this
machine (macOS, Python 3.9, Claude Code 2.1.332 for the live runs). CI (Python 3.10 and 3.13) has
not run on these commits: nothing is pushed.

## Fresh clone of `bb4e811`

`git clone` of the local repository into an empty folder, `NU_SDLC_ASSETS` and `NU_SDLC_STATE`
unset, each check with its own temp folder:

| Check | Result |
|---|---|
| `python3 -m pytest -q nu_sdlc/tests` | 2087 passed, 0 failed (611.9 s) |
| `python3 -m nu_sdlc scan` | PASS (0 violations) |
| `python3 -m nu_sdlc gate` | PASS (0 violations) |
| `python3 evals/run.py --dry-run --tier full` | 33 of 33 setups pass, no Claude Code run started |
| `python3 evals/run.py --dry-run --tier smoke` | 5 of 5 setups pass |
| `scripts/validate.sh` | `0 finding(s)`: tests in both environments 2087 passed, scan and gate, prompt and CLI agreement, stale text, registry consistency, a fresh install with a hard-gate story end to end |

The clone has 2087 tests where this checkout has 2090: the checkout also loads three untracked
eval cases of another session, one of which fails its setup (section below).

## Fresh product repository

A new git repository, `nu-sdlc init --product t` with the clone's CLI:

- `.claude/settings.json`: no `enabledPlugins` entry and no marketplace (the progress plugin is
  not enabled by default); the hooks `PreToolUse`, `PostToolUse`, `SessionStart`, `SessionEnd`,
  `UserPromptSubmit` are installed.
- `nu-sdlc/config.json`: `human_auth_required: true`, `security_review_required: true`,
  `security_review_kind: "review"`.
- 42 agents installed; `nu-sdlc status` prints `state: NO_WORK`.

## This checkout at `bb4e811`

`pytest` 2089 passed, 1 failed; scan PASS; gate PASS; `validate.sh` test step 2089 passed and 1
failed in each environment (reported as 2 findings), every other step clean; dry-runs full 35 of
36, smoke 5 of 5; 41 cases load. The one failure everywhere is the setup of
`evals/cases/stage12-integrator-merges.json`, an untracked case of another session that still
records a review with the old command (`--author ... --verdict pass`). It is not part of this work
and not committed.

## Live evaluations

Round 2 at `b1a705c`: 38 cases, 35 passed, 3 failed, 46.00 USD. Reruns of the 3 failed cases at
`bb4e811`, after their fixes: all 3 passed, 3.94 USD. Round 2 total 49.94 USD of the approved caps
of 188 USD. Details and folders: `EVALUATION-RESULTS.md`.

## Git

`main` at `bb4e811` plus the commit that adds this file and `FINAL-REPORT.md`; ahead of
`origin/main`, not pushed. Uncommitted and not part of this work: `.claude/settings.json`,
`docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`,
`skills/enterprise-skills/nu-sdlc-workflow/stages/07-design.md`,
`skills/enterprise-skills/nu-skill-visual-design/SKILL.md`, three untracked eval cases and a root
`stage-registry.json`.
