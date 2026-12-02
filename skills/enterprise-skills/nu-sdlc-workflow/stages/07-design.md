# Stage 07 — Design (conditional)

Runs after Stage 09, only for a story whose Stage 08/09 output flags a UI surface. Otherwise go to Stage 10.

`nu-sdlc log 07-design nu-ux-researcher <US-id> started`.

Invoke `nu-ux-researcher` for the journey, then `nu-ui-designer` for the component spec (`artifacts/07-design/component-spec.md`), then `nu-accessibility-engineer`, which returns findings on missing states and contrast. Invoke `nu-ui-designer` again with those findings to fold them into the spec. Findings are settled here, not left for Stage 11.

On a spec the accessibility review rejects twice: `nu-sdlc route 07-design <US-id> --note "..."`.
Otherwise `nu-sdlc log 07-design nu-ux-researcher <US-id> ok` and proceed to Stage 10.
