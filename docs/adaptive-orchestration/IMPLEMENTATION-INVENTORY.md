# Implementation inventory (audit of 2026-12-03, commit `5f890fb`)

Three read-only audits read the source code, ran the unit tests and ran probes in throwaway
repositories. "Probe" means the behaviour was seen, not only read. Classes:
`IMPLEMENTED_AND_VERIFIED` (V), `IMPLEMENTED_BUT_INSUFFICIENTLY_VERIFIED` (I), `PARTIALLY_IMPLEMENTED` (P),
`MISSING` (M), `CONFLICTING` (C), `REDUNDANT` (R).

## State and enforcement in the CLI

| Capability | Class | Where | Finding |
|---|---|---|---|
| Story status and transitions | P | `artifacts.py:27`, `status.py:34-81` | Checks per target status only. No from-to table: Draft to Done is accepted (probe). |
| State layers | P | `artifacts.py`, `interview.py`, `decisions.py`, `claims.py`, `loop.py` | Real: story status, interview, decisions, pause, claims, merge lock. Derived from the ledger: stage, release. Missing: epic status, agent run record. |
| Atomic writes | P | atomic in `decisions.py:83`, `claims.py:55`, `tier.py:46`; not in `artifacts.py:173,227,288` | Story files are written in place. |
| Locks | P | `locks.py:19-34` | Ledger, decisions and claims are locked and tested. Story files, the tier ledger and the route counter are not. No effect without `fcntl`. |
| Idempotency | P | several | A second `decision defer` makes a second open row (probe). A second `new story` makes a second story. Claims, branch start and transitions are idempotent. |
| Ownership (claims) | P | `claims.py:80-100`, `loop.py:178-197` | Leases with expiry, tested. Release needs no claimant. No state change checks the claim. |
| Pause, resume, stale runs | P | `loop.py:97-126` | Pause stops `next`. A `started` event with no `ok` is never flagged. No cancelled status. |
| Tier only tightens | P | `artifacts.py:176-188`, `tier.py`, `gate.py:49` | Tested. The tier ledger is written only when the whole gate passes. |
| Sensitive-area detection | P | `floor.py:118-134` | Code detects CI workflow changes, weakened tests and secrets. Auth, payments, personal data, contracts, schema and infrastructure are agent judgment. |
| Scope change after planning | M | none | No command edits criteria; reviews carry no commit. |
| Verification record | P | `verify.py:18-47` | Report rows hold criterion, command and pass. No exit status, no commit. |
| Evidence invalidated by a new commit | P | `floor.py:194-218`, `gate.py:64` | The floor is tied to the commit and tested. Criterion results and reviews are not. |
| Hand-written verification or status | P | `gate.py:38,59-63` | The gate catches a hand-edited status and result. A hand-written manual mark passes the release gate (probe). |
| Decision record | P | `decisions.py:92-201` | id, item, question, options, asker, date, status, answer, basis, reason, overturn. No context, evidence or reversibility field. Basis rules have 12 tests. |
| Open decision holds only its story | V (stories) | `loop.py:224` | A decision on an epic holds none of its stories and `next` never shows it (probe). |
| Human-only commands | I | `human.py:21-39` | Decided by environment variables that the process itself reports. A sign-off line can be slipped in through a review field (read from code). |
| Ledger | P | `memory.py:40-124` | Append under a lock, repairs a torn last line. No event id, no correction event. `log` accepts any stage name. |
| Event kinds | P | `memory.py:28` | started, ok, fail, deferred, info. No event for a transition, a new item, a claim or a replan. |
| Retry (`route`) | P | `loop.py:295-317` | Bounded and tested. The count never resets (probe). Same agent every time. Can block a Done story. |
| Restart (`next`, `resume_at`) | C | `loop.py:134-157`, `cli.py:252` | `tier` logs `ok` for the stage, so a restart skips the rest of that stage (probe). |
| Crash safety | P | see atomic writes | A story file that loses its heading drops out of `next` and the gate silently. |
| Budget | P | `artifacts.py:72`, `loop.py:275` | Retries, answer count and quick stories are bounded. Stories per run is counted by the session only. No cost or agent limit. |
| Completion states | P | `loop.py:46,207,279-290` | Exit codes 0, 3, 4, 5, 6. Exit 4 ("all done") with no stories, even without a state folder or with an open epic decision (probe). |
| Quick lane and hotfix rules | P | `artifacts.py:252-257`, `interview.py:148-167`, `decisions.py:161` | Enforced: never autonomous at creation, 3 quick stories, no Stage 02 to 06, quick answers are not a basis. Not enforced: fit-check lines 2 to 4, hotfix story count, the 4-question cap. |
| Parallel run | P | `loop.py:178-197`, `claims.py` | Claims and a merge lock, tested. Worktrees and merges are prompt text. The merged base is never checked. |
| Review independence | P | `cli.py:87-90`, `gate.py:40`, `status.py:64` | Author and reviewer are free text, compared as strings. A failing review satisfies Done (probe). |
| Standard library only | V | all imports | Holds. Some duplicated helpers (R): lock code in `decisions.py`, timestamp format, config defaults. |

## Orchestration

| Capability | Class | Where | Finding |
|---|---|---|---|
| Request classification | P | `SKILL.md:44-53`, `quick.md` | Judged by `nu-prd-creator`, then `nu-architect`. Any caller can open a quick epic with no fit record. |
| Facts, assumptions, decisions | P | `interview.py`, `decisions.py` | Answers and decisions are recorded. Assumptions are forbidden, not recorded. |
| Decision priority order | P | `nu-skill-decision-basis` | Only the order of a basis is written. No ranked list of policy, human decision, rule, evidence, advice. |
| Stages as data | P | `loop.py:131-151`, registry | Per-ticket order is in code. The registry is used for routing only. |
| Execution graph | P | `artifacts.py:196-217`, `loop.py:227-236` | `Depends-On` with cycle refusal, tested. No plan view. |
| Replanning | P | `floor.py:185-187`, `quick.md:112-116` | The tier tightens. Nothing splits a story or starts a new threat model after a late tier raise. |
| Agent selection | P | registry `specialist_routing`, coordinator files | Lists equal the registry (tested). A missing security review is never detected. |
| Start-together rules | I | `SKILL.md:63-117` | Prompt text; tests check the text is present. No eval run. |
| Tracking agent runs | P | `memory.py` | Events carry no run id. A run left at `started` is not flagged. |
| Validating agent output | P | prompts | No schema for output files; `log ok` checks nothing. |
| Rework loops | V (pull request path) | `pr.py:200-212` | Tested. Review rounds share the Stage 10 retry budget. |
| Human intervention protocol | P | `decisions.py`, `nu-decision-maker.md` | States open and resolved with a basis, tested. |
| Security review rule | C | 20 places | Three real conflicts (see GAP-ANALYSIS.md). |
| Terminal states | P | `status.py:19` | Done only. Route offers "abandon" but no status exists for it. |

## Agents, scan, hooks, evals

| Capability | Class | Where | Finding |
|---|---|---|---|
| Agent frontmatter and sections | V | 42 files | All have name, description, tools, skills, model, maxTurns and the five body sections. |
| Capability registry | M | none | `nu-sdlc routing <stage>` returns one stage. The seat table is prose. |
| Scan | P | `scan.py:374-379` | 12 rules. Reads `agents/`, so its agent rules do nothing in a product repo, where agents are installed under `.claude/agents`. |
| Guard hook | P | `_hooks/block_handwritten_state.py` | Blocks human-only verbs, pushes, destructive git, protected files, tier loosening. Does not cover MCP tools, review verdict and author fields, a deleted tier line, `.mcp.json`, or a commit without the gate. Fails open when the package cannot be imported. |
| Human versus agent | I | `human.py`, `human_turn.py` | Environment variables and a count of prompts. |
| Eval harness | P | `evals/run.py` | File, pattern, command and story assertions. The "transcript" holds only the final result, so transcript assertions cannot fail. |
| CI | V | `.github/workflows/ci.yml` | Tests on two Python versions, scan, gate, validate script. No evals. |
| Install | V | `install.py` | Agents, skills, registry, hooks; `.mcp.json` only on request. |
