"""The human-only boundary, enforced in the code paths themselves.

Claude Code sets CLAUDECODE=1 in every subprocess it spawns -- the Bash tool,
hook commands, subagents' tool calls (docs: env-vars). A human's own terminal
does not have it. So the five human-only operations refuse under that
variable, whichever route reaches them: `faylo signoff`, `python -m
faylo.cli signoff`, `python3 -c "from faylo import loop; loop.signoff(...)"`,
a script, or an Edit of a file the CLI owns. The PreToolUse hook remains as
the first line (it blocks with an explanation before anything runs); this is
the line that holds when the hook is bypassed or misconfigured.

Override, deliberately loud: a human who really is driving from inside a
Claude Code terminal sets FAYLO_HUMAN=<their name>. It is recorded in the
ledger with the action, so an agent that sets it leaves its fingerprint.
"""

from __future__ import annotations

import os

HUMAN_ONLY = ("decision resolve", "verify mark", "signoff", "pause", "resume")


def inside_agent() -> bool:
    return os.environ.get("CLAUDECODE") == "1" and not os.environ.get("FAYLO_HUMAN")


def override_name() -> str | None:
    return os.environ.get("FAYLO_HUMAN") or None


def require_human(action: str) -> None:
    if inside_agent():
        raise SystemExit(
            f"`faylo {action}` is a human-only action and this process was spawned by Claude Code "
            "(CLAUDECODE=1). Run it from your own terminal. An agent that hits this should "
            "`faylo decision defer` and continue on other work. (A human driving from inside a "
            "Claude Code terminal may set FAYLO_HUMAN=<name>; it is recorded in the ledger.)"
        )
