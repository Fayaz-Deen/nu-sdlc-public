"""The control loop, made deterministic.

The orchestrating skill (nu-sdlc-workflow) is prose executed by a model.
Everything here is the part of the loop that must not be left to prose:

  next     which story to work on next, or why to stop. Exit codes:
             0 work on the returned story
             3 awaiting a human (blocked stories, open decisions on a
               story or its epic, a hard-gate story waiting for sign-off,
               a story whose Stage 11 was deferred on a pending manual
               criterion, a story file that cannot be parsed)
             4 everything is Done
           No state folder is an error (exit 1), never 4.
             5 paused by a human (`nu-sdlc pause`)
           `next --parallel N --claimant <name>` returns up to N stories and
           claims each with a lease (claims.py). One more exit code:
             6 nothing free: every workable story is claimed by another worker
  route    a stage just failed for a story: retry (and with which agent),
           or exhausted -- in which case the story is moved to Blocked and
           a decision is deferred to a human. Bounded by
           triggers[stage].max_retries in stage-registry.json, counted
           from the last exhaustion. A Done story is never moved.
  pause    human kill switch; `next` stops until `nu-sdlc resume`.
  signoff  the one human-only write: a review carrying
           `Operator-Signoff: <name> <date>` for a hard-gate story.

`pause`, `resume`, `signoff`, `decision resolve`, `verify mark`, `profile set`
and `pr open` are human-only: the PreToolUse hook blocks an agent from running them.
The human runs them in a terminal. That is the line between the system
doing the work and the human driving.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import artifacts, claims, decisions, gitio, human, index, memory, profile, status
from .artifacts import Artifact, load_all, load_config, state_root
from .memory import Event

REGISTRY_NAME = "stage-registry.json"
DEFAULT_MAX_RETRIES = 1
DEFAULT_MAX_STORIES_PER_RUN = 20
_TERMINAL = "Done"
_ROUTE_AGENT = "nu-sdlc"           # reserved: `nu-sdlc log` refuses it
_EXHAUSTED = "exhausted after"

EXIT_WORK, EXIT_AWAITING_HUMAN, EXIT_ALL_DONE, EXIT_PAUSED, EXIT_CLAIMED = 0, 3, 4, 5, 6


# ---------- registry ----------

def registry_path(root: Path) -> Path:
    return state_root(root) / REGISTRY_NAME


def bundled_registry_path() -> Path | None:
    p = Path(__file__).resolve().parent.parent / "agents" / "_contracts" / REGISTRY_NAME
    return p if p.is_file() else None


def load_registry(root: Path) -> dict[str, Any]:
    """The copy `nu-sdlc install` put in the state root; else the bundled one
    from a nu-sdlc checkout; else an empty registry (every route exhausts
    immediately, which is the safe default)."""
    for p in (registry_path(root), bundled_registry_path()):
        if p and p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def load_seats(root: Path) -> dict[str, list[str]]:
    """Seat -> its agents, from the first registry that has a seat table: a copy installed before
    the table existed falls back to the bundled one."""
    for p in (registry_path(root), bundled_registry_path()):
        if p and p.is_file():
            seats = json.loads(p.read_text(encoding="utf-8")).get("seats")
            if seats:
                return seats
    return {}


def seat_key(seats: dict[str, list[str]], name: str) -> str:
    """What independence compares: the seat of a seat name or of an agent (any case), else the name
    itself -- an unknown name in an old review is its own seat, independent only of another name."""
    n = (name or "").strip()
    for seat, agents in seats.items():
        if n.lower() == seat.lower() or n.lower() in (a.lower() for a in agents):
            return f"seat:{seat}"
    return f"name:{n}"


# keys the code itself logs under that are not registry stages: the session hooks, pause and
# resume, `decision decide` and `resolve`, and `profile set`
INTERNAL_STAGES = ("session", "loop", decisions.LEDGER_STAGE, "profile")


def log_stage_problem(root: Path, stage: str) -> str | None:
    """Why `nu-sdlc log` may not log under `stage`, or None. A stage is a registry stage, a registry
    workflow key or an internal key. Without any registry only the internal keys are accepted."""
    if stage in INTERNAL_STAGES:
        return None
    registry = load_registry(root)
    known = [row["stage"] for row in registry.get("stages") or []] + list(registry.get("workflows") or {})
    if not known:
        return f"no stage registry at {registry_path(root)}; run `nu-sdlc install`, then log again"
    if stage not in known:
        return f"unknown stage {stage!r}; the stages are: {', '.join([*known, *INTERNAL_STAGES])}"
    return None


def trigger_for(registry: dict[str, Any], stage: str) -> dict[str, Any]:
    t = dict((registry.get("triggers") or {}).get(stage) or {})
    t.setdefault("max_retries", DEFAULT_MAX_RETRIES)
    return t


def routing(root: Path, stage: str) -> dict[str, Any]:
    """One stage of the registry: who owns it, the specialists it may invoke, and where a failure goes."""
    registry = load_registry(root)
    rows = {row["stage"]: row for row in registry.get("stages") or []}
    workflows = registry.get("workflows") or {}   # discover, hotfix, maintain: keys that are not numbered stages
    if stage in workflows:
        return {"stage": stage, "agent": workflows[stage].get("agent", ""),
                "specialists": workflows[stage].get("specialists", []), **trigger_for(registry, stage)}
    if stage not in rows:
        raise SystemExit(f"unknown stage {stage!r}; the stages are: {', '.join([*rows, *workflows]) or 'none (no registry)'}")
    return {"stage": stage, "agent": rows[stage].get("agent", ""),
            "specialists": (registry.get("specialist_routing") or {}).get(stage, []),
            **trigger_for(registry, stage)}


# ---------- pause ----------

def _pause_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "paused.json"


def paused(root: Path) -> dict[str, Any] | None:
    p = _pause_path(root)
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"by": "?", "ts": "?", "note": "unreadable paused.json -- treated as paused"}
    return d if d.get("paused") else None


def pause(root: Path, by: str, note: str = "") -> dict[str, Any]:
    human.require_human("pause")
    if human.override_name():
        note = f"{note} [NU_SDLC_HUMAN={human.override_name()}]".strip()
    d = {"paused": True, "by": by, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note}
    p = _pause_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    memory.log_event(root, "loop", by, "", "deferred", note=f"paused: {note}".strip())
    return d


def resume(root: Path, by: str) -> dict[str, Any]:
    human.require_human("resume")
    p = _pause_path(root)
    if p.exists():
        p.write_text(json.dumps({"paused": False, "by": by}, indent=2) + "\n", encoding="utf-8")
    memory.log_event(root, "loop", by, "", "ok", note="resumed")
    return {"paused": False, "by": by}


# ---------- next ----------

_PER_TICKET_ORDER = ["08-dependencies", "09-planning", "07-design", "10-implementation", "11-verification", "12-release"]


def _resume_at(s: Artifact, last: Event | None) -> str:
    """Which stage the loop enters for this story. Derived from status and the
    last ledger event, so a Verified story goes straight to 12 and an
    interrupted one resumes where it stopped instead of restarting at 08."""
    if s.status == "Verified":
        return "12-release"
    if last and last["stage"] == "11-verification" and last["outcome"] == "deferred" and s.status == "In Progress":
        return "11-verification"                         # manual AC now marked: review and transition, not re-implement
    if last and last["stage"] in _PER_TICKET_ORDER:
        st = last["stage"]
        if last["outcome"] in ("started", "fail"):
            return st                                   # interrupted or retrying inside this stage
        if last["outcome"] == "ok":                      # completed this stage: the next one
            i = _PER_TICKET_ORDER.index(st)
            if st == "09-planning" and s.status == "Ready":
                return "10-implementation"               # 07 only if the 08/09 output flags a UI surface
            return _PER_TICKET_ORDER[min(i + 1, len(_PER_TICKET_ORDER) - 1)]
    return {"Ready": "10-implementation", "In Progress": "10-implementation"}.get(s.status, "08-dependencies")  # Draft, no history


def _last_event(root: Path, story_id: str) -> Event | None:
    """The last event that moved the story. `info` events record a fact and are skipped."""
    ev = [e for e in memory.read_events(root, artifact_id=story_id) if e["outcome"] != "info"]
    return ev[-1] if ev else None


def _depends_on(s: Artifact) -> list[str]:
    return artifacts.depends_on(s)


def _paused_stop(root: Path) -> tuple[int, dict[str, Any]] | None:
    if (pz := paused(root)) is None:
        return None
    return EXIT_PAUSED, {"action": "stop", "reason": "paused", "by": pz.get("by"), "since": pz.get("ts"), "note": pz.get("note", "")}


def _require_state(root: Path) -> None:
    """Without a state folder there is nothing to work and nothing done: an error, never exit 4."""
    if not (state_root(root) / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {Path(root).resolve()} -- run `nu-sdlc init` first")


def next_story(root: Path) -> tuple[int, dict[str, Any]]:
    """See module docstring for the contract."""
    _require_state(root)
    if (stop := _paused_stop(root)) is not None:
        return stop
    work, stop = _scan(root, 1, {})
    return (EXIT_WORK, work[0]) if work else stop


def next_stories(root: Path, n: int, claimant: str) -> tuple[int, dict[str, Any]]:
    """Up to n workable stories by the rules of `next_story`, each claimed for `claimant`.
    A story is workable only when every dependency is Done, so no story in the set
    depends on another in the set. The claims lock is held from the read to the claim:
    two calls at once never get the same story."""
    if n < 1:
        raise SystemExit(f"--parallel {n!r} must be a positive integer")
    if not claimant.strip():
        raise SystemExit("next --parallel needs --claimant <name>")
    _require_state(root)
    if (stop := _paused_stop(root)) is not None:
        return stop
    with claims.locked(root):
        # a claimant gets its own claimed stories again (a restart resumes them) and the lease is renewed
        others = {k: v for k, v in claims.active(root).items() if v.get("claimant") != claimant}
        work, stop = _scan(root, n, others)
        if not work:
            return stop
        leases = claims.add(root, [w["story"] for w in work], claimant)
    return EXIT_WORK, {"action": "work", "claimant": claimant,
                       "stories": [{**w, "claim_expires": leases[w["story"]]["expires"]} for w in work]}


def _scan(root: Path, limit: int, claimed: dict[str, dict[str, str]]) -> tuple[list[dict[str, Any]], tuple[int, dict[str, Any]]]:
    """The first `limit` workable stories that are not in `claimed`, and the stop result
    to return when there is none."""
    cfg = load_config(root)
    stories = load_all(root, "story")
    by_id = {s.id: s for s in stories}
    open_decisions = decisions.open_story_ids(root)       # one read, not one per story; holds epic ids too
    # an epic's open decision and a story file that cannot be read both wait for a human
    awaiting: list[dict[str, str]] = [
        {"epic": e.id, "why": "open decision on the epic -- `nu-sdlc decision list`; its stories wait for the answer"}
        for e in load_all(root, "epic") if e.id in open_decisions]
    awaiting += [{"story": p.name, "why": "cannot be parsed -- a human fixes the file; `nu-sdlc gate` reports it"}
                 for p in artifacts.unparsable(root, "story")]
    if not stories and not awaiting:
        return [], (EXIT_ALL_DONE, {"action": "stop", "reason": "no-stories"})

    work: list[dict[str, Any]] = []
    held: dict[str, dict[str, str]] = {}
    waiting_on_deps: list[dict[str, str]] = []
    reviews: dict[str, list[Artifact]] | None = None      # read on the first Verified story only
    for s in stories:  # load_all sorts by filename, and ids are time-sortable
        if s.status == _TERMINAL:
            continue
        if s.status not in artifacts.STATUSES:
            awaiting.append({"story": s.id, "why": f"Status {s.status!r} is not valid -- hand-edited? `nu-sdlc gate` reports it; a human fixes the file"})
            continue
        if s.status == "Blocked":
            awaiting.append({"story": s.id, "why": "Blocked -- a human resolves the deferred decision, then `nu-sdlc transition <id> <status>` and `nu-sdlc resume` if paused"})
            continue
        if s.id in open_decisions:
            awaiting.append({"story": s.id, "why": "open decision -- `nu-sdlc decision list` / `nu-sdlc decision resolve`"})
            continue
        if s.fields.get("Epic") in open_decisions:
            awaiting.append({"story": s.id, "why": f"open decision on its epic {s.fields['Epic']} -- `nu-sdlc decision list`"})
            continue
        unmet = [d for d in _depends_on(s) if d not in by_id or by_id[d].status != _TERMINAL]
        if unmet:
            unknown = [d for d in unmet if d not in by_id]
            if unknown:
                awaiting.append({"story": s.id, "why": f"Depends-On names unknown story {', '.join(unknown)} -- fix with `nu-sdlc depends`"})
            elif any(by_id[d].status == "Blocked" for d in unmet):
                awaiting.append({"story": s.id, "why": f"depends on Blocked {', '.join(unmet)}"})
            else:
                waiting_on_deps.append({"story": s.id, "why": f"waiting on {', '.join(unmet)}"})
            continue
        last = _last_event(root, s.id)
        if s.status == "Verified":
            if reviews is None:
                reviews = status.reviews_by_story(root)
            problems = status.problems(root, s, "Done", reviews=reviews, open_decisions=open_decisions)
            if problems and all("Operator-Signoff" in p_ for p_ in problems):
                awaiting.append({"story": s.id, "why": f"hard-gate: needs `nu-sdlc signoff {s.id} --by <name>` from a human"})
                continue
        if (s.status == "Verified" and last and last["stage"] == "12-release"
                and last["outcome"] == "deferred" and last["note"].startswith("pr:")
                and profile.effective(root)["integration"] == "pr"):
            branch = s.fields.get("Branch", "")
            pushed = gitio.out(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}")
            if s.fields.get("PR") and pushed and pushed != gitio.branch_tip(root, branch):
                why = f"pull request open, new commits not pushed -- a human runs `nu-sdlc pr open {s.id}` again"
            elif s.fields.get("PR"):
                why = f"pull request open -- run `nu-sdlc pr sync {s.id}` after a review or the merge"
            else:
                why = f"pull request -- a human runs `nu-sdlc pr open {s.id}`"
            awaiting.append({"story": s.id, "why": why})
            continue
        if last and last["stage"] == "11-verification" and last["outcome"] == "deferred":
            pending = [str(ac.n) for ac in s.acs if (not ac.verify or ac.verify == "manual") and not ac.passed]
            if pending:
                awaiting.append({"story": s.id, "why": f"manual AC{', AC'.join(pending)} pending -- a human runs `nu-sdlc verify mark {s.id} --ac <n> --by <name>`"})
                continue
        if s.id in claimed:
            held[s.id] = claimed[s.id]
            continue
        work.append({
            "action": "work",
            "story": s.id,
            "title": s.title,
            "status": s.status,
            "tier": s.tier or cfg["tier_default"],
            "epic": s.fields.get("Epic", ""),
            "resume_at": _resume_at(s, last),
            "last_event": ({"stage": last["stage"], "outcome": last["outcome"], "ts": last["ts"], "note": last["note"]} if last else None),
            "max_stories_per_run": cfg.get("max_stories_per_run", DEFAULT_MAX_STORIES_PER_RUN),
        })
        if len(work) >= limit:
            break
    if work:
        return work, (EXIT_WORK, work[0])
    if held:
        # work is going on elsewhere; stories waiting on it are not a cycle
        return [], (EXIT_CLAIMED, {"action": "stop", "reason": "claimed", "claimed": held, "stories": awaiting})
    if waiting_on_deps:
        # nothing workable, yet stories are waiting on each other: a cycle, or deps that can
        # never complete. Never report this as all-done.
        awaiting.extend({"story": w["story"], "why": w["why"] + " -- unresolvable (cycle?); fix with `nu-sdlc depends`"} for w in waiting_on_deps)
    if awaiting:
        return [], (EXIT_AWAITING_HUMAN, {"action": "stop", "reason": "awaiting-human", "stories": awaiting})
    return [], (EXIT_ALL_DONE, {"action": "stop", "reason": "all-done"})


# ---------- route ----------

def route_failure(root: Path, stage: str, story_id: str, note: str = "") -> dict[str, Any]:
    """Records the failure, then: retry with triggers[stage].on_fail while
    attempts <= max_retries; otherwise Blocked + a deferred decision."""
    story = artifacts.find(root, story_id)
    trig = trigger_for(load_registry(root), stage)
    events = memory.read_events(root, stage=stage, artifact_id=story_id)
    # count from the last exhaustion: a human has acted since, so the retries start again. The
    # exhaustion event is written under the reserved name, so an agent cannot log a reset.
    since = max((i + 1 for i, e in enumerate(events) if e["agent"] == _ROUTE_AGENT and e["outcome"] == "deferred"
                 and e["note"].startswith(_EXHAUSTED)), default=0)
    attempt = sum(1 for e in events[since:] if e["outcome"] == "fail") + 1
    memory.log_event(root, stage, trig.get("on_fail", "orchestrator"), story_id, "fail", note=note)
    if attempt <= int(trig.get("max_retries", DEFAULT_MAX_RETRIES)):
        return {"action": "retry", "stage": stage, "story": story_id, "agent": trig.get("on_fail"),
                "attempt": attempt, "max_retries": trig.get("max_retries", DEFAULT_MAX_RETRIES)}
    errs: list[str] = []
    if story.kind != "story":
        state = f"{story.kind} (not transitioned; decision deferred)"
    elif story.status == _TERMINAL:
        state = "Done (not transitioned; decision deferred)"    # a released story is never moved back
    else:
        errs = status.transition(root, story_id, "Blocked")   # Blocked has no preconditions; errs stays empty
        state = "Blocked" if not errs else story.status
    q = f"{stage} failed {attempt} time(s) for {story_id}" + (f": {note}" if note else "")
    d = decisions.defer(root, story_id, q, ["retry after a human change", "re-scope the story", "abandon the story"],
                        asked_by=f"nu-sdlc route ({stage})")
    memory.log_event(root, stage, _ROUTE_AGENT, story_id, "deferred", note=f"{_EXHAUSTED} {attempt}; decision {d['id']}")
    index.write(root)
    return {"action": "exhausted", "stage": stage, "story": story_id, "attempt": attempt,
            "max_retries": trig.get("max_retries", DEFAULT_MAX_RETRIES),
            "status": state, "decision": d["id"], "transition_errors": errs}


# ---------- signoff ----------

def signoff(root: Path, story_id: str, by: str, date: str | None = None) -> Artifact:
    human.require_human("signoff")
    story = artifacts.find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}")
    date = date or artifacts.today()
    r = artifacts.new_artifact(
        root, "review", f"Operator sign-off {story_id}",
        fields={"Story": story_id, "Author": "nu-release-agent", "Reviewer": by, "Verdict": "pass"},
        body=f"Release sign-off by {by}.\n\nOperator-Signoff: {by} {date}\n",
    )
    memory.log_event(root, "12-release", by, story_id, "ok",
                     note=f"operator sign-off {r.id}" + (f" [NU_SDLC_HUMAN={human.override_name()}]" if human.override_name() else ""))
    index.write(root)
    return r
