"""The execution graph: a plan the main session proposes, validated by the CLI before it runs.

The model proposes the tasks of a request (what, by which existing agent, after what, on which paths,
at which risk tier, with which evidence). `validate` decides whether the plan may run, from policy and
not from the plan's own claims:

  structure     unique task ids, known dependencies, no cycle.
  capability    each task's agent is one of the existing agents allowed for its capability (CAPABILITIES);
                an agent never takes a human-only capability, and only `human` does.
  risk          the minimum tier comes from the request's risk categories and the task's paths
                (config.json `sensitive_paths`). A task below it is an understatement and is refused.
                Missing risk is unknown, and unknown is not low: async-review.
  mandatory     every implementation task is followed (transitively) by a test task and a code review by
                nu-code-reviewer; at a sensitive risk, also a security review (nu-appsec-engineer or
                nu-security-architect); a database category needs a nu-database-engineer task.
  independence  a review task is not done by an agent, nor by a seat, that implemented what it reviews.
  ownership     two tasks with overlapping paths must be ordered by a dependency: no parallel edit of
                the same files. A task that edits files with no paths declared is unknown scope and
                cannot run beside anything.

The result holds the parallel layers (tasks with all dependencies in earlier layers and no shared
paths) and a sha256 of the canonical plan. `replan(old, new)` keeps the tasks whose definition and
whole dependency chain are unchanged (their evidence stays valid) and marks the rest to redo.

What this is not: a scheduler or a second state store. The CLI checks a proposed plan; the main
session runs it with the existing agents, and the stories, reviews and ledger stay the record.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path
from typing import Any

from . import paths as path_entries

TIERS = ("autonomous", "async-review", "hard-gate")
HUMAN = "human"

# capability -> the existing agents that may take it
CAPABILITIES: dict[str, tuple[str, ...]] = {
    "requirements": ("nu-interviewer", "nu-prd-creator", "nu-business-analyst", "nu-product-manager"),
    "architecture": ("nu-architect", "nu-tech-lead"),
    "threat-model": ("nu-security-architect",),
    "data-impact": ("nu-database-engineer", "nu-data-engineer", "nu-architect"),
    "design": ("nu-ux-researcher", "nu-ui-designer"),
    "implement": ("nu-developer", "nu-frontend-engineer", "nu-backend-engineer", "nu-fullstack-engineer",
                  "nu-database-engineer", "nu-mobile-engineer", "nu-devops-engineer", "nu-cloud-engineer",
                  "nu-data-engineer", "nu-dependency-engineer", "nu-content-writer"),
    "migration": ("nu-database-engineer",),
    "test": ("nu-qa-automation-engineer", "nu-qa-reviewer"),
    "environment": ("nu-environment-engineer",),
    "code-review": ("nu-code-reviewer",),
    "security-review": ("nu-appsec-engineer", "nu-security-architect", "nu-pentest-engineer"),
    "accessibility": ("nu-accessibility-engineer",),
    "performance": ("nu-performance-engineer",),
    "api-contract": ("nu-api-contract-engineer",),
    "compliance": ("nu-compliance-reviewer",),
    "rollback-analysis": ("nu-database-engineer", "nu-sre-engineer", "nu-release-agent"),
    "release": ("nu-release-agent", "nu-release-manager", "nu-integrator"),
    "docs": ("nu-technical-writer",),
    "human-decision": (HUMAN,),
    "signoff": (HUMAN,),
}
HUMAN_ONLY = {"human-decision", "signoff"}
REVIEW = {"code-review", "security-review"}
EDITING = {"implement", "migration"}
# request risk categories -> minimum tier; any category not listed is unknown and counts as sensitive
CATEGORY_TIER = {
    "ui": "autonomous", "docs": "autonomous", "content": "autonomous", "tests": "autonomous",
    "public-api": "async-review", "shared-module": "async-review", "infrastructure": "async-review",
    "database": "async-review", "migration": "async-review",
    "auth": "hard-gate", "authorization": "hard-gate", "payments": "hard-gate", "pii": "hard-gate",
    "secrets": "hard-gate",
}
SENSITIVE = {"auth", "authorization", "payments", "pii", "secrets"}
REQUIRED_TASK_KEYS = ("id", "objective", "capability", "agent")
# a risk category -> the capability a plan with an editing task must include for it
CONDITIONAL_CAPABILITY = {"ui": "accessibility", "public-api": "api-contract", "pii": "compliance",
                          "migration": "rollback-analysis", "auth": "threat-model", "authorization": "threat-model"}


def _rank(tier: str) -> int:
    return TIERS.index(tier) if tier in TIERS else -1


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _sensitive_hit(task_paths: list[str], patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(p.lower(), pat.lower()) for p in task_paths for pat in patterns)


def _ancestors(tasks: dict[str, dict], tid: str) -> set[str]:
    out: set[str] = set()
    stack = list(tasks[tid].get("depends_on") or [])
    while stack:
        d = stack.pop()
        if d in tasks and d not in out:
            out.add(d)
            stack.extend(tasks[d].get("depends_on") or [])
    return out


def _layers(tasks: dict[str, dict]) -> tuple[list[list[str]], list[str]]:
    """Kahn's order in layers; the ids left over are on a cycle."""
    indeg = {t: len([d for d in tasks[t].get("depends_on") or [] if d in tasks]) for t in tasks}
    layers: list[list[str]] = []
    ready = sorted(t for t, n in indeg.items() if n == 0)
    done: set[str] = set()
    while ready:
        layers.append(ready)
        done |= set(ready)
        ready = sorted(t for t in tasks if t not in done and all(d in done for d in tasks[t].get("depends_on") or []
                                                               if d in tasks))
    return layers, sorted(set(tasks) - done)


def _task_paths(t: dict[str, Any]) -> list[str]:
    """A task's `paths` as a list: one path written bare is a path, not its characters; anything else that
    is not a list is none (`validate` reports it)."""
    raw = t.get("paths") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(p) for p in raw] if isinstance(raw, list) else []


def validate(plan: dict[str, Any], *, sensitive_paths: list[str], seats: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """{"ok", "errors", "min_tier", "layers", "sha256"} for a proposed plan."""
    errors: list[str] = []
    seats = seats or {}
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        return {"ok": False, "errors": ["a plan is an object with a non-empty `tasks` list"], "layers": [],
                "min_tier": None, "sha256": None}
    if not str(plan.get("objective") or "").strip():
        errors.append("the plan names no objective")
    if not plan.get("acceptance"):
        errors.append("the plan lists no acceptance criteria")

    tasks: dict[str, dict] = {}
    for i, t in enumerate(plan["tasks"]):
        if not isinstance(t, dict) or any(not str(t.get(k) or "").strip() for k in REQUIRED_TASK_KEYS):
            errors.append(f"task #{i + 1}: needs {', '.join(REQUIRED_TASK_KEYS)}")
            continue
        if t["id"] in tasks:
            errors.append(f"task {t['id']}: the id is used twice")
            continue
        tasks[t["id"]] = t

    for tid, t in tasks.items():
        for d in t.get("depends_on") or []:
            if d not in tasks:
                errors.append(f"task {tid}: depends on {d}, which is not in the plan")
    layers, cyclic = _layers(tasks)
    if cyclic:
        errors.append(f"tasks {', '.join(cyclic)} depend on each other in a cycle")

    # risk: from the request's categories, unknown is not low
    cats = plan.get("risk")
    if not isinstance(cats, list) or not cats:
        cats, unknown = [], True
    else:
        unknown = False
    min_tier = "async-review" if unknown else "autonomous"
    for c in cats:
        floor = CATEGORY_TIER.get(str(c).lower(), "async-review")    # an unknown category counts as sensitive
        if _rank(floor) > _rank(min_tier):
            min_tier = floor
    sensitive = bool(SENSITIVE & {str(c).lower() for c in cats})

    seat_of = {a.lower(): s for s, agents in seats.items() for a in agents}
    for tid, t in tasks.items():
        cap, agent = t["capability"], t["agent"]
        allowed = CAPABILITIES.get(cap)
        if allowed is None:
            errors.append(f"task {tid}: capability {cap!r} is not one of {', '.join(sorted(CAPABILITIES))}")
            continue
        if agent not in allowed:
            errors.append(f"task {tid}: {agent} cannot take {cap}; it is for {', '.join(allowed)}")
        if agent == HUMAN and cap not in HUMAN_ONLY:
            errors.append(f"task {tid}: a human task is a decision or a sign-off, not {cap}")
        if not isinstance(t.get("paths") or [], (list, str)):
            errors.append(f"task {tid}: paths must be a list of paths")
        task_paths = _task_paths(t)
        for p in task_paths:
            try:
                path_entries.normalise(p)
            except ValueError as e:
                errors.append(f"task {tid}: path {p!r} is refused ({e})")
        tier = t.get("risk_tier")
        need = min_tier
        if _sensitive_hit(task_paths, sensitive_paths) and _rank(need) < _rank("async-review"):
            need = "async-review"
        if cap in EDITING and not task_paths and _rank(need) < _rank("async-review"):
            need = "async-review"                      # unknown scope is not low risk
        if tier not in TIERS:
            errors.append(f"task {tid}: risk_tier must be one of {', '.join(TIERS)}")
        elif _rank(tier) < _rank(need):
            errors.append(f"task {tid}: risk_tier {tier} understates the risk; at least {need}")
        if cap in EDITING and not t.get("evidence"):
            errors.append(f"task {tid}: names no required evidence (tests, a review, a measured diff)")

    # mandatory follow-up checks for every editing task
    downstream: dict[str, set[str]] = {tid: set() for tid in tasks}
    for tid in tasks:
        for a in _ancestors(tasks, tid):
            downstream[a].add(tid)
    for tid, t in tasks.items():
        if t["capability"] not in EDITING:
            continue
        after = {tasks[d]["capability"] for d in downstream[tid]}
        if "test" not in after:
            errors.append(f"task {tid}: no test task follows it")
        if "code-review" not in after:
            errors.append(f"task {tid}: no code review by nu-code-reviewer follows it")
        if sensitive and "security-review" not in after:
            errors.append(f"task {tid}: the request is sensitive ({', '.join(sorted(SENSITIVE & set(cats)))}); "
                          "no security review follows it")
    if {"database", "migration"} & {str(c).lower() for c in cats} and not any(
            t["agent"] == "nu-database-engineer" for t in tasks.values()):
        errors.append("the request touches the database and no task is nu-database-engineer's")
    # conditional specialists: the risk decides who must take part, not the plan's own claims
    lower = {str(c).lower() for c in cats}
    capabilities = {t["capability"] for t in tasks.values()}
    if any(t["capability"] in EDITING for t in tasks.values()):
        for cat, cap in CONDITIONAL_CAPABILITY.items():
            if cat in lower and cap not in capabilities:
                errors.append(f"the risk includes {cat}: the plan needs a {cap} task "
                              f"({', '.join(CAPABILITIES[cap])})")
        if min_tier == "hard-gate" and "signoff" not in capabilities:
            errors.append("the request is hard-gate: the plan needs a signoff task by a human before release")

    # independence: a reviewer did not implement what it reviews, by agent or by seat
    for tid, t in tasks.items():
        if t["capability"] not in REVIEW:
            continue
        for a in _ancestors(tasks, tid):
            if tasks[a]["capability"] not in EDITING:
                continue
            impl = tasks[a]["agent"]
            if impl == t["agent"]:
                errors.append(f"task {tid}: {t['agent']} would review its own work ({a})")
            elif seat_of.get(impl.lower()) and seat_of.get(impl.lower()) == seat_of.get(t["agent"].lower()):
                errors.append(f"task {tid}: {t['agent']} sits in the same seat as {impl} ({a}), whose work it reviews")

    # ownership: overlapping paths need an order; no declared paths on an editing task runs alone
    ids = sorted(tasks)
    for i, x in enumerate(ids):
        for y in ids[i + 1:]:
            tx, ty = tasks[x], tasks[y]
            if x in _ancestors(tasks, y) or y in _ancestors(tasks, x):
                continue
            px, py = _task_paths(tx), _task_paths(ty)
            ex, ey = tx["capability"] in EDITING, ty["capability"] in EDITING
            if not (ex or ey):
                continue
            if (ex and not px) or (ey and not py):
                errors.append(f"tasks {x} and {y}: one edits files with no paths declared; order them")
            elif ex and ey and path_entries.overlap(px, py):
                errors.append(f"tasks {x} and {y}: both edit overlapping paths and neither depends on the other")

    return {"ok": not errors, "errors": errors, "min_tier": min_tier, "layers": layers if not cyclic else [],
            "sha256": hashlib.sha256(_canon(plan).encode("utf-8")).hexdigest()}


def replan(old: dict[str, Any], new: dict[str, Any]) -> dict[str, list[str]]:
    """{"keep": [...], "redo": [...], "dropped": [...]}: a task is kept when it and every task it depends
    on, transitively, are defined the same in both plans; its evidence stays valid. Anything else is redone."""
    def index(plan: dict) -> dict[str, dict]:
        return {t["id"]: t for t in plan.get("tasks") or [] if isinstance(t, dict) and t.get("id")}
    o, n = index(old), index(new)
    keep, redo = [], []
    for tid in sorted(n):
        chain = {tid} | _ancestors(n, tid)
        same = all(c in o and _canon(o[c]) == _canon(n[c]) and (_ancestors(o, c) == _ancestors(n, c)) for c in chain)
        (keep if same else redo).append(tid)
    return {"keep": keep, "redo": redo, "dropped": sorted(set(o) - set(n))}


def load(path: Path) -> dict[str, Any]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"{path}: cannot read the plan ({e})")
