---
name: nu-skill-performance-budget
description: How to check a change against the performance budgets (API p95, Core Web Vitals) on a running build and report the verdict. Used at Stage 11 and when watching production at Stage 13.
---

# nu-skill-performance-budget

## Applies to
Auto-loads for `nu-performance-engineer`. Use it whenever a change touches an endpoint or a page and its speed must be judged.

## Method
1. Read the budgets in `architecture-principles/performance-budgets.md` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`):
   - API endpoint: 500 ms at the 95th percentile, measured at the service boundary.
   - Page, at the 75th percentile: Largest Contentful Paint (LCP) at most 2.5 s, Interaction to Next Paint (INP) at most 200 ms, Cumulative Layout Shift (CLS) at most 0.1.
2. Read the engagement's `business-context/` file. It may set a tighter budget; use it. A looser budget counts only if a decision record allows it; cite that record.
3. List the surfaces the change touched from the developer output: each changed endpoint and each changed page.
4. Find the budget for each surface. If none covers it, its result is `no-budget`.
5. Measure on a running local or test build:
   - API: send at least 100 requests per changed endpoint, at the concurrency the engagement expects (say which), with a realistic payload, and compute p95 from the raw timings.
   - Page: measure LCP and CLS with the project's own tooling (for example its Lighthouse or web-vitals setup). INP needs a real interaction: use a Lighthouse user-flow (timespan) run or the web-vitals library while doing the interaction. Total Blocking Time is not a stand-in for INP. A lab number is one sample, not the 75th percentile; label it "lab".
6. Compare each number with its budget and give a verdict per row.
7. If nothing could be measured (no build, no tool), the result is `not-run`, with the reason.

## Checklist
- [ ] Every verdict has a measured number with a unit next to it.
- [ ] Every API row says how many requests the p95 came from.
- [ ] The budget used is cited: the principles file, or the tighter `business-context/` line.
- [ ] A surface with no measurement says "not measured", never pass.
- [ ] The run was against a local or test build.

## Output
| Surface | Metric | Budget | Measured | Verdict |
|---|---|---|---|---|
| `GET /orders` | p95 (120 requests) | 500 ms | 340 ms | pass |
| `/checkout` | LCP (lab) | 2.5 s | not measured | not-run |

Then `result`: pass (every row passes), fail (any row over budget), `no-budget` (no budget covers the surface), or `not-run` (nothing could be measured).

## Do not
- Do not report pass without a number.
- Do not measure against production. At Stage 13, read production numbers from monitoring; do not generate load there.
- Do not report an average in place of p95 or p75.
- Do not loosen a budget yourself. A looser budget needs a decision record.
- Do not round a number down to make it pass.
