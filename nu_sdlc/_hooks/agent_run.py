"""The run hook: records that an agent was started for a story, so a review names a real run.

Claude Code runs it on PreToolUse for the Agent tool (`Task` in earlier versions), with the event
as JSON on stdin: `tool_input.subagent_type` names the agent, `tool_input.prompt` is its task and
`tool_use_id` names the call. For every story or epic id the prompt names, one `info` event under
the reserved name `nu-sdlc` is logged: `agent-run <agent> run=<tool_use_id>`. `nu-sdlc new review`
with config `reviewer_runs` accepts a reviewer only with such a run after the latest request
(reviews.py). `nu-sdlc log` refuses the reserved name, and the guard refuses running this module
by hand.

Limits: the hook runs as the same OS user as the agents, so a process that can write the ledger can
forge the line; the record proves a run of that agent was started on that story, not that it read
the diff. Agent names are `nu-*`-style; of plugin names (`plugin:agent`) only the opt-in workers
nu-developer may start are recorded, for audit, and none of them can satisfy `reviewer_runs`.

It prints nothing, never blocks the call, and leaves a folder that is not a nu-sdlc product repo alone.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

STAGE = "agent-run"
NOTE = re.compile(r"^agent-run (?P<agent>[A-Za-z0-9][A-Za-z0-9._-]{0,63}) run=(?P<run>\S+)$")
_SUBJECT = re.compile(r"\b(?:US|EP)-[0-9A-Z]{12}\b")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _plugin_workers() -> tuple[str, ...]:
    """The opt-in plugin's worker names (`plugin:agent`, hooks.FLOW_WORKERS), recorded as an audit trail
    of what nu-developer started. NOTE does not match a name with `:`, so such a record can never stand
    for a reviewer's run (reviews.py); the workers are no seat and no reviewer."""
    try:
        from nu_sdlc.hooks import FLOW_WORKERS
    except Exception:
        return ()
    return FLOW_WORKERS


def runs(event: object) -> list[tuple[str, str, str]]:
    """(agent, subject id, run id) for each subject an Agent tool call names; [] for anything else."""
    if not isinstance(event, dict) or event.get("tool_name") not in ("Agent", "Task"):
        return []
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return []
    agent = str(tool_input.get("subagent_type") or "general-purpose")
    run = re.sub(r"\s", "", str(event.get("tool_use_id") or "")) or "-"
    if not (_NAME.fullmatch(agent) or agent in _plugin_workers()):
        return []
    subjects = dict.fromkeys(_SUBJECT.findall(str(tool_input.get("prompt") or "")))
    return [(agent, sid, run) for sid in subjects]


def main(stdin_text: str | None = None) -> int:
    try:
        from nu_sdlc import artifacts, memory
        from nu_sdlc.review_facts import AGENT
        text = sys.stdin.read() if stdin_text is None else stdin_text
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
        found = runs(json.loads(text))
        if found and artifacts.state_root(root).is_dir():
            for agent, sid, run in found:
                memory.log_event(root, STAGE, AGENT, sid, "info", note=f"agent-run {agent} run={run}")
    except BaseException:   # an agent's start must never be held up by this record
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
