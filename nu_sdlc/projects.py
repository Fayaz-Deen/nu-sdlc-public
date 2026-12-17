"""A machine-wide list of the repositories nu-sdlc manages, so one person sees every project at once.

The list is a file outside every repository: `$NU_SDLC_PROJECTS` or `~/.config/nu-sdlc/projects.json`.
It holds names and paths only. Each project keeps its own state, claims, ledger and policy in its own
`nu-sdlc/` folder; nothing here is delivery state, and no command acts on two projects at once.

    nu-sdlc projects add [--name <name>]     register the repo at --root (it must be `init`ed)
    nu-sdlc projects list                    every project: is it there, is it the same project, counts
    nu-sdlc projects remove <name>

A project is identified by its ledger id (config `ledger_id`, which `init` writes and the ledger chain
starts from). A path whose ledger id is not the one registered is reported as `replaced`: another
repository now sits at that path, and its state is not shown under the old name. No credential is kept
here; a project's commands read their own environment.

U5 evidence: each registry decision leaves one reserved-name record (stage `registry`, agent `nu-sdlc`) in the
ledger of the repository it is about, never another project's: `projects add` in the repository at --root
(`registry add ok|refused`), `projects remove` in the repository still at the registered path when it is the same
project (`registry remove ok`), and every `list` or `remove` that meets a replaced path in the repository now
sitting there (`registry replaced ... shown=no|yes`), the one whose state would be shown under the old name. The
registered project of a replaced path cannot be located, so nothing is written for it. Best effort and bounded
(memory.log_refusal): a failed write never changes the answer.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .artifacts import STATE_DIR, load_all, state_root

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

STAGE = "registry"
NOTE = "registry "                          # every U5 record; `log` refuses it under any name
ADD_OK = NOTE + "add ok"                    # registered after the ledger-id check: ids=new|same
ADD_REFUSED = NOTE + "add refused"          # reason=name|registered|replaced|taken
REMOVE_OK = NOTE + "remove ok"              # the entry is gone; recorded in the project still at its path
REPLACED = NOTE + "replaced"                # a path holds another project: shown=no, or shown=yes (the failure)


def _word(name: str | None) -> str:
    return name if name and _NAME.fullmatch(name) else "-"


def _record(root: Path, note: str, outcome: str = "info", *, registered: bool = False) -> None:
    """One U5 record into the ledger of the repository at `root`. `registered`: root is a path read from the
    list, so its own `<root>/nu-sdlc` is the target whatever NU_SDLC_STATE names (that override belongs to the
    command's checkout, never to another registered path)."""
    from . import memory
    prev = os.environ.pop("NU_SDLC_STATE", None) if registered else None
    try:
        memory.log_refusal(root, STAGE, "", note, outcome=outcome)
    finally:
        if prev is not None:
            os.environ["NU_SDLC_STATE"] = prev


def registry_path() -> Path:
    return Path(os.environ.get("NU_SDLC_PROJECTS") or Path.home() / ".config" / "nu-sdlc" / "projects.json")


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    """An exclusive lock next to the list, for one read-modify-write (two `add`s at once lose nothing)."""
    from .locks import file_lock
    with file_lock(registry_path().with_suffix(".lock")):
        yield


def _load() -> dict[str, dict[str, str]]:
    p = registry_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise SystemExit(f"{p} is not JSON; fix or remove it") from None
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, dict[str, str]]) -> None:
    p = registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def _ledger_id(root: Path) -> str | None:
    p = state_root(root) / "config.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("ledger_id")
    except (OSError, json.JSONDecodeError):
        return None


def _own_ledger_id(root: Path) -> str | None:
    """The ledger id in `<root>/nu-sdlc/config.json`: a registered path's own state, never NU_SDLC_STATE's."""
    try:
        return json.loads((Path(root) / STATE_DIR / "config.json").read_text(encoding="utf-8")).get("ledger_id")
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def _refuse_add(root: Path, name: str | None, reason: str, message: str):
    _record(root, f"{ADD_REFUSED} reason={reason} name={_word(name)}")
    raise SystemExit(message)


def add(root: Path, name: str | None = None) -> dict[str, str]:
    root = Path(root).resolve()
    lid = _ledger_id(root)
    if lid is None:
        raise SystemExit(f"{root} has no nu-sdlc state with a ledger id; run `nu-sdlc init` there first")
    name = name or re.sub(r"[^a-z0-9]+", "-", root.name.lower()).strip("-")
    if not _NAME.fullmatch(name or ""):
        _refuse_add(root, name, "name", "--name is lower-case words joined by '-'")
    with _locked():
        data = _load()
        for other, entry in data.items():
            if other != name and (entry.get("ledger_id") == lid or entry.get("path") == str(root)):
                why = "registered" if entry.get("ledger_id") == lid else "replaced"
                _refuse_add(root, name, why, f"this repository is already registered as {other!r}")
        if name in data and data[name].get("ledger_id") != lid:
            why = "replaced" if data[name].get("path") == str(root) else "taken"
            _refuse_add(root, name, why, f"{name!r} names another project ({data[name].get('path')}); pick another name")
        ids = "same" if name in data else "new"
        data = {**data, name: {"path": str(root), "ledger_id": lid}}
        _save(data)
    _record(root, f"{ADD_OK} name={name} check=ledger-id ids={ids}")
    return {"name": name, **data[name]}


def remove(name: str) -> dict[str, Any]:
    with _locked():
        data = _load()
        if name not in data:
            raise SystemExit(f"no project {name!r}")
        entry = data[name]
        _save({k: v for k, v in data.items() if k != name})
    root = Path(entry.get("path", ""))
    lid = _own_ledger_id(root) if root.is_dir() else None
    if lid is not None and lid == entry.get("ledger_id"):
        _record(root, f"{REMOVE_OK} name={_word(name)} path=ok", registered=True)
    elif lid is not None:                                    # another project at the path: its state is untouched
        _record(root, f"{REPLACED} name={_word(name)} shown=no via=remove", registered=True)
    return {"removed": name}


def _counts(root: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in load_all(root, "story"):
        out[s.status] = out.get(s.status, 0) + 1
    return out


def _row(name: str, entry: dict[str, str]) -> dict[str, Any]:
    root = Path(entry.get("path", ""))
    lid = _own_ledger_id(root) if root.is_dir() else None
    state = "missing" if lid is None else "ok" if lid == entry.get("ledger_id") else "replaced"
    row: dict[str, Any] = {"name": name, "path": str(root), "state": state}
    if state == "ok":
        row["stories"] = _counts(root)
    return row


def listing() -> list[dict[str, Any]]:
    rows = [_row(name, entry) for name, entry in sorted(_load().items())]
    for row in rows:                    # U5: judged on the rows as returned, after they are built
        if row["state"] == "replaced":
            shown = "yes" if set(row) - {"name", "path", "state"} else "no"
            _record(Path(row["path"]), f"{REPLACED} name={_word(row['name'])} shown={shown} via=list",
                    "fail" if shown == "yes" else "info", registered=True)
    return rows
