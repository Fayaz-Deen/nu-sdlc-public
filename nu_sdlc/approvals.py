"""Readiness approvals: what makes a governance digest or a level-5 evidence anchor count.

`nu-sdlc readiness approve` (human-only) calls `human.authorize` with the action `readiness-approve`
and a scope naming what is approved (`governance=<digest>` or `evidence=<sha256 of the anchor line>`),
then writes one ledger record that cites the authorization's nonce. The evaluator (scripts/readiness*.py,
scripts/evidence_snapshot.py) accepts an approval only when that record holds under the checks
`human.problems` makes for every human-only effect: the cited authorization exists, has the same action
and scope, is by an enrolled human, is cited by no other effect, and is at most ten minutes older.

What this does not give: the gate holds no secret, so it cannot check the authorization's check value.
An authorization forged by a process of the same OS user (written straight into the ledger) passes
here and is found by `nu-sdlc human audit`, which recomputes every check value with the passphrase or
Touch ID. A line appended to the anchor file alone approves nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import human, memory

STAGE = "readiness"
ACTION = "readiness-approve"
KINDS = ("governance", "evidence")


def anchors_path() -> Path:
    return Path(os.environ.get("NU_SDLC_EVIDENCE_ANCHORS") or Path.home() / ".config/nu-sdlc/evidence-anchors.jsonl")


def anchor_sha(line: dict) -> str:
    """sha256 of an evidence anchor line as approved: its canonical form without the `auth` it gets after."""
    body = {k: v for k, v in line.items() if k != "auth"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def approve(root: Path, kind: str, value: str, by: str | None = None, *, detail: str = "",
            anchor: dict | None = None) -> dict:
    """Human-only: authorize `kind=value`, then record it in the ledger citing the nonce. With `anchor`
    (kind evidence), the anchor line is appended to the anchor file with that nonce."""
    if kind not in KINDS or not human._HEX64.fullmatch(value or ""):
        raise SystemExit(f"a readiness approval is one of {', '.join(KINDS)} with a sha256; got {kind}={value!r}")
    if anchor is not None and (kind != "evidence" or anchor_sha(anchor) != value):
        raise SystemExit("the anchor line does not match the evidence sha256 to approve; nothing was changed")
    scope = f"{kind}={value}"
    nonce = human.authorize(root, ACTION, scope, by, detail=detail or scope)
    memory.log_event(root, STAGE, human.AGENT, "", "ok", note=f"readiness approve {scope} {human.cite(nonce)}")
    if anchor is not None:
        p = anchors_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**anchor, "auth": nonce}, sort_keys=True) + "\n")
        p.chmod(0o600)
    return {"approved": scope, "auth": nonce}


def _records(root: Path, kind: str) -> list[dict]:
    out = []
    for e in memory.read_events(root, stage=STAGE, agent=human.AGENT):
        m = human._READINESS.match(e["note"])
        if m and m["kind"] == kind:
            out.append({"value": m["value"], "nonce": m["nonce"], "ts": e["ts"], "note": e["note"]})
    return out


def _holds(root: Path, rec: dict) -> str:
    """'' when the record's cited authorization holds under the gate's checks, else why not."""
    if not rec["nonce"]:
        return f"the record of {rec['ts']} cites no human authorization"
    try:
        found = [p for p in human.problems(root)
                 if p.startswith(rec["note"] + ":") or p.startswith(f"authorization {rec['nonce']} ")]
    except SystemExit as e:
        return f"the human authorization check could not run ({e})"
    return "; ".join(found)


def by_of(root: Path, nonce: str) -> str:
    for e in memory.read_events(root, stage=human.STAGE, agent=human.AGENT):
        m = human._AUTH_NOTE.match(e["note"])
        if m and m["nonce"] == nonce:
            return m["by"]
    return "?"


def governance_standing(root: Path, digest: str) -> tuple[bool, str]:
    """Only the latest governance approval counts: an older one, or one for another digest, is void."""
    recs = _records(root, "governance")
    if not recs:
        return False, "no governance approval in the ledger; a human runs `nu-sdlc readiness approve`"
    last = recs[-1]
    if last["value"] != digest:
        return False, (f"the latest governance approval ({last['ts']}) is for digest {last['value'][:12]}, not "
                       f"{digest[:12]}; it supersedes every earlier one, so a human approves this digest again")
    if (why := _holds(root, last)):
        return False, f"the latest governance approval does not hold: {why}"
    return True, (f"approved by {by_of(root, last['nonce'])} through human.authorize (auth {last['nonce']}, {last['ts']}); "
                  "the gate holds no secret: `nu-sdlc human audit` checks the check value")


def evidence_problem(root: Path, line: dict) -> str:
    """'' when the anchor line cites an authorization of exactly its content that holds, else why not."""
    nonce = line.get("auth")
    if not isinstance(nonce, str) or not nonce:
        return ("the anchor line cites no human authorization; a line written to the file alone approves nothing "
                "(a human runs `nu-sdlc readiness approve --anchor <file>`)")
    sha = anchor_sha(line)
    recs = [r for r in _records(root, "evidence") if r["nonce"] == nonce]
    if not recs or recs[-1]["value"] != sha:
        return f"no ledger record approves this anchor line (evidence={sha[:12]}) with authorization {nonce}"
    return _holds(root, recs[-1])
