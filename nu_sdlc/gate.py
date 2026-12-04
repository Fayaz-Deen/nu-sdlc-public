"""The gate: every invariant, one exit code. Runs before commit and in CI; `--release` before a tag.

Checks: file structure (a file under epics/, stories/ or reviews/ that cannot be parsed), index drift, tier monotonicity, status invariants for every story at its
current status, review independence, and the deterministic scan (agent tool-grant coverage,
hand-written state lines, secret patterns). `--release` additionally re-executes every Verify: line
on stories that are Verified/Done, and requires an operator sign-off on EVERY story whose tier needs
one, regardless of status -- that is the gate for a product release or tag. `--release --story <id>`
scopes the re-verify and sign-off check to one story: the per-story release step at Stage 12.
That form also requires the verify floor to have passed on the story's current commit.
"""

from __future__ import annotations

from pathlib import Path

from . import decisions, floor, index, scan, status, tier, verify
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
    epics = {e.id for e in load_all(root, "epic")}
    # read reviews and decisions once: per-story reads made this quadratic (3 s at 400 stories)
    reviews = status.reviews_by_story(root)
    open_decisions = decisions.open_story_ids(root)
    for s in stories:
        if s.status not in STATUSES:
            errs.append(f"{s.id}: Status {s.status!r} not in {STATUSES}")
        if s.tier and s.tier not in TIERS:
            errs.append(f"{s.id}: Tier {s.tier!r} not in {TIERS}")
        if s.fields.get("Epic") not in epics:
            errs.append(f"{s.id}: Epic {s.fields.get('Epic')!r} does not exist")
        errs += status.problems(root, s, reviews=reviews, open_decisions=open_decisions)
    for r in sorted((r for rs in reviews.values() for r in rs), key=lambda r: r.path):
        if r.fields.get("Reviewer") == r.fields.get("Author"):
            errs.append(f"{r.id}: Reviewer equals Author ({r.fields.get('Author')}) - a seat never reviews its own work")

    errs += decisions.problems(root)
    for s in stories:
        for d in artifacts_depends(s):
            if d not in story_ids:
                errs.append(f"{s.id}: Depends-On names unknown story {d}")
    errs += index.check(root)
    errs += tier.check(root, write_ledger=not errs)
    errs += scan.run(root)

    if release:
        scope = stories
        if story is not None:
            scope = [s for s in stories if s.id == story]
            if not scope:
                errs.append(f"{story}: no such story")
        for s in scope:
            if s.status in ("Verified", "Done"):
                rep = verify.run_story(root, s)
                if not rep["all_pass"]:
                    failed = [str(x["ac"]) for x in rep["results"] if not x["pass"]]
                    errs.append(f"{s.id}: release re-verify failed on AC {', '.join(failed)}")
            if story is not None:
                errs += floor.release_problems(root, s.id)   # AGENTS.md rule 9
            t = s.tier or cfg["tier_default"]
            if t in cfg["operator_signoff_for"]:
                if not any(r.signoffs() for r in reviews.get(s.id, [])):
                    errs.append(f"{s.id}: tier {t} ({s.status}) has no 'Operator-Signoff: <name> <date>' review - cannot release")
    return errs
