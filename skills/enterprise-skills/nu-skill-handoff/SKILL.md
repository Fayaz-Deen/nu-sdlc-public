---
name: nu-skill-handoff
description: How a coordinator invokes specialists, the reply fields every specialist returns, and how the coordinator acts on them. Used by every agent that invokes other agents.
---

# nu-skill-handoff

## Applies to
Auto-loads for `nu-prd-creator`, `nu-architect`, `nu-developer`, `nu-qa-reviewer` and `nu-release-agent`. Use it whenever you invoke a specialist or read a specialist's reply.

## Method
1. Put everything the specialist needs in the invocation. It knows nothing else:
   - the ticket id,
   - the story path,
   - the tier,
   - the surface,
   - the paths of the documents to read (FRD, architect output, ADRs, threat model),
   - the open questions.
2. Pass document paths, not summaries of them.
3. Invoke independent specialists in one message so they run in parallel. Invoke a specialist that needs another's result only after that result is back.
4. Read each reply in full. Check it has the reply fields below.
5. Act on `handoff`: if the named agent is in your `Agent(...)` list, invoke it with what it needs. If not, run `python3 -m nu_sdlc decision defer <id> "<question>" --option <a> --option <b>` with the need, so a human answers it. `<id>` is the epic id (`<EP-id>`) at Stages 02 to 05 and the story id after that.
6. Carry every `blocked` into your own output. For a `tier_tighten_to`: if you are `nu-architect` or `nu-qa-reviewer`, run `python3 -m nu_sdlc tier <story-id> <tier> --stage <stage> --by <your agent name>`; otherwise put the `tier_tighten_to` and its reason in your own reply for the agent that invoked you. A tier only tightens.
7. Write your own output file from the replies. Each specialist returns its part in its reply; only you write your output file. Use the Write tool, not a shell heredoc: the hook reads the whole command and refuses one whose text names a protected file.

Reply fields, one line each, every specialist returns all of them (empty when not used):

| Field | Meaning |
|---|---|
| `result` | `pass`, `fail`, `done`, `not-run` or `no-budget` |
| `changed_files` | list of paths changed |
| `findings` | list of problems found, each with location and fix |
| `handoff` | who is needed next and for what |
| `blocked` | what is missing or what failed |
| `tier_tighten_to` | the tier and the reason |
| `breaking` | `true` or `false`, with the reason |

## Checklist
- [ ] The invocation carries ticket id, story path, tier, surface, document paths and open questions.
- [ ] Independent specialists were invoked in one message.
- [ ] Every `handoff` was acted on or deferred.
- [ ] No `blocked` or `tier_tighten_to` was dropped.
- [ ] The next agent can act on the output alone, with no question back.

## Output
The invocation, as a short block:

```
ticket: <id>
story: <path>
tier: <tier>   surface: <list>
read: <path>, <path>
open questions: <list or none>
task: <what to do and which reply fields matter>
```

The reply uses the field table above.

## Do not
- Do not invoke an agent outside your `Agent(...)` list.
- Do not pass a summary where the document path would do.
- Do not drop a `blocked` or `tier_tighten_to` from a reply.
- Do not let a specialist write your output file.
