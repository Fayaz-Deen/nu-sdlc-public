---
name: faylo-skill-slo-sli
description: How to define SLIs, SLOs, error budgets and burn alerts for released work from real instrumentation. Used by the SRE engineer.
---

# faylo-skill-slo-sli

## Applies to
Auto-loads for `faylo-sre-engineer`. Use it when you define or revise SLOs for released work.

## Method
1. List the capabilities the release adds or changes that a user depends on (for example "place order", "search catalogue").
2. For each, define the SLI as good events divided by valid events:
   - Valid events: the requests that count (for example all checkout requests, minus health checks).
   - Good events: the valid events that succeeded within the threshold (for example status below 500 and latency under 800 ms).
3. Find the source of the data: the metric, log query or trace that counts both events today. Name it exactly.
4. If no instrumentation counts the events, do not set a target. Report the gap in `handoff` for `faylo-data-engineer` or the developer.
5. Set the SLO: a target for the SLI over a window. The window is 28 days unless the engagement's business context says otherwise.
6. Compute the error budget: 1 minus the target (a 99.5% target gives a 0.5% budget).
7. State the alert on budget burn: the burn rate and the time it is measured over (example numbers only: page when 2% of the 28-day budget burns in 1 hour; ticket when 10% burns in 3 days). Each alert also needs a short confirmation window (for example 5 minutes for the 1-hour alert) so one spike does not page.

## Checklist
- [ ] Every SLI is good events divided by valid events, both defined.
- [ ] Every SLI names a data source that exists today.
- [ ] Every target has a window and a budget.
- [ ] Every SLO has a burn alert.
- [ ] Every missing instrumentation is in `handoff`.

## Output
`artifacts/13-observe/slo.md`:

```
| capability | SLI definition | source of the data | target | window | budget | alert |
|---|---|---|---|---|---|---|
| place order | good: status < 500 and latency < 800 ms / valid: POST /orders | metric http_requests_total{route="/orders"} | 99.5% | 28 days | 0.5% | page: 2% of budget in 1 h |
```

Then a list of gaps, each with the capability and the instrumentation missing.

## Do not
- Do not write a target with nothing measured behind it.
- Do not use an average latency as an SLI. Count events under a threshold.
- Do not invent a data source. Name one that exists or report the gap in `handoff`.
- Do not set 100% as a target. It leaves no budget.
