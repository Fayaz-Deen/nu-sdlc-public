"""The record of each review file: the CLI logs the file's hash when it writes the file (`log_file`),
validation compares (`integrity_problems`), and only a human repairs a record (`restamp`)."""

from __future__ import annotations

from pathlib import Path

from . import memory
from .artifacts import Artifact
from .review_facts import AGENT, _all_reviews, _file_sha, _files, normalised_sha256


def integrity_problems(root: Path, aid: str, cache: dict | None = None) -> list[str]:
    """Each review of `aid` the CLI recorded whose file is gone or no longer what was recorded (a
    change of line endings, trailing spaces or trailing blank lines is no change). A human repairs one
    with `nu-sdlc review restamp`; a withdrawn review counts as no review at all."""
    cache = {} if cache is None else cache
    present = _all_reviews(root, cache)
    out = []
    for rid, f in sorted(_files(root, cache).items()):
        if f["subject"] != aid or f["withdrawn"]:
            continue
        r = present.get(rid)
        fix = (f"record a new review, and a human runs `nu-sdlc review restamp {rid}` in a terminal "
               "(it records the file as it is now, or withdraws a review whose file is gone)")
        if r is None:
            out.append(f"{aid}: the review file of {rid} is gone after it was recorded - {fix}")
        elif _file_sha(r, cache) != f["sha"]:
            out.append(f"{aid}: the review file of {rid} was changed after it was recorded - {fix}")
    return out


def withdrawn(root: Path, cache: dict) -> set[str]:
    return {rid for rid, f in _files(root, cache).items() if f["withdrawn"]}


def log_file(root: Path, r: Artifact, stage: str) -> None:
    """The one writer of a review file's record: the hash of the file as written (normalised:
    review_facts.normalised_sha256), under the reserved name. Every CLI write to a review file calls it."""
    subject = r.fields.get("Story") or r.fields.get("Epic") or ""
    memory.log_event(root, stage, AGENT, subject, "info", note=f"review file {r.id} sha256={normalised_sha256(r.path.read_bytes())}")


def restamp(root: Path, rid: str, by: str | None = None) -> dict:
    """`nu-sdlc review restamp <RV-id>` (a human's): record a recorded review file as it is now, after
    the passphrase at a terminal; for a file that is gone, withdraw the review, which then counts as
    no review at all. The record cites the authorization (human.problems checks it)."""
    from . import human
    cache: dict = {}
    rec = _files(root, cache).get(rid)
    if rec is None:
        raise SystemExit(f"{rid} was never recorded by the CLI: there is nothing to restamp; record a new review")
    if rec["withdrawn"]:
        raise SystemExit(f"{rid} is withdrawn already")
    r = _all_reviews(root, cache).get(rid)
    sha = _file_sha(r, cache) if r is not None else None
    if r is not None and sha == rec["sha"]:
        raise SystemExit(f"{rid} is as it was recorded: nothing to restamp")
    subject = rec["subject"]
    if r is None:
        scope, detail = f"{rid}@withdrawn", (f"withdraw review {rid} of {subject}: its file is gone, and it will count "
                                             "as no review at all")
    else:
        scope, detail = f"{rid}@{sha}", (f"restamp review {rid} of {subject} \"{human.show(r.title)}\" "
                                         f"(Verdict {human.show(r.fields.get('Verdict', '-'), 20)}) as its file is now")
    by = human.default_name(root, by)
    nonce = human.authorize(root, "review-restamp", scope, by, detail=detail)
    note = (f"review withdrawn {rid}" if r is None else f"review restamped {rid} sha256={sha}") + f" by={by} {human.cite(nonce)}"
    memory.log_event(root, "loop", AGENT, subject, "info", note=note)
    return {"review": rid, "subject": subject, "withdrawn": r is None, "sha256": sha, "by": by}
