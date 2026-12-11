"""Model usage and cost, as reported, and the budget that stops `nu-sdlc next`.

`nu-sdlc usage record` appends one ledger event per agent run (stage `usage`, outcome `info`):

    usage model=<id> provider=<name> in=<tokens> out=<tokens> cached=<tokens> usd=<cost> sec=<seconds> source=<source>

Only what was given is written. A field that is absent is unknown, never zero: a run without `usd`
counts in `unknown_cost_runs` and adds nothing to the spend. `source` says where the numbers came
from: `provider` (the provider's own usage report, as a supervisor reads it from the run's output),
`agent` (the agent said so) or `estimate`. None of them is verified by nu-sdlc: a process that can
run the CLI can under-report. Subscription quota is not money: a run under a subscription records
its tokens and no `usd`.

The budget is two profile keys only a human sets (`nu-sdlc profile set`):

    budget.usd_total       all recorded spend in this repo; at or above it, `next` stops (exit 3, reason budget)
    budget.usd_per_story   one story's recorded spend; at or above it, the story waits for a human

An absent key is no limit. A human raises a limit to go on.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import memory

STAGE = "usage"
SOURCES = ("provider", "agent", "estimate")
_NAME = re.compile(r"[A-Za-z0-9._:/@+-]{1,120}")
_FIELD = re.compile(r"\b(model|provider|in|out|cached|usd|sec|source)=(\S+)")
_INTS = ("in", "out", "cached")
_FLOATS = ("usd", "sec")


def _number(name: str, value: Any, kind: type) -> Any:
    if value is None:
        return None
    try:
        n = kind(value)
    except (TypeError, ValueError):
        raise SystemExit(f"--{name} must be a number") from None
    if n < 0:
        raise SystemExit(f"--{name} cannot be negative")
    return n


def record(root: Path, story: str, agent: str, *, model: str, provider: str | None = None,
           tokens_in: Any = None, tokens_out: Any = None, tokens_cached: Any = None,
           usd: Any = None, duration_sec: Any = None, source: str = "agent") -> dict[str, Any]:
    from . import artifacts
    if story:
        artifacts.find(root, story)                       # an unknown id is refused, not recorded
    for label, value in (("model", model), ("provider", provider), ("agent", agent)):
        if value is not None and not _NAME.fullmatch(value):
            raise SystemExit(f"--{label} is 1 to 120 letters, digits or ._:/@+-")
    if source not in SOURCES:
        raise SystemExit(f"--source is one of: {', '.join(SOURCES)}")
    parts = {"model": model, "provider": provider,
             "in": _number("tokens-in", tokens_in, int), "out": _number("tokens-out", tokens_out, int),
             "cached": _number("tokens-cached", tokens_cached, int),
             "usd": _number("usd", usd, float), "sec": _number("duration-sec", duration_sec, float),
             "source": source}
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


def record_run(root: Path, log_file: Path, story: str, agent: str) -> dict[str, Any]:
    """The supervisor's record of one session (scripts/run.sh): the usage in the session's own result line,
    `source=provider`. A log with no result line (a run killed early) records nothing and says so."""
    try:
        res = result_of(Path(log_file).read_text(encoding="utf-8", errors="replace"))
    except OSError as e:
        raise SystemExit(f"cannot read {log_file}: {e.strerror}") from None
    if res is None:
        return {"recorded": False, "why": f"no result line in {log_file}"}
    return {"recorded": True, "event": record(root, story, agent, source="provider", **fields_of(res))}


def parse(note: str) -> dict[str, Any] | None:
    if not note.startswith("usage "):
        return None
    out: dict[str, Any] = {}
    for k, v in _FIELD.findall(note):
        try:
            out[k] = int(v) if k in _INTS else float(v) if k in _FLOATS else v
        except ValueError:
            return None                                  # a hand-made line that does not parse counts as nothing
    return out if "model" in out else None


def runs(events: list[memory.Event]) -> list[dict[str, Any]]:
    return [{**u, "story": e["artifact_id"], "agent": e["agent"], "ts": e["ts"]}
            for e in events if e["stage"] == STAGE and (u := parse(e["note"])) is not None]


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
    return {**groups, "spend": s, "limits": limits(cfg),
            "cost_per_done_story": round(sum(done_cost) / len(done_cost), 6) if done_cost else None,
            "done_stories_with_cost": len(done_cost), "done_stories": len(done),
            "trust": "as reported by `usage record`; nu-sdlc does not verify it, and an absent cost is unknown, not zero"}
