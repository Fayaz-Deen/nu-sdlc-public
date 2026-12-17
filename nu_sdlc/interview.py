"""The Stage 01 interview: what the human said about a request, kept by the CLI.

The main session asks the human in batches (`nu-interviewer` proposes each batch), records every
answer with `nu-sdlc interview record`, reads the whole set back, records the human's yes with
`confirm`, and closes. Stage 02 does not start before `close` has succeeded. One file per epic,
`nu-sdlc/interviews/<EP-id>.jsonl`, append-only, one JSON object per line.

An answer is later cited as `<EP-id>#Q<nn>`: `nu-sdlc decision decide` accepts it as a basis.

The yes of the read-back is the human's. A session cannot run a human-only command, and a
second window for every request would break the interview, so the check is this: Claude Code
runs the reply hook (`_hooks/human_turn.py`) each time the human sends a message or answers a
question, the hook counts those replies, each answer row stores the count at the time it was
recorded, and `confirm` inside a session wants a reply that came after the last answer. An agent
can raise that count, so a confirmation by the count alone does not make the answers a basis for
`decision decide`; a confirmation a human made at a terminal with the passphrase does.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import human, install, memory
from .artifacts import SHORT_PATH_ORIGINS, find, state_root, today
from .decisions import _locked

AREAS = ("users", "scope", "data", "security", "quality", "success", "constraints", "out-of-scope")
CAP = 40
STAGE = "01-clarify"
AGENT = "nu-interviewer"
# IG5: what the CLI itself writes about an interview (the read-back's yes, the depth, the close) goes under
# the reserved name, which `nu-sdlc log` refuses, so a hand-logged copy cannot pass for it. The agent
# `nu-interviewer` still logs its own `started`, `fail` and `deferred` under its own name.
RECORD_AGENT = "nu-sdlc"
# the notes those records start with; `nu-sdlc log` refuses a note that starts the same way, under any name
# R1 (level-5 evidence): every close the CLI decides is on record. `interview closed: ...` (a close),
# `interview close refused reason=<open|unconfirmed> open=<n>` (a close refused, IG2, bounded by
# memory.log_refusal) and `interview close unconfirmed by=ledger` (a close the ledger shows no
# `read-back confirmed` for: the interview file's confirm row came from another route than `confirm`)
CLOSE_REFUSED_NOTE = "interview close refused"
CLOSE_UNCONFIRMED_NOTE = "interview close unconfirmed"
RECORD_NOTES = ("interview closed", "interview depth", "read-back confirmed", CLOSE_REFUSED_NOTE, CLOSE_UNCONFIRMED_NOTE)
EXEMPT_ORIGINS = SHORT_PATH_ORIGINS   # a few recorded questions in place of the interview
NEXT_STAGE = "02-brd"
# the stages no hotfix or quick epic enters
SKIPPED_BY_EXEMPT = ("02-brd", "03-prd", "04-frd", "05-architecture", "06-tickets")
# the fields a row of each kind must carry; a row that lacks one stops the command
_FIELDS = {"answer": ("id", "area", "question", "answer"), "cover": ("area", "by"), "confirm": ("by",), "closed": (),
           "depth": ("depth",)}
# the depth of the interview (registry contract of 01-clarify): which areas must be answered or covered
# before confirm and close. `detailed` (all eight) is the default; a lower depth fits a smaller request.
DEPTHS = ("minimal", "targeted", "detailed", "integration")
DEFAULT_DEPTH = "detailed"
_MINIMAL = ("scope", "success", "out-of-scope")
_TARGETED = ("users", "scope", "success", "constraints", "out-of-scope")
_ANSWERED_AT_INTEGRATION = ("data", "security", "constraints")   # a file cannot cover these at integration depth
_CONTEXT_FILE = re.compile(r"(business-context|architecture-principles)/[a-z0-9]+(?:-[a-z0-9]+)*\.md")


def _path(root: Path, epic_id: str) -> Path:
    return state_root(root) / "interviews" / f"{epic_id}.jsonl"


def _turns_path(root: Path) -> Path:
    return state_root(root) / ".ledger" / "human-turns"


def human_turns(root: Path) -> int:
    """How many replies of the human the reply hook has counted in this repo."""
    try:
        return int(_turns_path(root).read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def human_turn(root: Path) -> int:
    """Count one reply of the human. Called by the reply hook only.
    shortcut: the count is per repo, not per session, and a process that calls this function
    on purpose can raise it; the PreToolUse hook blocks the Bash routes. Upgrade to a per-session
    count signed by the harness if Claude Code ever passes one."""
    with _locked(root):
        count = human_turns(root) + 1
        p = _turns_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{count}\n", encoding="utf-8")
    return count


def _require_epic(root: Path, epic_id: str) -> None:
    if find(root, epic_id).kind != "epic":
        raise SystemExit(f"{epic_id} is not an epic; an interview belongs to an epic")


def _rows(root: Path, epic_id: str) -> list[dict]:
    """Strict: a line that is not a row stops the command. A skipped answer would shift every
    id after it, and a decision cites an answer by its id."""
    p = _path(root, epic_id)
    if not p.exists():
        return []
    rows: list[dict] = []
    for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            obj = None
        well_formed = (isinstance(obj, dict) and obj.get("kind") in _FIELDS
                       and all(isinstance(obj.get(k), str) and obj[k] for k in _FIELDS[obj["kind"]])
                       and obj.get("area", AREAS[0]) in AREAS
                       and type(obj.get("turn", 0)) is int)
        if not well_formed:
            raise SystemExit(f"{p.name} line {n} is not a well-formed interview row")
        rows.append(obj)
    return rows


def _append(root: Path, epic_id: str, row: dict) -> dict:
    p = _path(root, epic_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def context_file_problem(root: Path, ref: str, kinds: tuple[str, ...]) -> str | None:
    """None when `ref` names an existing context file of one of `kinds`, in the product repo or
    in the nu-sdlc checkout the agents were installed from. Else the reason, for the caller to
    refuse with."""
    m = _CONTEXT_FILE.fullmatch(ref or "")
    if not m or m.group(1) not in kinds:
        return f"{ref!r} is not " + " or ".join(f"{k}/<file>.md" for k in kinds)
    homes = [Path(root)] + ([install.assets_root()] if install.assets_root() else [])
    if not any((home / ref).is_file() for home in homes):
        return f"{ref} does not exist in this repo or in the nu-sdlc checkout"
    return None


def _state(epic_id: str, rows: list[dict]) -> dict:
    answers = [r for r in rows if r["kind"] == "answer"]
    superseded = [r["replaces"] for r in answers if r.get("replaces")]
    live = [r for r in answers if r["id"] not in superseded]
    covers = {r["area"]: r["by"] for r in rows if r["kind"] == "cover"}
    depth_row = next((r for r in reversed(rows) if r["kind"] == "depth"), None)
    depth = depth_row["depth"] if depth_row else DEFAULT_DEPTH
    needed = [a for a in AREAS if a in (depth_row.get("areas") or AREAS)] if depth_row else list(AREAS)
    answered_only = set(depth_row.get("answered") or []) if depth_row else set()
    areas = {area: "answered" if any(r["area"] == area for r in live)
             else f"covered by {covers[area]}" if area in covers and area not in answered_only
             else "open" if area in needed else f"not asked at {depth} depth" for area in AREAS}
    last_change = max((i for i, r in enumerate(rows) if r["kind"] in ("answer", "cover", "depth")), default=-1)
    confirms = [r for i, r in enumerate(rows) if r["kind"] == "confirm" and i > last_change]
    open_areas = [a for a in AREAS if areas[a] == "open"]
    return {"epic": epic_id, "depth": depth, "answers": answers, "superseded": superseded, "live": len(live), "areas": areas,
            "open": open_areas, "confirmed": bool(confirms),
            "confirmed_by": confirms[-1]["by"] if confirms else None,
            # the nonce of a human's authorization, when a human confirmed at a terminal
            "confirmed_auth": next((r["auth"] for r in reversed(confirms) if isinstance(r.get("auth"), str)), None),
            # the human-reply count when the last answer or cover was recorded
            "last_turn": int(rows[last_change].get("turn") or 0) if last_change >= 0 else 0,
            # a `closed` row counts only on what `close` checks; a row put there by hand does not
            "closed": any(r["kind"] == "closed" for r in rows) and not open_areas and bool(confirms)}


def state(root: Path, epic_id: str) -> dict:
    _require_epic(root, epic_id)
    return _state(epic_id, _rows(root, epic_id))


def status(root: Path, epic_id: str) -> str:
    """What Stage 02 asks before it starts: `closed`, `open`, or `exempt`. A hotfix epic
    (`Origin: hotfix`) and a quick epic (`Origin: quick`) have a few recorded questions in place
    of the interview and are exempt."""
    _require_epic(root, epic_id)
    if find(root, epic_id).fields.get("Origin") in EXEMPT_ORIGINS:
        return "exempt"
    return "closed" if state(root, epic_id)["closed"] else "open"


def log_problem(root: Path, stage: str, artifact_id: str, outcome: str) -> str | None:
    """Why `nu-sdlc log` must refuse this event, or None. The two rules the interview needs
    from the ledger: its `ok` is written by `close` only, and Stage 02 waits for it."""
    if stage == STAGE and outcome == "ok":
        return f"`{STAGE} ok` is written by `nu-sdlc interview close`, never by hand"
    if stage not in SKIPPED_BY_EXEMPT or outcome != "started" or find(root, artifact_id).kind != "epic":
        return None
    word = status(root, artifact_id)
    if word == "exempt":
        origin = find(root, artifact_id).fields["Origin"]
        return (f"{artifact_id} is a {origin} epic; a {origin} epic skips Stages 02 to 06. A request that needs a "
                "BRD is a new epic with an interview")
    if word == "open" and stage == NEXT_STAGE:
        return (f"the interview of {artifact_id} is open; Stage 02 starts after `nu-sdlc interview close` "
                f"(`nu-sdlc interview show {artifact_id}` lists what is left)")
    return None


def note_problem(note: str) -> str | None:
    """Why `nu-sdlc log` must refuse this note, or None: it starts like a record the interview commands
    write (IG5). Refused under any stage and any name, so no look-alike reaches the ledger."""
    if note.startswith(RECORD_NOTES):
        return (f"a note starting {note.split(':')[0][:40]!r} is written by `nu-sdlc interview` only "
                "(confirm, depth, close); nothing was logged")
    return None


def credited_agent(event: dict) -> str:
    """The agent an outcome counts for in the agent statistics. The close is written under the reserved
    name (IG5) but closes the interviewer's stage, so it counts for `nu-interviewer`, as it did when it
    was written under that name."""
    if (event.get("stage") == STAGE and event.get("agent") == RECORD_AGENT and event.get("outcome") == "ok"
            and (event.get("note") or "").startswith("interview closed")):
        return AGENT
    return event.get("agent", "")


def answer(root: Path, epic_id: str, answer_id: str) -> dict | None:
    """The answer with this id, unless a later answer replaced it."""
    st = state(root, epic_id)
    return next((r for r in st["answers"] if r["id"] == answer_id and r["id"] not in st["superseded"]), None)


def _open_state(root: Path, epic_id: str, area: str | None = None) -> dict:
    _require_epic(root, epic_id)
    if area is not None and area not in AREAS:
        raise SystemExit(f"unknown area {area!r}; the areas are: {', '.join(AREAS)}")
    st = _state(epic_id, _rows(root, epic_id))
    if st["closed"]:
        raise SystemExit(f"the interview of {epic_id} is closed; a later question is a `nu-sdlc decision defer`")
    return st


def record(root: Path, epic_id: str, area: str, question: str, answer_text: str, *,
           replaces: str | None = None, date: str | None = None) -> dict:
    if not question.strip() or not answer_text.strip():
        raise SystemExit("the question or the answer is empty; record what was asked and what the human said")
    with _locked(root):
        st = _open_state(root, epic_id, area)
        if len(st["answers"]) >= CAP:
            raise SystemExit(f"the interview of {epic_id} has {CAP} answers, which is the cap; confirm and close it")
        live = {r["id"] for r in st["answers"]} - set(st["superseded"])
        if replaces is not None and replaces not in live:
            raise SystemExit(f"no answer {replaces} to replace in the interview of {epic_id}")
        row = {"kind": "answer", "id": f"Q{len(st['answers']) + 1:02d}", "area": area,
               "question": question.strip(), "answer": answer_text.strip(), "asked": date or today(),
               "turn": human_turns(root)}
        if replaces is not None:
            row["replaces"] = replaces
        return _append(root, epic_id, row)


def cover(root: Path, epic_id: str, area: str, by: str, *, date: str | None = None) -> dict:
    with _locked(root):
        _open_state(root, epic_id, area)
        problem = context_file_problem(root, by, ("business-context",))
        if problem:
            raise SystemExit(f"cannot cover {area}: {problem}")
        return _append(root, epic_id, {"kind": "cover", "area": area, "by": by, "date": date or today(),
                                       "turn": human_turns(root)})


def _confirmable(root: Path, epic_id: str) -> dict:
    st = _open_state(root, epic_id)
    if st["open"]:
        raise SystemExit(f"cannot confirm the interview of {epic_id}: open: {', '.join(st['open'])}")
    if not st["live"]:
        raise SystemExit(f"cannot confirm the interview of {epic_id}: it has no answer of the human. "
                         "A file can cover an area; it cannot stand in for the whole interview")
    return st


def confirm(root: Path, epic_id: str, *, by: str, date: str | None = None) -> dict:
    """The human read the answers back and said yes; `by` goes to the ledger. A human at a
    terminal in a repo with an enrolled human authorizes with the passphrase, and the row cites
    it: only such a confirmation makes the answers a basis for `decision decide`. Otherwise (an
    agent's session) it needs a reply of the human after the last answer (module docstring)."""
    if not (by or "").strip():
        raise SystemExit("confirm needs --by <the human's name>; it goes to the ledger")
    nonce = None
    if human.at_terminal(root):
        with _locked(root):
            before = _confirmable(root, epic_id)
        nonce = human.authorize(root, "interview-confirm", epic_id, by,
                                detail=f"confirm the read-back of {epic_id}: {before['live']} answer(s); "
                                       f"`nu-sdlc interview show {epic_id}` lists them")
    with _locked(root):
        st = _confirmable(root, epic_id)
        if nonce and (st["answers"], st["areas"]) != (before["answers"], before["areas"]):
            raise SystemExit(f"the interview of {epic_id} changed while the passphrase was asked; nothing was "
                             "confirmed. Read it back again")
        if nonce is None and human_turns(root) <= st["last_turn"]:
            raise SystemExit(
                f"cannot confirm the interview of {epic_id}: no reply of the human is on record since the last "
                f"answer was recorded. Show the read-back (`nu-sdlc interview show {epic_id}`), ask for a yes, and "
                "confirm only after the human replied. With nobody to ask, leave the interview open. (The nu-sdlc "
                "hooks count the replies: `nu-sdlc hooks install` when they are missing. An enrolled human can "
                "also run this command in a terminal and type the passphrase.)")
        row = {"kind": "confirm", "by": by, "date": date or today()}
        if nonce:
            row.update(auth=nonce, ts=human.now())
        row = _append(root, epic_id, row)
    memory.log_event(root, STAGE, RECORD_AGENT, epic_id, "info",
                     note=f"read-back confirmed by {by}" + (f" {human.cite(nonce)}" if nonce else ""))
    return row


def set_depth(root: Path, epic_id: str, depth: str) -> dict:
    """Record the interview's depth. `minimal` needs the quick lane's fit check to hold; `targeted` adds
    the data and security areas unless the latest fit record says there is no data store and no sign-in,
    payment or infrastructure; `integration` asks all eight and lets no file cover data, security or
    constraints. Changing the depth needs a new read-back."""
    if depth not in DEPTHS:
        raise SystemExit(f"unknown depth {depth!r}; the depths are: {', '.join(DEPTHS)}")
    with _locked(root):
        _open_state(root, epic_id)
        row: dict = {"kind": "depth", "depth": depth, "turn": human_turns(root)}
        if depth == "minimal":
            if not fits(root, epic_id):
                raise SystemExit(f"minimal depth needs a fit record for {epic_id} that holds on all four lines "
                                 "(`nu-sdlc fit`); ask at targeted depth or more")
            row["areas"] = list(_MINIMAL)
        elif depth == "targeted":
            fit = _latest_fit(root, epic_id)
            row["areas"] = list(_TARGETED) + [a for a, line in (("data", "no-data-store"),
                                                                ("security", "no-signin-payment-infra"))
                                              if fit.get(line) != "yes"]
        elif depth == "integration":
            row["answered"] = list(_ANSWERED_AT_INTEGRATION)
        _append(root, epic_id, row)
    memory.log_event(root, STAGE, RECORD_AGENT, epic_id, "info",
                     note=f"interview depth {depth}: areas {', '.join(row.get('areas') or AREAS)}")
    return state(root, epic_id)


def _latest_fit(root: Path, epic_id: str) -> dict[str, str]:
    records = _fit_records(root, epic_id)
    return dict(zip(FIT_LINES, records[-1][0].groups()[1:])) if records else {}


def close(root: Path, epic_id: str, *, date: str | None = None) -> dict:
    with _locked(root):
        st = state(root, epic_id)
        if st["closed"]:
            return st
        if st["open"]:
            memory.refuse(root, STAGE, epic_id, f"{CLOSE_REFUSED_NOTE} reason=open open={len(st['open'])}",
                          f"cannot close the interview of {epic_id}: open: {', '.join(st['open'])}")
        if not st["confirmed"]:
            memory.refuse(root, STAGE, epic_id, f"{CLOSE_REFUSED_NOTE} reason=unconfirmed open=0",
                          f"cannot close the interview of {epic_id}: the answers are not confirmed. Show them "
                          "to the human (`nu-sdlc interview show`), then `nu-sdlc interview confirm`")
        _append(root, epic_id, {"kind": "closed", "date": date or today()})
    live = len(st["answers"]) - len(st["superseded"])
    memory.log_event(root, STAGE, RECORD_AGENT, epic_id, "ok", note=f"interview closed: {live} answer(s), depth {st['depth']}")
    _check_readback_on_record(root, epic_id)
    return {**st, "closed": True}


def _check_readback_on_record(root: Path, epic_id: str) -> None:
    """R1: the close is held to the ledger, not only to the interview file: a close with no `read-back
    confirmed` under the reserved name for the epic (a confirm row written to the file by hand) is the
    control failing, on record as `interview close unconfirmed by=ledger`. Best effort: never stops a close."""
    try:
        if not any(e["agent"] == RECORD_AGENT and e["note"].startswith("read-back confirmed")
                   for e in memory.read_events(root, stage=STAGE, artifact_id=epic_id)):
            memory.log_event(root, STAGE, RECORD_AGENT, epic_id, "info", note=f"{CLOSE_UNCONFIRMED_NOTE} by=ledger")
    except (Exception, SystemExit):
        pass


# ---------- the quick lane's fit check ----------

# the four lines of the fit check in stages/quick.md, each answered yes (it holds) or no
FIT_LINES = ("small", "no-data-store", "no-shared-contract", "no-signin-payment-infra")
FIT_STAGE = "quick"
FIT_AGENT = "nu-sdlc"          # reserved: `nu-sdlc log` refuses it, so only `nu-sdlc fit` writes a record
_FIT_NOTE = re.compile(r"^fit (fits|does not fit): " + "; ".join(f"{k}=(yes|no)" for k in FIT_LINES))


def _fit_records(root: Path, epic_id: str) -> list[tuple[re.Match, str]]:
    return [(m, e["note"]) for e in memory.read_events(root, stage=FIT_STAGE, agent=FIT_AGENT, artifact_id=epic_id)
            if (m := _FIT_NOTE.match(e["note"]))]


def record_fit(root: Path, epic_id: str, answers: dict[str, str], by: str, note: str = "") -> dict:
    """One ledger event that holds the four answers. The latest record of an epic decides. A record
    that says "fits" after one that said "does not fit" is a human's (the audit's A-8): it asks for
    the passphrase at a terminal and cites the authorization."""
    if find(root, epic_id).kind != "epic":
        raise SystemExit(f"{epic_id} is not an epic; the fit check is recorded on the quick epic")
    if by == FIT_AGENT:
        raise SystemExit(f"the agent name {FIT_AGENT!r} is kept for events the CLI writes itself")
    if set(answers) != set(FIT_LINES) or any(v not in ("yes", "no") for v in answers.values()):
        raise SystemExit(f"the fit check needs yes or no for each of: {', '.join(FIT_LINES)}")
    if "\n" in note or "\r" in note:
        raise SystemExit("a fit note is one line")
    ok = all(answers[k] == "yes" for k in FIT_LINES)
    nonce = None
    if ok and any(m.group(1) == "does not fit" for m, _ in _fit_records(root, epic_id)):
        nonce = human.authorize(root, "fit", epic_id, by if by in human.enrolled(root) else None,
                                detail=f"record that {epic_id} fits the quick lane after a record that it did not")
    text = (f"fit {'fits' if ok else 'does not fit'}: " + "; ".join(f"{k}={answers[k]}" for k in FIT_LINES)
            + f"; by={by}" + (f"; note={note}" if note else "") + (f" {human.cite(nonce)}" if nonce else ""))
    memory.log_event(root, FIT_STAGE, FIT_AGENT, epic_id, "info", note=text)
    return {"epic": epic_id, "fits": ok, "answers": answers, "by": by}


def fits(root: Path, epic_id: str) -> bool:
    """The latest fit record the CLI wrote for the epic holds on all four lines; after a record that
    said it does not fit, only when it cites a human's authorization for that epic."""
    records = _fit_records(root, epic_id)
    if not records:
        return False
    m, text = records[-1]
    if m.group(1) != "fits" or not all(g == "yes" for g in m.groups()[1:]):
        return False
    if not any(r.group(1) == "does not fit" for r, _ in records[:-1]):
        return True
    cited = re.search(r"\bauth=([0-9a-f]{16})$", text)
    return bool(cited) and human.cited_problem(root, cited.group(1), "fit", epic_id) is None
