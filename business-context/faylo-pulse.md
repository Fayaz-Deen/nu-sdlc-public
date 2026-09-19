# Faylo Pulse

Last reviewed: 2026-09-18

Faylo Pulse is Faylo's own internal product — a delivery-observability console built on top of this very SDLC framework (it watches the pipeline defined in `agents/`, rather than being unrelated to it). Agents generating PRDs, designs, or code for Pulse must treat these as binding.

## Modules

- **Pulse Console** — engagement-health dashboard: autonomy-tier distribution, cycle time, and hard-gate backlog, across every active engagement.
- **Pulse Ledger** — system of record for consulting time and billing entries; every engagement's timesheet data lives here, not in a client's own tooling.
- **Pulse Signals** — subscribes to `faylo-release-agent`'s audit log and surfaces anomalies for triage, mirroring the Observe stage of the SDLC loop.

## Business Rules

- Pulse is single-tenant and internal-only — it is not sold to clients, so it is exempt from the multi-tenancy rules that apply to a client-facing product. Console and Signals must still scope every view to one engagement at a time; no cross-engagement rollup without an explicit, named exception.
- Pulse Ledger is the sole source of truth for engagement time/billing entries — client-engagement agents record time here, never in the client's own tracker.
- A new Pulse Signal must never auto-open a ticket or notify a client; it queues for Faylo's triage, the same human-in-the-loop pattern the Observe stage uses for anomalies.
- New Pulse features are proposed as a one-pager against this file before any Stage 1 work begins, same as any other engagement.
