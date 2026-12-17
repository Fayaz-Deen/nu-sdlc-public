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
  nu-sdlc plan                       # what can run now, what waits and why, `parallel_groups`
  nu-sdlc next --parallel N --claimant <name>
                                     # exit 0 → work; 3 → awaiting a human or `session-limit`;
                                     # 4 → all done; 5 → paused; 6 → all claimed; 1 → no state folder (an error)
  if exit == 3: handle open pull requests as the `run` loop does (`nu-sdlc pr sync <US-id>`).
  if exit != 0: report the JSON it printed and STOP. Do not work around it.
  for each returned story: one worktree, one coordinator; start together, in one message, only the
    stories that `plan` puts in one `parallel_groups` entry; start the others after them
  wait for every coordinator; free each story (below)
```

Run `nu-sdlc plan` at the start of the run and after any stop, to see what waits and why. The CLI
puts stories in one `parallel_groups` entry only when no `Depends-On` links them and their
`Blast-Radius` lists do not overlap; a story without `Blast-Radius` runs alone, and
`nu-sdlc next --parallel` itself hands out only one group per call. The CLI also counts
the stories it hands out in the session and stops with `session-limit` (exit 3) at
`max_stories_per_run`; you do not count them. An exit 3 entry may name an `epic`: an open decision
on the epic holds every story of that epic. A returned story with `"stale": true` was left at
`started` by a run that died: resume inside its `resume_at` stage, do not start it again.

`<name>` is one name for this run that stays the same across sessions, for example
`run-<EP-id>`, and that no other run uses; give the same name on every call. A coordinator adds
`--claimant <name>` to every `nu-sdlc log` about its story: each such log renews the lease, and a log
whose lease expired or was taken over is refused. On that refusal the coordinator stops work on
the story and reports; another worker holds it now. A restart with the
same name gets its own claimed stories back and is not locked out by them. The command returns up
to N stories and claims each for `<name>`. No story in the set depends on another in the set, and
none has an unfinished dependency. A claimed story is not handed out again until it is freed or
its lease runs out, and a story whose paths overlap a story another run holds, or whose paths are
unknown, waits until that story is freed (exit 6 names it under `waiting`). Fewer than N stories is
not an error.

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

At Stage 10 `nu-developer` (not the specialists) may hand sub-tasks to the optional savvy-flow
workers exactly as `stages/10-implementation.md` says (implementation only, plugin installed with
`nu-sdlc install --flow`): the worker works in the same worktree and never runs a `nu-sdlc` command
that writes state, `nu-developer` reviews the diff, the commit stays with the Stage 10 seats, and no
one may delegate a review verdict to a savvy worker. Without the plugin, skip this silently.

**Stage 12 by `integration`.**

- **`integration: pr`** — as in `stages/12-release.md`: each story ends at its own
  `nu-sdlc pr preview <US-id>` and is not transitioned. A human runs `nu-sdlc pr open <US-id>` for
  each and merges them.
- **`integration: local`** — the coordinator stops after the gate and the preview pass and does
  **not** transition the story. An agent merges into the base branch only as the integrator does.
  `nu-integrator` checks with `nu-sdlc gate --release --story <US-id> --check`, merges, then runs
  `nu-sdlc verify base`. You then invoke `nu-integrator` for one story at a time; it never
  runs the release gate from `<main>` (the coordinator ran it in the story's worktree): it checks,
  read-only, with `nu-sdlc gate --release --story <US-id> --check` that the gate passed for the
  story's current branch tip, then holds
  the merge lock while it merges that story's branch into the base branch in `<main>`, then runs
  the repo's test command (`commands.test` in `nu-sdlc/config.json`) on the base branch with
  `nu-sdlc verify base`, which logs the result with the commit. Never
  start two merges in one message. After a clean merge and a passing test command:
  `nu-sdlc transition <US-id> Done` and
  `nu-sdlc log 12-release nu-release-agent <US-id> ok --note "shipped <tier>, merged"`. On a
  conflict the integrator ends the merge, leaves the base branch as it was and reports the files;
  you run `nu-sdlc route 10-implementation <US-id> --note "merge conflict: <files>"` (the CLI moves
  the story to In Progress and clears its shell `Verified:` lines, so Stage 11 runs `verify run`
  again), and the developer rebases the story's branch on the base branch; Stages 11 and 12 then run again. The
  integrator never resolves a conflict itself. When the test command fails after a merge, the
  integrator reports it; you defer a decision on the story
  (`nu-sdlc decision defer <US-id> "Tests fail on the base branch after the merge: <output>" --option ...`)
  and start no further merge. No agent reverts a merge. A hard-gate story with no sign-off is not
  merged: it is held as Stage 12 says.

**Free the story.** When a coordinator has returned and its merge, if any, is over, whatever the
result (Done, held for a pull request or a sign-off, deferred, Blocked, abandoned):
`nu-sdlc release-claim <US-id> --claimant <name>`, then `git worktree remove <path>`. If git refuses because the
worktree holds uncommitted changes, leave it and report the path; never force it. Never delete a
branch.

**No agent pushes.** Not a coordinator, not `nu-integrator`, not you. Pushing a branch and opening
or merging a pull request are a human's acts (`nu-sdlc pr open`). `nu-sdlc pause` is human-only: a
human who runs it stops the next `nu-sdlc next --parallel` call; the stories in work finish their
current stage and are freed as above.
