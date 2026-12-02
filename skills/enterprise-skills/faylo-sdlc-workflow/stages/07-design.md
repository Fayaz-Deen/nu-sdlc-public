# Stage 07 — Design (conditional)

Runs after Stage 09, only for a story whose Stage 08/09 output flags a UI surface. Otherwise go to Stage 10.

`faylo log 07-design faylo-ux-researcher <US-id> started`.

Invoke `faylo-ux-researcher` for the journey, then `faylo-ui-designer` for the component spec (`artifacts/07-design/component-spec.md`), then `faylo-accessibility-engineer`, which returns findings on missing states and contrast. Invoke `faylo-ui-designer` again with those findings to fold them into the spec. Findings are settled here, not left for Stage 11.

On a spec the accessibility review rejects twice: `faylo route 07-design <US-id> --note "..."`.
Otherwise `faylo log 07-design faylo-ux-researcher <US-id> ok` and proceed to Stage 10.
