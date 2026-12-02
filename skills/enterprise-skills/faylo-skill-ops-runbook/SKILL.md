---
name: faylo-skill-ops-runbook
description: The fixed format for a runbook entry, one per alert, that an on-call person can follow step by step. Used by the SRE engineer for released work.
---

# faylo-skill-ops-runbook

## Applies to
Auto-loads for `faylo-sre-engineer`. Use it for every alert you define for released work.

## Method
1. Write one entry per alert. The entry title is the alert name exactly as it fires.
2. Fill the headings in this order:
   - Symptom: what the alert says and what a user sees.
   - Impact: who is affected and how badly (which capability, which users).
   - Check: the commands or dashboard queries that confirm the problem is real.
   - Likely causes: the known causes, most likely first.
   - Mitigation: the first safe action. It must work without a deploy (a feature flag, a scale-up, a restart, a traffic shift).
   - Rollback: how to return to the last good release, and what happens to data.
   - Escalation: a named role (for example "payments on-call"), and when to escalate.
   - Last tested: the date the steps were last run, or "never".
3. Make every step a command to run or a named role to call.
4. Run each Check command once in a safe environment if you can. Record the date under Last tested.

## Checklist
- [ ] One entry per alert, titled with the alert name.
- [ ] All eight headings present, in order.
- [ ] Every step is a command or a named role.
- [ ] The mitigation needs no deploy.
- [ ] The rollback is stated.

## Output
One entry per alert, in the runbook file:

```
## <alert name>
### Symptom
### Impact
### Check
`<command>`
### Likely causes
1. <cause>
### Mitigation
`<command>`
### Rollback
### Escalation
<role>, after <condition>
### Last tested
<date> | never
```

## Do not
- Do not restate the SLO as a runbook. The runbook says what to do.
- Do not write a step that says "investigate", "look into" or "check the logs" with no command.
- Do not name a person. Name a role.
- Do not make a deploy the first mitigation.
