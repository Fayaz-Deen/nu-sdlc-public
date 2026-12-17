"""What the PreToolUse guard does when it cannot decide: fail closed for protected actions only.

The guard (block_handwritten_state) can fail to decide in four ways: `nu_sdlc` cannot be imported,
the payload cannot be read, the decision raises, or it runs past its time. In each case a tool call
that may be a protected action is blocked, and any other call goes on, so a broken guard never turns
a push, a merge, a sign-off or a state write into an allowed action, and never stops ordinary code
work either.

A call counts as protected when its text matches PROTECTED (below), or it is an MCP tool whose name
is not a read. The match is coarse on purpose: when the guard is broken a false block costs a human
one command in a terminal, a false pass costs the trust model.

PROTECTED is plain POSIX ERE (no lookaround), so the shell wrapper in hooks.py can run the same
pattern with `grep -E` when Python itself cannot start. This module imports only `re`.
"""

from __future__ import annotations

import re

# Each alternative names one family of protected actions. No single quote: hooks.py puts it in one.
PROTECTED = (
    r"git[^;&|]*[[:space:]](push|merge|rebase|reset|update-ref|remote|commit|filter-branch|replace)([^[:alnum:]-]|$)"
    r"|gh[[:space:]]+(pr|api|release|repo)[[:space:]]"
    r"|Operator-Signoff"
    r"|(decision[[:space:]]+resolve|verify[[:space:]]+mark|signoff|human[[:space:]]+(enroll|audit|keychain)|release[[:space:]]+record"
    r"|review[[:space:]]+restamp|profile[[:space:]]+(set|accept)|pr[[:space:]]+open|readiness[[:space:]]+approve)"
    r"|nu-sdlc/(epics|stories|reviews|pr|interviews|\.ledger|INDEX\.md|config\.json|decisions\.jsonl|stage-registry\.json)"
    r"|\.claude/(settings|agents|skills|hooks)|\.mcp\.json|NU_SDLC_STATE|NU_SDLC_HUMAN_STORE|CLAUDECODE"
)
_PROTECTED = re.compile(PROTECTED.replace("[[:space:]]", r"\s").replace("[^[:alnum:]-]", r"[^0-9A-Za-z-]"))
_MCP_READ = re.compile(r"^(?:get|list|search|read)_|_read$|^(?:get|list|search|read)$")

REASON = ("nu-sdlc guard could not decide this call ({why}); a protected action (push, merge, commit, "
          "sign-off, human-only command, state or agent-configuration write, or a non-read MCP tool) is "
          "blocked until the guard works. Ordinary edits and reads still run. Fix: make `python3 -m nu_sdlc` "
          "importable (pip install -e <nu-sdlc checkout>), then retry; a human may run the action in a terminal.")


def protected(raw: str, tool: str = "") -> bool:
    """Coarse: does this payload text, or this tool name, look like a protected action?"""
    if tool.startswith("mcp__"):
        name = tool.rpartition("__")[2].lower()
        if not _MCP_READ.search(name):
            return True
    return bool(_PROTECTED.search(raw or ""))


def decide(raw: str, tool: str, why: str) -> tuple[int, str]:
    return (2, REASON.format(why=why)) if protected(raw, tool) else (0, "")
