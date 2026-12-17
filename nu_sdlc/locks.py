"""One file lock per shared file under the state root's `.ledger/`.

An exclusive lock on a lock file, held for one read-modify-write. With `run --parallel` several CLI
processes write the event ledger, the index and the claims file at once; each write takes the lock
named after the file. The lock ends with the process, so it never outlives a crashed writer.

`file_lock` is the one lock primitive (the decisions and projects locks use it too): `fcntl.flock` on
POSIX, `msvcrt.locking` on Windows. A platform with neither raises: a silent no-op would let two
writers break the ledger chain. Windows is not a supported platform yet (runtime-compatibility.md);
this removes one blocker, it is not tested on Windows.
"""

from __future__ import annotations

import contextlib
import errno
import time
from collections.abc import Iterator
from pathlib import Path

from .artifacts import state_root

WINDOWS_RETRY_SEC = 0.05            # msvcrt.locking(LK_LOCK) gives up after about 10 s; retry until it holds


@contextlib.contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """Holds an exclusive lock on `path` (created if missing). Not re-entrant."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:
        fcntl = None
    if fcntl is not None:
        with path.open("a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        return
    try:
        import msvcrt
    except ImportError:
        raise RuntimeError("no file lock on this platform (neither fcntl nor msvcrt); nu-sdlc refuses to "
                           "write shared state unlocked") from None
    with path.open("a+b") as fh:
        while True:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)    # one byte at offset 0 is the whole lock
                break
            except OSError as e:
                if e.errno not in (errno.EACCES, getattr(errno, "EDEADLOCK", errno.EDEADLK)):
                    raise                       # not contention (a bad handle, a permission error): never hang
                time.sleep(WINDOWS_RETRY_SEC)
        try:
            yield
        finally:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def locked(root: Path, name: str) -> Iterator[None]:
    """Holds `.ledger/<name>.lock`. Not re-entrant: never take the same name twice in one call chain."""
    with file_lock(state_root(root) / ".ledger" / f"{name}.lock"):
        yield
