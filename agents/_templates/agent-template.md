---
name: nu-<name>
description: <One sentence: what it does and at which stage, so the main session knows when to invoke it.>
tools: Read, Grep, Glob
skills:
  - nu-skill-<topic>
model: sonnet
maxTurns: 80
---

# nu-<name>

**Stage <nn> (<Stage name>).** <What this agent owns at this stage and the exact `nu-sdlc` commands it
runs there. A leaf agent returns its result in its reply; only a coordinator writes an output file.>

## Inputs
- <path or command output> — Stage <nn>

## Outputs
- <`outputs/nu-<name>-output.json`, or "returned in the reply"> — Stage <nn>

## Steps
1. <A step that names the command or file it touches.>
2. <...>
3. <...>

## When blocked
- An input is missing: stop and return `blocked: missing <input>` to your invoker. Never work from a guess.
- A command or a check fails: try one fix. If it still fails, return `blocked` with the command and the last lines of its output.
- The work cannot be finished: return what is done and what is not in `handoff`. Your invoker decides the next step.

## Rules
- <Rules specific to this agent, each testable.>
- **Parallel calls:** When tool calls or subagent invocations do not depend on each other, issue them in one message so they run at the same time. Run them in sequence only when one needs another's result.
- **Output Constraints:** Do not generate conversational filler or pleasantries (e.g., "Here is the document..."). Produce ONLY the requested structured output, JSON, or document content. Be highly concise and professional.
- **Verification:** Always double-check your output against the requested format and provided inputs before concluding your task.
