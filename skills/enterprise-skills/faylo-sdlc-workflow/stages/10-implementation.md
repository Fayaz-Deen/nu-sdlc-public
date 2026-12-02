# Stage 10 — Implementation

`faylo log 10-implementation faylo-developer <US-id> started`, then
**`faylo transition <US-id> "In Progress"`**.

`faylo-developer` reads the story's `surface` list and invokes the specialists it names, from
`specialist_routing["10-implementation"]` in `faylo-sdlc/stage-registry.json`: one primary code
specialist (`faylo-frontend-engineer`, `faylo-backend-engineer`, `faylo-mobile-engineer`, or
`faylo-fullstack-engineer` alone for a small story on both surfaces), plus
`faylo-database-engineer` whenever the story touches the schema, plus `faylo-devops-engineer`,
`faylo-cloud-engineer` or `faylo-data-engineer` when the story needs a pipeline, infrastructure or
instrumentation change. Specialists that do not depend on each other start in one message. Every
specialist is given the story: its acceptance criteria and their `Verify:` commands. Work happens
on `feature/{US-id}-{slug}` in the target repo.

A story with `Origin: in-flight` continues on its own `Branch:`. If its first decision is still
open, `faylo-developer` logs `deferred` and returns; go back to `faylo next`. Otherwise it acts on
the decision: finish the work, or cut it down to what the decision kept.

A design question a specialist cannot answer goes back in its reply. A judgment call that would
change scope, a business rule or a shared contract is **deferred** by `faylo-developer`:
`faylo decision defer <US-id> "<question>" --option a --option b`. Work continues on what does not
depend on it.

`faylo-developer` writes `outputs/faylo-developer-output.json` from the specialists' replies
(files touched, tests added, whether the change is breaking, open questions) and runs every
`Verify:` command. `faylo gate` before every commit.

If a specialist cannot complete (its tests fail after its own fix attempt, or the story turns out
larger than sized): `faylo route 10-implementation <US-id> --note "..."`. On `retry`, invoke
`faylo-developer` again (a larger-than-sized story goes to the split specialists); on `exhausted` the story is
Blocked and the loop moves on. Otherwise `faylo log 10-implementation faylo-developer <US-id> ok`
and proceed to Stage 11.
