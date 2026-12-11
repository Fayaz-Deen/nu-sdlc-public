# Observability

Last reviewed: 2026-12-10

- A service must emit structured logs (one event per line, machine-readable fields), never free text alone.
- Logs, traces and metrics must not carry secrets, tokens or personal data; a field that may hold personal data must be masked at the source.
- Every request across a service boundary must carry one correlation id from the first entry point to the last log line.
- A user-facing capability must have at least one service-level indicator (availability or latency) before release; its objective comes from `business-context/` or a decision, never a default.
- An alert must name the action a human takes; an alert with no action must be a dashboard panel instead.
- A release that changes behavior must say in its Stage 12 note how the change is observed in production; "no signal" must be stated, not left out.
