"""The one lock primitive: fcntl on POSIX, msvcrt on Windows, and never a silent no-op (a no-op lets two
writers break the ledger chain). The Windows branch is exercised with a stand-in msvcrt; it has not run
on Windows."""
import errno
import sys
import types

import pytest

from nu_sdlc import locks


def test_a_platform_without_any_lock_refuses_instead_of_writing_unlocked(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "fcntl", None)       # `import fcntl` now raises ImportError
    monkeypatch.setitem(sys.modules, "msvcrt", None)
    with pytest.raises(RuntimeError, match="refuses to write shared state unlocked"):
        with locks.file_lock(tmp_path / "x.lock"):
            pass


def test_without_fcntl_the_windows_lock_is_taken_and_released(tmp_path, monkeypatch):
    calls = []
    fake = types.SimpleNamespace(LK_LOCK=1, LK_UNLCK=0, locking=lambda fd, mode, n: calls.append((mode, n)))
    monkeypatch.setitem(sys.modules, "fcntl", None)
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    with locks.file_lock(tmp_path / "x.lock"):
        assert calls == [(1, 1)]
    assert calls == [(1, 1), (0, 1)]


def test_a_busy_windows_lock_is_retried_until_it_holds(tmp_path, monkeypatch):
    tries = []

    def locking(fd, mode, n):
        tries.append(mode)
        if mode == 1 and len(tries) < 3:
            raise OSError(errno.EACCES, "locked by another process")
    monkeypatch.setitem(sys.modules, "fcntl", None)
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(LK_LOCK=1, LK_UNLCK=0, locking=locking))
    monkeypatch.setattr(locks, "WINDOWS_RETRY_SEC", 0)
    with locks.file_lock(tmp_path / "x.lock"):
        pass
    assert tries == [1, 1, 1, 0]


def test_an_error_that_is_not_contention_is_raised_not_retried(tmp_path, monkeypatch):
    def locking(fd, mode, n):
        raise OSError(errno.EBADF, "bad file descriptor")
    monkeypatch.setitem(sys.modules, "fcntl", None)
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(LK_LOCK=1, LK_UNLCK=0, locking=locking))
    with pytest.raises(OSError):
        with locks.file_lock(tmp_path / "x.lock"):
            pass


def test_the_decisions_and_projects_locks_use_the_same_primitive(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "fcntl", None)
    monkeypatch.setitem(sys.modules, "msvcrt", None)
    from nu_sdlc import decisions, projects
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(tmp_path / "projects.json"))
    for ctx in (decisions._locked(tmp_path), projects._locked()):
        with pytest.raises(RuntimeError):
            with ctx:
                pass
