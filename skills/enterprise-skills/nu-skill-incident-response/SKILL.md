---
name: nu-skill-incident-response
description: How to confirm, size and hand a production incident to a human, with severity levels and the evidence to collect. Used at Stage 13 when an alert or anomaly appears.
---

# nu-skill-incident-response

## Applies to
Auto-loads for `nu-secops-analyst`, `nu-sre-engineer` and `nu-incident-commander`. Use it whenever monitoring, logs or an alert suggest something is wrong in production.

## Method
1. Confirm with data. Read the alert, the metric, the logs or the access records that show the problem. Name each source.
2. Set the severity:
   - SEV1: an outage, a data exposure or a breach.
   - SEV2: a main function degraded.
   - SEV3: a minor fault.
3. State the scope: who is affected (users, tenants, engagements), what is affected (services, data), and since when.
4. Name the first safe action a human can take (roll back a release, turn off a flag, revoke a key). Do not take it.
5. Put the facts in front of a human with `python3 -m nu_sdlc decision defer <epic-id> "<question>" --option <option-1> --option <option-2>` on the engagement's epic (a human resolves it, never you): severity, scope, evidence, the proposed first action.
6. Record the timeline: first sign, confirmation, the decision deferred, each later fact, with times in UTC.
7. Propose one work item to fix the cause. It starts a new engagement at Stage 01 with no inherited tier.

## Checklist
- [ ] Every claim has a named data source.
- [ ] The severity matches the definitions above.
- [ ] The scope names who, what and since when.
- [ ] The first action is safe and reversible.
- [ ] The decision is deferred to a human on the epic.

## Output
Reply fields:
- `result`: incident, no-incident, or `not-run` (no data source).
- `severity`: SEV1, SEV2 or SEV3.
- `scope`: who and what is affected, since when.
- `evidence`: the sources and what each shows.
- `first_action`: the proposed first safe action.
- `work_item`: one line, the proposed fix.
- The timeline, in UTC.

## Do not
- Never change production.
- Never set a tier; Stage 05 does that.
- An agent cannot stop the loop; `nu-sdlc pause` is a human's command only.
- Never report "no incident" with no data source.
- Do not guess the cause. Write it as a hypothesis with the data that would confirm it.
