# Stage 13 — Observe (on demand, for the life of the engagement)

`/faylo-sdlc observe <engagement-name>` runs one pass. Find the engagement's epic: the `ok` event
of its Stage 02 carries `engagement_name=<name>` in its note (`faylo history --stage 02-brd`).
`faylo log 13-observe faylo-sre-engineer <EP-id> started`.

Invoke the four watchers in one message so they run at the same time: `faylo-sre-engineer` (SLOs
and runbooks), `faylo-secops-analyst` (security incidents), `faylo-data-engineer` (pipeline
freshness and data quality), `faylo-performance-engineer` (performance against the budgets). Give
each the engagement folder, the release outputs under it, and the telemetry source.

The telemetry source is what the engagement provides: an MCP server configured from `mcp/`, or the
log and metric files its `business-context/` file names. A watcher with no source returns
`blocked: no telemetry source`; nothing is reported healthy without data.

Each finding is a decision for a human, on the engagement's epic:

`faylo decision defer <EP-id> "open an epic for: <finding>?" --option open --option drop`

An agent never opens the epic itself (`business-context/faylo-pulse.md`: a signal queues for
triage). When the human answers `open`, the human runs `/faylo-sdlc start "<finding>"`; that epic
goes through Stage 01 onward with **no inherited tier**. An incident that needs a human now is
deferred the same way and named first in your report. `faylo pause` is human-only: an agent cannot
stop the loop, only ask.

One pass ends here: `faylo log 13-observe faylo-sre-engineer <EP-id> ok --note "<n> findings"`,
or `faylo log 13-observe faylo-sre-engineer <EP-id> fail --note "no telemetry source"` when no
watcher had data. Then stop.
