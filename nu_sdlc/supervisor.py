"""The supervisor's own decisions, as ledger verdicts (scripts/run.sh; level-5 E4).

scripts/run.sh owns no state: it asks `nu-sdlc next` and launches sessions. What it decided reaches the
ledger only through `nu-sdlc supervisor record <file>`, which reads ONLY a decision file inside the
supervisor's folder (`<state>/.ledger/supervisor/`, which the guard hook keeps agents out of), the same
restriction as `usage record-run`, judges it against the rule, writes the verdict under the reserved
name and removes the file, so one decision is one verdict. The run log is not an evidence source: the CLI
reads it and writes a reserved-name verdict.

E4, one per supervisor iteration that asked `next` (stage `loop`, agent `nu-sdlc`):

    supervisor step held next=<rc> did=<launch|wait|stop> ledger=<agree|none>
    supervisor step diverged next=<rc> did=<launch|wait|stop> want=<launch|wait|stop> ledger=<agree|differ|none>

The rule (run.sh's own header): exit 0 with story ids launches a session, 6 waits and asks again, any
other exit (or 0 without ids) stops. `ledger=` holds the exit code run.sh reports against E1's own
`next work|stop` records for that claimant written in the last two minutes: `differ` (records there,
none with that exit code) is a divergence; `none` (none there: `next` crashed before it logged) is not.
C4, one per usage-limit hit and per fast-death give-up (stage `loop`, agent `nu-sdlc`):

    supervisor limit fallback|sleep|gave-up model=<m> reset=<epoch|-1|-> deaths=<n> log=<file>
    supervisor limit misrouted did=<d> want=<fallback|sleep|gave-up|continue> model=<m> reset=<..> deaths=<n> log=<file>

The rule: a session refused at a usage limit on a model other than the fallback, with the reset unknown or
still ahead (plus two minutes), moves to the fallback at once; on the fallback, or with the reset passed,
it sleeps until the reset. Giving up is only for `FAST_DEATH_BOUND` fast deaths in a row, never at a limit.
The reset is read again by the CLI from the session's own log in the supervisor's folder
(usage.limit_reset), not taken from run.sh; `log=` joins IG6's `run limit reset= log=` for the same run.
A file that cannot be read or is refused writes `supervisor record refused why=<...>` (bounded) and no verdict.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from . import memory

STAGE = "loop"
AGENT = memory.RESERVED_AGENT
STEP_NOTE = "supervisor step"            # E4: both verdicts; `log` refuses the prefix under any name
STEP_HELD_NOTE = "supervisor step held "
STEP_DIVERGED_NOTE = "supervisor step diverged "
REFUSED_NOTE = "supervisor record refused "
LIMIT_NOTE = "supervisor limit"          # C4: every verdict; `log` refuses the prefix under any name
LIMIT_OK_NOTES = ("supervisor limit fallback ", "supervisor limit sleep ", "supervisor limit gave-up ")
LIMIT_MISROUTED_NOTE = "supervisor limit misrouted "
FAST_DEATH_BOUND = 5                      # scripts/run.sh gives up after this many fast deaths in a row
RESET_MARGIN_SEC = 120                    # run.sh waits for the reset plus two minutes
CLOCK_SKEW_SEC = 600
LEDGER_WINDOW_SEC = 120
_RC = re.compile(r"\brc=(-?\d+)")


def _refuse(root: Path, why: str, message: str) -> None:
    memory.log_refusal(root, STAGE, None, f"{REFUSED_NOTE}why={why}")
    raise SystemExit(message)


def read_decision(root: Path, path: Path) -> dict[str, Any]:
    """The decision file, read only from the supervisor's own folder; removed once read."""
    from .artifacts import state_root
    led = state_root(root) / ".ledger"
    if led.is_symlink() or (led / "supervisor").is_symlink():
        _refuse(root, "symlink", f"supervisor record refuses {led / 'supervisor'}: it or the ledger folder is a symlink")
    sup = (led / "supervisor").resolve()
    p = Path(path)
    if p.is_symlink() or not p.resolve().is_relative_to(sup):
        _refuse(root, "outside", f"supervisor record reads only a decision file the supervisor wrote under {sup}")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _refuse(root, "unreadable", f"cannot read the decision file {p}: {e}")
    try:
        p.unlink()                                    # one decision, one verdict: a second call finds nothing
    except OSError:
        pass
    if not isinstance(d, dict):
        _refuse(root, "malformed", "a decision file holds one JSON object")
    return d


def _int(d: dict[str, Any], key: str) -> int:
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(key)
    return v


def step_want(rc: int, ids: int) -> str:
    """What run.sh must do with `next`'s exit code."""
    if rc == 0:
        return "launch" if ids > 0 else "stop"
    return "wait" if rc == 6 else "stop"


def ledger_check(root: Path, rc: int, claimant: str, now: float | None = None) -> str:
    """`agree`, `differ` or `none`: E1's `next` records for this claimant in the last two minutes."""
    from . import claims, loop
    now = time.time() if now is None else now
    by = f"claimant={claims.who(claimant)}"
    seen = []
    for e in memory.read_events(root, stage=loop.NEXT_STAGE):
        if (e["agent"] == AGENT and e["note"].startswith((loop.NEXT_WORK_NOTE, loop.NEXT_STOP_NOTE))
                and by in e["note"].split() and now - memory._epoch(e["ts"]) <= LEDGER_WINDOW_SEC):
            if (m := _RC.search(e["note"])):
                seen.append(int(m.group(1)))
    if not seen:
        return "none"
    return "agree" if rc in seen else "differ"


def record_step(root: Path, d: dict[str, Any]) -> dict[str, Any]:
    try:
        rc, ids = _int(d, "next"), _int(d, "ids")
        did, claimant = d.get("did"), d.get("claimant")
        if did not in ("launch", "wait", "stop") or not isinstance(claimant, str) or not claimant:
            raise ValueError("did")
    except ValueError:
        _refuse(root, "malformed", "a step decision holds next (int), ids (int), did (launch|wait|stop), claimant")
    want, led = step_want(rc, ids), ledger_check(root, rc, claimant)
    if did == want and led != "differ":
        note = f"{STEP_HELD_NOTE}next={rc} did={did} ledger={led}"
    else:
        note = f"{STEP_DIVERGED_NOTE}next={rc} did={did} want={want} ledger={led}"
    memory.log_event(root, STAGE, AGENT, "", "info", note=note)
    return {"recorded": note}


def limit_want(model: str, fallback: str, reset: int | None, deaths: int, at: int) -> str:
    """What run.sh must do after a session: `fallback`, `sleep`, `gave-up` or `continue`."""
    if reset is not None:
        if model != fallback and (reset < 0 or reset + RESET_MARGIN_SEC > at):
            return "fallback"
        return "sleep"
    return "gave-up" if deaths >= FAST_DEATH_BOUND else "continue"


def record_limit(root: Path, d: dict[str, Any]) -> dict[str, Any]:
    from . import usage
    from .artifacts import state_root
    try:
        deaths, at = _int(d, "deaths"), _int(d, "at")
        did, model, fallback, log = d.get("did"), d.get("model"), d.get("fallback"), d.get("log")
        if did not in ("fallback", "sleep", "gave-up") or deaths < 0 or abs(at - time.time()) > CLOCK_SKEW_SEC:
            raise ValueError("did")
        for v in (model, fallback):
            if not isinstance(v, str) or not usage._NAME.fullmatch(v):
                raise ValueError("model")
        if not isinstance(log, str) or not usage._LOG_NAME.fullmatch(log):
            raise ValueError("log")
    except ValueError:
        _refuse(root, "malformed", "a limit decision holds did (fallback|sleep|gave-up), model, fallback, deaths, "
                                   "at (epoch, this clock) and log (a session log's file name)")
    sup = state_root(root) / ".ledger" / "supervisor"
    try:
        reset = usage.limit_reset((sup / log).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        _refuse(root, "unreadable", f"cannot read the session log {log} in {sup}")
    want = limit_want(model, fallback, reset, deaths, at)
    tail = f"model={model} reset={'-' if reset is None else reset} deaths={deaths} log={log}"
    note = f"{LIMIT_NOTE} {did} {tail}" if did == want else f"{LIMIT_MISROUTED_NOTE}did={did} want={want} {tail}"
    memory.log_event(root, STAGE, AGENT, "", "info", note=note)
    return {"recorded": note}


def record(root: Path, path: Path) -> dict[str, Any]:
    """`nu-sdlc supervisor record <file>`."""
    d = read_decision(root, path)
    if d.get("kind") == "step":
        return record_step(root, d)
    if d.get("kind") == "limit":
        return record_limit(root, d)
    _refuse(root, "kind", "a decision file's kind is step or limit")
    raise AssertionError  # unreachable
