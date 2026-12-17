"""nu-sdlc state service, protocol v1 (docs/platform/STATE-SERVICE-PROTOCOL.md).

One process, running as the state owner, is the only writer of a product repo's `nu-sdlc/` state
folder. Agents run as another OS user, cannot write the folder, and ask this service over a Unix
socket. The service names each caller by the peer UID the kernel reports (SO_PEERCRED on Linux,
LOCAL_PEERCRED on macOS) and maps it to a role (`agent` or `owner`) from a config file the owner holds.

What it guarantees, given that the OS keeps the agent user out of the state folder:
- only the operations in OPS change state, each through the CLI's own code and checks, with every
  argument checked here first; there is no append, no file write and no command of the caller's choosing;
- no human-only verb is an operation: those stay with the owner at a terminal with the passphrase;
- a request id is accepted once, ever (kept in sqlite across restarts; pruned only with a session long
  expired, whose replay is then refused as an unknown session), and a session's `seq` only rises;
- requests run one at a time, so the ledger stays one chain;
- no program runs as the state owner: every child process (Verify lines, the floor, git with its
  agent-writable hooks and config) runs through the configured runner identity.

What it does not guarantee:
- a session token tells sessions of one UID apart for accounting and scoping; any process of that UID
  can read the token, so it does not authenticate one process against a hostile sibling;
- nothing protects against root or the state owner's own account;
- an interrupted request is never replayed and is reported by `service status`, with the state files
  that differ from the snapshot taken before it ran; those files are not rolled back (the gate fails,
  naming them, until a human has checked them);
- ACLs are read (`ls -lde` on macOS, the POSIX ACL xattrs on Linux) where the platform shows them;
  a path whose ACL cannot be read is a problem, never assumed safe;
- a recorded result is what the service observed, not proof the work is right: the agent wrote the
  tests and controls the checkout while they run.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import socket
import socketserver
import sqlite3
import stat
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import artifacts, interview, memory, reviews
from .acl import acl_problems
from .inflight import (INFLIGHT, INTERRUPTED, MARKER, changed_files, interrupted,  # noqa: F401  (re-exported)
                       interrupted_problems, ledger_head, state_files, write_json)

PROTOCOL = 1
MAX_LINE = 1024 * 1024
MAX_TEXT = 16_000
MAX_FILE = 256 * 1024
MAX_OUTPUT = 1024 * 1024
LOCK = Path(".ledger") / "service.lock"         # one service per state folder
PRUNE_GRACE_SEC = 86400                         # a session and its request ids go this long after it expired
SOCKET_ENV = "NU_SDLC_SERVICE"
CONFIG_ENV = "NU_SDLC_SERVICE_CONFIG"
ROLES = ("agent", "owner")
log = logging.getLogger("nu_sdlc.service")


class Refused(Exception):
    """A request the service will not run; the message goes back to the caller. `code` names the kind
    of refusal in the ledger's evidence (EVIDENCE_REASONS), never the caller's text."""

    def __init__(self, message: str, code: str = "args"):
        super().__init__(message)
        self.code = code


# ---------- evidence (S5): each decision of the boundary, in the ledger, under the reserved name ----------
# `service ran op=<op> role=<role> uid=<uid> rc=<rc> deployment=ok`: a state-changing operation the
# service accepted, after its per-request check that the deployment (state and socket folders) is still
# the one it started with. `service refused op=<op|other|-> role=<role|none> uid=<uid> reason=<code>`: a
# request it refused. `reason=deployment` is the one failure: the OS separation the boundary rests on
# changed under a running service. Any other refusal is the boundary working. Only fixed words and
# numbers: never an argument, a token or a session id. `nu-sdlc log` refuses both prefixes.
EVIDENCE_STAGE = "service"
EVIDENCE_AGENT = "nu-sdlc"
RAN_NOTE = "service ran"
REFUSED_NOTE = "service refused"
EVIDENCE_REASONS = ("request", "no-role", "unknown-op", "role-op", "session", "scope", "replay", "args", "deployment")
FAILURE_REASON = "deployment"
REFUSAL_EVENTS_PER_MIN = 30        # any UID that reaches the socket can be refused: the ledger takes at most this many
REFUSAL_DEDUPE_SEC = 60            # ... and the same refusal once a minute; a deployment failure is never capped
PENDING_MAX = 20


# ---------- argument validators: each returns the value or raises Refused ----------

def _match(pattern: str, what: str) -> Callable[[Any], str]:
    rx = re.compile(pattern)

    def check(v: Any) -> str:
        if not isinstance(v, str) or not rx.fullmatch(v):
            raise Refused(f"{what}: {str(v)[:80]!r} is not valid")
        return v
    return check


_BREAKS = "\x85  "      # str.splitlines() breaks a line here too: a "one-line" value must not hold one


def _text(limit: int, multiline: bool = False) -> Callable[[Any], str]:
    bad = re.compile(f"[\\x00-\\x08\\x0b-\\x1f\\x7f{_BREAKS}]" if multiline else f"[\\x00-\\x1f\\x7f{_BREAKS}]")

    def check(v: Any) -> str:
        if not isinstance(v, str) or len(v) > limit or bad.search(v):
            raise Refused(f"text of at most {limit} characters{'' if multiline else ' on one line'} expected")
        return v
    return check


def _choice(*options: str) -> Callable[[Any], str]:
    def check(v: Any) -> str:
        if v not in options:
            raise Refused(f"{str(v)[:40]!r} is not one of {', '.join(options)}")
        return v
    return check


def _int(lo: int, hi: int) -> Callable[[Any], int]:
    def check(v: Any) -> int:
        if type(v) is not int or not lo <= v <= hi:
            raise Refused(f"an integer from {lo} to {hi} expected")
        return v
    return check


ID = _match(r"(?:EP|US|RV|DC)-[0-9A-Z]{12}", "id")
EPIC = _match(r"EP-[0-9A-Z]{12}", "epic id")
STORY = _match(r"US-[0-9A-Z]{12}", "story id")
ANY_ID = _match(r"(?:(?:EP|US|RV|DC)-[0-9A-Z]{12})?", "id")
ANSWER = _match(r"EP-[0-9A-Z]{12}#Q[0-9]{1,4}", "answer id")
NAME = _match(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}", "name")
STAGE = _match(r"[0-9a-z][0-9a-z-]{0,39}", "stage")
TAG = _match(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", "tag")
LINE = _text(2000)
BODY = _text(MAX_TEXT, multiline=True)
VERIFY = _match(f"manual|shell [^\\x00-\\x1f\\x7f{_BREAKS}]{{1,2000}}", "Verify line")
FIELD = _match(f"[A-Za-z][A-Za-z0-9-]{{0,40}}=[^\\x00-\\x1f\\x7f{_BREAKS}]{{0,500}}", "field")
YESNO = _choice("yes", "no")
FLAG = "flag"                                  # an option that is present or not (store_true)
NO_ABANDON = _choice(*(s for s in artifacts.STATUSES if s != "Abandoned"))   # Abandoned is a human's


def _op(words: str, pos: tuple = (), opts: dict | None = None, files: dict | None = None) -> dict:
    """`pos`: (name, check) in the CLI's order; `opts`: name -> (flag, check, repeated);
    `files`: name -> flag, a file whose content the client sends (the service never opens a path
    an agent names: the repo is the agent's, and a symlink there could reach the owner's files)."""
    return {"words": words.split(), "pos": pos, "opts": opts or {}, "files": files or {}}


def _o(flag: str, check: Any, repeated: bool = False) -> tuple:
    return (flag, check, repeated)


# The allowlist: the state-writing verbs AGENTS.md, agents/ and skills/ give agents, plus the gate.
# Reads (status, history, plan, ...) run in the agent's own CLI against the state folder it may read.
# Not here, on purpose: every human-only verb (human.HUMAN_ONLY, `interview confirm`, Abandoned), `init`,
# `adopt`, `codemap build`, `install`, `hooks`, `projects`, `feedback`, `usage record-run` (it reads a
# path), `profile set|accept`. A new operation needs a protocol version bump.
OPS: dict[str, dict] = {
    "stage.log": _op("log", (("stage", STAGE), ("agent", NAME), ("artifact_id", ANY_ID),
                             ("outcome", _choice(*memory.OUTCOMES))),
                     {"note": _o("--note", LINE), "claimant": _o("--claimant", NAME)}),
    "artifact.new": _op("new", (("kind", _choice("epic", "story", "review")), ("title", LINE)),
                        {"epic": _o("--epic", EPIC), "tier": _o("--tier", _choice(*artifacts.TIERS)),
                         "ac": _o("--ac", LINE, True), "verify": _o("--verify", VERIFY, True),
                         "story": _o("--story", STORY), "author": _o("--author", NAME),
                         "reviewer": _o("--reviewer", NAME), "verdict": _o("--verdict", NAME),
                         "field": _o("--field", FIELD, True), "body": _o("--body", BODY),
                         "review_kind": _o("--kind", _choice(*reviews.KINDS))},
                        {"findings_file": "--findings-file"}),
    "story.transition": _op("transition", (("id", STORY), ("status", NO_ABANDON))),
    "story.tier": _op("tier", (("id", STORY), ("tier", _choice(*artifacts.TIERS))),
                      {"stage": _o("--stage", STAGE), "by": _o("--by", NAME)}),
    "story.depends": _op("depends", (("id", STORY),), {"on": _o("--on", _match(r"(US-[0-9A-Z]{12}(, ?)?){0,50}", "story ids"))}),
    "story.field": _op("field", (("id", STORY), ("key", _choice("Blast-Radius", "Traces")), ("value", LINE))),
    "branch.start": _op("branch start", (("id", STORY),)),
    "verify.run": _op("verify run", (("id", STORY),)),
    "verify.floor": _op("verify floor", (("id", STORY),), {"clean": _o("--clean", FLAG)}),
    "verify.base": _op("verify base"),
    "review.request": _op("review request", (("id", ID),),
                          {"kind": _o("--kind", _choice(*reviews.KINDS)), "by": _o("--by", NAME)}),
    "decision.defer": _op("decision defer", (("story", ID), ("question", LINE)),
                          {"option": _o("--option", LINE, True), "by": _o("--by", NAME)}),
    "decision.decide": _op("decision decide", (("id", ID), ("answer", LINE)),
                           {"basis": _o("--basis", LINE), "reason": _o("--reason", LINE), "by": _o("--by", NAME)}),
    "interview.record": _op("interview record", (("epic", EPIC),),
                            {"area": _o("--area", _choice(*interview.AREAS)), "q": _o("--q", BODY),
                             "a": _o("--a", BODY), "replaces": _o("--replaces", ANSWER)}),
    "interview.cover": _op("interview cover", (("epic", EPIC),),
                           {"area": _o("--area", _choice(*interview.AREAS)), "by": _o("--by", NAME)}),
    "interview.depth": _op("interview depth", (("epic", EPIC), ("depth", _choice(*interview.DEPTHS)))),
    "interview.close": _op("interview close", (("epic", EPIC),)),
    "fit.record": _op("fit", (("epic", EPIC),),
                      {**{k.replace("-", "_"): _o(f"--{k}", YESNO) for k in interview.FIT_LINES},
                       "by": _o("--by", NAME), "note": _o("--note", LINE)}),
    "route.failure": _op("route", (("stage", STAGE), ("story", STORY)),
                         {"note": _o("--note", LINE), "category": _o("--category", NAME), "key": _o("--key", NAME)}),
    "claim.next": _op("next", (), {"parallel": _o("--parallel", _int(1, 20)), "claimant": _o("--claimant", NAME)}),
    "claim.release": _op("release-claim", (("story", STORY),), {"claimant": _o("--claimant", NAME)}),
    "merge_lock.acquire": _op("merge-lock acquire", (), {"by": _o("--by", NAME)}),
    "merge_lock.release": _op("merge-lock release", (), {"by": _o("--by", NAME)}),
    "graph.validate": _op("graph", (), {"epic": _o("--epic", EPIC), "record": _o("--record", FLAG)},
                          {"file": None, "previous": "--previous"}),
    "usage.record": _op("usage record", (("story", ANY_ID), ("agent", NAME)),
                        {"model": _o("--model", NAME), "provider": _o("--provider", NAME),
                         **{k: _o(f"--{k.replace('_', '-')}", _match(r"[0-9]{1,12}(\.[0-9]{1,6})?", k))
                            for k in ("tokens_in", "tokens_out", "tokens_cached", "usd", "duration_sec")},
                         "source": _o("--source", _choice("agent", "estimate"))}),
    "pr.preview": _op("pr preview", (("id", STORY),)),
    "pr.sync": _op("pr sync", (("id", STORY),)),
    "release.smoke": _op("release smoke", (), {"tag": _o("--tag", TAG), "env": _o("--env", NAME)}),
    "release.sbom": _op("release sbom", (), {"tag": _o("--tag", TAG)}),
    "index.write": _op("index"),
    "gate": _op("gate", (), {"release": _o("--release", FLAG), "story": _o("--story", STORY),
                             "check": _o("--check", FLAG)}),
}
REQUIRED = {"claim.release": ("claimant",)}    # without --claimant the CLI frees anyone's claim: a human's act
SERVICE_OPS = {"session.open": ("agent",), "session.close": ("agent",), "service.status": ("agent", "owner"),
               "session.revoke": ("owner",)}
_STORY_ARGS = ("id", "story", "artifact_id")


def argv_for(op: str, args: Any, files: dict[str, str] | None = None) -> list[str]:
    """The CLI words for one operation, every argument checked. `files` maps a file argument to the
    path the service wrote its content to. Options are passed as `--flag=value`, and a positional value
    cannot start with `-`, so no value is ever read as an option."""
    spec = OPS[op]
    if not isinstance(args, dict):
        raise Refused("args must be an object")
    known = {n for n, _ in spec["pos"]} | set(spec["opts"]) | set(spec["files"])
    if (extra := sorted(set(args) - known)):
        raise Refused(f"{op}: unknown argument(s) {', '.join(extra)[:200]}")
    for name in REQUIRED.get(op, ()):
        if not args.get(name):
            raise Refused(f"{op}: {name} is required")
    argv = list(spec["words"])
    for name, flag in spec["files"].items():
        if name in args:
            if not files or name not in files:
                raise Refused(f"{op}: {name} must be sent as file content")
            argv += [files[name]] if flag is None else [f"{flag}={files[name]}"]
        elif flag is None:
            raise Refused(f"{op}: {name} is required")
    for name, check in spec["pos"]:
        value = check(args.get(name, ""))
        if str(value).startswith("-"):
            raise Refused(f"{op}: {name} may not start with '-'")
        argv.append(str(value))
    for name, (flag, check, repeated) in spec["opts"].items():
        if name not in args or args[name] is None:
            continue
        if check == FLAG:
            if args[name] is not True and args[name] is not False:
                raise Refused(f"{op}: {name} is true or false")
            argv += [flag] if args[name] else []
            continue
        values = args[name] if repeated else [args[name]]
        if repeated and (not isinstance(values, list) or len(values) > 50):
            raise Refused(f"{op}: {name} is a list of at most 50 values")
        argv += [f"{flag}={check(v)}" for v in values]
    return argv


def file_content(op: str, args: dict) -> dict[str, str]:
    """The file arguments' content, checked for size and text."""
    out = {}
    for name in OPS[op]["files"]:
        if name in args:
            v = args[name]
            if not isinstance(v, str) or len(v.encode("utf-8", "surrogatepass")) > MAX_FILE or "\x00" in v:
                raise Refused(f"{op}: {name} is text of at most {MAX_FILE} bytes")
            out[name] = v
    return out


# ---------- peer credentials ----------

def peer_cred(sock: socket.socket) -> tuple[int, int]:
    """(pid, uid) of the other end, from the kernel. Linux SO_PEERCRED; macOS LOCAL_PEERCRED and
    LOCAL_PEERPID at level 0 (SOL_LOCAL, absent from Python's socket module there). Elsewhere: refused."""
    if sys.platform.startswith("linux"):
        pid, uid, _gid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return pid, uid
    if sys.platform == "darwin":
        level = getattr(socket, "SOL_LOCAL", 0)
        raw = sock.getsockopt(level, getattr(socket, "LOCAL_PEERCRED", 1), 76)   # struct xucred
        version, uid = struct.unpack_from("=II", raw)
        if version != 0:
            raise OSError(f"unknown xucred version {version}")
        pid = struct.unpack("i", sock.getsockopt(level, getattr(socket, "LOCAL_PEERPID", 2), 4))[0]
        return pid, uid
    raise OSError(f"no peer credentials on {sys.platform}: the state service runs on Linux and macOS only")


# ---------- deployment checks ----------

def load_config(path: str | os.PathLike) -> dict:
    """The owner's service config. It must be a regular file the service's user owns and no one else
    can write: it holds the UID-to-role map."""
    p = Path(path)
    try:
        st = os.lstat(p)
    except OSError as e:
        raise SystemExit(f"service config {p}: {e}")
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o022:
        raise SystemExit(f"service config {p} must be a regular file owned by uid {os.geteuid()} and writable "
                         "by no one else")
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
        out = {"repo": str(cfg["repo"]), "socket": str(cfg["socket"]), "service_dir": str(cfg["service_dir"]),
               "roles": {int(k): v for k, v in dict(cfg["roles"]).items()},
               "runner": [str(x) for x in cfg["runner"]], "session_ttl_sec": int(cfg.get("session_ttl_sec", 28800))}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit(f"service config {p}: {e!r}; needs repo, socket, service_dir, roles, runner")
    if any(r not in ROLES for r in out["roles"].values()):
        raise SystemExit(f"service config {p}: a role is one of {', '.join(ROLES)}")
    if not 60 <= out["session_ttl_sec"] <= 7 * 86400:
        raise SystemExit(f"service config {p}: session_ttl_sec is 60 to {7 * 86400}")
    return out


def _ancestry_problems(path: Path, uid: int) -> list[str]:
    """Can anyone but `uid` and root replace `path` or a folder above it? Each component must be no
    symlink and owned by `uid` or root, and each parent must be writable by no one else unless sticky
    (then only an entry's owner may rename it). Mode bits here; ACLs in `acl_problems`."""
    out = []
    if os.path.realpath(path) != os.path.abspath(path):
        return [f"{path} is reached through a symlink; configure its real path {os.path.realpath(path)}"]
    for c in [path, *path.parents][:-1]:
        try:
            st, pst = os.lstat(c), os.lstat(c.parent)
        except OSError as e:
            return [f"{c}: {e}"]
        if stat.S_ISLNK(st.st_mode):
            out.append(f"{c} is a symlink")
        if st.st_uid not in (0, uid):
            out.append(f"{c} is owned by uid {st.st_uid}, not by the state owner ({uid}) or root")
        if pst.st_mode & 0o022 and not pst.st_mode & stat.S_ISVTX:
            out.append(f"{c.parent} is writable by group or others and not sticky: {c.name} can be swapped")
    return out


def _tree_problems(root: Path, uid: int) -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for n in [*dirnames, *filenames]:
            st = os.lstat(Path(dirpath) / n)
            if stat.S_ISLNK(st.st_mode):
                out.append(f"{Path(dirpath) / n} is a symlink")
            elif st.st_uid != uid or st.st_mode & 0o022:
                out.append(f"{Path(dirpath) / n}: owned by uid {st.st_uid} with mode {oct(st.st_mode & 0o7777)}; "
                           f"must be uid {uid}'s and writable by no one else")
    return out


def _deployment_paths(cfg: dict) -> list[Path]:
    """The paths whose ACLs matter: the state folder, everything in it, the service and socket folders,
    and every folder above them (up to, not including, /)."""
    state = Path(cfg["repo"]) / artifacts.STATE_DIR
    out = {c for d in (state, Path(cfg["service_dir"]), Path(cfg["socket"]).parent) if d.exists()
           for c in [d, *d.parents][:-1]}
    for dirpath, dirnames, filenames in os.walk(state):
        out.update(Path(dirpath) / n for n in [*dirnames, *filenames])
    return sorted(p for p in out if not p.is_symlink())


def path_problems(cfg: dict) -> list[str]:
    """Ownership and modes the deployment needs. Every problem stops `service run`."""
    uid, out = os.geteuid(), []
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        out.append(f"{sys.platform}: no peer credentials; the state service runs on Linux and macOS only")
    if os.environ.get("NU_SDLC_STATE"):
        out.append("NU_SDLC_STATE is set in the service's environment; the service uses <repo>/nu-sdlc only")
    state = Path(cfg["repo"]) / artifacts.STATE_DIR
    if not (state / "config.json").is_file():
        return out + [f"{state}: no initialised state folder (`nu-sdlc init`)"]
    out += _ancestry_problems(state, uid) + _tree_problems(state, uid)
    if os.lstat(state).st_mode & 0o022:
        out.append(f"{state} is writable by group or others")
    for key, mask in (("service_dir", 0o077), ("socket_dir", 0o022)):
        d = Path(cfg["service_dir"]) if key == "service_dir" else Path(cfg["socket"]).parent
        if not d.is_dir():
            out.append(f"{key} {d} does not exist")
            continue
        out += _ancestry_problems(d, uid)
        if os.lstat(d).st_uid != uid or os.lstat(d).st_mode & mask:
            out.append(f"{key} {d} must be owned by uid {uid} with no {'access' if mask == 0o077 else 'write'} "
                       "for group or others")
    out += acl_problems(_deployment_paths(cfg), uid)
    if len(os.fsencode(cfg["socket"])) > 100:
        out.append(f"socket path {cfg['socket']} is longer than 100 bytes")
    return out


def identity_problems(cfg: dict) -> list[str]:
    """The checks only a real second OS user can pass: the state owner is not an agent, and the runner
    runs as a UID mapped to `agent`. Same-UID tests replace this function and say so."""
    uid, out = os.geteuid(), []
    if uid == 0:
        out.append("the service runs as root; run it as the state owner")
    if cfg["roles"].get(uid) == "agent":
        out.append(f"the state owner (uid {uid}) is mapped to role agent: there is no boundary")
    runner = cfg.get("runner") or []
    if runner[:1] == ["sudo"] and not ({"-H", "--set-home"} & set(runner[: runner.index("--")] if "--" in runner else runner)):
        out.append("the runner is sudo without -H: the agent's programs would keep the owner's HOME and read the "
                   "owner's git config and dotfiles; use ['sudo', '-n', '-H', '-u', '<agent>', '--']")
    if not cfg["runner"]:
        return out + ["no runner: the service runs no program as the state owner, and git alone runs hooks the agent writes"]
    try:
        done = subprocess.run([*cfg["runner"], "/usr/bin/id", "-u"], capture_output=True, text=True, timeout=30,
                              stdin=subprocess.DEVNULL)
        ruid = int(done.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return out + [f"runner {cfg['runner']} cannot run `id -u` ({e!r}); a sudoers rule may be missing"]
    if ruid == uid or cfg["roles"].get(ruid) != "agent":
        out.append(f"the runner runs as uid {ruid}; it must be a uid mapped to role agent, never the owner")
    return out


# ---------- running a CLI command inside the service ----------

def runner_popen(real: type, prefix: list[str]) -> type:
    """A Popen that starts every program through `prefix` (e.g. `sudo -n -u nu-agent --`)."""
    class RunnerPopen(real):  # type: ignore[misc, valid-type]
        def __init__(self, args, *a, **kw):
            if not prefix:
                raise OSError("no runner identity: the state service starts no program as the state owner")
            if kw.get("executable") is not None or a:
                raise OSError("the state service passes no executable or positional Popen arguments")
            args = ["/bin/sh", "-c", args] if kw.pop("shell", False) else ([args] if isinstance(args, (str, bytes)) else list(args))
            super().__init__([*prefix, *args], **kw)
    return RunnerPopen


@contextlib.contextmanager
def sealed(prefix: list[str]):
    """While one operation runs: programs start through the runner, and no passphrase is ever asked
    (the service has no human; a prompt on the owner's terminal would be an agent's lure)."""
    from . import human
    real = (subprocess.Popen, human._open_tty, human._interactive)

    def no_tty():
        raise OSError("the state service never asks for a passphrase")
    subprocess.Popen, human._open_tty, human._interactive = runner_popen(real[0], prefix), no_tty, lambda: False
    try:
        yield
    finally:
        subprocess.Popen, human._open_tty, human._interactive = real


def run_cli(repo: Path, argv: list[str], runner: list[str]) -> tuple[int, str, str]:
    from . import cli
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            ns = cli.build().parse_args(["--root", str(repo), *argv])
            with sealed(runner):
                rc = ns.f(ns)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
            if isinstance(e.code, str):
                err.write(e.code + "\n")
        except Exception as e:       # an operation's bug is the caller's failure, never the service's end
            log.exception("operation failed")
            err.write(f"internal error: {type(e).__name__}\n")
            rc = 70
    return int(rc or 0), out.getvalue()[:MAX_OUTPUT], err.getvalue()[:MAX_OUTPUT]


# ---------- the service ----------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, token_sha TEXT NOT NULL, uid INTEGER NOT NULL,
  pid INTEGER NOT NULL, runtime TEXT, story TEXT, stage TEXT, opened REAL NOT NULL, expires REAL NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0, last_seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests (request_id TEXT PRIMARY KEY, session TEXT, seq INTEGER, op TEXT NOT NULL,
  args TEXT NOT NULL, uid INTEGER NOT NULL, pid INTEGER NOT NULL, ts REAL NOT NULL, state TEXT NOT NULL,
  rc INTEGER, ledger_before INTEGER, ledger_after INTEGER);
CREATE INDEX IF NOT EXISTS requests_session ON requests(session);
"""


def _exclusive(path: Path) -> int:
    """An open, flock-held lock file (mode 0600: an agent that can read the folder cannot open it to hold it)."""
    import fcntl
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise SystemExit(f"another state service holds {path}: refusing to start a second writer")
    return fd


class Service:
    """The validation and the single writer. `handle` is all a connection reaches."""

    def __init__(self, cfg: dict):
        if (problems := path_problems(cfg) + identity_problems(cfg)):
            raise SystemExit("the state service will not start:\n  " + "\n  ".join(problems))
        self.cfg, self.repo, self.roles = cfg, Path(cfg["repo"]), cfg["roles"]
        self.state = self.repo / artifacts.STATE_DIR
        self.lock = threading.Lock()
        self._evidence_lock = threading.Lock()
        self._refusals_seen: dict[str, float] = {}
        self._refusal_times: list[float] = []
        self._pending: list[str] = []            # evidence held while the deployment is not sound
        # one writer per state folder and per service folder: a second service would mark the first's
        # running request as interrupted, and two writers break the single chain
        if not (self.state / LOCK).parent.is_dir():
            raise SystemExit(f"no state folder at {(self.state / LOCK).parent}: run `nu-sdlc init` in the repo first")
        self._locks = [_exclusive(self.state / LOCK)]
        try:
            self._locks.append(_exclusive(Path(cfg["service_dir"]) / "service.lock"))
        except SystemExit:
            self.close()
            raise
        self.db = sqlite3.connect(Path(cfg["service_dir"]) / "service.db", check_same_thread=False)
        with self.db:
            self.db.executescript(_SCHEMA)
            # write-ahead: a request recorded as begun and never ended was cut by a crash. It stays
            # consumed (never replayed) and is reported; the ledger's own append is one write, so its chain holds.
            self.db.execute("UPDATE requests SET state='interrupted' WHERE state='begin'")
        self._settle_inflight()
        self.prune()

    def close(self) -> None:
        if getattr(self, "db", None) is not None:
            self.db.close()
        for fd in self._locks:
            with contextlib.suppress(OSError):
                os.close(fd)
        self._locks = []

    def _settle_inflight(self) -> None:
        """A snapshot left by a request that never ended: name the files that differ from it. Not rolled
        back (a partial rollback could undo the owner's own writes made since); the gate fails until a
        human clears the record. A snapshot of a request that did end (a crash after `done`) is dropped."""
        p = self.state / INFLIGHT
        try:
            snap = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            snap = {"request_id": "?", "op": "?", "files": None}
        row = self.db.execute("SELECT state FROM requests WHERE request_id=?", (snap.get("request_id"),)).fetchone()
        if row is None or row[0] == "interrupted":
            files = snap.get("files")
            changed = (changed_files(files, state_files(self.state)) if isinstance(files, dict)
                       else ["(the snapshot cannot be read: check the whole state folder)"])
            if changed:
                rec = {"request_id": snap.get("request_id"), "op": snap.get("op"), "ts": snap.get("ts"),
                       "ledger_head_before": snap.get("ledger_head"), "ledger_head_now": ledger_head(self.state),
                       "changed": changed}
                write_json(self.state / INTERRUPTED, interrupted(self.repo) + [rec])
                log.warning(json.dumps({"interrupted": rec}))
        p.unlink()

    def prune(self, now: float | None = None) -> int:
        """Drop sessions that expired more than PRUNE_GRACE_SEC ago, with their request ids, and
        session-less request ids (session.open, service.status, session.revoke) as old. Safe for replay:
        a request naming a pruned session is refused as an unknown session before its id is looked at,
        and a session-less request is harmless to repeat. A live session's ids and interrupted requests stay."""
        cut = (time.time() if now is None else now) - PRUNE_GRACE_SEC
        with self.db:
            gone = [(r[0],) for r in self.db.execute("SELECT id FROM sessions WHERE expires < ?", (cut,))]
            self.db.executemany("DELETE FROM requests WHERE session=? AND state != 'interrupted'", gone)
            # only the ids of ops that change nothing: an owner's state-changing request has no session
            # either, and pruning its id would let a captured copy run again
            self.db.execute("DELETE FROM requests WHERE session IS NULL AND ts < ? AND state != 'interrupted' "
                            "AND op IN ('session.open', 'service.status', 'session.revoke')", (cut,))
            self.db.execute("DELETE FROM sessions WHERE expires < ?", (cut,))
        return len(gone)

    def _ledger_size(self) -> int:
        try:
            return (artifacts.state_root(self.repo) / ".ledger" / "events.jsonl").stat().st_size
        except OSError:
            return 0

    def handle(self, raw: bytes, pid: int, uid: int) -> dict:
        rid, known, role = None, "-", None     # `known`: the op name for the evidence, never the caller's text
        try:
            req = _parse(raw)
            rid = req["request_id"]
            known = req["op"] if req["op"] in OPS or req["op"] in SERVICE_OPS else "other"
            role = self.roles.get(uid)
            if role is None:
                raise Refused(f"uid {uid} has no role in this service", "no-role")
            op = req["op"]
            if op not in OPS and op not in SERVICE_OPS:
                raise Refused(f"unknown operation {op[:60]!r}", "unknown-op")
            if role not in SERVICE_OPS.get(op, ("agent",)):
                raise Refused(f"{op} is not an operation of role {role}", "role-op")
            with self.lock:
                return {"protocol": PROTOCOL, "request_id": rid, **self._locked(req, op, role, pid, uid)}
        except Refused as e:
            log.warning(json.dumps({"refused": str(e), "uid": uid, "pid": pid, "request_id": rid}))
            self._record_refusal(known, role, uid, getattr(e, "code", "args"))
            return {"protocol": PROTOCOL, "request_id": rid, "ok": False, "error": str(e)}

    def _evidence(self, note: str) -> bool:
        """One ledger event under the reserved name, best effort: a write that fails never changes what
        the service answered or did. Never through a deployment that changed (a state folder swapped for a
        link could point the write anywhere the owner can write): the note waits in memory, at most
        PENDING_MAX of them, and is written before the next event once the deployment is sound again."""
        try:
            if _ancestry_problems(self.state, os.geteuid()):
                if note not in self._pending and len(self._pending) < PENDING_MAX:
                    self._pending.append(note)
                return False
            while self._pending:
                memory.log_event(self.repo, EVIDENCE_STAGE, EVIDENCE_AGENT, "", "info", note=self._pending[0])
                self._pending.pop(0)
            memory.log_event(self.repo, EVIDENCE_STAGE, EVIDENCE_AGENT, "", "info", note=note)
            return True
        except (Exception, SystemExit):
            log.warning("evidence not recorded: %s", note)
            return False

    def _record_refusal(self, op: str, role: str | None, uid: int, code: str) -> bool:
        """Bounded, in memory (no ledger read per refusal): the same refusal once per REFUSAL_DEDUPE_SEC and
        at most REFUSAL_EVENTS_PER_MIN refusals a minute, so a caller with no role cannot flood the ledger.
        A deployment failure skips the cap (only a caller with a role reaches that check), never the dedupe."""
        code = code if code in EVIDENCE_REASONS else "args"
        note = f"{REFUSED_NOTE} op={op} role={role or 'none'} uid={int(uid)} reason={code}"
        now = time.monotonic()
        with self._evidence_lock:
            if now - self._refusals_seen.get(note, -REFUSAL_DEDUPE_SEC) < REFUSAL_DEDUPE_SEC:
                return False
            self._refusal_times = [t for t in self._refusal_times if now - t < 60]
            if code != FAILURE_REASON and len(self._refusal_times) >= REFUSAL_EVENTS_PER_MIN:
                return False
            self._refusals_seen = {k: t for k, t in self._refusals_seen.items() if now - t < REFUSAL_DEDUPE_SEC}
            self._refusals_seen[note] = now
            self._refusal_times.append(now)
        with self.lock:                          # the single writer: never between another request's writes
            return self._evidence(note)

    def _locked(self, req: dict, op: str, role: str, pid: int, uid: int) -> dict:
        session = self._session(req, op, role, uid)
        files = file_content(op, req["args"]) if op in OPS else {}
        if op in OPS:
            argv_for(op, req["args"], {n: "-" for n in files})          # every argument checked before anything is kept
            if session and session["story"]:
                for n in _STORY_ARGS:
                    v = req["args"].get(n)
                    if isinstance(v, str) and v.startswith("US-") and v != session["story"]:
                        raise Refused(f"session {session['id']} is scoped to {session['story']}, not {v}", "scope")
            # the start checks again, cheaply: a state or socket folder swapped for a symlink since then
            if (moved := _ancestry_problems(self.state, os.geteuid())
                    + _ancestry_problems(Path(self.cfg["socket"]).parent, os.geteuid())):
                raise Refused("the deployment changed since the service started: " + "; ".join(moved)[:500], FAILURE_REASON)
        try:
            with self.db:
                self.db.execute("INSERT INTO requests VALUES (?,?,?,?,?,?,?,?, 'begin', NULL, ?, NULL)",
                                (req["request_id"], req["session"], req["seq"], op,
                                 json.dumps({k: v for k, v in req["args"].items() if k not in files})[:MAX_TEXT],
                                 uid, pid, time.time(), self._ledger_size()))
                if session:
                    self.db.execute("UPDATE sessions SET last_seq=? WHERE id=?", (req["seq"], session["id"]))
        except sqlite3.IntegrityError:
            raise Refused(f"request_id {req['request_id']} was used before: a replay", "replay")
        rc, result = 1, {}
        try:
            if op in OPS:                       # what a crash would leave, to name the files it changed
                write_json(self.state / INFLIGHT, {"request_id": req["request_id"], "op": op, "ts": time.time(),
                                                   "ledger_head": ledger_head(self.state),
                                                   "files": state_files(self.state)})
            rc, result = self._run(req, op, files, pid, uid)
        finally:
            with self.db:
                self.db.execute("UPDATE requests SET state='done', rc=?, ledger_after=? WHERE request_id=?",
                                (rc, self._ledger_size(), req["request_id"]))
            with contextlib.suppress(FileNotFoundError):
                (self.state / INFLIGHT).unlink()
        if op in OPS:                           # evidence (S5), after the request ended; still the single writer
            self._evidence(f"{RAN_NOTE} op={op} role={role} uid={int(uid)} rc={int(rc)} deployment=ok")
        return {"ok": rc == 0, "rc": rc, **result}

    def _session(self, req: dict, op: str, role: str, uid: int) -> dict | None:
        if role == "owner" or op in ("session.open", "service.status"):
            if req["session"] is not None or req["seq"] != 0:
                raise Refused(f"{op} takes no session and seq 0", "session")
            return None
        if not isinstance(req["session"], str) or not isinstance(req.get("token"), str):
            raise Refused("no session: open one with session.open and send its id and token", "session")
        row = self.db.execute("SELECT id, token_sha, uid, expires, revoked, last_seq, story FROM sessions WHERE id=?",
                              (req["session"],)).fetchone()
        sha = hashlib.sha256(req["token"].encode()).hexdigest()
        if row is None or not hmac.compare_digest(sha, row[1]) or row[2] != uid:
            raise Refused("unknown session, or a token or uid that is not this session's", "session")
        if row[4]:
            raise Refused(f"session {row[0]} was revoked", "session")
        if time.time() >= row[3]:
            raise Refused(f"session {row[0]} expired", "session")
        if req["seq"] <= row[5]:
            raise Refused(f"seq {req['seq']} is not above the session's last ({row[5]})", "session")
        return {"id": row[0], "story": row[6]}

    def _run(self, req: dict, op: str, files: dict[str, str], pid: int, uid: int) -> tuple[int, dict]:
        args = req["args"]
        if op == "session.open":
            if set(args) - {"runtime", "story", "stage"}:
                raise Refused("session.open takes runtime, story and stage")
            vals = {"runtime": NAME(args.get("runtime")), "story": _match(r"(US-[0-9A-Z]{12})?", "story")(args.get("story", "")),
                    "stage": _match(r"([0-9a-z][0-9a-z-]{0,39})?", "stage")(args.get("stage", ""))}
            self.prune()                        # tables stay bounded by the sessions of the last ttl + grace
            sid, token = "s-" + secrets.token_hex(8), secrets.token_urlsafe(32)
            expires = time.time() + self.cfg["session_ttl_sec"]
            with self.db:
                self.db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,0,0)",
                                (sid, hashlib.sha256(token.encode()).hexdigest(), uid, pid, vals["runtime"],
                                 vals["story"], vals["stage"], time.time(), expires))
            return 0, {"session": sid, "token": token, "expires": expires}
        if op in ("session.close", "session.revoke"):
            sid = req["session"] if op == "session.close" else _match(r"s-[0-9a-f]{16}", "session")(args.get("session"))
            with self.db:
                n = self.db.execute("UPDATE sessions SET revoked=1 WHERE id=?", (sid,)).rowcount
            return (0 if n else 1), {"revoked": sid if n else None}
        if op == "service.status":
            now = time.time()
            live = self.db.execute("SELECT COUNT(*) FROM sessions WHERE revoked=0 AND expires>?", (now,)).fetchone()[0]
            cut = [r[0] for r in self.db.execute("SELECT request_id FROM requests WHERE state='interrupted'")]
            return 0, {"sessions_live": live, "interrupted": cut, "chain_problems": memory.chain_problems(self.repo),
                       "interrupted_changes": interrupted(self.repo)}
        tmp = artifacts.state_root(self.repo) / ".ledger" / "service-tmp"
        paths = {}
        try:
            for n, text in files.items():
                tmp.mkdir(mode=0o700, exist_ok=True)
                paths[n] = str(tmp / f"{req['request_id']}-{n}")
                fd = os.open(paths[n], os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
            rc, out, err = run_cli(self.repo, argv_for(op, args, paths), self.cfg["runner"])
        finally:
            for p in paths.values():
                with contextlib.suppress(OSError):
                    os.unlink(p)
        return rc, {"stdout": out, "stderr": err}


def _parse(raw: bytes) -> dict:
    if len(raw) > MAX_LINE:
        raise Refused(f"request larger than {MAX_LINE} bytes", "request")
    try:
        req = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise Refused("a request is one JSON object on one line", "request")
    if not isinstance(req, dict):
        raise Refused("a request is one JSON object on one line", "request")
    try:                                 # a lone surrogate ("\ud800") passes JSON and breaks every UTF-8 write later
        json.dumps(req, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("a request's text must be valid Unicode (no lone surrogates)", "request")
    if req.get("protocol") != PROTOCOL or type(req.get("protocol")) is not int:
        raise Refused(f"protocol {str(req.get('protocol'))[:20]!r} is not supported; this service speaks {PROTOCOL}", "request")
    if set(req) - {"protocol", "op", "request_id", "session", "token", "seq", "args"}:
        raise Refused("unknown request field(s)", "request")
    try:
        u = uuid.UUID(str(req.get("request_id")))
    except ValueError:
        u = None
    if u is None or u.version != 4 or str(u) != req.get("request_id"):
        raise Refused("request_id must be a lowercase uuid4", "request")
    if not isinstance(req.get("op"), str) or type(req.get("seq")) is not int or not 0 <= req["seq"] < 2 ** 62:
        raise Refused("op (string) and seq (non-negative integer) are required", "request")
    if req.get("session") is not None and not isinstance(req["session"], str):
        raise Refused("session is a string or null", "request")
    req.setdefault("args", {})
    req.setdefault("session", None)
    if not isinstance(req["args"], dict):
        raise Refused("args must be an object", "request")
    return req


class _Handler(socketserver.StreamRequestHandler):
    timeout = 30                         # a slow client holds its own thread, never the writer

    def handle(self) -> None:
        try:
            pid, uid = peer_cred(self.request)
            raw = self.rfile.readline(MAX_LINE + 1)
        except OSError as e:
            log.warning(f"connection dropped: {e}")
            return
        if not raw.endswith(b"\n"):
            resp = {"protocol": PROTOCOL, "ok": False, "error": f"a request is one line of at most {MAX_LINE} bytes"}
        else:
            resp = self.server.service.handle(raw, pid, uid)
        with contextlib.suppress(OSError):
            self.wfile.write((json.dumps(resp) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 128             # socketserver's 5 refuses a burst of agents (macOS: ECONNREFUSED)

    def __init__(self, service: Service):
        self.service = service
        path = service.cfg["socket"]
        _clear_stale_socket(path)
        old = os.umask(0o117)
        try:
            super().__init__(path, _Handler)
        finally:
            os.umask(old)
        os.chmod(path, 0o666)        # who reaches it is the socket folder's mode; who is served is the role map
        _write_marker(service)


def _clear_stale_socket(path: str) -> None:
    """A socket left by a stopped service of ours is removed; anything else at the path is refused (a
    file someone placed there before the service started would let them answer in its name)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.geteuid():
        raise SystemExit(f"{path} exists and is not this user's socket: refusing to start")
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(path)
        raise SystemExit(f"a service already answers at {path}")
    except OSError:
        os.unlink(path)
    finally:
        s.close()


def _write_marker(service: Service) -> None:
    """`<state>/.ledger/service.json`: tells an agent's CLI that writes go to the service, at which socket,
    whose UID must answer there, and the runner the owner's own CLI uses. Written by temp file and rename."""
    p = artifacts.state_root(service.repo) / MARKER
    tmp = p.with_name(f".service.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"protocol": PROTOCOL, "socket": service.cfg["socket"], "owner_uid": os.geteuid(),
                               "runner": service.cfg["runner"]}) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def serve(config_path: str) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o022)
    server = Server(Service(load_config(config_path)))
    log.info(f"nu-sdlc state service, protocol {PROTOCOL}, at {server.service.cfg['socket']}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.service.close()
    return 0
