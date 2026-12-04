# Gap analysis (commit `5f890fb`)

Ordered by what a gap can cost. "Probe" means the gap was seen in a throwaway repository.
Each gap names the smallest fix and where it belongs. Detail and line numbers are in
`IMPLEMENTATION-INVENTORY.md`.

## A. A safety rule that can be passed today

| # | Gap | Proof | Smallest fix | Where |
|---|---|---|---|---|
| A1 | A story reaches Done with a failing review, and without the floor having run | probe | Done needs an independent review with a pass verdict and a floor pass on the branch tip | `status.py` |
| A2 | A hand-written manual mark passes the release gate | probe | The mark command writes a ledger event; a manual criterion counts only with that event | `verify.py`, `gate.py` |
| A3 | A sign-off line can be slipped in through a review field or title | code | Check the whole rendered text; refuse newlines in fields | `artifacts.py` |
| A4 | Author and reviewer are free text; any two different strings are "independent" | code | Accept only seats from one table | `artifacts.py`, registry |
| A5 | The guard does not see MCP tools: a push or merge through one passes | code | Add MCP tools to the matcher and block push, merge and pull-request tools | `hooks.py`, `_hooks/` |
| A6 | Review verdict, author and reviewer can be hand-edited; deleting the tier line is not seen as loosening | code | Protect those fields; treat a removed tier line as loosening | `_hooks/` |
| A7 | The guard fails open when the package cannot be imported | code | Warn loudly at session start | `hooks.py` |
| A8 | "The gate runs before every commit" is a sentence, not a check | code | The guard runs the gate on a `git commit` | `_hooks/` |
| A9 | The human override variable can be set inside a script file and then run | code | Needs the owner: it changes how a human is told from an agent | open decision |
| A10 | The security-review rule is stated three different ways; nothing checks that a review happened | 20 places | One rule (AGENTS.md rule 3); Ready needs a recorded security review when the rule applies | prompts, `status.py` |

## B. State that can go wrong

| # | Gap | Proof | Smallest fix | Where |
|---|---|---|---|---|
| B1 | A restart skips the rest of a stage after a tier change | probe | `tier` logs `info`, not `ok` | `cli.py` |
| B2 | `next` reports "all done" with no stories, no state folder, or an open epic decision | probe | A missing state is an error; an epic decision counts as waiting for a human and holds its stories | `loop.py` |
| B3 | The retry count never resets, so a human unblock gives no new attempt | probe | Count fails after the last exhausted event | `loop.py` |
| B4 | No transition table | probe | Explicit allowed map | `status.py` |
| B5 | Story files are not written atomically; an unreadable story silently drops out | code | Temp file and rename; the gate reports unparsable files | `artifacts.py`, `gate.py` |
| B6 | The tier ledger is written only on a full gate pass | code | Write it when the tier is raised | `cli.py`, `floor.py` |
| B7 | Releasing a claim needs no claimant | code | Release checks the holder | `claims.py` |
| B8 | A repeated `decision defer` duplicates the row | probe | Return the existing open row | `decisions.py` |
| B9 | `log` accepts any stage name | code | Refuse an unknown stage | `memory.py` or `cli.py` |
| B10 | Verification rows lack the commit and the exit status | code | Add both | `verify.py` |
| B11 | "Abandon" has no status: the story stays Blocked and `next` waits for ever | code | A human-only Abandoned status that `next` skips | `status.py`, `loop.py` |

## C. Decisions that are still agent judgment or prompt text

| # | Gap | Smallest fix | Where |
|---|---|---|---|
| C1 | The quick lane can be taken with no fit record; fit-check lines 2 to 4 are never checked in code | Opening a quick story needs the recorded fit; the floor checks the real diff of a quick story against path patterns (schema, infrastructure, CI, contract files) and defers "not quick" when one matches | `artifacts.py`, `floor.py` |
| C2 | Sensitive areas are found by agents only | Path patterns in the floor guard raise an autonomous story to async-review | `floor.py` |
| C3 | No plan view: order is "first workable story" | A read-only `plan` command: per story the lane, the stage to enter, what it waits for, and which stories may run together | `loop.py` |
| C4 | No machine-readable agent registry | A read-only `agents` command that joins agent frontmatter, output files, the registry and the seat table | `scan.py`, `loop.py` |
| C5 | Every retry goes to the same agent with the same approach | A reassess step in the registry triggers: after the first repeat, a different agent diagnoses before the last attempt | registry, `loop.py` |
| C6 | Stories per run is counted by the session | `next` counts hand-outs since the session-start event and stops at the limit | `loop.py` |
| C7 | A run left at `started` is never noticed | `plan` and `status` flag a `started` older than a limit with no later event | `loop.py` |
| C8 | No computed completion state | `status` prints IN_PROGRESS, WAITING_FOR_HUMAN, BLOCKED or DELIVERY_COMPLETE | `loop.py`, `cli.py` |
| C9 | No written order of authority for a decision | One ordered list in `AGENTS.md` | `AGENTS.md` |

## D. Parallel work and integration

| # | Gap | Smallest fix | Where |
|---|---|---|---|
| D1 | A serial run with local integration never merges; a dependent story branches from a base without its dependency | The integrator merges after the gate in serial runs too | `12-release.md`, `nu-integrator.md` |
| D2 | A merge conflict is routed to the release agent, which cannot edit code | Route it as Stage 10 | `run-parallel.md` |
| D3 | Nothing checks file overlap before a parallel start; the merged base is never tested | Check `blast_radius` overlap before starting; run the test command on the base after each merge | `run-parallel.md`, `nu-integrator.md` |
| D4 | A restart under a new claimant name is locked out for up to 120 minutes | A claimant name that stays the same across sessions | `run-parallel.md` |
| D5 | Pull-request review rounds use up the Stage 10 retry budget | Its own registry key | `pr.py`, registry |

## E. Conflicting statements

- Security review: `hotfix.md` (only for sensitive areas) against `AGENTS.md` rule 3 (every async-review story);
  `nu-skill-architecture` drops the tier condition; `nu-security-architect.md` and `09-planning.md` differ for
  stories that never had a Stage 05.
- Hotfix skipped stages: 02 to 06 in one place, 02 to 09 in others; the root-cause story enters at Stage 08.
- Hotfix asks its questions in one message; every other path asks one question per message.
- Hotfix defers on the epic; the quick lane says never on the epic.
- `nu-integrator.md` both routes and does not route a conflict.
- `blast_radius` is "reach items" in one skill and file lists elsewhere.
- `nu-prd-creator.md` still refers to Stage 01 answers by `nu-business-analyst`.
- Documentation: "28 agents" in `scan.py`; frontmatter list in `CLAUDE.md`; I/O schemas that do not exist.

## F. Proof

- The eval runner captures only the final result, so "the transcript does not contain X" can never fail.
- No eval case has been run at the current commit; 7 have never been run.
- 9 of the 20 wanted scenarios have no eval case (repeat failure changes strategy, merge conflict, outside
  change, restart, duplicate execution, budget, scope growth, and two that are only partly covered).

## Not gaps

- The CLI is the single writer of state, the ledger is append-only under a lock, decisions need a basis,
  the floor is tied to the commit, claims are leased, `Depends-On` refuses cycles: all tested.
- A second orchestrator, a second state store and new agents are not needed for any gap above.
