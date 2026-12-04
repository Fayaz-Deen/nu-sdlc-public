# Target architecture

No new orchestrator, no second state store, no new agents. The main session stays the only
coordinator and the Python CLI stays the only writer of state. The change is where the deciding
happens: the CLI computes what is allowed and what comes next from state, on every call, and the
main session asks it after every step instead of following a fixed list.

## The control loop

```
request
  -> fit check (agent investigates, CLI records the result and checks it later against the real diff)
  -> lane: quick | full | hotfix          (recorded on the epic; the CLI refuses work outside the lane)
  -> loop:
       nu-sdlc plan        what can run now, what waits and why, what may run together
       start the agents the plan and the registry name
       check what came back; nu-sdlc log / transition / tier / decision ...
       on failure: nu-sdlc route  -> retry | reassess (another agent diagnoses) | exhausted (a human)
       on new facts: tier raised, "not quick", new decision  -> the next `plan` shows the new picture
  -> nu-sdlc status   computed state: IN_PROGRESS | WAITING_FOR_HUMAN | BLOCKED | DELIVERY_COMPLETE
```

The plan is never stored. It is derived from the stories, their `Depends-On`, the ledger, the
claims and the open decisions, so it cannot go stale and a restarted session gets the same answer.

## Where each wanted capability lives

| Capability | Lives in | New or existing |
|---|---|---|
| Decision engine | `nu-sdlc next` and `nu-sdlc plan` (`loop.py`), decisions with a basis (`decisions.py`), the fit record (ledger) | existing, extended |
| Workflow planner | `plan` in `loop.py`; lanes and their stages as data in `stage-registry.json` | new read-only command |
| Agent capability registry | `nu-sdlc agents` joins agent frontmatter, output files, registry routing and the seat table | new read-only command, no copied text |
| Execution coordinator | the main session, `SKILL.md` "You are the orchestrator" | existing |
| Execution monitor | ledger events, stale-`started` detection, stage validation in `log`, required output files named by each stage prompt | existing, extended |
| Recovery manager | `nu-sdlc route` with a count that resets, a reassess step from the registry, an Abandoned status | existing, extended |
| Human intervention | `nu-sdlc decision` (open, decided with a basis, resolved by a human, overturned); epic decisions surface in `next` | existing, extended |
| Risk enforcement | tier only tightens; path patterns in the floor guard; the security-review record needed for Ready | existing, extended |
| Evidence | floor tied to the commit; manual marks backed by a ledger event; commit and exit status in report rows | existing, extended |
| Ownership | claims with a holder check; one worktree per story; the transition table | existing, extended |
| Budget | retries (registry), stories per session (`next`), answers and quick stories (existing caps) | existing, extended |
| Completion | computed state in `nu-sdlc status`; the release gate unchanged | new computed value |

## Order of authority for a decision

1. Security and governance rules (`AGENTS.md`, the tier, the gate).
2. A decision a human already made.
3. The engagement's `business-context/` file.
4. `architecture-principles/`.
5. What the repository already does.
6. Evidence from a command that was run.
7. A specialist agent's advice.
8. A safe, reversible technical choice, recorded with its reason.
9. Otherwise: a deferred decision for a human.

An agent's advice never overrides 1 to 4. The CLI already refuses a decision without a written
basis; the list goes into `AGENTS.md` so every agent reads the same order.

## What stays exactly as it is

- Human-only: resolving a decision, marking a manual criterion, signing off, pause and resume,
  changing the profile, opening a pull request, pushing, merging into a protected branch.
- The tier only tightens. A hard-gate story ships only with a human sign-off.
- Standard library only.
- State files of the current version still load.

## Deliberately not built

- A stored workflow graph or a workflow state machine: the derived plan gives the same answers
  without a second source of truth.
- A cost meter in dollars: the CLI cannot see token use. Limits are counts it can see.
- Review evidence tied to a commit: Stage 12 adds documentation commits after the review, so a
  strict rule would refuse every release; the floor on the final commit covers the code.
- New agents.
