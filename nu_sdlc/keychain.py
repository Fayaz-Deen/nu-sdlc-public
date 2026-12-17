"""The human's authorization key in the macOS login keychain, used behind Touch ID (or the device
password). The key is the PBKDF2 output `human._derive` makes; the passphrase is never stored, and
the helper never prints or returns the key: it answers check values only.

A small Swift helper (`_keychain/nu_sdlc_keychain.swift`) does the keychain work. It is built on
demand with /usr/bin/swiftc into ~/.config/nu-sdlc/bin/nu-sdlc-keychain (mode 700), signed ad hoc
with the hardened runtime, and rebuilt when the source's sha256 (kept next to it) changes. A helper
binary, or its folder, that is a symbolic link, not owned by this user, or group- or world-writable
is refused. The key goes to the helper on stdin, once, at `store`: never on argv.

A `Session` is one run of the helper's `mac` command: one Touch ID prompt, which the helper words
from the one authorization it may then make, and up to three batches of check values after it.
docs/security/KEYCHAIN-TOUCH-ID.md says what this does and does not protect.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import select
import stat
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

SERVICE = "nu-sdlc-human"
SOURCE = Path(__file__).resolve().parent / "_keychain" / "nu_sdlc_keychain.swift"
SWIFTC = "/usr/bin/swiftc"
CODESIGN = "/usr/bin/codesign"
TIMEOUT_SEC = 120            # the owner answers the Touch ID prompt within this
BUILD_TIMEOUT_SEC = 600
MAX_MESSAGES = 1000          # the helper's own limit per run (maxMessages)
REFUSED, AUTH_FAILED, NOT_FOUND, OTHER = 1, 2, 3, 4      # the helper's exit codes (0 is ok)


class KeychainError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def helper_dir() -> Path:
    return Path.home() / ".config" / "nu-sdlc" / "bin"


def helper_path() -> Path:
    return helper_dir() / "nu-sdlc-keychain"


def available() -> bool:
    """macOS, the helper's source, and a compiler or an already built helper."""
    return sys.platform == "darwin" and SOURCE.is_file() and (Path(SWIFTC).is_file() or helper_path().is_file())


def _check_owned(p: Path) -> None:
    """Refuses a path that is a symbolic link, not this user's, or writable by group or others."""
    st = os.lstat(p)
    if stat.S_ISLNK(st.st_mode):
        raise KeychainError(OTHER, f"{p} is a symbolic link; the keychain helper is not run")
    if st.st_uid != os.getuid():
        raise KeychainError(OTHER, f"{p} is not owned by this user; the keychain helper is not run")
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise KeychainError(OTHER, f"{p} is writable by group or others; the keychain helper is not run")


def build(exe: Path, *flags: str) -> None:
    """Compile the helper to `exe` and sign it ad hoc with the hardened runtime (tests add a -D flag)."""
    tmp = exe.with_name(f".{exe.name}.{secrets.token_hex(8)}.tmp")
    try:
        for cmd in ([SWIFTC, "-O", *flags, str(SOURCE), "-o", str(tmp)],
                    [CODESIGN, "--force", "-s", "-", "-o", "runtime", str(tmp)]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=BUILD_TIMEOUT_SEC)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise KeychainError(OTHER, f"cannot build the keychain helper: {e}") from None
            if r.returncode:
                last = (r.stderr.strip().splitlines() or ["no message"])[-1]
                raise KeychainError(OTHER, f"cannot build the keychain helper ({Path(cmd[0]).name}): {last}")
        os.chmod(tmp, 0o700)
        os.replace(tmp, exe)
    finally:
        tmp.unlink(missing_ok=True)


def source_digest() -> str:
    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def _helper() -> Path:
    """The helper binary, built or rebuilt when the source changed, after the ownership checks."""
    d, exe = helper_dir(), helper_path()
    stamp = exe.with_name(exe.name + ".sha256")
    digest = source_digest()
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_owned(d)
    try:
        built = stamp.read_text(encoding="utf-8").strip() if exe.exists() else ""
    except OSError:
        built = ""
    if built != digest:
        build(exe)
        stamp.write_text(digest + "\n", encoding="utf-8")
    _check_owned(exe)
    return exe


def _error(rc: int | None, stderr: bytes) -> KeychainError:
    last = (stderr.decode("utf-8", "replace").strip().splitlines() or ["no message"])[-1]
    return KeychainError(rc if rc in (REFUSED, AUTH_FAILED, NOT_FOUND) else OTHER, last)


def _run(args: list[str], stdin: bytes = b"") -> None:
    try:
        r = subprocess.run([str(_helper()), *args], input=stdin, capture_output=True, timeout=TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        raise KeychainError(OTHER, f"no answer from the keychain within {TIMEOUT_SEC} s") from None
    except OSError as e:
        raise KeychainError(OTHER, f"cannot run the keychain helper: {e}") from None
    if r.returncode:
        raise _error(r.returncode, r.stderr)


def store(name: str, key: bytes) -> None:
    """Keep the 32-byte key in the keychain under `name`, replacing an item already there."""
    _run(["store", SERVICE, name], key)


def delete(name: str) -> bool:
    """True when an item was removed, False when there was none."""
    try:
        _run(["delete", SERVICE, name])
    except KeychainError as e:
        if e.code == NOT_FOUND:
            return False
        raise
    return True


class Session:
    """One `mac` run of the helper. Opening it shows the Touch ID prompt, which the helper words from
    `sign` (the one authorization {"action", "scope", "by"} it may make, or None for a check of the
    ledger); `display` is checked and never shown. `keycheck` is then the check value of
    human.KEYCHECK. `results(messages)` answers each message (see the helper's header)."""

    def __init__(self, name: str, sign: dict | None, display: str = ""):
        exe = _helper()
        try:
            self._p = subprocess.Popen([str(exe), "mac", SERVICE, name], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        except OSError as e:
            raise KeychainError(OTHER, f"cannot run the keychain helper: {e}") from None
        opening: dict = {"sign": [sign] if sign else []}
        if display:
            opening["display"] = display
        keycheck = self._ask(opening, "keycheck")
        if not isinstance(keycheck, str):
            self._broken()
        self.keycheck = keycheck

    def _ask(self, request: dict, field: str):
        line = memoryview(json.dumps(request).encode("utf-8") + b"\n")
        try:
            while line:                      # unbuffered: a write to a pipe may take part of the line
                line = line[self._p.stdin.write(line):]
        except OSError:
            self._failed()
        if not select.select([self._p.stdout], [], [], TIMEOUT_SEC)[0]:
            self.close()
            raise KeychainError(OTHER, f"no answer from the keychain within {TIMEOUT_SEC} s")
        line = self._p.stdout.readline()
        if not line:
            self._failed()
        try:
            return json.loads(line)[field]
        except (ValueError, KeyError, TypeError):
            self._broken()

    def results(self, messages: list[dict]) -> list[str]:
        out = self._ask({"messages": messages}, "results")
        if not (isinstance(out, list) and len(out) == len(messages) and all(isinstance(x, str) for x in out)):
            self._broken()
        return out

    def _broken(self) -> NoReturn:
        self.close()
        raise KeychainError(OTHER, "the keychain helper answered something else")

    def _failed(self) -> NoReturn:
        self.close()
        raise _error(self._p.returncode, self._err)

    def close(self) -> None:
        if self._p.stdin.closed:
            return
        try:
            self._p.stdin.close()
        except OSError:
            pass
        try:
            self._p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._p.kill()
            self._p.wait()
        self._err = self._p.stderr.read()
        self._p.stdout.close()
        self._p.stderr.close()
