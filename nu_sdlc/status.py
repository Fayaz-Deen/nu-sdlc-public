"""Status transitions with invariants. `nu-sdlc transition <id> <status>` is the only way status changes.

Draft -> Ready -> In Progress -> Verified -> Done, plus Blocked from anywhere but Done and back.
`ALLOWED` lists every move; any other is refused.

Invariants (each is also a gate check, so a hand-edited status is caught later):
  Ready        needs every AC to carry a Verify line
  Verified     needs every AC passed (verify run, or a manual mark the ledger records)
  Done         needs Verified's conditions, no open decision, an independent review (Author and
               Reviewer in different seats, not a sign-off review) with Verdict pass and the latest one not a fail,
               and for a tier listed in config.operator_signoff_for, a sign-off review line.
               The move to Done also needs the verify floor on the current commit when
               `nu-sdlc branch start` ran for the story.

`completion` is a computed, read-only state for the repo or an epic; nothing stores it.
"""

from __future__ import annotations

from pathlib import Path

from . import branch, decisions, floor, verify
from .artifacts import Artifact, STATUSES, find, load_all, load_config, set_field

_ORDER = ["Draft", "Ready", "In Progress", "Verified", "Done"]

# Every move the CLI and the stage prompts make: 09 Ready, 10 In Progress, 11 Verified, 12 Done,
# `pr sync` back to In Progress on requested changes, `route` to Blocked, and a human unblocking.
# The same status again is no move and is allowed: a stage that runs again repeats its transition.
ALLOWED: dict[str, tuple[str, ...]] = {
    "Draft": ("Ready", "Blocked"),
    "Ready": ("In Progress", "Blocked"),
    "In Progress": ("Verified", "Blocked"),
    "Verified": ("Done", "In Progress", "Blocked"),
    "Blocked": ("Draft", "Ready", "In Progress", "Verified"),
    "Done": (),
}

WAITING_FOR_HUMAN, BLOCKED, DELIVERY_COMPLETE, IN_PROGRESS = (
    "WAITING_FOR_HUMAN", "BLOCKED", "DELIVERY_COMPLETE", "IN_PROGRESS")


def reviews_for(root: Path, story_id: str) -> list[Artifact]:
    return [r for r in load_all(root, "review") if r.fields.get("Story") == story_id]


def reviews_by_story(root: Path) -> dict[str, list[Artifact]]:
    """Every review, grouped by story, from one pass over reviews/."""
    out: dict[str, list[Artifact]] = {}
    for r in load_all(root, "review"):
        out.setdefault(r.fields.get("Story", ""), []).append(r)
    return out


def _verdict(r: Artifact) -> str:
    return r.fields.get("Verdict", "").strip().lower()


def _review_problems(story: Artifact, revs: list[Artifact], seats: dict[str, list[str]]) -> list[str]:
    """Reviews come in id order, so the last one is the latest. A sign-off review records a release
    decision, not a review of the work. Independence is judged by seat (loop.seat_key)."""
    from .loop import seat_key
    indep = [r for r in revs if r.fields.get("Reviewer") and not r.signoffs()
             and seat_key(seats, r.fields["Reviewer"]) != seat_key(seats, r.fields.get("Author", ""))]
    if not indep:
        return [f"{story.id}: no review where Reviewer differs from Author in seat (a sign-off review does not count)"]
    if _verdict(indep[-1]) == "fail":
        return [f"{story.id}: the latest independent review {indep[-1].id} has Verdict fail"]
    if not any(_verdict(r) == "pass" for r in indep):
        return [f"{story.id}: no independent review with Verdict pass"]
    return []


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
        manual = [ac.n for ac in story.acs if ac.verified.startswith("manual:")]
        marked = verify.manual_marks(root, story.id) if manual else set()
        for n in manual:
            if n not in marked:
                out.append(f"{story.id}: AC{n} has a manual Verified line the ledger holds no mark for - "
                           f"a human runs `nu-sdlc verify mark {story.id} --ac {n} --by <name>` again")
    if rank >= _ORDER.index("Done"):
        has_open = bool(decisions.open_for(root, story.id)) if open_decisions is None else story.id in open_decisions
        if has_open:
            out.append(f"{story.id}: has open decisions - run `nu-sdlc decision list`")
        revs = reviews.get(story.id, []) if reviews is not None else reviews_for(root, story.id)
        from .loop import load_seats
        out += _review_problems(story, revs, load_seats(root))
        if story.tier in cfg["operator_signoff_for"]:
            if not any(r.signoffs() for r in revs):
                out.append(f"{story.id}: tier {story.tier} needs a review with 'Operator-Signoff: <name> <date>'")
    return out


def transition(root: Path, story_id: str, target: str, *, floor_checked: bool = False) -> list[str]:
    """`floor_checked`: the caller already held the release to the floor (`pr sync` after a merge of
    what `pr open` pushed); the move to Done then skips the floor, and every other condition holds."""
    story = find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; only stories transition")
    current = story.status
    if target != current and target not in ALLOWED.get(current, ()):
        allowed = ", ".join(ALLOWED.get(current, ())) or "none"
        return [f"{story_id}: {current} -> {target} is not an allowed move; from {current} the allowed targets "
                f"are: {allowed}"]
    errs = problems(root, story, target)
    if target == "Done" and current != "Done" and not floor_checked and branch.recorded_start(root, story_id):
        errs += floor.release_problems(root, story_id)   # AGENTS.md rule 9: the floor passed on this commit
    if errs:
        return errs
    set_field(story, "Status", target)
    return []


def completion(root: Path, epic_id: str | None = None) -> str:
    """The state of the repo, or of one epic, computed from the stories, reviews and decisions.
    DELIVERY_COMPLETE means every story is Done; it does not say a release happened."""
    cfg = load_config(root)
    stories = [s for s in load_all(root, "story") if epic_id is None or s.fields.get("Epic") == epic_id]
    open_ids = decisions.open_story_ids(root)
    if epic_id is not None:
        open_ids &= {epic_id, *(s.id for s in stories)}
    remaining = [s for s in stories if s.status != "Done"]
    if stories and not remaining and not open_ids:
        return DELIVERY_COMPLETE
    if remaining and all(s.status == "Blocked" for s in remaining):
        return BLOCKED
    if open_ids:
        return WAITING_FOR_HUMAN
    reviews = reviews_by_story(root)
    for s in remaining:
        unsigned = (s.status == "Verified" and (s.tier or cfg["tier_default"]) in cfg["operator_signoff_for"]
                    and not any(r.signoffs() for r in reviews.get(s.id, [])))
        if unsigned or s.fields.get("PR"):
            return WAITING_FOR_HUMAN
    return IN_PROGRESS
