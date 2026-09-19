"""PreToolUse hook: the line between the system doing the work and the human
driving. Deterministic, tested, fails open.

Claude Code runs this before a Bash, Edit, Write or MultiEdit call (matcher
"Bash|Edit|Write|MultiEdit" in .claude/settings.json) with the tool-call
JSON on stdin. Exit 2 blocks the call and surfaces stderr to the agent as
the reason; exit 0 allows it. Unknown tool or unreadable payload -> allow.

Blocked, in order of precedence:

  human-only     Anything only a human may do, whichever tool carries it:
                 `faylo decision resolve`, `faylo verify mark`,
                 `faylo signoff`, `faylo pause`, `faylo resume`, and any
                 text writing an `Operator-Signoff:` line -- including via
                 `faylo new review --body`. The human runs these in a
                 terminal, not through an agent. (AGENTS.md rules 5, 7.)
  destructive    `git push --force`, `git reset --hard`, `git checkout -- .`,
                 `git restore .`, `git clean -f`, `git branch -D`, `rm -r`
                 of / ~ . or anything under faylo-sdlc/, `mv` of anything
                 under faylo-sdlc/.
  self-modify    Writes to .claude/settings*.json, .claude/agents/,
                 .claude/skills/ -- an agent may not change its own hooks,
                 definitions or skills. Those are edited in the faylo-sdlc
                 checkout and re-installed.
  cli-owned      Writes to INDEX.md, config.json, decisions.jsonl,
                 stage-registry.json or .ledger/ under a state root, by any
                 tool. (config.json holds operator_signoff_for.)
  rule 1         Under epics/ stories/ reviews/: new content carrying a
                 `Status:` / `Verified:` / `Operator-Signoff:` line (plain or
                 `**bold**`) or an artifact id header. For Bash, only when a
                 write idiom is present; `python3 -m faylo ...` is exempt.
  tier           An Edit that changes `> **Tier:**` to a looser tier
                 (AGENTS.md rule 2: tier only tightens). Tightening is
                 allowed -- the Architect seat sets Tier by hand.

Everything else is allowed: story bodies, `Verify:` lines, code, docs,
reads of any kind.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath

STATE_DIR = "faylo-sdlc"
_ARTIFACT_DIRS = {"epics", "stories", "reviews"}
_CLI_OWNED_DIRS = {".ledger"}
_CLI_OWNED_FILES = {"INDEX.md", "config.json", "decisions.jsonl", "stage-registry.json"}
_TIER_ORDER = {"autonomous": 0, "async-review": 1, "hard-gate": 2}

_PROTECTED = re.compile(r"(?:\*\*)?(Status|Verified|Operator-Signoff):(?:\*\*)?")
_SIGNOFF = re.compile(r"Operator-Signoff:")
_ID_HEADER = re.compile(r"#\s*(EP|US|RV)-[0-9A-Z]{12}:")
_TIER_LINE = re.compile(r"\*\*Tier:\*\*\s*([a-z-]+)")
_WRITE_IDIOM = re.compile(r"(?<![0-9&<])>{1,2}(?!&)|\btee\b|\bsed\s+(?:-\w*i|--in-place)|\bperl\s+-\w*i")
_FAYLO_CLI = re.compile(r"python3?\s+-m\s+faylo\b|(?:^|[;&|]\s*|\s)faylo\s+\w")
_HUMAN_ONLY_CLI = re.compile(
    r"(?:python3?\s+-m\s+faylo|\bfaylo)\s+(?:decision\s+resolve|verify\s+mark|signoff|pause|resume)\b"
)
_DESTRUCTIVE = re.compile(
    r"\bgit\s+push\b[^\n;&|]*(?:\s-f\b|\s--force\b|\s--force-with-lease\b)"
    r"|\bgit\s+reset\s+--hard\b"
    r"|\bgit\s+checkout\s+--\s+\."
    r"|\bgit\s+restore\s+(?:--\s+)?\."
    r"|\bgit\s+clean\s+-\w*f"
    r"|\bgit\s+branch\s+-D\b"
    r"|\brm\s+(?:-\w*r\w*\s+|-\w*f\w*\s+)+(?:/|~|\$HOME|\.)(?:\s|$)"
    r"|\b(?:rm|mv)\s[^\n;&|]*\bfaylo-sdlc/"
)
_SELF_MODIFY_PATH = re.compile(r"\.claude/(?:settings(?:\.local)?\.json|agents/|skills/)")
_CLI_OWNED_PATH = re.compile(r"faylo-sdlc/(?:INDEX\.md|config\.json|decisions\.jsonl|stage-registry\.json|\.ledger\b)")

R_HUMAN_ONLY = ("Human-only action: decision resolve, verify mark, signoff, pause, resume and any "
                "`Operator-Signoff:` line are done by a human in a terminal, never by an agent "
                "(AGENTS.md rules 5 and 7). Defer with `faylo decision defer` and continue on other work.")
R_DESTRUCTIVE = ("Destructive command blocked: force-push, hard reset, discarding the working tree, "
                 "branch -D, or rm/mv of the workspace or anything under faylo-sdlc/ are human decisions.")
R_SELF_MODIFY = ("An agent may not modify its own hooks, agent definitions or skills "
                 "(.claude/settings*.json, .claude/agents/, .claude/skills/). Change them in the "
                 "faylo-sdlc checkout and run `faylo install`.")
R_CLI_OWNED = ("This file under faylo-sdlc/ is owned by the faylo CLI (INDEX.md, config.json, "
               "decisions.jsonl, stage-registry.json, .ledger/). Use `python3 -m faylo index` / "
               "`decision` / `log` / `install` instead of editing it directly.")
R_RULE_1 = ("AGENTS.md rule 1: ids, Status:, Verified: and Operator-Signoff: lines are written only by "
            "`python3 -m faylo` (new / transition / verify / gate), never by hand. Use the CLI.")
R_TIER = "AGENTS.md rule 2: a tier may only tighten (autonomous -> async-review -> hard-gate), never loosen."


def _state_root_relation(file_path: str) -> str:
    """'cli-owned' | 'artifact' | 'outside'."""
    parts = PurePath(file_path).parts
    for i in range(len(parts) - 2, -1, -1):  # last occurrence: this repo is itself named faylo-sdlc
        if parts[i] != STATE_DIR:
            continue
        rest = parts[i + 1:]
        if not rest:
            return "outside"
        if rest[0] in _CLI_OWNED_DIRS or (len(rest) == 1 and rest[0] in _CLI_OWNED_FILES):
            return "cli-owned"
        if rest[0] in _ARTIFACT_DIRS and len(rest) >= 2:
            return "artifact"
        return "outside"
    return "outside"


def _carries_protected(text: str) -> bool:
    return bool(_PROTECTED.search(text) or _ID_HEADER.search(text))


def _tier_loosened(old: str, new: str) -> bool:
    mo, mn = _TIER_LINE.search(old or ""), _TIER_LINE.search(new or "")
    if not (mo and mn):
        return False
    o, n = _TIER_ORDER.get(mo.group(1)), _TIER_ORDER.get(mn.group(1))
    return o is not None and n is not None and n < o


def _decide_bash(cmd: str) -> tuple[int, str]:
    if not cmd:
        return 0, ""
    if _HUMAN_ONLY_CLI.search(cmd) or (_SIGNOFF.search(cmd) and (_WRITE_IDIOM.search(cmd) or _FAYLO_CLI.search(cmd))):
        return 2, R_HUMAN_ONLY
    if _DESTRUCTIVE.search(cmd):
        return 2, R_DESTRUCTIVE
    writes = bool(_WRITE_IDIOM.search(cmd))
    if writes and _SELF_MODIFY_PATH.search(cmd):
        return 2, R_SELF_MODIFY
    if _FAYLO_CLI.search(cmd):
        return 0, ""
    if writes and _CLI_OWNED_PATH.search(cmd):
        return 2, R_CLI_OWNED
    if writes and _carries_protected(cmd):
        return 2, R_RULE_1
    return 0, ""


def _decide_write(tool: str, inp: dict) -> tuple[int, str]:
    file_path = inp.get("file_path") or ""
    if tool == "Write":
        edits = [("", inp.get("content") or "")]
    elif tool == "Edit":
        edits = [(inp.get("old_string") or "", inp.get("new_string") or "")]
    else:
        edits = [((e or {}).get("old_string") or "", (e or {}).get("new_string") or "") for e in inp.get("edits") or []]
    new_text = "\n".join(n for _, n in edits)
    if _SIGNOFF.search(new_text):
        return 2, R_HUMAN_ONLY
    if _SELF_MODIFY_PATH.search(file_path.replace("\\", "/")):
        return 2, R_SELF_MODIFY
    relation = _state_root_relation(file_path)
    if relation == "outside":
        return 0, ""
    if relation == "cli-owned":
        return 2, R_CLI_OWNED
    if _carries_protected(new_text):
        return 2, R_RULE_1
    if any(_tier_loosened(o, n) for o, n in edits):
        return 2, R_TIER
    return 0, ""


def decide(payload: dict) -> tuple[int, str]:
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        return 0, ""
    if tool == "Bash":
        return _decide_bash(inp.get("command") or "")
    if tool in ("Edit", "Write", "MultiEdit"):
        return _decide_write(tool, inp)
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
