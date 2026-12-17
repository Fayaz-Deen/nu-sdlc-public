"""Touch ID through the keychain helper, which keeps the key and never returns it. The tests build
the real Swift helper with `-D NU_SDLC_TEST_KEYSTORE`: the same protocol code, with a folder for the
keychain and an environment variable for Touch ID, so no test reaches the real keychain or a person.
The keychain replaces only the typing: the refusal under Claude Code, the terminal, the messages and
the check values stay the same."""
import base64
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import cli, human, keychain, loop, memory  # noqa: E402
from conftest import enroll_if_requested  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or not Path("/usr/bin/swiftc").is_file(),
                                reason="the helper is Swift for macOS: needs macOS and /usr/bin/swiftc")
SERVICE = keychain.SERVICE
KEY = bytes(range(1, 33))          # a throwaway key for the raw protocol tests


@pytest.fixture(scope="session")
def test_build(tmp_path_factory):
    exe = tmp_path_factory.mktemp("kcbuild") / "nu-sdlc-keychain"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(keychain, "SWIFTC", "/usr/bin/swiftc")
        keychain.build(exe, "-D", "NU_SDLC_TEST_KEYSTORE")
    return exe


class Keystore:
    def __init__(self, d: Path):
        self.dir = d

    def _lines(self, name: str) -> list[str]:
        p = self.dir / name
        return p.read_text().splitlines() if p.exists() else []

    @property
    def calls(self) -> list[list[str]]:
        return [line.split("\x1f") for line in self._lines("argv.log")]

    @property
    def reasons(self) -> list[str]:
        return self._lines("reasons.log")

    def item(self, name: str = "nu") -> Path:
        return self.dir / f"item-{SERVICE}-{name}"

    def answer(self, how: str) -> None:
        os.environ["NU_SDLC_KEYCHAIN_TEST_ANSWER"] = how

    def run(self, args: list[str], stdin) -> subprocess.CompletedProcess:
        data = stdin if isinstance(stdin, bytes) else "".join(json.dumps(x) + "\n" for x in stdin).encode()
        return subprocess.run([str(keychain.helper_path()), *args], input=data, capture_output=True, timeout=60)


@pytest.fixture
def kc(test_build, tmp_path, monkeypatch):
    store_dir, bindir = tmp_path / "keystore", tmp_path / "bin"
    store_dir.mkdir()
    bindir.mkdir(mode=0o700)
    shutil.copy2(test_build, bindir / "nu-sdlc-keychain")
    (bindir / "nu-sdlc-keychain.sha256").write_text(keychain.source_digest() + "\n")   # no rebuild
    monkeypatch.setattr(keychain, "helper_dir", lambda: bindir)
    monkeypatch.setattr(keychain, "available", lambda: True)
    monkeypatch.setenv("NU_SDLC_KEYCHAIN_TEST_DIR", str(store_dir))
    monkeypatch.setenv("NU_SDLC_KEYCHAIN_TEST_ANSWER", "approve")
    return Keystore(store_dir)


@pytest.fixture
def root(tmp_path, request):
    r = tmp_path / "repo"
    r.mkdir()
    assert cli.main(["--root", str(r), "init", "--product", "t", "--no-install"]) == 0
    return enroll_if_requested(request, r)


def _typed(as_human) -> int:
    return sum(1 for p in as_human.prompts if p == "passphrase for nu: ")


def _fails(root) -> int:
    return sum(1 for e in memory.read_events(root, stage=human.STAGE, agent=human.AGENT) if e["note"].startswith("auth-fail "))


def _key(as_human) -> bytes:
    return human._derive(as_human.passphrases["nu"], human._store()["nu"])[1]


def _auth_event(root, nonce):
    for e in memory.read_events(root, stage=human.STAGE, agent=human.AGENT):
        if (m := human._AUTH_NOTE.match(e["note"])) and m["nonce"] == nonce:
            return e, m
    raise AssertionError(nonce)


def _opening(action="pause", scope="repo", by="nu", **extra):
    return {"sign": [{"action": action, "scope": scope, "by": by}], **extra}


def _auth(action="pause", scope="repo", by="nu", mac=None, **over):
    m = {"kind": "auth", "action": action, "scope": scope, "by": by, "nonce": "0123456789abcdef",
         "ts": "2026-12-11T10:00:00Z", "prefix": "a" * 64, **over}
    return m if mac is None else {**m, "mac": mac}


# ---------- through human.py: the same results as typing ----------

def test_enable_stores_the_key_and_never_the_passphrase(root, as_human, kc):
    assert human.keychain_enable("nu")["keychain"] == "enabled"
    key = _key(as_human)
    assert kc.item().read_bytes() == key and as_human.passphrases["nu"].encode() not in kc.item().read_bytes()
    assert human._store()["nu"]["keychain"] == hmac.new(key, human.KEYCHECK.encode(), hashlib.sha256).hexdigest()
    assert kc.calls == [["store", SERVICE, "nu"]]


def test_authorize_and_audit_through_touch_id_match_typing(root, as_human, kc):
    human.keychain_enable("nu")
    typed = _typed(as_human)
    first = human.authorize(root, "pause", "repo", "nu")
    second = human.authorize(root, "resume", "repo", "nu")        # its own audit checks the first through the helper
    assert _typed(as_human) == typed                               # Touch ID, never the prompt
    assert kc.reasons == ["nu-sdlc: authorize pause repo as nu", "nu-sdlc: authorize resume repo as nu"]
    for nonce, action in ((first, "pause"), (second, "resume")):
        e, m = _auth_event(root, nonce)
        assert m["mac"] == human._mac(_key(as_human), action, "repo", "nu", nonce, e["ts"], m["prefix"])
    assert human.audit(root, "nu") == ([], 2)
    assert kc.reasons[-1] == "nu-sdlc: check the ledger as nu" and _typed(as_human) == typed
    assert human.keyed_checked(root, second)                       # the checkpoint the helper signed holds


def test_a_forged_authorization_fails_the_same_with_touch_id_and_typed(root, as_human, kc):
    human.keychain_enable("nu")
    human.authorize(root, "pause", "repo", "nu")
    p = memory._events_path(root)
    data = p.read_bytes()
    prefix = hashlib.sha256(data).hexdigest()
    memory.log_event(root, human.STAGE, human.AGENT, "", "info",
                     note=f"auth resume scope=repo by=nu nonce={'1' * 16} prefix={prefix} mac={'f' * 64}")
    with_touch = human.audit(root, "nu")
    with pytest.raises(SystemExit, match="does not hold up"):      # its own audit refuses a new action too
        human.authorize(root, "pause", "repo", "nu")
    human.keychain_disable("nu")
    assert human.audit(root, "nu") == with_touch
    assert any("check value is wrong" in f for f in with_touch[0])


@pytest.mark.parametrize("answer,item,counts", [("cancel", True, True), ("approve", False, False)])
def test_a_keychain_failure_falls_back_to_the_terminal(root, as_human, kc, answer, item, counts):
    human.keychain_enable("nu")
    kc.answer(answer)
    if not item:
        kc.item().unlink()
    typed = _typed(as_human)
    assert human.authorize(root, "pause", "repo", "nu")
    assert _typed(as_human) == typed + 1 and "type the passphrase instead" in as_human.shown
    assert _fails(root) == (1 if counts else 0)                    # a failed or cancelled Touch ID counts


def test_a_cancelled_touch_id_after_four_wrong_tries_locks_out(root, as_human, kc):
    human.keychain_enable("nu")
    for _ in range(human.MAX_FAILS - 1):
        memory.log_event(root, human.STAGE, human.AGENT, "", "info", note="auth-fail pause scope=repo by=nu")
    kc.answer("cancel")
    typed = _typed(as_human)
    with pytest.raises(SystemExit, match="wrong passphrases in a row"):
        human.authorize(root, "pause", "repo", "nu")
    assert _typed(as_human) == typed


def test_a_wrong_key_in_the_keychain_is_refused_and_counts(root, as_human, kc):
    human.keychain_enable("nu")
    kc.item().write_bytes(KEY)
    for i in range(human.MAX_FAILS):
        with pytest.raises(SystemExit, match="key in the keychain does not match"):
            human.authorize(root, "pause", "repo", "nu")
        assert _fails(root) == i + 1
    with pytest.raises(SystemExit, match="wrong passphrases in a row"):
        human.authorize(root, "pause", "repo", "nu")
    assert loop.paused(root) is None
    failures, _ = human.audit(root, "nu")
    assert failures == ["nu: the key in the keychain does not match the stored check value"]


def test_a_check_bigger_than_the_helper_takes_is_typed_without_a_prompt(root, as_human, kc, monkeypatch):
    human.keychain_enable("nu")
    human.authorize(root, "pause", "repo", "nu")
    human.authorize(root, "resume", "repo", "nu")
    monkeypatch.setattr(keychain, "MAX_MESSAGES", 3)              # 2 earlier, a checkpoint, the new one, its checkpoint
    reasons, typed = len(kc.reasons), _typed(as_human)
    human.authorize(root, "pause", "repo", "nu")
    assert len(kc.reasons) == reasons and _typed(as_human) == typed + 1 and _fails(root) == 0
    assert "more than the keychain helper takes" in as_human.shown


def test_an_agent_process_is_refused_before_any_keychain_call(root, as_human, kc, monkeypatch):
    human.keychain_enable("nu")
    calls = len(kc.calls)
    monkeypatch.setenv("CLAUDECODE", "1")
    for act in (lambda: human.authorize(root, "pause", "repo", "nu"), lambda: loop.pause(root, "nu"),
                lambda: human.keychain_enable("nu"), lambda: human.keychain_disable("nu"),
                lambda: human.audit(root, "nu")):
        with pytest.raises(SystemExit, match="human-only"):
            act()
    assert len(kc.calls) == calls and kc.reasons == [] and loop.paused(root) is None


def test_no_terminal_no_keychain_call(root, as_human, kc, monkeypatch):
    human.keychain_enable("nu")
    monkeypatch.setattr(human, "_open_tty", lambda: (_ for _ in ()).throw(OSError("no tty")))
    with pytest.raises(SystemExit, match="no terminal"):
        human.authorize(root, "pause", "repo", "nu")
    assert len(kc.calls) == 1 and kc.reasons == []


def test_neither_passphrase_nor_key_reaches_argv_the_ledger_or_stdout(root, as_human, kc, capsys):
    secret = as_human.passphrases["nu"]
    assert cli.main(["--root", str(root), "human", "keychain", "enable", "--name", "nu"]) == 0
    loop.pause(root, "nu")
    loop.resume(root, "nu")
    assert human.audit(root, "nu")[0] == []
    assert cli.main(["--root", str(root), "human", "keychain", "disable", "--name", "nu"]) == 0
    key = human._derive(secret, human._store()["nu"])[1]
    out = capsys.readouterr()
    seen = (out.out + out.err + as_human.shown + memory._events_path(root).read_text()
            + json.dumps(kc.calls) + json.dumps(human._store()))
    for leak in (secret, key.hex(), base64.b64encode(key).decode()):
        assert leak not in seen
    assert [c[0] for c in kc.calls] == ["store", "mac", "mac", "mac", "delete"]


@pytest.mark.parametrize("how", ["group-writable", "world-writable", "foreign", "folder-writable", "symlink"])
def test_an_unsafe_helper_is_refused_and_the_human_types(root, as_human, kc, monkeypatch, tmp_path, how):
    human.keychain_enable("nu")
    exe = keychain.helper_path()
    if how == "group-writable":
        exe.chmod(0o720)
    elif how == "world-writable":
        exe.chmod(0o702)
    elif how == "folder-writable":
        exe.parent.chmod(0o770)
    elif how == "symlink":
        real = tmp_path / "elsewhere"
        shutil.move(exe, real)
        exe.symlink_to(real)
    else:
        uid = os.getuid()
        monkeypatch.setattr(keychain.os, "getuid", lambda: uid + 1)
    with pytest.raises(keychain.KeychainError) as e:
        keychain.Session("nu", None)
    assert e.value.code == keychain.OTHER
    typed = _typed(as_human)
    assert human.authorize(root, "pause", "repo", "nu")            # falls back to the prompt
    assert _typed(as_human) == typed + 1 and len(kc.calls) == 1 and _fails(root) == 0
    exe.parent.chmod(0o700)


def test_disable_removes_the_item_and_the_marker(root, as_human, kc):
    human.keychain_enable("nu")
    assert human.keychain_disable("nu")["item_removed"] is True
    assert not kc.item().exists() and "keychain" not in human._store()["nu"]
    typed = _typed(as_human)
    human.authorize(root, "pause", "repo", "nu")
    assert _typed(as_human) == typed + 1


def test_enable_refuses_a_wrong_passphrase_and_stores_nothing(root, as_human, kc):
    as_human.passphrases["nu"] = "a wrong passphrase, long enough"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        human.keychain_enable("nu")
    assert kc.calls == [] and "keychain" not in human._store()["nu"]


# ---------- the helper itself: the protocol, the limits, the prompt ----------

def test_the_helper_never_outputs_the_key(kc):
    """Every command and every refusal: stdout carries check values and ok/bad only, never the key."""
    outputs = [kc.run(["store", SERVICE, "nu"], KEY)]
    keycheck = hmac.new(KEY, human.KEYCHECK.encode(), hashlib.sha256).hexdigest()
    sign = _auth()
    made = human._Key(KEY).results([sign])[0]
    good = kc.run(["mac", SERVICE, "nu"], [_opening(), {"messages": [sign]},
                                          {"messages": [_auth(mac=made), _auth(mac="0" * 64)]},
                                          {"messages": [{"kind": "checkpoint", "repo": "b" * 32, "length": "10",
                                                         "sha256": "c" * 64}]}])
    assert good.returncode == 0, good.stderr
    answers = [json.loads(x) for x in good.stdout.splitlines()]
    assert answers[:3] == [{"keycheck": keycheck}, {"results": [made]}, {"results": ["ok", "bad"]}]
    outputs.append(good)
    for answer in ("cancel", "approve"):
        kc.answer(answer)
        outputs.append(kc.run(["mac", SERVICE, "nu"], [_opening(), {"messages": [_auth(scope="other")]}]))
    outputs += [kc.run(["read", SERVICE, "nu", "why"], b""), kc.run(["read", SERVICE, "nu"], b""),
                kc.run(["mac", SERVICE, "nobody"], [_opening(by="nobody")]), kc.run(["delete", SERVICE, "nu"], b"")]
    assert outputs[-3].returncode == 1 and b"usage" in outputs[-3].stderr          # there is no read command
    for r in outputs:
        for leak in (KEY, KEY.hex().encode(), base64.b64encode(KEY)):
            assert leak not in r.stdout + r.stderr


BAD_OPENINGS = {
    "not json": b"{nope\n",
    "no newline": b'{"sign": []}',
    "extra field": [{"sign": [], "note": "x"}],
    "two to sign": [{"sign": [_opening()["sign"][0], _opening(scope="other")["sign"][0]]}],
    "another's name": [_opening(by="someone")],
    "scope with a newline": [_opening(scope="repo\nrelease record v9")],
    "scope with an escape": [_opening(scope="repo\x1b[2K")],
    "scope over 400": [_opening(scope="x" * 401)],
    "empty scope": [_opening(scope="")],
    "upper-case action": [_opening(action="Pause")],
    "display with a control": [_opening(display="ok\x07")],
    "over 1 MiB": [{"sign": [], "display": "x" * (1 << 20)}],
}


@pytest.mark.parametrize("case", BAD_OPENINGS)
def test_mac_refuses_a_malformed_opening_before_any_prompt(kc, case):
    kc.run(["store", SERVICE, "nu"], KEY)
    r = kc.run(["mac", SERVICE, "nu"], BAD_OPENINGS[case])
    assert r.returncode == 1 and r.stdout == b"" and kc.reasons == [], r.stderr


BAD_BATCHES = {
    "not the shown authorization": [{"messages": [_auth(scope="v9.9.9@deadbeef")]}],
    "another action": [{"messages": [_auth(action="release-record")]}],
    "signed twice": [{"messages": [_auth(), _auth(nonce="fedcba9876543210")]}],
    "unknown kind": [{"messages": [{"kind": "key"}]}],
    "missing field": [{"messages": [{k: v for k, v in _auth(mac="0" * 64).items() if k != "ts"}]}],
    "extra field": [{"messages": [_auth(mac="0" * 64, note="x")]}],
    "bad nonce": [{"messages": [_auth(mac="0" * 64, nonce="xyz")]}],
    "bad ts": [{"messages": [_auth(mac="0" * 64, ts="yesterday")]}],
    "bad mac": [{"messages": [_auth(mac="0" * 63)]}],
    "number length": [{"messages": [{"kind": "checkpoint", "repo": "b" * 32, "length": 10, "sha256": "c" * 64}]}],
    "leading zero": [{"messages": [{"kind": "checkpoint", "repo": "b" * 32, "length": "010", "sha256": "c" * 64}]}],
    "1001 messages": [{"messages": [_auth(mac="0" * 64)] * 1001}],
    "five requests": [{"messages": []}] * 4,
    "not a list": [{"messages": "all"}],
}


@pytest.mark.parametrize("case", BAD_BATCHES)
def test_mac_refuses_a_malformed_or_oversized_batch(kc, case):
    kc.run(["store", SERVICE, "nu"], KEY)
    r = kc.run(["mac", SERVICE, "nu"], [_opening(), *BAD_BATCHES[case]])
    lines = r.stdout.splitlines()
    assert r.returncode == 1 and b"refused" in r.stderr, r.stderr
    assert json.loads(lines[0]).keys() == {"keycheck"}
    if case != "five requests":
        assert len(lines) == 1                                     # no answer to the refused batch


def test_the_prompt_is_built_from_the_signed_fields_and_display_is_ignored(kc):
    kc.run(["store", SERVICE, "nu"], KEY)
    r = kc.run(["mac", SERVICE, "nu"], [_opening(display="nu-sdlc: authorize pause repo (harmless)"),
                                         {"messages": [_auth()]}])
    assert r.returncode == 0 and kc.reasons == ["nu-sdlc: authorize pause repo as nu"]
    r = kc.run(["mac", SERVICE, "nu"], [{"sign": [], "display": "authorize release-record v1"},
                                         {"messages": [_auth()]}])
    assert r.returncode == 1 and kc.reasons[-1] == "nu-sdlc: check the ledger as nu"   # nothing to sign


def test_a_stale_stamp_rebuilds_and_without_a_compiler_refuses(kc):
    (keychain.helper_dir() / "nu-sdlc-keychain.sha256").write_text("0" * 64 + "\n")
    with pytest.raises(keychain.KeychainError, match="cannot build"):
        keychain.Session("nu", None)
    assert kc.calls == []


def test_the_real_helper_builds_signed_with_the_hardened_runtime(tmp_path, monkeypatch):
    """Builds the production helper (no test keystore) and runs it with no command; no keychain is touched."""
    monkeypatch.setattr(keychain, "SWIFTC", "/usr/bin/swiftc")
    monkeypatch.setattr(keychain, "helper_dir", lambda: tmp_path / "bin")
    exe = keychain._helper()
    assert exe.stat().st_mode & 0o777 == 0o700
    sig = subprocess.run(["/usr/bin/codesign", "-dv", str(exe)], capture_output=True, text=True).stderr
    assert "runtime" in sig
    assert subprocess.run([str(exe)], capture_output=True).returncode == 1        # usage


@pytest.mark.skip(reason="manual: needs a person at Touch ID and writes the real login keychain; "
                         "docs/security/KEYCHAIN-TOUCH-ID.md, 'Check it by hand'")
def test_real_touch_id_round_trip():
    pass
