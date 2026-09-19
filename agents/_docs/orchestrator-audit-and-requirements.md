# Orchestrator Audit & Enhancement Requirements

Status: Requirements approved 2026-09-19. Design phase next.

## Decision: `faylo/orchestrator.py` is deprecated

`faylo/orchestrator.py` wraps `google.antigravity` (`Agent`, `LocalAgentConfig`,
`CapabilitiesConfig`) around the same `agents/faylo-*.md` files that already
power the Claude-Code-native path below. It does not work, and is not the
system being invested in going forward. Confirmed against the real SDK
(`google-antigravity` 0.1.17, installed and imported directly for this audit):

1. `orchestrator.py:9` — `from google.antigravity import Agent, LocalAgentConfig,
   types, agent_tool` raises `ImportError: cannot import name 'agent_tool'`.
   `agent_tool` does not exist anywhere in the package. Because it's one
   import statement, `Agent`/`LocalAgentConfig`/`types` are nulled out too,
   and the module silently falls into its "SDK not installed" branch even
   when the SDK is installed. This file has never run successfully.
2. `orchestrator.py:76-90` — the root `CapabilitiesConfig` sets an explicit
   `enabled_tools` allowlist that omits `BuiltinTools.START_SUBAGENT` while
   also setting `max_subagent_depth=3` and `allowed_subagents=[...]`. The
   SDK's own validator (`types.py:567-575`) rejects that combination:
   *"max_subagent_depth cannot be configured when subagents are disabled
   ... START_SUBAGENT not enabled."* Construction raises `ValidationError`.
3. `orchestrator.py:16-24,56-57,82-83` — `read_shared_memory`/
   `write_shared_memory` are placed in `enabled_tools`, typed
   `list[BuiltinTools]`. Custom callables belong in the separate
   `tools: list[Callable | str]` field (`AgentConfig`/`SubagentConfig`).
4. `orchestrator.py:29-58` — `_load_subagents` extracts only the one-line
   `description:` frontmatter value from each agent file and discards the
   entire body. `SubagentConfig.system_instructions` exists for exactly
   this and is never populated — the 26 personas would never reach the
   model even if 1-3 were fixed.

The real orchestration system is the Claude-Code-native path:
`skills/enterprise-skills/faylo-sdlc-workflow/SKILL.md` +
`agents/_contracts/stage-registry.json` + `agents/faylo-*.md` (already
documented in `CLAUDE.md` as "Claude Code native format"). `orchestrator.py`
should be removed or clearly marked experimental/dead in a follow-up task;
no code changes are made in this doc.

## Audit findings on the native path (evidence-backed)

1. **Tool/output mismatch.** `agents/faylo-architect.md`,
   `faylo-security-architect.md`, `faylo-tech-lead.md` declare
   `tools: Read, Grep, Glob` but their own `## Outputs` sections claim they
   write files (e.g. `outputs/faylo-architect-output.json`,
   `artifacts/05-architecture/threat-model.md`). No Write/Edit/Bash granted.
2. **AGENTS.md rule 1 unenforceable where it matters most.**
   `faylo-prd-creator.md` and `faylo-tech-lead.md` co-own Stage 06
   (`faylo new epic`, `faylo new story --tier`) with no Bash tool;
   `faylo-architect.md` owns Stage 09 (`faylo transition ... Ready`) with no
   Bash tool. No agent file references `AGENTS.md` by name.
3. **`stage-registry.json`'s `specialist_routing` is disconnected
   documentation.** Nothing reads it; `faylo-developer.md` keeps its own
   hand-typed, driftable copy of the routing list.
4. **No failure/retry path.** None of the 13 `stages/*.md` files or 28 agent
   files describe what happens when a `faylo` CLI command errors or a
   specialist's output is invalid.
5. **Observability claims have no backing.** `faylo-engineering-manager.md`
   and `faylo-qa-reviewer.md` cite "the audit trail" (cycle time, rework
   rate) as an input; `faylo/cli.py`'s command set has no audit/history/
   timestamp mechanism — `faylo status` is a snapshot only.
6. **Stage 13 -> Stage 01 feedback loop is unwired prose** on both ends —
   `13-observe.md` names no command/artifact, `01-clarify.md` has no
   corresponding trigger for an operations-originated request.
7. **Stated conflict:** `stages/12-release.md` ("ships silently") vs.
   `agents/faylo-release-agent.md` ("ships with no human touch, logs the
   decision") for the same autonomous case. Also, `faylo-skill-*` auto-load
   bindings (e.g. `faylo-skill-ears` auto-loading for `faylo-prd-creator` at
   Stage 03) are asserted only from the skill side, never referenced back.
8. **~13% boilerplate duplication.** An identical Chain-of-Thought /
   Output-Constraints / Verification block is copy-pasted across all 28
   agent files with no task-specific content.

## Requirements (approved, EARS-style acceptance criteria)

**REQ-1 (P0) Tool grants must match declared responsibilities.**
- WHEN an agent's `## Outputs` names a file path, its frontmatter SHALL
  include a tool capable of writing it (Write, Edit, or Bash).
- IF an agent is read-only by design, its `## Outputs` SHALL describe a
  decision/return value, not a file path.

**REQ-2 (P0) AGENTS.md rules enforced at point of use.**
- WHEN an agent's stage requires a state mutation, that agent's `## Rules`
  SHALL cite the exact `faylo` command and the AGENTS.md rule number it
  satisfies.
- IF an agent lacks Bash, it SHALL NOT be sole owner of a stage requiring a
  `faylo` CLI mutation.

**REQ-3 (P1) `stage-registry.json` is the single source of routing truth.**
- WHEN `faylo-developer.md`/`faylo-qa-reviewer.md`/`faylo-release-agent.md`
  describe routing, they SHALL reference `stage-registry.json`'s
  `specialist_routing` rather than restate their own list.

**REQ-4 (P1) Defined failure/escalation path per stage.**
- WHEN a `faylo` CLI command errors, the owning agent SHALL retry at most
  once, then defer via `faylo decision defer`.
- WHEN a specialist's output fails its stage's contract, the coordinating
  agent SHALL re-route or flag it, not pass it forward silently.

**REQ-5 (P1) Observability claims are backed by real data or scoped down.**
- IF `faylo/*.py` gains a minimal append-only event log (stage, agent,
  artifact id, timestamp, outcome), THEN `faylo-engineering-manager.md`/
  `faylo-qa-reviewer.md` SHALL cite it.
- ELSE their `## Inputs` SHALL be corrected to stop claiming an audit trail
  that doesn't exist.

**REQ-6 (P2) Stage 13->01 feedback loop has a concrete mechanism.**
- WHEN Stage 13 identifies a new work item, it SHALL create it via
  `faylo new epic` (or equivalent), and `01-clarify.md` SHALL state how it
  recognizes an operations-originated request.

**REQ-7 (P2) Resolve stated conflicts; make skill auto-load bidirectional.**
- `stages/12-release.md` and `faylo-release-agent.md` SHALL state the same
  autonomous-release behavior.
- Each `faylo-skill-*` claiming to auto-load for an agent/stage SHALL be
  referenced from that agent/stage file.

**REQ-8 (P3) De-duplicate per-agent boilerplate.**
- The repeated CoT/Output-Constraints/Verification block SHALL move to one
  shared reference that agent files point to, rather than 28 verbatim
  copies.

Priority order for implementation: REQ-1/2, then REQ-3/4/5, then REQ-6/7/8.
