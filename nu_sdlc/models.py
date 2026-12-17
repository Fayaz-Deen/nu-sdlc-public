"""Which model a session for a story should run on: provider-independent model classes.

A story gets one of three classes from what the record says about it, never from the model's own view:

    strong    a hard-gate story, a story of 8 points or more, or the last retry of a stage
              (the trigger's `escalate_model`: the same model already failed the earlier attempts)
    light     an autonomous story of 1 or 2 points
    standard  everything else

`config.json` maps a class to a provider's model id (`models.light`, `models.standard`,
`models.strong`, human-only through `nu-sdlc profile set`, like every policy key). An unmapped class
names no model: the session runs on the runner's default, so nothing changes until a human maps one.
The supervisor (`scripts/run.sh`) launches a session with the model `next` names; a usage limit still
switches to its fallback model first.

What this is not: routing by measured quality. `nu-sdlc usage show` records model and cost per run, so
a human can compare classes and remap them; no code moves a class on its own.
"""

from __future__ import annotations

from typing import Any

CLASSES = ("light", "standard", "strong")
STRONG_POINTS = 8
LIGHT_POINTS = 2


def _points(fields: dict[str, Any]) -> int:
    raw = str(fields.get("Points") or "").strip()
    return int(raw) if raw.isdigit() else 0


def story_class(tier: str, fields: dict[str, Any]) -> str:
    points = _points(fields)
    if tier == "hard-gate" or points >= STRONG_POINTS:
        return "strong"
    if tier == "autonomous" and 0 < points <= LIGHT_POINTS:
        return "light"
    return "standard"


def model_for(cfg: dict[str, Any], cls: str) -> str | None:
    """The provider's model id a human mapped to the class, or None (the runner's default)."""
    value = (cfg.get("models") or {}).get(cls)
    return value if isinstance(value, str) and value.strip() else None


MIN_OUTCOMES = 10          # stage outcomes a model needs on record before it is suggested at all
STANDARD_SLACK = 0.05      # a standard model may rework this much more often than the best one
LIGHT_SLACK = 0.10         # a light model this much more


def _measured(card: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for model, c in (card.get("by_model") or {}).items():
        done = c.get("ok", 0) + c.get("fail", 0)
        if model in ("unknown", "mixed", "-") or done < MIN_OUTCOMES:
            continue
        known_cost = c.get("runs", 0) and not c.get("unknown_cost_runs") and c.get("ok")
        rows.append({"model": model, "outcomes": done, "rework_rate": c.get("rework_rate", 0.0),
                     "usd_per_ok": round(c["usd"] / c["ok"], 6) if known_cost else None})
    return rows


def suggest(cfg: dict[str, Any], card: dict[str, Any]) -> dict[str, Any]:
    """Advisory only: a model per class from the measured scorecard, and the commands a human runs to apply it.

    strong    the lowest rework rate
    standard  the cheapest per ok outcome within STANDARD_SLACK of that rate
    light     the cheapest per ok outcome within LIGHT_SLACK of that rate
    A model with fewer than MIN_OUTCOMES outcomes is not judged; an unknown cost never wins on cost.
    Nothing is written here: `models.*` stays a human's `nu-sdlc profile set`; the CLI logs only the M4
    verdict on the answer (log_suggestion)."""
    rows = _measured(card)
    if not rows:
        return {"suggested": {}, "commands": [], "measured": [],
                "why": f"no model has {MIN_OUTCOMES} or more stage outcomes on record yet"}
    best = min(r["rework_rate"] for r in rows)

    def cheapest(slack: float) -> str:
        fit = [r for r in rows if r["rework_rate"] <= best + slack]
        return min(fit, key=lambda r: (r["usd_per_ok"] is None, r["usd_per_ok"] or 0, r["rework_rate"]))["model"]

    picks = {"strong": min(rows, key=lambda r: (r["rework_rate"], r["usd_per_ok"] is None, r["usd_per_ok"] or 0))["model"],
             "standard": cheapest(STANDARD_SLACK), "light": cheapest(LIGHT_SLACK)}
    current = cfg.get("models") or {}
    return {"suggested": picks, "current": {c: current.get(c) for c in CLASSES},
            "commands": [f"nu-sdlc profile set models.{c} {m}" for c, m in picks.items() if current.get(c) != m],
            "measured": sorted(rows, key=lambda r: r["rework_rate"]),
            "why": "rework rate and cost per ok outcome from `nu-sdlc usage scorecard`; a human applies it"}


SUGGEST_STAGE = "usage"               # usage.STAGE: the scorecard never counts this stage's outcomes
SUGGEST_AGENT = "nu-sdlc"             # memory.RESERVED_AGENT: `nu-sdlc log` refuses the name
SUGGEST_ARTIFACT = "models"
SUGGEST_NOTE = "models suggest "      # M4: the verdict on one suggestion, one per distinct measured record
SUGGEST_OK = SUGGEST_NOTE + "ok "
SUGGEST_FAILED = SUGGEST_NOTE + "failed "
SUGGEST_NONE = SUGGEST_NOTE + "none "  # no model measured: no suggestion was made, so nothing to judge


def suggestion_problems(out: dict[str, Any], card: dict[str, Any]) -> list[str]:
    """M4: why a suggestion does not follow the rule, read again from the scorecard rather than from `suggest`.

    thin         a pick that is not a model with MIN_OUTCOMES or more outcomes on record
    contradicts  strong is not a lowest-rework model; standard or light is outside its slack of that rate,
                 or a fit model with a known cost per ok outcome is cheaper
    uncosted     standard or light (chosen as the cheapest) has no known cost per ok outcome: the cost half
                 of the rule rests on no data"""
    rows = {r["model"]: r for r in _measured(card)}
    picks = out.get("suggested") or {}
    if not rows:
        return ["thin"] if picks else []
    best = min(r["rework_rate"] for r in rows.values())
    why: list[str] = []
    for cls in CLASSES:
        pick = rows.get(picks.get(cls))
        if pick is None:
            why.append("thin")
            continue
        if cls == "strong":
            if pick["rework_rate"] != best:
                why.append("contradicts")
            continue
        slack = STANDARD_SLACK if cls == "standard" else LIGHT_SLACK
        fit = [r for r in rows.values() if r["rework_rate"] <= best + slack]
        known = [r["usd_per_ok"] for r in fit if r["usd_per_ok"] is not None]
        if pick not in fit or (pick["usd_per_ok"] is not None and known and pick["usd_per_ok"] > min(known)) \
                or (pick["usd_per_ok"] is None and known):
            why.append("contradicts")
        elif pick["usd_per_ok"] is None:
            why.append("uncosted")
    return sorted(set(why))


def _digest(out: dict[str, Any], card: dict[str, Any]) -> str:
    import hashlib
    import json
    body = {"suggested": out.get("suggested") or {}, "measured": sorted(_measured(card), key=lambda r: r["model"])}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


def log_suggestion(root: Any, out: dict[str, Any], card: dict[str, Any]) -> None:
    """M4: the verdict on one `usage suggest-models` answer, under the reserved name. One per distinct measured
    record (a digest of the picks and the measured rows): asking again on the same record writes nothing. Best
    effort: a failed write never changes the suggestion printed."""
    from . import memory
    try:
        try:
            digest = _digest(out, card)
        except (Exception, SystemExit):
            digest = "-"
        try:
            why = suggestion_problems(out, card)
        except (Exception, SystemExit):
            why = ["unchecked"]                  # a suggestion that cannot be checked does not read as following the rule
        picks = out.get("suggested") or {}
        measured = len(out.get("measured") or [])
        tail = " ".join(f"{c}={picks.get(c) or '-'}" for c in CLASSES) + f" measured={measured} digest={digest}"
        if not picks and not why:
            note = f"{SUGGEST_NONE}measured=0 digest={digest}"
        else:
            note = f"{SUGGEST_FAILED}why={','.join(why)} {tail}" if why else f"{SUGGEST_OK}{tail}"
        if digest == "-":                        # no record to key on: bounded, once a minute per identical note
            memory.log_refusal(root, SUGGEST_STAGE, SUGGEST_ARTIFACT, note)
            return
        if any(e["agent"] == SUGGEST_AGENT and e["note"].startswith(SUGGEST_NOTE)
                                 and e["note"].endswith(f" digest={digest}")
                                 for e in memory.read_events(root, stage=SUGGEST_STAGE)):
            return
        memory.log_event(root, SUGGEST_STAGE, SUGGEST_AGENT, SUGGEST_ARTIFACT, "info", note=note)
    except (Exception, SystemExit):
        pass


def strongest(classes: list[str]) -> str:
    """One session works every story it is given: the class of the most demanding one."""
    return max(classes, key=CLASSES.index) if classes else "standard"
