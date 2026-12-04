# Baseline of the completion mission (2026-12-04)

State of the repository when the completion mission started. Every line is marked with how it is
known: **run** (a command was executed in this session), **read** (source or a tool result was
inspected), **reported** (taken from an earlier report and not checked again here).

| Item | Value | How known |
|---|---|---|
| Branch | `main` | run: `git rev-parse --abbrev-ref HEAD` |
| Commit | `784662d` | run: `git log --oneline -1` |
| Remotes | `origin` (private repo) and `public` (public mirror), both at `784662d` | read: the owner's push output in the terminal, `5f890fb..784662d` on both |
| CI | One workflow, `ci` (`.github/workflows/ci.yml`): Python 3.10 and 3.13; pytest, `nu-sdlc scan`, `nu-sdlc gate`, `scripts/validate.sh` | read |
| CI result at `784662d` | In progress on both remotes when this file was written; the final result is in `FINAL-VERIFICATION.md` | run: `gh run list` |
| Unit tests | 1156 passed in the working tree; 1153 passed in a fresh clone of `c2d73fb` | run, in the previous phase of this session |
| Scan, gate, convergence script | PASS, PASS, 0 findings | run, same |
| Eval cases | 34 committed (21 older, 13 new); 3 more untracked files of another session load in the working tree | run: `evals/run.py --list` |
| Live-agent evals at `784662d` | The 13 new cases were started with the owner's approval; results in `EVALUATION-RESULTS.md`. The 21 older cases have no run at this commit | run |

## Working tree, not part of this mission

Left exactly as found and never staged here:

- `.claude/settings.json`: changed by the owner's `nu-sdlc install`; the guard refuses an agent
  staging it.
- `docs/superpowers/specs/2026-12-02-nu-autonomy-design.md`,
  `skills/enterprise-skills/nu-sdlc-workflow/stages/07-design.md`,
  `skills/enterprise-skills/nu-skill-visual-design/SKILL.md`: uncommitted edits of other sessions.
- Untracked: `evals/cases/stage10-content-draft.json`,
  `evals/cases/stage11-environment-running-build.json`,
  `evals/cases/stage12-integrator-merges.json`, and `stage-registry.json` at the repository root.

## Rules this mission keeps

No second orchestrator, state store, agent, workflow engine or policy system. The CLI stays the
only writer of state. No push, no pull request, no merge to a protected branch, no force, no
history rewrite, no destructive git command. Local commits on `main` only (the owner's standing
choice: no branch is created or switched). A live eval run costs money; what was run and what it
cost is recorded in `EVALUATION-RESULTS.md`.

## One practical constraint found at the start

An eval run reads the CLI, the agents and the skills from this checkout while it runs. So code,
agent and skill files are not edited while an eval is in progress, and a result is evidence only
for the commit that the run's `summary.json` records.

## The five known weaknesses at the start

1. A human is told from an agent by an environment variable.
2. A security review and a fit check are records that a step was logged.
3. A failed release re-check blocks unrelated commits.
4. A story's paths are declared by the architect, not measured.
5. The third-party progress plugin is on by default and not pinned.

Their analysis is in `SECURITY-AUDIT.md` and `FINDINGS.md`; decisions in `DECISIONS.md`.
