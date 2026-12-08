# Final report: stage architecture mission

Committed as `704267f` on `main` (the owner asked for a direct push, no pull request). Status words: IMPLEMENTED AND VERIFIED (code plus a deterministic test that
passes), IMPLEMENTED BUT UNVERIFIED, PARTIALLY IMPLEMENTED, PROMPT-ONLY, NOT IMPLEMENTED, BLOCKED.
"Verified" never means a live-agent eval passed: no live eval ran.

## 1. Summary

The 14 stages, 7 phases, 42 agents, 5 seats, one CLI and one orchestrator are unchanged in number.
What changed: each stage now has a machine-read `contract` in the registry, and the CLI enforces it.
A full-pipeline epic records a validated plan (execution graph plus a run-or-skip decision with a
reason for every stage) before Stage 10; a required stage cannot be skipped by a plan or by a log
line; conditional specialists follow the risk categories; Stage 06 has a ticket check; Stage 01 has
four depths; Stage 13 findings carry a severity and serious ones wait for a human; `route` takes an
idempotency key; the release lifecycle gains in-progress and rolled-back states; `nu-sdlc scan`
checks the registry itself. No new stage, agent, orchestrator, state store, engine or dependency.

## 2. SHAs

| | SHA |
|---|---|
| Baseline | `dddec04` (`origin/main` `1e1c8e8` plus the CI test fix, branch `fix/test-git-identity`) |
| Final | `704267f`, pushed to `main` of `origin` and `public` by the owner on 2026-12-07 |

## 3. Phase and stage changes

Phases and stage ids unchanged. Gates rewritten to name the CLI check that enforces each one.
The hotfix workflow now lists 08 and 09 as `optional` (its root-cause story runs them), matching
AGENT-CONTRACT-SPEC "Short paths".

## 4. Stage contracts (registry `stages[].contract`)

| Stage | mandatory | Enforced by | Status |
|---|---|---|---|
| 00 | once | plan refuses running it after `nu-sdlc adopt`; adopt keeps existing stories | IMPLEMENTED AND VERIFIED |
| 01 | full-pipeline; depths minimal/targeted/detailed/integration | `interview depth`, `close`; lanes exempt via `skips` | IMPLEMENTED AND VERIFIED |
| 02-04 | full-pipeline; distinct outputs, `traces_to`, `sections` | `ok` needs `doc=<path>`: an existing file with the contract's headings (`stage_contracts`) | IMPLEMENTED AND VERIFIED (headings, not the quality of their content) |
| 05 | full-pipeline; risk factors, conditional agents | tier never lowered (existing); conditional security/compliance listed in contract | PARTIALLY IMPLEMENTED: who is invoked at 05 is prompt-only; the graph enforces threat-model for auth |
| 06 | full-pipeline | ticket check on `06-tickets ok` | IMPLEMENTED AND VERIFIED |
| 07 | conditional on `ui` | plan refuses run without `ui` and skip with `ui`; `skipped` needs a reason; `ok` needs `doc=<spec>` with `## Visual direction` | IMPLEMENTED AND VERIFIED |
| 08 | full-pipeline | Depends-On cycle refusal (existing); Blast-Radius versus actual diff at release (existing) | IMPLEMENTED AND VERIFIED (existing checks) |
| 09 | full-pipeline | `graph --record`; `09-planning ok` and `10 started` wait for it | IMPLEMENTED AND VERIFIED |
| 10 | always | bounded retries, strategy change, idempotent route | IMPLEMENTED AND VERIFIED |
| 11 | always | evidence binding, review independence and coverage (existing) | IMPLEMENTED AND VERIFIED (existing checks) |
| 12 | always; lifecycle | `release state`, human `release rollback` | IMPLEMENTED AND VERIFIED |
| 13 | on-demand; severities | severity required; remediation/critical defer a human-only decision | IMPLEMENTED AND VERIFIED |

## 5. Registry

`contracts_doc` added; `contract` on every stage; trigger `01-clarify` (`nu-interviewer`, 1 retry);
`workflows.quick.skips`, `workflows.hotfix.skips` and `.optional`; `run-parallel.eligibility`;
`decide.limits`. Seats, specialist routing and workflows otherwise unchanged.

## 6. Triggers

One source (`triggers`). Stage 01 added. `scan` refuses a stage without a trigger, `max_retries`
outside 0 to 5, and `reassess` with fewer than two retries. IMPLEMENTED AND VERIFIED.

## 7. Routing

`scan.check_registry`: unknown agents, missing contracts or triggers, invalid retries, agents in zero
or two seats, unknown stages in skips and routing, triggers naming nothing. Graph capability and
self-review checks unchanged. IMPLEMENTED AND VERIFIED (10 negative cases).

## 8. Adaptive architecture

`nu_sdlc/stages.py` derives each stage's requirement from lane (epic Origin), risk categories and
adoption. Examples A to D are tests: UI fix in the quick lane (07 and accessibility), backend API
(api-contract), DB migration (database engineer, rollback analysis), auth hotfix (hard-gate, threat
model, security review, human signoff). Replanning reports keep/redo against the recorded plan.
IMPLEMENTED AND VERIFIED. Choosing the risk categories is the architect's judgment (PROMPT-ONLY); the
CLI only refuses understated tiers on sensitive paths.

## 9. CLI enforcement

Extended commands only: `graph --record`, `log ... skipped`, `log` checks (plan gate, evidence,
tickets, observe), `interview depth`, `field ... Traces`, `route --key`, `release state`,
`release rollback` (human-only), `scan` registry check. Gated by config `stage_contracts` (written
true by `init`; old repos keep the old behaviour until they set it).

## 10. Recovery

Existing: category strategy, repeated-category reassess, exhaustion to Blocked plus a human decision,
`decide` refusal. New: `--key` idempotency, a 01 route. Reassess-not-an-attempt and exhaustion covered
by existing tests (`test_recovery*.py`).

## 11. Release lifecycle

`release.lifecycle`: RELEASE_NOT_READY, RELEASE_READY, RELEASE_IN_PROGRESS (`deploy started
commit=<tip>`), RELEASED (human `release record`), RELEASE_FAILED (base check fail or `deploy failed`),
ROLLED_BACK (human `release rollback`). Deploy events are the release agent's report, not proof of
deployment: NOT IMPLEMENTED is any check against a real deployment target.

## 12. Agents

No agent file changed; routing stays in the registry. 42 agents, 5 seats (tested).

## 13. Skill

SKILL.md: one rule on adaptive stages, the command table. Stage prompts 01, 03, 04, 06, 09, 13 updated.
New eval case `stage09-records-a-validated-plan` (setup passes `--dry-run`; never run live).

## 14. File map

New: `nu_sdlc/stages.py`, `nu_sdlc/tests/test_stage_contracts.py`, `evals/cases/stage09-records-a-validated-plan.json`,
this folder. Changed: registry, AGENT-CONTRACT-SPEC.md, `artifacts.py` (Traces, config key), `cli.py`,
`decisions.py`, `graph.py` (conditional capabilities), `human.py` and the guard hook (release rollback),
`interview.py` (depth), `loop.py` (lanes, skipped, route key), `memory.py` (skipped outcome),
`release.py` (lifecycle, rollback), `scan.py`, `evals/run.py`, `test_graph.py` (fixture gains the
accessibility task and the auth sign-off; two expectations follow), workflow skill files.

## 15. Tests

Run of record at `704267f` (Python 3.13 venv; `NU_SDLC_ASSETS` and `PYTHONPATH` unset; no git
identity, `user.useConfigOnly=true`):

| Check | Result |
|---|---|
| Full suite, `CLAUDECODE` unset | 2258 passed |
| Full suite, `CLAUDECODE=1` | 2258 passed |
| `nu-sdlc scan` | PASS (0 violations) |
| `nu-sdlc gate` | PASS (0 violations) |
| `scripts/validate.sh` | 0 findings: prompt, CLI and hook consistency; no stale text; registry consistent; fresh install and end-to-end with a hard-gate story ok |

Baseline was 2212 tests; 2258 now. New: 45 tests in `test_stage_contracts.py` and one graph test
case. No test was removed; `test_graph.py` fixtures gained tasks the new policy requires. Earlier
runs and their failures are in TRACKER.md.

## 16. E2E and gate

`scan` PASS, `gate` PASS, `scripts/validate.sh` end-to-end with a hard-gate story ok. Live-agent
evals: BLOCKED (need the owner's budget approval). Eval setups run under `test_evals.py`
(deterministic); the new case's setup passes `evals/run.py --dry-run`.

## 17. Limitations

- Eval `prepare` turns `stage_contracts` off: eval cases enter at Stage 10 from a fixture. The new
  Stage 09 case turns it on.
- A product repo with an old installed registry has no contracts until `nu-sdlc install` re-runs;
  then every stage reads as optional (lenient).
- 02-04 and Stage 07 documents are checked for their required headings, not for the quality of what
  is under them.
- Traceability: each `Traces` ref (or the id after `#`) must appear in the text of a document the
  epic's Stage 02-04 `ok` named. A text match, not a parsed requirement id. An epic whose 02-04 `ok`
  predates `doc=` keeps the presence check only.
- Stage 08 dependency graph from repo evidence is the agent's work; the CLI checks declared paths
  against the actual diff only at release.

## 18. Prompt-only features

Interview depth choice, risk category choice in the plan, which 05 conditional agents run, and the
quality of design and BRD/PRD/FRD content under the required headings.

## 19. Git status

Committed: `dddec04` (CI fix of the ledger-chain test) and `704267f` (this mission, with the review
handover report of the hardening mission). Untracked and left alone: root `.ledger/` and root
`stage-registry.json` (stray output of an earlier run).

## 20. Acceptance checklist

| Item | Status |
|---|---|
| No new stage, agent, orchestrator, state store, engine, dependency | met |
| Stage 01 trigger | IMPLEMENTED AND VERIFIED |
| Consistent lane exemptions | IMPLEMENTED AND VERIFIED |
| Mandatory stage cannot be skipped | IMPLEMENTED AND VERIFIED |
| Every skip has a reason | IMPLEMENTED AND VERIFIED |
| Validated-plan gate | IMPLEMENTED AND VERIFIED |
| Conditional specialists | IMPLEMENTED AND VERIFIED (graph) |
| Ticket check | IMPLEMENTED AND VERIFIED |
| Stage 13 classification, no automatic epic | IMPLEMENTED AND VERIFIED |
| `decide` cannot bypass human-only | IMPLEMENTED AND VERIFIED |
| Idempotent route | IMPLEMENTED AND VERIFIED |
| Release lifecycle and authorized rollback | IMPLEMENTED AND VERIFIED |
| Registry validation | IMPLEMENTED AND VERIFIED |
| Every completed stage has evidence | IMPLEMENTED AND VERIFIED (02-04, 07 documents with sections; 06 ticket check with Traces ids; 09 plan; 10-12 existing) |
| Live-agent behaviour of the new prompts | 2026-12-08: smoke 5/5, full 31/37 at `6a22d55`; `stage09-records-a-validated-plan` passes at `1da74d6`. The six failures are fixed in fixtures and prompts (TRACKER.md); their rerun is pending |
