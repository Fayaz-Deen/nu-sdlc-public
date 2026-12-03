---
name: nu-skill-cost-review
description: How to review the running cost of infrastructure a story adds, and how to compare real spend with the estimate, following the FinOps Framework. Used at Stages 12 and 13.
---

# nu-skill-cost-review

## Applies to
Auto-loads for `nu-finops-engineer`. Use it whenever a story adds or resizes infrastructure, or when spend is compared with an estimate.

## Method
The FinOps Framework (FinOps Foundation) has three phases: Inform (see the cost), Optimize (reduce it), Operate (keep it governed). Stage 12 is Inform. Stage 13 is all three.

Stage 12, a new resource:
1. List each new or resized resource from the infrastructure-as-code diff: type, size, region, count, and the environments it runs in.
2. Name its cost drivers. The usual ones:
   - compute: size x hours running,
   - storage: volume stored x time, plus the storage class,
   - requests: calls, messages, queries,
   - data transfer: data leaving the provider or crossing regions,
   - managed service fees and licences,
   - logs and metrics: volume taken in and how long it is kept.
3. Estimate the monthly cost only with a price source: the provider's price list or pricing calculator, or a cost tool run on the diff (for example Infracost for Terraform). Record the source and its date. Show the sum: quantity x unit price. With no price source, write `estimate: not run`.
4. State the unit cost when a unit exists: cost per order, per tenant, per 1,000 requests.
5. Check the guards. Each missing one is a finding:
   - tags or labels for owner, environment and cost centre,
   - a budget with an alert,
   - an upper limit on autoscaling,
   - lifecycle rules on storage and a retention period on logs,
   - non-production environments that stop or scale down when unused.
6. Name the cheaper choice when one clearly fits: a smaller size, a cheaper storage class, a spot or preemptible instance for work that can be interrupted. Report it; do not make it.

Stage 13, real spend:
1. Read the billing export or cost report for the period. Name the source and the dates.
2. Compare spend with the estimate for each resource. Name each one that is over, and by how much.
3. Find waste: idle resources, unattached volumes, oversized instances (low use over the period), untagged spend.
4. Note where a commitment discount (reserved capacity, a savings plan) would fit steady use. A commitment is a purchase; only a human makes it.
5. Return each overrun or waste item as one proposed work item.

## Checklist
- [ ] Every new or resized resource is listed.
- [ ] Each has its cost drivers.
- [ ] Every figure has a price source and a date, or the estimate is `not run`.
- [ ] The five guards are each checked.
- [ ] At Stage 13, the billing source and period are named.

## Output
In the reply:

```
| resource | size, region, count | cost drivers | monthly estimate | source (date) |
|---|---|---|---|---|

estimate: <sum> | not run
unit cost: <per order, per tenant> | none
guards: tags yes/no, budget alert yes/no, autoscaling limit yes/no, lifecycle yes/no, non-production stop yes/no
findings: <each missing guard and its fix>
```

At Stage 13 add: the period, estimate against spend for each resource, and the proposed work items.

## Do not
- Do not write a price from memory. Prices change and differ by region.
- Do not report a cost as "low" or "fine". Give the number; a human judges it.
- Do not create, resize or delete a resource, or buy a commitment.
- Do not count only production. Each environment costs money.
- Do not report "no overrun" with no billing data.
