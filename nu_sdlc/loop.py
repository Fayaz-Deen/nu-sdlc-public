"""The control loop, made deterministic.

The orchestrating skill (nu-sdlc-workflow) is prose executed by a model.
Everything here is the part of the loop that must not be left to prose:

  next     which story to work on next, or why to stop. Exit codes:
             0 work on the returned story (with `"stale": true` and its age
               when its last stage was left at `started`: the former run died)
             3 awaiting a human (blocked stories, open decisions on a
               story or its epic, a hard-gate story waiting for sign-off,
               a story whose Stage 11 was deferred on a pending manual
               criterion, a story file that cannot be parsed, a story that
               depends on an Abandoned one, a story whose recorded spend reached
               `budget.usd_per_story`), reason `budget` (the recorded spend reached
               `budget.usd_total`, usage.py), or reason `session-limit`:
               `max_stories_per_run` distinct stories were handed out since
               the last `session started` event (0 = no limit). `next` logs
               an `info` event (stage `loop`, note `handed out`) per story it
               hands out, so the count survives a restart; a story already
               handed out in the session is still returned.
             4 everything is Done or Abandoned
           No state folder is an error (exit 1), never 4.
             5 paused by a human (`nu-sdlc pause`)
           `next --parallel N --claimant <name>` returns up to N stories of one
           `plan` parallel group (a story without Blast-Radius comes alone; the
           claimant's own claims come back as they are) and claims each with a
           lease (claims.py). One more exit code:
             6 nothing free: every workable story is claimed by another worker
  plan     read-only: every open story with the stage and agent the loop
           would start and what it waits for, the stories ready now in the
           order `next` hands them out, the groups that may run together,
           what waits for a human, and the session budget. Computed from the
           same facts as `next` (`_facts`, `_rows`); writes nothing.
  agents   read-only: each agent file's frontmatter joined with the registry.
  route    a stage just failed for a story: retry (and with which agent),
           reassess before the last retry when the trigger names a
           `reassess` agent and `max_retries` is 2 or more (that agent
           diagnoses, then `then` retries; not an extra attempt); the
           last retry names `model` when the trigger has `escalate_model`; or
           exhausted -- in which case the story is moved to Blocked and
           a decision is deferred to a human. Bounded by
           triggers[stage].max_retries in stage-registry.json, counted
           from the last exhaustion. A Done story is never moved. Each routed
           failure writes one `route verdict ok|failed ...` under `nu-sdlc` (C1).
  pause    human kill switch; `next` stops until `nu-sdlc resume`.
  signoff  the one human-only write: a review carrying
           `Operator-Signoff: <name> <date>` for a hard-gate story.

`pause`, `resume`, `signoff`, `decision resolve`, `verify mark`, `profile set`,
`pr open` and `transition <id> Abandoned` are human-only: the PreToolUse hook blocks an agent
from running them.
The human runs them in a terminal. That is the line between the system
doing the work and the human driving.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import artifacts, claims, decisions, gitio, human, index, memory, models, paths, profile, scan, status, usage
from .artifacts import CLOSED, Artifact, load_all, load_config, state_root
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
FEEDBACK_STAGE = "feedback"
INTERNAL_STAGES = ("session", "loop", decisions.LEDGER_STAGE, "profile", FEEDBACK_STAGE)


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


def release_log_problem(root: Path, stage: str, artifact_id: str, outcome: str) -> str | None:
    """Why `nu-sdlc log 12-release ... <US-id> ok` may not be logged, or None: a release `ok` says the
    story shipped, so the story must be Done. An epic, an empty id and other outcomes are not checked."""
    if stage != "12-release" or outcome != "ok" or not artifact_id:
        return None
    try:
        s = artifacts.find(root, artifact_id)
    except SystemExit:
        return None
    if s.kind != "story" or s.status == _TERMINAL:
        return None
    return (f"{artifact_id} is {s.status}, not Done: a release `ok` is logged only after the story is Done. "
            "Local integration: `nu-integrator` merges, then `nu-sdlc transition <US-id> Done`, then the log. "
            "Pull request: `nu-sdlc pr preview` logged `deferred`, which holds the story until `nu-sdlc pr sync` "
            "sees the merge. Hard-gate: log `deferred` until a human signs off.")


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


_CITED = re.compile(r"\bauth=([0-9a-f]{16})$")


def paused(root: Path) -> dict[str, Any] | None:
    p = _pause_path(root)
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"by": "?", "ts": "?", "note": "unreadable paused.json -- treated as paused"}
        if d.get("paused"):
            return d
    # the file says not paused, or is gone: the last pause or resume in the ledger that cites a human's
    # authorization decides, so editing or deleting the file, or a forged event, lifts no pause
    for e in reversed(memory.read_events(root, stage="loop")):
        m = _CITED.search(e["note"])
        # a pause only stops work: it holds even when its human is no longer in config.json `humans`
        if m and e["outcome"] == "deferred" and human.cited_problem(root, m[1], "pause", "repo",
                                                                    enrolled_only=False) is None:
            return {"paused": True, "by": e["agent"], "ts": e["ts"], "note": e["note"], "auth": m[1]}
        if m and e["outcome"] == "ok" and human.cited_problem(root, m[1], "resume", "repo") is None:
            return None
    return None


def pause(root: Path, by: str | None = None, note: str = "") -> dict[str, Any]:
    """A human stops `next`, after the passphrase at a terminal; the file and the event cite it."""
    by = human.default_name(root, by)
    nonce = human.authorize(root, "pause", "repo", by, detail="pause the loop: `nu-sdlc next` stops until a resume")
    d = {"paused": True, "by": by, "ts": human.now(), "note": note, "auth": nonce}
    p = _pause_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    memory.log_event(root, "loop", by, "", "deferred", note=f"{f'paused: {note}'.strip()} {human.cite(nonce)}")
    return d


def resume(root: Path, by: str | None = None) -> dict[str, Any]:
    by = human.default_name(root, by)
    nonce = human.authorize(root, "resume", "repo", by, detail="lift the pause: `nu-sdlc next` hands out work again")
    p = _pause_path(root)
    if p.exists():
        p.write_text(json.dumps({"paused": False, "by": by, "auth": nonce}, indent=2) + "\n", encoding="utf-8")
    memory.log_event(root, "loop", by, "", "ok", note=f"resumed {human.cite(nonce)}")
    return {"paused": False, "by": by}


# ---------- next and plan ----------

_PER_TICKET_ORDER = ["08-dependencies", "09-planning", "07-design", "10-implementation", "11-verification", "12-release"]
_HANDED_OUT = "handed out"      # the `info` note `next` logs under stage `loop` for each story it hands out
_LANES = artifacts.SHORT_PATH_ORIGINS    # an epic Origin that names a lane; every other epic takes the full pipeline


def _resume_at(s: Artifact, last: Event | None) -> str:
    """Which stage the loop enters for this story. Derived from status and the
    last ledger event, so a Verified story goes straight to 12 and an
    interrupted one resumes where it stopped instead of restarting at 08."""
    if s.status == "Verified":
        return "12-release"
    if last and last["stage"] == "11-verification" and last["outcome"] == "deferred" and s.status == "In Progress":
        return "11-verification"                         # manual AC now marked: review and transition, not re-implement
    if (last and last["stage"] == "11-verification" and last["outcome"] == "fail" and s.status == "In Progress"
            and last["note"].startswith(REVERIFY_ROUTE)):
        return "10-implementation"                       # a failed release re-check: the code changes first
    if last and last["stage"] in _PER_TICKET_ORDER:
        st = last["stage"]
        if last["outcome"] in ("started", "fail"):
            return st                                   # interrupted or retrying inside this stage
        if last["outcome"] in ("ok", "skipped"):         # completed (or skipped) this stage: the next one
            i = _PER_TICKET_ORDER.index(st)
            if st == "09-planning" and s.status == "Ready":
                return "10-implementation"               # 07 only if the 08/09 output flags a UI surface
            if st == "11-verification":
                return "11-verification"                 # it ends with the move to Verified, handled above: an `ok` alone is not it
            return _PER_TICKET_ORDER[min(i + 1, len(_PER_TICKET_ORDER) - 1)]
    return {"Ready": "10-implementation", "In Progress": "10-implementation"}.get(s.status, "08-dependencies")  # Draft, no history


def _depends_on(s: Artifact) -> list[str]:
    return artifacts.depends_on(s)


def _blast_radius(s: Artifact) -> list[str]:
    """The story's `Blast-Radius` field: the files and folders the change may touch."""
    return paths.declared(s)


def _radius(root: Path, f: dict[str, Any], s: Artifact) -> tuple[list[str] | None, str]:
    """Declared plus measured paths, or None and why the story runs alone (paths.effective)."""
    return paths.effective(root, s, f.setdefault("paths", {}))


def _paused_stop(root: Path) -> tuple[int, dict[str, Any]] | None:
    if (pz := paused(root)) is None:
        return None
    return EXIT_PAUSED, {"action": "stop", "reason": "paused", "by": pz.get("by"), "since": pz.get("ts"), "note": pz.get("note", "")}


def _require_state(root: Path) -> None:
    """Without a state folder there is nothing to work and nothing done: an error, never exit 4."""
    if not (state_root(root) / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {Path(root).resolve()} -- run `nu-sdlc init` first")


def _handed_out(events: list[Event]) -> list[str]:
    """The stories `next` handed out in this session, in order: since the last `session started` event
    (the SessionStart hook logs it), or since the ledger began when there is none."""
    since = max((i + 1 for i, e in enumerate(events) if e["stage"] == "session" and e["outcome"] == "started"),
                default=0)
    out: list[str] = []
    for e in events[since:]:
        if (e["stage"] == "loop" and e["agent"] == _ROUTE_AGENT and e["note"] == _HANDED_OUT
                and e["artifact_id"] not in out):
            out.append(e["artifact_id"])
    return out


def _facts(root: Path) -> dict[str, Any]:
    """What `next` and `plan` decide from, each file read once, so the two cannot disagree."""
    cfg = load_config(root)
    stories = load_all(root, "story")
    open_ids: dict[str, list[str]] = {}
    for d in decisions.load(root):
        if d["status"] == "open":
            open_ids.setdefault(d["story"], []).append(d["id"])
    events = memory.read_events(root)
    last: dict[str, Event] = {}
    for e in events:
        if e["outcome"] != "info":                # an `info` event records a fact; it does not move the story
            last[e["artifact_id"]] = e
    try:
        live = claims.active(root)
    except SystemExit:                            # an unreadable claims file holds no story here; `next --parallel` reports it
        live = {}
    limit = cfg.get("max_stories_per_run", DEFAULT_MAX_STORIES_PER_RUN)
    handed = _handed_out(events)
    spent = usage.spend(events)
    from . import release                          # release reads the loop's config helpers
    failing = release.post_deploy_failure(root)
    hotfix = {e.id for e in load_all(root, "epic") if e.fields.get("Origin") == "hotfix"} if failing else set()
    return {"cfg": cfg, "stories": stories, "by_id": {s.id: s for s in stories}, "open": open_ids,
            "post_deploy": failing, "hotfix_epics": hotfix,
            "last": last, "live": live, "handed": handed, "now": time.time(), "reviews": None, "spend": spent,
            "budget": {"stories_handed_out": len(handed), "max_stories_per_run": limit,
                       "remaining": max(limit - len(handed), 0) if limit else None}}


def _why(kind: str, detail: str, human_: bool = True, **extra: Any) -> dict[str, Any]:
    return {"kind": kind, "detail": detail, "human": human_, **extra}


def _stale(f: dict[str, Any], s: Artifact) -> dict[str, Any] | None:
    """The run of `s` left at `started` longer than `stale_started_minutes`, with nothing after it that
    moved the story; never while a claim on the story is live."""
    last = f["last"].get(s.id)
    if s.id in f["live"] or not last or last["outcome"] != "started":
        return None
    secs = f["now"] - memory._epoch(last["ts"])
    if secs <= f["cfg"]["stale_started_minutes"] * 60:
        return None
    return {"stage": last["stage"], "agent": last["agent"], "age_minutes": int(secs // 60)}


def _dependency(by_id: dict[str, Artifact], s: Artifact) -> Iterator[dict[str, Any]]:
    unmet = [d for d in _depends_on(s) if d not in by_id or by_id[d].status != _TERMINAL]
    if not unmet:
        return
    unknown = [d for d in unmet if d not in by_id]
    gone = [d for d in unmet if d in by_id and by_id[d].status == "Abandoned"]
    if unknown:
        yield _why("dependency", f"Depends-On names unknown story {', '.join(unknown)} -- fix with `nu-sdlc depends`", ids=unmet)
    elif gone:
        yield _why("dependency", f"depends on an abandoned story {', '.join(gone)} -- a human re-scopes it with "
                                 "`nu-sdlc depends` or abandons it too", ids=unmet)
    elif any(by_id[d].status == "Blocked" for d in unmet):
        yield _why("dependency", f"depends on Blocked {', '.join(unmet)}", ids=unmet)
    else:
        yield _why("dependency", f"waiting on {', '.join(unmet)}", False, ids=unmet)


def _claimed_paths(root: Path, f: dict[str, Any], s: Artifact,
                   claimed: dict[str, dict[str, str]]) -> Iterator[dict[str, Any]]:
    """`s` waits for each open story another claimant holds that it could not share a `plan` group
    with: unknown paths on either side, overlapping declared or measured paths, or a dependency."""
    mine, why_mine = _radius(root, f, s)
    for oid, lease in claimed.items():
        o = f["by_id"].get(oid)
        if o is None or o.status in artifacts.CLOSED:
            continue
        theirs, why_theirs = _radius(root, f, o)
        if mine is None:
            why = why_mine
        elif theirs is None:
            why = why_theirs
        elif paths.overlap(mine, theirs):
            why = "their paths overlap (Blast-Radius or changed files)"
        elif oid in _reach(f["by_id"], s.id) or s.id in _reach(f["by_id"], oid):
            why = "a Depends-On links them"
        else:
            continue
        holder = lease.get("claimant")
        yield _why("claimed-paths", f"waits for {oid}, held by {holder}: {why} -- it comes once {oid} is freed",
                   False, waits_for=oid, holder=holder)


def _waits_for(root: Path, f: dict[str, Any], s: Artifact, claimed: dict[str, dict[str, str]]) -> Iterator[dict[str, Any]]:
    """Why `s` cannot be worked now, in the order `next` reports the first. A `stale-run` comes last
    and holds nothing: `next` hands the story out to resume inside the stage."""
    if s.status not in artifacts.STATUSES:
        yield _why("invalid-status", f"Status {s.status!r} is not valid -- hand-edited? `nu-sdlc gate` reports it; a human fixes the file")
        return
    if s.status == "Blocked":
        yield _why("blocked", "Blocked -- a human resolves the deferred decision, then `nu-sdlc transition <id> <status>` and `nu-sdlc resume` if paused")
    if s.id in f["open"]:
        yield _why("decision", "open decision -- `nu-sdlc decision list` / `nu-sdlc decision resolve`", decisions=f["open"][s.id])
    if (ep := s.fields.get("Epic")) in f["open"]:
        yield _why("decision", f"open decision on its epic {ep} -- `nu-sdlc decision list`", decisions=f["open"][ep])
    yield from _dependency(f["by_id"], s)
    if (bad := f.get("post_deploy")) and s.status not in CLOSED and s.fields.get("Epic") not in f["hotfix_epics"]:
        yield _why("post-deploy", f"release {bad['tag']} fails its post-deploy smoke in {bad['env']}: only hotfix work "
                                  "goes on -- a human rolls back (`nu-sdlc release rollback`, then `release smoke` on the "
                                  "release rolled back to) or opens a hotfix (`/nu-sdlc hotfix`), and a passing "
                                  "`release smoke` lifts this")
    if s.status not in CLOSED and usage.story_exhausted(f["cfg"], f["spend"], s.id):
        yield _why("budget", f"recorded spend {f['spend']['by_story'].get(s.id, 0.0)} USD reached budget.usd_per_story "
                             f"{usage.limits(f['cfg'])['usd_per_story']} -- a human raises it with "
                             "`nu-sdlc profile set budget.usd_per_story <usd>`")
    last = f["last"].get(s.id)
    if s.status == "Verified":
        if f["reviews"] is None:                  # read on the first Verified story only
            f["reviews"], f["security"] = status.reviews_by_story(root), status.security_reviewed(root)
        problems = status.problems(root, s, "Done", reviews=f["reviews"], open_decisions=set(f["open"]),
                                   security=f["security"], cache=f.setdefault("paths", {}))
        if problems and all("Operator-Signoff" in p_ for p_ in problems):
            yield _why("signoff", f"hard-gate: needs `nu-sdlc signoff {s.id} --by <name>` from a human")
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
        yield _why("pull-request", why)
    if last and last["stage"] == "11-verification" and last["outcome"] == "deferred":
        pending = [ac.n for ac in s.acs if (not ac.verify or ac.verify == "manual") and not ac.passed]
        if pending:
            yield _why("manual-criterion", f"manual AC{', AC'.join(map(str, pending))} pending -- a human runs "
                                           f"`nu-sdlc verify mark {s.id} --ac <n> --by <name>`", acs=pending)
    for oid in paths.late_overlaps(root, s, f["stories"], f.setdefault("paths", {})):
        yield _why("overlap", f"overlap with {oid}, whose branch started first: it waits until {oid} is merged, "
                              "then rebases on the base branch", False, waits_for=oid)
    if s.id in claimed:
        lease = claimed[s.id]
        yield _why("claimed", f"claimed by {lease.get('claimant')} until {lease.get('expires')}", False,
                   holder=lease.get("claimant"), expires=lease.get("expires"))
    else:
        yield from _claimed_paths(root, f, s, claimed)
    if (stale := _stale(f, s)) is not None:
        yield _why("stale-run", f"{stale['stage']} started {stale['age_minutes']} min ago by {stale['agent']} and "
                                "nothing came after: the run died; `next` hands the story out to resume it", False, **stale)


def _holds(reasons: list[dict[str, Any]]) -> bool:
    return any(r["kind"] != "stale-run" for r in reasons)


def _rows(root: Path, f: dict[str, Any], claimed: dict[str, dict[str, str]], *,
          every_reason: bool) -> Iterator[tuple[Artifact, list[dict[str, Any]]]]:
    """Each story that is not Done or Abandoned, with what holds it, in the order `next` hands stories
    out. `next` takes the reasons up to the first that holds; `plan` takes every one. The session
    budget is spent here in that order: once it is spent, a story `next` has not handed out in this
    session waits for a new session."""
    left = f["budget"]["remaining"]
    pz = paused(root) if every_reason else None   # `next` stops before the scan when paused
    for s in f["stories"]:  # load_all sorts by filename, and ids are time-sortable
        if s.status in artifacts.CLOSED:
            continue
        reasons: list[dict[str, Any]] = []
        if pz:
            reasons.append(_why("paused", f"paused by {pz.get('by')} since {pz.get('ts')} -- a human runs `nu-sdlc resume`"))
        for r in _waits_for(root, f, s, claimed):
            reasons.append(r)
            if not every_reason and r["kind"] != "stale-run":
                break
        if not _holds(reasons) and s.id not in f["handed"] and left is not None:
            if left == 0:
                b = f["budget"]
                reasons.append(_why("session-limit", f"{b['stories_handed_out']} stories handed out in this session, the "
                                                     f"limit is {b['max_stories_per_run']} -- a new session goes on", False))
            else:
                left -= 1
        yield s, reasons


def _work_row(f: dict[str, Any], s: Artifact, reasons: list[dict[str, Any]]) -> dict[str, Any]:
    last = f["last"].get(s.id)
    row = {
        "action": "work",
        "story": s.id,
        "title": s.title,
        "status": s.status,
        "tier": s.tier or f["cfg"]["tier_default"],
        "epic": s.fields.get("Epic", ""),
        "resume_at": _resume_at(s, last),
        "last_event": ({"stage": last["stage"], "outcome": last["outcome"], "ts": last["ts"], "note": last["note"]} if last else None),
        "max_stories_per_run": f["budget"]["max_stories_per_run"],
    }
    cls = models.story_class(row["tier"], s.fields)
    row.update(model_class=cls, model=models.model_for(f["cfg"], cls))
    stale = next((r for r in reasons if r["kind"] == "stale-run"), None)
    if stale:
        row.update(stale=True, age_minutes=stale["age_minutes"])
    return row


def _hand_out(root: Path, story_ids: list[str]) -> None:
    for sid in story_ids:
        memory.log_event(root, "loop", _ROUTE_AGENT, sid, "info", note=_HANDED_OUT)


# ---------- evidence (E1): each `next` decision, in the ledger, under the reserved name ----------
#   next work rc=0 stories=<n> first=<US-id> claimant=<name|-> check=<ok|mismatch>
#   next stop reason=<r> rc=<n> claimant=<name|-> check=<ok|mismatch>
# `check=` holds the decision to what the CLI documents and to the files read again after it: a stop's exit
# code is the one documented for its reason (STOP_EXITS), `no-stories` leaves no story file, `all-done`
# leaves no open story, `claimed` leaves a live lease; a story handed out exists and is open, and under
# `--parallel` is leased to the claimant. Bounded: the same note at most once a minute (memory.log_refusal),
# so a supervisor polling a stop does not grow the ledger. `nu-sdlc log` refuses both prefixes.
NEXT_STAGE = "loop"
NEXT_WORK_NOTE = "next work rc="
NEXT_STOP_NOTE = "next stop reason="
NEXT_CHECK = ("check=ok", "check=mismatch")
STOP_EXITS = {"paused": EXIT_PAUSED, "budget": EXIT_AWAITING_HUMAN, "no-stories": EXIT_ALL_DONE,
              "session-limit": EXIT_AWAITING_HUMAN, "claimed": EXIT_CLAIMED, "awaiting-human": EXIT_AWAITING_HUMAN,
              "all-done": EXIT_ALL_DONE, "no-human": EXIT_AWAITING_HUMAN}


def _handed_ids(out: dict[str, Any]) -> list[str]:
    return [str(w.get("story")) for w in out.get("stories", []) if isinstance(w, dict)] or [str(out.get("story"))]


def next_mismatch(root: Path, rc: int, out: dict[str, Any], reason: str | None, claimant: str | None = None) -> bool:
    """True when a `next` decision does not hold against the documented exit codes and the files read again."""
    stories = load_all(root, "story")
    if reason is not None:
        if STOP_EXITS.get(reason) != rc:
            return True                       # an unknown reason has no documented exit: a mismatch
        if reason == "no-stories":
            return bool(stories)
        if reason == "all-done":
            return any(s.status not in CLOSED for s in stories)
        if reason == "claimed":
            return not claims.active(root)
        return False
    status_of = {s.id: s.status for s in stories}
    ids = _handed_ids(out)
    if rc != EXIT_WORK or any(i not in status_of or status_of[i] in CLOSED for i in ids):
        return True
    if claimant is not None:
        live = claims.active(root)
        return any((live.get(i) or {}).get("claimant") != claimant for i in ids)
    return False


def log_next_decision(root: Path, rc: int, out: dict[str, Any], claimant: str | None,
                      reason: str | None = None) -> None:
    """E1: the decision of one `next` call. Best effort and bounded: it never changes the decision."""
    try:
        if reason is None and out.get("action") != "work":
            reason = str(out.get("reason") or "unknown").split()[0]
        try:
            bad = next_mismatch(root, rc, out, reason, claimant)
        except (Exception, SystemExit):
            bad = True                        # a decision that cannot be checked does not read as held
        check = NEXT_CHECK[1] if bad else NEXT_CHECK[0]
        by = claims.who(claimant) if claimant else "-"
        if reason is None:
            ids = _handed_ids(out)
            memory.log_refusal(root, NEXT_STAGE, ids[0],
                               f"{NEXT_WORK_NOTE}{rc} stories={len(ids)} first={ids[0]} claimant={by} {check}")
        else:
            memory.log_refusal(root, NEXT_STAGE, None, f"{NEXT_STOP_NOTE}{reason} rc={rc} claimant={by} {check}")
    except (Exception, SystemExit):
        pass


def _log_reclaims(root: Path, dead: dict[str, Any], work: list[dict[str, Any]], claimant: str) -> None:
    """One `info` event per story taken over from an expired lease of another claimant, so the
    history shows the resumption and who held the story before."""
    for w in work:
        old = dead.get(w["story"])
        holder = old.get("claimant") if isinstance(old, dict) else None
        if old is not None and holder != claimant:
            memory.log_event(root, "loop", _ROUTE_AGENT, w["story"], "info",
                             note=f"reclaimed from {holder} (lease expired {old.get('expires')}) by {claimant}, "
                                  f"resumes at {w.get('resume_at')}")


def next_story(root: Path) -> tuple[int, dict[str, Any]]:
    """See module docstring for the contract."""
    _require_state(root)
    if (stop := _paused_stop(root)) is not None:
        return stop
    # a story a parallel worker holds a live lease on is not handed out a second time (exit 6 when that is all)
    work, stop, f = _scan(root, 1, claims.active(root))
    if not work:
        return stop
    _hand_out(root, _fresh(f, work))
    return EXIT_WORK, work[0]


def _fresh(f: dict[str, Any], work: list[dict[str, Any]]) -> list[str]:
    """The ids in `work` not yet handed out in this session."""
    return [w["story"] for w in work if w["story"] not in f["handed"]]


def _one_group(root: Path, f: dict[str, Any], work: list[dict[str, Any]], mine: set[str], n: int) -> list[dict[str, Any]]:
    """At most n of `work` that `plan` would put in one `parallel_groups` entry. The seed is the
    claimant's own claimed stories (a restart gets them back, grouped or not), else the first story;
    others join only when every seed is in one group, and then only from that group."""
    seed = [w["story"] for w in work if w["story"] in mine][:n] or [work[0]["story"]]
    group = next(g for g in _parallel_groups(root, f, [w["story"] for w in work]) if seed[0] in g)
    extra = [sid for sid in group if sid not in seed] if set(seed) <= set(group) else []
    keep = set(seed) | set(extra[: n - len(seed)])
    return [w for w in work if w["story"] in keep]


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
        live = claims.active(root)
        others = {k: v for k, v in live.items() if v.get("claimant") != claimant}
        work, stop, f = _scan(root, None, others)
        if not work:
            return stop
        work = _one_group(root, f, work, set(live) - set(others), n)
        dead = claims.expired(root)
        own = set(live) - set(others)
        leases = claims.add(root, [w["story"] for w in work], claimant)
    # E2 evidence: a grant per lease the claimant did not hold (a restart's renewal is not one), then the
    # double-claim check against the ledger
    claims.record_grants(root, {k: v for k, v in leases.items() if k not in own}, claimant)
    _hand_out(root, _fresh(f, work))
    _log_reclaims(root, dead, work, claimant)
    cls = models.strongest([w["model_class"] for w in work])
    return EXIT_WORK, {"action": "work", "claimant": claimant, "model_class": cls, "model": models.model_for(f["cfg"], cls),
                       "stories": [{**w, "claim_expires": leases[w["story"]]["expires"]} for w in work]}


def _scan(root: Path, limit: int | None, claimed: dict[str, dict[str, str]]) -> tuple[list[dict[str, Any]], tuple[int, dict[str, Any]], dict[str, Any]]:
    """The first `limit` (None: every) workable stories that are not in `claimed`, the stop result to
    return when there is none, and the facts they were read from."""
    f = _facts(root)
    if usage.total_exhausted(f["cfg"], f["spend"]):
        usage.log_budget_stop(root, f["cfg"], f["spend"])            # M2 evidence, once per stop
        return [], (EXIT_AWAITING_HUMAN, {"action": "stop", "reason": "budget", "usd_spent": f["spend"]["usd"],
                                          "usd_total": usage.limits(f["cfg"])["usd_total"],
                                          "why": "a human raises `budget.usd_total` with `nu-sdlc profile set`"}), f
    # an epic's open decision and a story file that cannot be read both wait for a human
    awaiting: list[dict[str, str]] = [
        {"epic": e.id, "why": "open decision on the epic -- `nu-sdlc decision list`; its stories wait for the answer"}
        for e in load_all(root, "epic") if e.id in f["open"]]
    awaiting += [{"story": p.name, "why": "cannot be parsed -- a human fixes the file; `nu-sdlc gate` reports it"}
                 for p in artifacts.unparsable(root, "story")]
    if not f["stories"] and not awaiting:
        return [], (EXIT_ALL_DONE, {"action": "stop", "reason": "no-stories"}), f

    work: list[dict[str, Any]] = []
    held: dict[str, dict[str, str]] = {}
    on_paths: list[dict[str, Any]] = []          # waits for the paths of a story another claimant holds
    limited: list[str] = []
    waiting_on_deps: list[dict[str, str]] = []
    for s, reasons in _rows(root, f, claimed, every_reason=False):
        hold = next((r for r in reasons if r["kind"] != "stale-run"), None)
        if hold is None:
            work.append(_work_row(f, s, reasons))
            if limit is not None and len(work) >= limit:
                break
        elif hold["kind"] == "claimed":
            held[s.id] = claimed[s.id]
        elif hold["kind"] in ("claimed-paths", "overlap"):
            on_paths.append({"story": s.id, "why": hold["detail"], "waits_for": hold["waits_for"],
                             "holder": hold.get("holder")})
        elif hold["kind"] == "session-limit":
            limited.append(s.id)
        elif not hold["human"]:
            waiting_on_deps.append({"story": s.id, "why": hold["detail"]})
        else:
            if hold["kind"] == "budget":
                usage.log_budget_stop(root, f["cfg"], f["spend"], s.id)   # M2 evidence, once per stop
            awaiting.append({"story": s.id, "why": hold["detail"]})
    if work:
        return work, (EXIT_WORK, work[0]), f
    if limited:
        b = f["budget"]
        return [], (EXIT_AWAITING_HUMAN, {"action": "stop", "reason": "session-limit", "stories_handed_out": b["stories_handed_out"],
                                          "max_stories_per_run": b["max_stories_per_run"]}), f
    if held or any(w["waits_for"] in claimed for w in on_paths):
        # work is going on elsewhere; stories waiting on it are not a cycle
        return [], (EXIT_CLAIMED, {"action": "stop", "reason": "claimed", "claimed": held, "waiting": on_paths,
                                   "stories": awaiting}), f
    # nobody holds the story these wait for: it waits for a human itself, and they come after it
    awaiting.extend({"story": w["story"], "why": w["why"]} for w in on_paths)
    if waiting_on_deps:
        # nothing workable, yet stories are waiting on each other: a cycle, or deps that can
        # never complete. Never report this as all-done.
        awaiting.extend({"story": w["story"], "why": w["why"] + " -- unresolvable (cycle?); fix with `nu-sdlc depends`"} for w in waiting_on_deps)
    if awaiting:
        return [], (EXIT_AWAITING_HUMAN, {"action": "stop", "reason": "awaiting-human", "stories": awaiting}), f
    return [], (EXIT_ALL_DONE, {"action": "stop", "reason": "all-done"}), f


# ---------- plan ----------

def _reach(by_id: dict[str, Artifact], sid: str) -> set[str]:
    """Every story `sid` depends on, directly or through others."""
    seen: set[str] = set()
    stack = list(_depends_on(by_id[sid]))
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in by_id:
            continue
        seen.add(cur)
        stack.extend(_depends_on(by_id[cur]))
    return seen


def _parallel_groups(root: Path, f: dict[str, Any], ready: list[str]) -> list[list[str]]:
    """Greedy first-fit in `ready` order: a story joins the first group where no member depends on it
    or it on them, and no effective paths overlap (declared plus measured, `paths.overlap`). Unknown
    is not safe: a story with no Blast-Radius, paths that cannot be measured or a shared path runs alone."""
    by_id = f["by_id"]
    radius = {sid: _radius(root, f, by_id[sid])[0] for sid in ready}
    reach = {sid: _reach(by_id, sid) for sid in ready}
    groups: list[list[str]] = []
    for sid in ready:
        home = None
        if radius[sid] is not None:
            home = next((g for g in groups if all(radius[o] is not None and not paths.overlap(radius[sid], radius[o])
                                                  and o not in reach[sid] and sid not in reach[o] for o in g)), None)
        if home is None:
            groups.append([sid])
        else:
            home.append(sid)
    return groups


def _human_entries(s: Artifact, r: dict[str, Any]) -> list[str]:
    """What a reason asks of a human, as `plan` lists it. Decisions are listed from the decisions file."""
    kind = r["kind"]
    if kind == "signoff":
        return [f"sign-off of {s.id}"]
    if kind == "pull-request":
        return [f"pull request of {s.id}"]
    if kind == "manual-criterion":
        return [f"manual criterion {s.id} AC{n}" for n in r["acs"]]
    if kind == "blocked":
        return [f"unblock {s.id}"]
    if kind == "invalid-status":
        return [f"fix the Status of {s.id}"]
    if kind == "dependency" and r["human"]:
        return [f"{s.id}: {r['detail']}"]
    return []


def plan(root: Path, epic: str | None = None) -> dict[str, Any]:
    """What can run now, what waits and why, what may run together, what waits for a human, and the
    session budget; for the repo or one epic. Derived from the same facts as `next` on every call,
    never stored, and nothing is written."""
    _require_state(root)
    if epic is not None and artifacts.find(root, epic).kind != "epic":
        raise SystemExit(f"{epic} is not an epic; `plan --epic` takes an EP-id")
    f = _facts(root)
    owners = {r["stage"]: (r.get("agent") or "").split(" ")[0] for r in load_registry(root).get("stages") or []}
    lanes = {e.id: e.fields.get("Origin") for e in load_all(root, "epic")}
    rows: list[dict[str, Any]] = []
    humans: list[tuple[str, str]] = []                      # (epic, entry), filtered by epic at the end
    ready: list[str] = []
    waiting = holding_elsewhere = False
    for s, reasons in _rows(root, f, f["live"], every_reason=True):
        ep = s.fields.get("Epic", "")
        stage = _resume_at(s, f["last"].get(s.id))
        rows.append({"id": s.id, "title": s.title, "epic": ep, "lane": lanes.get(ep) if lanes.get(ep) in _LANES else "full",
                     "status": s.status, "tier": s.tier or f["cfg"]["tier_default"], "stage": stage,
                     "agent": owners.get(stage, ""), "depends_on": _depends_on(s), "blast_radius": _blast_radius(s),
                     "runs_alone": _radius(root, f, s)[1] or None, "waits_for": reasons})
        if not _holds(reasons):
            ready.append(s.id)
        holding_elsewhere |= any(r["kind"] in ("claimed", "claimed-paths", "overlap", "session-limit") for r in reasons)
        waiting |= any(r["kind"] == "dependency" and not r["human"] for r in reasons)
        humans += [(ep, h) for r in reasons for h in _human_entries(s, r)]
    if waiting and not ready and not holding_elsewhere:     # as `next`: nothing can move, so a cycle
        humans += [(r["epic"], f"{r['id']}: {w['detail']} -- unresolvable (cycle?); fix with `nu-sdlc depends`")
                   for r in rows for w in r["waits_for"] if w["kind"] == "dependency" and not w["human"]]
    if (pz := paused(root)) is not None:
        humans.append(("", f"resume: paused by {pz.get('by')} since {pz.get('ts')}"))
    by_id = f["by_id"]
    for target, ids in f["open"].items():
        if target in by_id and by_id[target].status == "Abandoned":
            continue                                        # it holds nothing: the story is closed
        owner = by_id[target].fields.get("Epic", "") if target in by_id else target
        humans += [(owner, f"decision {d}") for d in ids]
    humans += [("", f"cannot parse {p.name}") for p in artifacts.unparsable(root, "story")]
    if epic is not None:
        rows = [r for r in rows if r["epic"] == epic]
        ready = [sid for sid in ready if by_id[sid].fields.get("Epic") == epic]
        humans = [(e, h) for e, h in humans if e in (epic, "")]
    return {"state": status.completion(root, epic, paths_cache=f.setdefault("paths", {})), "stories": rows, "ready": ready,
            "parallel_groups": _parallel_groups(root, f, ready), "humans": [h for _, h in humans],
            "budget": f["budget"],
            "spend": {"usd_spent": f["spend"]["usd"], "unknown_cost_runs": f["spend"]["unknown_cost_runs"],
                      **usage.limits(f["cfg"])}}


def movable(root: Path, ids: set[str], paths_cache: dict | None = None) -> dict[str, bool]:
    """What `status.completion` asks of the open stories `ids`, from the same facts as `plan`: is one
    ready, one held by a live claim, one Blocked or waiting on a Blocked or Abandoned story, one
    waiting for a human. A story with a pull request open waits for a human. A read. `paths_cache`
    shares the measured paths across the calls of one command (`status` asks once per epic)."""
    f = _facts(root)
    if paths_cache is not None:
        f["paths"] = paths_cache
    out = {"ready": False, "claimed": False, "blocked": False, "human": False}
    reviews = status.reviews_by_story(root)
    for s, reasons in _rows(root, f, f["live"], every_reason=True):
        if s.id not in ids:
            continue
        unsigned = (s.status == "Verified" and (s.tier or f["cfg"]["tier_default"]) in f["cfg"]["operator_signoff_for"]
                    and not any(r.signoffs() for r in reviews.get(s.id, [])))
        if s.fields.get("PR") or unsigned:
            out["human"] = True                 # a human reviews and merges the pull request, or signs off
            continue
        out["ready"] |= not _holds(reasons)
        out["claimed"] |= s.id in f["live"]
        out["blocked"] |= any(r["kind"] == "blocked" or (r["kind"] == "dependency" and r["human"]) for r in reasons)
        out["human"] |= any(r["human"] for r in reasons)
    return out


def stale_runs(root: Path) -> list[dict[str, Any]]:
    """Each open story whose last stage was left at `started` too long ago (`nu-sdlc status` prints them)."""
    f = _facts(root)
    return [{"story": s.id, **st} for s in f["stories"]
            if s.status not in artifacts.CLOSED and (st := _stale(f, s)) is not None]


# ---------- agents ----------

_AGENT_NAME = re.compile(r"\bnu-[a-z0-9-]+")


def agents(root: Path) -> list[dict[str, Any]]:
    """One row per agent file (`agents/`, else `.claude/agents/`), its frontmatter joined at call time
    with the stage registry and the seat table. Nothing is copied or stored."""
    reg = load_registry(root)
    seats = load_seats(root)
    routing = reg.get("specialist_routing") or {}
    out = []
    for p in sorted(scan._agents_dir(Path(root)).glob("nu-*.md")):
        fm, _ = scan._parse_frontmatter(p.read_text(encoding="utf-8"))
        name = str(fm.get("name") or p.stem)
        tools = scan._tool_names(fm)
        turns = str(fm.get("maxTurns") or "")
        routed = [st for st, lst in routing.items() if name in (x.split(" ")[0] for x in lst)]
        out.append({
            "name": name,
            "description": fm.get("description") or "",
            "tools": [str(t) for t in fm.get("tools") or []],
            "skills": [str(x) for x in fm.get("skills") or []],
            "model": fm.get("model") or "",
            "max_turns": int(turns) if turns.isdigit() else None,
            "seat": next((seat for seat, members in seats.items() if name in members), None),
            "stages": [r["stage"] for r in reg.get("stages") or []
                       if name in _AGENT_NAME.findall(r.get("agent") or "") or r["stage"] in routed],
            "workflows": [k for k, w in (reg.get("workflows") or {}).items()
                          if name == w.get("agent") or name in (w.get("specialists") or [])],
            "routed_for": routed,
            "on_fail_for": [k for k, t in (reg.get("triggers") or {}).items() if name in t.values()],
            "can_write": bool(tools & {"Write", "Edit"}),
            "can_run": "Bash" in tools,
            "may_spawn": scan._agent_specifiers(fm),
        })
    return out


# ---------- route ----------

REVERIFY_ROUTE = "release re-verify failed"   # the note prefix of a release re-check sent back to Stage 10

# Evidence (C3), under the reserved name, stage `loop`, once per routed failure whose note names a merge
# conflict (the main session's `route 10-implementation <US-id> --note "merge conflict: <files>"`), after the
# route (best effort: a failed write never changes it):
#   conflict routed story=<id> stage=<routed stage> from=<status> to=<status> back=yes|blocked|no
# `back=yes`: the story is In Progress (Stage 10; 11 and 12 run again); `blocked`: the retries are spent and a
# human decides; `no` (outcome `fail`): the story is still Verified or Done, so it could be released on the
# evidence from before the conflict. `nu-sdlc log` refuses the prefix under any name.
CONFLICT_ROUTE_STAGE = "loop"
CONFLICT_ROUTE_NOTE = "conflict routed"
_MERGE_CONFLICT = re.compile(r"\bmerge conflict\b", re.I)


def _log_conflict_route(root: Path, story_id: str, before: str, note: str, out: dict[str, Any]) -> None:
    if not _MERGE_CONFLICT.search(note or ""):
        return
    try:
        after = artifacts.find(root, story_id).status
    except (Exception, SystemExit):
        after = "unreadable"                     # fail closed: an unread status is not a story back at Stage 10
    back = "yes" if after == "In Progress" else ("blocked" if after == "Blocked" else "no")
    try:
        memory.log_event(root, CONFLICT_ROUTE_STAGE, _ROUTE_AGENT, story_id, "fail" if back == "no" else "info",
                         note=f"{CONFLICT_ROUTE_NOTE} story={story_id} stage={out.get('stage', '-')} "
                              f"from={before.replace(' ', '_')} to={after.replace(' ', '_')} back={back}")
    except (Exception, SystemExit):
        pass                                     # evidence only: the route stands


# ---------- failure categories: the recovery strategy follows the kind of failure ----------
# category -> (who acts next instead of the trigger's on_fail, or None to keep it; the action word).
# `escalate` asks a human at once (a retry cannot fix it); `stop` refuses the protected action and
# asks a human; `replan` sends the plan back to the architect. Attempts still count against
# max_retries, and the same category twice in a row changes strategy: the reassess agent diagnoses.
FAILURE_STRATEGY: dict[str, tuple[str | None, str]] = {
    "requirements": (None, "escalate"),
    "authorization": (None, "stop"),
    "architecture": ("nu-architect", "reassess"),
    "implementation": (None, "retry"),
    "test-defect": ("nu-qa-automation-engineer", "investigate-test"),
    "environment": ("nu-environment-engineer", "repair-environment"),
    "tool": ("nu-environment-engineer", "repair-environment"),
    "dependency": ("nu-architect", "replan"),
    "integration": ("nu-integrator", "integrate-sequentially"),
    "security": ("nu-appsec-engineer", "security-review"),
    "insufficient-evidence": ("nu-qa-reviewer", "reverify"),
}
_CATEGORY = re.compile(r"\bcategory=([a-z-]+)\b")


def _category_of(note: str) -> str | None:
    m = _CATEGORY.search(note or "")
    return m.group(1) if m else None


_KEY = re.compile(r"[A-Za-z0-9._-]{1,64}")


def route_failure(root: Path, stage: str, story_id: str, note: str = "", category: str | None = None,
                  key: str | None = None) -> dict[str, Any]:
    """`key` makes the call idempotent: a second route with the same key for the same stage and story
    (a re-run after a crash, a duplicate invocation) records nothing and counts no attempt."""
    if category is not None and category not in FAILURE_STRATEGY:
        raise SystemExit(f"category {category!r} is not one of {', '.join(sorted(FAILURE_STRATEGY))}")
    if key is not None:
        if not _KEY.fullmatch(key):
            raise SystemExit("--key is 1 to 64 letters, digits, dots, dashes or underscores")
        mark = re.compile(rf"(?:^|\s)key={re.escape(key)}(?:\s|$)")
        if any(e["outcome"] == "fail" and mark.search(e["note"])
               for e in memory.read_events(root, stage=stage, artifact_id=story_id)):
            return {"action": "duplicate", "stage": stage, "story": story_id, "key": key,
                    "status": artifacts.find(root, story_id).status,
                    "note": "this failure was already routed; nothing was recorded and no attempt was counted"}
        note = f"key={key}" + (f" {note}" if note else "")
    if category:
        note = f"category={category}" + (f" {note}" if note else "")
    found = artifacts.find(root, story_id)
    out = _route_failure(root, stage, story_id, note, category)
    if found.kind == "story":
        _log_conflict_route(root, story_id, found.status, note, out)
    return out


def _route_failure(root: Path, stage: str, story_id: str, note: str, category: str | None) -> dict[str, Any]:
    """Records the failure, then: retry with triggers[stage].on_fail while
    attempts <= max_retries; otherwise Blocked + a deferred decision. Before the last retry of a
    stage with 2 or more, a trigger's `reassess` agent diagnoses first, then `then` retries; a
    reassess is not an extra attempt. The last retry carries `model`: the trigger's `escalate_model`,
    when it names one, for the agent that retries.

    `12-release` after a failed release re-check on the story's current commit (a Verified story)
    is one route: the story goes back to In Progress (its shell `Verified:` lines cleared), the
    attempt counts against the `11-verification` budget, its `reassess` agent diagnoses first, and
    `next` resumes the story at Stage 10. A floor or sign-off failure keeps the 12-release routing."""
    from . import release
    story = artifacts.find(root, story_id)
    if (stage == "12-release" and story.kind == "story" and story.status == "Verified"
            and release.reverify_failed_on_tip(root, story)):
        tip = (release.story_tip(root, story) or "")[:7]
        out = _route(root, "11-verification", story, f"{REVERIFY_ROUTE} on {tip}" + (f": {note}" if note else ""),
                     send_back=True, reassess_first=True, category=category)
        log_route_verdict(root, "11-verification", story, out, category)
        return {**out, "routed_from": "12-release"}
    out = _route(root, stage, story, note, send_back=stage == "10-implementation", category=category)
    log_route_verdict(root, stage, story, out, category)
    return out


# ---------- evidence (C1): each routed failure's recovery decision, under the reserved name ----------
#   route verdict ok stage=<s> attempt=<n> max=<m> category=<c> strategy=<a> action=<retry|reassess|exhausted> blocked=<yes|n/a>
#   route verdict failed why=<w[,w]> stage=<s> attempt=<n> max=<m> category=<c|none> strategy=<a> action=<..> blocked=<..>
# One per routed failure (a duplicate `--key` route records nothing and writes none). `why=` names what did not
# hold, read again after the route: `unclassified` (no category: the classification picked no strategy),
# `unbounded` (a retry or reassess handed out past the trigger's max_retries, read again from the registry),
# `unblocked` (exhausted, yet the story file is not Blocked; a Done story or a non-story is `blocked=n/a`),
# `unasked` (exhausted, yet no open decision for a human holds the deferred id), `unchecked` (the check raised).
# Best effort: a failed write never changes the route. `nu-sdlc log` refuses the prefix under any name.
ROUTE_VERDICT_STAGE = "loop"
ROUTE_VERDICT_NOTE = "route verdict "
ROUTE_VERDICT_OK = ROUTE_VERDICT_NOTE + "ok "
ROUTE_VERDICT_FAILED = ROUTE_VERDICT_NOTE + "failed "


def route_verdict_problems(root: Path, stage: str, story: Artifact, out: dict[str, Any],
                           category: str | None) -> list[str]:
    """What did not hold for one routed failure, read again from the registry, story file and decisions."""
    why = []
    if category not in FAILURE_STRATEGY:
        why.append("unclassified")
    action = out.get("action")
    bound = int(trigger_for(load_registry(root), stage).get("max_retries", DEFAULT_MAX_RETRIES))
    if action != "exhausted":
        if action not in ("retry", "reassess") or int(out.get("attempt", 0)) > bound:
            why.append("unbounded")
        return why
    if story.kind == "story" and story.status != _TERMINAL and artifacts.find(root, story.id).status != "Blocked":
        why.append("unblocked")
    if not any(d.get("id") == out.get("decision") for d in decisions.open_for(root, story.id)):
        why.append("unasked")
    return why


def log_route_verdict(root: Path, stage: str, story: Artifact, out: dict[str, Any], category: str | None) -> None:
    """C1: the verdict on one routed failure. Best effort: it never changes the route."""
    try:
        try:
            why = route_verdict_problems(root, stage, story, out, category)
        except (Exception, SystemExit):
            why = ["unchecked"]               # a route that cannot be checked does not read as held
        action = str(out.get("action", "unknown"))
        blocked = ("n/a" if story.kind != "story" or story.status == _TERMINAL else
                   "yes" if action == "exhausted" and "unblocked" not in why else
                   "no" if action == "exhausted" else "n/a")
        strategy = FAILURE_STRATEGY.get(category or "", (None, "none"))[1]
        tail = (f"stage={stage} attempt={out.get('attempt', 0)} max={out.get('max_retries', DEFAULT_MAX_RETRIES)} "
                f"category={category or 'none'} strategy={strategy} action={action} blocked={blocked}")
        note = f"{ROUTE_VERDICT_FAILED}why={','.join(why)} {tail}" if why else f"{ROUTE_VERDICT_OK}{tail}"
        # `info` either way: a `fail` with `category=` would count twice in memory.performance's categories
        memory.log_event(root, ROUTE_VERDICT_STAGE, _ROUTE_AGENT, story.id, "info", note=note)
    except (Exception, SystemExit):
        pass


def _route(root: Path, stage: str, story: Artifact, note: str, *, send_back: bool,
           reassess_first: bool = False, category: str | None = None) -> dict[str, Any]:
    story_id = story.id
    trig = trigger_for(load_registry(root), stage)
    events = memory.read_events(root, stage=stage, artifact_id=story_id)
    # count from the last exhaustion: a human has acted since, so the retries start again. The
    # exhaustion event is written under the reserved name, so an agent cannot log a reset; a `fail`
    # under that name is a check's own record (a release re-check), not a routed attempt.
    since = max((i + 1 for i, e in enumerate(events) if e["agent"] == _ROUTE_AGENT and e["outcome"] == "deferred"
                 and e["note"].startswith(_EXHAUSTED)), default=0)
    fails = [e for e in events[since:] if e["outcome"] == "fail" and e["agent"] != _ROUTE_AGENT]
    attempt = len(fails) + 1
    repeated = bool(category) and bool(fails) and _category_of(fails[-1]["note"]) == category
    memory.log_event(root, stage, trig.get("on_fail", "orchestrator"), story_id, "fail", note=note)
    max_retries = int(trig.get("max_retries", DEFAULT_MAX_RETRIES))
    agent_for, action = FAILURE_STRATEGY.get(category or "", (None, "retry"))
    if category == "security" and story.kind == "story" and (story.tier or "autonomous") == "autonomous":
        from . import tier as tiers
        artifacts.set_tier(root, story_id, "async-review")     # a security finding raises the risk; never lowers it
        tiers.record(root, story_id, "async-review")
    if action in ("escalate", "stop"):
        return _exhaust(root, stage, story, note, attempt, trig,
                        reason=("a requirements question a retry cannot answer" if action == "escalate"
                                else "an authorization failure: the protected action stops"),
                        extra={"category": category, "strategy": action})
    if attempt <= max_retries:
        out = {"action": "retry", "stage": stage, "story": story_id, "agent": trig.get("on_fail"),
               "attempt": attempt, "max_retries": trig.get("max_retries", DEFAULT_MAX_RETRIES)}
        # before the last retry; for a release re-check that fails what Stage 11 passed, on every attempt
        if trig.get("reassess") and max_retries >= 2 and (attempt == max_retries or reassess_first):
            out = {**out, "action": "reassess", "agent": trig["reassess"], "then": trig.get("on_fail")}
        elif repeated:
            # the same kind of failure twice: the same fix again is not a strategy; diagnose first
            out = {**out, "action": "reassess", "agent": trig.get("reassess") or "nu-architect",
                   "then": agent_for or trig.get("on_fail"), "reason": f"{category} failed twice in a row"}
        elif category:
            out = {**out, "agent": agent_for or trig.get("on_fail"), "strategy": action}
        if category:
            out = {**out, "category": category}
        if trig.get("escalate_model") and attempt == max_retries:
            # the last retry runs on a stronger model: the same model already failed the earlier attempts
            # a human's `models.strong` names the provider's model; else the registry's own word
            out = {**out, "model": models.model_for(load_config(root), "strong") or trig["escalate_model"]}
        errs = []
        if send_back and story.kind == "story" and story.status == "Verified":
            # back to Stage 10 (a merge conflict or a failed release re-check at 12): `next` resumes
            # there and 11 and 12 run again
            errs = status.transition(root, story_id, "In Progress")
        state = artifacts.find(root, story_id).status if story.kind == "story" else story.kind
        return {**out, "status": state, **({"transition_errors": errs} if errs else {})}
    return _exhaust(root, stage, story, note, attempt, trig, reason="", extra={"category": category} if category else {})


def _exhaust(root: Path, stage: str, story: Artifact, note: str, attempt: int, trig: dict, *, reason: str,
             extra: dict) -> dict[str, Any]:
    """Blocked + a deferred decision for a human; a released story is never moved back."""
    story_id = story.id
    errs: list[str] = []
    if story.kind != "story":
        state = f"{story.kind} (not transitioned; decision deferred)"
    elif story.status == _TERMINAL:
        state = "Done (not transitioned; decision deferred)"    # a released story is never moved back
    else:
        errs = status.transition(root, story_id, "Blocked")   # Blocked has no preconditions; errs stays empty
        state = "Blocked" if not errs else story.status
    q = f"{stage} failed {attempt} time(s) for {story_id}" + (f" ({reason})" if reason else "") + (f": {note}" if note else "")
    d = decisions.defer(root, story_id, q, ["retry after a human change", "re-scope the story", "abandon the story"],
                        asked_by=f"nu-sdlc route ({stage})")
    memory.log_event(root, stage, _ROUTE_AGENT, story_id, "deferred", note=f"{_EXHAUSTED} {attempt}; decision {d['id']}")
    index.write(root)
    return {"action": "exhausted", "stage": stage, "story": story_id, "attempt": attempt,
            "max_retries": trig.get("max_retries", DEFAULT_MAX_RETRIES),
            "status": state, "decision": d["id"], "transition_errors": errs, **extra}


# ---------- signoff ----------

def signoff(root: Path, story_id: str, by: str | None = None, date: str | None = None) -> Artifact:
    """A human's release sign-off, after the passphrase at a terminal; the review's `Auth:` line
    cites the authorization (the gate checks it, human.problems)."""
    story = artifacts.find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}")
    by = human.default_name(root, by)
    nonce = human.authorize(root, "signoff", story_id, by,
                            detail=f"sign off {story_id} \"{human.show(story.title)}\" (tier {human.show(story.tier or '-', 20)}, "
                                   f"{human.show(story.status, 20)}) "
                                   "for release")
    date = date or artifacts.today()
    auth_line = f"Auth: {nonce} {human.now()}\n"
    r = artifacts.new_artifact(
        root, "review", f"Operator sign-off {story_id}",
        fields={"Story": story_id, "Author": "nu-release-agent", "Reviewer": by, "Verdict": "pass"},
        body=f"Release sign-off by {by}.\n\nOperator-Signoff: {by} {date}\n" + auth_line,
        signoff_auth=nonce,
    )
    from . import reviews                       # reviews imports loop
    reviews.log_file(root, r, "12-release")       # every CLI write of a review file is on record
    memory.log_event(root, "12-release", by, story_id, "ok", note=f"operator sign-off {r.id}")
    index.write(root)
    return r
