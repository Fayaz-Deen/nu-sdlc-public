"""Human decisions, deferred by agents and answered in batch.

An agent that hits a judgment call runs `faylo decision defer <story> "question" --option a --option b`
and keeps working on everything else. A human runs `decision list`, then `decision resolve <id> "answer"`.
A story with an open decision cannot reach Done (gate invariant).
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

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


def load(root: Path) -> list[dict]:
    p = _path(root)
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def _save(root: Path, rows: list[dict]) -> None:
    p = _path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))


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
