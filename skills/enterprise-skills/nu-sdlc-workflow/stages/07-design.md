# Stage 07 — Design (conditional)

Runs after Stage 09, only for a story whose Stage 08/09 output flags a UI surface. Otherwise go to Stage 10.

On a quick story (its epic has `Origin: quick`) it runs before Stage 10 when the ticket's `ui_surface` is true. There is no BRD or PRD: run `nu-sdlc interview show <EP-id>` and pass its output and the story file to `nu-ux-researcher` in place of them. A hotfix story never runs this stage.

`nu-sdlc log 07-design nu-ux-researcher <US-id> started`.

1. Invoke `nu-ux-researcher` for the journey. On a quick story, a journey question nobody can answer is deferred on that story: `nu-sdlc decision defer <US-id> "<question>" --option ... --option ...`. Work continues on the rest.
2. When a design skill is installed in this session (`ui-ux-pro-max`, `frontend-design`), run it first for the page kind and pass what it returns to `nu-ui-designer` as a reference. It is a reference, not a decision: brand tokens and the request win. With no such skill, go on without it.
   Invoke `nu-ui-designer`. Before it writes the spec it chooses the visual direction of each page and explores it in Google Stitch when the `mcp__stitch__*` tools are connected (`nu-skill-visual-design`). Then it writes the component spec (`artifacts/07-design/component-spec.md`): a `## Visual direction` section and a `Motion:` line per component.
3. Invoke `nu-accessibility-engineer`, which returns findings on missing states, contrast and motion.
4. Invoke `nu-ui-designer` again with those findings to fold them into the spec. Findings are settled here, not left for Stage 11.

When the story, the interview answers or the `business-context/` file links a Figma design, pass the link to `nu-ui-designer`: it reads the frames with Figma's MCP server (`mcp/figma.json`) and specs from them instead of choosing a direction. A missing Stitch or Figma connection never blocks this stage: the designer writes the spec from text.

On a spec the accessibility review rejects twice: `nu-sdlc route 07-design <US-id> --note "..."`.
Otherwise `nu-sdlc log 07-design nu-ux-researcher <US-id> ok --note "stitch: used | not-used: <reason> doc=<spec path>"` (the CLI checks the spec has a `## Visual direction` heading), with the designer's answer, and proceed to Stage 10.
