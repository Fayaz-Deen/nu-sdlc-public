---
name: faylo-skill-delivery-metrics
description: How to read delivery health (cycle time, rework, retries, open decisions, tiers) from the faylo ledger and write a short summary. Used whenever an engagement's health summary is asked for.
---

# faylo-skill-delivery-metrics

## Applies to
Auto-loads for `faylo-engineering-manager`. Use it whenever a delivery health summary is written for an engagement.

## Method
1. Read the data from two commands only: `python3 -m faylo history --summary` and `python3 -m faylo status`.
2. Compute these metrics from that output:
   - Cycle time per stage: from `cycle_time_seconds_by_stage` (mean seconds, from started to the first ok or fail).
   - Rework rate per stage: from `rework_rate_by_stage` (share of finished events that failed).
   - Tier distribution: count the stories per tier from the tier column of `faylo status`.
   - Stories out of retries, and age of open decisions: write "insufficient history" until the CLI reports them (`faylo status` shows only a count of open decisions).
3. Read the last `health-summary.md`, if one exists, and compare.
4. Write at most five sentences on what changed since the last summary.
5. If the ledger is too thin to compute a metric (no completed story, no events for a stage), write "insufficient history" in that cell.

## Checklist
- [ ] Every number comes from one of the two commands.
- [ ] Each metric says what it was computed from (how many stories, which period).
- [ ] At most five sentences of commentary.
- [ ] A metric the ledger cannot give says "insufficient history".

## Output
`health-summary.md`:

```
# Delivery health, <engagement>, <date>

| Metric | Value | Based on | Last summary |
|---|---|---|---|
| Cycle time, Stage 10 (mean) | 3.2 h | 8 stories | 4.0 h |
| Rework rate | 0.5 fails per story | 8 stories | 0.7 |

<up to five sentences on what changed>
```

## Do not
- Do not estimate a number the ledger does not give.
- Do not act on a metric: no tier change, no reorder, no decision. Report only.
- Do not read other sources (tracker, git log, chat) for these numbers.
- Do not rank or blame people.
