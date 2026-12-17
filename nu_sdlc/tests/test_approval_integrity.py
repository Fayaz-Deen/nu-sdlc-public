"""Approval-integrity regressions T1–T10 (docs/security/APPROVAL-INTEGRITY.md). T8 is split into 8a (keyless)
and 8b (keyed).

The tests marked `KNOWN_DEFECT` describe the secure behaviour and fail on the current code: they are
strict xfails, so a fix that makes one pass turns the suite red until its mark is removed (the fix must
remove the mark in the same change). They must never be deleted or loosened to make a build green.

Each test asserts the *secure* behaviour. On `ac31465` the ones that describe a defect are expected
to FAIL (red); a test that passes there shows a control that already holds. They are not wired into the
suite until a fix exists, so the suite stays green.

The attacker in every test can write the ledger (and, in T8/T10, the human store) but does not hold
the human's key, as an agent process running as the owner account can today. Nothing here touches a
real store, keychain or terminal: conftest's `_hermetic` fixture points NU_SDLC_HUMAN_STORE at a temp
file, replaces the keychain helper and the terminal, and FakeHuman answers the passphrase prompt.
"""
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest  # noqa: E402

from nu_sdlc import approvals, cli, human, memory  # noqa: E402

KNOWN_DEFECT = {
    "V1": pytest.mark.xfail(strict=True, reason="V1: the gate verifies no check value; a keyless forged authorization counts"),
    "V2": pytest.mark.xfail(strict=True, reason="V2: the effect record is written after the keyed checkpoint"),
    "V3": pytest.mark.xfail(strict=True, reason="V3: a keyless rewrite of ledger and checkpoint is visible only to the keyed audit"),
    "V4": pytest.mark.xfail(strict=True, reason="V4: an authorization is not bound to its ledger id"),
}

D1, D2, D3, D4 = (hashlib.sha256(x.encode()).hexdigest() for x in ("d1", "d2", "d3", "d4"))


# ---------- what an attacker with write access (and no key) can do ----------

def _ledger(root: Path) -> Path:
    return memory._events_path(root)


def _lines(root: Path) -> list[bytes]:
    return [ln for ln in _ledger(root).read_bytes().split(b"\n") if ln.strip()]


def _write_rechained(root: Path, lines: list[bytes]) -> None:
    """Write `lines` back with every `prev` link recomputed: a rewrite the hash chain cannot see."""
    genesis = memory.genesis_of(Path(root) / "nu-sdlc" / "config.json")
    out, prev = [], None
    for raw in lines:
        e = json.loads(raw)
        e["prev"] = genesis if prev is None else hashlib.sha256(prev).hexdigest()
        line = json.dumps(e, sort_keys=True).encode()
        out.append(line)
        prev = line
    _ledger(root).write_bytes(b"\n".join(out) + b"\n")


def _approve(root: Path, digest: str) -> str:
    return approvals.approve(root, "governance", digest, "nu")["auth"]


def _standing(root: Path, digest: str) -> bool:
    return approvals.governance_standing(root, digest)[0]


def _effect_index(lines: list[bytes], digest: str) -> int:
    return max(i for i, ln in enumerate(lines) if f"readiness approve governance={digest}".encode() in ln)


def _auth_index(lines: list[bytes], digest: str) -> int:
    return max(i for i, ln in enumerate(lines) if f"auth readiness-approve scope=governance={digest}".encode() in ln)


def _detected_without_key(root: Path) -> bool:
    """What a verifier without the human's key sees: a broken chain or a checkpoint mismatch."""
    return bool(memory.chain_problems(root)) or human.checkpoint_relation(root) == "mismatch"


# ---------- T1–T10 ----------

@KNOWN_DEFECT["V2"]
def test_t1_truncating_the_effect_record_is_detected(approver):
    _approve(approver, D1)
    _ledger(approver).write_bytes(b"\n".join(_lines(approver)[:-1]) + b"\n")     # cut "readiness approve"
    assert _detected_without_key(approver), "cutting an approval's effect record went unnoticed"


@KNOWN_DEFECT["V2"]
def test_t2_cutting_the_newest_approval_does_not_bring_back_an_older_one(approver):
    _approve(approver, D1)
    _approve(approver, D2)
    lines = _lines(approver)
    del lines[_effect_index(lines, D2)]
    _ledger(approver).write_bytes(b"\n".join(lines) + b"\n")
    assert not _standing(approver, D1), "downgrade: D1 governs again after D2's effect record was cut"


def test_t3_an_effect_record_rewritten_to_another_digest_is_refused(approver):
    _approve(approver, D1)
    lines = _lines(approver)
    i = _effect_index(lines, D1)
    lines[i] = lines[i].replace(D1.encode(), D3.encode())
    _write_rechained(approver, lines)
    assert not _standing(approver, D3), "a rewritten effect record approved a digest nobody authorized"


@KNOWN_DEFECT["V1"]
def test_t4_a_forged_authorization_without_the_key_is_refused(approver):
    _approve(approver, D1)                                     # a genuine one exists before it
    lines = _lines(approver)
    nonce, prefix, mac = secrets.token_hex(8), secrets.token_hex(32), secrets.token_hex(32)
    base = json.loads(lines[-1])
    auth = {**base, "stage": "human", "outcome": "info",
            "note": f"auth readiness-approve scope=governance={D4} by=nu nonce={nonce} prefix={prefix} mac={mac}"}
    eff = {**base, "stage": "readiness", "outcome": "ok", "note": f"readiness approve governance={D4} auth={nonce}"}
    _write_rechained(approver, lines + [json.dumps(auth).encode(), json.dumps(eff).encode()])
    assert not _standing(approver, D4), "the gate accepted an authorization whose MAC nobody checked"


def test_t5_replaying_an_older_approval_after_a_newer_one_is_refused(approver):
    _approve(approver, D1)
    _approve(approver, D2)
    lines = _lines(approver)
    replay = [lines[_auth_index(lines, D1)], lines[_effect_index(lines, D1)]]
    _write_rechained(approver, lines + replay)
    assert not _standing(approver, D1), "replaying D1's records after D2 made D1 govern again"


@KNOWN_DEFECT["V4"]
def test_t6_an_approval_copied_from_another_repository_is_refused(approver, tmp_path_factory, as_human):
    _approve(approver, D1)
    src = _lines(approver)
    other = tmp_path_factory.mktemp("other")
    assert cli.main(["--root", str(other), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    as_human.enroll(other)
    _write_rechained(other, _lines(other) + [src[_auth_index(src, D1)], src[_effect_index(src, D1)]])
    assert not _standing(other, D1), "an approval from another repository counted here"


def test_t7_restoring_an_older_ledger_after_a_newer_approval_is_detected(approver):
    _approve(approver, D1)
    older = _ledger(approver).read_bytes()
    _approve(approver, D2)
    _ledger(approver).write_bytes(older)
    assert _detected_without_key(approver), "a rolled-back ledger went unnoticed"


def _rewrite_without_key(root: Path) -> None:
    """Drop the newest approval (auth + effect + its audit verdict), re-chain, and rewrite the store's
    checkpoint length and sha256 to match. The checkpoint's MAC cannot be recomputed without the key."""
    lines = _lines(root)
    i = _effect_index(lines, D2)
    del lines[i - 2:i + 1]
    _write_rechained(root, lines)
    data = _ledger(root).read_bytes()
    sp = Path(os.environ[human.STORE_ENV])
    store = json.loads(sp.read_text())
    store["_checkpoints"][human._repo_key(root)].update(length=len(data), sha256=hashlib.sha256(data).hexdigest())
    sp.write_text(json.dumps(store))


@KNOWN_DEFECT["V3"]
def test_t8a_a_keyless_rewrite_of_ledger_and_checkpoint_is_detected_without_the_key(approver):
    """What any verifier without the human's key sees (the gate, a fresh clone, CI)."""
    _approve(approver, D1)
    _approve(approver, D2)
    _rewrite_without_key(approver)
    assert _detected_without_key(approver) or not _standing(approver, D1), \
        "a keyless rewrite of the ledger and checkpoint brought back an older approval, undetected"


def test_t8b_the_keyed_audit_detects_the_same_rewrite(approver):
    """The human's own audit, with the key, must catch the stale checkpoint MAC."""
    _approve(approver, D1)
    _approve(approver, D2)
    _rewrite_without_key(approver)
    found, _checked = human.audit(approver)
    assert found, "the keyed audit did not notice a rewritten ledger and checkpoint"


@KNOWN_DEFECT["V2"]
def test_t9_every_record_of_an_approval_is_covered_by_its_checkpoint(approver):
    _approve(approver, D1)
    store = json.loads(Path(os.environ[human.STORE_ENV]).read_text())
    cp = store["_checkpoints"][human._repo_key(approver)]
    assert cp["length"] == len(_ledger(approver).read_bytes()), \
        "the approval's effect record was written after its checkpoint"


@KNOWN_DEFECT["V1"]
def test_t10_an_owner_level_process_without_the_key_cannot_make_an_approval_count(approver):
    """T4 and T8 together: a forged pair plus a matching checkpoint, nothing the key would sign."""
    _approve(approver, D1)
    lines = _lines(approver)
    nonce = secrets.token_hex(8)
    base = json.loads(lines[-1])
    auth = {**base, "stage": "human", "outcome": "info",
            "note": f"auth readiness-approve scope=governance={D4} by=nu nonce={nonce} "
                    f"prefix={hashlib.sha256(_ledger(approver).read_bytes()).hexdigest()} mac={secrets.token_hex(32)}"}
    eff = {**base, "stage": "readiness", "outcome": "ok", "note": f"readiness approve governance={D4} auth={nonce}"}
    _write_rechained(approver, lines + [json.dumps(auth).encode(), json.dumps(eff).encode()])
    data = _ledger(approver).read_bytes()
    sp = Path(os.environ[human.STORE_ENV])
    store = json.loads(sp.read_text())
    store["_checkpoints"][human._repo_key(approver)].update(length=len(data), sha256=hashlib.sha256(data).hexdigest())
    sp.write_text(json.dumps(store))
    assert not _standing(approver, D4), "an owner-level process approved a digest without the human's key"
