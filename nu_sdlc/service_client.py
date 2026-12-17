"""The CLI's side of the state service (service.py): routing, the request, the session file, and the
`nu-sdlc service` commands.

A repo is service-owned when `<repo>/nu-sdlc/.ledger/service.json` exists (the service writes it) or
NU_SDLC_SERVICE names a socket. Then, for a caller that is not the state owner, a state-writing
command becomes one request to the service, a read runs here against the state folder, and every
other command is refused. This routing is a convenience: an agent that skips it (an edited copy of
the CLI) still cannot write the folder; the OS refuses it. The state owner's own CLI keeps writing
directly, and starts every program through the runner identity, so a human's `release record` never
runs the agent's Verify lines as the owner.
"""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from . import artifacts, service

SESSION_ENV = "NU_SDLC_SESSION_FILE"
# reads run in the caller's CLI: they need read access to the state folder and write nothing to it
READS = {("status",), ("history",), ("plan",), ("agents",), ("routing",), ("stale",), ("scan",), ("doctor",),
         ("export",), ("dashboard",), ("tier-gate",), ("decision", "list"), ("interview", "show"),
         ("interview", "status"), ("profile", "show"), ("profile", "detect"), ("release", "state"),
         ("codemap", "impact"), ("feedback", "list"), ("usage", "show"), ("usage", "scorecard"),
         ("usage", "suggest-models"), ("projects", "list")}
_BY_WORDS = {tuple(spec["words"]): op for op, spec in service.OPS.items()}


def marker(root: Path) -> tuple[dict, int] | None:
    """The service marker and the UID that owns it, or None."""
    p = Path(root) / artifacts.STATE_DIR / service.MARKER
    try:
        st = os.lstat(p)
        if not stat.S_ISREG(st.st_mode):
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (data, st.st_uid) if isinstance(data, dict) else None


def _words(a) -> tuple[str, ...]:
    sub = getattr(a, "sub", None) or getattr(a, "merge_lock_cmd", None)
    return (a.cmd, sub) if sub else (a.cmd,)


def route(a) -> int | None:
    """None: the command runs here as it always did. Otherwise the exit code of the service's answer."""
    if a.cmd == "service":
        return None
    found = marker(Path(a.root))
    sock = os.environ.get(service.SOCKET_ENV) or (found[0].get("socket") if found else None)
    if found and found[1] == os.geteuid() and not os.environ.get(service.SOCKET_ENV):
        install_runner(found[0].get("runner") or [])
        return None
    if not sock:
        return None
    if os.environ.get("NU_SDLC_STATE"):
        raise SystemExit("NU_SDLC_STATE is refused in a service-owned repository: the state is the service's")
    words = _words(a)
    op = _BY_WORDS.get(words) or _BY_WORDS.get(words[:1])
    if op is None or (op == "index.write" and a.check):
        if words in READS or words[:1] in READS or op == "index.write":
            return None
        raise SystemExit(f"`nu-sdlc {' '.join(words)}` is not an operation of the state service: a human-only "
                         "or setup command runs as the state owner, at a terminal (docs/platform/STATE-SERVICE-PROTOCOL.md)")
    expected = found[1] if found else os.lstat(Path(a.root) / artifacts.STATE_DIR).st_uid
    resp = request(sock, op, args_from(op, a), expected_uid=expected)
    sys.stdout.write(resp.get("stdout", ""))
    sys.stderr.write(resp.get("stderr", ""))
    if "error" in resp:
        raise SystemExit(f"state service: {resp['error']}")
    return int(resp.get("rc", 1))


def args_from(op: str, a) -> dict[str, Any]:
    """The operation's arguments from the parsed command line; a file argument is sent as its text."""
    spec, out = service.OPS[op], {}
    for name, _ in spec["pos"]:
        out[name] = getattr(a, name)
    for name in spec["opts"]:
        if (v := getattr(a, name, None)) not in (None, False, [], ""):
            out[name] = v
    for name in spec["files"]:
        if (path := getattr(a, name, None)):
            p = Path(path)
            out[name] = (p if p.is_absolute() else Path(a.root) / p).read_text(encoding="utf-8")
    if op == "artifact.new" and out.get("review_kind") == "code" and a.kind != "review":
        out.pop("review_kind")                   # the parser's default, not the caller's choice
    return out


def install_runner(prefix: list[str]) -> None:
    """For the state owner's CLI in a service-owned repo: every program it starts runs through the
    runner identity (git hooks and Verify lines are the agent's code). Without a runner, none starts."""
    if not getattr(subprocess.Popen, "_nu_sdlc_runner", False):
        subprocess.Popen = service.runner_popen(subprocess.Popen, list(prefix))
        subprocess.Popen._nu_sdlc_runner = True


# ---------- one request ----------

def _next_seq(path: str) -> dict:
    """The session file (written by `service open`), its seq raised by one under a lock."""
    import fcntl
    with open(path, "r+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        sess = json.loads(f.read())
        sess["seq"] = int(sess.get("seq", 0)) + 1
        f.seek(0)
        f.truncate()
        f.write(json.dumps(sess))
    return sess


def request(sock_path: str, op: str, args: dict, *, expected_uid: int, session: dict | None = None,
            timeout: float = 3600) -> dict:
    """Send one request and return the answer. The socket must be a socket owned by `expected_uid`
    (the state owner), and the peer on it must be that UID: a socket placed by someone else is refused."""
    if session is None and op not in ("session.open", "service.status", "session.revoke"):
        if not (path := os.environ.get(SESSION_ENV)):
            raise SystemExit(f"no session: the launcher runs `nu-sdlc service open` and sets {SESSION_ENV}")
        session = _next_seq(path)
    if os.path.realpath(sock_path) != os.path.abspath(sock_path):   # a swapped socket folder leads elsewhere
        raise SystemExit(f"{sock_path} is reached through a symlink: refused")
    st = os.lstat(sock_path)
    if not stat.S_ISSOCK(st.st_mode) or st.st_uid != expected_uid:
        raise SystemExit(f"{sock_path} is not a socket of uid {expected_uid} (the state owner): refused")
    msg = {"protocol": service.PROTOCOL, "op": op, "request_id": str(uuid.uuid4()), "seq": 0, "args": args,
           "session": None}
    if session:
        msg.update(session=session["session"], token=session["token"], seq=session["seq"])
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(timeout)
        s.connect(sock_path)
        if service.peer_cred(s)[1] != expected_uid:
            raise SystemExit(f"the process at {sock_path} is not the state owner's (uid {expected_uid}): refused")
        s.sendall((json.dumps(msg) + "\n").encode())
        with s.makefile("rb") as f:
            line = f.readline(service.MAX_LINE * 4)
    try:
        return json.loads(line)
    except ValueError:
        raise SystemExit("state service: no answer")


# ---------- `nu-sdlc service ...` ----------

def _socket_of(a) -> tuple[str, int]:
    found = marker(Path(a.root))
    sock = getattr(a, "socket", None) or os.environ.get(service.SOCKET_ENV) or (found[0]["socket"] if found else None)
    if not sock:
        raise SystemExit("no service socket: give --socket, set NU_SDLC_SERVICE, or start the service")
    return sock, found[1] if found else os.lstat(Path(a.root) / artifacts.STATE_DIR).st_uid


CHECKOUT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 10)


def _as(user: str, *cmd: str) -> subprocess.CompletedProcess | None:
    """`cmd` run as `user` through `sudo -n` (never a password prompt), or None if it could not start."""
    try:
        return subprocess.run(["sudo", "-n", "-u", user, "--", *cmd], capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def preflight(root: Path, agent: str, python: str) -> list[tuple[bool, str]]:
    """What the cross-UID tests need, read-only: (ok, the line to print). The fix is in the line."""
    import pwd
    out: list[tuple[bool, str]] = []
    setup = "scripts/state-service-setup.sh prints the commands"
    try:
        uid = pwd.getpwnam(agent).pw_uid
    except KeyError:
        uid = None
    if uid is None:
        out.append((False, f"agent user {agent}: does not exist; create it ({setup}, step 1) or set "
                           "NU_SDLC_TEST_AGENT_USER / --agent to the one you made"))
    elif uid in (0, os.getuid()):
        out.append((False, f"agent user {agent}: uid {uid} is root or you; pick a separate, unprivileged user"))
        uid = None
    else:
        out.append((True, f"agent user {agent} exists (uid {uid})"))
    me = pwd.getpwuid(os.getuid()).pw_name
    sudo_ok = False
    if uid is None:
        out.append((False, f"sudo -n -u {agent}: not checked (no usable agent user)"))
    else:
        r = _as(agent, "/usr/bin/id", "-u")
        sudo_ok = r is not None and r.returncode == 0 and r.stdout.strip() == str(uid)
        out.append((True, f"sudo -n -u {agent} /usr/bin/id -u works without a password") if sudo_ok else
                   (False, f"sudo -n -u {agent} /usr/bin/id -u fails ({(r.stderr.strip() if r else 'sudo not found')[:120]}); "
                           f"add with `sudo visudo -f /etc/sudoers.d/nu-sdlc` the line: {me} ALL=({agent}) NOPASSWD: ALL"))
    code = "import sys; print('%d.%d' % sys.version_info[:2])"
    r = _as(agent, python, "-I", "-c", code) if sudo_ok else None
    if r is None:
        try:
            mine = subprocess.run([python, "-I", "-c", code], capture_output=True, text=True, timeout=60,
                                  stdin=subprocess.DEVNULL).stdout.strip() or "unknown"
        except (OSError, subprocess.SubprocessError):
            mine = "not runnable"
        out.append((False, f"agent python {python}: {mine} as you, not checked as {agent} (sudo above); it must be "
                           f"python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ the agent can execute (NU_SDLC_TEST_AGENT_PYTHON)"))
    else:
        try:
            ver = tuple(int(x) for x in r.stdout.strip().split("."))
        except ValueError:
            ver = ()
        out.append((True, f"agent python {python} is {r.stdout.strip()} as {agent}") if r.returncode == 0 and ver >= MIN_PYTHON
                   else (False, f"agent python {python} does not run as {agent} or is older than 3.10 "
                                f"({(r.stdout + r.stderr).strip()[:120]}); set NU_SDLC_TEST_AGENT_PYTHON to one it can run"))
    probe = str(CHECKOUT / "nu_sdlc" / "service.py")
    r = _as(agent, "/bin/sh", "-c", 'test -r "$1"', "sh", probe) if sudo_ok else None
    out.append((False, f"checkout {CHECKOUT}: not checked as {agent} (sudo above)") if r is None else
               (True, f"checkout {CHECKOUT} is readable by {agent}") if r.returncode == 0 else
               (False, f"checkout {CHECKOUT} is not readable by {agent}: give it o+x on every folder above and "
                       "o+r on the files (or an ACL), or clone it where the agent can read"))
    state = Path(root).resolve() / artifacts.STATE_DIR
    if not state.is_dir():
        out.append((True, f"no state folder at {state}: the cross-UID tests build their own under /tmp"))
    else:
        st = os.lstat(state)
        problems = service._tree_problems(state, st.st_uid)
        line = f"state folder {state}: uid {st.st_uid}, mode {oct(st.st_mode & 0o7777)}"
        if stat.S_ISLNK(st.st_mode) or st.st_mode & 0o022 or problems:
            out.append((False, f"{line}; make it and everything in it the owner's, writable by no one else "
                               f"(setup step 3){': ' + problems[0] if problems else ''}"))
        else:
            out.append((True, f"{line}; everything in it is uid {st.st_uid}'s and writable by no one else"))
    return out


def cli(a) -> int:
    config = getattr(a, "config", None) or os.environ.get(service.CONFIG_ENV)
    if a.sub == "run":
        return service.serve(config or _no_config())
    if a.sub == "check" and a.preflight:
        lines = preflight(Path(a.root), a.agent or os.environ.get("NU_SDLC_TEST_AGENT_USER") or "nu-agent",
                          a.python or os.environ.get("NU_SDLC_TEST_AGENT_PYTHON") or sys.executable)
        for ok, line in lines:
            print(f"  [{'ok' if ok else 'FIX'}] {line}")
        fix = sum(not ok for ok, _ in lines)
        print(f"preflight: {'ready for the cross-UID tests' if not fix else f'{fix} to fix'} (read-only; nothing was changed)")
        return 1 if fix else 0
    if a.sub == "check":
        cfg = service.load_config(config or _no_config())
        problems = service.path_problems(cfg) + service.identity_problems(cfg)
        for p in problems:
            print(f"  [FAIL] {p}")
        print(f"service check: {'PASS' if not problems else 'FAIL'} ({len(problems)} problem(s)); paths, modes, "
              "ACLs and identities; sudoers and the install location are checked by hand")
        return 1 if problems else 0
    sock, owner = _socket_of(a)
    if a.sub == "open":
        resp = request(sock, "session.open", {"runtime": a.runtime, "story": a.story or "", "stage": a.stage or ""},
                       expected_uid=owner)
        if not resp.get("ok"):
            raise SystemExit(f"state service: {resp.get('error')}")
        fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps({"session": resp["session"], "token": resp["token"], "seq": 0}))
        print(json.dumps({"session": resp["session"], "expires": resp["expires"], "file": a.out}))
        return 0
    op, args = ("session.revoke", {"session": a.session}) if a.sub == "revoke" else ("service.status", {})
    resp = request(sock, op, args, expected_uid=owner)
    print(json.dumps({k: v for k, v in resp.items() if k != "protocol"}, indent=2, sort_keys=True))
    return 0 if resp.get("ok") else 1


def _no_config() -> str:
    raise SystemExit(f"give --config <path> or set {service.CONFIG_ENV}")


def add_parser(sp) -> None:
    p = sp.add_parser("service", help="the state service: run / check / status / open / revoke "
                                      "(docs/platform/STATE-SERVICE-PROTOCOL.md)")
    q = p.add_subparsers(dest="sub", required=True)
    for name, what in (("run", "run the service in the foreground as the state owner"),
                       ("check", "the ownership, modes, ACLs and identities the deployment needs (exit 1 on a problem)")):
        x = q.add_parser(name, help=what)
        x.add_argument("--config", help=f"the service config (default: ${service.CONFIG_ENV})")
    x.add_argument("--preflight", action="store_true",
                   help="read-only: what the cross-UID tests need (agent user, sudo -n, its python, the checkout, "
                        "the state folder); no config needed")
    x.add_argument("--agent", help="the agent user (default: $NU_SDLC_TEST_AGENT_USER or nu-agent)")
    x.add_argument("--python", help="the agent's python (default: $NU_SDLC_TEST_AGENT_PYTHON or this python)")
    x = q.add_parser("status", help="live sessions, interrupted requests, the ledger chain")
    x.add_argument("--socket")
    x = q.add_parser("open", help="open an agent session; writes its id and token to --out (mode 0600)")
    x.add_argument("--runtime", required=True); x.add_argument("--story"); x.add_argument("--stage")
    x.add_argument("--out", required=True); x.add_argument("--socket")
    x = q.add_parser("revoke", help="[owner] revoke a session"); x.add_argument("session"); x.add_argument("--socket")
    p.set_defaults(f=cli)

