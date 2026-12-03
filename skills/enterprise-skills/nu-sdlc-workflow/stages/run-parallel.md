# Run in parallel — several stories at the same time

`/nu-sdlc run --parallel N` is the `run` loop with up to N stories in work at once. Each story
goes through the same stages, from the same stage files, with the same checks. What changes is
where the work happens and how it is merged.

**One state folder.** `<main>` is the main checkout: the repo with `nu-sdlc/` where this command was
started. You run your own `nu-sdlc` calls there. A coordinator runs every `nu-sdlc` call from
inside its worktree with the variable `NU_SDLC_STATE=<main>/nu-sdlc` in front of the command:
the stories, the ledger and the config are then those of `<main>`, and git acts on the worktree.
Never `--root <main>` from a coordinator: `branch start` would switch the main checkout. Delivery
state is never read or written from a worktree's own copy.

```
loop:
  nu-sdlc next --parallel N --claimant <name>
                                     # exit 0 → work; 3 → awaiting a human; 4 → all done; 5 → paused; 6 → all claimed
  if exit == 3: handle open pull requests as the `run` loop does (`nu-sdlc pr sync <US-id>`).
  if exit != 0: report the JSON it printed and STOP. Do not work around it.
  for each returned story: one worktree, one coordinator; start them all in one message
  wait for every coordinator; free each story (below)
  iterations += <stories returned>
  if iterations >= max_stories_per_run: report and STOP.
```

`<name>` is one name for this session that no other session uses; give the same name on every
call. The command returns up to N stories and claims each for `<name>`. No story in the set
depends on another in the set, and none has an unfinished dependency. A claimed story is not
handed out again until it is freed or its lease runs out. Fewer than N stories is not an error.

**One worktree per story.** For each returned story, from `<main>`:
`git worktree add --detach <path> <base branch>`, with `<path>` outside the main checkout and the
base branch from `nu-sdlc profile show`. A story that already has a `Branch` gets
`git worktree add <path> <its branch>`. The story's branch, `feature/{US-id}-{slug}`, is made by
Stage 10's `nu-sdlc branch start <US-id>`, run inside the worktree; never name or record the
branch by hand. The main checkout stays on the base branch for the whole run.

**One coordinator per story.** Give each coordinator the story id, its `resume_at`, its worktree
path and `<main>`. It works that one story from `resume_at` through Stage 12, reads each
`stages/NN-*.md` and follows it exactly, runs every command from inside its worktree with
`NU_SDLC_STATE=<main>/nu-sdlc` in front, and edits files only in its worktree. It never stages `nu-sdlc/` or `.claude/`,
never touches another story's worktree or branch, and stops at the first of: Stage 12 finished, a
stage logged `deferred`, or `nu-sdlc route` returned `exhausted`.

**Stage 12 by `integration`.**

- **`integration: pr`** — as in `stages/12-release.md`: each story ends at its own
  `nu-sdlc pr preview <US-id>` and is not transitioned. A human runs `nu-sdlc pr open <US-id>` for
  each and merges them.
- **`integration: local`** — the coordinator stops after the gate and the preview pass and does
  **not** transition the story. You then invoke `nu-integrator` for one story at a time; it holds
  the merge lock while it merges that story's branch into the base branch in `<main>`. Never start
  two merges in one message. After a clean merge: `nu-sdlc transition <US-id> Done` and
  `nu-sdlc log 12-release nu-release-agent <US-id> ok --note "shipped <tier>, merged"`. On a
  conflict the integrator ends the merge, leaves the base branch as it was, and you run
  `nu-sdlc route 12-release <US-id> --note "merge conflict: <files>"` and do what it says. The
  integrator never resolves a conflict itself. A hard-gate story with no sign-off is not merged:
  it is held as Stage 12 says.

**Free the story.** When a coordinator has returned and its merge, if any, is over, whatever the
result (Done, held for a pull request or a sign-off, deferred, Blocked, abandoned):
`nu-sdlc release-claim <US-id>`, then `git worktree remove <path>`. If git refuses because the
worktree holds uncommitted changes, leave it and report the path; never force it. Never delete a
branch.

**No agent pushes.** Not a coordinator, not `nu-integrator`, not you. Pushing a branch and opening
or merging a pull request are a human's acts (`nu-sdlc pr open`). `nu-sdlc pause` is human-only: a
human who runs it stops the next `nu-sdlc next --parallel` call; the stories in work finish their
current stage and are freed as above.
