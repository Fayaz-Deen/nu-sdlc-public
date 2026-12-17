"""Stage contracts: which of the 14 stages a piece of work must run, read from the registry and enforced.

The registry (`agents/_contracts/stage-registry.json`) is the one source. Each stage has a `contract`
whose `mandatory` word decides whether the stage is required for an epic or story:

  always         every story runs it (10, 11, 12).
  full-pipeline  every full-pipeline epic runs it; a quick or hotfix epic skips the stages its workflow
                 lists in `skips` (the lane's own clarification replaces 01), and runs those in its
                 `optional` for some stories only (a hotfix's root-cause story runs 08 and 09).
  conditional    runs when the request's risk categories include one of `applies_when` (07: `ui`), and
                 does not apply otherwise.
  once           an existing codebase, once (00); after `nu-sdlc adopt` it does not run again.
  on-demand      after a release, when asked (13).

What the CLI enforces with it:
  - `nu-sdlc graph <plan> --record`: the plan's `stages` names every stage, run or skip; a skip of a
    required stage, a run of a stage that does not apply, or a skip with no reason is refused. The
    accepted plan is stored in the state folder and its hash goes to the ledger.
  - `nu-sdlc log <stage> <id> skipped --note <reason>`: refused without a reason, for a required stage,
    and for a stage the recorded plan runs.
  - with `stage_contracts` (config.json; `nu-sdlc init` writes true): Stage 10 and the `09-planning ok`
    of a full-pipeline story wait for a recorded plan; `02`-`04` and `07` `ok` name their evidence;
    `06-tickets ok` waits for the ticket check (`ticket_problems`).
  - `13-observe` names a severity; a remediation or critical finding defers a human-only decision.

What this is not: a scheduler or a second state store. The ledger and the stories stay the record; the
stored plan is the accepted copy the ledger's hash points at.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from . import artifacts, decisions, memory

RECORD_AGENT = "nu-sdlc"           # reserved: `nu-sdlc log` refuses it, so only the CLI writes a plan record
PLAN_STAGE = "09-planning"
PLAN_NOTE = "plan recorded"
_PLAN_NOTE = re.compile(r"^plan recorded sha=([0-9a-f]{64}) ")
MANDATORY = ("always", "full-pipeline", "conditional", "once", "on-demand")
SEVERITIES = ("informational", "monitor", "remediation", "critical")
HUMAN_SEVERITIES = ("remediation", "critical")
OBSERVE = "13-observe"
EVIDENCE_STAGES = ("02-brd", "03-prd", "04-frd", "07-design")
MIN_REASON = 10                    # characters: a skip reason says why, not "n/a"


def contracts(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["stage"]: dict(row.get("contract") or {}) for row in registry.get("stages") or []}


def lane_skips(registry: dict[str, Any], lane: str) -> set[str]:
    return set(((registry.get("workflows") or {}).get(lane) or {}).get("skips") or [])


def lane_of(root: Path, artifact_id: str) -> str:
    """`quick`, `hotfix` or `full` for an epic or a story (its epic's Origin)."""
    a = artifacts.find(root, artifact_id)
    epic = a if a.kind == "epic" else _epic(root, a)
    origin = epic.fields.get("Origin") if epic else None
    return origin if origin in artifacts.SHORT_PATH_ORIGINS else "full"


def _epic(root: Path, story: artifacts.Artifact) -> artifacts.Artifact | None:
    eid = story.fields.get("Epic")
    if not eid:
        return None
    try:
        e = artifacts.find(root, eid)
    except SystemExit:
        return None
    return e if e.kind == "epic" else None


def requirement(registry: dict[str, Any], stage: str, *, lane: str, risk: set[str],
                adopted: bool) -> tuple[str, str]:
    """(`required` | `not-applicable` | `optional`, why) for one stage of one piece of work."""
    c = contracts(registry).get(stage)
    if c is None:
        return "not-applicable", f"{stage} is not a stage of the registry"
    if stage in lane_skips(registry, lane):
        return "not-applicable", f"the {lane} workflow skips {stage}"
    if stage in set(((registry.get("workflows") or {}).get(lane) or {}).get("optional") or []):
        return "optional", f"the {lane} workflow runs {stage} for some stories only"
    word = c.get("mandatory")
    if word in ("always", "full-pipeline"):
        return "required", f"{stage} is {word}"
    if word == "conditional":
        hit = sorted(risk & set(c.get("applies_when") or []))
        return (("required", f"the risk includes {', '.join(hit)}") if hit
                else ("not-applicable", f"{stage} applies only when the risk includes "
                                        f"{', '.join(c.get('applies_when') or [])}"))
    if word == "once":
        return ("not-applicable", "the codebase is already adopted (`nu-sdlc adopt` ran)") if adopted \
            else ("optional", "an existing codebase runs it once; a new project does not")
    return "optional", f"{stage} is {word or 'not marked'}"


def validate_stage_plan(registry: dict[str, Any], stages: Any, *, lane: str, risk: set[str],
                        adopted: bool) -> list[str]:
    """Errors of a plan's `stages` section: {"<stage>": {"run": true|false, "reason": "..."}} for every
    registry stage."""
    known = list(contracts(registry))
    if not isinstance(stages, dict) or not stages:
        return [f"the plan has no `stages` section; name every stage ({', '.join(known)}) with run true or "
                "false and a reason for each skip"]
    errors = [f"stage {s!r} is not a stage of the registry" for s in stages if s not in known]
    for stage in known:
        row = stages.get(stage)
        if not isinstance(row, dict) or not isinstance(row.get("run"), bool):
            errors.append(f"{stage}: missing; say run true or false")
            continue
        need, why = requirement(registry, stage, lane=lane, risk=risk, adopted=adopted)
        reason = str(row.get("reason") or "").strip()
        if row["run"] and need == "not-applicable":
            errors.append(f"{stage}: does not apply ({why}); skip it")
        elif not row["run"] and need == "required":
            errors.append(f"{stage}: required ({why}); a plan cannot skip it")
        elif not row["run"] and len(reason) < MIN_REASON:
            errors.append(f"{stage}: a skip needs a reason of at least {MIN_REASON} characters")
    return errors


def adopted(root: Path) -> bool:
    from . import adopt
    return adopt.baseline_path(root).exists()


# ---------- the recorded plan ----------

def _plan_path(root: Path, epic_id: str) -> Path:
    return artifacts.state_root(root) / "plans" / f"{epic_id}.json"


def _sha(plan: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def recorded_plan(root: Path, epic_id: str) -> dict[str, Any] | None:
    """The accepted plan of an epic, when the stored copy matches the hash of the latest ledger record."""
    shas = [m.group(1) for e in memory.read_events(root, stage=PLAN_STAGE, agent=RECORD_AGENT, artifact_id=epic_id)
            if (m := _PLAN_NOTE.match(e["note"]))]
    p = _plan_path(root, epic_id)
    if not shas or not p.is_file():
        return None
    try:
        plan = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return plan if _sha(plan) == shas[-1] else None


# ---------- evidence (R3): each graph verdict on an epic, in the ledger, under the reserved name ----------
#   graph validated sha256=<h> tasks=<n> min_tier=<t>                the graph passed the policy
#   graph refused reason=<r[,r]> errors=<n> sha256=<h> policy=<h12>  it did not (IG2; bounded, best effort)
#   graph passed after refusal sha256=<h> policy=<same|changed>      a graph the ledger shows refused passes now
# `policy=` hashes what the graph is held to (sensitive paths, seats): `changed` means the policy was loosened
# between the two verdicts, `same` that the validation is not deterministic. `nu-sdlc log` refuses the prefixes.
GRAPH_STAGE = "loop"
GRAPH_OK_NOTE = "graph validated"
GRAPH_REFUSED_NOTE = "graph refused"
GRAPH_REPASS_NOTE = "graph passed after refusal"
_GRAPH_REFUSED = re.compile(r"^graph refused reason=\S+ errors=\d+ sha256=(?P<sha>[0-9a-f]{64}) policy=(?P<policy>[0-9a-f]+)$")
# the reason classes of a refused graph, by the words of graph.validate's errors; the first that matches
_GRAPH_REASONS = (("cycle", ("cycle",)), ("overlap", ("overlapping paths", "no paths declared")),
                  ("capability", ("capability", "cannot take", "a human task")), ("path", ("path ", "paths must")),
                  ("tier", ("risk_tier",)), ("evidence", ("required evidence",)),
                  ("review", ("test task", "code review", "review its own", "same seat")),
                  ("risk", ("sensitive", "database", "the risk includes", "hard-gate")),
                  ("shape", ("a plan is", "objective", "acceptance criteria", "needs ", "used twice", "not in the plan")))


def graph_reasons(errors: list[str]) -> str:
    """The reason classes of a refused graph, comma-joined and sorted; an error of the stage plan is `stage-plan`."""
    return ",".join(sorted({next((r for r, words in _GRAPH_REASONS if any(w in e for w in words)), "stage-plan")
                            for e in errors})) or "none"


def graph_tasks(plan: Any) -> int:
    tasks = plan.get("tasks") if isinstance(plan, dict) else None
    return len(tasks) if isinstance(tasks, list) else 0


def _policy_hash(sensitive_paths: list[str], seats: dict[str, list[str]] | None) -> str:
    body = json.dumps({"sensitive_paths": sensitive_paths, "seats": seats or {}}, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def log_graph_verdict(root: Path, epic_id: str, result: dict[str, Any], tasks: int, sensitive_paths: list[str],
                      seats: dict[str, list[str]] | None) -> None:
    """R3: the verdict on a graph proposed for an epic. A refusal is best effort and bounded (it never turns
    into a pass); a pass of a graph the ledger shows refused before is the failure the contract counts."""
    policy = _policy_hash(sensitive_paths, seats)
    if not result["ok"]:
        memory.log_refusal(root, GRAPH_STAGE, epic_id,
                           f"{GRAPH_REFUSED_NOTE} reason={graph_reasons(result['errors'])} errors={len(result['errors'])} "
                           f"sha256={result['sha256']} policy={policy}")
        return
    memory.log_event(root, GRAPH_STAGE, RECORD_AGENT, epic_id, "info",
                     note=f"{GRAPH_OK_NOTE} sha256={result['sha256']} tasks={tasks} min_tier={result['min_tier']}")
    with contextlib.suppress(Exception, SystemExit):
        for e in memory.read_events(root, stage=GRAPH_STAGE, agent=RECORD_AGENT, artifact_id=epic_id):
            if (m := _GRAPH_REFUSED.match(e["note"])) and m["sha"] == result["sha256"]:
                memory.log_event(root, GRAPH_STAGE, RECORD_AGENT, epic_id, "info",
                                 note=f"{GRAPH_REPASS_NOTE} sha256={result['sha256']} "
                                      f"policy={'same' if m['policy'] == policy else 'changed'}")
                break


def record_plan(root: Path, epic_id: str, plan: dict[str, Any], sensitive_paths: list[str],
                seats: dict[str, list[str]]) -> dict[str, Any]:
    """Validate the execution graph and the stage plan, then store the plan and log its hash. Returns the
    validation result with `recorded` and, against the plan recorded before, `replan` (tasks to redo)."""
    from . import graph, loop
    e = artifacts.find(root, epic_id)
    if e.kind != "epic":
        raise SystemExit(f"{epic_id} is a {e.kind}; a plan is recorded on an epic")
    registry = loop.load_registry(root)
    lane = lane_of(root, epic_id)
    risk = {str(c).lower() for c in plan.get("risk") or []} if isinstance(plan, dict) else set()
    result = graph.validate(plan, sensitive_paths=sensitive_paths, seats=seats)
    errors = list(result["errors"]) + validate_stage_plan(registry, plan.get("stages") if isinstance(plan, dict) else None,
                                                          lane=lane, risk=risk, adopted=adopted(root))
    result = {**result, "ok": not errors, "errors": errors, "lane": lane, "recorded": False}
    log_graph_verdict(root, epic_id, result, graph_tasks(plan), sensitive_paths, seats)
    if errors:
        return result
    previous = recorded_plan(root, epic_id)
    p = _plan_path(root, epic_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)
    run = [s for s, row in plan["stages"].items() if row.get("run")]
    skip = [s for s, row in plan["stages"].items() if not row.get("run")]
    memory.log_event(root, PLAN_STAGE, RECORD_AGENT, epic_id, "info",
                     note=f"{PLAN_NOTE} sha={_sha(plan)} lane={lane} run={','.join(run)} skip={','.join(skip)} "
                          f"risk={','.join(sorted(risk)) or 'unknown'}")
    out = {**result, "recorded": True, "plan_sha256": _sha(plan)}
    if previous is not None:
        out["replan"] = graph.replan(previous, plan)
    return out


# ---------- checks `nu-sdlc log` runs ----------

def _cfg_on(root: Path) -> bool:
    return bool(artifacts.load_config(root).get("stage_contracts"))


def skip_problem(root: Path, stage: str, artifact_id: str, note: str) -> str | None:
    """Why `log <stage> <id> skipped` is refused, or None."""
    from . import loop
    if len((note or "").strip()) < MIN_REASON:
        return f"a skip needs --note with the reason (at least {MIN_REASON} characters)"
    if not artifact_id:
        return "a skip names the epic or story it skips the stage for"
    registry = loop.load_registry(root)
    if stage not in contracts(registry):
        return f"{stage} is not a numbered stage; only a stage can be skipped"
    a = artifacts.find(root, artifact_id)
    epic = a if a.kind == "epic" else _epic(root, a)
    plan = recorded_plan(root, epic.id) if epic else None
    risk = {str(c).lower() for c in (plan or {}).get("risk") or []}
    need, why = requirement(registry, stage, lane=lane_of(root, artifact_id), risk=risk, adopted=adopted(root))
    if need == "required":
        return f"{stage} is required for {artifact_id} ({why}); it cannot be skipped"
    if plan and ((plan.get("stages") or {}).get(stage) or {}).get("run"):
        return (f"the plan recorded for {epic.id} runs {stage}; record a new plan with `nu-sdlc graph --record` "
                "before skipping it")
    return None


def plan_gate_problem(root: Path, stage: str, artifact_id: str, outcome: str) -> str | None:
    """With `stage_contracts`: a full-pipeline story starts Stage 10, or ends Stage 09, only after a
    validated plan is recorded for its epic."""
    if not artifact_id or not ((stage == "10-implementation" and outcome == "started")
                               or (stage == PLAN_STAGE and outcome == "ok")):
        return None
    try:
        s = artifacts.find(root, artifact_id)
    except SystemExit:
        return None
    if s.kind != "story" or s.fields.get("Origin") == "in-flight" or not _cfg_on(root):
        return None
    epic = _epic(root, s)
    if epic is None or lane_of(root, s.id) != "full" or epic.fields.get("Origin") == "adopt":
        return None
    if recorded_plan(root, epic.id) is None:
        return (f"no validated plan is recorded for {epic.id}; Stage 09 ends with `nu-sdlc graph <plan.json> "
                f"--epic {epic.id} --record`, and {stage} waits for it")
    return None


_DOC = re.compile(r"(?:^|\s)doc=(\S+)")
_HEADING = re.compile(r"^#{1,6}\s+(.*)$", re.M)


def _doc_path(root: Path, raw: str) -> Path:
    """`doc=` as given: absolute, or relative to the product repo."""
    p = Path(raw).expanduser()
    return p if p.is_absolute() else root / p


def evidence_problem(root: Path, stage: str, outcome: str, note: str) -> str | None:
    """`ok` of 02-04 and 07 names an existing document (`doc=<path>`) with the contract's sections."""
    if outcome != "ok" or stage not in EVIDENCE_STAGES or not _cfg_on(root):
        return None
    m = _DOC.search(note or "")
    if not m:
        return f"`{stage} ok` names its evidence: --note \"doc=<path of the document it wrote> ...\""
    path = _doc_path(root, m.group(1))
    if not path.is_file():
        return f"`{stage} ok`: doc={m.group(1)} is not a file"
    headings = [h.lower() for h in _HEADING.findall(path.read_text(encoding="utf-8", errors="replace"))]
    wanted = contracts(loop_registry(root)).get(stage, {}).get("sections", [])
    missing = [s for s in wanted if not any(alt.lower() in h for alt in s.split("|") for h in headings)]
    return f"`{stage} ok`: {m.group(1)} has no heading for {', '.join(missing)}" if missing else None


def trace_problem(root: Path, stage: str, artifact_id: str, outcome: str) -> str | None:
    """`ok` of a stage with `traces_to` (02-04) needs an `ok` of that stage on the same epic first: a PRD
    with no BRD on record traces to nothing. 02-brd traces to 01-clarify, whose `ok` only `interview close` writes."""
    if outcome != "ok" or not _cfg_on(root):
        return None
    prior = contracts(loop_registry(root)).get(stage, {}).get("traces_to")
    if not prior or any(e["outcome"] == "ok" for e in memory.read_events(root, stage=prior, artifact_id=artifact_id)):
        return None
    return f"`{stage} ok` traces to {prior}, and {artifact_id or 'this item'} has no `{prior} ok` on record; {prior} comes first"


# ---------- R2: one trace verdict per requirement document, at the `ok` that advances it ----------

TRACE_STAGES = ("02-brd", "03-prd", "04-frd")
TRACE_OK_NOTE = "trace ok"             # the document advanced, and its trace held
TRACE_BROKEN_NOTE = "trace broken"     # the document advanced with a broken trace (the checks were off)
TRACE_REFUSED_NOTE = "trace refused"   # the checks refused the `ok`: nothing advanced
TRACE_REASONS = ("no-doc", "missing", "sections", "no-prior")


def trace_reason(root: Path, stage: str, artifact_id: str, note: str) -> str:
    """Why the document an `ok` of 02-04 names does not trace, or "" when it does: the same checks as
    `evidence_problem` and `trace_problem`, in the same order, run whether `stage_contracts` is on or not."""
    m = _DOC.search(note or "")
    if not m:
        return "no-doc"
    path = _doc_path(root, m.group(1))
    if not path.is_file():
        return "missing"
    headings = [h.lower() for h in _HEADING.findall(path.read_text(encoding="utf-8", errors="replace"))]
    contract = contracts(loop_registry(root)).get(stage, {})
    if any(not any(alt.lower() in h for alt in s.split("|") for h in headings) for s in contract.get("sections", [])):
        return "sections"
    prior = contract.get("traces_to")
    if prior and not any(e["outcome"] == "ok" for e in memory.read_events(root, stage=prior, artifact_id=artifact_id)):
        return "no-prior"
    return ""


def _trace_note(word: str, root: Path, stage: str, note: str, reason: str) -> str:
    m = _DOC.search(note or "")
    prior = contracts(loop_registry(root)).get(stage, {}).get("traces_to") or "-"
    return (f"{word} stage={stage} doc={m.group(1) if m else '-'} traces_to={prior} reason={reason or '-'} "
            f"contracts={'on' if _cfg_on(root) else 'off'}")


def log_trace_verdict(root: Path, stage: str, artifact_id: str, outcome: str, note: str) -> dict | None:
    """The verdict on the document an `ok` of 02-04 advances, written under the reserved name BEFORE the `ok`
    itself, so an `ok` whose verdict cannot be written is not logged (fail closed). One per advance: never
    deduplicated, an advance is a decision. `trace broken` is an advance with a broken trace, which only the
    checks being off (`stage_contracts` false) lets through."""
    if stage not in TRACE_STAGES or outcome != "ok":
        return None
    reason = trace_reason(root, stage, artifact_id, note)
    word = TRACE_BROKEN_NOTE if reason else TRACE_OK_NOTE
    return memory.log_event(root, stage, RECORD_AGENT, artifact_id, "info", note=_trace_note(word, root, stage, note, reason))


def log_trace_refused(root: Path, stage: str, artifact_id: str, outcome: str, note: str) -> bool:
    """The checks refused an `ok` of 02-04: nothing advanced. Best effort and bounded (memory.log_refusal:
    the same note at most once a minute), so a retry loop cannot flood the ledger. Not an R2 opportunity."""
    if stage not in TRACE_STAGES or outcome != "ok":
        return False
    try:
        reason = trace_reason(root, stage, artifact_id, note)
        if not reason:
            return False                 # refused by another check (not this document's trace)
        record = _trace_note(TRACE_REFUSED_NOTE, root, stage, note, reason)
    except Exception:                    # noqa: BLE001 - the refusal stands whatever the record does
        return False
    return memory.log_refusal(root, stage, artifact_id, record)


def loop_registry(root: Path) -> dict[str, Any]:
    from . import loop
    return loop.load_registry(root)


def requirement_docs(root: Path, epic_id: str) -> list[Path]:
    """The documents the latest `ok` of 02-04 of an epic named, those that still exist."""
    out = []
    for stage in ("02-brd", "03-prd", "04-frd"):
        oks = [e for e in memory.read_events(root, stage=stage, artifact_id=epic_id) if e["outcome"] == "ok"]
        m = _DOC.search(oks[-1]["note"]) if oks else None
        if m and (p := _doc_path(root, m.group(1))).is_file() and p not in out:
            out.append(p)
    return out


def untraced_refs(traces: str, docs: list[Path]) -> list[str]:
    """Traces refs (comma-separated; `doc#id` checks the id) that no requirement document contains."""
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in docs).lower()
    refs = [r.strip() for r in traces.split(",") if r.strip()]
    return [r for r in refs if r.rsplit("#", 1)[-1].strip().lower() not in text]


_SEVERITY = re.compile(r"\bseverity=([a-z]+)\b")


def observe_problem(stage: str, outcome: str, note: str) -> str | None:
    if stage != OBSERVE or outcome in ("started", "fail"):     # `fail`: the pass had no telemetry to judge
        return None
    m = _SEVERITY.search(note or "")
    if not m or m.group(1) not in SEVERITIES:
        return f"a 13-observe record names `severity=<{'|'.join(SEVERITIES)}>` in --note"
    if m.group(1) in HUMAN_SEVERITIES and outcome != "deferred":
        return f"a {m.group(1)} finding is logged `deferred`: a human decides what happens next"
    return None


def after_observe(root: Path, stage: str, artifact_id: str, note: str) -> dict | None:
    """A remediation or critical finding: a decision only a human resolves. No epic is opened."""
    m = _SEVERITY.search(note or "")
    if stage != OBSERVE or not m or m.group(1) not in HUMAN_SEVERITIES or not artifact_id:
        return None
    return decisions.defer(root, artifact_id, f"13-observe {m.group(1)} finding on {artifact_id}: {note}",
                           ["open a new epic at Stage 01", "monitor only", "no action"],
                           asked_by="nu-sdlc observe")


# ---------- Stage 06: the ticket check ----------

def ticket_problems(root: Path, epic_id: str) -> list[str]:
    """What keeps `06-tickets ok` of an epic from being logged."""
    e = artifacts.find(root, epic_id)
    if e.kind != "epic":
        return [f"{epic_id} is a {e.kind}"]
    epic_ids = {x.id for x in artifacts.load_all(root, "epic")}
    every = artifacts.load_all(root, "story")
    by_id = {s.id: s for s in every}
    stories = [s for s in every if s.fields.get("Epic") == epic_id and s.status != "Abandoned"]
    out = [f"{s.id}: Epic {s.fields.get('Epic') or '(none)'} is not an epic (an orphan story)"
           for s in every if s.fields.get("Epic") not in epic_ids]
    if not stories:
        return out + [f"{epic_id} has no story"]
    full = lane_of(root, epic_id) == "full"
    docs = requirement_docs(root, epic_id) if full else []    # none recorded (an older ledger): ids unchecked
    for s in stories:
        if docs and (bad := untraced_refs(s.fields.get("Traces") or "", docs)):
            out.append(f"{s.id}: Traces {', '.join(bad)} not found in the epic's BRD, PRD or FRD")
        if not s.acs:
            out.append(f"{s.id}: no acceptance criteria")
        if not (s.fields.get("Blast-Radius") or "").strip():
            out.append(f"{s.id}: no Blast-Radius (`nu-sdlc field {s.id} Blast-Radius <paths>`)")
        if full and not (s.fields.get("Traces") or "").strip():
            out.append(f"{s.id}: no Traces to the requirement it delivers (`nu-sdlc field {s.id} Traces <FRD refs>`)")
        for d in artifacts.depends_on(s):
            if d not in by_id:
                out.append(f"{s.id}: Depends-On {d}, which is not a story")
    out += [f"dependency cycle: {' -> '.join(c)}" for c in _cycles(by_id, [s.id for s in stories])]
    open_ids = decisions.open_story_ids(root)
    out += [f"{x}: an open decision waits for an answer" for x in [epic_id, *(s.id for s in stories)] if x in open_ids]
    return out


def _cycles(by_id: dict[str, artifacts.Artifact], start: list[str]) -> list[list[str]]:
    found: list[list[str]] = []
    seen: set[str] = set()

    def walk(sid: str, path: list[str]) -> None:
        if sid in path:
            cyc = path[path.index(sid):] + [sid]
            if not any(set(cyc) == set(c) for c in found):
                found.append(cyc)
            return
        if sid in seen or sid not in by_id:
            return
        for d in artifacts.depends_on(by_id[sid]):
            walk(d, path + [sid])
        seen.add(sid)

    for sid in start:
        walk(sid, [])
    return found


def tickets_problem(root: Path, stage: str, artifact_id: str, outcome: str) -> str | None:
    if stage != "06-tickets" or outcome != "ok" or not artifact_id or not _cfg_on(root):
        return None
    try:
        if artifacts.find(root, artifact_id).kind != "epic":
            return None
    except SystemExit:
        return None
    problems = ticket_problems(root, artifact_id)
    return ("`06-tickets ok` waits for the ticket check: " + "; ".join(problems[:10])) if problems else None
