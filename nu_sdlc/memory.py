"""nu-sdlc memory: append-only event log, the deterministic substrate for
'audit trail' claims made by nu-engineering-manager.md and
nu-qa-reviewer.md, and the persistence layer session hooks read/write.

One JSON object per line at <state_root>/.ledger/events.jsonl. Never
rewritten in place -- append only, so a partially-written line from a
crashed process can't corrupt history before it. The reader skips any
line that isn't a well-formed event (bad JSON, or missing required keys)
rather than raising, so one bad line never takes down `nu-sdlc history`.

Each event since the hash chain carries `prev`, the sha256 of the line before it, so an edit,
deletion, insertion or reorder is visible (`chain_problems`, part of the gate). See the chain
section below for what it does not cover.

Timestamps are UTC (RFC 3339, second precision). Durations are computed
with calendar.timegm, never time.mktime, so a DST boundary between two
events does not shift the result.
"""

from __future__ import annotations

import calendar
import contextlib
import contextvars
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, NoReturn

from . import artifacts, locks

# `info` records a fact (a floor result, a branch, a pull request) without moving the stage:
# the loop ignores it when it works out where a story resumes, and `route` does not count it.
# `skipped` closes a stage that did not run; `nu-sdlc log` needs a reason and refuses a required stage.
OUTCOMES = ("started", "ok", "fail", "deferred", "info", "skipped")
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
_REQUIRED = ("ts", "stage", "agent", "outcome")
_TERMINAL = ("ok", "fail", "skipped")

Event = dict[str, Any]


def _events_path(root: Path) -> Path:
    return artifacts.state_root(root) / ".ledger" / "events.jsonl"


def log_event(
    root: Path,
    stage: str,
    agent: str,
    artifact_id: str | None,
    outcome: str,
    note: str = "",
    seal: Callable[[str, str], str] | None = None,
    skip: Callable[[bytes], bool] | None = None,
) -> Event | None:
    """Appends one event. Refuses if `nu-sdlc init` has not created the state
    root: logging is never allowed to create delivery state on its own.

    `seal(ts, prefix)` builds the note from the event's time and the sha256 of the ledger file
    before this event, read under the same lock as the append (human.authorize uses it).
    `skip(ledger bytes)`, also under that lock: True writes nothing and returns None. A bounded writer
    (log_refusal, the guard's refusal record) decides "already written recently" here, so two
    processes refusing the same thing at once cannot both see no record and both write one."""
    if outcome not in OUTCOMES:
        raise SystemExit(f"outcome {outcome!r} not in {OUTCOMES}")
    if not (artifacts.state_root(root) / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {Path(root).resolve()} -- run `nu-sdlc init` first")
    event: Event = {
        "ts": time.strftime(_TS_FMT, time.gmtime()),
        "stage": stage,
        "agent": agent,
        "artifact_id": artifact_id or "",
        "outcome": outcome,
        "note": note or "",
    }
    p = _events_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    if (scope := _ONE_READ.get()) is not None:
        scope.pop(str(p.resolve()), None)            # a write: the one-read copy is stale now
    # the fresh-line check and the append are one step: two writers must not interleave
    with locks.locked(root, "events"), p.open("a+b") as f:
        # A crashed writer can leave a partial last line with no newline; gluing
        # this event onto it would lose both. Start on a fresh line.
        f.seek(0, 2)
        torn = False
        if f.tell() > 0:
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")
                torn = True
        f.seek(0)
        data = f.read()
        if torn:                      # C2: the crash and its resumption go on record before this event
            data += _resumed_after_crash(f, data, event["ts"], _genesis(root))
        if skip is not None and skip(data):
            return None
        if seal is not None:
            event["note"] = seal(event["ts"], hashlib.sha256(data).hexdigest())
        # the link goes last, after the sorted fields, so a reader matching `"outcome": ..., "stage": ...`
        # in the line text (the eval assertions do) still sees the same order as before the chain
        event = {**dict(sorted(event.items())), "prev": _line_hash(_last_line(data), _genesis(root))}
        # one write of one whole line, then fsync: a crash leaves at most a partial last line
        f.write((json.dumps(event) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    return event


RESERVED_AGENT = "nu-sdlc"           # the CLI's own records; `nu-sdlc log` refuses the name (cli._refuse_reserved_agent)
CLI_AGENT = RESERVED_AGENT          # the same name, as the trust instrumentation calls it
CRASH_STAGE = "ledger"              # C2: the ledger's own record of a crash it survived
REFUSAL_DEDUPE_SEC = 60


def refuse(root: Path, stage: str, artifact_id: str | None, note: str, message: str) -> NoReturn:
    """IG2: a CLI refusal that leaves a record, then exits with `message`. The record goes through
    `log_refusal`: best effort (a failed write never turns a refusal into a pass) and bounded (the same
    note at most once a minute), so an agent retrying a refused command in a loop cannot grow the ledger."""
    log_refusal(root, stage, artifact_id, note)
    raise SystemExit(message)


def log_refusal(root: Path, stage: str, artifact_id: str | None, note: str, *, key: str | None = None,
                outcome: str = "info", within: int = REFUSAL_DEDUPE_SEC) -> bool:
    """Evidence of a refusal the CLI made, under the reserved name. Best effort, after the decision: it
    never raises, so a refusal that cannot be recorded (no state folder, a read-only ledger, a lock that
    cannot be taken) still refuses. Bounded: an event whose `key` (the note when none is given) was
    written under the reserved name at this stage within `within` seconds is not written again, so a
    caller that retries a refused command in a loop cannot grow the ledger without bound. True when an
    event was written."""
    try:
        key = note if key is None else key
        hit = recent_record(stage, lambda n: n.startswith(key), within)
        return log_event(root, stage, CLI_AGENT, artifact_id, outcome, note=note, skip=hit) is not None
    except (Exception, SystemExit):          # the refusal itself already stands
        return False


def recent_record(stage: str, matches: Callable[[str], bool], within: int,
                  look_back: int = 200) -> Callable[[bytes], bool]:
    """A `log_event(skip=)` test: True when, among the last `look_back` ledger lines, the latest event
    under the reserved name at `stage` whose note `matches` was written less than `within` seconds ago.
    It reads the bytes log_event holds under its lock, so the check and the append are one step."""
    def hit(data: bytes) -> bool:
        now = time.time()
        for raw in reversed(data.splitlines()[-look_back:]):
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("stage") == stage and e.get("agent") == CLI_AGENT \
                    and isinstance(e.get("note"), str) and matches(e["note"]):
                try:
                    return now - _epoch(str(e.get("ts", ""))) < within
                except ValueError:                 # an unreadable time is not a recent record
                    return False
        return False
    return hit


# ---------- the hash chain ----------
# Every event since this version carries `prev`: the sha256 of the line before it, as bytes (GENESIS
# for the first line). An edit, a deletion, an insertion or a reorder inside the chain breaks a link.
# The chain has no secret: a process that can write the file can rewrite the whole chain, and cutting
# the tail leaves a valid shorter chain. `human audit` (keyed) and its checkpoint cover those.

GENESIS = "0" * 64


def _genesis(root: Path) -> str:
    """The link of a project's first event. With `ledger_id` (written by `nu-sdlc init`) it is the
    project's own, so an event copied from another project's ledger does not link, even where the two
    ledgers begin alike. A repository from before the key keeps GENESIS."""
    return genesis_of(artifacts.state_root(root) / "config.json")


def genesis_of(config_path: Path) -> str:
    """The first link for the state folder whose config.json is `config_path` (backup.verify checks a
    copy outside any repository with it)."""
    try:
        lid = json.loads(Path(config_path).read_text(encoding="utf-8")).get("ledger_id")
    except (OSError, ValueError, AttributeError):
        lid = None
    return hashlib.sha256(f"nu-sdlc ledger {lid}".encode()).hexdigest() if isinstance(lid, str) and lid else GENESIS


def _line_hash(line: bytes | None, genesis: str = GENESIS) -> str:
    return genesis if line is None else hashlib.sha256(line).hexdigest()


def _last_line(data: bytes) -> bytes | None:
    lines = [ln for ln in data.split(b"\n") if ln.strip()]
    return lines[-1] if lines else None


CRASH_NOTE = "resumed after crash"     # C2: the first write after a torn last line records it


def _crash_note(data: bytes, genesis: str) -> str:
    """`resumed after crash chain=ok|broken torn=partial|event line=<n> bytes=<len>` for a ledger `data`
    that ends in a torn line just closed with a newline. `chain=broken` when a link up to the torn line does
    not hold (the ledger did not come through the crash intact); `torn=event` when the torn line is itself a
    whole event (only its newline was lost, so nothing was), `partial` when the crashed write is lost."""
    lines = data.split(b"\n")
    torn = lines[-2] if len(lines) >= 2 else b""
    state = "broken" if chain_of(data, genesis)["problems"] else "ok"
    try:
        whole = _well_formed(json.loads(torn)) is not None
    except ValueError:
        whole = False
    return (f"{CRASH_NOTE} chain={state} torn={'event' if whole else 'partial'} "
            f"line={len(lines) - 1} bytes={len(torn)}")


def _resumed_after_crash(f: Any, data: bytes, ts: str, genesis: str) -> bytes:
    """C2 evidence, written by `log_event` under the events lock, before its own event, when the ledger
    ended in a torn line (a writer crashed mid-append) that this write just closed. It writes directly,
    never through `log_event`, so it cannot recurse; the torn line is closed by the same write, so the next
    writer sees a newline and records nothing again. It links to the torn line, as the next event would,
    so the chain stays valid. Best effort: if the record cannot be built, nothing is written and the
    caller's append goes on unchanged. Returns the bytes written (b"" when none)."""
    try:
        ev = {"agent": CLI_AGENT, "artifact_id": "", "note": _crash_note(data, genesis), "outcome": "info",
              "stage": CRASH_STAGE, "ts": ts, "prev": _line_hash(_last_line(data), genesis)}
        line = (json.dumps(ev) + "\n").encode("utf-8")
    except Exception:                   # never let the record of a crash stop the append after it
        return b""
    f.write(line)
    return line


def chain_report(root: Path) -> dict[str, Any]:
    """{"problems": [...], "legacy": n, "partial": [line numbers], "chained": n, "head": sha256 of the last line}.
    Legacy (unchained) events are accepted only before the first chained one. A line that is not an
    event (a crash's partial write) is reported in `partial`; it breaks nothing while the next event
    links to it."""
    p = _events_path(root)
    if not p.exists():
        return chain_of(b"", GENESIS)
    return chain_of(p.read_bytes(), _genesis(root))


def chain_of(data: bytes, genesis: str) -> dict[str, Any]:
    """chain_report for the bytes of a ledger whose first link is `genesis` (a backup's copy, say)."""
    out: dict[str, Any] = {"problems": [], "legacy": 0, "partial": [], "chained": 0, "head": GENESIS}
    prev_line: bytes | None = None
    seen_chain = False
    for n, line in enumerate(data.split(b"\n"), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            obj = None
        if not isinstance(obj, dict):
            out["partial"].append(n)
        elif "prev" not in obj:
            if seen_chain:
                out["problems"].append(f"ledger line {n}: an event without a chain link after chained events "
                                       "(written by hand, or the ledger was edited)")
            else:
                out["legacy"] += 1
        else:
            seen_chain = True
            out["chained"] += 1
            if obj["prev"] != _line_hash(prev_line, genesis):
                out["problems"].append(f"ledger line {n}: its link does not match the line before it "
                                       "(an event was edited, deleted, inserted or moved)")
        prev_line = line
    out["head"] = _line_hash(prev_line)
    return out


def chain_problems(root: Path) -> list[str]:
    return chain_report(root)["problems"]


def _well_formed(obj: Any) -> Event | None:
    if not isinstance(obj, dict):
        return None
    if any(not isinstance(obj.get(k), str) for k in _REQUIRED):
        return None
    if obj["outcome"] not in OUTCOMES:
        return None
    try:
        time.strptime(obj["ts"], _TS_FMT)
    except ValueError:
        return None
    obj.setdefault("artifact_id", "")
    obj.setdefault("note", "")
    return obj


# One parse of a ledger for a read-only command (`status`), which asks it a dozen questions. Scoped to a
# `with one_read():` block of one call and thrown away on exit: no state outlives the command or crosses
# processes, and a write inside the block drops the copy.
_ONE_READ: contextvars.ContextVar[dict[str, list[Event]] | None] = contextvars.ContextVar("nu_sdlc_one_read",
                                                                                          default=None)


@contextlib.contextmanager
def one_read():
    token = _ONE_READ.set({})
    try:
        yield
    finally:
        _ONE_READ.reset(token)


def _parse(p: Path) -> list[Event]:
    out: list[Event] = []
    with p.open(encoding="utf-8", errors="replace") as f:     # a write torn inside a character is a torn line
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = _well_formed(json.loads(line))
            except json.JSONDecodeError:
                continue
            if e is not None:
                out.append(e)
    return out


def read_events(
    root: Path,
    stage: str | None = None,
    agent: str | None = None,
    artifact_id: str | None = None,
    limit: int | None = None,
) -> list[Event]:
    p = _events_path(root)
    if not p.exists():
        return []
    scope = _ONE_READ.get()
    if scope is None:
        events = _parse(p)
    else:
        key = str(p.resolve())
        if key not in scope:
            scope[key] = _parse(p)
        events = [dict(e) for e in scope[key]]       # copies: a caller may change what it was given
    out = [e for e in events if (not stage or e["stage"] == stage) and (not agent or e["agent"] == agent)
           and (not artifact_id or e["artifact_id"] == artifact_id)]
    if limit:
        out = out[-limit:]
    return out


def _epoch(ts: str) -> float:
    return float(calendar.timegm(time.strptime(ts, _TS_FMT)))


def cycle_time_by_stage(root: Path, events: list[Event] | None = None) -> dict[str, float]:
    """Mean seconds from the first 'started' to the first terminal (ok/fail)
    event per (stage, artifact_id) pair. Pairs that never reached a terminal
    outcome are excluded, not counted as zero. Pass `events` to reuse one
    read across several summaries."""
    if events is None:
        events = read_events(root)
    starts: dict[tuple[str, str], float] = {}
    durations: dict[str, list[float]] = {}
    for e in events:
        key = (e["stage"], e["artifact_id"])
        if e["outcome"] == "started":
            starts.setdefault(key, _epoch(e["ts"]))
        elif e["outcome"] in _TERMINAL and key in starts:
            durations.setdefault(e["stage"], []).append(_epoch(e["ts"]) - starts.pop(key))
    return {s: sum(v) / len(v) for s, v in durations.items() if v}


def rework_rate_by_stage(root: Path, events: list[Event] | None = None) -> dict[str, float]:
    """Fraction of terminal events per stage whose outcome was 'fail'."""
    if events is None:
        events = read_events(root)
    totals: dict[str, int] = {}
    fails: dict[str, int] = {}
    for e in events:
        if e["outcome"] not in _TERMINAL:
            continue
        totals[e["stage"]] = totals.get(e["stage"], 0) + 1
        if e["outcome"] == "fail":
            fails[e["stage"]] = fails.get(e["stage"], 0) + 1
    return {s: fails.get(s, 0) / n for s, n in totals.items()}


def performance(events: list[Event]) -> dict[str, Any]:
    """Per agent and per failure category, from the ledger only. Advisory: a recommendation for whom
    to pick, never a reason to skip a review, a seat rule, a tier or a human. Attribution limits: an
    `ok` or `fail` counts for the agent that logged it, and a routed failure is logged under the agent
    the route sent the retry to. Duration, model and token cost are not in the ledger and are not
    reported (no guess)."""
    agents: dict[str, dict[str, Any]] = {}
    first: dict[tuple[str, str, str], str] = {}
    categories: dict[str, int] = {}
    from .interview import credited_agent        # here, not at the top: interview imports this module
    for e in events:
        if e["outcome"] == "fail" and (m := re.search(r"\bcategory=([a-z-]+)", e["note"])):
            categories[m.group(1)] = categories.get(m.group(1), 0) + 1
        e = {**e, "agent": credited_agent(e)}     # the interview close counts for the interviewer (IG5)
        if e["agent"] in ("nu-sdlc", "") or e["outcome"] not in _TERMINAL:
            continue
        a = agents.setdefault(e["agent"], {"ok": 0, "fail": 0, "stages": {}})
        a[e["outcome"]] += 1
        a["stages"][e["stage"]] = a["stages"].get(e["stage"], 0) + 1
        first.setdefault((e["agent"], e["stage"], e["artifact_id"]), e["outcome"])
    for name, a in agents.items():
        firsts = [o for (ag, _, _), o in first.items() if ag == name]
        a["first_pass_rate"] = round(sum(o == "ok" for o in firsts) / len(firsts), 3) if firsts else None
        a["success_rate"] = round(a["ok"] / (a["ok"] + a["fail"]), 3) if a["ok"] + a["fail"] else None
    return {"by_agent": agents, "failures_by_category": categories,
            "not_recorded": ["duration per agent run", "model", "token or API cost"],
            "use": "advisory only; never overrides capability, review independence, tier or human authorization"}


def summary(root: Path) -> dict[str, Any]:
    """One read, all metrics."""
    events = read_events(root)
    return {
        "events": len(events),
        "cycle_time_seconds_by_stage": cycle_time_by_stage(root, events),
        "rework_rate_by_stage": rework_rate_by_stage(root, events),
        "performance": performance(events),
    }
