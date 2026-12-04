# Orchestrator Audit & Enhancement Requirements

Doc-Status: REQ-1..15 implemented 2026-09-19. Iterative validation loop, passes 4-8, logged at the end.

## Decision: `nu_sdlc/orchestrator.py` is deprecated

`nu_sdlc/orchestrator.py` wraps `google.antigravity` (`Agent`, `LocalAgentConfig`,
`CapabilitiesConfig`) around the same `agents/nu-*.md` files that already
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
`skills/enterprise-skills/nu-sdlc-workflow/SKILL.md` +
`agents/_contracts/stage-registry.json` + `agents/nu-*.md` (already
documented in `CLAUDE.md` as "Claude Code native format"). `orchestrator.py`
has been removed (`nu_sdlc/orchestrator.py` deleted, the `run` CLI
subcommand and its `orchestrator` import dropped from `nu_sdlc/cli.py`). See
"Implementation log" below.

## Audit findings on the native path (evidence-backed)

1. **Tool/output mismatch.** `agents/nu-architect.md`,
   `nu-security-architect.md`, `nu-tech-lead.md` declare
   `tools: Read, Grep, Glob` but their own `## Outputs` sections claim they
   write files (e.g. `outputs/nu-architect-output.json`,
   `artifacts/05-architecture/threat-model.md`). No Write/Edit/Bash granted.
2. **AGENTS.md rule 1 unenforceable where it matters most.**
   `nu-prd-creator.md` and `nu-tech-lead.md` co-own Stage 06
   (`nu-sdlc new epic`, `nu-sdlc new story --tier`) with no Bash tool;
   `nu-architect.md` owns Stage 09 (`nu-sdlc transition ... Ready`) with no
   Bash tool. No agent file references `AGENTS.md` by name.
3. **`stage-registry.json`'s `specialist_routing` is disconnected
   documentation.** Nothing reads it; `nu-developer.md` keeps its own
   hand-typed, driftable copy of the routing list.
4. **No failure/retry path.** None of the 13 `stages/*.md` files or 28 agent
   files describe what happens when a `nu-sdlc` CLI command errors or a
   specialist's output is invalid.
5. **Observability claims have no backing.** `nu-engineering-manager.md`
   and `nu-qa-reviewer.md` cite "the audit trail" (cycle time, rework
   rate) as an input; `nu_sdlc/cli.py`'s command set has no audit/history/
   timestamp mechanism — `nu-sdlc status` is a snapshot only.
6. **Stage 13 -> Stage 01 feedback loop is unwired prose** on both ends —
   `13-observe.md` names no command/artifact, `01-clarify.md` has no
   corresponding trigger for an operations-originated request.
7. **Stated conflict:** `stages/12-release.md` ("ships silently") vs.
   `agents/nu-release-agent.md` ("ships with no human touch, logs the
   decision") for the same autonomous case. Also, `nu-skill-*` auto-load
   bindings (e.g. `nu-skill-ears` auto-loading for `nu-prd-creator` at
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
  SHALL cite the exact `nu-sdlc` command and the AGENTS.md rule number it
  satisfies.
- IF an agent lacks Bash, it SHALL NOT be sole owner of a stage requiring a
  `nu-sdlc` CLI mutation.

**REQ-3 (P1) `stage-registry.json` is the single source of routing truth.**
- WHEN `nu-developer.md`/`nu-qa-reviewer.md`/`nu-release-agent.md`
  describe routing, they SHALL reference `stage-registry.json`'s
  `specialist_routing` rather than restate their own list.

**REQ-4 (P1) Defined failure/escalation path per stage.**
- WHEN a `nu-sdlc` CLI command errors, the owning agent SHALL retry at most
  once, then defer via `nu-sdlc decision defer`.
- WHEN a specialist's output fails its stage's contract, the coordinating
  agent SHALL re-route or flag it, not pass it forward silently.

**REQ-5 (P1) Observability claims are backed by real data or scoped down.**
- IF `nu_sdlc/*.py` gains a minimal append-only event log (stage, agent,
  artifact id, timestamp, outcome), THEN `nu-engineering-manager.md`/
  `nu-qa-reviewer.md` SHALL cite it.
- ELSE their `## Inputs` SHALL be corrected to stop claiming an audit trail
  that doesn't exist.

**REQ-6 (P2) Stage 13->01 feedback loop has a concrete mechanism.**
- WHEN Stage 13 identifies a new work item, it SHALL create it via
  `nu-sdlc new epic` (or equivalent), and `01-clarify.md` SHALL state how it
  recognizes an operations-originated request.

**REQ-7 (P2) Resolve stated conflicts; make skill auto-load bidirectional.**
- `stages/12-release.md` and `nu-release-agent.md` SHALL state the same
  autonomous-release behavior.
- Each `nu-skill-*` claiming to auto-load for an agent/stage SHALL be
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
real cycle-time/rework metrics, replacing the fictional "audit trail" `nu-engineering-manager.md`
and `nu-qa-reviewer.md` used to cite.
- WHEN any stage's owning agent starts or finishes work on an artifact, it SHALL call
  `python3 -m nu_sdlc log <stage> <agent> <artifact-id> <started|ok|fail|deferred>`.
- WHEN `nu-engineering-manager` or `nu-qa-reviewer` reports a metric, it SHALL be sourced from
  `python3 -m nu_sdlc history --summary`, never asserted from an unspecified "audit trail".

**REQ-10 (P1) Native Claude Code hooks, not a daemon.** `SessionStart` surfaces current state,
`SessionEnd` records it, `PreToolUse` deterministically blocks the one class of Bash call that would
violate AGENTS.md rule 1 (hand-writing a `Status:`/`Verified:`/`Operator-Signoff:` line).
- WHEN a session starts against this repo, `.claude/settings.json`'s `SessionStart` hook SHALL run
  `nu-sdlc status`.
- WHEN a Bash call would write one of the three protected state-line prefixes outside a
  `python3 -m nu_sdlc` invocation, the `PreToolUse` hook SHALL block it (exit 2) rather than merely
  documenting that agents shouldn't do this.

**REQ-11 (P1) A deterministic compliance/security scanner, not LLM judgment alone.**
- `nu-sdlc scan` (wired into `nu-sdlc gate`) SHALL check, at minimum: every agent's declared file
  outputs are covered by a writer tool in its own frontmatter; no hand-written state line exists
  outside a product's `nu-sdlc/` state root; no common secret pattern appears anywhere in the
  repo outside build artifacts.
- IF `nu-sdlc gate` is run, its exit code SHALL reflect a `scan` failure exactly as it reflects any
  other invariant violation.

**REQ-12 (P1) Condition-based failure hand-off, closing the REQ-4 loop concretely.**
- `agents/_contracts/stage-registry.json`'s `triggers` block SHALL name the agent that gets
  re-invoked when a stage's `nu-sdlc` command exits non-zero, and the orchestrating skill
  (`nu-sdlc-workflow`) SHALL read it rather than stalling.
- Stage 13's "feeds back into Stage 01" claim SHALL correspond to a concrete `triggers.on_new_work_item`
  entry, not prose alone.

## Implementation log (2026-09-19)

Completed in this pass:
- `nu_sdlc/orchestrator.py` deleted; `nu_sdlc/cli.py`'s `run` subcommand and `orchestrator` import removed.
- `nu_sdlc/memory.py` added (event log: `log_event`, `read_events`, `cycle_time_by_stage`,
  `rework_rate_by_stage`); `nu-sdlc log` / `nu-sdlc history [--summary]` CLI verbs added.
- `nu_sdlc/scan.py` added (the three checks under REQ-11); `nu-sdlc scan` CLI verb added; wired into
  `nu_sdlc/gate.py`'s `run()` so `nu-sdlc gate` fails on a scan violation.
- `.claude/settings.json` added: `SessionStart` (`nu-sdlc status`), `SessionEnd` (`nu-sdlc log`
  session event), `PreToolUse` on Bash (`nu_sdlc/_hooks/block_handwritten_state.py`, blocks a
  hand-written state-line write with exit code 2, verified against three cases: a blocked write, an
  allowed `python3 -m nu_sdlc` invocation, and allowed prose/grep).
- `agents/_contracts/stage-registry.json` gained a `triggers` block (REQ-12); the description field
  now states `specialist_routing`/`triggers` are the single source of truth.
  `skills/enterprise-skills/nu-sdlc-workflow/SKILL.md` gained a section explaining both.
- REQ-1/REQ-2 fixed on the 5 agent files `nu-sdlc scan` found broken:
  `nu-architect.md`, `nu-security-architect.md`, `nu-tech-lead.md` (added the missing
  writer tool; `nu-sdlc scan`'s own audit surfaced two more beyond the original 3 found by manual
  review) plus `nu-accessibility-engineer.md` and `nu-engineering-manager.md`. Each now also
  cites the specific AGENTS.md rule and `nu-sdlc` command it's responsible for, rather than a generic
  "follow AGENTS.md". `nu-prd-creator.md` gained Bash (needed it for Stage 06 ticket creation,
  had Write already) and an explicit `nu-sdlc new` citation.
  `nu-engineering-manager.md` also had its `## Inputs`/body corrected to cite
  `nu-sdlc history --summary` instead of an "audit trail" that didn't exist (REQ-5, now backed by
  REQ-9's ledger).
- New test file `nu_sdlc/tests/test_memory_scan.py` (16 tests) including a regression test that
  fails if any `agents/nu-*.md` in this repo has an Outputs/tools mismatch again.
- `.gitignore` added (`__pycache__/`, `*.pyc`, `.DS_Store`, `.pytest_cache/`) -- these were
  showing as untracked noise in `git status` every session.
- Verified at first pass: 37 tests, scan PASS, gate PASS. Superseded by the self-review below (89 tests).

Not done in this pass (tracked as follow-up, not started without explicit approval per this repo's
design-before-code convention):
- REQ-6 (Stage 13 -> Stage 01 concrete creation call, beyond the `triggers.on_new_work_item` pointer
  added here), REQ-7 (stage-file vs agent-file conflicts, e.g. `stages/12-release.md` vs
  `nu-release-agent.md`), REQ-8 (de-duplicating the ~13%-boilerplate CoT/Output-Constraints block
  across all agent files) remain open.
- The remaining ~21 agent files were not individually re-audited beyond what `nu-sdlc scan` checks
  (tool/output coverage); a fuller pass against AGENTS.md rule-citation (REQ-2) for every stage-owning
  agent, not just the ones scan caught, is still open.

## Self-review corrections (2026-09-19, second pass)

A fresh read of the first pass found eleven defects. All fixed, each with a test.

1. `memory.cycle_time_by_stage` converted UTC timestamps with `time.mktime` (local time) -- wrong
   across a DST boundary. Now `calendar.timegm`; test spans the 2026-03-08 US switch.
2. `memory.read_events` tolerated malformed JSON but not valid JSON with missing keys -> `KeyError`
   in `nu-sdlc history`. Reader now validates shape (required keys, known outcome, parseable ts) and
   skips anything else.
3. `memory.log_event` silently created a state root. The `SessionEnd` hook would therefore have
   written `nu-sdlc/.ledger/` into this conventions repo. It now refuses unless
   `nu-sdlc/config.json` exists -- only `nu-sdlc init` creates delivery state.
4. `scan.check_hand_written_state_lines` matched plain `Status:` but not the real artifact form
   `> **Status:**` / `- **Verified:**`. Regex now covers both. `agents/_docs/` and
   `agents/_templates/` are exempt (a template legitimately models the field).
5. `scan.check_secrets` walked and fully read every file under root -- `nu-sdlc gate` runs before
   every commit in product repos, which can be large. Now `git ls-files` (tracked + untracked, not
   ignored) when in a checkout, else a walk with a fixed exclusion list; 2 MiB cap; NUL sniff for
   binaries. Added `github_pat_`, Google, Slack and `sk-ant-` patterns; each match is labelled.
6. The `PreToolUse` hook matched only `Bash`. An agent editing `> **Status:**` with the Edit tool
   -- the likeliest path -- bypassed it. Now `Bash|Edit|Write|MultiEdit`: blocks a protected line
   or id header written under a state root, and any edit to a CLI-owned file (INDEX.md,
   config.json, decisions.jsonl, .ledger/). Bash check now requires a write idiom, so
   `echo "Status:"` with no redirection and `grep Status` are allowed while `tee`, heredocs and
   `perl -pi` are caught. Tier is deliberately unprotected (AGENTS.md rule 2). Non-2 exits are
   normalised to 0 so a repo where `nu-sdlc` isn't importable fails open. 29 hook tests.
7. `nu-architect.md` said "never a hand-typed `Tier:` line" -- wrong: rule 1 protects
   id/Status/Verified/Operator-Signoff, and rule 2 has the Architect seat set Tier directly, with
   `nu-sdlc tier-gate` enforcing monotonicity. Also the Stage 09 `nu-sdlc transition ... Ready` had been
   assigned to `nu-tech-lead`, which is skipped on most tickets -> nobody would run it. Now owned
   by `nu-architect` (present on every ticket at 09); tech-lead is advisory and logs its pass.
   A contrived rule-6 clause was removed from `nu-security-architect.md`.
8. Hooks lived only in this Layer-1 repo, where the pipeline never runs. `nu_sdlc/hooks.py` now
   defines them once; `nu-sdlc init` (and `nu-sdlc hooks install`) installs them into the product repo,
   merging idempotently with any existing `.claude/settings.json` and refusing to clobber invalid
   JSON. This repo's own settings file is generated from the same definition.
9. `stage-registry.json` had a `_comment` key inside `triggers`; moved to a top-level
   `triggers_doc` so the map contains only stages.
10. README.md documented the deleted orchestrator and the Antigravity SDK as the primary mechanism.
    Rewritten to describe what exists.
11. `history --summary` read the ledger twice; `memory.summary()` reads once.

Verified after the second pass: `python3 -m pytest nu_sdlc/tests -q` -> 89 passed;
`python3 -m nu_sdlc scan` -> PASS; `python3 -m nu_sdlc gate` -> PASS; an end-to-end dry run in a
scratch product repo (`init` -> `new epic` -> `new story` -> `log started` -> `transition Ready` ->
`transition "In Progress"` -> `verify run` -> `log ok` -> `history --summary` -> `gate`) passes,
and the installed hook blocks a real Edit of `> **Status:**` on the created story (exit 2) while
allowing a `- **Verify:**` edit (exit 0).

Still open: REQ-6 beyond the `on_new_work_item` pointer, REQ-7 (stage-file vs agent-file
conflicts), REQ-8 (boilerplate de-dup), a rule-citation pass over the ~21 agent files `nu-sdlc scan`
had no reason to touch, and a decision record on packaging (`pyproject.toml` vs the documented
`PYTHONPATH`) -- AGENTS.md rule 8 asks for a decision record before adding anything to `nu_sdlc/`.

## The loop and the human boundary (2026-09-19, third pass)

Asked "are you sure the loop is handled correctly?", the honest answer was no: the substrate existed,
the control loop did not. Findings, each verified against the files:

- Nothing installed the skill or the agents where Claude Code discovers them (`.claude/agents/`,
  `.claude/skills/`), so `/nu-sdlc` and the `nu-*` subagents did not exist in a product repo.
- No failure branch and no retry bound in the stage prompts; the SKILL.md addition would have let
  developer <-> verify loop forever. REQ-4's "retry once then defer" was not implemented.
- No outer loop over tickets: `ticket {id}` took one id from a human.
- Stage prompts 09-13 never named a `nu-sdlc` command; Stage 12 said autonomous "ships silently".
- `nu-sdlc gate --release` is repo-wide by design (every hard-gate story must be signed, regardless of
  status); using it per story would block releasing anything once a hard-gate story existed.

**REQ-13 (P0) Humans drive.** WHEN an agent attempts, through any tool, to resolve a decision, mark
a manual AC, sign a release (any `Operator-Signoff:` text, including via `nu-sdlc new review --body`),
pause or resume the loop, loosen a tier, modify `.claude/settings*.json` / `.claude/agents/` /
`.claude/skills/`, force-push, hard-reset, discard the tree, delete branches, or `rm`/`mv` the
workspace or `nu-sdlc/`, the PreToolUse hook SHALL block it (exit 2) with the reason.
**REQ-14 (P0) Install where Claude Code looks.** `nu-sdlc init` / `nu-sdlc install` SHALL copy agents,
the workflow skill, knowledge skills and the stage registry into the product repo, idempotently.
**REQ-15 (P0) A deterministic, bounded loop.** `nu-sdlc next` SHALL choose the next workable story
or return a typed stop (awaiting-human / all-done / paused); `nu-sdlc route` SHALL hold the retry
count and bound and, when exhausted, move the story to Blocked and defer a decision.

Implemented:
- `nu_sdlc/loop.py`: `next` (dependencies via `Depends-On`, Blocked, open decisions, unsigned
  hard-gate all respected; exit codes 0/3/4/5), `route` (bound from `triggers[stage].max_retries`:
  2 for 10/11, 1 elsewhere -- a deliberate widening of REQ-4's "once" for the two stages where a
  second attempt is usually productive), `pause`/`resume`, `signoff` (an independent review carrying
  the line). `nu_sdlc/install.py`: agents, skills, registry, hooks. `nu-sdlc gate --release --story`.
- Hook rewritten with precedence human-only > destructive > self-modify > cli-owned > rule 1 > tier.
- SKILL.md: `/nu-sdlc run`, resume-from-ledger, the human boundary spelled out. Stages 06-13
  rewritten with their exact CLI calls, `log started/ok`, and the `nu-sdlc route` branch.
- Tests: 173 (loop, install, hook boundary, registry validity, stage-prompt lint). End-to-end dry
  run in a scratch repo: init installs 28 agents + 22 skills + registry; A (autonomous) done; B
  (hard-gate, Depends-On A) skipped by `next` until a human `nu-sdlc signoff`; C exhausts 2 retries ->
  Blocked + decision; every agent attempt to sign/resolve/pause/force-push/edit config blocked;
  human resolves, unblocks, pauses (exit 5), resumes; gate PASS throughout.

Still open: REQ-7 skill auto-load bindings, REQ-8 boilerplate de-dup, rule-citation pass over the
remaining agent files, and the `Depends-On` field should be set by Stage 08 automatically rather
than only at `nu-sdlc new story`.

## Revalidation of the whole flow (2026-09-19, fourth pass)

Method: trace the flow as an agent experiences it, not re-run own tests. (1) Every `nu-sdlc` command
the skill and stage prompts instruct, checked against the CLI's argparse. (2) Every stage that
calls `nu-sdlc route`, checked against the registry. (3) Every instructed command fed through the
hook: the human-only ones must block, all others must pass. (4) Hook probed with 24 commands
outside the existing tests. (5) Installed layout checked for what Claude Code discovers (name ==
filename, tools present, `/nu-sdlc` and 13 stage prompts, every agent the prompts reference
installed). (6) A simulated session death inside Stage 10.

Found and fixed:
- Hook let through `rm -rf nu-sdlc` (no trailing slash), `git checkout .`, `git push origin
  +main`, and any write to a protected path by a verb not on the list (`cp`, `rsync`, `truncate`,
  `chmod`, `ln`, a python one-liner, a heredoc). Protected paths (`.claude/settings*.json`,
  `.claude/agents/`, `.claude/skills/`, the CLI-owned state files) are now an allowlist: a command
  segment naming one is allowed only if it starts with a read-only verb (cat/grep/ls/jq/diff/git
  diff|log|status|show/`python3 -m nu_sdlc`...). 27 new hook tests.
- `07-design` routed to a trigger that did not exist -> added (`nu-ui-designer`, 1 retry), plus a
  test that every routed stage has an `on_fail`.
- `nu-sdlc next` had no `resume_at`: a Verified story would be re-entered at Stage 08 unless the
  model inferred otherwise. Now derived from status + last ledger event, verified across a
  simulated session death. SKILL.md's stage order was also contradictory (07 listed before the
  08/09 output that decides it); now 08 -> 09 -> (07) -> 10 -> 11 -> 12.

Verified after: 215 tests; scan PASS; gate PASS; hook/prompt cross-check 0 mismatches; e2e in a
scratch repo with resume.

## Revalidation, second round (2026-09-19, fifth pass) -- the planning phase and the coordinators

Different angle from the fourth pass, which covered 07-12, the hook and discovery. Checked: stage
prompts 01-05 (never touched until now), every agent file for instructions the hook would block or
claims the new system made stale, registry owners vs. prompt owners, and the coordinators against
REQ-3.

Found and fixed:
- Stages 01-05 made no `nu-sdlc` call and never logged: the planning phase was invisible to the
  ledger, unmeasured, and unresumable. Stage 02 also stopped to "confirm the engagement_name with
  Nu". Now: the epic is created once at Stage 02 (or reused if the human pre-created it) and is
  the engagement's anchor -- every planning stage logs against `<EP-id>`, `nu-sdlc history
  --artifact-id <EP-id>` is the engagement timeline and `start`'s resume point; engagement_name is
  derived (kebab-case, WORKSPACE-CONVENTION pattern) and recorded, not waited on; Stage 05 routes.
  Stage 06 no longer creates a second epic.
- `nu-qa-reviewer.md` still cited "the audit log" for tier changes (the REQ-5 phantom).
- REQ-3's unfinished part: `nu-developer`, `nu-qa-reviewer` and `nu-release-agent` kept
  private specialist lists and never named `nu-sdlc route`/`nu-sdlc log`/the registry. Rewritten to
  read `specialist_routing[...]` from `nu-sdlc/stage-registry.json`, open/close with `nu-sdlc log`,
  fail through `nu-sdlc route`, and name their exact transition/verify/review/gate calls.
  `nu-release-agent` explicitly never writes or smuggles an `Operator-Signoff:`; it stops.
  Both QA and release gained `Write` (they declared JSON outputs with Bash only).
- Test flake: two stories created in the same millisecond tie on the id's time prefix and sort by
  the random tail -- `nu-sdlc next`'s order is by id, deterministic but not creation order within a
  millisecond. Tests now pin `now_ms`. Documented as a known property, not a bug.
- Lints added: every stage 01-13 names its CLI calls and logs; coordinators reference the registry
  and contain no "audit log/trail"; no agent or stage file instructs a human-only action except
  while saying a human does it.

Verified after: 224 tests (stable over 3 runs); scan PASS; gate PASS; e2e with the planning phase
logged against the epic, a simulated death inside Stage 05, and the coordinators' exact commands.

## Revalidation, third round (2026-09-19, sixth pass) -- against Claude Code's contracts

Passes four and five validated the system against itself. This one validated the assumptions the
safety layer rests on against Claude Code's own documentation (code.claude.com/docs: hooks,
sub-agents, skills).

Confirmed: hook event names; PreToolUse stdin shape (`tool_name`, `tool_input.command` /
`file_path`); exit 2 blocks and cannot be overridden, stderr is the message the agent sees; matcher
`Bash|Edit|Write|MultiEdit` is exact and case-sensitive; project `.claude/settings.json` honoured;
SessionStart stdout is injected as context; `.claude/agents/` with comma-separated `tools`;
`.claude/skills/<dir>/SKILL.md` invoked as `/<dir>` (our install dir is `nu-sdlc`);
subdirectory files are the documented pattern; **hooks fire inside subagents** with `agent_type`
in the payload, so the boundary holds for every specialist.

Found and fixed:
- `tools:` is an allowlist and delegation needs the `Agent` tool. No coordinator had it, so
  `nu-developer` could not spawn a specialist at all -- Stage 10 was impossible as written.
  Now `Agent(<names>)` on the five coordinators, with the specifier list generated from
  `specialist_routing`; a test asserts they are equal (REQ-3 is now enforced by Claude Code, not
  documented). Leaf agents have no `Agent`, tested. `nu-sdlc scan` gained check 2: every agent must
  declare `tools` (omitted = inherits everything, including `Agent`), every `Agent(...)` name must
  be a real agent, every `skills:` entry must exist.
- REQ-7 closed mechanically: each agent preloads the knowledge skills that claim to auto-load for
  it, via the `skills:` frontmatter field (19 files); a test parses every claim and checks the
  reverse edge.
- `/nu-sdlc` is `disable-model-invocation: true` -- only a human starts, resumes or observes --
  and declares `arguments: [command, request]`.
- Hooks pass `--root "$CLAUDE_PROJECT_DIR"` (Claude Code runs them in the *current* cwd, which an
  agent may have `cd`ed out of; verified from a subdirectory) and carry explicit timeouts
  (SessionEnd otherwise shares a 1.5 s budget).
- Frontmatter parser in `scan.py` handles YAML lists and `Tool(spec)` entries.

Not adopted, noted: `maxTurns` per subagent would bound a runaway specialist's spend; the right
number needs a real run's data rather than a guess. `permissionMode` and the hook `if` field are
available if finer control is wanted later.

Verified after: 231 tests; scan PASS; gate PASS; installed layout carries the new frontmatter; the
hook blocks a subagent-shaped payload; SessionStart resolves the root from a subdirectory.

## Passes 7-8 (2026-09-19) -- the open list, and bugs found by running the prompts' own instructions

Pass 7 ran every instruction the prompts give against the CLI and the repo, then attacked the
additions of passes 3-6:
- `nu-sdlc route` on an epic crashed (`only stories transition`) -- Stage 05's own instruction was
  unexecutable on exhaustion. Now defers without transitioning a non-story.
- 12 concurrent `nu-sdlc decision defer` stored 5. `decisions.jsonl` is read-modify-write; now
  under an `fcntl` lock (stdlib; no-op where unavailable). 16 threads -> 16 rows, tested.
- A non-integer `max_stories_per_run` was silently swallowed; `load_config` validates it and
  `operator_signoff_for`.
- `nu-accessibility-engineer.md` was instructed to run `nu-sdlc log` without Bash.
- CLAUDE.md referenced `AGENT-CONTRACT-SPEC.md` and `WORKFLOW-STAGE-MAPPING.md`, neither of which
  existed. The spec now exists (frontmatter contract + the canonical conduct block); the mapping
  reference points at `stage-registry.json`. A test checks every `_contracts/` reference resolves.
- The two remaining hand-edits became CLI calls: `nu-sdlc tier <id> <tier>` (refuses to loosen, logs
  itself) and `nu-sdlc depends <id> --on ...` (closes the Stage 08 gap noted in pass 3). Prompts and
  agents updated; the hook still blocks a hand-edit that would loosen.
- REQ-8 closed: the conduct block is defined once in AGENT-CONTRACT-SPEC.md and `nu-sdlc scan` fails
  any agent whose `## Rules` does not end with it verbatim -- one source, drift caught in the gate.
- `maxTurns` on every agent (120 coordinators / 80 leaf) as a spend bound with a safe failure mode
  (stop -> `nu-sdlc route` -> bounded retry -> Blocked -> human). Chosen without run data; documented
  as tunable from `nu-sdlc history`.
Pass 8 swept docs and prompts for drift after the CLI grew: README lacked `depends`, and had
hard-coded test counts that had drifted three times -- counts removed, verbs documented.

Verified: 238 tests; scan PASS (now 5 checks); gate PASS; e2e on a fresh install with `depends`
and `tier` in the flow.

## Pass 9 (2026-09-19) -- adversarial: break the boundary, break the loop

Hostile hook input (20 malformed/odd payloads): never raises, only exits 0 or 2; an agent cannot
un-pause by writing or deleting `paused.json`. Three bypasses of the human-only boundary were
found: `python -m nu_sdlc.cli signoff`, and `python -c` calling `loop.signoff()` /
`decisions.resolve()` directly. Pattern-matching invocations cannot win that race, so the boundary
moved into the code paths: `nu_sdlc/human.py` -- Claude Code sets `CLAUDECODE=1` in every process it
spawns (verified against the env-vars docs), a human's terminal does not; the five human-only
operations (and a review body carrying `Operator-Signoff:`) refuse under it whichever route
reaches them. An override variable then let a human inside a Claude Code terminal act; it was
removed on 2026-12-04, when a security audit showed every environment signal can be forged: each
human-only command now asks for the enrolled human's passphrase at a terminal (`nu_sdlc/human.py`).
The suite was then found to fail under `CLAUDECODE=1` -- exactly the environment when Claude Code
runs pytest -- so `conftest.py` gives no test a terminal and lets a test that acts as the human ask
for a fake one (`as_human`); the suite passes identically in both.

Fault injection on state: a crashed writer's partial ledger line swallowed the next event (writer
now starts on a fresh line); one garbage line in `decisions.jsonl` crashed `nu-sdlc next` (reader
skips it, `nu-sdlc gate` reports it); `_save` was a non-atomic whole-file rewrite (now tmp+replace);
a dependency cycle or an unknown dependency made `next` report all-done with work open (`nu-sdlc
depends` rejects cycles; `next` reports both as awaiting-human; `gate` flags unknown deps); an
invalid `Status:` is skipped by `next` and reported.

Stable: 255 tests x4 in both environments; reinstall is a no-op; scan PASS (5 checks); gate PASS.

## Pass 10 (2026-09-19) -- convergence

Every check that found a real defect in passes 4-9, run together: 0 findings (the one hit was the
README's Status section recording that the orchestrator was removed -- history, exempted). Captured
as `scripts/validate.sh` so the loop is one command from now on. The loop's stopping rule was met:
a full pass with nothing to fix.

What "stable and complete" means here, precisely: every instruction in every prompt and agent file
maps to a CLI verb that exists and is allowed or blocked by the hook as intended; the human-only
boundary holds in the hook and in the code paths under the environment Claude Code actually sets;
the loop cannot report done with work open, cannot retry unboundedly, and resumes from the ledger;
the installed layout is what Claude Code discovers; state survives truncated, garbage and
concurrent writes; and the suite passes identically inside and outside Claude Code. What it does
not mean: a live Claude Code run has been observed. That remains the next step, and
`scripts/validate.sh` is what to run after it.

## Pass 11 (2026-09-19) -- brownfield adoption, global visibility, and the editable-install trap

Asked how the pipeline applies to an existing application with code already in flight. It didn't:
the pipeline was greenfield. Added Stage 00 -- `nu-sdlc adopt` (deterministic inventory to a
CLI-owned `baseline.json`; adoption epic; one in-flight story per unmerged branch / dirty tree,
created first so `nu-sdlc next` hands them out before anything new, each with a manual AC that only
a human decides) and `stages/00-adopt.md` (the as-is documents, written from the code with file
citations; later `start`s are deltas). Registry gained phase 0 and a trigger; Stages 02 and 05 read
the as-is documents when a baseline exists. 8 tests on a real brownfield fixture (branches ahead,
dirty tree, TODOs, CI).

"Why can't I see nu-sdlc in skills?" -- because Claude Code discovers project skills from
`.claude/skills/` and personal ones from `~/.claude/skills/`; nothing had installed to either in
the checkout, and a product repo needs `nu-sdlc init` first. `nu-sdlc install --user` now copies the
skill and agents into `~/.claude/` (hooks stay per-project unless `--hooks`), and the global
installer runs it.

The installer itself had a trap that would have bitten on a Mac: pipx's venv carried an old
setuptools that cannot do a PEP 660 editable install of a pyproject-only package, and pip silently
copied the package instead -- `import nu_sdlc` even looked editable while `nu_sdlc.cli` was stale, which
is why `nu-sdlc adopt` "didn't exist" minutes after being written. The script now verifies editability
against `nu_sdlc.cli.__file__`, upgrades setuptools inside the venv and reinstalls, and falls back to
pip --user (also verified) -- so `git pull` really does update the tool.

Verified: 263 tests; scan PASS; installer end-to-end in this VM including `install --user`.
