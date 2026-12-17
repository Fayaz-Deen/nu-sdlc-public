# Model and cost governance

## Recording (`usage.py`)

```bash
nu-sdlc usage record <US-id> <agent> --model <id> [--provider p] [--tokens-in n] [--tokens-out n] \
  [--tokens-cached n] [--usd x] [--duration-sec s] [--source provider|agent|estimate]
nu-sdlc usage show
```

- One ledger event per run, stage `usage`, written only by this command (`log usage` is refused).
- An absent field is **unknown, not zero**. A run without `--usd` counts in `unknown_cost_runs`.
- Subscription use records tokens and no `--usd`: quota is not money.
- `--source` says where the numbers came from. nu-sdlc does not verify any of them.
- `usage show`: totals by agent, model and story; spend; limits; cost per Done story (only Done stories with a
  recorded cost count). The dashboard shows the same, with the trust note.

## From the supervisor

`nu-sdlc usage record-run <log> [--story <US-id>]` reads a session's saved json or stream-json output (`scripts/run.sh`
calls it after every session), takes the last top-level `{"type": "result"}` line and records `modelUsage` model,
`usage` tokens, `total_cost_usd` and `duration_ms` with `--source provider`. The record is written under the reserved
agent name `nu-sdlc`, with the session's agent last in the note (`... source=provider agent=<name>`), so an agent's
own `usage record` or `nu-sdlc log` cannot pass for it. A field the result does not hold is not
recorded; a log with no result line records nothing. Every call ends in one verdict under the reserved name (M1):
`run usage recorded log=<file> agent=<name>`, or `run usage unrecorded log=<file> agent=<name> why=no-result|unreadable|refused`
(a refusal is written best effort, at most once a minute). A run that ended at a usage limit writes
`run limit reset=<epoch|-1> log=<file>`. A session that worked on several stories is recorded with no
story, so it counts toward `budget.usd_total` only.

## Budgets (human-only, `nu-sdlc profile set`)

| Key | Effect |
|---|---|
| `budget.usd_total` | Recorded spend at or above it: `next` exits 3, reason `budget` |
| `budget.usd_per_story` | That story waits for a human (`plan` shows `budget`); other stories go on |

Absent key: no limit. A human raises a limit to continue. `plan` reports `spend` (recorded USD, runs with no
cost, the limits). Each stop `next` makes for a budget is recorded once under the reserved name, stage `loop`
(level-5 M2): `budget stop counted=all|partial scope=total|story spent=<usd> limit=<usd> unknown=<runs>`;
`counted=partial` means a run in scope had no recorded cost, so the spend compared was an undercount.
Tests: `test_usage.py`.

## Not built

- Provider-independent model registry, capability and context-window data, routing by measured quality (M4).
- `usage record` is open to agents too, so a hostile agent can under-report; only `record-run` records
  (`source=provider`, read from the agent CLI's own result line) come from the provider.
- Daily or monthly budgets, retry budgets in money, per-epic budgets. `max_stories_per_run` limits a session by
  story count.
- Model routing today is the `model` field in each agent's frontmatter (`nu-sdlc agents` shows it).
