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

On macOS a human may keep the key (the PBKDF2 output, never the passphrase) in the login keychain
(`nu-sdlc human keychain enable`, keychain.py). The store's record then holds `keychain`: the key's
check value of KEYCHECK. `authorize` and `audit` then ask the keychain helper, after one Touch ID
prompt the helper words from the one authorization it may make, for the new check values and for
"ok" or "bad" on the earlier ones; the key never leaves the helper. Nothing else changes: the same
refusal under Claude Code, the same terminal, the same messages and the same check values. A failed or
cancelled Touch ID, or a key that does not match the marker, counts as a wrong passphrase; the marker
is advisory, so a human who is there can always type.
"""

from __future__ import annotations

import calendar
import contextlib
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

from . import keychain, locks, memory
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
    "pause": "pause", "resume": "resume", "profile-set": "profile set", "profile-accept": "profile accept",
    "pr-open": "pr open",
    "abandon": "transition <id> Abandoned", "interview-confirm": "interview confirm",
    "release-record": "release record", "release-rollback": "release rollback", "fit": "fit (fits, after a record that it did not)",
    "review-restamp": "review restamp",
    "install": "install (with --assets, --mcp, --user, --progress or outside assets)",
    "enroll": "human enroll", "audit": "human audit", "readiness-approve": "readiness approve",
}
# the command words the guard hook refuses for an agent (its _HUMAN_ONLY_CLI matches each)
HUMAN_ONLY = ("decision resolve", "verify mark", "signoff", "pause", "resume", "profile set", "profile accept",
              "pr open",
              "human enroll", "human audit", "human keychain", "install --assets", "install --mcp", "install --user",
              "install --progress", "release record", "release rollback", "review restamp", "readiness approve")

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_HEX = re.compile(r"[0-9a-f]+")
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"
_AUTH_NOTE = re.compile(r"^auth (?P<action>[a-z-]+) scope=(?P<scope>.*) by=(?P<by>\S+) nonce=(?P<nonce>[0-9a-f]{16}) "
                        r"prefix=(?P<prefix>[0-9a-f]{64}) mac=(?P<mac>[0-9a-f]{64})$")
_ENROLL_NOTE = re.compile(r"^enroll (?P<name>\S+) fp=(?P<fp>[0-9a-f]{16})(?: by=(?P<by>\S+))?")
_CITE = re.compile(r"\bauth=(?P<nonce>[0-9a-f]{16})\b")
_ARTIFACT = re.compile(r"(?:EP|US|RV|DC)-[0-9A-Z]{12}")
# approvals.approve: a readiness governance digest or level-5 evidence anchor, approved by a human
_READINESS = re.compile(r"^readiness approve (?P<kind>governance|evidence)=(?P<value>[0-9a-f]{64})"
                        r"(?: auth=(?P<nonce>[0-9a-f]{16}))?$")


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


_LOST_STORE = ("put back your backup of that file, or copy it from the machine you enrolled on. Enrolling again cannot "
               "replace it in a repository that has a human: see \"The human store\" in "
               "docs/platform/BACKUP-AND-RECOVERY.md")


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
        raise SystemExit(f"the human store {store_path()} holds no check value for {by}; {_LOST_STORE}; "
                         "nothing was changed")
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


def _own_audit(root: Path, name: str, signer, data: bytes) -> list[str]:
    """What the human's own key finds wrong before a new authorization: an earlier authorization by
    `name` the passphrase did not make, a ledger changed before one, a broken chain, a ledger cut back
    since the last action's checkpoint. The gate has no secret and cannot check these; this can."""
    return _own_audit_counted(root, name, signer, data)[0]


def _own_audit_counted(root: Path, name: str, signer, data: bytes) -> tuple[list[str], int]:
    """_own_audit, with how many of `name`'s earlier authorizations the key checked."""
    failures, checked = _keyed_check(root, data, {name: signer}, set(enrolled(root)), {name})
    if load_config(root).get("human_auth_required"):  # another human the acting one never authorized (S-1)
        failures += _unauthorized_enrollments(memory.read_events(root))
    return failures + [f"ledger hash chain: {x}" for x in memory.chain_problems(root)], checked


# ---------- evidence (S1): the keyed verdict and the refusals, under the reserved name ----------
# `auth-check ok|fail action=<action> by=<names> checked=<n> failures=<n>`: what the human's key found
# before an authorization (or in `human audit`). A failure is an authorization the passphrase did not
# make, a ledger changed before one, a broken chain or a ledger cut back: something got past the
# control. `auth-refused <action> reason=<no-terminal|claude-code|locked-out>`: a human-only action
# refused before any passphrase was read. Counts and names only: never the passphrase, a key or a check
# value. `nu-sdlc log` refuses both prefixes under any name.
CHECK_NOTE = "auth-check"
REFUSED_NOTE = "auth-refused"
REFUSAL_REASONS = ("no-terminal", "claude-code", "locked-out")


def _safe(name: str | None) -> str:
    return name if isinstance(name, str) and _NAME.fullmatch(name) else "?"


def check_note(action: str, names: list[str], checked: int, failures: int) -> str:
    return (f"{CHECK_NOTE} {'fail' if failures else 'ok'} action={action} by={','.join(_safe(n) for n in names) or '?'} "
            f"checked={checked} failures={failures}")


def _record_refusal(root: Path, action: str, scope: str, reason: str, name: str | None = None) -> None:
    """Best effort and bounded (memory.log_refusal): the refusal stands whether or not it is recorded."""
    note = f"{REFUSED_NOTE} {action} reason={reason}" + (f" by={_safe(name)}" if name else "")
    memory.log_refusal(root, STAGE, _artifact(scope), note)


def _terminal_for(root: Path, words: str, action: str, scope: str = ""):
    """_terminal, recording a refusal for want of a terminal (or under Claude Code) before it refuses."""
    try:
        return _terminal(words)
    except SystemExit:
        _record_refusal(root, action, scope, "claude-code" if os.environ.get("CLAUDECODE") == "1" else "no-terminal")
        raise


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


def checkpoint_relation(root: Path) -> str:
    """How the ledger stands to what the last keyed check on this machine saw (the store's checkpoint,
    outside the repository): `match` (it still starts with those bytes), `mismatch` (it was cut back or
    rewritten since) or `none` (no checkpoint, or one that cannot be read). No secret: the checkpoint's own
    check value is not verified, so a process that rewrites the store as well reads as `match`."""
    try:
        cps = _store().get(_CHECKPOINTS)
    except SystemExit:
        return "none"
    cp = cps.get(_repo_key(root)) if isinstance(cps, dict) else None
    if not isinstance(cp, dict) or type(cp.get("length")) is not int or not isinstance(cp.get("sha256"), str):
        return "none"
    p = memory._events_path(root)
    data = p.read_bytes() if p.exists() else b""
    if len(data) < cp["length"] or hashlib.sha256(data[:cp["length"]]).hexdigest() != cp["sha256"]:
        return "mismatch"
    return "match"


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


# ---------- check values: made with the key in hand, or by the keychain helper that keeps it ----------

KEYCHECK = "nu-sdlc keychain key check"   # the helper's first answer; the store's marker is its check value
_HEX64 = re.compile(r"[0-9a-f]{64}")
# what the keychain helper takes, field by field (its own `patterns`; `scope` is checked in _askable)
_ASKABLE = {"action": re.compile(r"[a-z][a-z-]{0,39}"), "by": _NAME, "nonce": re.compile(r"[0-9a-f]{16}"),
            "ts": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"), "prefix": _HEX64,
            "sha256": _HEX64, "mac": _HEX64, "repo": re.compile(r"[0-9a-f]{32}"),
            "length": re.compile(r"0|[1-9][0-9]{0,14}")}


def _auth_msg(action: str, scope: str, by: str, nonce: str, ts: str, prefix: str, mac: str | None = None) -> dict:
    m = {"kind": "auth", "action": action, "scope": scope, "by": by, "nonce": nonce, "ts": ts, "prefix": prefix}
    return m if mac is None else {**m, "mac": mac}


def _checkpoint_msg(repo: str, length: int, digest: str, mac: str | None = None) -> dict:
    m = {"kind": "checkpoint", "repo": repo, "length": str(length), "sha256": digest}
    return m if mac is None else {**m, "mac": mac}


def _message(m: dict) -> bytes:
    """The text a check value covers; the keychain helper builds the same text from the same fields."""
    if m["kind"] == "auth":
        return "|".join((m["action"], m["scope"], m["by"], m["nonce"], m["ts"], m["prefix"])).encode("utf-8")
    return f"checkpoint|{m['repo']}|{m['length']}|{m['sha256']}".encode("utf-8")


def _askable(m: dict) -> bool:
    """The keychain helper takes this message or intent: every field of the shape it checks."""
    return all(k == "kind" or (k == "scope" and isinstance(v, str) and 0 < len(v) <= 400 and not _CONTROL.search(v))
               or (k in _ASKABLE and isinstance(v, str) and _ASKABLE[k].fullmatch(v) is not None)
               for k, v in m.items())


class _Key:
    """The key in hand, from a typed passphrase. Answers messages as the keychain helper does: a new
    check value, or "ok" / "bad" for one given with its `mac`."""

    def __init__(self, key: bytes):
        self._key = key

    def results(self, messages: list[dict]) -> list[str]:
        out = []
        for m in messages:
            made = hmac.new(self._key, _message(m), hashlib.sha256).hexdigest()
            out.append(made if "mac" not in m else "ok" if hmac.compare_digest(made, m["mac"]) else "bad")
        return out

    def close(self) -> None:
        pass


class _Probe:
    """Collects what a keyed check would ask, before any prompt (the keychain takes a bounded batch)."""

    def __init__(self):
        self.messages: list[dict] = []

    def results(self, messages: list[dict]) -> list[str]:
        self.messages += messages
        return ["ok"] * len(messages)


def _mac(key: bytes, action: str, scope: str, by: str, nonce: str, ts: str, prefix: str) -> str:
    return _Key(key).results([_auth_msg(action, scope, by, nonce, ts, prefix)])[0]


def _made(signer, message: dict) -> str:
    """A new check value; the keychain helper's answer is checked for shape before it goes in the ledger."""
    mac = signer.results([message])[0]
    if not _HEX64.fullmatch(mac):
        raise keychain.KeychainError(keychain.OTHER, "the keychain helper answered something else")
    return mac


def _batch(root: Path, data: bytes, name: str) -> list[dict]:
    probe = _Probe()
    _keyed_check(root, data, {name: probe}, set(), set())
    return probe.messages


class _WrongKey(Exception):
    """The keychain holds a key whose check value is not the store's marker."""


def _from_keychain(tty, name: str, rec: dict, intent: dict | None, batch: list[dict], on_fail=None):
    """A keychain session for `name`, after Touch ID, or None: type the passphrase instead. The store's
    `keychain` marker (the check value of KEYCHECK) is advisory. The helper words the prompt itself
    from `intent`, the one authorization it may make; `batch` is what the keyed check will ask, which
    must fit what the helper takes. A failed or cancelled Touch ID calls `on_fail`."""
    marker = rec.get("keychain")
    if not (isinstance(marker, str) and _HEX64.fullmatch(marker)) or not keychain.available():
        return None
    asks = [*batch, *([intent] if intent else [])]
    if len(asks) + 1 > keychain.MAX_MESSAGES or not all(_askable(m) for m in asks):
        _say(tty, "keychain: this check is more than the keychain helper takes; type the passphrase instead\n")
        return None
    try:
        session = keychain.Session(name, intent)
    except keychain.KeychainError as e:
        _say(tty, f"keychain: {show(e, 200)}; type the passphrase instead\n")
        if e.code == keychain.AUTH_FAILED and on_fail:
            on_fail()
        return None
    if not (_HEX64.fullmatch(session.keycheck) and hmac.compare_digest(session.keycheck, marker)):
        session.close()
        raise _WrongKey()
    return session


def _refuse_if_locked_out(root: Path, name: str, action: str = "", scope: str = "") -> None:
    if (left := _locked_out(root, name)):
        if action:
            _record_refusal(root, action, scope, "locked-out", name)
        raise SystemExit(f"{MAX_FAILS} wrong passphrases in a row for {name}: wait {left // 60 + 1} minute(s) and try "
                         "again; nothing was changed")


def _ask(root: Path, tty, words: str, scope: str, detail: str, name: str, rec: dict, action: str, batch: list[dict]):
    """Shows what is authorized, then returns what makes the check values: a keychain session after
    Touch ID, else the key of the typed passphrase. A wrong passphrase, a failed Touch ID or a keychain
    key that does not match the store is logged and counts toward the lockout."""
    def failed() -> None:
        memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", note=f"auth-fail {action} scope={scope} by={name}")

    def touch_failed() -> None:
        failed()
        _refuse_if_locked_out(root, name, action, scope)

    _refuse_if_locked_out(root, name, action, scope)
    # one line per line of the detail (a release lists what it releases), each made safe for the terminal
    shown = "".join(f"  {show(line, 400)}\n" for line in (detail or scope).split("\n")[:15])
    _say(tty, f"\nnu-sdlc asks {show(name)} to authorize: {words}\n{shown}")
    try:
        session = _from_keychain(tty, name, rec, {"action": action, "scope": scope, "by": name}, batch, touch_failed)
    except _WrongKey:
        failed()
        raise SystemExit(f"the key in the keychain does not match the store; nothing was changed (the attempt is in the "
                         f"ledger). Run `nu-sdlc human keychain enable --name {name}` again") from None
    if session is not None:
        return session
    verifier, key = _derive(_read_secret(tty, f"passphrase for {name}: "), rec)
    if not hmac.compare_digest(verifier, bytes.fromhex(rec["verifier"])):
        failed()
        raise SystemExit("wrong passphrase; nothing was changed (the attempt is in the ledger)")
    return _Key(key)


def authorize(root: Path, action: str, scope: str, by: str | None = None, *, detail: str = "",
              humans: dict[str, dict] | None = None) -> str:
    """Ask the enrolled human for the passphrase at the terminal (or Touch ID, when the key is in the
    keychain) and log the authorization; returns its nonce, which the caller's effect cites. Refuses at
    once without a terminal: no prompt on stdin, no wait. `scope` is one line: the story, decision,
    criterion or setting it covers. `humans` (enrollment only) are the names that may authorize, when
    not those of config.json."""
    root = Path(root)
    words = ACTIONS.get(action, action)
    if "\n" in scope or "\r" in scope:
        raise SystemExit("a scope is one line")
    tty = _terminal_for(root, words, action, scope)
    try:
        name, rec = _check_name(root, by if humans is not None else default_name(root, by), words, humans)
        p = memory._events_path(root)
        data = p.read_bytes() if p.exists() else b""
        signer = _ask(root, tty, words, scope, detail, name, rec, action, _batch(root, data, name) if humans is None else [])
    finally:
        tty.close()
    try:
        wrong: list[str] = []
        if humans is None:
            wrong, checked = _own_audit_counted(root, name, signer, data)
            note = check_note(action, [name], checked, len(wrong))
            if wrong:                                # recorded best effort: the refusal below stands either way
                with contextlib.suppress(Exception, SystemExit):
                    memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", note=note)
            else:                                    # a verdict that cannot be recorded refuses the action
                memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", note=note)
        if wrong:
            # every earlier authorization by this human is checked before a new one counts
            raise SystemExit(f"`nu-sdlc {words}` is refused and nothing was changed: the ledger does not hold up to "
                             f"{name}'s passphrase. " + "; ".join(wrong[:5]) + (" ..." if len(wrong) > 5 else "")
                             + ". A human looks at nu-sdlc/.ledger/events.jsonl; the audit command lists every failure")
        nonce = secrets.token_hex(8)

        def seal(ts: str, prefix: str) -> str:
            mac = _made(signer, _auth_msg(action, scope, name, nonce, ts, prefix))
            return f"auth {action} scope={scope} by={name} nonce={nonce} prefix={prefix} mac={mac}"
        memory.log_event(root, STAGE, AGENT, _artifact(scope), "info", seal=seal)
        if humans is None:          # what this action saw, kept outside the repository: a later cut-back is seen
            _save_checkpoint(root, memory._events_path(root).read_bytes(), {name: signer})
    except keychain.KeychainError as e:
        raise SystemExit(f"the keychain helper stopped ({e}); run the command again, or type the passphrase after "
                         f"`nu-sdlc human keychain disable --name {name}`") from None
    finally:
        signer.close()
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


def keychain_enable(name: str) -> dict:
    """Type the passphrase once at the terminal; when the store's check value takes it, keep the key it
    derives (never the passphrase) in the login keychain behind Touch ID, and mark the store's record
    with the key's check value of KEYCHECK."""
    words = "human keychain enable"
    tty = _terminal(words)
    try:
        if not keychain.available():
            raise SystemExit("the keychain needs macOS and /usr/bin/swiftc (the Xcode command line tools); "
                             "nothing was changed")
        rec = _record(_store().get(name))
        if rec is None:
            raise SystemExit(f"the human store {store_path()} holds no check value for {name!r}: enroll that name "
                             f"first. If it was enrolled before, {_LOST_STORE}; nothing was changed")
        _say(tty, f"\nnu-sdlc keeps {show(name)}'s authorization key in the login keychain, used behind Touch ID\n")
        verifier, key = _derive(_read_secret(tty, f"passphrase for {name}: "), rec)
    finally:
        tty.close()
    if not hmac.compare_digest(verifier, bytes.fromhex(rec["verifier"])):
        raise SystemExit("wrong passphrase; nothing was changed")
    try:
        keychain.store(name, key)
    except keychain.KeychainError as e:
        raise SystemExit(f"the keychain did not store it ({e}); nothing was changed") from None
    marker = hmac.new(key, KEYCHECK.encode("utf-8"), hashlib.sha256).hexdigest()
    store = _store()
    _save_store({**store, name: {**(_record(store.get(name)) or rec), "keychain": marker}})
    return {"name": name, "keychain": "enabled", "service": keychain.SERVICE}


def keychain_disable(name: str) -> dict:
    """Remove the keychain item and the store's marker; the passphrase is typed again."""
    _terminal("human keychain disable").close()
    removed = False
    if keychain.available():
        try:
            removed = keychain.delete(name)
        except keychain.KeychainError as e:
            raise SystemExit(f"the keychain did not remove the item ({e}); the marker was kept") from None
    store = _store()
    if (rec := _record(store.get(name))) is not None and "keychain" in rec:
        _save_store({**store, name: {k: v for k, v in rec.items() if k != "keychain"}})
    return {"name": name, "keychain": "disabled", "item_removed": removed}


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
_PROFILE = re.compile(r"^profile set (?P<scope>.*?)(?: policy=\S+)?(?: auth=[0-9a-f]{16})?$")
_ACCEPT = re.compile(r"^profile accept policy=(?P<policy>\S+?)(?: auth=[0-9a-f]{16})?$")   # profile.accept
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
    if stage == "profile" and (m := _ACCEPT.match(note)):
        sha = hashlib.sha256(m["policy"].encode("utf-8")).hexdigest()[:16]     # profile.map_sha
        return f"profile accept sha={sha}", "profile-accept", f"config sha={sha}"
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
    if stage == "readiness" and (m := _READINESS.match(note)):          # approvals.STAGE
        return note, "readiness-approve", f"{m['kind']}={m['value']}"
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


def cited_problem(root: Path, nonce: str | None, action: str, scope: str, *, enrolled_only: bool = True) -> str | None:
    """Why `nonce` is not an authorization of `action` on `scope` in the ledger, or None. The authorizer
    must be enrolled in this repository: an authorization copied in from another project's ledger
    names a human this repository does not know (the gate says so too; this keeps the loop from
    acting on it in the meantime). `enrolled_only=False` is for an act that only stops work (a pause):
    a script that drops its human from config.json must not lift it."""
    if not nonce:
        return "it cites no human authorization"
    for e in memory.read_events(root, stage=STAGE, agent=AGENT):
        m = _AUTH_NOTE.match(e["note"])
        if m and m["nonce"] == nonce:
            if (m["action"], m["scope"]) != (action, scope):
                return f"its authorization is for {m['action']} {m['scope']}"
            if enrolled_only and (humans := enrolled(root)) and m["by"] not in humans:
                return f"its authorization is by {m['by']}, who is not enrolled in this repository"
            return None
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
    signers: dict = {}                 # name -> the typed key, or a keychain session (one prompt each)
    with contextlib.ExitStack() as opened:
        tty = _terminal_for(root, ACTIONS["audit"], "audit")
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
                try:
                    signer = _from_keychain(tty, n, rec, None, _batch(root, data, n))
                except _WrongKey:
                    failures.append(f"{n}: the key in the keychain does not match the stored check value")
                    continue
                if signer is None:
                    verifier, key = _derive(_read_secret(tty, f"passphrase for {n}: "), rec)
                    if not hmac.compare_digest(verifier, bytes.fromhex(rec["verifier"])):
                        failures.append(f"{n}: the passphrase does not match the stored check value")
                        continue
                    signer = _Key(key)
                opened.callback(signer.close)
                signers[n] = signer
        finally:
            tty.close()
        try:
            ledger_failures, checked = _keyed_check(root, data, signers, set(humans), set(names))
            failures += ledger_failures + [f"ledger hash chain: {x}" for x in memory.chain_problems(root)]
            if load_config(root).get("human_auth_required"):  # a human added without one, whoever is audited (S-1)
                failures += _unauthorized_enrollments(events)
            if not failures and signers:
                _save_checkpoint(root, data, signers)
            with contextlib.suppress(Exception, SystemExit):     # evidence (S1); the report stands either way
                memory.log_event(root, STAGE, AGENT, "", "info", note=check_note("audit", names, checked, len(failures)))
        except keychain.KeychainError as e:
            raise SystemExit(f"the keychain helper stopped ({e}); the audit is not complete. Run it again, or type "
                             "the passphrase after `nu-sdlc human keychain disable`") from None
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


def _checkpoint_rows(root: Path, data: bytes, signers: dict, ask) -> list[tuple[str, tuple | None, str]]:
    """The checkpoint check as rows for _keyed_check: (failure, the asked check value or None, the answer
    that makes it a failure). A rolled-back ledger is reported only under a good check value."""
    cps = _store().get(_CHECKPOINTS)
    cp = cps.get(_repo_key(root)) if isinstance(cps, dict) else None
    if not isinstance(cp, dict):
        return []
    by, length, digest, mac = cp.get("by"), cp.get("length"), cp.get("sha256"), cp.get("mac")
    if by not in signers:
        return []                    # made by a human not asked this time
    if type(length) is not int or not isinstance(digest, str):
        return [("the checkpoint of the last audit is malformed", None, "")]
    wrong = "the checkpoint of the last audit has a wrong check value: it was changed outside the audit"
    if not (isinstance(mac, str) and _HEX64.fullmatch(mac)):
        return [(wrong, None, "")]
    ref = ask(by, _checkpoint_msg(_repo_key(root), length, digest, mac))
    rows = [(wrong, ref, "bad")]
    if len(data) < length or hashlib.sha256(data[:length]).hexdigest() != digest:
        rows.append((f"the ledger no longer starts with what the audit of {cp.get('ts')} saw ({length} bytes): "
                     "it was rolled back or rewritten since", ref, "ok"))
    return rows


def _save_checkpoint(root: Path, data: bytes, signers: dict) -> None:
    by = sorted(signers)[0]
    digest = hashlib.sha256(data).hexdigest()
    repo = _repo_key(root)
    mac = _made(signers[by], _checkpoint_msg(repo, len(data), digest))
    store = _store()
    old = store.get(_CHECKPOINTS)
    cps = {**(old if isinstance(old, dict) else {}),
           # `checked`: the humans whose authorizations this keyed check verified (authorize: the one who
           # typed the passphrase; audit: every name asked), so another human's are not read as checked
           repo: {"by": by, "length": len(data), "sha256": digest, "ts": now(), "checked": sorted(signers), "mac": mac}}
    _save_store({**store, _CHECKPOINTS: cps})


def _keyed_check(root: Path, data: bytes, signers: dict, humans: set[str], asked: set[str]) -> tuple[list[str], int]:
    """Walk the ledger once: check every authorization by a name in `signers`; any other by a name not
    enrolled, or by a name asked for, is a failure (not checked). The prefix hash covers every byte.
    Then the checkpoint of the last keyed check, when its maker is in `signers`. Every check value of one
    human goes in one batch: through the keychain, one request after the one prompt."""
    batches: dict[str, list[dict]] = {}

    def ask(by: str, message: dict) -> tuple[str, int]:
        batches.setdefault(by, []).append(message)
        return by, len(batches[by]) - 1

    rows: list[tuple[str, tuple | None, str]] = []
    checked = 0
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
            if by in signers:
                checked += 1
                if m["prefix"] != h.hexdigest():
                    rows.append((f"{what}: the ledger before it was changed after it was written", None, ""))
                rows.append((f"{what}: the check value is wrong; it was not made with {by}'s passphrase",
                             ask(by, _auth_msg(m["action"], m["scope"], by, m["nonce"], str(e.get("ts")), m["prefix"],
                                               m["mac"])), "bad"))
            elif by not in humans:
                rows.append((f"{what}: not checked: {show(by, 64)} is not enrolled in this repository", None, ""))
            elif by in asked:
                rows.append((f"{what}: not checked: no check value or passphrase of {by} on this machine", None, ""))
        h.update(raw)
    rows += _checkpoint_rows(root, data, signers, ask)
    answers = {by: signers[by].results(batch) for by, batch in batches.items()}
    # a "bad" row fails on any answer but "ok" (an odd answer is no pass); an "ok" row only on "ok"
    return [text for text, ref, when in rows
            if ref is None or (when == "ok") == (answers[ref[0]][ref[1]] == "ok")], checked
