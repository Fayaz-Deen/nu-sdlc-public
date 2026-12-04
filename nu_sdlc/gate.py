"""The gate: every invariant, one exit code. Runs before commit and in CI; `--release` before a tag.

Checks: file structure (a file under epics/, stories/ or reviews/ that cannot be parsed), index drift, tier monotonicity, status invariants for every story at its
current status, review independence, human authorizations (every human-only effect cites a matching,
recent authorization used once: human.problems), and the deterministic scan (agent tool-grant coverage,
hand-written state lines, secret patterns). `--release` additionally re-executes every Verify: line
on stories that are Verified/Done, and requires an operator sign-off on EVERY story whose tier needs
one, regardless of status (an Abandoned story excepted: it never ships) -- that is the gate for a
product release or tag. `--release --story <id>`
scopes the re-verify and sign-off check to one story: the per-story release step at Stage 12.
That form also requires the verify floor to have passed on the story's current commit.
"""

from __future__ import annotations

from pathlib import Path

from . import decisions, floor, human, index, interview, loop, scan, status, tier, verify
from .artifacts import (KIND_DIRS, STATUSES, TIERS, depends_on as artifacts_depends, load_all, load_config,
                        state_root, unparsable)


def run(root: Path, *, release: bool = False, story: str | None = None) -> list[str]:
    root = Path(root)
    cfg = load_config(root)
    errs = [f"{p.relative_to(state_root(root))}: cannot be parsed (not UTF-8, no `# <id>: <title>` heading, "
            f"or not the id of a {kind}) - a human fixes or removes it"
            for kind in KIND_DIRS for p in unparsable(root, kind)]

    stories = load_all(root, "story")
    story_ids = {s.id for s in stories}
    epic_rows = load_all(root, "epic")
    epics = {e.id for e in epic_rows}
    # read reviews and decisions once: per-story reads made this quadratic (3 s at 400 stories)
    reviews = status.reviews_by_story(root)
    open_decisions = decisions.open_story_ids(root)
    security = status.security_reviewed(root) if cfg.get("security_review_required") else set()
    quick = {e.id for e in epic_rows if e.fields.get("Origin") == "quick"}
    fitting = {e for e in quick if interview.fits(root, e)}
    for s in stories:
        if s.fields.get("Epic") in quick - fitting:
            errs.append(f"{s.id}: its epic {s.fields['Epic']} is quick, and no fit check that holds is on record - "
                        f"`nu-sdlc fit {s.fields['Epic']} ...`, or the request goes through the full pipeline")
        if s.status not in STATUSES:
            errs.append(f"{s.id}: Status {s.status!r} not in {STATUSES}")
        if s.tier and s.tier not in TIERS:
            errs.append(f"{s.id}: Tier {s.tier!r} not in {TIERS}")
        if s.fields.get("Epic") not in epics:
            errs.append(f"{s.id}: Epic {s.fields.get('Epic')!r} does not exist")
        errs += status.problems(root, s, reviews=reviews, open_decisions=open_decisions, security=security)
    seats = loop.load_seats(root)
    for r in sorted((r for rs in reviews.values() for r in rs), key=lambda r: r.path):
        if loop.seat_key(seats, r.fields.get("Reviewer", "")) == loop.seat_key(seats, r.fields.get("Author", "")):
            errs.append(f"{r.id}: Author {r.fields.get('Author')} and Reviewer {r.fields.get('Reviewer')} sit in the "
                        "same seat - a seat never reviews its own work")

    errs += decisions.problems(root)
    for s in stories:
        for d in artifacts_depends(s):
            if d not in story_ids:
                errs.append(f"{s.id}: Depends-On names unknown story {d}")
    errs += index.check(root)
    errs += human.problems(root)   # every human-only effect cites its authorization (no check value: `human audit`)
    errs += tier.check(root, write_ledger=not errs)
    errs += scan.run(root)

    if release:
        scope = stories
        if story is not None:
            scope = [s for s in stories if s.id == story]
            if not scope:
                errs.append(f"{story}: no such story")
        reverified = False
        for s in scope:
            if s.status == status.ABANDONED:
                continue                         # never ships: no re-verify, no sign-off
            if s.status in ("Verified", "Done"):
                rep = verify.run_story(root, s)
                reverified = True
                if not rep["all_pass"]:
                    failed = [str(x["ac"]) for x in rep["results"] if not x["pass"]]
                    errs.append(f"{s.id}: release re-verify failed on AC {', '.join(failed)}")
            if story is not None:
                errs += floor.release_problems(root, s.id)   # AGENTS.md rule 9
            t = s.tier or cfg["tier_default"]
            if t in cfg["operator_signoff_for"]:
                if not any(r.signoffs() for r in reviews.get(s.id, [])):
                    errs.append(f"{s.id}: tier {t} ({s.status}) has no 'Operator-Signoff: <name> <date>' review - cannot release")
        if reverified:
            index.write(root)   # the re-verify rewrote `Verified:` lines; the index is derived from them
    return errs
