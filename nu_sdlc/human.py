"""Human authorization: a passphrase typed at a terminal, for each human-only action.

A human enrolls once (`nu-sdlc human enroll`). The salted check value lives outside the repository,
in the user's store (`~/.config/nu-sdlc/humans.json`, or `$NU_SDLC_HUMAN_STORE`); the repository's
`nu-sdlc/config.json` holds only a fingerprint per name, so a change of who may authorize shows up
in a diff. Each human-only command then calls `authorize`: it opens the controlling terminal itself
(never stdin), shows the action and its scope, reads the passphrase without echo, and logs one
authorization event under the reserved agent name with a one-time nonce and a keyed check value
(HMAC) over the action, the scope, the name, the nonce, the time and the sha256 of the ledger before
it. The same process then writes the effect, which cites the nonce. `problems` (part of the gate)
checks that every human-only effect cites a matching, recent authorization used once, by an
enrolled name; in a repository `init` made (`human_auth_required`) nothing is exempt, also before
anyone enrolled. `audit`, run by the human with the passphrase, recomputes the check values and
reports every authorization it could not check. `authorize` does the same for the human who typed
the passphrase, before it logs anything (`_own_audit`): a forged authorization by that name, a
ledger changed before one, or a ledger cut back since the last action refuses the new action.

What this gives: an agent that sets or clears environment variables, uses a pseudo-terminal, types
into a terminal, or writes state files cannot produce an authorization, because it does not know
the passphrase; an effect written without one fails the gate.

What it does not give: until a human enrolls, the first enrollment is open to any process with a
terminal, a pseudo-terminal included (nobody is there to ask), and to a script that calls this
module or writes the files: such an agent can enroll itself and make authorizations whose check values
pass the audit. The gate and `status` hold no secret, so a release record that
cites a forged authorization reads RELEASED until `audit` or the human's next action checks it
(tests/test_forgery_boundary.py). A process running as the user can edit this code before the human next runs
it, swap the stored check value, or append a forged authorization event. The gate has no secret, so
it cannot check a check value; `nu-sdlc human audit` can, and finds a forged authorization or a
ledger rewritten before an authorization. The last authorization in the ledger can be deleted
without a trace. A resume or a profile change made by editing the files directly leaves no event to
check. Without `human_auth_required`, a record backdated to before the first enrollment passes as
old. A weak passphrase can be guessed offline from the store (PBKDF2 makes it slow, not
impossible). Push and merge with the user's own git-host token are outside the CLI.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import os
import re
import secrets
import select
import sys
import time
from pathlib import Path

from . import locks, memory
from .artifacts import load_config, state_root

ITERATIONS = 600_000         # PBKDF2-HMAC-SHA256 rounds for a new enrollment; stored per record
MIN_LENGTH = 12
TIMEOUT_SEC = 120
MAX_AGE_SEC = 600            # an effect follows its authorization within this many seconds
MAX_FAILS = 5                # wrong passphrases in a row for one name ...
LOCK_SEC = 600               # ... pause that name this long (it slows typing at the prompt, not a guess from the store)
STORE_ENV = "NU_SDLC_HUMAN_STORE"
AGENT = "nu-sdlc"            # reserved: `nu-sdlc log` refuses it
STAGE = "human"
# what each action is called in a message: the command a human types
ACTIONS = {
    "decision-resolve": "decision resolve", "verify-mark": "verify mark", "signoff": "signoff",
    "pause": "pause", "resume": "resume", "profile-set": "profile set", "pr-open": "pr open",
    "abandon": "transition <id> Abandoned", "interview-confirm": "interview confirm",
    "release-record": "release record", "release-rollback": "release rollback", "fit": "fit (fits, after a record that it did not)",
    "review-restamp": "review restamp",
    "install": "install (with --assets, --mcp, --user, --progress or outside assets)",
    "enroll": "human enroll", "audit": "human audit",
}
# the command words the guard hook refuses for an agent (its _HUMAN_ONLY_CLI matches each)
HUMAN_ONLY = ("decision resolve", "verify mark", "signoff", "pause", "resume", "profile set", "pr open",
              "human enroll", "human audit", "install --assets", "install --mcp", "install --user",
              "install --progress", "release record", "release rollback", "review restamp")

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_HEX = re.compile(r"[0-9a-f]+")
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
_AUTH_NOTE = re.compile(r"^auth (?P<action>[a-z-]+) scope=(?P<scope>.*) by=(?P<by>\S+) nonce=(?P<nonce>[0-9a-f]{16}) "
                        r"prefix=(?P<prefix>[0-9a-f]{64}) mac=(?P<mac>[0-9a-f]{64})$")
_ENROLL_NOTE = re.compile(r"^enroll (?P<name>\S+) fp=(?P<fp>[0-9a-f]{16})(?: by=(?P<by>\S+))?")
_CITE = re.compile(r"\bauth=(?P<nonce>[0-9a-f]{16})\b")
_ARTIFACT = re.compile(r"(?:EP|US|RV|DC)-[0-9A-Z]{12}")


def now() -> str:
    return time.strftime(_TS_FMT, time.gmtime())


def _epoch(ts: str) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(ts, _TS_FMT)))
    except (TypeError, ValueError):
        return None


# ---------- the store (the user's) and the fingerprints (the repository's) ----------

def store_path() -> Path:
    env = os.environ.get(STORE_ENV)
    return Path(env).expanduser() if env else Path.home() / ".config" / "nu-sdlc" / "humans.json"


def _store() -> dict:
    p = store_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise SystemExit(f"{p}: the human store cannot be read ({e}); nothing was changed")
    return data if isinstance(data, dict) else {}


def _save_store(data: dict) -> None:
    """Folder 0700 when this creates it, file 0600, replaced whole. Never through a symbolic link:
    a new temporary file of a random name, created exclusively, then renamed over the store."""
    p = store_path()
    if p.is_symlink() or p.parent.is_symlink():
        raise SystemExit(f"{p}: the human store or its folder is a symbolic link; nothing was written. "
                         f"Point {STORE_ENV} at a plain file in a plain folder")
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(8)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, p)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _record(rec) -> dict | None:
    ok = (isinstance(rec, dict) and isinstance(rec.get("salt"), str) and _HEX.fullmatch(rec["salt"])
          and isinstance(rec.get("verifier"), str) and re.fullmatch(r"[0-9a-f]{64}", rec["verifier"])
          and type(rec.get("iterations")) is int and rec["iterations"] > 0)
    return rec if ok else None


def fingerprint(rec: dict) -> str:
    return hashlib.sha256(bytes.fromhex(rec["verifier"])).hexdigest()[:16]


def _derive(passphrase: str, rec: dict) -> tuple[bytes, bytes]:
    """Bytes 0-31 are the stored verifier, bytes 32-63 the key for the check value (never stored)."""
    dk = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), bytes.fromhex(rec["salt"]), rec["iterations"], dklen=64)
    return dk[:32], dk[32:]


def enrolled(root: Path) -> dict[str, dict]:
    """The names this repository accepts, with their fingerprints (config.json `humans`)."""
    humans = load_config(root).get("humans") or {}
    if not isinstance(humans, dict):
        return {}
    return {k: v for k, v in humans.items() if isinstance(v, dict) and isinstance(v.get("fp"), str)}


def default_name(root: Path, by: str | None) -> str | None:
    """`by`, else the one enrolled human, else None (authorize then says what to do)."""
    if by:
        return by
    humans = enrolled(root)
    return next(iter(humans)) if len(humans) == 1 else None


def _write_fingerprint(root: Path, name: str, fp: str) -> None:
    p = state_root(root) / "config.json"
    with locks.locked(root, "config"):
        cfg = json.loads(p.read_text(encoding="utf-8"))
        cfg["humans"] = {**(cfg.get("humans") or {}), name: {"fp": fp, "enrolled": now()}}
        tmp = p.with_name(f".config.json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        tmp.replace(p)


# ---------- the terminal (tests replace _open_tty and _read_secret) ----------

def _open_tty():
    """The controlling terminal, opened directly; never stdin. Raises OSError when there is none."""
    fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    return os.fdopen(fd, "r+b", buffering=0)


def _read_secret(tty, prompt: str, *, echo: bool = False) -> str:
    """One line typed at the terminal, not echoed unless `echo`. Refuses after TIMEOUT_SEC."""
    import termios
    fd = tty.fileno()
    old = termios.tcgetattr(fd)
    new = termios.tcgetattr(fd)
    if not echo:
        new[3] &= ~termios.ECHO
    termios.tcsetattr(fd, termios.TCSAFLUSH, new)
    buf = b""
    try:
        os.write(fd, prompt.encode("utf-8"))   # after echo is off: a typist that waits for the prompt is never echoed
        deadline = time.monotonic() + TIMEOUT_SEC
        while not buf.endswith((b"\n", b"\r")):
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                raise SystemExit(f"nothing was typed within {TIMEOUT_SEC} s; nothing was changed")
            chunk = os.read(fd, 1024)
            if not chunk:
                raise SystemExit("the terminal closed; nothing was changed")
            buf += chunk
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, old)
        if not echo:
            os.write(fd, b"\n")
    return buf.decode("utf-8", "replace").rstrip("\r\n")


def _interactive() -> bool:
    """stdin is a terminal: someone is typing commands (used only by `init`'s offer to enroll)."""
    return sys.stdin is not None and sys.stdin.isatty()


def _say(tty, text: str) -> None:
    tty.write(text.encode("utf-8"))


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def show(value: object, limit: int = 120) -> str:
    """Text an agent may control (a title, a question, a value), made safe for the human's terminal:
    every control character (C0, C1, DEL; an escape sequence or a bare carriage return could hide
    or overwrite what is shown) becomes `?`, and a long value is cut with a visible `...`."""
    s = _CONTROL.sub("?", str(value))
    return s if len(s) <= limit else s[:limit - 3] + "..."


def _refusal(words: str, why: str) -> SystemExit:
    return SystemExit(
        f"`nu-sdlc {words}` is a human-only action and {why}. A human runs it in their own terminal (or the "
        "desktop app's Terminal pane) and types the passphrase there. An agent that hits this runs "
        "`nu-sdlc decision defer` and goes on with other work.")


def _terminal(words: str):
    if os.environ.get("CLAUDECODE") == "1":    # an early, friendly refusal; the terminal and the secret are the check
        raise _refusal(words, "this process was started by Claude Code (CLAUDECODE=1)")
    try:
        return _open_tty()
    except OSError:
        raise _refusal(words, "this process has no terminal to ask the passphrase at") from None


def at_terminal(root: Path) -> bool:
    """A human could authorize here now: not under Claude Code, an enrolled human, a terminal."""
    if os.environ.get("CLAUDECODE") == "1" or not enrolled(root):
        return False
    try:
        _open_tty().close()
    except OSError:
        return False
    return True


def _check_name(root: Path, by: str | None, words: str, humans: dict[str, dict] | None = None) -> tuple[str, dict]:
    humans = enrolled(root) if humans is None else humans
    if not humans:
        raise SystemExit(f"`nu-sdlc {words}` needs an enrolled human and this repository has none. A human runs "
                         "`nu-sdlc human enroll --name <name>` in a terminal, once; nothing was changed")
    if by is None:
        raise SystemExit(f"more than one human is enrolled; name yourself with --by, one of: {', '.join(sorted(humans))}")
    if by not in humans:
        raise SystemExit(f"{by!r} is not enrolled in this repository; enrolled: {', '.join(sorted(humans))}")
    rec = _record(_store().get(by))
    if rec is None:
        raise SystemExit(f"the human store {store_path()} holds no check value for {by}; run `nu-sdlc human enroll "
                         f"--name {by}` on this machine first")
    if fingerprint(rec) != humans[by]["fp"]:
        raise SystemExit(f"the check value for {by} in {store_path()} does not match this repository's fingerprint "
                         "(nu-sdlc/config.json); nothing was changed. `nu-sdlc human audit` says more")
    return by, rec


def _artifact(scope: str) -> str:
    m = _ARTIFACT.match(scope)
    return m.group(0) if m else ""


def _locked_out(root: Path, name: str) -> int:
    """Seconds left of the pause after MAX_FAILS wrong passphrases in a row for `name`, else 0."""
    fails: list[float] = []
    for e in memory.read_events(root, stage=STAGE, agent=AGENT):
        if e["note"].startswith("auth-fail ") and e["note"].endswith(f" by={name}"):
            fails.append(_epoch(e["ts"]) or 0.0)
        elif (m := _AUTH_NOTE.match(e["note"])) and m["by"] == name:
            fails = []
    return max(0, int(fails[-1] + LOCK_SEC - time.time())) if len(fails) >= MAX_FAILS else 0


def _own_audit(root: Path, name: str, key: bytes) -> list[str]:
    """What the human's own key finds wrong before a new authorization: an earlier authorization by
    `name` the passphrase did not make, a ledger changed before one, a broken chain, a ledger cut back
    since the last action's checkpoint. The gate has no secret and cannot check these; this can."""
    p = memory._events_path(root)
    data = p.read_bytes() if p.exists() else b""
    failures, _ = _audit_ledger(data, {name: key}, set(enrolled(root)), {name})
    if load_config(root).get("human_auth_required"):  # another human the acting one never authorized (S-1)
        failures += _unauthorized_enrollments(memory.read_events(root))
    return (failures + _checkpoint_problems(root, data, {name: key})
            + [f"ledger hash chain: {x}" for x in memory.chain_problems(root)])


def authorization_count(root: Path) -> int:
    return sum(1 for e in memory.read_events(root, stage=STAGE, agent=AGENT) if _AUTH_NOTE.match(e["note"]))


def last_keyed_check(root: Path) -> str | None:
    """When a human last checked this repository's ledger with a passphrase (an audit or an authorized
    action), as this machine's store says; None when it says nothing. The store's own check value needs
    the passphrase too: this is what the store reads, not a proof."""
    try:
        cps = _store().get(_CHECKPOINTS)
    except SystemExit:
        return None
    cp = cps.get(_repo_key(root)) if isinstance(cps, dict) else None
    return cp.get("ts") if isinstance(cp, dict) and isinstance(cp.get("ts"), str) else None


def keyed_checked(root: Path, nonce: str) -> bool:
    """The authorization `nonce` is by a human the last keyed check on this machine verified (its
    `checked` names: an audit's, or the authorizing human's), lies inside the ledger prefix that check
    covered, and the ledger still starts with that prefix. A forged authorization appended later, or one
    by a human that check did not verify, is not checked. The checkpoint's own check value needs the
    passphrase: a process that rewrites the store as well is found only by the audit."""
    try:
        cps = _store().get(_CHECKPOINTS)
    except SystemExit:
        return False
    cp = cps.get(_repo_key(root)) if isinstance(cps, dict) else None
    if not isinstance(cp, dict) or type(cp.get("length")) is not int or not isinstance(cp.get("sha256"), str):
        return False
    p = memory._events_path(root)
    data = p.read_bytes() if p.exists() else b""
    if len(data) < cp["length"] or hashlib.sha256(data[:cp["length"]]).hexdigest() != cp["sha256"]:
        return False
    end = 0
    for raw in data.splitlines(keepends=True):
        end += len(raw)
        try:
            e = json.loads(raw)
        except ValueError:
            continue                                  # a crash's partial line
        m = _AUTH_NOTE.match(str(e.get("note", ""))) if isinstance(e, dict) else None
        if m and m["nonce"] == nonce:
            checked = cp.get("checked") if isinstance(cp.get("checked"), list) else [cp.get("by")]
            return end <= cp["length"] and m["by"] in checked
    return False


def not_checkable_here(root: Path) -> list[str]:
    """Enrolled names whose check value is not in this machine's store, or does not match the
    repository's fingerprint: their authorizations cannot be checked on this machine."""
    try:
        store = _store()
    except SystemExit:
        return sorted(enrolled(root))
    return sorted(n for n, h in enrolled(root).items()
                  if (rec := _record(store.get(n))) is None or fingerprint(rec) != h["fp"])


def unchecked_by_others(root: Path, name: str) -> int:
    """Authorizations by other enrolled humans: `name`'s key cannot check them (each one's own audit can)."""
    return sum(1 for e in memory.read_events(root, stage=STAGE, agent=AGENT)
               if (m := _AUTH_NOTE.match(e["note"])) and m["by"] != name)


def _ask(root: Path, tty, words: str, scope: str, detail: str, name: str, rec: dict, action: str) -> bytes:
    """Shows what is authorized, reads the passphrase, returns the key; a wrong one is logged and refused."""
    if (left := _locked_out(root, name)):
        raise SystemExit(f"{MAX_FAILS} wrong passphrases in a row for {name}: wait {left // 60 + 1} minute(s) and try "
                         "again; nothing was changed")
    # one line per line of the detail (a release lists what it releases), each made safe for the terminal
    shown = "".join(f"  {show(line, 400)}\n" for line in (detail or scope).split("\n")[:15])
    _say(tty, f"\nnu-sdlc asks {show(name)} to authorize: {words}\n{shown}")
    secret = _read_secret(tty, f"passphrase for {name}: ")
    verifier, key = _derive(secret, rec)
    if not hmac.compare_digest(verifier, bytes.fromhex(rec["verifier"])):
        memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", note=f"auth-fail {action} scope={scope} by={name}")
        raise SystemExit("wrong passphrase; nothing was changed (the attempt is in the ledger)")
    return key


def _mac(key: bytes, action: str, scope: str, by: str, nonce: str, ts: str, prefix: str) -> str:
    return hmac.new(key, "|".join((action, scope, by, nonce, ts, prefix)).encode("utf-8"), hashlib.sha256).hexdigest()


def authorize(root: Path, action: str, scope: str, by: str | None = None, *, detail: str = "",
              humans: dict[str, dict] | None = None) -> str:
    """Ask the enrolled human for the passphrase at the terminal and log the authorization; returns
    its nonce, which the caller's effect cites. Refuses at once without a terminal: no prompt on
    stdin, no wait. `scope` is one line: the story, decision, criterion or setting it covers.
    `humans` (enrollment only) are the names that may authorize, when not those of config.json."""
    root = Path(root)
    words = ACTIONS.get(action, action)
    if "\n" in scope or "\r" in scope:
        raise SystemExit("a scope is one line")
    tty = _terminal(words)
    try:
        name, rec = _check_name(root, by if humans is not None else default_name(root, by), words, humans)
        key = _ask(root, tty, words, scope, detail, name, rec, action)
    finally:
        tty.close()
    if humans is None and (wrong := _own_audit(root, name, key)):
        # the key is in hand: every earlier authorization by this human is checked before a new one counts
        raise SystemExit(f"`nu-sdlc {words}` is refused and nothing was changed: the ledger does not hold up to "
                         f"{name}'s passphrase. " + "; ".join(wrong[:5]) + (" ..." if len(wrong) > 5 else "")
                         + ". A human looks at nu-sdlc/.ledger/events.jsonl; the audit command lists every failure")
    nonce = secrets.token_hex(8)

    def seal(ts: str, prefix: str) -> str:
        return (f"auth {action} scope={scope} by={name} nonce={nonce} prefix={prefix} "
                f"mac={_mac(key, action, scope, name, nonce, ts, prefix)}")
    memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", seal=seal)
    if humans is None:              # what this action saw, kept outside the repository: a later cut-back is seen
        _save_checkpoint(root, memory._events_path(root).read_bytes(), {name: key})
    return nonce


def cite(nonce: str) -> str:
    """How an effect's ledger note cites its authorization."""
    return f"auth={nonce}"


# ---------- enrollment ----------

def _new_record(tty, name: str) -> dict:
    first = _read_secret(tty, f"new passphrase for {name}: ")
    if len(first) < MIN_LENGTH:
        raise SystemExit(f"a passphrase has at least {MIN_LENGTH} characters; nothing was changed")
    if _read_secret(tty, f"new passphrase for {name}, again: ") != first:
        raise SystemExit("the two passphrases differ; nothing was changed")
    rec = {"salt": secrets.token_hex(16), "iterations": ITERATIONS}
    rec["verifier"] = _derive(first, rec)[0].hex()
    return rec


def ledger_humans(root: Path) -> dict[str, dict]:
    """The names the ledger's enrollment events hold, with the last fingerprint of each."""
    out: dict[str, dict] = {}
    for e in memory.read_events(root, stage=STAGE, agent=AGENT):
        if (m := _ENROLL_NOTE.match(e["note"])):
            out[m["name"]] = {"fp": m["fp"]}
    return out


def enroll(root: Path, name: str, by: str | None = None, *, tty=None) -> dict:
    """Enroll `name` in this repository. A name already in the store: its passphrase is checked. A
    new name: the passphrase is read twice. The first enrollment needs no one: first means neither
    config.json nor the ledger names a human (config.json is per branch, so an older tree may name
    nobody while the ledger does). Any later one needs an authorization by an enrolled human (`by`):
    one of config.json, or, when it names none, one of the ledger whose check value is in the store."""
    root = Path(root)
    if not _NAME.fullmatch(name or "") or name == AGENT:
        raise SystemExit("a name is letters, digits, `.`, `_` or `-` (at most 64), and not `nu-sdlc`")
    if not (state_root(root) / "config.json").is_file():
        raise SystemExit(f"no initialised nu-sdlc/ state root under {root.resolve()} -- run `nu-sdlc init` first")
    pool = enrolled(root) or ledger_humans(root)
    nonce, authorizer = None, by or (next(iter(pool)) if len(pool) == 1 else None)
    if pool:                                 # a later enrollment changes who may authorize
        nonce = authorize(root, "enroll", name, authorizer, humans=pool,
                          detail=f"enroll {show(name)} as a human of {show(root.resolve(), 200)}")
    own = tty is None
    tty = tty or _terminal(ACTIONS["enroll"])
    try:
        store = _store()
        rec = _record(store.get(name))
        if rec is not None:
            _say(tty, f"{name} is in the store {store_path()}; type that passphrase to enroll it here\n")
            secret = _read_secret(tty, f"passphrase for {name}: ")
            if not hmac.compare_digest(_derive(secret, rec)[0], bytes.fromhex(rec["verifier"])):
                memory.log_event(root, STAGE, AGENT, "", "info", note=f"auth-fail enroll scope={name} by={name}")
                raise SystemExit("wrong passphrase; nothing was changed (the attempt is in the ledger)")
        else:
            if not pool and (known := {n: r for n, v in store.items() if (r := _record(v)) is not None}):
                # trust on first use, narrowed: on a machine where a human already holds a passphrase, a
                # new name in a new repository needs one of them to vouch at the terminal, so a process
                # that knows no passphrase cannot make itself the first human of a new repository
                voucher = next(iter(known)) if len(known) == 1 else _read_secret(
                    tty, f"a human of this machine vouches; name ({', '.join(sorted(known))}): ", echo=True).strip()
                if voucher not in known:
                    raise SystemExit(f"{voucher!r} holds no passphrase on this machine; nothing was changed")
                secret = _read_secret(tty, f"passphrase for {voucher}: ")
                if not hmac.compare_digest(_derive(secret, known[voucher])[0], bytes.fromhex(known[voucher]["verifier"])):
                    memory.log_event(root, STAGE, AGENT, "", "info", note=f"auth-fail enroll scope={name} by={voucher}")
                    raise SystemExit("wrong passphrase; nothing was changed (the attempt is in the ledger)")
            rec = _new_record(tty, name)
            _save_store({**store, name: rec})
    finally:
        if own:
            tty.close()
    fp = fingerprint(rec)
    _write_fingerprint(root, name, fp)
    note = f"enroll {name} fp={fp}" + (f" by={authorizer} {cite(nonce)}" if nonce else "")
    memory.log_event(root, STAGE, AGENT, "", "info", note=note)
    return {"name": name, "fingerprint": fp, "store": str(store_path()), "authorized_by": authorizer if nonce else None}


def offer_enrollment(root: Path) -> str:
    """`nu-sdlc init`: with no enrolled human, offer to enroll at a terminal, or say how."""
    how = ("no human is enrolled in this repository; before any human-only action a human runs "
           "`nu-sdlc human enroll --name <name>` in a terminal")
    if enrolled(root):
        return ""
    if os.environ.get("CLAUDECODE") == "1" or not _interactive():
        return how
    try:
        tty = _open_tty()
    except OSError:
        return how
    try:
        name = _read_secret(tty, "Enroll a human for the human-only actions now? Name (empty to skip): ", echo=True).strip()
        if not name:
            return how
        out = enroll(root, name, tty=tty)
    except SystemExit as e:
        return f"not enrolled: {e}; {how}"
    finally:
        tty.close()
    return f"enrolled {out['name']} (fingerprint {out['fingerprint']})"


# ---------- the gate: every human-only effect cites a matching, recent authorization used once ----------

def _auth_events(events: list[dict]) -> tuple[dict[str, dict], list[str], str | None]:
    auths: dict[str, dict] = {}
    dupes: list[str] = []
    first_enroll = None
    for e in events:
        if e["agent"] != AGENT or e["stage"] != STAGE:
            continue
        m = _AUTH_NOTE.match(e["note"])
        if m:
            if m["nonce"] in auths:
                dupes.append(m["nonce"])
            auths.setdefault(m["nonce"], {**m.groupdict(), "ts": e["ts"]})
        elif _ENROLL_NOTE.match(e["note"]) and first_enroll is None:
            first_enroll = e["ts"]
    return auths, dupes, first_enroll


def _nonce(text: str) -> str | None:
    m = _CITE.search(text or "")
    return m.group("nonce") if m else None


_MARK = re.compile(r"^manual AC(\d+) marked by ")
_ABANDON = re.compile(r"^abandoned \(was [^)]*\)")
# pr.PR_OPEN_NOTE; the outcome event cites nothing. No trailing space: a look-alike reads as one too
_PR_OPEN = re.compile(r"^pull request push and open")
_RELEASE = re.compile(r"^release recorded (?P<tag>\S+) commit=(?P<commit>\S+)")   # release.RECORD_NOTE
_ROLLBACK = re.compile(r"^release rolled back (?P<tag>\S+) commit=(?P<commit>\S+)")   # release.ROLLBACK_NOTE
_PROFILE = re.compile(r"^profile set (?P<scope>.*?)(?: auth=[0-9a-f]{16})?$")
_INSTALL = re.compile(r"^install (?P<scope>.*?)(?: auth=[0-9a-f]{16})?$")
_FIT_AFTER = re.compile(r"^fit fits: .* auth=[0-9a-f]{16}$")      # interview.record_fit after a does-not-fit
# review_records.restamp: a recorded review file re-recorded as it is now, or withdrawn when it is gone
_RESTAMP = re.compile(r"^review (?:restamped (?P<id>RV-[0-9A-Z]{12}) sha256=(?P<sha>[0-9a-f]{64})"
                      r"|withdrawn (?P<wid>RV-[0-9A-Z]{12})) by=")
_SIGNOFF_AUTH = re.compile(r"^Auth:[ \t]*(?P<nonce>[0-9a-f]{16})[ \t]+(?P<ts>\S+)[ \t]*$", re.M)


def human_record(stage: str, outcome: str, note: str, aid: str = "") -> tuple[str, str, str] | None:
    """(where, action, scope) when a ledger note at `stage` reads as a human-only effect, whoever
    logged it, else None. The gate checks every such effect for its authorization (`_effects`), and
    `nu-sdlc log` refuses to write one: the same function on both sides, so they cannot drift."""
    if stage == "11-verification" and (m := _MARK.match(note)):
        return f"{aid} AC{m.group(1)} (manual mark)", "verify-mark", f"{aid}#AC{m.group(1)}"
    if stage == "loop" and outcome == "deferred" and note.startswith("paused"):
        return "pause", "pause", "repo"
    if stage == "loop" and outcome == "ok" and note.startswith("resumed"):
        return "resume", "resume", "repo"
    if stage == "loop" and _ABANDON.match(note):
        return f"{aid} (Abandoned)", "abandon", aid
    if stage == "profile" and (m := _PROFILE.match(note)):
        return f"profile set {m['scope']}", "profile-set", m["scope"]
    if stage == "12-release" and _PR_OPEN.match(note):
        return f"{aid} (pull request)", "pr-open", aid
    if stage == "12-release" and (m := _RELEASE.match(note)):
        return f"release {m['tag']}", "release-record", f"{m['tag']}@{m['commit']}"
    if stage == "12-release" and (m := _ROLLBACK.match(note)):
        return f"rollback {m['tag']}", "release-rollback", f"{m['tag']}@{m['commit']}"
    if (m := _RESTAMP.match(note)):
        rid = m["id"] or m["wid"]
        return f"{rid} (restamp)", "review-restamp", f"{rid}@{m['sha'] or 'withdrawn'}"
    if stage == "quick" and _FIT_AFTER.match(note):
        return f"{aid} (fits after a does-not-fit)", "fit", aid
    if stage == STAGE and (m := _INSTALL.match(note)):
        return f"install {m['scope']}", "install", m["scope"]
    if stage == STAGE and (m := _ENROLL_NOTE.match(note)) and m["by"]:
        return f"enroll {m['name']}", "enroll", m["name"]
    return None


def _effects(root: Path, events: list[dict]) -> list[tuple[str, str, str, str | None, str | None]]:
    """(where, action, scope, cited nonce, time) for every human-only effect on record."""
    from . import artifacts, decisions, interview   # these import this module
    out = []
    for e in events:
        if (rec := human_record(e["stage"], e["outcome"], e["note"], e["artifact_id"])):
            out.append((*rec, _nonce(e["note"]), e["ts"]))
    for d in decisions.load(root):
        if d["status"] == "resolved" and not d.get("basis"):
            out.append((f"{d['id']} (decision)", "decision-resolve", d["id"], d.get("auth"),
                        d.get("answered_at") or d.get("answered")))
    for r in artifacts.load_all(root, "review"):
        if r.signoffs():
            m = _SIGNOFF_AUTH.search(r.text)
            out.append((f"{r.id} (sign-off)", "signoff", r.fields.get("Story", ""), m and m["nonce"],
                        m["ts"] if m else r.fields.get("Created")))
    idir = state_root(root) / "interviews"
    for p in sorted(idir.glob("*.jsonl")) if idir.is_dir() else []:
        try:
            rows = interview._rows(root, p.stem)
        except SystemExit:
            continue                       # the interview commands report a broken file themselves
        for row in rows:
            if row["kind"] == "confirm" and "auth" in row:
                out.append((f"{p.stem} (read-back confirmed)", "interview-confirm", p.stem, row.get("auth"), row.get("ts")))
    return out


def _before(when: str | None, first_enroll: str | None) -> bool:
    """A record from before the first enrollment. A date-only record (the old formats) counts up to
    and including the enrollment day; a record with no time does not count."""
    if first_enroll is None:
        return True
    if not when:
        return False
    return when <= first_enroll[:10] if len(when) == 10 else when < first_enroll


def _check(root: Path) -> tuple[list[str], list[str]]:
    from . import artifacts, loop   # these import this module
    events = memory.read_events(root)
    auths, dupes, first_enroll = _auth_events(events)
    humans = enrolled(root)
    # a repository made since this check exists (`init` writes the key) has no exemption for old records
    strict = bool(load_config(root).get("human_auth_required"))
    uncited = ("cites no human authorization; it was not made by `nu-sdlc` after the human typed the passphrase"
               + ("" if humans else ". No human is enrolled: a human must enroll (`nu-sdlc human enroll --name "
                  "<name>`) and do it again"))

    def exempt(when: str | None) -> bool:
        return not strict and _before(when, first_enroll)

    errs = [f"authorization {n}: the nonce appears in more than one authorization event" for n in dupes]
    errs += [f"authorization {n} ({a['action']} {a['scope']}): by {a['by']}, who is not enrolled in this repository "
             "(config.json)" for n, a in auths.items() if a["by"] not in humans]
    old: list[str] = []
    cited: dict[str, str] = {}
    abandon_events: set[str] = set()
    for where, action, scope, nonce, when in _effects(root, events):
        if action == "abandon":
            abandon_events.add(scope)
        if nonce is None:
            if exempt(when):
                old.append(where)
            else:
                errs.append(f"{where}: a human-only {ACTIONS[action]} that {uncited}")
            continue
        a = auths.get(nonce)
        if a is None:
            errs.append(f"{where}: cites authorization {nonce}, and the ledger holds no such authorization")
            continue
        if (a["action"], a["scope"]) != (action, scope):
            errs.append(f"{where}: cites authorization {nonce}, which is for {a['action']} {a['scope']}, "
                        f"not {action} {scope}")
        if nonce in cited:
            errs.append(f"{where}: cites authorization {nonce}, which {cited[nonce]} already used")
        else:
            cited[nonce] = where
        t_eff, t_auth = _epoch(when or ""), _epoch(a["ts"])
        if t_eff is None or t_auth is None or not 0 <= t_eff - t_auth <= MAX_AGE_SEC:
            errs.append(f"{where}: written {when or 'at no recorded time'}, not within {MAX_AGE_SEC // 60} minutes "
                        f"after its authorization {nonce} ({a['ts']})")
    for s in artifacts.load_all(root, "story"):
        if s.status == "Abandoned" and s.id not in abandon_events:
            (old if not strict and first_enroll is None else errs).append(
                f"{s.id} (Abandoned): no `nu-sdlc transition` to Abandoned is on record; a human abandons a story")
    p = loop.paused(root)
    if p and not p.get("auth"):
        (old if exempt(p.get("ts")) else errs).append(f"paused.json: a pause that {uncited}")
    elif p and (auths.get(p["auth"]) or {}).get("action") != "pause":
        errs.append(f"paused.json: cites authorization {p.get('auth')}, which is no pause authorization in the ledger")
    errs += _fingerprint_problems(root, events)
    late = _unauthorized_enrollments(events)
    (errs if strict else old).extend(late)       # an older repository may hold enrollments from before `by=`
    return errs, old


def _unauthorized_enrollments(events: list[dict]) -> list[str]:
    """Each enrollment after the repository's first that names no authorizing human. `enroll` asks an
    enrolled human for every later one (`by=` and a cited authorization, checked as an effect), so one
    without is a line no `nu-sdlc human enroll` wrote: an agent adding a human of its own (audit S-1)."""
    out, first = [], True
    for e in events:
        if e["agent"] == AGENT and e["stage"] == STAGE and (m := _ENROLL_NOTE.match(e["note"])):
            if first:
                first = False
            elif not m["by"]:
                out.append(f"enroll {m['name']} ({e['ts']}): an enrollment after the first names no authorizing human; "
                           "`nu-sdlc human enroll` asks an enrolled human for every later one, so this line is not its")
    return out


def _fingerprint_problems(root: Path, events: list[dict]) -> list[str]:
    latest: dict[str, str] = {}
    for e in events:
        if e["agent"] == AGENT and e["stage"] == STAGE and (m := _ENROLL_NOTE.match(e["note"])):
            latest[m["name"]] = m["fp"]
    return [f"config.json names {name} with fingerprint {h['fp']}, and the ledger holds no enrollment of {name} "
            "with that fingerprint; `nu-sdlc human enroll` writes both"
            for name, h in sorted(enrolled(root).items()) if latest.get(name) != h["fp"]]


def problems(root: Path) -> list[str]:
    """Gate check: every human-only effect on record cites a nonce whose authorization event has the
    same action and scope, is cited by no other effect, and is at most 10 minutes older than the
    effect; every authorization is by a human config.json names; every enrolled name has its
    enrollment in the ledger. It cannot check a keyed check value (it has no secret): a forged
    authorization by an enrolled name passes here and fails `human audit`. With
    `human_auth_required` (written by `init` since this check exists) nothing is exempt. Without
    it (an older repository), effects with no authorization from before the first enrollment, or
    all of them while nobody has enrolled, are not violations (`legacy`)."""
    return _check(Path(root))[0]


def legacy(root: Path) -> list[str]:
    """Human-only effects exempt as old: none with `human_auth_required`; otherwise those with no
    authorization from before the first enrollment."""
    return _check(Path(root))[1]


def cited_problem(root: Path, nonce: str | None, action: str, scope: str) -> str | None:
    """Why `nonce` is not an authorization of `action` on `scope` in the ledger, or None."""
    if not nonce:
        return "it cites no human authorization"
    for e in memory.read_events(root, stage=STAGE, agent=AGENT):
        m = _AUTH_NOTE.match(e["note"])
        if m and m["nonce"] == nonce:
            return None if (m["action"], m["scope"]) == (action, scope) else f"its authorization is for {m['action']} {m['scope']}"
    return f"the ledger holds no authorization {nonce}"


# ---------- the audit: the human recomputes every check value ----------

def audit(root: Path, name: str | None = None) -> tuple[list[str], int]:
    """Failures, and how many authorizations were checked. Needs each human's passphrase. Every
    authorization it could not check is a failure: one by a name config.json does not enroll, and
    one by a name asked for whose check value is not in the store or whose passphrase was wrong.
    With `name`, the authorizations of the other enrolled humans are out of scope."""
    root = Path(root)
    humans = enrolled(root)
    names = [name] if name else sorted(humans)
    if not names:
        raise SystemExit("no human is enrolled in this repository; nothing to audit")
    events = memory.read_events(root)
    latest_fp: dict[str, str] = {}
    for e in events:
        if e["agent"] == AGENT and e["stage"] == STAGE and (m := _ENROLL_NOTE.match(e["note"])):
            latest_fp[m["name"]] = m["fp"]
    p = memory._events_path(root)
    data = p.read_bytes() if p.exists() else b""
    failures: list[str] = []
    keys: dict[str, bytes] = {}
    tty = _terminal(ACTIONS["audit"])
    try:
        store = _store()
        for n in names:
            rec = _record(store.get(n))
            if n not in humans:
                failures.append(f"{n}: not enrolled in this repository (config.json)")
                continue
            if rec is None:
                failures.append(f"{n}: the store {store_path()} holds no check value")
                continue
            if fingerprint(rec) != humans[n]["fp"]:
                failures.append(f"{n}: the store's check value does not match the fingerprint in config.json")
            if latest_fp.get(n) != humans[n]["fp"]:
                failures.append(f"{n}: config.json's fingerprint is not the one the ledger's last enrollment of {n} recorded")
            verifier, key = _derive(_read_secret(tty, f"passphrase for {n}: "), rec)
            if not hmac.compare_digest(verifier, bytes.fromhex(rec["verifier"])):
                failures.append(f"{n}: the passphrase does not match the stored check value")
                continue
            keys[n] = key
    finally:
        tty.close()
    ledger_failures, checked = _audit_ledger(data, keys, set(humans), set(names))
    failures += ledger_failures + _checkpoint_problems(root, data, keys)
    failures += [f"ledger hash chain: {x}" for x in memory.chain_problems(root)]
    if load_config(root).get("human_auth_required"):  # a human added without one, whoever is audited (S-1)
        failures += _unauthorized_enrollments(events)
    if not failures and keys:
        _save_checkpoint(root, data, keys)
    return failures, checked


# ---------- the checkpoint: what the last clean audit saw, kept outside the repository ----------
# A hash chain cannot see a ledger cut back to an older, valid prefix (a rollback). A clean audit
# stores, in the user's store (not the repository), the ledger's length and sha256 with a check value
# keyed by the auditor's passphrase; the next audit fails when the ledger no longer starts with those
# bytes. Limits: a process running as the user can delete the checkpoint (the next audit then finds
# none and checks nothing), and a rollback between two audits is seen only at the next audit.

_CHECKPOINTS = "_checkpoints"      # a store key no enrolled name can take (_NAME starts with a letter or digit)


def _repo_key(root: Path) -> str:
    return hashlib.sha256(str(state_root(root).resolve()).encode("utf-8")).hexdigest()[:32]


def _checkpoint_mac(key: bytes, repo: str, length: int, digest: str) -> str:
    return hmac.new(key, f"checkpoint|{repo}|{length}|{digest}".encode("utf-8"), hashlib.sha256).hexdigest()


def _checkpoint_problems(root: Path, data: bytes, keys: dict[str, bytes]) -> list[str]:
    cps = _store().get(_CHECKPOINTS)
    cp = cps.get(_repo_key(root)) if isinstance(cps, dict) else None
    if not isinstance(cp, dict):
        return []
    by, length, digest = cp.get("by"), cp.get("length"), cp.get("sha256")
    if by not in keys:
        return []                    # made by a human not asked this time
    if type(length) is not int or not isinstance(digest, str):
        return ["the checkpoint of the last audit is malformed"]
    if not hmac.compare_digest(_checkpoint_mac(keys[by], _repo_key(root), length, digest), str(cp.get("mac"))):
        return ["the checkpoint of the last audit has a wrong check value: it was changed outside the audit"]
    if len(data) < length or hashlib.sha256(data[:length]).hexdigest() != digest:
        return [f"the ledger no longer starts with what the audit of {cp.get('ts')} saw ({length} bytes): "
                "it was rolled back or rewritten since"]
    return []


def _save_checkpoint(root: Path, data: bytes, keys: dict[str, bytes]) -> None:
    by = sorted(keys)[0]
    digest = hashlib.sha256(data).hexdigest()
    store = _store()
    old = store.get(_CHECKPOINTS)
    repo = _repo_key(root)
    cps = {**(old if isinstance(old, dict) else {}),
           # `checked`: the humans whose authorizations this keyed check verified (authorize: the one who
           # typed the passphrase; audit: every name asked), so another human's are not read as checked
           repo: {"by": by, "length": len(data), "sha256": digest, "ts": now(), "checked": sorted(keys),
                  "mac": _checkpoint_mac(keys[by], repo, len(data), digest)}}
    _save_store({**store, _CHECKPOINTS: cps})


def _audit_ledger(data: bytes, keys: dict[str, bytes], humans: set[str], asked: set[str]) -> tuple[list[str], int]:
    """Walk the ledger once: check every authorization by a name in `keys`; any other by a name not
    enrolled, or by a name asked for, is a failure (not checked). The prefix hash covers every byte."""
    failures, checked = [], 0
    h = hashlib.sha256()
    for raw in data.splitlines(keepends=True):
        try:
            e = json.loads(raw)
        except ValueError:
            e = None
        m = (_AUTH_NOTE.match(str(e.get("note", ""))) if isinstance(e, dict) and e.get("agent") == AGENT
             and e.get("stage") == STAGE else None)
        if m:
            by = m["by"]
            what = f"{show(by, 64)}: authorization {m['nonce']} ({e.get('ts')}, {m['action']} {show(m['scope'])})"
            if by in keys:
                checked += 1
                if m["prefix"] != h.hexdigest():
                    failures.append(f"{what}: the ledger before it was changed after it was written")
                if not hmac.compare_digest(_mac(keys[by], m["action"], m["scope"], by, m["nonce"], str(e.get("ts")),
                                                m["prefix"]), m["mac"]):
                    failures.append(f"{what}: the check value is wrong; it was not made with {by}'s passphrase")
            elif by not in humans:
                failures.append(f"{what}: not checked: {show(by, 64)} is not enrolled in this repository")
            elif by in asked:
                failures.append(f"{what}: not checked: no check value or passphrase of {by} on this machine")
        h.update(raw)
    return failures, checked
