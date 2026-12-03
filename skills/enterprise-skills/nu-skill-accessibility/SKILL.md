---
name: nu-skill-accessibility
description: A WCAG 2.2 level AA check list with success-criterion numbers, for checking a component spec (Stage 07) and a running build (Stage 11). Used when a ticket has a UI surface.
---

# nu-skill-accessibility

## Applies to
Auto-loads for `nu-accessibility-engineer`, `nu-ui-designer`, `nu-frontend-engineer` and `nu-mobile-engineer`. Use it whenever a user-facing screen or component is specified, built or verified.

## Method
1. The standard is WCAG 2.2, level AA. Check every item in the checklist below; each names its success criterion.
2. At Stage 07, check the component spec against the list: every control has a name and role, every error state has its text, focus order is written, no function depends on a drag alone.
3. At Stage 10, build to the list. Use native elements first (button, a, input, label); add ARIA only where no native element fits.
4. At Stage 11, run the project's accessibility check if it has one (for example an axe run in its end-to-end suite) and record its output.
5. At Stage 11, do a keyboard pass on a running build: Tab through every control, operate each with Enter or Space, leave every widget with Tab or Escape, and watch the focus indicator.
6. Measure contrast with a tool on the real colours, not by eye.
7. With no running build, mark every runtime item `not-run`. Check what the spec and the code can show and say which items those were.

## Checklist
- [ ] 1.1.1 Non-text Content: every image, icon and chart has a text alternative, or is marked decorative.
- [ ] 1.4.3 Contrast (Minimum): normal text is at least 4.5:1; large text (18 pt, or 14 pt bold) is at least 3:1.
- [ ] 1.4.11 Non-text Contrast: control borders, focus indicators and meaningful graphics are at least 3:1 against what is next to them.
- [ ] 1.4.10 Reflow: content works at 320 CSS px wide with no scrolling in two directions.
- [ ] 2.1.1 Keyboard: every function works by keyboard.
- [ ] 2.1.2 No Keyboard Trap: focus can always move out of a component by keyboard.
- [ ] 2.2.2 Pause, Stop, Hide: anything that moves for more than 5 seconds can be paused, stopped or hidden. Also check the spec's rule that every animation has a `prefers-reduced-motion` fallback (a Nu rule; WCAG 2.3.3 is AAA).
- [ ] 2.4.7 Focus Visible: the focused element always shows a visible indicator.
- [ ] 2.4.11 Focus Not Obscured (Minimum): the focused element is not fully hidden by sticky headers, banners or dialogs.
- [ ] 2.5.7 Dragging Movements: every drag has a single-pointer alternative (a click or tap).
- [ ] 2.5.8 Target Size (Minimum): targets are at least 24 by 24 CSS px, or have that much spacing.
- [ ] 3.3.1 Error Identification: an input error is named in text, not by colour alone.
- [ ] 3.3.2 Labels or Instructions: every input has a visible label or instruction.
- [ ] 3.3.7 Redundant Entry: the user is not asked again for data already given in the same process.
- [ ] 3.3.8 Accessible Authentication (Minimum): sign-in needs no memory or puzzle test, and paste and password managers work.
- [ ] 4.1.2 Name, Role, Value: every control exposes a name, a role and its current value or state.
- [ ] 4.1.3 Status Messages: status messages (saved, 3 results, error) reach assistive technology without moving focus.

## Output
A table, one row per problem, then the result:

| Criterion | Where | Problem | Fix |
|---|---|---|---|
| 1.4.3 | `CheckoutButton`, disabled state | text 3.1:1 on grey | darken text to reach 4.5:1 |

Then `result`: pass, fail, or `not-run` (with the items not checked and why). List the items checked with no problem in one line.

## Do not
- Do not pass an item that was not checked. Unchecked is `not-run`.
- Do not treat an automated scan as the whole check. Scans miss keyboard, focus and meaning problems.
- Do not fix a missing name with a `title` attribute or a placeholder alone.
- Do not add ARIA roles to native elements that already have them.
- Do not cite level AAA criteria as blockers, nor 4.1.1 Parsing (removed in WCAG 2.2). The bar is WCAG 2.2 AA.
