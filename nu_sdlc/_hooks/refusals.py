"""Evidence (IG2): a guard refusal recorded in the ledger, so level-5 evidence can count what the guard
stopped.

One event per refusal under the reserved name (`nu-sdlc log` refuses it), stage `guard`:

    guard refused tool=<tool name> reason=<the R_* rule that refused it, or fallback, or other>

Only the rule's name is written, never the command or file text: a refused command can hold a secret.
The same tool and rule refused again within DEDUPE_SEC is not written again, so an agent retrying in a
loop cannot grow the ledger without bound.

Best effort, after the decision: any failure here (no state folder, a ledger the agent's user cannot
write in a service-owned repo, a lock that cannot be taken) is swallowed and never changes the
refusal. Under one OS user a script can append a forged refusal just as it can any event (HB3); the
record is evidence of what the guard did, as strong as the ledger.
"""

from __future__ import annotations

import re
from pathlib import Path

STAGE = "guard"
DEDUPE_SEC = 60
MAX_PARENTS = 25
_TOOL = re.compile(r"[A-Za-z0-9_.-]{1,60}")
NOTE = re.compile(r"^guard refused tool=(?P<tool>[A-Za-z0-9_.-]{1,60}|other) reason=(?P<reason>[A-Za-z0-9_]{1,40})$")


def reason_code(reason: str) -> str:
    """The name of the R_* rule whose text the reason is, `fallback` when the guard could not decide."""
    from nu_sdlc._hooks import block_handwritten_state as h
    from nu_sdlc._hooks import fallback, guard_fields
    for mod in (h, guard_fields):
        for name, value in vars(mod).items():
            if name.startswith("R_") and isinstance(value, str) and value and reason.startswith(value[:60]):
                return name
    if reason.startswith(fallback.REASON.split("{", 1)[0]):
        return "fallback"
    return "other"


def _state_repo(cwd: str) -> Path | None:
    """The nearest folder at or above `cwd` that holds a nu-sdlc state folder."""
    p = Path(cwd or ".").resolve()
    for d in [p, *p.parents][:MAX_PARENTS]:
        if (d / "nu-sdlc" / "config.json").is_file():
            return d
    return None


def record(cwd: str, tool: str, reason: str) -> bool:
    """True when a refusal event was written. Never raises."""
    try:
        root = _state_repo(cwd)
        if root is None:
            return False
        from nu_sdlc import memory
        note = f"guard refused tool={tool if _TOOL.fullmatch(tool or '') else 'other'} reason={reason_code(reason)}"
        # the "written within DEDUPE_SEC" check runs under the ledger lock with the append: two hook
        # processes refusing the same call at once write one record, not two
        hit = memory.recent_record(STAGE, lambda n: n == note, DEDUPE_SEC)
        return memory.log_event(root, STAGE, "nu-sdlc", "", "info", note=note, skip=hit) is not None
    except Exception:                    # evidence is best effort: the refusal itself already stands
        return False
