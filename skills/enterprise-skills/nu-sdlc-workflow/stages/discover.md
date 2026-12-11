# Discover — from an idea to options a human chooses from

`/nu-sdlc discover "<idea>"` runs before any engagement exists. It ends with a one-pager and one
open decision. It writes no BRD, opens no story and assigns no tier.

`nu-sdlc new epic "Discover: <idea>"` and use the id it prints as `<EP-id>`: the decision and the
ledger events need an anchor. `nu-sdlc log discover nu-product-manager <EP-id> started`.

Invoke the three agents one after the other; each reads what the one before it wrote, under
`artifacts/discover/` in the engagement folder:

1. `nu-market-researcher` gathers what exists: products that already do this, what the code and
   `business-context/` already cover, and who the user is. It writes `market-research.md` and names
   a source for every claim. A claim with no source is written as "not found", never filled in.
2. `nu-product-manager` writes two or three options from that research into `one-pager.md`, on
   `agents/_templates/one-pager-template.md`. The template's sections are filled once for the idea;
   an `## Options` section after them gives each option a name, what it delivers, what it leaves
   out and its risk. It recommends none as decided: it may say which it would pick and why.
3. `nu-estimator` sizes each option (S/M/L/XL, with the sizing mode from
   `architecture-principles/agile-standards.md`; the repo's own file first, else the installed copy under `.claude/architecture-principles/`) and adds the size and its reason to that option.
   Pass it the sizing mode in the invocation: `strict` when the idea is for a client engagement,
   `relaxed` otherwise; without one it stops (`blocked: missing sizing mode`).

The choice of option belongs to a human. Defer it; do not make it:

```
nu-sdlc decision defer <EP-id> "which option does Nu build for: <idea>?" \
    --option "<option A>" --option "<option B>" [--option "<option C>"] --option none
```

No agent answers this decision, with or without a written basis. Do not invoke
`nu-decision-maker` for it. `nu-sdlc decision resolve` is human-only.

If an agent returns nothing usable (no research source at all, or fewer than two options):
`nu-sdlc route discover <EP-id> --note "<what is missing>"` and do what it says.

`nu-sdlc log discover nu-product-manager <EP-id> ok --note "<n> options, choice deferred"`. Report
the path of the one-pager and the open decision, then stop. When the human has answered, the human
runs `/nu-sdlc start "<the chosen option>"`; that engagement is sized like any other request (the
fit check, then the quick lane or Stage 01), with its own epic and no inherited tier. An answer of `none` ends the discovery.
