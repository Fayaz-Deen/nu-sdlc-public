"""A state-service request's snapshot, and what a crash left (service.py).

Before an operation the service writes INFLIGHT: the request, the ledger head and every state file's size
and mtime. If the service dies, its next start compares and appends the changed files to INTERRUPTED,
which `service status` and the gate read. Nothing is rolled back: a human checks the files and clears it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from . import artifacts, memory

MARKER = Path(".ledger") / "service.json"       # in the state folder: where an agent's CLI finds the socket
INFLIGHT = Path(".ledger") / "service-inflight.json"        # the running request's snapshot; gone when it ends
INTERRUPTED = Path(".ledger") / "service-interrupted.json"  # crashed requests that changed files; a human clears it


def write_json(p: Path, data: Any) -> None:
    """Temp file and rename, mode 0644 (the agent's CLI and the gate read it)."""
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(data) + "\n")
    os.replace(tmp, p)


_SKIP = {str(MARKER), str(INFLIGHT), str(INTERRUPTED)}


def state_files(state: Path) -> dict[str, list[int]]:
    """{path under the state folder: [size, mtime_ns]}: what a request may change, the service's own
    files, temp files and locks left out. shortcut: size and mtime, not content hashes; a same-size
    rewrite within one mtime tick is missed. Hash the files if that matters."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(state):
        dirnames[:] = [d for d in dirnames if d != "service-tmp"]
        for n in filenames:
            rel = str((Path(dirpath) / n).relative_to(state))
            if rel in _SKIP or n.endswith((".lock", ".tmp")):
                continue
            with contextlib.suppress(OSError):
                st = os.lstat(Path(dirpath) / n)
                out[rel] = [st.st_size, st.st_mtime_ns]
    return out


def changed_files(before: dict, after: dict) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def ledger_head(state: Path) -> str:
    """The sha256 of the ledger's last line (what the next event links to), read from its tail."""
    try:
        with open(state / ".ledger" / "events.jsonl", "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 256 * 1024))
            last = memory._last_line(f.read())
    except OSError:
        last = None
    return hashlib.sha256(last).hexdigest() if last else ""


def interrupted(root: Path) -> list[dict]:
    """The crashed requests that changed state files, as the service recorded them at its restart."""
    try:
        data = json.loads((artifacts.state_root(Path(root)) / INTERRUPTED).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        return [{"request_id": "?", "op": "?", "changed": [f"{INTERRUPTED} cannot be read ({e})"]}]
    return data if isinstance(data, list) else []


def interrupted_problems(root: Path) -> list[str]:
    """The gate's record check: a crashed request's changed files stay a problem until a human clears them."""
    return [f"state service request {r.get('request_id')} ({r.get('op')}) was cut by a crash and changed "
            f"{', '.join(map(str, r.get('changed', [])))[:1000]}; nothing was rolled back - a human checks these "
            f"files against the ledger, then removes nu-sdlc/{INTERRUPTED}" for r in interrupted(root)]
