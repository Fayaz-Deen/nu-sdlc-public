"""Status transitions with invariants. `nu-sdlc transition <id> <status>` is the only way status changes.

Draft -> Ready -> In Progress -> Verified -> Done, plus Blocked from anywhere but Done and back,
and Abandoned from Draft, Ready or Blocked: final, and a human's move only.
`ALLOWED` lists every move; any other is refused.

Invariants (each is also a gate check, so a hand-edited status is caught later):
  Ready        needs every AC to carry a Verify line, and, when config.security_review_required is
               true, for tier async-review or hard-gate a security review on record (AGENTS.md rule 3,
               reviews.security_problems): a security review file of the story or its epic that
               validates and is not `fail`; in a repository without `security_review_kind: "review"`
               also an `ok` event by nu-security-architect at 05-architecture, 09-planning, quick or
               hotfix. An open critical or high security finding blocks it.
  Verified     needs every AC passed (verify run, or a manual mark the ledger records), no open
               finding in the latest code review (the developer and QA fix loop), and every review
               file the CLI recorded for the story still there and unchanged
  Done         needs Verified's conditions, no open decision, the latest code review stamped by the
               CLI, validated and passing (reviews.done_problems; a story already Done keeps the
               older rule: an independent review by seat with Verdict pass and the latest not a
               fail), and for a tier listed in config.operator_signoff_for, a sign-off review line.
               The move also needs the reviews to be for the current commit (reviews.release_problems:
               a stale code review, or a missing or stale story-level security review).
               The move to Done also needs the verify floor on the current commit when
               `nu-sdlc branch start` ran for the story, and (release.done_problems) evidence for
               the current commit, no changed path outside its Blast-Radius, and the merge: with
               `integration: pr` only `pr sync` moves a story to Done; `local` needs the verified
               commit in the base branch. These are checked at the move only, so a story that is
               already Done never starts to fail the gate.
  In a git repository (one with a commit) the moves to In Progress, Verified and Done also need a
  recorded `nu-sdlc branch start`; a story already there without one is not a gate failure.

A Blocked story with an open decision of its own leaves Blocked only for Abandoned (a human) until a
human resolves the decision.

With `transition_records` (config.json; `nu-sdlc init` writes true) every move is logged under the
reserved name before the file is written, and the gate holds each story to that record
(`record_problem`): the moves start at Draft, follow each other, and end at the status in the file.
A move then starts from the recorded status only. A story already Done is judged by today's rules
on every gate run and shows its branch start, a floor pass and its merge
(release.completed_problems), and a shell criterion's `Verified:` line needs a recorded
`verify run` (verify.unrecorded_passes). This detects a status or a line written by another route.
It does not stop a process that writes the ledger itself: the records carry no secret.

`completion` is a computed, read-only state for the repo or an epic; nothing stores it.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import branch, decisions, floor, gitio, human, memory, release, verify
from . import reviews as review_checks          # `reviews` is the name of a parameter below
from .artifacts import Artifact, CLOSED, STATUSES, find, load_all, load_config, set_field, set_verified, today

SENT_BACK = "sent back, run verify again"   # the Verified: note of a shell criterion after Verified -> In Progress

_ORDER = ["Draft", "Ready", "In Progress", "Verified", "Done"]
ABANDONED = "Abandoned"

# Every move the CLI and the stage prompts make: 09 Ready, 10 In Progress, 11 Verified, 12 Done,
# `pr sync` back to In Progress on requested changes, `route` to Blocked, and a human unblocking
# or abandoning a story that no work has started on (or that `route` blocked).
# The same status again is no move and is allowed: a stage that runs again repeats its transition.
ALLOWED: dict[str, tuple[str, ...]] = {
    "Draft": ("Ready", "Blocked", ABANDONED),
    "Ready": ("In Progress", "Blocked", ABANDONED),
    "In Progress": ("Verified", "Blocked"),
    "Verified": ("Done", "In Progress", "Blocked"),
    "Blocked": ("Draft", "Ready", "In Progress", "Verified", ABANDONED),
    "Done": (),
    ABANDONED: (),
}

(NO_WORK, IN_PROGRESS, WAITING_FOR_HUMAN, BLOCKED, FAILED, DELIVERY_COMPLETE, RELEASE_READY, RELEASED,
 CANCELLED) = ("NO_WORK", "IN_PROGRESS", "WAITING_FOR_HUMAN", "BLOCKED", "FAILED", "DELIVERY_COMPLETE",
               "RELEASE_READY", "RELEASED", "CANCELLED")

_STARTED = ("In Progress", "Verified", "Done")   # the moves that need a recorded `branch start` in git

RECORD_AGENT = "nu-sdlc"                     # reserved: `nu-sdlc log` refuses it, so only `transition` writes a move
_MOVE = re.compile(r"^status (?P<old>[A-Za-z ]+) -> (?P<new>[A-Za-z ]+)$")


def recorded_moves(root: Path) -> dict[str, list[tuple[str, str]]]:
    """Story id -> the (from, to) of every move `transition` recorded, in order."""
    out: dict[str, list[tuple[str, str]]] = {}
    for e in memory.read_events(root, stage="loop", agent=RECORD_AGENT):
        if e["outcome"] == "info" and (m := _MOVE.match(e["note"])):
            out.setdefault(e["artifact_id"], []).append((m["old"], m["new"]))
    return out


def record_problem(story: Artifact, moves: list[tuple[str, str]]) -> str | None:
    """Why the story's status is not the one the CLI recorded, or None (config `transition_records`):
    the moves start at Draft, each starts where the one before ended and is an allowed move, and the
    last one ends at the status the file holds. A status written by another route has no such record."""
    at = "Draft"
    for old, new in moves:
        if old != at or new not in ALLOWED.get(old, ()):
            return (f"{story.id}: its recorded moves do not follow each other ({old} -> {new} after {at}): the "
                    "ledger was changed outside the CLI; a human looks at it")
        at = new
    if story.status != at:
        return (f"{story.id}: Status {story.status} is not what `nu-sdlc transition` last recorded ({at}): the file was "
                f"changed outside the CLI. Put {at} back, or make the move with `nu-sdlc transition {story.id} <status>`")
    return None


SECURITY_AGENT = "nu-security-architect"
SECURITY_STAGES = ("05-architecture", "09-planning", "quick", "hotfix")


def security_reviewed(root: Path) -> set[str]:
    """The stories and epics a security review is on record for: an `ok` event by nu-security-architect
    at a planning stage (AGENTS.md rule 3)."""
    return {e["artifact_id"] for e in memory.read_events(root, agent=SECURITY_AGENT)
            if e["outcome"] == "ok" and e["stage"] in SECURITY_STAGES and e["artifact_id"]}


def _subject(r: Artifact) -> str:
    return r.fields.get("Story") or r.fields.get("Epic", "")    # a security review of an epic's design names the epic


def reviews_for(root: Path, story_id: str) -> list[Artifact]:
    return [r for r in load_all(root, "review") if _subject(r) == story_id]


def reviews_by_story(root: Path) -> dict[str, list[Artifact]]:
    """Every review, grouped by its story (or by its epic for a design review), from one pass over reviews/."""
    out: dict[str, list[Artifact]] = {}
    for r in load_all(root, "review"):
        out.setdefault(_subject(r), []).append(r)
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
             open_decisions: set[str] | None = None,
             security: set[str] | None = None, cache: dict | None = None) -> list[str]:
    """Why `story` may not hold `target` (default: its current status). Empty = fine.

    A caller that checks many stories passes `reviews` (reviews_by_story), `open_decisions`
    (decisions.open_story_ids) and `security` (security_reviewed) so each file is read once,
    not once per story."""
    cfg = load_config(root)
    target = target or story.status
    out: list[str] = []
    cache = {} if cache is None else cache          # what the review checks read, once per call (review_facts)
    if target not in STATUSES:
        return [f"{story.id}: status {target!r} not in {STATUSES}"]
    if target in ("Blocked", "Draft", ABANDONED):
        return out
    rank = _ORDER.index(target)
    if rank >= _ORDER.index("Ready"):
        if not story.acs:
            out.append(f"{story.id}: no acceptance criteria")
        for ac in story.acs:
            if not ac.verify:
                out.append(f"{story.id}: AC{ac.n} has no Verify line")
    # In a repository without `transition_records`, a story already Done keeps the rules it was Done
    # under: the review checks are for every other status and for the move to Done, so an older Done
    # story never starts to fail the gate. With the records, Done is judged by today's rules every
    # time: the older rule let a status, a Verified line and a review written by hand pass as Done.
    recorded = bool(cfg.get("transition_records"))
    done_already = story.status == "Done" and target == "Done"
    settled = done_already and not recorded
    by_subject = reviews if reviews is not None else {story.id: reviews_for(root, story.id),
                                                      story.fields.get("Epic", ""): reviews_for(root, story.fields.get("Epic", ""))}
    revs = by_subject.get(story.id, [])
    if rank >= _ORDER.index("Ready"):
        if security is None and cfg.get("security_review_required"):
            security = security_reviewed(root)
        out += review_checks.security_problems(root, story, by_subject, security or set(), settled, cache)
    if rank >= _ORDER.index("Verified") and not settled:
        out += review_checks.verified_problems(root, story, revs, cache)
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
        if recorded:
            out += verify.unrecorded_passes(root, story, cache)
    if rank >= _ORDER.index("Done"):
        has_open = bool(decisions.open_for(root, story.id)) if open_decisions is None else story.id in open_decisions
        if has_open:
            out.append(f"{story.id}: has open decisions - run `nu-sdlc decision list`")
        if settled:
            from .loop import load_seats
            out += _review_problems(story, revs, load_seats(root))
        else:
            out += review_checks.done_problems(root, story, revs, cache)
        if story.tier in cfg["operator_signoff_for"]:
            if not any(r.signoffs() for r in revs):
                out.append(f"{story.id}: tier {story.tier} needs a review with 'Operator-Signoff: <name> <date>'")
    if done_already and recorded:
        out += release.completed_problems(root, story, cache)   # its branch, its floor pass, its merge
    return out


def transition(root: Path, story_id: str, target: str, *, floor_checked: bool = False,
               by: str | None = None) -> list[str]:
    """`floor_checked`: the caller already held the release to the floor (`pr sync` after a merge of
    what `pr open` pushed); the move to Done then skips the floor, and every other condition holds.
    A move to Abandoned is a human's: it asks for the passphrase at a terminal (`by`)."""
    story = find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; only stories transition")
    current = story.status
    if target != current and target not in ALLOWED.get(current, ()):
        allowed = ", ".join(ALLOWED.get(current, ())) or "none"
        return [f"{story_id}: {current} -> {target} is not an allowed move; from {current} the allowed targets "
                f"are: {allowed}"]
    if current == "Blocked" and target not in ("Blocked", ABANDONED) and (waiting := decisions.open_for(root, story_id)):
        # a route that ran out of attempts deferred the call to a human: only the answer, or abandoning, moves it
        return [f"{story_id}: Blocked with an open decision of its own ({', '.join(d['id'] for d in waiting)}); it "
                "leaves Blocked once a human resolves it (`nu-sdlc decision list`), or a human abandons it"]
    # with `transition_records` the move starts from the status the CLI last recorded. `at == target`
    # with another status in the file is a move cut short after its record: the same move again ends it
    recorded = bool(load_config(root).get("transition_records"))
    moves = recorded_moves(root).get(story_id, []) if recorded else []
    at = moves[-1][1] if moves else "Draft"
    if recorded and current != at and at != target:
        return [record_problem(story, moves) or f"{story_id}: its status is not the recorded one"]
    cache: dict = {}                                 # one read of the review records for the checks below
    errs = problems(root, story, target, cache=cache)
    if (target in _STARTED and target != current and gitio.head(root) is not None
            and not branch.recorded_start(root, story_id)):
        # in a git repository the story's work is on its own branch, or nothing can measure it
        errs.append(f"{story_id}: no branch is on record for it; run `nu-sdlc branch start {story_id}` first "
                    f"(the move to {target} needs it in a git repository)")
    if target == "Done" and current != "Done" and not floor_checked:
        if branch.recorded_start(root, story_id):
            errs += floor.release_problems(root, story_id)   # AGENTS.md rule 9: the floor passed on this commit
        errs += release.done_problems(root, story)           # evidence on this commit, its paths, the merge
        errs += review_checks.release_problems(root, story, cache)   # the reviews are for this commit (F-02)
    if errs:
        return errs
    nonce = None
    if target == ABANDONED and current != ABANDONED:
        by = human.default_name(root, by)
        nonce = human.authorize(root, "abandon", story_id, by,
                                detail=f"abandon {story_id} \"{human.show(story.title)}\" (now {current}); it never ships")
        story = find(root, story_id)                  # read again: the prompt may have waited
        if story.status != current:
            return [f"{story_id} moved to {story.status} while the passphrase was asked; nothing was changed"]
    if current == "Verified" and target == "In Progress":
        # the old evidence is for an old commit: Stage 11 runs `verify run` again. A manual mark stays (a human made it).
        # Lines first, status last: a stop in between leaves a Verified story with `no` lines, which the gate refuses.
        for ac in story.acs:
            if ac.verify and ac.verify.startswith("shell "):
                set_verified(story, ac.n, f"no ({today()}) - {SENT_BACK}")
    if recorded and target != current and at != target:
        # the record first: a stop before the file is written leaves a mismatch the gate names
        memory.log_event(root, "loop", RECORD_AGENT, story_id, "info", note=f"status {current} -> {target}")
    set_field(story, "Status", target)
    if nonce:   # who closed it, citing the authorization, as the other human-only acts do
        memory.log_event(root, "loop", "nu-sdlc", story_id, "info",
                         note=f"abandoned (was {current}) by {by} {human.cite(nonce)}")
    return []


def unmerged_done(root: Path, stories: list[Artifact] | None = None) -> list[str]:
    """Done stories with no merge evidence (release.merge_problem): older ones, or merged outside the
    pipeline. `status` lists them once; they do not fail the gate."""
    stories = load_all(root, "story") if stories is None else stories
    return [s.id for s in stories if s.status == "Done" and release.merge_problem(root, s)]


def evidence(root: Path) -> dict:
    """How much of the computed state was checked, and by what: the latest release gate on the base tip
    (a record; `gate --release` and `release record` run it again), and the human authorizations, whose
    check values only a passphrase checks (`human audit`, or a human's next action). Read-only."""
    base, tip = release.base_tip(root)
    rec = release.gate_record(root, tip)
    return {"base": base, "tip": tip,
            "release_gate": {"result": rec[0], "at": rec[1]} if rec else None,
            "authorizations": human.authorization_count(root),
            "last_keyed_check": human.last_keyed_check(root),
            "not_checkable_here": human.not_checkable_here(root)}


def trust_lines(root: Path) -> list[str]:
    """What `status` says about where its state comes from: records any process running as this user
    can write, the last release gate on the base tip, and what only a passphrase checks."""
    ev = evidence(root)
    out = ["trust: this state is computed from the files and the ledger; a process running as this user can "
           "write both, so it is evidence on record, not proof (README, \"Trust boundary\")"]
    where = f"{ev['base'] or '-'}@{(ev['tip'] or 'none')[:7]}"
    gate_rec = ev["release_gate"]
    out.append(f"trust: release gate on {where}: " + (
        f"{gate_rec['result']}, logged {gate_rec['at']} (`nu-sdlc gate --release` runs it again; `release record` "
        "always does)" if gate_rec else "not run on this commit; `nu-sdlc gate --release` runs it"))
    if ev["authorizations"]:
        out.append(f"trust: {ev['authorizations']} human authorization(s) on record; their check values are "
                   "checked only with the passphrase (`nu-sdlc human audit`); the checkpoint file says the last "
                   f"keyed check was {ev['last_keyed_check'] or 'never'}, and a process running as this user can "
                   "rewrite that file")
    if nonce := release.record_nonce(root, ev["tip"]):
        # audit S-5: the checkpoint has no secret, so "checked" is never shown as if it were verified
        when = ("after the last keyed check the checkpoint records" if not human.keyed_checked(root, nonce)
                else "inside the last keyed check the checkpoint records (that file is not proof either)")
        out.append(f"trust: the authorization of the release record of {where} lies {when}: RELEASED is what the "
                   "ledger says until `nu-sdlc human audit`, run now by every enrolled human, passes")
    out += [f"trust: {name} is enrolled, and this machine's human store holds no matching check value: an "
            "authorization by that name cannot be checked here" for name in ev["not_checkable_here"]]
    return out


def completion(root: Path, epic_id: str | None = None, *, paths_cache: dict | None = None) -> str:
    """The state of the repo, or of one epic, computed from evidence on record; nothing stores it.

    NO_WORK          no stories
    FAILED           delivered work is broken: the latest `verify base` or repo-wide release gate on
                     the base branch's current tip failed (with a Done story in scope)
    CANCELLED        every story Abandoned
    BLOCKED          nothing can move, and a story is Blocked or waits on a Blocked or Abandoned one
    WAITING_FOR_HUMAN  nothing can move without a human: nothing ready, no live claim, something
                     waits for a human (a decision, a sign-off, a pull request, a manual criterion,
                     a pause, a Done story whose merge is not on record)
    IN_PROGRESS      anything else: work can go on
    DELIVERY_COMPLETE  every story Done or Abandoned, at least one Done, no open decision, every
                     Done story with merge evidence
    RELEASE_READY    DELIVERY_COMPLETE, every hard-gate story signed, and the repo-wide release gate
                     passed on the base branch's current tip
    RELEASED         RELEASE_READY and a human's `release record` of that commit; a tag, local or on
                     a remote, is no record (anyone can make one).
    An Abandoned story's open decision holds nothing."""
    from . import loop      # loop imports this module
    cfg = load_config(root)
    stories = [s for s in load_all(root, "story") if epic_id is None or s.fields.get("Epic") == epic_id]
    if not stories:
        return NO_WORK
    done = [s for s in stories if s.status == "Done"]
    base, tip = release.base_tip(root)
    checks = release.base_checks(root, tip)
    if done and checks.get("latest") == "fail":
        return FAILED
    open_ids = decisions.open_story_ids(root) - {s.id for s in stories if s.status == ABANDONED}
    if epic_id is not None:
        open_ids &= {epic_id, *(s.id for s in stories)}
    remaining = [s for s in stories if s.status not in CLOSED]
    if not remaining and not done:
        return WAITING_FOR_HUMAN if open_ids else CANCELLED
    if not remaining:
        if open_ids or unmerged_done(root, done):
            return WAITING_FOR_HUMAN
        reviews = reviews_by_story(root)
        unsigned = [s for s in stories if s.status != ABANDONED and (s.tier or cfg["tier_default"]) in cfg["operator_signoff_for"]
                    and not any(r.signoffs() for r in reviews.get(s.id, []))]
        if unsigned or checks.get("gate") != "ok":
            return DELIVERY_COMPLETE
        return RELEASED if release.released(root, tip) else RELEASE_READY
    moves = loop.movable(root, {s.id for s in remaining}, paths_cache)
    if moves["ready"] or moves["claimed"]:
        return IN_PROGRESS
    if moves["blocked"]:
        return BLOCKED
    if moves["human"] or open_ids:
        return WAITING_FOR_HUMAN
    return IN_PROGRESS
