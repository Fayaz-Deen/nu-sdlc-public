"""Human decisions, deferred by agents and answered in batch.

An agent that hits a judgment call runs `nu-sdlc decision defer <story> "question" --option a --option b`
and keeps working on everything else. A human runs `decision list`, then `decision resolve <id> "answer"`.
A story with an open decision cannot reach Done (gate invariant).

`decision decide` lets an agent answer one, only with a basis the CLI can check: an interview
answer or a context file. A human overturns such an answer with `decision resolve`.
"""

from __future__ import annotations

import contextlib
import json
import re
from pathlib import Path

from . import gitio, human, memory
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
          date: str | None = None, paths: list[str] | None = None) -> dict:
    """A new open decision, or the open one that already asks the same question about the same item.
    `paths` (the floor's not-quick decision): the sorted paths it asks about; the open one is brought
    up to date, so the human answers about what is there now."""
    find(root, story_id)
    row = {"id": new_id("decision"), "story": story_id, "question": question, "options": options,
           "asked_by": asked_by, "asked": date or today(), "status": "open", "answer": None,
           "answered_by": None, "answered": None, **({"paths": sorted(paths)} if paths is not None else {})}
    with _locked(root):
        rows = load(root)
        same = next((r for r in rows if r["status"] == "open" and r["story"] == story_id
                     and r["question"].strip() == question.strip()), None)
        if same is not None:
            if paths is not None and same.get("paths") != sorted(paths):
                same["paths"] = sorted(paths)
                _save(root, rows)
            return same
        rows.append(row)
        _save(root, rows)
    return row


LEDGER_STAGE = "decision"
_ROUTE_RAISED = "nu-sdlc route"
_HUMAN_ONLY_RAISERS = (_ROUTE_RAISED, "nu-sdlc observe", "nu-sdlc verify run")   # decisions `decide` never answers
_INTERVIEW_BASIS = re.compile(r"(EP-[0-9A-Z]+)#(Q\d{2,})")
_CONTEXT_KINDS = ("business-context", "architecture-principles")
_AGENT_ANSWER = ("answer", "answered_by", "answered", "basis", "reason")


def _resolvable(root: Path, decision_id: str) -> tuple[list[dict], dict]:
    rows = load(root)
    r = next((x for x in rows if x["id"] == decision_id), None)
    if r is None:
        raise SystemExit(f"no decision {decision_id}")
    if r["status"] != "open" and "basis" not in r:
        raise SystemExit(f"{decision_id} already resolved")
    return rows, r


def resolve(root: Path, decision_id: str, answer: str, *, by: str | None = None, date: str | None = None) -> dict:
    """A human's answer, after the passphrase at a terminal; the row cites the authorization. It
    also overturns an answer an agent gave with `decide` (a row that carries a basis): the agent's
    answer goes to the ledger and stays on the row."""
    _, seen = _resolvable(root, decision_id)
    by = human.default_name(root, by)
    shown = f"; paths: {', '.join(seen['paths'])}" if seen.get("paths") else ""
    nonce = human.authorize(root, "decision-resolve", decision_id, by,
                            detail=f"answer {decision_id} ({human.show(seen['question'] + shown, 400)}) with: {human.show(answer)}")
    with _locked(root):
        rows, r = _resolvable(root, decision_id)
        if r.get("paths") != seen.get("paths"):    # the answer covers the paths the human was shown
            raise SystemExit(f"{decision_id} now asks about other paths than the ones shown; nothing was answered. "
                             "List it again and answer what it asks now")
        overturned = {k: r.pop(k, None) for k in _AGENT_ANSWER} if r["status"] != "open" else None
        if overturned:
            r["overturned"] = overturned
        r.update(status="resolved", answer=answer, answered_by=by, answered=date or today(),
                 auth=nonce, answered_at=human.now())
        _save(root, rows)
    if overturned:
        memory.log_event(root, LEDGER_STAGE, by, r["story"], "info",
                         note=f"overturned {decision_id}: was {overturned['answer']!r} by "
                              f"{overturned['answered_by']} (basis {overturned['basis']})")
    return r


def _epic_of(root: Path, artifact_id: str) -> str | None:
    """The epic a decision belongs to: the artifact itself, its `Epic`, or the epic of its `Story`."""
    art = find(root, artifact_id)
    for _ in range(2):
        if art.kind == "epic":
            break
        parent = art.fields.get("Epic") or art.fields.get("Story")
        if not parent:
            return None
        art = find(root, parent)
    return art.id if art.kind == "epic" else None


def _basis_problem(root: Path, basis: str, artifact_id: str) -> str | None:
    """None when the basis holds for a decision on `artifact_id`: a context file that exists, or
    an answer of the interview of the same epic, not replaced, in an interview the human
    confirmed and closed. A hotfix epic has triage answers and no close. A quick epic has no
    read-back either and is open to any small request, so its answers are not a basis."""
    from . import interview   # interview imports this module for the file lock
    m = _INTERVIEW_BASIS.fullmatch(basis or "")
    if m:
        epic_id, answer_id = m.groups()
        if epic_id != _epic_of(root, artifact_id):
            return f"{epic_id} is not the epic of {artifact_id}; an answer is a basis only inside its own epic"
        if find(root, epic_id).fields.get("Origin") == "quick":
            return (f"{epic_id} is a quick epic: no human confirmed a read-back of its answers, so an answer is "
                    "not a basis. Give a context file, or leave the decision to a human")
        if not interview.answer(root, epic_id, answer_id):
            return f"no answer {answer_id} in the interview of {epic_id}"
        if interview.status(root, epic_id) == "open":
            return (f"the interview of {epic_id} is not closed; an answer is a basis once the human "
                    "confirmed the read-back")
        problem = human.cited_problem(root, interview.state(root, epic_id)["confirmed_auth"], "interview-confirm", epic_id)
        if problem:   # the reply count alone can be raised by an agent (DECISIONS.md D-2)
            return (f"the read-back of {epic_id} was confirmed without a human's passphrase ({problem}); an answer "
                    f"is a basis only when a human ran `nu-sdlc interview confirm {epic_id}` at a terminal. The "
                    "decision stays open for a human")
        return None
    if (basis or "").split("/", 1)[0] in _CONTEXT_KINDS:
        return interview.context_file_problem(root, basis, _CONTEXT_KINDS) or _reviewed_file_problem(root, basis)
    return (f"{basis!r} is not a basis; give an interview answer (<EP-id>#Q<nn>), "
            "business-context/<file>.md or architecture-principles/<file>.md")


def _reviewed_file_problem(root: Path, ref: str) -> str | None:
    """A basis file is tracked, unchanged in the working tree and equal to its version in the base
    branch the profile names (DECISIONS.md D-3): an agent could write the rule it then cites. A file
    only in the nu-sdlc checkout this package runs from is tracked and unchanged there."""
    from . import install, profile
    if (Path(root) / ref).is_file():
        home, base = Path(root), profile.effective(root)["base_branch"]
        if not base:
            return "the profile names no base branch, so the file cannot be compared with it; a human sets `base_branch`"
    else:
        home, base = install.own_checkout(), None
        if home is None or not (home / ref).is_file():
            return f"{ref} is not in this repo or in the nu-sdlc checkout this package runs from"
    if gitio.run(home, "ls-files", "--error-unmatch", "--", ref)[0] != 0:
        return f"{ref} is not tracked by git; a basis is a file a human reviewed and committed"
    if gitio.out(home, "status", "--porcelain", "--", ref):
        return f"{ref} has changes that are not committed; a basis is the reviewed version"
    if base is not None and gitio.out(home, "rev-parse", "--verify", "--quiet", f"{base}:{ref}") != gitio.out(
            home, "hash-object", "--", ref):
        return f"{ref} is not the same as in the base branch {base}; a basis is the version a human merged there"
    return None


def decide(root: Path, decision_id: str, answer: str, *, basis: str, reason: str, by: str,
           date: str | None = None) -> dict:
    """An agent's answer to an open decision. Refused without a basis that exists, and for a
    decision `nu-sdlc route` raised: a story that failed its retries stays with a human."""
    if not (reason or "").strip():
        raise SystemExit("decide needs a --reason: one sentence on how the basis answers the question")
    if not (by or "").strip():
        raise SystemExit("decide needs --by <agent>; it goes to the ledger")
    with _locked(root):   # the basis is checked under the lock the interview writes under
        rows = load(root)
        r = next((x for x in rows if x["id"] == decision_id), None)
        if r is None:
            raise SystemExit(f"no decision {decision_id}")
        if r["status"] != "open":
            raise SystemExit(f"{decision_id} already resolved")
        if str(r.get("asked_by") or "").startswith(_ROUTE_RAISED):
            raise SystemExit(f"{decision_id} was raised by `nu-sdlc route` after a stage failed its retries; "
                             "it stays with a human")
        if str(r.get("asked_by") or "").startswith(_HUMAN_ONLY_RAISERS):
            raise SystemExit(f"{decision_id} was raised by `{r.get('asked_by')}` for a human to judge (a 13-observe "
                             "finding, or Verify lines changed after a run); it stays with a human")
        problem = _basis_problem(root, basis, r["story"])
        if problem:
            raise SystemExit(f"cannot decide {decision_id}: {problem}")
        r.update(status="resolved", answer=answer, answered_by=by, answered=date or today(),
                 basis=basis, reason=reason.strip())
        _save(root, rows)
    memory.log_event(root, LEDGER_STAGE, by, r["story"], "info", note=f"decided {decision_id}: basis {basis}")
    return r


def open_for(root: Path, story_id: str) -> list[dict]:
    return [r for r in load(root) if r["story"] == story_id and r["status"] == "open"]


def open_story_ids(root: Path) -> set[str]:
    """Every story with an open decision, from one read -- for callers that check many stories."""
    return {r["story"] for r in load(root) if r["status"] == "open"}
