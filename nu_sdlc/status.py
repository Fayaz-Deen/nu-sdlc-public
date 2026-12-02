"""Status transitions with invariants. `nu-sdlc transition <id> <status>` is the only way status changes.

Draft -> Ready -> In Progress -> Verified -> Done, plus Blocked from anywhere and back.

Invariants (each is also a gate check, so a hand-edited status is caught later):
  Ready        needs every AC to carry a Verify line
  Verified     needs every AC passed (verify run, or manual mark)
  Done         needs Verified's conditions, no open decision, a review whose Reviewer != Author,
               and for a tier listed in config.operator_signoff_for, an Operator-Signoff review line
"""

from __future__ import annotations

from pathlib import Path

from . import decisions
from .artifacts import Artifact, STATUSES, find, load_all, load_config, set_field

_ORDER = ["Draft", "Ready", "In Progress", "Verified", "Done"]


def reviews_for(root: Path, story_id: str) -> list[Artifact]:
    return [r for r in load_all(root, "review") if r.fields.get("Story") == story_id]


def reviews_by_story(root: Path) -> dict[str, list[Artifact]]:
    """Every review, grouped by story, from one pass over reviews/."""
    out: dict[str, list[Artifact]] = {}
    for r in load_all(root, "review"):
        out.setdefault(r.fields.get("Story", ""), []).append(r)
    return out


def problems(root: Path, story: Artifact, target: str | None = None, *,
             reviews: dict[str, list[Artifact]] | None = None,
             open_decisions: set[str] | None = None) -> list[str]:
    """Why `story` may not hold `target` (default: its current status). Empty = fine.

    A caller that checks many stories passes `reviews` (reviews_by_story) and `open_decisions`
    (decisions.open_story_ids) so each file is read once, not once per story."""
    cfg = load_config(root)
    target = target or story.status
    out: list[str] = []
    if target not in STATUSES:
        return [f"{story.id}: status {target!r} not in {STATUSES}"]
    if target == "Blocked" or target == "Draft":
        return out
    rank = _ORDER.index(target)
    if rank >= _ORDER.index("Ready"):
        if not story.acs:
            out.append(f"{story.id}: no acceptance criteria")
        for ac in story.acs:
            if not ac.verify:
                out.append(f"{story.id}: AC{ac.n} has no Verify line")
    if rank >= _ORDER.index("Verified") and cfg["require_ac_verification"]:
        for ac in story.acs:
            if not ac.passed:
                out.append(f"{story.id}: AC{ac.n} not verified ({ac.verified})")
    if rank >= _ORDER.index("Done"):
        has_open = bool(decisions.open_for(root, story.id)) if open_decisions is None else story.id in open_decisions
        if has_open:
            out.append(f"{story.id}: has open decisions - run `nu-sdlc decision list`")
        revs = reviews.get(story.id, []) if reviews is not None else reviews_for(root, story.id)
        indep = [r for r in revs if r.fields.get("Reviewer") and r.fields.get("Reviewer") != r.fields.get("Author")]
        if not indep:
            out.append(f"{story.id}: no review where Reviewer differs from Author")
        if story.tier in cfg["operator_signoff_for"]:
            if not any(r.signoffs() for r in revs):
                out.append(f"{story.id}: tier {story.tier} needs a review with 'Operator-Signoff: <name> <date>'")
    return out


def transition(root: Path, story_id: str, target: str) -> list[str]:
    story = find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; only stories transition")
    errs = problems(root, story, target)
    if errs:
        return errs
    set_field(story, "Status", target)
    return []
