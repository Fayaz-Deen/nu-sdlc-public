"""`nu-sdlc stale`: planning documents that changed after a later stage was built on them.

When the BRD, PRD or FRD a `02/03/04 ok` named (`doc=<path>`) is modified after a later Phase 1 stage
logged `ok`, that stage's output, and the stories opened at Stage 06, may no longer match. A read, and
a hint: it compares the file's modification time with the ledger's times, so a copy or a checkout that
touches the file also counts. `stages/rescope.md` says what to do about it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import artifacts, memory, stages

DOC_STAGES = ("02-brd", "03-prd", "04-frd")
LATER = ("03-prd", "04-frd", "05-architecture", "06-tickets")
GRACE_S = 1                                     # the ledger's time is to the second


def _ts(e: dict) -> float:
    return datetime.strptime(e["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def findings(root: Path, epic_id: str | None = None) -> list[dict]:
    out: list[dict] = []
    with memory.one_read():
        epics = [e for e in artifacts.load_all(root, "epic") if epic_id in (None, e.id)]
        stories = artifacts.load_all(root, "story")
        for ep in epics:
            last_ok = {}
            for e in memory.read_events(root, artifact_id=ep.id):
                if e["outcome"] == "ok":
                    last_ok[e["stage"]] = e
            docs = {}
            for st in DOC_STAGES:
                m = stages._DOC.search(last_ok[st]["note"]) if st in last_ok else None
                if m and (p := stages._doc_path(root, m.group(1))).is_file():
                    docs[st] = p
            for st, doc in docs.items():
                changed = doc.stat().st_mtime
                for later in LATER[LATER.index(st) + 1 if st in LATER else 0:]:
                    if later not in last_ok or docs.get(later) == doc:   # one shared document is not stale against itself
                        continue
                    if changed > _ts(last_ok[later]) + GRACE_S:
                        open_stories = ([s.id for s in stories if s.fields.get("Epic") == ep.id
                                         and s.status not in artifacts.CLOSED] if later == "06-tickets" else [])
                        out.append({"epic": ep.id, "document": str(doc), "of": st, "after": later,
                                    "stage_ok": last_ok[later]["ts"],
                                    "changed": datetime.fromtimestamp(changed, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "stories": open_stories})
    return out
