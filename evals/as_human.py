#!/usr/bin/env python3
"""Act as the enrolled human in a script: run a command under a pseudo-terminal and type the
passphrase at each passphrase prompt.

    python3 evals/as_human.py [--enroll NAME] [--root DIR] [-- COMMAND...]

The passphrase comes from the environment variable NU_SDLC_EVAL_PASSPHRASE. `--enroll NAME` first
runs `nu-sdlc human enroll --name NAME` in DIR (default: the current folder). The eval runner's
setup commands (`{human}`) and scripts/validate.sh use it.

It gives nobody authority: it only types a passphrase that whoever runs it already has. The eval
runner hands the passphrase to setup commands only, never to the Claude Code run. The command runs
without CLAUDECODE, because whoever holds the passphrase is the human.
"""

from __future__ import annotations

import argparse
import os
import re
import select
import sys
import time

ENV = "NU_SDLC_EVAL_PASSPHRASE"
PROMPT = re.compile(rb"passphrase[^\n]*: $")
TIMEOUT_SEC = 300


def run(argv: list[str], passphrase: str, *, timeout: float = TIMEOUT_SEC) -> int:
    """Run `argv` with a new pseudo-terminal as its terminal; answer each passphrase prompt; copy
    what it prints to stdout. Returns its exit code."""
    import pty
    pid, fd = pty.fork()
    if pid == 0:                                   # the child: the pseudo-terminal is its /dev/tty
        os.environ.pop(ENV, None)
        os.environ.pop("CLAUDECODE", None)
        try:
            os.execvp(argv[0], argv)
        finally:
            os._exit(127)
    tail, deadline = b"", time.monotonic() + timeout
    while True:
        if not select.select([fd], [], [], 1.0)[0]:
            if time.monotonic() > deadline:
                os.kill(pid, 9)
                break
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:                            # EIO on Linux once the child closed the terminal
            break
        if not chunk:
            break
        sys.stdout.buffer.write(chunk.replace(b"\r\n", b"\n"))
        sys.stdout.buffer.flush()
        tail = (tail + chunk)[-256:]
        if PROMPT.search(tail):
            os.write(fd, passphrase.encode("utf-8") + b"\n")
            tail = b""
    os.close(fd)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args[args.index("--") + 1:] if "--" in args else []
    ap = argparse.ArgumentParser(prog="as_human.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--enroll", metavar="NAME", help="enroll NAME in --root first")
    ap.add_argument("--root", default=".", help="the product repo for --enroll (default: .)")
    a = ap.parse_args(args[:args.index("--")] if "--" in args else args)
    passphrase = os.environ.get(ENV, "")
    if not passphrase:
        raise SystemExit(f"{ENV} is not set; this helper only types a passphrase its caller already has")
    if a.enroll:
        rc = run([sys.executable, "-m", "nu_sdlc", "--root", a.root, "human", "enroll", "--name", a.enroll], passphrase)
        if rc != 0 or not command:
            return rc
    if not command:
        ap.error("give a command after --, or --enroll NAME")
    return run(command, passphrase)


if __name__ == "__main__":
    sys.exit(main())
