---
name: nu-skill-prototype
description: The text format of a component spec at Stage 07, with every state, interaction and accessibility note. Used by the UI designer for tickets with a UI surface.
---

# nu-skill-prototype

## Applies to
Auto-loads for `nu-ui-designer`. Use it when you write the component spec for a ticket with a UI surface.

## Method
1. Read the user journey (`artifacts/07-design/user-journey.md`), the story's EARS criteria and the existing components in the target repo.
2. Start the spec with the `## Visual direction` section from `nu-skill-visual-design`. When Stitch screens were chosen, it points to them.
3. List the components the journey needs. Reuse an existing component where one fits, and say which.
4. A component spec is text. For each component write, in this order:
   - Purpose: one sentence.
   - Data and props: each with its type and whether it is required.
   - States: loading, empty, error, success, disabled. Describe what shows in each.
   - Interactions: each user action and what the component does.
   - Validation messages: the exact text for each invalid input.
   - Narrow screen: what changes below the project's smallest breakpoint.
   - Accessibility: role, label, focus order.
   - Motion: what moves, the trigger, duration, easing and the reduced-motion fallback; or "none".
5. If a state cannot occur, write why (for example "empty: cannot occur, the page only opens with an order").
6. Map each EARS criterion to the component and state that meets it.

## Checklist
- [ ] Every component has all five states, or says why one cannot occur.
- [ ] Every error state has its message text.
- [ ] Every validation message is written out.
- [ ] Every interactive element has a role, a label and a place in the focus order.
- [ ] Every EARS criterion maps to a component and state.
- [ ] The spec starts with `## Visual direction`, and every component has a `Motion:` line.

## Output
`artifacts/07-design/component-spec.md`: the `## Visual direction` section, then one section per component:

```
## <ComponentName>
Purpose: <one sentence>
Data and props: <name>: <type>, required | optional
States:
- loading: <what shows>
- empty: <what shows>
- error: <what shows>, message "<text>"
- success: <what shows>
- disabled: <when and what shows>
Interactions: <action> -> <result>
Validation messages: <field>: "<text>"
Narrow screen: <change>
Accessibility: role <role>, label "<text>", focus order <n>
Motion: <what moves> on <trigger>, <duration> ms, <easing>; reduced motion: <fallback> | none
Criteria: AC<n> (<state>)
```

## Do not
- Do not draw by hand. The spec is text; it points to Stitch screens, it does not paste them.
- Do not leave a state as "standard" or "as usual".
- Do not write "show an error" without the message text.
- Do not invent a component when an existing one fits.
