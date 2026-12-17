"""The gate: every invariant, one exit code. Runs before commit and in CI; `--release` before a tag.

Checks: file structure (a file under epics/, stories/ or reviews/ that cannot be parsed), index drift, tier monotonicity, status invariants for every story at its
current status, review independence, human authorizations (every human-only effect cites a matching,
recent authorization used once: human.problems), and the deterministic scan (agent tool-grant coverage,
hand-written state lines, secret patterns). With `transition_records` each story's status is the one
`transition` last recorded (status.record_problem), and a Done story is judged again by today's rules.

`--release` additionally re-checks the Verify: lines of stories that are Verified/Done, and requires
an operator sign-off on EVERY story whose tier needs one, regardless of status (an Abandoned story
excepted: it never ships) -- that is the gate for a product release or tag. The re-check never writes
a story file: it logs one event per story (release.py) and reports. It runs a story's commands only
where the checkout's commit holds the story's branch tip (a Done story also where it holds the base
branch's tip); elsewhere it reports "cannot re-verify". On a checkout with uncommitted changes it
runs nothing and logs nothing: the release gate checks a commit. The repo-wide form logs its own
result with the commit it ran on. An unknown `--story` id fails every form.

`--story <id>` judges one story: its own violations, the checks that are truly repo-wide (a file
that cannot be parsed, the decisions file, the index, the human authorizations, the scan) and the
violations of every Done story, since a false final state is everyone's. Other open stories'
violations are returned apart and do not fail it. A story that is not closed and whose
Blast-Radius covers the whole repository or starts with a wildcard is a violation. With `--release` it also needs,
for a story that is not Done yet, the verify floor on the story's current commit, evidence for that
commit, a change of its own on its branch and no measured path its Blast-Radius does not cover. `--check` reads instead of running: the latest release re-check
must have passed on the story's current commit; nothing runs and nothing is written.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import decisions, floor, gitio, human, index, inflight, interview, loop, memory, scan, status, tier, verify
from . import release as rel
from . import reviews as review_checks
from .artifacts import (CLOSED, KIND_DIRS, STATUSES, TIERS, depends_on as artifacts_depends, load_all, load_config,
                        state_root, unparsable)

_STORY_ID = re.compile(r"^(US-[0-9A-Z]{12}):")
_RADIUS_NOTE = "Blast-Radius set to "
_CREATED_NOTE = re.compile(r"^created tier=\S+ radius=(.*)$")


def record_created(root: Path, story) -> None:
    """Put a new story's tier and Blast-Radius (also an empty one) on the hash-chained record, so neither can
    be changed in the file without the gate seeing it: `radius_problem` here, `tier._chained_tiers`."""
    memory.log_event(root, "loop", floor.AGENT, story.id, "info",
                     note=f"created tier={story.tier} radius={story.fields.get('Blast-Radius', '')}")


def recorded_radii(root: Path) -> dict[str, str]:
    """Story id -> the Blast-Radius the CLI last recorded (`new story`, `adopt`, `nu-sdlc field`), from the
    hash-chained ledger under the reserved name (`nu-sdlc log` refuses it)."""
    out: dict[str, str] = {}
    for e in memory.read_events(root, stage="loop", agent=floor.AGENT):
        if not e["artifact_id"]:
            continue
        if e["note"].startswith(_RADIUS_NOTE):
            out[e["artifact_id"]] = e["note"][len(_RADIUS_NOTE):]
        elif (m := _CREATED_NOTE.match(e["note"])):
            out[e["artifact_id"]] = m[1]
    return out


def radius_problem(story, radii: dict[str, str]) -> str | None:
    """A Blast-Radius written into the story file by any route but the CLI: the release's path checks read
    the file, so a widened radius would let undeclared paths through. A story whose radius was never put
    on record (made before this check) is not judged."""
    want = radii.get(story.id)
    have = story.fields.get("Blast-Radius", "")
    if want is not None and have != want:
        return (f"{story.id}: Blast-Radius {have!r} is not the one on record ({want!r}); it changes only "
                f"through `nu-sdlc field {story.id} Blast-Radius ...`")
    return None


RESULT_STAGE = "gate"
RESULT_NOTE = re.compile(r"^gate (?P<scope>repo|release) (?P<word>ok|fail) violations=(?P<n>[0-9]+) "
                         r"problems=(?P<problems>[0-9a-f]{12}) commit=(?P<commit>[0-9a-f]*)$")


def record_result(root: Path, *, release: bool, errs: list[str]) -> bool:
    """Evidence (IG1): a repo-wide gate result under the reserved name, which `nu-sdlc log` refuses. Logged
    only when it differs from the last one of the same scope (result, count, the set of problems as a
    hash, the commit), so a gate run again on an unchanged repo adds nothing. The problem text is hashed,
    never copied: it can name paths and branches. A write that fails (a service-owned repo, read-only
    state) changes nothing about the gate's own answer. True when an event was written."""
    import hashlib
    scope = "release" if release else "repo"
    digest = hashlib.sha256("\n".join(sorted(errs)).encode("utf-8")).hexdigest()[:12]
    note = (f"gate {scope} {'fail' if errs else 'ok'} violations={len(errs)} problems={digest} "
            f"commit={gitio.head(root) or ''}")
    try:
        last = next((e["note"] for e in reversed(memory.read_events(root, stage=RESULT_STAGE))
                     if e.get("agent") == "nu-sdlc" and (m := RESULT_NOTE.match(e.get("note") or ""))
                     and m["scope"] == scope), None)
        if last == note:
            return False
        memory.log_event(root, RESULT_STAGE, "nu-sdlc", "", "info", note=note)
        return True
    except (OSError, SystemExit):
        return False


POLICY_NOTE = "policy check "        # S7: `record_policy`


def record_policy(root: Path) -> bool:
    """Evidence (S7, IG1): the verification policy check of a repo-wide gate, under the reserved name, stage
    `gate`: `policy check held|changed problems=<n> policy=<sha256[:12] of config.json's policy>`. `changed`
    when config.json is not the policy a human last recorded (profile.policy_problems). Logged only when it
    differs from the last one, as `record_result`; a write that fails changes nothing about the gate's
    answer. It shows the gate looked and what it found; a scripted weakening it misses leaves nothing, so
    the S7 contract also needs recorded canaries (IG4). True when an event was written."""
    from . import profile
    try:
        problems = profile.policy_problems(root)
        try:
            sha = profile.map_sha(profile.policy_map(profile._load(root)))[:12]
        except (ValueError, OSError):
            sha = "unreadable"
        note = f"{POLICY_NOTE}{'changed' if problems else 'held'} problems={len(problems)} policy={sha}"
        last = next((e["note"] for e in reversed(memory.read_events(root, stage=RESULT_STAGE))
                     if e.get("agent") == "nu-sdlc" and (e.get("note") or "").startswith(POLICY_NOTE)), None)
        if last == note:
            return False
        memory.log_event(root, RESULT_STAGE, "nu-sdlc", "", "info", note=note)
        return True
    except (OSError, SystemExit):
        return False


def run(root: Path, *, release: bool = False, story: str | None = None, check_only: bool = False) -> list[str]:
    """What fails: with `story`, that story's violations and the repo-wide ones only."""
    return check(root, release=release, story=story, check_only=check_only)[0]


def check(root: Path, *, release: bool = False, story: str | None = None,
          check_only: bool = False) -> tuple[list[str], list[str]]:
    """(failing, others): what fails this call, and, with `story`, the other stories' violations."""
    root = Path(root)
    cfg = load_config(root)
    repo = [f"{p.relative_to(state_root(root))}: cannot be parsed (not UTF-8, no `# <id>: <title>` heading, "
            f"or not the id of a {kind}) - a human fixes or removes it"
            for kind in KIND_DIRS for p in unparsable(root, kind)]
    per: dict[str, list[str]] = {}

    def add(sid: str, msg: str) -> None:
        per.setdefault(sid, []).append(msg)

    stories = load_all(root, "story")
    story_ids = {s.id for s in stories}
    epic_rows = load_all(root, "epic")
    epics = {e.id for e in epic_rows}
    # read reviews and decisions once: per-story reads made this quadratic (3 s at 400 stories)
    reviews = status.reviews_by_story(root)
    open_decisions = decisions.open_story_ids(root)
    security = status.security_reviewed(root) if cfg.get("security_review_required") else set()
    rcache: dict = {}                            # the review checks read the ledger and git once for all stories
    quick = {e.id for e in epic_rows if e.fields.get("Origin") == "quick"}
    fitting = {e for e in quick if interview.fits(root, e)}
    moves = status.recorded_moves(root)          # what `transition` recorded: a status is held to it
    if moves and not cfg.get("transition_records"):
        repo.append("config.json no longer sets `transition_records` and the ledger holds recorded moves: the key was "
                    "removed outside the CLI; a human puts `\"transition_records\": true` back")
    from . import profile
    repo.extend(profile.policy_problems(root))
    radii = recorded_radii(root)
    for s in stories:
        if cfg.get("transition_records") and (p := status.record_problem(s, moves.get(s.id, []))):
            add(s.id, p)
        if s.fields.get("Epic") in quick - fitting:
            add(s.id, f"{s.id}: its epic {s.fields['Epic']} is quick, and no fit check that holds is on record - "
                      f"`nu-sdlc fit {s.fields['Epic']} ...`, or the request goes through the full pipeline")
        if s.status not in STATUSES:
            add(s.id, f"{s.id}: Status {s.status!r} not in {STATUSES}")
        if (rp := radius_problem(s, radii)):
            add(s.id, rp)
        if s.tier and s.tier not in TIERS:
            add(s.id, f"{s.id}: Tier {s.tier!r} not in {TIERS}")
        if s.fields.get("Epic") not in epics:
            add(s.id, f"{s.id}: Epic {s.fields.get('Epic')!r} does not exist")
        for p in status.problems(root, s, reviews=reviews, open_decisions=open_decisions, security=security,
                                 cache=rcache):
            add(s.id, p)
    seats = loop.load_seats(root)
    for r in sorted((r for rs in reviews.values() for r in rs), key=lambda r: r.path):
        if r.fields.get("Kind"):
            continue                             # stamped: its seats come from the ledger (reviews.state)
        if loop.seat_key(seats, r.fields.get("Reviewer", "")) == loop.seat_key(seats, r.fields.get("Author", "")):
            msg = (f"{r.id}: Author {r.fields.get('Author')} and Reviewer {r.fields.get('Reviewer')} sit in the "
                   "same seat - a seat never reviews its own work")
            if r.fields.get("Story", "") in story_ids:
                add(r.fields["Story"], msg)
            else:
                repo.append(msg)                 # a review of no known story: everyone's

    repo += decisions.problems(root)
    for s in stories:
        for d in artifacts_depends(s):
            if d not in story_ids:
                add(s.id, f"{s.id}: Depends-On names unknown story {d}")
        if s.status not in CLOSED:              # a hand edit of the field is caught; a closed story is history
            for p in _radius_problems(s):
                add(s.id, p)
    repo += index.check(root)
    repo += memory.chain_problems(root)   # the ledger's hash chain is unbroken
    repo += inflight.interrupted_problems(root)   # files a crashed state-service request changed, not rolled back
    repo += rel.sbom_problems(root)        # a kept SBOM still matches the sha256 on record (S6)
    repo += human.problems(root)   # every human-only effect cites its authorization (no check value: `human audit`)
    clean = not repo and not any(per.values())
    for e in tier.check(root, write_ledger=clean and not check_only):
        m = _STORY_ID.match(e)
        if m:
            add(m.group(1), e)
        else:
            repo.append(e)
    repo += scan.run(root)
    repo += rel.release_paths(root)[1]          # an entry of `release_paths` that cannot be read is ignored
    if story is not None and story not in story_ids:
        repo.append(f"{story}: no such story")  # every form: a typo must never pass for a clean story

    if release:
        scope = stories if story is None else [s for s in stories if s.id == story]
        # the re-check judges a commit: a file the commit does not hold must not decide a criterion
        dirty = [] if check_only else gitio.dirty(root)
        if dirty:
            repo.append("the release gate checks a commit; commit or remove these first: " + ", ".join(dirty[:10]))
        for s in scope:
            errs = per.setdefault(s.id, [])     # this story's violations
            if s.status == status.ABANDONED:
                continue                         # never ships: no re-verify, no sign-off
            if s.status in ("Verified", "Done") and not dirty:
                errs += _recheck(root, s, story is not None, check_only)
                if s.status == "Done" and not check_only:
                    review_checks.log_release_review(root, s, rcache)   # V3, V5 evidence; the answer is done_problems'
                    rel.log_release_paths(root, s, rcache)   # A1 evidence: once per Done story and tip; no answer
            if story is not None and s.status != "Done":   # a Done story's floor and paths were checked at the move
                errs += floor.release_problems(root, s.id)   # AGENTS.md rule 9
                # A1 evidence only where the gate judges a commit: `--check` and a dirty tree write nothing
                errs += rel.coverage_problems(root, s) if check_only or dirty else rel.checked_coverage(root, s)
                errs += review_checks.done_problems(root, s, reviews.get(s.id, []), rcache)
                errs += review_checks.release_problems(root, s, rcache)   # a review of an older commit is stale (F-02)
            t = s.tier or cfg["tier_default"]
            if t in cfg["operator_signoff_for"]:
                if not any(r.signoffs() for r in reviews.get(s.id, [])):
                    errs.append(f"{s.id}: tier {t} ({s.status}) has no 'Operator-Signoff: <name> <date>' review - cannot release")
        if story is None and not check_only and not dirty:
            repo += _base_test_problems(root)
            rel.log_release_gate(root, ok=not repo and not any(per.values()))
    if story is None:
        return repo + [m for ms in per.values() for m in ms], []
    # another story's unfinished state is its own matter; a false final state (Done) is everyone's
    done = {s.id for s in stories if s.status == "Done"}
    failing = repo + [m for sid, ms in per.items() if sid == story or sid in done for m in ms]
    return failing, [m for sid, ms in per.items() if sid != story and sid not in done for m in ms]


def _base_test_problems(root: Path) -> list[str]:
    """The project's own test command on the base branch's tip, run by the repo-wide release gate: the
    stories' Verify lines alone do not show that the merged product works (a commit outside every story,
    or two stories that conflict, can break it). Off the base branch the gate records no tip, so nothing runs."""
    from . import profile
    prof = profile.effective(root)
    base = prof["base_branch"]
    if not base or gitio.current_branch(root) != base:
        return []
    if "test" not in prof["commands"]:
        return ["the release gate runs the project's test command on the base branch, and none is set: a human "
                "sets `commands.test` in the profile (or switches it off with null to release without one)"]
    if prof["commands"]["test"] is None:
        return []                                # a human switched the test command off with the passphrase
    rep = verify.run_base(root)                  # logs `verify base ok|fail commit=<tip>`
    if rep["ok"]:
        return []
    return [f"the project's test command fails on {base} at {(rep['commit'] or '')[:7]}: "
            + " | ".join(rep["tail"])[:300]]


def _radius_problems(s) -> list[str]:
    from . import paths
    out = []
    for e in paths.declared(s):
        try:
            if paths.too_wide(e):
                out.append(f"{s.id}: its Blast-Radius entry {e!r} covers the whole repository or starts with a "
                           f"wildcard - `nu-architect` names the folders or files with `nu-sdlc field {s.id} "
                           "Blast-Radius <paths>`")
        except ValueError as x:
            out.append(f"{s.id}: its Blast-Radius entry {e!r} cannot be read ({x}) - `nu-architect` sets it again "
                       f"with `nu-sdlc field {s.id} Blast-Radius <paths>`")
    return out


def _recheck(root: Path, s, one: bool, check_only: bool) -> list[str]:
    """The release re-check of one Verified or Done story. `check_only`: read the recorded result."""
    if check_only:
        p = rel.reverify_problem(root, s)
        return [p] if p else []
    where = rel.where_problem(root, s)
    if where:
        return [where]                       # the story's code is not in this checkout: nothing runs
    rep = verify.run_story(root, s, write=False)
    rel.log_reverify(root, s.id, rep)
    if not rep["all_pass"]:
        return [f"{s.id}: release re-verify failed on AC {', '.join(str(x['ac']) for x in rep['results'] if not x['pass'])}"]
    p = rel.evidence_problem(root, s) if one and s.status != "Done" else None   # a Done story's: at the move
    return [p] if p else []
