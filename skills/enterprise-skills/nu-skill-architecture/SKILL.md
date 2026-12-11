---
name: nu-skill-architecture
description: How to map a change's reach and assign its autonomy tier and surface at Stage 05. Used by the architect for every piece of work before tickets are planned.
---

# nu-skill-architecture

## Applies to
Auto-loads for `nu-architect`. Use it whenever you assign a tier, a blast radius or a surface.

## Method
1. List what the change can reach, from the FRD and the code it touches: modules, shared contracts, data stores, auth, payments, PII, schema, public client commerce logic.
2. Match the list against the tier table below. The tier is the highest row that matches.

   | Tier | When |
   |---|---|
   | autonomous | Code local to one engagement, and none of the items in the rows below. |
   | async-review | A shared module, or data read across a module or engagement boundary. |
   | hard-gate | Auth, payments, PII, a schema change, a shared contract, public client commerce logic, or data leaving the system of record. |

3. Write the rationale: cite one rule from `architecture-principles/*.md` (the repo's own file first, else the installed copy under `.claude/architecture-principles/`) by file name and name the specific reach that set the tier (for example "writes the `orders` table schema").
4. A tier only tightens. If a later finding shows more reach, raise it. Never lower a tier already assigned.
5. Pick the surface values that apply: `frontend`, `backend`, `fullstack-small`, `schema`, `mobile`, `pipeline`, `infrastructure`, `instrumentation`. It is a list. `fullstack-small` is used alone, never with another value.
6. Set `ui_surface` to true when a user sees or uses something the change adds or alters.
7. If the tier is async-review or above, or the reach includes auth, payments, PII or a shared contract, invoke `nu-security-architect` for a threat model (AGENTS.md rule 3).
8. Write `blast_radius`: the file paths or globs the work may change. Per story, write the same list to the story with `python3 -m nu_sdlc field <US-id> Blast-Radius "<path>, <glob>"`.
9. If the plan departs from a principle or picks between options of different reach, write an ADR (`nu-skill-adr`).

## Checklist
- [ ] Every item in the reach list is named, not summarised.
- [ ] The tier is the highest matching row.
- [ ] The rationale cites one principle file and the specific reach.
- [ ] No earlier tier was lowered.
- [ ] `fullstack-small` is not combined with another surface value.
- [ ] Security was invoked when the tier is async-review or above, or the reach includes auth, payments, PII or a shared contract.
- [ ] `blast_radius` lists file paths or globs, and the story's `Blast-Radius` holds the same list.

## Output
The fields of `outputs/nu-architect-output.json`:

| Field | Value |
|---|---|
| `tier` | `autonomous`, `async-review` or `hard-gate` |
| `blast_radius` | list of the file paths or globs the work may change |
| `rationale` | one or two sentences: the principle file and rule, and the reach that set the tier |
| `ui_surface` | `true` or `false` |
| `surface` | list of surface values |
| `adr` | list of ADR paths, empty if none |

## Do not
- Do not size the tier by line count. A one-line auth change is hard-gate.
- Do not write "to be safe" or any rationale that names no reach.
- Do not skip Security when the tier is async-review or above, or the reach includes auth, payments, PII or a shared contract.
- Do not lower a tier.
