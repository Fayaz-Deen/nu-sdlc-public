"""Model usage and cost, as reported, and the budget that stops `nu-sdlc next`.

`nu-sdlc usage record` appends one ledger event per agent run (stage `usage`, outcome `info`):

    usage model=<id> provider=<name> in=<tokens> out=<tokens> cached=<tokens> usd=<cost> sec=<seconds> source=<source>

Only what was given is written. A field that is absent is unknown, never zero: a run without `usd`
counts in `unknown_cost_runs` and adds nothing to the spend. `source` says where the numbers came
from: `provider` (the provider's own usage report, as a supervisor reads it from the run's output),
`agent` (the agent said so) or `estimate`. `provider` is written only by `usage record-run`, from a
session log in the supervisor's folder under the state root's ledger folder, which the guard hook
keeps agents out of; `usage record` refuses it, so what an agent reports is always marked `agent`.
IG5: record-run writes its usage under the reserved name `nu-sdlc`, which `nu-sdlc log` and `usage
record` refuse, and names the agent of the run in the note (`agent=<name>`, last); `runs` reports that
agent. So a provider record can be told from anything an agent wrote. Records written under the agent's
own name before this still count.
nu-sdlc verifies none of the numbers: a process running as the same OS user can still write the
ledger. Subscription quota is not money: a run under a subscription records its tokens and no `usd`.

The budget is two profile keys only a human sets (`nu-sdlc profile set`):

    budget.usd_total       all recorded spend in this repo; at or above it, `next` stops (exit 3, reason budget)
    budget.usd_per_story   one story's recorded spend; at or above it, the story waits for a human

An absent key is no limit. A human raises a limit to go on.

`nu-sdlc usage scorecard` joins the ledger's stage outcomes to these runs: per agent and per model, the
share of `ok`/`fail` outcomes that failed (the rework rate) and the recorded cost.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from . import memory

STAGE = "usage"
SOURCES = ("provider", "agent", "estimate")
_NAME = re.compile(r"[A-Za-z0-9._:/@+-]{1,120}")
_LOG_NAME = re.compile(r"[A-Za-z0-9._-]{1,120}")       # a session log's file name, as it goes into a note
_FIELD = re.compile(r"\b(model|provider|in|out|cached|usd|sec|source|agent)=(\S+)")
_INTS = ("in", "out", "cached")
_FLOATS = ("usd", "sec")


def _number(name: str, value: Any, kind: type) -> Any:
    if value is None:
        return None
    try:
        n = kind(value)
    except (TypeError, ValueError):
        raise SystemExit(f"--{name} must be a number") from None
    if not math.isfinite(n):
        raise SystemExit(f"--{name} must be a finite number")   # a NaN or an infinity spoils every total it joins
    if n < 0:
        raise SystemExit(f"--{name} cannot be negative")
    return n


def record(root: Path, story: str, agent: str, *, model: str, provider: str | None = None,
           tokens_in: Any = None, tokens_out: Any = None, tokens_cached: Any = None,
           usd: Any = None, duration_sec: Any = None, source: str = "agent",
           run_agent: str | None = None) -> dict[str, Any]:
    """One run's usage. `run_agent` is record-run's alone: the event goes under the reserved name and the
    note names the agent that ran (IG5). Without it the reserved name is refused, as `log` refuses it."""
    from . import artifacts
    if story:
        artifacts.find(root, story)                       # an unknown id is refused, not recorded
    if (agent == RUN_AGENT) != (run_agent is not None):
        raise SystemExit(f"the agent name {RUN_AGENT!r} is kept for the usage `usage record-run` writes itself")
    for label, value in (("model", model), ("provider", provider), ("agent", agent), ("agent", run_agent)):
        if value is not None and not _NAME.fullmatch(value):
            raise SystemExit(f"--{label} is 1 to 120 letters, digits or ._:/@+-")
    if source not in SOURCES:
        raise SystemExit(f"--source is one of: {', '.join(SOURCES)}")
    parts = {"model": model, "provider": provider,
             "in": _number("tokens-in", tokens_in, int), "out": _number("tokens-out", tokens_out, int),
             "cached": _number("tokens-cached", tokens_cached, int),
             "usd": _number("usd", usd, float), "sec": _number("duration-sec", duration_sec, float),
             "source": source, "agent": run_agent}
    note = "usage " + " ".join(f"{k}={v}" for k, v in parts.items() if v is not None)
    return memory.log_event(root, STAGE, agent, story, "info", note=note)


def result_of(text: str) -> dict[str, Any] | None:
    """The last top-level `{"type": "result", ...}` line of an agent CLI's json or stream-json output."""
    found = None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            found = obj
    return found


def fields_of(res: dict[str, Any]) -> dict[str, Any]:
    """`record` keyword arguments from a result object: only the fields it holds."""
    models = list((res.get("modelUsage") or {}).keys())
    out: dict[str, Any] = {"model": models[0] if len(models) == 1 else ("mixed" if models else "unknown")}
    u = res.get("usage") or {}
    for name, key in (("tokens_in", "input_tokens"), ("tokens_out", "output_tokens"),
                      ("tokens_cached", "cache_read_input_tokens")):
        if isinstance(u.get(key), int) and not isinstance(u.get(key), bool):
            out[name] = u[key]
    if isinstance(res.get("total_cost_usd"), (int, float)) and not isinstance(res.get("total_cost_usd"), bool):
        out["usd"] = res["total_cost_usd"]
    if isinstance(res.get("duration_ms"), (int, float)) and not isinstance(res.get("duration_ms"), bool):
        out["duration_sec"] = res["duration_ms"] / 1000
    return out


def limit_reset(text: str) -> int | None:
    """The reset time (epoch seconds, -1 when none can be read) when a session log ends at a usage limit,
    else None. The same rule as scripts/run.sh's LIMIT_PY: only top-level stream-json events count,
    because the session's own text can hold the same words."""
    rl = res = None
    for line in text.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "rate_limit_event":
            rl = ev.get("rate_limit_info") or {}
        elif isinstance(ev, dict) and ev.get("type") == "result":
            res = ev

    def num(v: Any) -> int:
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return -1
    if isinstance(rl, dict) and rl.get("status") == "rejected":
        return num(rl.get("resetsAt"))
    if isinstance(res, dict) and res.get("is_error") is True:
        txt = str(res.get("result") or "")
        if (res.get("api_error_status") == 429 or res.get("api_error_type") == "rate_limit_error"
                or re.search(r"usage limit|hit your (\w+ )?limit|limit reached", txt, re.I)):
            m = re.search(r"\|([0-9]{10})", txt)
            return int(m.group(1)) if m else -1
    return None


RUN_AGENT = "nu-sdlc"          # reserved: `nu-sdlc log` refuses it, so only record-run writes these (IG6)
RUN_USAGE_NOTE = "run usage"    # M1: record-run's verdict, one per call: `recorded` or `unrecorded`


def _run_verdict(root: Path, story: str, recorded: bool, name: str, agent: str, why: str = "") -> None:
    """M1 evidence: whether this run has a provider usage record, under the reserved name. Best effort for
    a refusal (memory.log_refusal: bounded, never turns the refusal into a pass); a plain event otherwise."""
    who = agent if _NAME.fullmatch(agent or "") and agent != RUN_AGENT else "?"
    if recorded:
        memory.log_event(root, STAGE, RUN_AGENT, story, "info", note=f"{RUN_USAGE_NOTE} recorded log={name} agent={who}")
    elif why == "no-result":                 # a run that happened: never deduplicated away
        memory.log_event(root, STAGE, RUN_AGENT, story, "info",
                         note=f"{RUN_USAGE_NOTE} unrecorded log={name} agent={who} why={why}")
    else:
        memory.log_refusal(root, STAGE, story, f"{RUN_USAGE_NOTE} unrecorded log={name} agent={who} why={why}")


def record_run(root: Path, log_file: Path, story: str, agent: str) -> dict[str, Any]:
    """The supervisor's record of one session (scripts/run.sh): the usage in the session's own result line,
    `source=provider`. A log with no result line (a run killed early) records no usage and says so.
    IG6: the supervisor's own signals reach the ledger too, under the reserved name: `run limit
    reset=<epoch|-1> log=<file>` when the session ended at a usage limit. M1: every call ends in one
    verdict, `run usage recorded log=<file> agent=<name>` after the usage event, or `run usage unrecorded
    log=<file|?> agent=<name|?> why=<no-result|unreadable|refused>` when the log left no result line, could
    not be read, or was refused (outside the supervisor's folder, a symlinked folder, a bad --agent).
    The verdict comes from the call itself, never from an agent's report."""
    from .artifacts import state_root
    name = Path(log_file).name if _LOG_NAME.fullmatch(Path(log_file).name) else "?"
    led = state_root(root) / ".ledger"
    if led.is_symlink() or (led / "supervisor").is_symlink():
        _run_verdict(root, story, False, name, agent, "refused")
        raise SystemExit(f"record-run refuses {led / 'supervisor'}: it or the ledger folder is a symlink, so a "
                         "folder an agent writes could stand in for the supervisor's")
    sup = (led / "supervisor").resolve()
    if not Path(log_file).resolve().is_relative_to(sup):
        _run_verdict(root, story, False, name, agent, "refused")
        raise SystemExit(f"record-run reads only a session log the supervisor wrote under {sup}; "
                         "an agent's own report is `usage record` (source agent)")
    if agent == RUN_AGENT or not _NAME.fullmatch(agent or ""):
        _run_verdict(root, story, False, name, agent, "refused")
        raise SystemExit(f"--agent is the agent the supervisor ran: 1 to 120 letters, digits or ._:/@+-, "
                         f"not {RUN_AGENT!r}")
    if story:
        from . import artifacts
        try:
            artifacts.find(root, story)
        except SystemExit:
            _run_verdict(root, "", False, name, agent, "refused")     # the unknown id is not copied into the ledger
            raise
    try:
        text = Path(log_file).read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        _run_verdict(root, story, False, name, agent, "unreadable")
        raise SystemExit(f"cannot read {log_file}: {e.strerror}") from None
    if (reset := limit_reset(text)) is not None:
        memory.log_event(root, STAGE, RUN_AGENT, story, "info", note=f"run limit reset={reset} log={name}")
    res = result_of(text)
    if res is None:
        _run_verdict(root, story, False, name, agent, "no-result")
        return {"recorded": False, "why": f"no result line in {log_file}"}
    event = record(root, story, RUN_AGENT, source="provider", run_agent=agent, **fields_of(res))
    _run_verdict(root, story, True, name, agent)
    _provider_verdict(root, story, event, Path(log_file), name, agent)
    return {"recorded": True, "event": event}


PROVIDER_NOTE = "provider usage"   # M5: one verdict per provider usage record, `verified` or `unverified`
_NOTE_KEYS = {"model": "model", "tokens_in": "in", "tokens_out": "out", "tokens_cached": "cached",
              "usd": "usd", "duration_sec": "sec"}


def provider_problem(root: Path, event: dict[str, Any], log_file: Path, agent: str) -> str:
    """Why a provider usage record does not hold the provider's numbers, or "" when it does. The session log
    is read again and its result line compared, field by field, with the record as the ledger now stores
    it: `mismatch` when any differs (or the log changed since record-run read it), `empty` when the result
    line held no token count and no cost (a record of a model name only is not usage), `unchecked` when the
    log or the stored record cannot be read again. Fail closed: anything that cannot be checked fails."""
    try:
        res = result_of(Path(log_file).read_text(encoding="utf-8", errors="replace"))
        stored = next((e for e in reversed(memory.read_events(root, stage=STAGE))
                       if e["agent"] == RUN_AGENT and e["ts"] == event["ts"] and e["note"] == event["note"]), None)
    except Exception:                                           # noqa: BLE001 - a check that raised fails
        return "unchecked"
    if res is None or stored is None or (got := parse(stored["note"])) is None:
        return "unchecked"
    want = {_NOTE_KEYS[k]: v for k, v in fields_of(res).items()}
    want.update(source="provider", agent=agent)
    if got != want:
        return "mismatch"
    if not any(k in want for k in ("in", "out", "cached", "usd")):
        return "empty"
    return ""


def _provider_verdict(root: Path, story: str, event: dict[str, Any], log_file: Path, name: str, agent: str) -> None:
    """M5 evidence under the reserved name: `provider usage verified log=<file> agent=<name>` or `provider
    usage unverified log=<file> agent=<name> why=<mismatch|empty|unchecked>`. Written once per provider
    usage record (never deduplicated: each is a run that happened); a failed write never changes the
    record-run answer."""
    why = provider_problem(root, event, log_file, agent)
    note = f"{PROVIDER_NOTE} verified log={name} agent={agent}" if not why else \
        f"{PROVIDER_NOTE} unverified log={name} agent={agent} why={why}"
    try:
        memory.log_event(root, STAGE, RUN_AGENT, story, "info", note=note)
    except (OSError, SystemExit):
        pass


def parse(note: str) -> dict[str, Any] | None:
    if not note.startswith("usage "):
        return None
    out: dict[str, Any] = {}
    for k, v in _FIELD.findall(note):
        try:
            out[k] = int(v) if k in _INTS else float(v) if k in _FLOATS else v
        except ValueError:
            return None                                  # a hand-made line that does not parse counts as nothing
        if k in _INTS + _FLOATS and not (math.isfinite(out[k]) and out[k] >= 0):
            return None          # what `record` refuses (NaN, inf, below 0) counts as nothing: it cannot lower spend
    return out if "model" in out else None


def runs(events: list[memory.Event]) -> list[dict[str, Any]]:
    """Every usage record. A record under the reserved name (record-run's) counts for the agent its note
    names, and one that names none counts as nothing; any other counts for the name it was written under,
    and an `agent=` in its note is ignored."""
    out = []
    for e in events:
        if e["stage"] != STAGE or (u := parse(e["note"])) is None:
            continue
        named = u.pop("agent", None)
        if e["agent"] == RUN_AGENT and named is None:
            continue
        out.append({**u, "story": e["artifact_id"], "agent": named if e["agent"] == RUN_AGENT else e["agent"],
                    "ts": e["ts"]})
    return out


def spend(events: list[memory.Event]) -> dict[str, Any]:
    """Recorded spend: the total, per story, and how many runs have no cost on record."""
    total, by_story, unknown = 0.0, {}, 0
    for r in runs(events):
        if "usd" not in r:
            unknown += 1
            continue
        total += r["usd"]
        if r["story"]:
            by_story[r["story"]] = by_story.get(r["story"], 0.0) + r["usd"]
    return {"usd": round(total, 6), "by_story": {k: round(v, 6) for k, v in by_story.items()},
            "unknown_cost_runs": unknown}


def limits(cfg: dict[str, Any]) -> dict[str, float | None]:
    b = cfg.get("budget") or {}
    return {"usd_total": b.get("usd_total"), "usd_per_story": b.get("usd_per_story")}


def total_exhausted(cfg: dict[str, Any], s: dict[str, Any]) -> bool:
    cap = limits(cfg)["usd_total"]
    return cap is not None and s["usd"] >= cap


def story_exhausted(cfg: dict[str, Any], s: dict[str, Any], story_id: str) -> bool:
    cap = limits(cfg)["usd_per_story"]
    return cap is not None and s["by_story"].get(story_id, 0.0) >= cap


BUDGET_NOTE = "budget stop"     # M2: `next` stopped (total) or held a story (per story) for a budget


def log_budget_stop(root: Path, cfg: dict[str, Any], s: dict[str, Any], story: str = "") -> bool:
    """M2 evidence, under the reserved name at stage `loop`: `budget stop counted=all|partial scope=total|story
    spent=<usd> limit=<usd> unknown=<runs>`. `counted=partial` when a run in scope has no recorded cost: the
    spend the stop compared is an undercount, so the stop may have come late. Written once per stop: the
    same scope, story, spend and limit as the last record are not written again. True when written."""
    scope = "story" if story else "total"
    limit = limits(cfg)["usd_per_story" if story else "usd_total"]
    spent = s["by_story"].get(story, 0.0) if story else s["usd"]
    events = memory.read_events(root)
    unknown = sum(1 for r in runs(events) if "usd" not in r and (not story or r["story"] == story))
    key = f"scope={scope} spent={spent} limit={limit} "
    last = next((e for e in reversed(events) if e["stage"] == "loop" and e["agent"] == RUN_AGENT
                 and e["artifact_id"] == story and e["note"].startswith(BUDGET_NOTE + " ")
                 and f" scope={scope} " in e["note"]), None)
    if last is not None and key in last["note"]:
        return False
    counted = "partial" if unknown else "all"
    memory.log_event(root, "loop", RUN_AGENT, story, "info",
                     note=f"{BUDGET_NOTE} counted={counted} {key}unknown={unknown}")
    return True


def summary(root: Path, done: set[str] | None = None) -> dict[str, Any]:
    """Totals by story, agent and model, and the cost per Done story. Only what was recorded."""
    from . import artifacts
    rs = runs(memory.read_events(root))
    groups: dict[str, dict[str, dict[str, Any]]] = {"by_agent": {}, "by_model": {}, "by_story": {}}
    for r in rs:
        for group, key in (("by_agent", r["agent"]), ("by_model", r["model"]), ("by_story", r["story"] or "-")):
            g = groups[group].setdefault(key, {"runs": 0, "tokens_in": 0, "tokens_out": 0, "usd": 0.0,
                                               "unknown_cost_runs": 0})
            g["runs"] += 1
            g["tokens_in"] += r.get("in", 0)
            g["tokens_out"] += r.get("out", 0)
            if "usd" in r:
                g["usd"] = round(g["usd"] + r["usd"], 6)
            else:
                g["unknown_cost_runs"] += 1
    if done is None:
        done = {s.id for s in artifacts.load_all(root, "story") if s.status == "Done"}
    s = spend(memory.read_events(root))
    done_cost = [s["by_story"][sid] for sid in done if sid in s["by_story"]]
    cfg = artifacts.load_config(root)
    by_source: dict[str, dict[str, Any]] = {}
    for r in rs:
        g = by_source.setdefault(r.get("source", "agent"), {"runs": 0, "usd": 0.0})
        g["runs"] += 1
        g["usd"] = round(g["usd"] + r.get("usd", 0.0), 6)
    return {**groups, "by_source": by_source, "spend": s, "limits": limits(cfg),
            "cost_per_done_story": round(sum(done_cost) / len(done_cost), 6) if done_cost else None,
            "done_stories_with_cost": len(done_cost), "done_stories": len(done),
            "trust": "as reported by `usage record`; nu-sdlc does not verify it, and an absent cost is unknown, not zero"}


def _blank() -> dict[str, Any]:
    return {"ok": 0, "fail": 0, "rework_rate": None, "runs": 0, "usd": 0.0, "unknown_cost_runs": 0}


def _model_of(rs: list[dict[str, Any]], story: str, agent: str) -> str:
    """The one model a stage outcome ran on: the agent's own runs on the story, else every run on it (a
    supervisor records one session per story). None or several on record is `unknown`, never a guess."""
    models = {r["model"] for r in rs if r["story"] == story and r["agent"] == agent} \
        or {r["model"] for r in rs if r["story"] == story}
    return models.pop() if len(models) == 1 else "unknown"


def scorecard(root: Path) -> dict[str, Any]:
    """Rework rate per agent and per model: the share of an agent's stage outcomes (`ok`/`fail` in the
    ledger) that failed, with the recorded cost (`summary`). The CLI's own route events do not count."""
    from .interview import credited_agent
    from .loop import _ROUTE_AGENT
    events = [{**e, "agent": credited_agent(e)} for e in memory.read_events(root)]   # the close: the interviewer's
    rs, costs = runs(events), summary(root)
    card: dict[str, dict[str, dict[str, Any]]] = {"by_agent": {}, "by_model": {}}
    last: dict[tuple[str, str, str], str] = {}
    for e in events:
        if e["outcome"] in ("ok", "fail") and e["stage"] != STAGE and e["agent"] != _ROUTE_AGENT:
            key = (e["agent"], e["artifact_id"], e["stage"])
            repeat = e["outcome"] == "ok" and last.get(key) == "ok"     # an `ok` logged again is not another pass
            last[key] = e["outcome"]
            if repeat:
                continue
            for group, key in (("by_agent", e["agent"]), ("by_model", _model_of(rs, e["artifact_id"], e["agent"]))):
                card[group].setdefault(key, _blank())[e["outcome"]] += 1
    for group in card:
        for key, c in costs[group].items():
            card[group].setdefault(key, _blank()).update(runs=c["runs"], usd=c["usd"], unknown_cost_runs=c["unknown_cost_runs"])
        for c in card[group].values():
            if c["ok"] + c["fail"]:
                c["rework_rate"] = round(c["fail"] / (c["ok"] + c["fail"]), 3)
    return {**card, "trust": "outcomes as logged and cost as reported; a model is named only when one model "
                             "ran on that story, else `unknown`"}
