---
name: faylo-skill-threat-modeling
description: How to run a STRIDE threat model on the elements an FRD changes, with a test for every mitigation. Used by the security architect at Stage 05 for work at async-review tier or above.
---

# faylo-skill-threat-modeling

## Applies to
Auto-loads for `faylo-security-architect`. Use it when you write the threat model for a piece of work.

## Method
1. From the FRD and the architect's `blast_radius`, list the elements the change adds or alters:
   - actors (users, services, jobs),
   - processes,
   - data stores,
   - data flows between them.
2. Mark the trust boundaries the flows cross: user to server, service to service, engagement to engagement, system to third party.
3. For each element that crosses a boundary, ask the six STRIDE questions:
   - Spoofing: can a caller pretend to be another?
   - Tampering: can data be changed in transit or at rest?
   - Repudiation: can an action be denied for lack of a record?
   - Information disclosure: can data reach someone not entitled to it, including across engagements?
   - Denial of service: can one caller exhaust it?
   - Elevation of privilege: can a caller do what its role does not allow?
4. For each yes, write the threat, the mitigation, and the test that proves the mitigation works.
5. Rank the threats by how easily they are exploited: no login needed first, then any logged-in user, then a privileged user.
6. State the tier effect: a threat to auth, payments, PII or cross-engagement data that is not yet mitigated means `hard-gate`.

## Checklist
- [ ] Every changed element and trust boundary is listed.
- [ ] Every element that crosses a boundary has all six questions answered.
- [ ] Every threat has a mitigation and a test.
- [ ] Threats are ranked by ease of exploit.
- [ ] Every threat states its tier effect.

## Output
`artifacts/05-architecture/threat-model.md`:

```
## Elements and boundaries
<list>

## Threats
| element | category | threat | mitigation | test that proves the mitigation | tier effect |
|---|---|---|---|---|---|
| POST /orders | Elevation of privilege | customer sets another customer's id | take customer id from the session, ignore the body | POST with another id returns 403 | hard-gate until mitigated |
```

## Do not
- Do not model the whole system. Model what the change adds or alters.
- Do not list a threat with no test.
- Do not answer a STRIDE question with "n/a" without a reason.
- Do not lower a tier.
