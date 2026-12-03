---
name: nu-skill-visual-design
description: The look and motion of a page at Stage 07, a visual direction per page, exploring it in Google Stitch when Stitch is connected, and a motion spec with a reduced-motion fallback. Used by the UI designer for tickets with a UI surface.
---

# nu-skill-visual-design

## Applies to
Auto-loads for `nu-ui-designer`. Use it before you write the component spec for a ticket with a UI surface: choose how each page looks and moves.

## Method
1. Choose a visual direction for each page, with a one-line reason:
   - Page kind: for example marketing, landing or home page, dashboard, form or checkout, settings, content page.
   - Expressiveness: `quiet`, `balanced` or `expressive`.
   - Motion: `none`, `functional` or `expressive`.
2. Fit the direction to the page. A marketing, landing or home page may be bold and animated. A form, a checkout and a settings page stay `quiet` with `functional` motion. Never apply one look to every page.
3. Existing brand tokens and an existing design system win over a new look. Read them in the target repo first, and name the ones you use.
4. Explore in Stitch when its tools (`mcp__stitch__*`) are available:
   - Use one Stitch project per epic. Find it with `list_projects`; create it with `create_project` only when none exists.
   - Call `generate_screen_from_text` once per page. Build the prompt from the journey, the direction and the brand tokens.
   - Call `generate_variants` only when the first screen misses the direction.
   - Pick one screen per page and say why in one line.
   - At most 4 generation calls per page. Generation takes minutes.
   - On a connection error do not retry: check `get_screen` once later, otherwise go on without it.
   - Record the project id, the screen ids and the `get_screen` URLs in the spec.
   - The Stitch HTML is a reference for layout and look, never code to ship.
5. Data rule. No personal data, no credentials and no client-confidential text in a prompt; use placeholder content. Skip Stitch when the engagement's `business-context/` file forbids outside design tools.
6. When Stitch is not available (no `mcp__stitch__*` tool, or a call fails on auth), do not block. Write the spec from text, report `stitch: not-used: <reason>` in the reply, and tell the human once how to connect: `nu-sdlc install --mcp` in the product repo, then set `STITCH_API_KEY` in the environment.
7. Write the motion of each component:
   - What moves, the trigger, the duration and the easing.
   - Animate transform and opacity only.
   - Give every animation a `prefers-reduced-motion` fallback.
   - Anything that moves for more than 5 seconds can be paused, stopped or hidden (WCAG 2.2.2).
   - No motion delays a task: the user never waits for an animation to act.

## Checklist
- [ ] Every page has a kind, an expressiveness level, a motion level and a one-line reason.
- [ ] A form, checkout or settings page is `quiet` with `functional` motion, or says why not.
- [ ] Existing brand tokens or design system are used, or the spec says none exist.
- [ ] Stitch: at most 4 generation calls per page, and the ids and URLs are in the spec; or `stitch: not-used: <reason>`.
- [ ] No prompt holds personal data, a credential or client-confidential text.
- [ ] Every animation names trigger, duration, easing and a reduced-motion fallback.
- [ ] Nothing moves for more than 5 seconds without a way to pause it.

## Output
A `## Visual direction` section at the top of `artifacts/07-design/component-spec.md`, and one `Motion:` line per component (format in `nu-skill-prototype`):

```
## Visual direction
- <page>: <kind>, <quiet | balanced | expressive>, motion <none | functional | expressive>. Reason: <one line>
- Tokens: <the brand tokens or design system used, or "none exist">
- Stitch: project <id>; <page>: screen <id>, <get_screen URL>, chosen because <one line>
```

The reply carries `stitch: used` or `stitch: not-used: <reason>`.

## Do not
- Do not give every page the same look.
- Do not ship or copy Stitch HTML as code.
- Do not put real names, emails, addresses, keys or client text in a Stitch prompt.
- Do not retry a Stitch call that failed on a connection error.
- Do not block Stage 07 because Stitch is not connected.
- Do not animate layout properties (width, height, top, left).
