# Stage 13 — Observe (on demand, for the life of the engagement)

`/nu-sdlc observe <engagement-name>` runs one pass. Find the engagement's epic: the `ok` event
of its Stage 02 carries `engagement_name=<name>` in its note (`nu-sdlc history --stage 02-brd`).
`nu-sdlc log 13-observe nu-sre-engineer <EP-id> started`.

Invoke the watchers in one message so they run at the same time: `nu-sre-engineer` (SLOs
and runbooks), `nu-secops-analyst` (security incidents), `nu-data-engineer` (pipeline
freshness and data quality), `nu-performance-engineer` (performance against the budgets), `nu-finops-engineer` (real spend
against the Stage 12 estimate). When a watcher reports an incident in progress, invoke
`nu-incident-commander` with that report; it confirms the incident and defers the first safe
action to a human. Give
each the engagement folder, the release outputs under it, and the telemetry source.

The telemetry source is what the engagement provides: an MCP server configured from `mcp/`, or the
log and metric files its `business-context/` file names. A watcher with no source returns
`blocked: no telemetry source`; nothing is reported healthy without data.

Log each finding with its severity (registry contract of 13-observe; the CLI refuses a finding without one):

- `informational` or `monitor`: `nu-sdlc log 13-observe <watcher> <EP-id> info --note "severity=monitor <finding>"`.
- `remediation` or `critical`: `nu-sdlc log 13-observe <watcher> <EP-id> deferred --note "severity=critical <finding>"`.
  The CLI opens a decision for a human with that log; `decision decide` cannot answer it. Do not
  also run `nu-sdlc decision defer` for the same finding.

An agent never opens the epic itself (`business-context/nu-pulse.md`: a signal queues for
triage). When the human answers `open`, the human runs `/nu-sdlc start "<finding>"`; that epic
goes through Stage 01 onward with **no inherited tier**. An incident that needs a human now is
deferred the same way and named first in your report. `nu-sdlc pause` is human-only: an agent cannot
stop the loop, only ask.

One pass ends here: `nu-sdlc log 13-observe nu-sre-engineer <EP-id> ok --note "severity=informational pass: <n> findings"`,
or `nu-sdlc log 13-observe nu-sre-engineer <EP-id> fail --note "no telemetry source"` when no
watcher had data. Then stop.
