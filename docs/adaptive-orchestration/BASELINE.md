# Baseline (2026-12-03)

State of the repository before the adaptive-orchestration work started.

| Item | Value |
|---|---|
| Branch | `main` |
| Commit | `5f890fb` (equal to `origin/main` and `public/main`, CI green on both) |
| Unit tests | `python3 -m pytest -q nu_sdlc/tests`: 792 passed |
| Scan | `python3 -m nu_sdlc scan`: PASS, 0 violations |
| Gate | `python3 -m nu_sdlc gate`: PASS, 0 violations |
| End to end | `scripts/validate.sh`: 0 findings |
| CLI | 26 modules, 4107 lines, standard library only, 29 commands |
| Agents | 42 files under `agents/` |
| Knowledge modules | 40 under `skills/enterprise-skills/nu-skill-*` |
| Eval cases | 24 under `evals/cases/` (3 of them untracked, see below) |

## Changes that were already in the working tree and are not part of this work

They belong to other sessions. They are left as they are and are never committed here.

- `docs/superpowers/specs/2026-12-02-nu-autonomy-design.md` (modified)
- `skills/enterprise-skills/nu-sdlc-workflow/stages/07-design.md` (modified)
- `skills/enterprise-skills/nu-skill-visual-design/SKILL.md` (modified)
- `evals/cases/stage10-content-draft.json`, `stage11-environment-running-build.json`, `stage12-integrator-merges.json` (untracked)
- `stage-registry.json` at the repository root (untracked; an older copy of the registry that no code reads)

## Live-agent evidence at the baseline

Recorded eval runs are in `agents/_docs/first-run.md`, in commit messages and in `evals/.results/`
(local, not committed). Every recorded run is older than commit `3f9f1e7`. No case has been run at
`5f890fb`. Of the 24 cases, 14 have a recorded pass at an older commit, 3 passed before their case
file changed, and 7 have never been run.
