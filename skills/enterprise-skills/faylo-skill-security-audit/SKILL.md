---
name: faylo-skill-security-audit
description: How to audit a ticket's changed surface against the OWASP Top 10 (2025) and, for APIs, the OWASP API Security Top 10 (2023) at Stage 11. Used by the AppSec engineer for tickets at async-review tier or above.
---

# faylo-skill-security-audit

## Applies to
Auto-loads for `faylo-appsec-engineer`. Use it for the application-security review of one ticket's change.

## Method
1. Map the changed surface from the developer output and the diff: new or changed endpoints, data reads and writes, new dependencies, new log lines.
2. For each new endpoint or data access check:
   - Authentication: is the caller identified?
   - Authorisation: can this caller act on this object and this function? Try another user's id and another tenant's or engagement's id.
   - Input validation: is every input checked for type, length and allowed values before use?
   - Secrets: none in code, config, tests or logs.
   - New dependencies: pinned, from a trusted registry, no known vulnerability (run the project's audit command, for example `npm audit`, `pip-audit`).
   - Sensitive data in logs: no tokens, passwords, card data or PII.
3. Walk the OWASP Top 10, 2025 list (owasp.org/Top10, read 2026-12-02) and mark each category touched, not touched, or a finding:
   - A01 Broken Access Control
   - A02 Security Misconfiguration
   - A03 Software Supply Chain Failures
   - A04 Cryptographic Failures
   - A05 Injection
   - A06 Insecure Design
   - A07 Authentication Failures
   - A08 Software or Data Integrity Failures
   - A09 Security Logging and Alerting Failures
   - A10 Mishandling of Exceptional Conditions
4. For an API surface also walk the OWASP API Security Top 10, 2023: API1 Broken Object Level Authorization, API2 Broken Authentication, API3 Broken Object Property Level Authorization, API4 Unrestricted Resource Consumption, API5 Broken Function Level Authorization, API6 Unrestricted Access to Sensitive Business Flows, API7 Server Side Request Forgery, API8 Security Misconfiguration, API9 Improper Inventory Management, API10 Unsafe Consumption of APIs.
5. Give each finding a severity (high, medium, low) and the request or command that shows it.
6. A high finding sets `tier_tighten_to: hard-gate`.

## Checklist
- [ ] Every changed endpoint and data access was checked for all six points in step 2.
- [ ] Every Top 10 category is marked.
- [ ] For an API, every API Top 10 item is marked.
- [ ] Every finding has a severity and a way to test it.
- [ ] Any high finding set `tier_tighten_to: hard-gate`.

## Output
```
OWASP Top 10 (2025)
A01 Broken Access Control: finding F1
A02 Security Misconfiguration: not touched
...
A10 Mishandling of Exceptional Conditions: touched, no finding

OWASP API Security Top 10 (2023)   (API surface only)
API1 Broken Object Level Authorization: touched, no finding
...

Findings
| id | severity | location | problem | how to test | fix |
|---|---|---|---|---|---|
| F1 | high | src/orders/api.py:42 | order read by id without owner check | GET /orders/<other user's id> returns 200 | check owner before read |

tier_tighten_to: hard-gate (F1) | none
```

## Do not
- Do not audit the whole application. Audit the changed surface.
- Do not report a finding with no way to test it.
- Do not mark a category "not touched" without looking at the diff for it.
- Do not lower a tier.
