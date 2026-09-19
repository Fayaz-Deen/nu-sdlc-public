# Client Engagements

Last reviewed: 2026-09-18

Rules for consulting engagements delivered through Faylo (composable commerce, personalization, platform/backend work at retail and e-commerce clients, plus adjacent LMS/ed-tech builds). This file is the shared pattern; a client with enough engagement-specific detail gets its own file instead of overloading this one.

## Business Rules

- Every engagement is scoped as a statement of work with a fixed `engagement_name`; agents must not start Stage 1 work without one confirmed.
- Client source code, PRDs, and tech designs never live in this repo or in `faylo-project-docs` in a way that's visible across engagements — each engagement's artifacts stay under its own engagement folder, and agents must not read across engagement folders unless explicitly told to.
- MACH / composable-commerce principles (Microservices, API-first, Cloud-native, Headless) are the default architectural stance for any client engagement in this domain unless the client's own repo's CLAUDE.md overrides it — see `architecture-principles/composable-commerce.md`.
- Personalization work (recommendation surfaces, routine/journey builders, A/B-tested UX) must treat the client's existing experimentation platform as authoritative for statistical significance; agents must not invent their own significance thresholds.
- Client confidentiality: business rules, data models, or examples specific to one client must not be copied into another client's engagement context or into Faylo's own product (Faylo Pulse) business-context files.
- Timesheet/billing data for engagement work is recorded in Pulse Ledger (see `faylo-pulse.md`), not in the client's own tooling.
