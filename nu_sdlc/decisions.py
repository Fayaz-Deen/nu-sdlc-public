"""Human decisions, deferred by agents and answered in batch.

An agent that hits a judgment call runs `nu-sdlc decision defer <story> "question" --option a --option b`
and keeps working on everything else. A human runs `decision list`, then `decision resolve <id> "answer"`.
A story with an open decision cannot reach Done (gate invariant).
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

from . import human
from .artifacts import find, state_root, today
from .ids import new_id


def _path(root: Path) -> Path:
    return state_root(root) / "decisions.jsonl"


@contextlib.contextmanager
def _locked(root: Path):
    """Serialises read-modify-write of decisions.jsonl. Two agents (or a
    hook and an agent) deferring at once would otherwise lose a row.
    fcntl is POSIX-only; on platforms without it the lock is a no-op."""
    lock = state_root(root) / ".ledger" / "decisions.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # pragma: no cover
        yield
        return
    with lock.open("a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


_REQUIRED = ("id", "story", "question", "status")


def _well_formed(obj) -> bool:
    return isinstance(obj, dict) and all(isinstance(obj.get(k), str) for k in _REQUIRED) and obj["status"] in ("open", "resolved")


def load(root: Path, *, strict: bool = False) -> list[dict]:
    """Malformed lines are skipped so one bad line never takes the loop down;
    `nu-sdlc gate` calls with strict=True and reports them instead."""
    p = _path(root)
    if not p.exists():
        return []
    rows: list[dict] = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            obj = None
        if _well_formed(obj):
            rows.append(obj)
        elif strict:
            raise SystemExit(f"decisions.jsonl line {n} is not a well-formed decision")
    return rows


def problems(root: Path) -> list[str]:
    try:
        load(root, strict=True)
    except SystemExit as e:
        return [str(e)]
    return []


def _save(root: Path, rows: list[dict]) -> None:
    """Atomic: a crash mid-write must not truncate every decision."""
    p = _path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(p)


def defer(root: Path, story_id: str, question: str, options: list[str], *, asked_by: str = "agent",
          date: str | None = None) -> dict:
    find(root, story_id)
    row = {"id": new_id("decision"), "story": story_id, "question": question, "options": options,
           "asked_by": asked_by, "asked": date or today(), "status": "open", "answer": None,
           "answered_by": None, "answered": None}
    with _locked(root):
        rows = load(root)
        rows.append(row)
        _save(root, rows)
    return row


def resolve(root: Path, decision_id: str, answer: str, *, by: str, date: str | None = None) -> dict:
    human.require_human("decision resolve")
    if human.override_name():
        by = f"{by} [NU_SDLC_HUMAN={human.override_name()}]"
    with _locked(root):
        rows = load(root)
        for r in rows:
            if r["id"] == decision_id:
                if r["status"] != "open":
                    raise SystemExit(f"{decision_id} already resolved")
                r.update(status="resolved", answer=answer, answered_by=by, answered=date or today())
                _save(root, rows)
                return r
    raise SystemExit(f"no decision {decision_id}")


def open_for(root: Path, story_id: str) -> list[dict]:
    return [r for r in load(root) if r["story"] == story_id and r["status"] == "open"]


def open_story_ids(root: Path) -> set[str]:
    """Every story with an open decision, from one read -- for callers that check many stories."""
    return {r["story"] for r in load(root) if r["status"] == "open"}
