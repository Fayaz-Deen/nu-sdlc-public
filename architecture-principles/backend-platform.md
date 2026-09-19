# Backend Platform

Last reviewed: 2026-09-18

- Services must expose a versioned API contract before any consumer is built against them; breaking changes must bump the major version, not be patched in place.
- A service must not share a database with another service; cross-service reads go through an API or an event, never a direct table join.
- Background jobs must be idempotent — retries must not double-process a unit of work.
- Every service must emit structured logs and a health-check endpoint before it is considered deployable.
- Secrets must never be committed to a repo; they are injected via environment variables or a secrets manager at deploy time.
