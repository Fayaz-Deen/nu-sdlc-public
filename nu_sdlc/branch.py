"""`nu-sdlc branch start <US-id>`: put the working tree on the story's branch.

Creates the branch from the profile's base branch, or switches to it when it already exists
(an in-flight story from `nu-sdlc adopt` keeps its own branch; uncommitted in-flight work moves
onto a new branch from the current commit). Writes two header fields on the story: `Branch`,
and `Base-SHA`, the commit the story started from. The verify floor and the pull request
preview measure the story's diff from that commit.

A new branch starts from `origin/<base>` when that is ahead of the local base branch, after a
fetch that may fail without harm. The switch is refused when it would change a tracked state
folder: the pipeline's state must not depend on which branch is checked out.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import artifacts, gitio, memory, profile

STAGE = "10-implementation"
AGENT = "nu-sdlc"
_NO_BRANCH = ("", "<working-tree>")   # `adopt` marks uncommitted in-flight work this way
_START_NOTE = re.compile(r"^branch (\S+) from .*@([0-9a-f]{40,64})$")
# a second event at each start: the integration in force then (release.through_pr reads it)
INTEGRATION_NOTE = re.compile(r"^integration (pr|local) at branch start$")


def recorded_start(root: Path, story_id: str) -> tuple[str, str] | None:
    """(branch, start commit) as the last `branch start` logged them. The ledger is the record:
    the two header fields are text in a file, and the verify floor does not trust an edit of them."""
    for event in reversed(memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)):
        m = _START_NOTE.match(event["note"])
        if m and event["outcome"] == "info":
            return m.group(1), m.group(2)
    return None


def recorded_starts(root: Path) -> dict[str, tuple[str, str]]:
    """`recorded_start` of every story, from one read of the ledger."""
    latest: dict[str, tuple[str, str]] = {}
    for event in memory.read_events(root, stage=STAGE, agent=AGENT):
        m = _START_NOTE.match(event["note"])
        if m and event["outcome"] == "info" and event["artifact_id"]:
            latest[event["artifact_id"]] = (m.group(1), m.group(2))
    return latest


def owner(root: Path, branch_name: str | None) -> str | None:
    """The story whose last `branch start` recorded `branch_name`."""
    if not branch_name:
        return None
    return next((sid for sid, (name, _) in recorded_starts(root).items() if name == branch_name), None)


def started_first(root: Path) -> dict[str, int]:
    """Story id -> the position of its first `branch start` event: who started first."""
    order: dict[str, int] = {}
    for i, event in enumerate(memory.read_events(root, stage=STAGE, agent=AGENT)):
        if event["outcome"] == "info" and _START_NOTE.match(event["note"]):
            order.setdefault(event["artifact_id"], i)
    return order


def _start_point(root: Path, base: str) -> str:
    """`origin/<base>` when it holds commits the local base branch lacks, else the local branch."""
    remote = f"origin/{base}"
    if gitio.out(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}") is None:
        return base
    gitio.run(root, "fetch", "--quiet", "origin", base, timeout=30)   # offline: the last fetched state stands
    return base if gitio.is_ancestor(root, remote, of=base) else remote


def _name(story: artifacts.Artifact, pattern: str) -> str:
    try:
        return pattern.format(id=story.id, slug=artifacts._slug(story.title))
    except (KeyError, IndexError, AttributeError, ValueError) as e:
        raise SystemExit(f"branch_pattern {pattern!r} is not usable ({e}); it may hold {{id}} and {{slug}} only")


def start(root: Path, story_id: str) -> dict[str, Any]:
    root = Path(root)
    story = artifacts.find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; only a story has a branch")
    if gitio.head(root) is None:
        raise SystemExit("branch start needs a git repository with at least one commit")
    recorded = story.fields.get("Branch", "")
    in_place = recorded == "<working-tree>"       # uncommitted in-flight work: it moves with the switch
    uncommitted = [] if in_place else gitio.dirty(root)
    if uncommitted:
        raise SystemExit("the working tree is not clean; commit or remove these first: " + ", ".join(uncommitted[:10]))

    prof = profile.effective(root)
    base = prof["base_branch"]
    if not base:
        raise SystemExit("no base branch found; a human sets `base_branch` in the profile")
    name = recorded if recorded not in _NO_BRANCH and gitio.branch_exists(root, recorded) else _name(story, prof["branch_pattern"])

    created = not gitio.branch_exists(root, name)
    start_point = "HEAD" if in_place else _start_point(root, base)
    target = start_point if created else name
    if gitio.run(root, "diff", "--quiet", "HEAD", target, "--", artifacts.STATE_DIR)[0] == 1:
        raise SystemExit(f"the state folder {artifacts.STATE_DIR}/ is tracked and differs between this commit and {target}; "
                         "a switch would change the pipeline's state. Bring the two in line first, or keep the folder untracked")
    rc, _, err = gitio.run(root, "switch", "--no-track", "-c", name, target) if created else gitio.run(root, "switch", name)
    if rc != 0:
        raise SystemExit(f"git switch failed: {err.strip()}")
    earlier = recorded_start(root, story_id)            # a second call keeps the first start commit, whatever the field says
    base_sha = earlier[1] if earlier and earlier[0] == name else (
        gitio.head(root) if in_place else gitio.out(root, "merge-base", "HEAD", start_point))
    if not base_sha:
        raise SystemExit(f"{name} shares no commit with {base}; a human decides where this story starts")

    artifacts.set_field(story, "Branch", name)
    artifacts.set_field(story, "Base-SHA", base_sha)
    memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"branch {name} from {base}@{base_sha}")
    from . import verify
    verify.freeze(root, artifacts.find(root, story_id))      # the acceptance the planning stages wrote
    if not any(INTEGRATION_NOTE.match(e["note"]) for e in memory.read_events(root, stage=STAGE, agent=AGENT,
                                                                             artifact_id=story_id)):
        # the first start only: a later start must not rewrite the route the story began on
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"integration {prof['integration']} at branch start")
    return {"story": story_id, "branch": name, "base": base, "base_sha": base_sha, "created": created}
