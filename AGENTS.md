# AGENTS.md - operating rules for agents in faylo-sdlc

1. State is decided by `python3 -m faylo`. Never hand-write an id, a `Status:`, a `Verified:` line,
   or an `Operator-Signoff:` line. `faylo gate` runs before every commit and catches all of them.
2. Every story carries `> **Tier:** autonomous | async-review | hard-gate`, set by the Architect seat
   (`seats/architect.md`). Tier only tightens.
3. Async-review or above, or anything touching auth / payments / PII / a shared contract: the Security
   seat (`seats/security.md`) reviews before the plan is accepted.
4. Ground the PRD in `business-context/<product>.md`; cite `architecture-principles/*.md` in plan
   rationale. Never invent a retention period, a tenancy default or a business rule.
5. A judgment call is deferred with `faylo decision defer`, not guessed. Work continues on everything
   else. A human answers in batch with `faylo decision list` / `resolve`.
6. A seat never reviews its own work. Reviews are `faylo new review` with Author != Reviewer.
7. Release is `faylo gate --release`. A hard-gate story ships only with a human-written
   `Operator-Signoff: <name> <date>` line in a review. Agents never write that line.
8. Python 3.10+ and nothing else for `faylo`. No dependencies are added to it without a decision record.
