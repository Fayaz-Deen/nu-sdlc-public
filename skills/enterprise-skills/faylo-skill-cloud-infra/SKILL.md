---
name: faylo-skill-cloud-infra
description: How to make an infrastructure-as-code change for a ticket, read its plan, and report cost and rollback. Used by the cloud engineer when a ticket needs new infrastructure.
---

# faylo-skill-cloud-infra

## Applies to
Auto-loads for `faylo-cloud-engineer`. Use it when a ticket needs new infrastructure: a new queue, a managed database, a scaling policy. It does not apply to a setting inside existing infrastructure.

## Method
1. Confirm the change needs new infrastructure. If it is only a setting inside existing infrastructure, report `result: not-run` with the reason.
2. Make the change in the infrastructure-as-code files only (Terraform, CloudFormation, Pulumi, CDK, whichever the repo uses).
3. Give every new role or policy the least privilege it needs: named actions on named resources. No wildcard action or resource unless the provider allows nothing narrower; then say so.
4. Run the tool's plan or diff (`terraform plan`, `cdk diff`, `pulumi preview`, `aws cloudformation create-change-set`). Read the whole plan.
5. Check the plan: count resources added, changed and destroyed. Any destroy or replace of a resource that holds data is a finding.
6. Estimate the monthly cost of the new resources and name the source of the estimate.
7. Write the rollback: the code change to revert and what happens to data on revert.
8. If more than one engagement depends on the infrastructure, report `tier_tighten_to: async-review` or higher with the reason.

## Checklist
- [ ] The change is in code, not made by hand.
- [ ] The plan was run and read in full.
- [ ] No data-holding resource is destroyed or replaced, or the reply flags it.
- [ ] Every new role has least privilege.
- [ ] Monthly cost and rollback are stated.
- [ ] Shared infrastructure raised the tier.

## Output
Reply fields:

| Field | Value |
|---|---|
| `result` | `done`, `fail` or `not-run` |
| `changed_files` | list of paths |
| plan summary | resources added, changed, destroyed (counts and names); monthly cost; rollback |
| `tier_tighten_to` | tier and reason, or empty |

## Do not
- Never run apply or destroy. The pipeline or a human does that.
- Never create, change or delete a resource by hand outside the code.
- Do not grant `*` permissions to save time.
- Do not change a setting in infrastructure another engagement owns.
