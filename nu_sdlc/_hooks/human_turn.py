"""The reply hook: counts one reply of the human for `nu-sdlc interview confirm`.

Claude Code runs it on UserPromptSubmit and after AskUserQuestion, with the event as JSON on
stdin. It counts an answered question, and a prompt a human typed. UserPromptSubmit also fires
for prompts no human typed (a scheduled or looped prompt, a background agent that reports back,
a message of another session), so a prompt that is a command (`/...`) or carries one of the
harness's message tags is not counted. The count tells `confirm` whether the human spoke after
the last answer was recorded.

shortcut: a scheduled prompt in plain words looks like a typed one and is counted; upgrade when
the hook event says who sent the prompt.

It prints nothing (the output of a UserPromptSubmit hook goes into the context), never fails,
and leaves a folder that is not a nu-sdlc product repo alone.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# what the harness wraps around a message that did not come from the keyboard
_MACHINE = re.compile(r"<(?:task-notification|cross-session-message|side-sessions-event|ci-monitor-event|"
                      r"system-reminder)\b|\[SYSTEM NOTIFICATION")


def is_human_reply(event: object) -> bool:
    if not isinstance(event, dict):
        return False
    name = event.get("hook_event_name")
    if name == "PostToolUse":
        return event.get("tool_name") == "AskUserQuestion"
    if name != "UserPromptSubmit":
        return False
    prompt = str(event.get("prompt") or "").strip()
    return bool(prompt) and not prompt.startswith("/") and not _MACHINE.search(prompt)


def main(stdin_text: str | None = None) -> int:
    try:
        from nu_sdlc import artifacts, interview
        text = sys.stdin.read() if stdin_text is None else stdin_text
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
        if is_human_reply(json.loads(text)) and artifacts.state_root(root).is_dir():
            interview.human_turn(root)
    except BaseException:   # a reply must never be held up by this count
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
