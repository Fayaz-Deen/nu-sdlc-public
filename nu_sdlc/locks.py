"""One file lock per shared file under the state root's `.ledger/`.

Same kind as the decisions lock: an exclusive fcntl flock, held for one
read-modify-write. With `run --parallel` several CLI processes write the
event ledger, the index and the claims file at once; each write takes the
lock named after the file. A flock ends with the process, so it never
outlives a crashed writer. fcntl is POSIX-only; without it the lock is a no-op.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from pathlib import Path

from .artifacts import state_root


@contextlib.contextmanager
def locked(root: Path, name: str) -> Iterator[None]:
    """Holds `.ledger/<name>.lock`. Not re-entrant: never take the same name twice in one call chain."""
    lock = state_root(root) / ".ledger" / f"{name}.lock"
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
