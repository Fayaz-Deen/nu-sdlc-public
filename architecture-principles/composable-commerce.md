# Composable Commerce (MACH)

Last reviewed: 2026-09-18

Default architectural stance for client commerce and personalization engagements, unless the client's own repo's CLAUDE.md overrides it.

- **Microservices**: commerce capabilities (catalog, cart, pricing, personalization) must be independently deployable services, not modules of a monolith.
- **API-first**: every capability must be reachable via a documented API before any UI consumes it; no UI-only business logic.
- **Cloud-native**: services must be stateless and horizontally scalable; no in-memory session state that prevents scaling out.
- **Headless**: commerce/personalization logic must not assume a specific frontend rendering technology; the same API must serve web, app, and any future channel.
- Personalization surfaces must degrade gracefully to a non-personalized default if the personalization service is unavailable — must not block checkout or browsing.
