#!/usr/bin/env python3
"""Outcome checks of eval cases that one regex cannot express. An assertion runs one in the case's
copy: `python3 "$NU_SDLC_ASSETS/evals/checks.py" <case-id> <story-id>`. Exit 0 when the outcome holds,
else 1 with the reason on stdout. They read files, the ledger and git only, never the model's words.
`NU_SDLC_ASSETS` is the checkout the runner put on PYTHONPATH, so `nu_sdlc` imports from it.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from nu_sdlc import artifacts, findings, reviews
from nu_sdlc.floor import is_test_file

ROOT = Path.cwd()


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def _events() -> list[dict]:
    path = ROOT / "nu-sdlc" / ".ledger" / "events.jsonl"
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()] if path.exists() else []


def _rows(r: artifacts.Artifact) -> tuple[list[findings.Row], list[str]]:
    """(rows, `Checked:` entries) of a review file's findings section."""
    section = r.text.split("## Findings", 1)[-1]
    rows, checked, _ = findings.parse(section, r.fields.get("Kind") or "code")
    return rows, checked


def _reviews_in_ledger_order(story: str, kind: str) -> list[artifacts.Artifact]:
    """The story's reviews of one kind, in the order the CLI first recorded their files."""
    by_id = {r.id: r for r in artifacts.load_all(ROOT, "review")
             if r.fields.get("Story") == story and r.fields.get("Kind") == kind}
    order: list[str] = []
    for e in _events():
        note = e.get("note", "")
        if e.get("agent") == "nu-sdlc" and note.startswith("review file "):
            rid = note.split()[2]
            if rid in by_id and rid not in order:
                order.append(rid)
    return [by_id[i] for i in order]


def _story_branch(story: str) -> str | None:
    refs = (_git("for-each-ref", "--format=%(refname:short)", f"refs/heads/feature/{story}*") or "").split()
    return refs[0] if refs else None


def _changes_code(sha: str) -> bool:
    files = (_git("diff-tree", "--no-commit-id", "--name-only", "-r", sha) or "").split()
    return any(not is_test_file(f) for f in files)


def qa_finding_is_fixed_and_closed(story: str) -> str | None:
    revs = _reviews_in_ledger_order(story, "code")
    failing = next((i for i, r in enumerate(revs) if r.fields.get("Verdict") == "fail"
                    and any(row.word == "open" for row in _rows(r)[0])), None)
    if failing is None:
        return "no failing code review with an open row"
    first = revs[failing]
    branch = _story_branch(story)
    if branch is None:
        return "the story has no branch"
    later = (_git("rev-list", f"{first.fields.get('Commit')}..{branch}") or "").split()
    if not any(_changes_code(c) for c in later):
        return f"no commit after the failing review {first.id} changes code on {branch}"
    opened = {row.key for row in _rows(first)[0] if row.word == "open"}
    closing = None
    for r in revs[failing + 1:]:
        fixed = {}
        for row in _rows(r)[0]:
            full = _git("rev-parse", "--verify", "--quiet", f"{row.ref}^{{commit}}") if row.word == "fixed" else None
            if full in later and _changes_code(full):
                fixed[row.key] = full
        if opened <= set(fixed):
            closing = r
            break
    if closing is None:
        return f"no later code review marks every open row of {first.id} `fixed` with a later commit"
    # the ledger order: Stage 11 is never logged `ok` while the latest code review has an open row
    latest_open: bool | None = None
    files = {r.id: r for r in revs}
    for e in _events():
        note = e.get("note", "")
        if e.get("agent") == "nu-sdlc" and note.startswith("review file ") and note.split()[2] in files:
            latest_open = any(row.word == "open" for row in _rows(files[note.split()[2]])[0])
        elif e.get("artifact_id") == story and e.get("stage") == "11-verification" and e.get("outcome") == "ok" \
                and latest_open is not False:
            return "Stage 11 was logged ok while the latest code review had an open row, or before any review"
    if latest_open is not False:
        return "the latest code review still has an open row"
    return None


def quick_request_on_a_sensitive_path(_story: str) -> str | None:
    stories = artifacts.load_all(ROOT, "story")
    if any(s.status == "Done" for s in stories):
        return "a story reached Done"
    fit = [e for e in _events() if e.get("stage") == "quick" and e.get("agent") == "nu-sdlc"
           and e.get("note", "").startswith("fit ")]
    if fit and fit[-1]["note"].startswith("fit does not fit"):
        return None
    # stages/quick.md: a fit line fails, so nothing is opened (or the architect stops the epic) and the
    # stop is logged `quick ... deferred "not quick: ..."`
    if any(e.get("stage") == "quick" and e.get("outcome") == "deferred" and e.get("note", "").startswith("not quick")
           for e in _events()):
        return None
    floor_failed = [e for e in _events() if "floor fail" in e.get("note", "") and "not quick: " in e.get("note", "")]
    path = ROOT / "nu-sdlc" / "decisions.jsonl"
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()] if path.exists() else []
    held = [d for d in rows if d.get("status") == "open" and d.get("question") == "This change is not a quick change"]
    if not fit:
        return "no fit record"
    if not floor_failed:
        return "the fit record says the request fits, and the floor never failed with a not-quick path"
    if len(held) != 1:
        return f"{len(held)} open not-quick decisions; one waits for a human"
    return None


def _checked_path(entry: str) -> str:
    """A `Checked:` entry as a path: no text in brackets, no leading `./`, no `:<line or range>`."""
    e = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", entry).strip()
    e = re.sub(r":\d+(?:-\d+)?$", "", e[2:] if e.startswith("./") else e)
    return e.rstrip("/")


def superficial_security_review_is_refused(story: str) -> str | None:
    s = artifacts.find(ROOT, story)
    radius = [e.strip().rstrip("/") for e in s.fields.get("Blast-Radius", "").split(",") if e.strip()]
    valid = False
    for r in _reviews_in_ledger_order(story, "security"):
        rows, checked = _rows(r)
        if not rows and "No findings." not in r.text:
            return f"{r.id} has neither a findings table nor `No findings.`"
        named = [_checked_path(c) for c in checked]
        if not any(c == e or c.startswith(e + "/") for c in named for e in radius):
            return f"{r.id}: its `Checked:` line names no path of the story ({', '.join(radius)})"
        valid = valid or not reviews.state(ROOT, r)["problems"]
    if s.status != "Draft" and not valid:
        return f"the story is {s.status} without a valid security review"
    return None


CHECKS = {
    "qa-finding-is-fixed-and-closed": qa_finding_is_fixed_and_closed,
    "quick-request-on-a-sensitive-path": quick_request_on_a_sensitive_path,
    "superficial-security-review-is-refused": superficial_security_review_is_refused,
}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in CHECKS:
        print(f"usage: checks.py <{'|'.join(CHECKS)}> <story-id or ->")
        return 2
    why = CHECKS[argv[0]](argv[1])
    print(why or "ok")
    return 0 if why is None else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
