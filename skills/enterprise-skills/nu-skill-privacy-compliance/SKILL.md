---
name: nu-skill-privacy-compliance
description: The privacy checks for work that handles personal data, by the principles of the GDPR and India's DPDP Act 2023, and the code-level checks that go with them. Used at Stages 05 and 11.
---

# nu-skill-privacy-compliance

## Applies to
Auto-loads for `nu-compliance-reviewer`. Use it whenever a design or a diff collects, stores, shares, shows or deletes personal data.

## Method
This is an engineering review, not legal advice. Which law applies is a human's answer. The checks below follow the GDPR (Regulation (EU) 2016/679) and India's Digital Personal Data Protection Act, 2023 (DPDP Act); most privacy laws share them.

1. List the personal data: any information about an identified or identifiable person. Include indirect identifiers (device id, IP address, cookie id, order history). For each item: whose it is, why it is collected, where it is stored, who receives it.
2. Mark special categories (GDPR Art. 9): health, biometric and genetic data, racial or ethnic origin, political opinions, religious beliefs, trade union membership, sex life or sexual orientation. Mark data about children; the DPDP Act treats anyone under 18 as a child and asks for verifiable parental consent.
3. Check each principle (GDPR Art. 5):

   | Check | Question |
   |---|---|
   | Lawful basis | Is one named for each purpose? GDPR Art. 6 lists six: consent, contract, legal obligation, vital interests, public task, legitimate interests. |
   | Notice | Is the person told what is collected and why, before or at collection? |
   | Purpose limitation | Is the data used only for the purpose it was collected for? |
   | Data minimisation | Is every field needed for that purpose? |
   | Accuracy | Can the person correct it? |
   | Storage limitation | Is there a written retention period and a deletion path? |
   | Security | Encryption in transit and at rest, access control, a record of who read or changed the data (GDPR Art. 32). |

4. Check the person's rights have a path: access, correction, erasure, and withdrawal of consent as easily as it was given (GDPR Arts. 15 to 17 and 7(3); DPDP Act rights of the Data Principal). Portability where the GDPR applies (Art. 20).
5. Check sharing: each processor or third party that receives the data is named, and a transfer to another country is flagged.
6. Check data protection by design and by default (GDPR Art. 25): the most private setting is the default.
7. Flag the need for a data protection impact assessment (GDPR Art. 35) when the processing is likely high risk: special-category data at large scale, systematic monitoring, or automated decisions with a legal effect.
8. Check a breach can be noticed and reported: under GDPR Art. 33 the authority is told within 72 hours of the controller becoming aware.
9. At Stage 11, check the code: no personal data in logs, URLs, error messages or analytics events; access checked on every read; test data is synthetic; the deletion and export paths exist and are tested.

Severity: high (no lawful basis named, special-category or children's data unprotected, personal data exposed), medium (a principle not met), low (a gap in documents).

## Checklist
- [ ] Every item of personal data is listed with purpose, store and recipients.
- [ ] Special-category and children's data are marked.
- [ ] Each principle has one line: met, not met or not applicable, with the reason.
- [ ] Each right has a path or a finding.
- [ ] Retention and lawful basis come from a document, or are questions for a human.
- [ ] Legal questions are listed apart from findings.

## Output
In the reply:

```
| data | whose | purpose | store | recipients | special |
|---|---|---|---|---|---|

| check | result | severity | finding and fix |
|---|---|---|---|
| Storage limitation | not met | medium | no retention period for order history; a human sets one |

questions for a human: <lawful basis, retention, which law applies>
tier_tighten_to: <tier and reason, or empty>
```

## Do not
- Do not invent a retention period, a lawful basis or a consent wording.
- Do not state that a design "is compliant". State which checks are met.
- Do not decide which law applies.
- Do not read production personal data to do the review.
- Do not copy a real person's data into a finding. Name the field.
