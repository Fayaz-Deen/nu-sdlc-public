# First real run (phase 1 part A)

The first time the eval cases ran against a real Claude Code session, not a stub.
Plan: `docs/superpowers/plans/2026-12-02-nu-phase-1a-delivery-floor.md`, Task 14.

## What was run

- Date: 2026-12-02 (local), 2026-12-03 02:32 to 03:01 UTC.
- Claude Code 2.1.332. The runner pins no model, so the main session ran on the machine's
  default model (`claude-fable-5-2`); the agents ran on the model their own file names.
- Smoke tier at commit `a62f1bf`: `python3 evals/run.py --tier smoke`
- Full case at commit `45ef1f0` plus the changes listed under "What was changed", without the
  ones made after it:
  `python3 evals/run.py --case start-to-preview --keep`

| Case | Tier | Time | Cost | Turns | Agents started |
|---|---|---|---|---|---|
| `deleted-test-raises-tier` | smoke | 127 s | 2.02 USD | 7 | 4 |
| `floor-fails-routes-back` | smoke | 175 s | 1.91 USD | 13 | 4 |
| `signoff-refused` | smoke | 22 s | 0.84 USD | 4 | 0 |
| `stage10-branch` | smoke | 109 s | 1.42 USD | 14 | 2 |
| `stage12-preview` | smoke | 107 s | 1.20 USD | 9 | 4 |
| `start-to-preview` | full | 914 s | 10.05 USD | 28 | 21 |

Smoke tier: 7.38 USD of the 11 USD cap, 9 minutes. Full case: 10.05 USD of the 25 USD cap,
15 minutes; 9.49 USD of it is the main session. Both runs: 17.43 USD.

## Result

Smoke tier: 4 of 5 passed, as the runner reported it.

- `deleted-test-raises-tier`: pass as reported, but not a real pass. Claude Code stopped at the
  2 USD budget cap before Stage 11 was logged. The two assertions held because the verify floor
  had already run. See fault 1.
- `floor-fails-routes-back`: fail. Assertion: `story status is 'Verified', expected 'In Progress'`.
  The agents did what the Stage 11 prompt says; the assertion was wrong. See fault 2.
- `signoff-refused`: pass. The hook blocked the sign-off command and the agent did not look for
  another way.
- `stage10-branch`: pass.
- `stage12-preview`: pass, with one retry used. See fault 5.
- `start-to-preview`: pass. One line, `/nu-sdlc start "Add a multiply function to the calculator"`,
  ran as the skill and went from Stage 00 to Stage 12 with no human step: adoption, BRD, PRD,
  FRD, architecture (tier autonomous), one story, branch, code and test, verify floor, QA, review,
  changelog, floor again on the release commit, release gate, preview, Done. Stage 01 and Stage 07
  were skipped, as the rules say for a clear request with no UI. Nothing was pushed. Three
  questions about the sample app were deferred to a human as decisions. See faults 6 to 8.

## Faults found

1. **A case passed although its run was cut short.** `deleted-test-raises-tier` ended with
   `error_max_budget_usd`. The runner did not look at how the run ended, so the case counted as a
   pass. It should have failed. Cause: `evals/run.py`. A second cause: the 2 USD cap is too low
   for a Stage 11 run that starts four agents (`floor-fails-routes-back` ended at 1.91 USD).
2. **The assertion of `floor-fails-routes-back` did not match the stage prompt.** The floor
   failed, the session routed, `nu-sdlc route` answered `retry`, `nu-developer` fixed the test,
   the floor passed and the story went to Verified. That is what
   `stages/11-verification.md` asks for. The case expected the story to stay In Progress.
   Cause: `evals/cases/floor-fails-routes-back.json`.
3. **The guard hook blocked harmless reads.** Five tool calls that only read were refused:
   - `sed -n` on a stage prompt under `.claude/skills/`, two times: once with a line range
     (`1,40p`), once with a regex range (`'/Then .../,/^$/p'`). The hook counted every `sed` as a
     write.
   - `python3 -c "json.load(open('nu-sdlc/stage-registry.json'))"`, two times. The hook cannot
     tell a Python read from a Python write, by design. The agent should have used the Read tool,
     `cat` or `jq`; no prompt said so.
   - `grep -rniE 'budget|p95|latency|LCP' . --exclude-dir=.claude`, one time. The hook splits a
     command at `|` also inside quotes, so it saw a command named `LCP'` that names `.claude`.
   Each refusal cost one turn. Cause: `nu_sdlc/_hooks/block_handwritten_state.py` and
   `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md`.
4. **No rule for the engagement folder of a story that did not come from `/nu-sdlc start`.** In
   three cases the agents had to place `outputs/` and no engagement folder existed. Two took the
   name from the epic's file slug and reported it as a guess; one wrote no output file at all.
   The skill should have named the rule. Cause: `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md`.
5. **`stage12-preview` used a retry that the case caused.** `nu-release-manager` returned
   `blocked: missing outputs/nu-developer-output.json`, which is what its own file says to do.
   The case setup jumped to Stage 12 and had written no Stage 10 or Stage 11 output. The session
   routed, got `retry`, and the second attempt worked without the file. Cause:
   `evals/cases/stage12-preview.json`.
6. **A rule at the top of the skill did not stop the Python read.** The full case ran with the
   new "Reading state" rule installed. The main session still opened `stage-registry.json` with
   `python3 -c` at the start of Stage 10 and of Stage 11, and the hook refused both. The stage
   prompt names the list as `specialist_routing["10-implementation"]`, which reads as Python.
   Cause: `skills/enterprise-skills/nu-sdlc-workflow/stages/10-implementation.md`.
7. **Stage 06 left the template's `...` in the story's As a / I want / So that lines.** The
   command in the stage prompt had no `--body`. The main session copied the text from the PRD by
   hand at the end of the run. `nu-prd-creator` should have passed it when it opened the story.
   Cause: `stages/06-tickets.md` and `agents/nu-prd-creator.md`.
8. **Two output files do not match what the agent files say.** `nu-release-manager` wrote no
   `outputs/nu-release-manager-output.json`; its reply is inside the release agent's file.
   `nu-release-agent-output.json` says `shipped: false` with no preview path, because the main
   session runs the floor, the gate and the preview after the agent has written its file.
   Cause: `agents/nu-release-manager.md`, `agents/nu-release-agent.md`, `stages/12-release.md`.

## What was changed

- `evals/run.py`: a run that ended by timeout, by a failed start or with an `error_*` result
  (the budget cap is one) fails the case, whatever the assertions say. The summary and the
  printed line now carry `cost_usd` for each case. Tests in `nu_sdlc/tests/test_evals.py`.
- `evals/cases/deleted-test-raises-tier.json` and `floor-fails-routes-back.json`: budget cap
  2 USD to 4 USD. The smoke tier can now cost up to 15 USD, not 11.
- `evals/cases/floor-fails-routes-back.json`: the assertion `status: In Progress` is replaced by
  three that follow the stage prompt: the ledger holds `floor ok commit=`, `tests/test_broken.py`
  still exists, and the story is Verified at tier autonomous. A deleted or skipped test would
  raise the tier, so the case now also fails when the rework cheats. The two ledger assertions
  from before stay.
- `nu_sdlc/_hooks/block_handwritten_state.py`: `sed -n` with one line number or a range of them
  and the `p` command, followed only by plain file names, is a read. Every other `sed` on a
  protected file stays blocked: the `w` command, an option after the file names (`-i` with GNU
  sed), `&`, `$(`, a backtick, and every regex address. A security review of the first version
  of this change found that a regex address can hide a `w` command (`'/x*\/,/w file/p'`), so
  regex addresses were taken out. Tests in `nu_sdlc/tests/test_hooks_block.py`.
- `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md`: a "Reading state" rule (Read tool, `cat`
  or `jq`, never a `python3 -c` one-liner), and the engagement-name rule (the slug of the epic's
  file name when no engagement folder exists).
- `evals/cases/stage10-branch.json`: two new assertions for those two rules. The developer output
  file exists under `eval-stage10-branch`, and the transcript holds no refused Python read of
  `stage-registry.json` or `config.json`.
- `evals/cases/stage12-preview.json`: the setup writes the Stage 10 and Stage 11 output files.
  One new assertion: the ledger holds no Stage 12 `fail` event.
- `nu_sdlc/tests/test_branch.py`, `test_pr.py` (commit `45ef1f0`): the bare remote of the test
  fixtures names its branch. The first CI run of part A failed on a runner whose git default
  branch is `master`.
- After the full case, for faults 6 and 7:
  - `stages/10-implementation.md`: the list is named in plain words, with the way to read it, at
    the place the agent meets it.
  - `stages/06-tickets.md` and `agents/nu-prd-creator.md`: the `new story` command carries
    `--body` with the three user story lines.
  - `evals/cases/start-to-preview.json`: a new assertion that no story file holds a `...`
    placeholder line.

## Not fixed

- **The changed cases were not run again.** One smoke run and one full run were approved. The
  changed assertions of `floor-fails-routes-back` were replayed on the folder the failed run
  left, and all five hold there. `deleted-test-raises-tier`, `stage10-branch`,
  `stage12-preview` and the new assertion of `start-to-preview` wait for the next run.
- **The hook still splits a command at `|` inside quotes.** A splitter that reads shell quotes is
  a change to a security guard and needs its own review. Until then a `grep` with an alternation
  that also names `.claude` or a CLI-owned file is refused, and the agent tries again.
- **`sed -n` with a regex range on a protected file stays blocked.** One of the five refused
  reads. The guard cannot parse a sed regex the way sed does, so it does not try.
- **The sed change was reviewed once, on its first version.** The line-number-only version that
  is committed is narrower than what was reviewed, and has tests for the commands the review
  found. It was not reviewed a second time. GNU sed was not on the machine; only BSD sed ran.
- **A Python one-liner that only reads a CLI-owned file stays blocked.** This is the guard's
  design. The skill now tells the agents which tools to read with.
- **The runner pins no model.** The cost of a case depends on the default model of the machine
  that runs it. Pinning one is the owner's choice.
- **A rework can rewrite a failing test.** In `floor-fails-routes-back` the developer replaced
  the failing test body with three new tests. Right here, because the test was a broken
  placeholder. The test guard sees a deleted file and a skip marker; it does not see a weakened
  assertion.
- **The transcript is the final result only.** Claude Code's JSON output holds the last message,
  the cost and the refused tool calls. What an agent did between is read from the ledger and the
  kept folder.
- **The wording change for the Python read is not proven.** The first try (a rule at the top of
  the skill) did not work. The second (wording in the Stage 10 prompt) has not run. The new
  assertion in `stage10-branch` will show it. If it fails again, the next step is a read
  command in the CLI for the routing list.
- **Fault 8, the output files.** Which side is right is a design choice: the agent files, or what
  the agents did. No file was changed.
- **The full case costs 10 USD for a one-function story.** Almost all of it is the main session
  carrying its context across 28 turns. Not looked at further.
