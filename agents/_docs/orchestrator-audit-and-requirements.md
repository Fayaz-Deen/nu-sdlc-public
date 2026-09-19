# Orchestrator Audit & Enhancement Requirements

Doc-Status: REQ-1/2/3(partial)/5/9/10/11/12 implemented 2026-09-19. See "Implementation log" at the end.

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
has been removed (`faylo/orchestrator.py` deleted, the `run` CLI
subcommand and its `orchestrator` import dropped from `faylo/cli.py`). See
"Implementation log" below.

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


## Additional requirements (approved 2026-09-19, added after comparing against affaan-m/ECC)

The user asked for a structural comparison against ECC (github.com/affaan-m/ECC), a mature
263k-star multi-harness agent-ops project, to find what "autonomous" concretely requires beyond
REQ-1..8. ECC itself runs no daemon either -- its autonomy comes from persistent memory, native
hooks, and a deterministic scanner, not a while-loop. Four items came out of that comparison:

**REQ-9 (P0) Persistent, queryable memory.** An append-only event log survives a session and backs
real cycle-time/rework metrics, replacing the fictional "audit trail" `faylo-engineering-manager.md`
and `faylo-qa-reviewer.md` used to cite.
- WHEN any stage's owning agent starts or finishes work on an artifact, it SHALL call
  `python3 -m faylo log <stage> <agent> <artifact-id> <started|ok|fail|deferred>`.
- WHEN `faylo-engineering-manager` or `faylo-qa-reviewer` reports a metric, it SHALL be sourced from
  `python3 -m faylo history --summary`, never asserted from an unspecified "audit trail".

**REQ-10 (P1) Native Claude Code hooks, not a daemon.** `SessionStart` surfaces current state,
`SessionEnd` records it, `PreToolUse` deterministically blocks the one class of Bash call that would
violate AGENTS.md rule 1 (hand-writing a `Status:`/`Verified:`/`Operator-Signoff:` line).
- WHEN a session starts against this repo, `.claude/settings.json`'s `SessionStart` hook SHALL run
  `faylo status`.
- WHEN a Bash call would write one of the three protected state-line prefixes outside a
  `python3 -m faylo` invocation, the `PreToolUse` hook SHALL block it (exit 2) rather than merely
  documenting that agents shouldn't do this.

**REQ-11 (P1) A deterministic compliance/security scanner, not LLM judgment alone.**
- `faylo scan` (wired into `faylo gate`) SHALL check, at minimum: every agent's declared file
  outputs are covered by a writer tool in its own frontmatter; no hand-written state line exists
  outside a product's `faylo-sdlc/` state root; no common secret pattern appears anywhere in the
  repo outside build artifacts.
- IF `faylo gate` is run, its exit code SHALL reflect a `scan` failure exactly as it reflects any
  other invariant violation.

**REQ-12 (P1) Condition-based failure hand-off, closing the REQ-4 loop concretely.**
- `agents/_contracts/stage-registry.json`'s `triggers` block SHALL name the agent that gets
  re-invoked when a stage's `faylo` command exits non-zero, and the orchestrating skill
  (`faylo-sdlc-workflow`) SHALL read it rather than stalling.
- Stage 13's "feeds back into Stage 01" claim SHALL correspond to a concrete `triggers.on_new_work_item`
  entry, not prose alone.

## Implementation log (2026-09-19)

Completed in this pass:
- `faylo/orchestrator.py` deleted; `faylo/cli.py`'s `run` subcommand and `orchestrator` import removed.
- `faylo/memory.py` added (event log: `log_event`, `read_events`, `cycle_time_by_stage`,
  `rework_rate_by_stage`); `faylo log` / `faylo history [--summary]` CLI verbs added.
- `faylo/scan.py` added (the three checks under REQ-11); `faylo scan` CLI verb added; wired into
  `faylo/gate.py`'s `run()` so `faylo gate` fails on a scan violation.
- `.claude/settings.json` added: `SessionStart` (`faylo status`), `SessionEnd` (`faylo log`
  session event), `PreToolUse` on Bash (`faylo/_hooks/block_handwritten_state.py`, blocks a
  hand-written state-line write with exit code 2, verified against three cases: a blocked write, an
  allowed `python3 -m faylo` invocation, and allowed prose/grep).
- `agents/_contracts/stage-registry.json` gained a `triggers` block (REQ-12); the description field
  now states `specialist_routing`/`triggers` are the single source of truth.
  `skills/enterprise-skills/faylo-sdlc-workflow/SKILL.md` gained a section explaining both.
- REQ-1/REQ-2 fixed on the 5 agent files `faylo scan` found broken:
  `faylo-architect.md`, `faylo-security-architect.md`, `faylo-tech-lead.md` (added the missing
  writer tool; `faylo scan`'s own audit surfaced two more beyond the original 3 found by manual
  review) plus `faylo-accessibility-engineer.md` and `faylo-engineering-manager.md`. Each now also
  cites the specific AGENTS.md rule and `faylo` command it's responsible for, rather than a generic
  "follow AGENTS.md". `faylo-prd-creator.md` gained Bash (needed it for Stage 06 ticket creation,
  had Write already) and an explicit `faylo new` citation.
  `faylo-engineering-manager.md` also had its `## Inputs`/body corrected to cite
  `faylo history --summary` instead of an "audit trail" that didn't exist (REQ-5, now backed by
  REQ-9's ledger).
- New test file `faylo/tests/test_memory_scan.py` (16 tests) including a regression test that
  fails if any `agents/faylo-*.md` in this repo has an Outputs/tools mismatch again.
- `.gitignore` added (`__pycache__/`, `*.pyc`, `.DS_Store`, `.pytest_cache/`) -- these were
  showing as untracked noise in `git status` every session.
- Verified: `python3 -m pytest faylo/tests -q` -> 37 passed. `python3 -m faylo scan` -> PASS.
  `python3 -m faylo gate` -> PASS.

Not done in this pass (tracked as follow-up, not started without explicit approval per this repo's
design-before-code convention):
- README.md still markets `faylo/orchestrator.py`/the Google Antigravity SDK as the primary
  mechanism -- it now describes a deleted file and should be rewritten to describe the native path.
- REQ-6 (Stage 13 -> Stage 01 concrete creation call, beyond the `triggers.on_new_work_item` pointer
  added here), REQ-7 (stage-file vs agent-file conflicts, e.g. `stages/12-release.md` vs
  `faylo-release-agent.md`), REQ-8 (de-duplicating the ~13%-boilerplate CoT/Output-Constraints block
  across all agent files) remain open.
- The remaining ~21 agent files were not individually re-audited beyond what `faylo scan` checks
  (tool/output coverage); a fuller pass against AGENTS.md rule-citation (REQ-2) for every stage-owning
  agent, not just the ones scan caught, is still open.
