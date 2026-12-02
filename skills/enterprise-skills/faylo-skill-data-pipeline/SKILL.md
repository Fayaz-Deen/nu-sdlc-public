---
name: faylo-skill-data-pipeline
description: How to add the analytics events that measure a shipped capability (Stage 10) and how to check pipeline health (Stage 13). Used when a ticket needs instrumentation or a pipeline is watched.
---

# faylo-skill-data-pipeline

## Applies to
Auto-loads for `faylo-data-engineer`. Use it whenever a success metric needs events, or a data pipeline's health must be judged.

## Method
At Stage 10 (instrumentation):
1. Read the BRD's success metric. Map it to the events that measure it: which action, which properties, which count or ratio.
2. Name events and properties the way the project already does. Search for existing events first and reuse one if it fits.
3. Put no PII in an event (name, email, phone, address, exact location, free text) unless the engagement's `business-context/` file allows it. Cite the line when it does.
4. Make every pipeline step idempotent: running it twice gives the same result.
5. Keep a schema change readable by the previous version: add fields, do not rename or remove them in the same release.
6. Run the project's tests and `faylo gate`.

At Stage 13 (health):
1. Find the last good run of each pipeline.
2. Check freshness (age of the newest row), row count, null rate on key fields and duplicate keys against that run.
3. Name the data source for every number.

## Checklist
- [ ] Every event maps to a metric in the BRD.
- [ ] No PII in an event, or the `business-context/` line that allows it is cited.
- [ ] Every step can run twice with the same result.
- [ ] The schema change can be read by the previous version.
- [ ] At Stage 13, every check names its source and the last good run.

## Output
Reply fields `result`, `changed_files`, then at Stage 10:

| Metric | Event | Properties |
|---|---|---|
| checkout conversion | `checkout_completed` | `order_id`, `item_count`, `currency` |

At Stage 13:

| Check | Expected | Found |
|---|---|---|
| freshness | under 1 h | 25 min |

## Do not
- Do not report a pipeline healthy with no data source.
- Do not add an event nothing reads.
- Do not rename or drop a field a reader still uses.
- Do not backfill or delete production data. Report the need in `handoff`.
