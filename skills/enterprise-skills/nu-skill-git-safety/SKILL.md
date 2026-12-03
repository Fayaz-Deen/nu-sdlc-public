---
name: nu-skill-git-safety
description: The git rules every agent that changes files in a target repo follows: which branch, how to commit, and the commands that are never run.
---

# nu-skill-git-safety

## Applies to
Auto-loads for `nu-frontend-engineer`, `nu-backend-engineer`, `nu-fullstack-engineer`, `nu-database-engineer`, `nu-mobile-engineer`, `nu-devops-engineer`, `nu-cloud-engineer`, `nu-data-engineer`, `nu-qa-automation-engineer`, `nu-technical-writer`, `nu-release-manager` and `nu-integrator`. Use it before any git command in a target repo.

## Method
1. Work only in the target repo named by the invocation, under `$NU_SDLC_WORKSPACE_ROOT/<repo-name>/`.
2. Check the branch with `git branch --show-current`.
   - The story's branch is the `Branch` field of the story. `python3 -m nu_sdlc branch start <ticket-id>` creates it at the start of Stage 10. Its name follows `branch_pattern` in the repo profile (default `feature/{id}-{slug}`).
   - If the story is in flight and its branch exists, keep that branch. Do not create a second one.
   - If you are on another branch, switch with `git switch <branch>`. If the story has no branch, run `python3 -m nu_sdlc branch start <ticket-id>`. Never create a branch with `git switch -c`.
3. Stage only the files the story needs: `git add <path>`, never `git add -A` without checking `git status` first. Never stage `nu-sdlc/` or `.claude/`: the pipeline's state is not part of the story's change, and `nu-sdlc branch start` refuses a switch that would change it.
4. Run `python3 -m nu_sdlc gate` before each commit. Commit only if it passes.
5. Make one commit for each test that goes from failing to passing, with the test and the code together. Use Conventional Commit messages: `type(scope): description`, where type is feat, fix, docs, style, refactor, test or chore.
6. Commit everything before you return. `nu-sdlc verify floor` refuses a working tree with uncommitted changes.
7. Do not push. Only a human pushes the story's branch, with `nu-sdlc pr open`.

## Checklist
- [ ] On the story's branch, in the target repo.
- [ ] Nothing staged that the story does not need, and nothing under `nu-sdlc/` or `.claude/`.
- [ ] No secret staged.
- [ ] `nu-sdlc gate` passed before the commit.
- [ ] One commit for each test that went from failing to passing, test and code together.
- [ ] Each commit message follows Conventional Commits.
- [ ] Nothing left uncommitted.

## Output
In the reply:

```
branch: <the story's branch>
commits: <short id> <message>, <short id> <message>
pushed: no
```

## Do not
- Never work in the `nu-sdlc` repo or on another engagement's branch.
- Never force-push (`--force`, `--force-with-lease`).
- Never hard-reset (`git reset --hard`) or discard the working tree (`git checkout -- .`, `git restore .`, `git clean -fd`).
- Never delete a branch.
- Never rewrite pushed history (rebase, amend or squash of pushed commits).
- Never push, and never open a pull request. A human does both with `nu-sdlc pr open`.
