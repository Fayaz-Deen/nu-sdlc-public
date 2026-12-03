"""The human-only boundary, enforced in the code paths themselves.

Claude Code sets CLAUDECODE=1 in every subprocess it spawns -- the Bash tool,
hook commands, subagents' tool calls (docs: env-vars). A human's own terminal
does not have it. So the seven human-only operations refuse under that
variable, whichever route reaches them: `nu-sdlc signoff`, `python -m
nu_sdlc.cli signoff`, `python3 -c "from nu_sdlc import loop; loop.signoff(...)"`,
a script, or an Edit of a file the CLI owns. The PreToolUse hook remains as
the first line (it blocks with an explanation before anything runs); this is
the line that holds when the hook is bypassed or misconfigured.

Override, deliberately loud: a human who really is driving from inside a
Claude Code terminal sets NU_SDLC_HUMAN=<their name>. It is recorded in the
ledger with the action, so an agent that sets it leaves its fingerprint.
"""

from __future__ import annotations

import os

HUMAN_ONLY = ("decision resolve", "verify mark", "signoff", "pause", "resume", "profile set", "pr open")


def inside_agent() -> bool:
    return os.environ.get("CLAUDECODE") == "1" and not os.environ.get("NU_SDLC_HUMAN")


def override_name() -> str | None:
    return os.environ.get("NU_SDLC_HUMAN") or None


def require_human(action: str) -> None:
    if inside_agent():
        raise SystemExit(
            f"`nu-sdlc {action}` is a human-only action and this process was spawned by Claude Code "
            "(CLAUDECODE=1). Run it from your own terminal. An agent that hits this should "
            "`nu-sdlc decision defer` and continue on other work. (A human driving from inside a "
            "Claude Code terminal may set NU_SDLC_HUMAN=<name>; it is recorded in the ledger.)"
        )
