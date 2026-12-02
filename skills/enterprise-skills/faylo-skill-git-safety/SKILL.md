---
name: faylo-skill-git-safety
description: The git rules every agent that changes files in a target repo follows: which branch, how to commit, and the commands that are never run.
---

# faylo-skill-git-safety

## Applies to
Auto-loads for `faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-fullstack-engineer`, `faylo-database-engineer`, `faylo-mobile-engineer`, `faylo-devops-engineer`, `faylo-cloud-engineer`, `faylo-data-engineer`, `faylo-qa-automation-engineer`, `faylo-technical-writer` and `faylo-release-manager`. Use it before any git command in a target repo.

## Method
1. Work only in the target repo named by the invocation, under `$FAYLO_WORKSPACE_ROOT/<repo-name>/`.
2. Check the branch with `git branch --show-current`.
   - The story's branch is `feature/{ticket-id}-{slug}`.
   - If the story is in flight and its branch exists, keep that branch. Do not create a second one.
   - If no branch exists, create it from the default branch: `git fetch origin`, then `git switch -c feature/{ticket-id}-{slug} origin/<default-branch>`.
3. Stage only the files the story needs: `git add <path>`, never `git add -A` without checking `git status` first.
4. Run `python3 -m faylo gate` before each commit. Commit only if it passes.
5. Make small commits with Conventional Commit messages: `type(scope): description`, where type is feat, fix, docs, style, refactor, test or chore.
6. Push only when the stage prompt says so.

## Checklist
- [ ] On the story's branch, in the target repo.
- [ ] Nothing staged that the story does not need.
- [ ] No secret staged.
- [ ] `faylo gate` passed before the commit.
- [ ] Each commit message follows Conventional Commits.

## Output
In the reply:

```
branch: feature/<ticket-id>-<slug>
commits: <short id> <message>, <short id> <message>
pushed: yes | no
```

## Do not
- Never work in the `faylo-sdlc` repo or on another engagement's branch.
- Never force-push (`--force`, `--force-with-lease`).
- Never hard-reset (`git reset --hard`) or discard the working tree (`git checkout -- .`, `git restore .`, `git clean -fd`).
- Never delete a branch.
- Never rewrite pushed history (rebase, amend or squash of pushed commits).
- Never push unless the stage prompt says so.
