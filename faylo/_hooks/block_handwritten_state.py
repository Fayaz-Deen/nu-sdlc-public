"""PreToolUse hook (Bash matcher): a deterministic backstop for AGENTS.md
rule 1 -- Status:/Verified:/Operator-Signoff: lines are written only by
`python3 -m faylo`, never by hand.

Claude Code invokes this as a module (`python3 -m faylo._hooks.block_handwritten_state`)
before a Bash tool call, feeding the tool-call JSON on stdin. Exit code 2
blocks the call and surfaces stderr to the agent as the reason; exit 0
allows it. This only looks for a shell idiom that would WRITE one of the
three lines (echo/printf/sed/heredoc-into-a-file) -- it does not object to
the words appearing in prose, a grep, or a `python3 -m faylo` invocation
itself, so normal agent narration and the CLI's own writes are unaffected.
"""

from __future__ import annotations

import json
import re
import sys

_WRITE_PATTERN = re.compile(
    r"(echo|printf|sed\s+-i|cat\s*>>?).{0,120}(Status|Verified|Operator-Signoff):",
    re.IGNORECASE | re.DOTALL,
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    command = payload.get("tool_input", {}).get("command", "")
    if not command:
        return 0
    if "python3 -m faylo" in command or "python -m faylo" in command:
        return 0
    if _WRITE_PATTERN.search(command):
        sys.stderr.write(
            "AGENTS.md rule 1: Status:/Verified:/Operator-Signoff: lines are "
            "written only by `python3 -m faylo` (transition/verify/gate), "
            "never by hand. Use the CLI instead of editing this line directly.\n"
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
