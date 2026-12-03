# AGENTS.md - operating rules for agents in nu-sdlc

1. State is decided by `python3 -m nu_sdlc`. Never hand-write an id, a `Status:`, a `Verified:` line,
   or an `Operator-Signoff:` line. `nu-sdlc gate` runs before every commit and catches all of them.
2. Every story carries `> **Tier:** autonomous | async-review | hard-gate`, set by the Architect seat
   (`seats/architect.md`). Tier only tightens.
3. Async-review or above, or anything touching auth / payments / PII / a shared contract: the Security
   seat (`seats/security.md`) reviews before the plan is accepted.
4. Ground the PRD in `business-context/<product>.md`; cite `architecture-principles/*.md` in plan
   rationale. Never invent a retention period, a tenancy default or a business rule.
5. A judgment call is deferred with `nu-sdlc decision defer`, never guessed. Work continues on everything
   else. `nu-decision-maker` may then answer it with `nu-sdlc decision decide`, only with a basis the CLI
   accepts. Everything else waits for a human, who answers in batch with `nu-sdlc decision list` / `resolve`.
6. A seat never reviews its own work. Reviews are `nu-sdlc new review` with Author != Reviewer.
7. Release is `nu-sdlc gate --release`. A hard-gate story ships only with a human-written
   `Operator-Signoff: <name> <date>` line in a review. Agents never write that line.
8. Python 3.10+ and nothing else for `nu-sdlc`. No dependencies are added to it without a decision record.
9. A story is released only when `nu-sdlc verify floor` passed on its current commit. A commit made
   after the floor ran needs the floor again; `nu-sdlc gate --release --story` checks it.
