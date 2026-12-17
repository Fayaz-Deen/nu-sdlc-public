# Stage 08 — Dependencies

`nu-sdlc log 08-dependencies nu-architect <US-id> started`.

`nu-architect` confirms the story's dependencies are resolvable (any shared contract, any external
system, any other story this one must wait for — recorded with
`nu-sdlc depends <US-id> --on <US-id>,<US-id>` so `nu-sdlc next` orders the work), flags the UI surface (decides whether Stage 07 runs) and the
implementation `surface` (one or more of frontend, backend, fullstack-small, schema, mobile, pipeline, infrastructure, instrumentation; decides which specialists `nu-developer` invokes at Stage 10, per
`specialist_routing` in `nu-sdlc/stage-registry.json`), and writes both to
`outputs/nu-architect-output.json` for the ticket, with `blast_radius`: the file paths or globs the
story may change. Stage 09 writes the same list to the story's `Blast-Radius` field.
For the list, start from `nu-sdlc codemap impact <path>...`: the paths the change starts in, the files that
import them and their tests, from the repo's import graph (Python and JavaScript/TypeScript only). It is a
suggestion; add what the import graph cannot see.

If a dependency cannot be resolved by an agent (a missing contract, an unanswered business rule):
`nu-sdlc decision defer <US-id> "<question>" --option ... --option ...` and
`nu-sdlc route 08-dependencies <US-id> --note "..."`.
Otherwise `nu-sdlc log 08-dependencies nu-architect <US-id> ok` and proceed to Stage 09.
