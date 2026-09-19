# Data & Integration

Last reviewed: 2026-09-18

- Any product surfaced to more than one client must be tenant-scoped at the schema and query level, with no code path that queries across tenants by default. A single-tenant internal tool (e.g., Faylo Pulse) is exempt from multi-tenancy, but must still enforce per-engagement access scoping.
- Client data from one engagement must never be integrated with, or made queryable alongside, another client's data or Faylo's own product data.
- Integrations with a client's existing systems (experimentation platforms, CDPs, ERPs) must treat that system as authoritative for its own domain — agents must not re-derive or override values a client system already owns.
- Data retention and deletion must follow the client's or module's own policy; agents must not invent a default retention period.
