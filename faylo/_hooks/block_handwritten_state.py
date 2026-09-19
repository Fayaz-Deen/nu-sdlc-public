"""PreToolUse hook: a deterministic backstop for AGENTS.md rule 1 --
ids, Status:, Verified: and Operator-Signoff: lines are written only by
`python3 -m faylo`, never by hand -- and for the CLI-owned files under a
product's faylo-sdlc/ state root (INDEX.md, config.json, decisions.jsonl,
.ledger/), which no agent edits directly.

Claude Code runs this before a Bash, Edit, Write or MultiEdit call
(matcher "Bash|Edit|Write|MultiEdit" in .claude/settings.json), passing
the tool-call JSON on stdin. Exit 2 blocks the call and surfaces stderr to
the agent as the reason; exit 0 allows it. Anything unexpected -- unknown
tool, unreadable payload -- allows, so the hook fails open rather than
wedging a session.

What is blocked, and only this:

  Bash      a command that both (a) mentions a protected line or an
            artifact id header and (b) contains a write idiom
            (>, >>, tee, sed -i, perl -pi), unless it invokes the faylo CLI
            itself. `grep Status`, `cat story.md` and `echo` with no
            redirection are untouched.
  Edit /    any write to a CLI-owned file under a state root; or, under
  Write /   epics/ stories/ reviews/, new content that carries a protected
  MultiEdit line or an id header. Everything else in those files -- the
            story body, `Verify:` lines (author-written by design) -- is
            allowed. Files outside a state root are never blocked here;
            `faylo scan` covers the conventions repo.

Tier is deliberately not protected: AGENTS.md rule 2 has the Architect
seat set `> **Tier:**` directly, and `faylo tier-gate` enforces that it
only tightens.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath

STATE_DIR = "faylo-sdlc"
_ARTIFACT_DIRS = {"epics", "stories", "reviews"}
_CLI_OWNED_DIRS = {".ledger"}
_CLI_OWNED_FILES = {"INDEX.md", "config.json", "decisions.jsonl"}

_PROTECTED = re.compile(r"(?:\*\*)?(Status|Verified|Operator-Signoff):(?:\*\*)?")
_ID_HEADER = re.compile(r"#\s*(EP|US|RV)-[0-9A-Z]{12}:")
_WRITE_IDIOM = re.compile(r"(?<![0-9&<])>{1,2}(?!&)|\btee\b|\bsed\s+(?:-\w*i|--in-place)|\bperl\s+-\w*i")
_FAYLO_CLI = re.compile(r"python3?\s+-m\s+faylo\b")

REASON_RULE_1 = (
    "AGENTS.md rule 1: ids, Status:, Verified: and Operator-Signoff: lines are written only by "
    "`python3 -m faylo` (new / transition / verify / gate), never by hand. Use the CLI."
)
REASON_CLI_OWNED = (
    "This file under faylo-sdlc/ is owned by the faylo CLI (INDEX.md, config.json, decisions.jsonl, "
    ".ledger/). Use `python3 -m faylo index` / `decision` / `log` instead of editing it directly."
)


def _state_root_relation(file_path: str) -> tuple[str, PurePath | None]:
    """Returns ('cli-owned' | 'artifact' | 'outside', relative-path-within-root)."""
    parts = PurePath(file_path).parts
    for i in range(len(parts) - 2, -1, -1):  # last occurrence wins: this repo is itself named faylo-sdlc
        if parts[i] != STATE_DIR:
            continue
        rest = parts[i + 1:]
        if not rest:
            return "outside", None
        if rest[0] in _CLI_OWNED_DIRS or (len(rest) == 1 and rest[0] in _CLI_OWNED_FILES):
            return "cli-owned", PurePath(*rest)
        if rest[0] in _ARTIFACT_DIRS and len(rest) >= 2:
            return "artifact", PurePath(*rest)
        return "outside", None
    return "outside", None


def _carries_protected(text: str) -> bool:
    return bool(_PROTECTED.search(text) or _ID_HEADER.search(text))


def decide(payload: dict) -> tuple[int, str]:
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        return 0, ""

    if tool == "Bash":
        cmd = inp.get("command") or ""
        if not cmd or _FAYLO_CLI.search(cmd):
            return 0, ""
        if _carries_protected(cmd) and _WRITE_IDIOM.search(cmd):
            return 2, REASON_RULE_1
        return 0, ""

    if tool in ("Edit", "Write", "MultiEdit"):
        relation, _ = _state_root_relation(inp.get("file_path") or "")
        if relation == "outside":
            return 0, ""
        if relation == "cli-owned":
            return 2, REASON_CLI_OWNED
        if tool == "Write":
            new_text = inp.get("content") or ""
        elif tool == "Edit":
            new_text = inp.get("new_string") or ""
        else:
            new_text = "\n".join((e or {}).get("new_string") or "" for e in inp.get("edits") or [])
        if _carries_protected(new_text):
            return 2, REASON_RULE_1
        return 0, ""

    return 0, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError, OSError):
        return 0
    if not isinstance(payload, dict):
        return 0
    rc, reason = decide(payload)
    if rc == 2:
        sys.stderr.write(reason + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
