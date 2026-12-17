"""What the release checks read from git and the ledger: where a story's code is, whether its
evidence is for its current commit, the release re-check's events, the paths a story changed
outside its Blast-Radius, merge evidence for Done, the base branch's checks (`verify base`, the
repo-wide release gate) and the human's release record. Nothing here is stored apart from ledger
events written under the reserved name.

A release re-check (`gate --release`) never writes a story file. It logs one event per story under
the reserved agent name, stage 12-release: `fail` with `release re-verify failed AC <n> commit=<sha>`,
or `info` with `release re-verify ok commit=<sha>`, each followed by `floor=<ok|fail|none>
same=<yes|no>` (the story's last floor verdict, and whether it ran on that commit; IG3). `nu-sdlc log`
refuses the reserved name, so an agent cannot write one.

Evidence is current for the story's tip T when its commit C is T, or one of C and T is an ancestor
of the other and only `release_paths` differ between them (repo-relative files, folders or globs).

What stays open: the path checks catch a branch with nothing of its own; they do not prove that a
story's work is on its branch. One small change on the branch plus the real work written to the base
branch outside the pipeline still gets through, and so does a story's branch merged into the base
branch by hand before it was finished (the paths of the early part are no longer measured). Both are
writes to the base branch outside the pipeline, which git cannot tell from a human's; the guard's
merge rule is a seatbelt, and `verify base` and the repo-wide release gate still run on the result.
`.claude/` and the state folder are never measured.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from pathlib import Path

from . import branch, gitio, memory
from .artifacts import Artifact, load_config

STAGE = "12-release"
AGENT = "nu-sdlc"
_REVERIFY = re.compile(r"^release re-verify (?:ok|failed AC [0-9, ]+) commit=([0-9a-f]{40,64})"
                       r"(?: floor=(?:ok|fail|none) same=(?:yes|no))?$")
_STAMP_COMMIT = re.compile(r"@([0-9a-f]{7,64})\)")


def story_tip(root: Path, story: Artifact) -> str | None:
    """The commit that holds the story's code now: its branch tip when `branch start` recorded a
    branch that still exists, else the checkout's commit."""
    start = branch.recorded_start(root, story.id)
    if start:
        tip = gitio.branch_tip(root, start[0])
        if tip:
            return tip
    return gitio.head(root)


def where_problem(root: Path, story: Artifact) -> str | None:
    """Why the story's Verify lines cannot run in this checkout, or None: the checkout's commit must
    hold the story's branch tip, or the check would judge code that is not the story's. A Done story
    may also be re-checked where the checkout holds the base branch's tip: a squash or rebase merge
    on the host never brings its local branch tip into the base branch. A Done story whose branch is
    gone is re-checked only there."""
    start = branch.recorded_start(root, story.id)
    if not start:
        return None
    head = gitio.head(root)
    tip = gitio.branch_tip(root, start[0])
    if story.status == "Done" and head:
        _, base = base_tip(root)
        if base and gitio.is_ancestor(root, base, head):
            return None
    if tip is None:
        return (f"cannot re-verify {story.id} here: its branch {start[0]} is gone"
                + (" and the checkout does not hold the base branch's tip" if story.status == "Done" else ""))
    if head is None or not gitio.is_ancestor(root, tip, head):
        return (f"cannot re-verify {story.id} here: the checkout is on {(head or 'no commit')[:7]}, "
                f"the story's code is on {start[0]}")
    return None


def log_reverify(root: Path, story_id: str, report: dict) -> None:
    """IG3: the note carries the story's last floor verdict and whether it ran on this same commit
    (`floor=ok|fail|none same=yes|no`), so a floor pass followed by a failed re-verify on that very
    commit (Verified evidence that did not hold) is one event a selector can count."""
    from . import floor
    commit = gitio.head(root) or ""
    last = floor.last_result(root, story_id)
    joined = f" floor={last[0] if last else 'none'} same={'yes' if last and last[1] == commit else 'no'}"
    if report["all_pass"]:
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"release re-verify ok commit={commit}{joined}")
    else:
        failed = ", ".join(str(x["ac"]) for x in report["results"] if not x["pass"])
        memory.log_event(root, STAGE, AGENT, story_id, "fail",
                         note=f"release re-verify failed AC {failed} commit={commit}{joined}")


def last_reverify(root: Path, story_id: str) -> tuple[bool, str] | None:
    """(passed, commit) of the story's latest release re-check, or None."""
    for e in reversed(memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)):
        m = _REVERIFY.match(e["note"])
        if m:
            return e["outcome"] == "info", m.group(1)
    return None


def _resolve(root: Path, sha: str) -> str | None:
    return gitio.out(root, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")


def release_paths(root: Path) -> tuple[list[str], list[str]]:
    """(usable entries of `release_paths`, problems): an entry that cannot be normalised is left out
    and reported by the gate."""
    from . import paths as entries
    usable, bad = [], []
    for raw in load_config(root).get("release_paths") or []:
        try:
            entry = entries.normalise(str(raw))
        except ValueError as e:
            bad.append(f"config.json: release_paths entry {raw!r} is ignored: {e}")
            continue
        if not entry.replace("*", ""):          # `.`, `*`, `**`: it would exempt every file
            bad.append(f"config.json: release_paths entry {raw!r} is ignored: it would exempt every file; "
                       "name the documentation files or folders")
        else:
            usable.append(entry)
    return usable, bad


def is_release_path(path: str, usable: list[str]) -> bool:
    """A repo-relative folder or glob of `release_paths` covers it (paths.release_covers: `*` stays in
    one segment); a `docs` segment deeper in a path or a `CHANGELOG` prefix of a code folder is code."""
    from . import paths as entries
    return any(entries.release_covers(e, path) for e in usable)


def current(root: Path, commit: str | None, tip: str | None) -> bool:
    """Evidence on `commit` still holds for `tip`: the same commit, or one is an ancestor of the other
    and every path that differs between them is a release path. A commit that holds the tip plus a
    code change is not evidence for the tip."""
    if not commit or not tip:
        return False
    if commit == tip:
        return True
    if not (gitio.is_ancestor(root, commit, tip) or gitio.is_ancestor(root, tip, commit)):
        return False
    raw = gitio.out(root, "diff", "-z", "--name-only", "--no-renames", commit, tip)
    if raw is None:
        return False
    usable, _ = release_paths(root)
    return all(is_release_path(p, usable) for p in raw.split("\0") if p)


def reverify_problem(root: Path, story: Artifact) -> str | None:
    """Why the release gate has not passed for the story's current commit (the latest re-check must
    be a pass on it), or None. Read-only: what `gate --release --story <id> --check` asks."""
    tip = story_tip(root, story)
    last = last_reverify(root, story.id)
    if last is None or not current(root, last[1], tip):
        return (f"{story.id}: the release gate has not passed for the story's current commit "
                f"{(tip or 'none')[:7]} - run `nu-sdlc gate --release --story {story.id}` on the story's branch")
    if not last[0]:
        return f"{story.id}: the release re-verify failed on {last[1][:7]} - route it: `nu-sdlc route 12-release {story.id}`"
    return None


def reverify_failed_on_tip(root: Path, story: Artifact) -> bool:
    last = last_reverify(root, story.id)
    return last is not None and not last[0] and current(root, last[1], story_tip(root, story))


def _declared(story: Artifact) -> list[str]:
    from . import paths as entries
    return [entries.normalise(e) for e in entries.declared(story)]


def _uncovered(root: Path, story: Artifact, found: set[str]) -> list[str]:
    """Measured paths the Blast-Radius does not cover. Release paths and test files (added, changed
    or deleted: the floor's test guard answers a deleted test or a skip marker) need no declaration."""
    from . import paths as entries
    from .floor import is_test_file
    usable, _ = release_paths(root)
    exempt = {p for p in found if is_release_path(p, usable) or is_test_file(p)}
    return entries.uncovered(_declared(story), found - exempt, fold=gitio.ignorecase(root))


def undeclared(root: Path, story: Artifact) -> tuple[list[str] | None, str]:
    """(measured paths the story's Blast-Radius does not cover, or None, and why it cannot be measured)."""
    found, why, _ = gitio.measure(root, story)
    if found is None:
        return None, why
    try:
        return _uncovered(root, story, found), ""
    except ValueError as e:
        return None, f"its Blast-Radius cannot be compared ({e})"


def _nothing_of_its_own(root: Path, story: Artifact, found: set[str]) -> bool:
    """The branch holds no change, or only release paths while the story declares more than release
    paths (a documentation story may change documentation only)."""
    usable, _ = release_paths(root)
    if any(not is_release_path(p, usable) for p in found):
        return False
    declared = _declared(story)
    return not found or not declared or not all(is_release_path(e.rstrip("/"), usable) for e in declared)


def coverage_problems(root: Path, story: Artifact) -> list[str]:
    """Why the story may not be released for its paths: nothing of its own on its branch, a changed
    path outside its Blast-Radius, or paths that cannot be measured. A story with no recorded
    `branch start` has no measured paths.

    What this does not prove: that the story's work is on its branch. It catches a branch with
    nothing of its own. One small change on the branch plus the real work written to the base branch
    outside the pipeline still gets through, and so does a story's branch merged into the base branch
    by hand before it was finished (the paths of the early part are no longer measured). Both are
    writes to the base branch outside the pipeline; the guard's merge rule is a seatbelt for them,
    and `verify base` and the repo-wide release gate still run on the result."""
    if branch.recorded_start(root, story.id) is None:
        return []
    config = []
    if changed := gitio.agent_config_changes(root, story):   # audit R-2: unmeasured, so asked for here
        shown = ", ".join(changed[:5]) + (" ..." if len(changed) > 5 else "")
        config = [f"{story.id}: changes the agent configuration ({shown}) - hooks, agents, skills and the installed "
                  "principles change only through `nu-sdlc install`, run by a human on the base branch, never in a "
                  "story; the story's branch drops these changes"]
    return config + _path_problems(root, story)


def _path_problems(root: Path, story: Artifact) -> list[str]:
    return _path_verdict(root, story)[0]


def _path_verdict(root: Path, story: Artifact) -> tuple[list[str], str]:
    """(problems, reason): reason is `none`, `empty` (nothing of its own on its branch), `unmeasured` or
    `undeclared` (a changed path outside its Blast-Radius)."""
    found, why, _ = gitio.measure(root, story)
    try:
        if found is not None and _nothing_of_its_own(root, story, found):
            return [f"{story.id}: the story's branch holds no change of its own - its work is not on its branch; "
                    "a human abandons a story that needs no change"], "empty"
    except ValueError:
        pass                                   # an unreadable Blast-Radius: reported below
    out, why = undeclared(root, story)
    if out is None:
        return [f"{story.id}: the paths it changed cannot be measured ({why}) - its branch and worktree are put back "
                "where `nu-sdlc branch start` left them before it is released"], "unmeasured"
    if out:
        shown = ", ".join(out[:10]) + (" ..." if len(out) > 10 else "")
        return [f"{story.id}: changed outside its Blast-Radius: {shown} - `nu-architect` widens it with "
                f"`nu-sdlc field {story.id} Blast-Radius <paths>` when the change belongs to the story"], "undeclared"
    return [], "none"


# Evidence (A1): the release-time path check of one story, under the reserved name, stage 12-release:
#   release paths ok story=<id> done=<yes|no> commit=<tip>
#   release paths refused reason=<config|empty|unmeasured|undeclared> story=<id> done=<yes|no> commit=<tip>
# One event per story per decision: `done=no` at each decision that rests on the check (the move to Done,
# `gate --release --story` of a story not yet Done); `done=yes` once per Done story and tip, the first time a
# repo-wide (or story) release gate judges it again (evidence only: a Done story's paths were checked at the
# move, and `pr sync` moves to Done without this check). `done=yes` with `reason=undeclared`, `empty` or
# `config` is a Done story whose paths the check refuses: an escape. `nu-sdlc log` refuses the prefix.
PATHS_NOTE = "release paths"
PATHS_REASONS = ("config", "empty", "unmeasured", "undeclared")
_PATHS_DONE = re.compile(r"^release paths (?:ok|refused reason=\S+) story=(\S+) done=yes commit=(\S+)$")


def checked_coverage(root: Path, story: Artifact) -> list[str]:
    """`coverage_problems` at a decision that rests on it, plus its verdict as evidence (best effort: the
    answer stands either way)."""
    problems = coverage_problems(root, story)
    log_release_paths(root, story)
    return problems


def log_release_paths(root: Path, story: Artifact, cache: dict | None = None) -> None:
    """One A1 verdict on the story's measured paths; nothing for a story with no recorded `branch start`
    (it has no measured paths). A Done story is judged once per tip: a later gate on the same tip writes
    nothing, so repeated release gates do not multiply one story's opportunity."""
    with contextlib.suppress(Exception, SystemExit):
        if branch.recorded_start(root, story.id) is None:
            return
        done = story.status == "Done"
        tip = story_tip(root, story) or "-"
        if done and (story.id, tip) in _shared(cache, "paths_judged", lambda: _judged_done(root)):
            return
        reason = "config" if gitio.agent_config_changes(root, story) else _path_verdict(root, story)[1]
        tail = f"story={story.id} done={'yes' if done else 'no'} commit={tip}"
        word = "ok" if reason == "none" else f"refused reason={reason}"
        # `info` either way: evidence does not move the story, so `next` still sees what it waits for
        memory.log_event(root, STAGE, AGENT, story.id, "info", note=f"{PATHS_NOTE} {word} {tail}")
        if done and cache is not None:
            cache["paths_judged"].add((story.id, tip))


def _judged_done(root: Path) -> set[tuple[str, str]]:
    """(story, tip) of every `done=yes` path verdict on record under the reserved name."""
    return {(m[1], m[2]) for e in memory.read_events(root, stage=STAGE)
            if e["agent"] == AGENT and (m := _PATHS_DONE.match(e["note"] or ""))}


def log_release_gate(root: Path, *, ok: bool) -> None:
    """The repo-wide `gate --release` result with the commit it ran on: RELEASE_READY and FAILED read it.
    `released=yes` when a human already recorded that commit as released (IG3, D1 evidence): a released
    commit that fails its own release gate later is a gate escape, in one event."""
    commit = gitio.head(root) or ""
    memory.log_event(root, STAGE, AGENT, "", "info" if ok else "fail",
                     note=f"release gate {'ok' if ok else 'fail'} commit={commit} "
                          f"released={'yes' if released(root, commit) else 'no'}")


# Evidence (D1): each `release record` decision, under the reserved name (the record itself is the human's):
#   release record ok <tag> commit=<sha> gate=ok gate_at=<time of the release gate it relied on>
#   release record refused reason=<tag|branch|gate|moved|state|evals|auth> commit=<sha or ->
# A refusal is the gate working; `nu-sdlc log` refuses both prefixes under any name.
RECORD_OK_NOTE = "release record ok"
RECORD_REFUSED_NOTE = "release record refused"
RECORD_REFUSAL_REASONS = ("tag", "branch", "gate", "moved", "state", "evals", "auth")


def _record_refused(root: Path, reason: str, tip: str | None) -> None:
    """Best effort and bounded (memory.log_refusal): the refusal stands whether or not it is recorded."""
    memory.log_refusal(root, STAGE, "", f"{RECORD_REFUSED_NOTE} reason={reason} commit={tip or '-'}",
                       key=f"{RECORD_REFUSED_NOTE} reason={reason} ")


# ---------- merge evidence ----------

_MERGED = re.compile(r"^merged https://")        # pr.sync logs `merged <url>` once it moved the story to Done


def _shared(cache: dict | None, key: str, make):
    """One value per call's cache: the gate asks the same of every Done story. Without a cache, made each time."""
    if cache is None:
        return make()
    if key not in cache:
        cache[key] = make()
    return cache[key]


def _floor_results(root: Path) -> dict[str, tuple[str, str]]:
    """Story id -> (ok | fail, commit) of its last verify floor run (floor.last_result, for every story at once)."""
    out: dict[str, tuple[str, str]] = {}
    for e in memory.read_events(root, stage="11-verification", agent=AGENT):
        m = re.match(r"^floor (ok|fail) commit=([0-9a-f]+)", e["note"])
        if m and e["outcome"] == "info":
            out[e["artifact_id"]] = (m.group(1), m.group(2))
    return out


def verified_commit(root: Path, story: Artifact, cache: dict | None = None) -> str | None:
    """The commit the story's evidence is for: its last floor pass when it has a recorded branch (an
    older story with no floor: its branch tip), else the commit its shell evidence names."""
    start = _shared(cache, "starts", lambda: branch.recorded_starts(root)).get(story.id)
    if start:
        last = _shared(cache, "floors", lambda: _floor_results(root)).get(story.id)
        return last[1] if last and last[0] == "ok" else gitio.branch_tip(root, start[0])
    for ac in story.acs:
        m = _STAMP_COMMIT.search(ac.verified) if (ac.verify or "").startswith("shell ") else None
        if m and (c := _resolve(root, m.group(1))):
            return c
    return None


def through_pr(root: Path, story: Artifact, integration: str, events: list | None = None) -> bool:
    """The story is merged through a pull request: the repo's `integration` is `pr`; or a pull request
    is on record for it (its `PR` field, or the event `pr open` logs with the human's authorization);
    or its first `branch start` recorded `pr` and no human has set `integration` in the profile since. Whatever the git remote says now:
    an edit of the remote turns `pr` into `local`, and must not turn a pull request into a local merge."""
    if integration == "pr" or story.fields.get("PR"):
        return True
    started_pr, seen_start = False, False
    for e in (memory.read_events(root) if events is None else events):
        if e["artifact_id"] == story.id and _pull_request_opened(root, e):
            return True
        if (e["artifact_id"] == story.id and e["agent"] == AGENT and not seen_start
                and (m := branch.INTEGRATION_NOTE.match(e["note"]))):
            started_pr, seen_start = m.group(1) == "pr", True       # the first start's route
        elif started_pr and e["stage"] == "profile" and _human_set_integration(root, e["note"]):
            started_pr = False                 # a human chose since: the profile's value wins
    return started_pr


def _pull_request_opened(root: Path, e: dict) -> bool:
    """The event `pr open` writes, read with the gate's own function (human.human_record) and
    counted only when it cites the human's authorization for that story: a look-alike an agent
    logs never puts a story on the pull-request route."""
    from . import human
    rec = human.human_record(e["stage"], e["outcome"], e["note"], e["artifact_id"])
    if not rec or rec[1] != "pr-open":
        return False
    m = re.search(r"\bauth=([0-9a-f]{16})\b", e["note"])
    return bool(m) and human.cited_problem(root, m.group(1), "pr-open", e["artifact_id"]) is None


_PROFILE_INTEGRATION = re.compile(r'^profile set (?P<scope>integration="[a-z]+")(?: policy=\S+)? auth=(?P<nonce>[0-9a-f]{16})$')


def _human_set_integration(root: Path, note: str) -> bool:
    from . import human
    m = _PROFILE_INTEGRATION.match(note)
    return bool(m) and human.cited_problem(root, m["nonce"], "profile-set", m["scope"]) is None


def merge_problem(root: Path, story: Artifact, cache: dict | None = None) -> str | None:
    """Why the story has no merge evidence, or None. Through a pull request (`through_pr`): `pr sync`
    saw it merged. `local`: the verified commit is in the base branch. A story with no recorded branch
    and no commit named in its evidence (no git, or manual criteria only) has nothing on record to merge."""
    from . import profile
    prof = _shared(cache, "profile", lambda: profile.effective(root))
    events = _shared(cache, "events", lambda: memory.read_events(root))
    if through_pr(root, story, prof["integration"], events):
        if any(e["stage"] == STAGE and e["agent"] == AGENT and e["artifact_id"] == story.id and e["outcome"] == "ok"
               and _MERGED.match(e["note"]) for e in events):
            return None
        return f"{story.id}: no merge on record - with pull requests it is Done when `nu-sdlc pr sync {story.id}` sees the merge"
    if not _shared(cache, "git", lambda: gitio.head(root) is not None):
        return None
    commit = verified_commit(root, story, cache)
    if commit is None:
        if story.id not in _shared(cache, "starts", lambda: branch.recorded_starts(root)):
            return None
        return f"{story.id}: its branch is gone and no verify floor passed: no commit to look for in the base branch"
    base = prof["base_branch"]
    if not base or not gitio.branch_exists(root, base):
        return f"{story.id}: no base branch to look for its commit in; a human sets `base_branch` in the profile"
    if gitio.is_ancestor(root, commit, f"refs/heads/{base}"):
        return None
    return (f"{story.id}: its verified commit {commit[:7]} is not in {base} - `nu-integrator` merges the story's "
            "branch first, then the story moves to Done")


_FLOOR_OK = re.compile(r"^floor ok commit=[0-9a-f]+")


def completed_problems(root: Path, story: Artifact, cache: dict | None = None) -> list[str]:
    """What a Done story still shows on every gate run (config `transition_records`): in a git
    repository a recorded `branch start` and a verify floor pass (its work was done and checked on a
    branch), and the merge. `cache` shares one read of the ledger across the stories of one call.
    Outside git there is no commit to look for."""
    cache = {} if cache is None else cache
    if "git" not in cache:
        cache["git"] = gitio.head(root) is not None
    if not cache["git"]:
        return []
    _shared(cache, "starts", lambda: branch.recorded_starts(root))
    _shared(cache, "floor_ok", lambda: {e["artifact_id"] for e in memory.read_events(root, stage="11-verification", agent=AGENT)
                                        if e["outcome"] == "info" and _FLOOR_OK.match(e["note"])})
    if story.id not in cache["starts"]:
        return [f"{story.id}: Done with no `nu-sdlc branch start` on record: nothing shows its work was done on a branch"]
    if story.id not in cache["floor_ok"]:
        return [f"{story.id}: Done with no verify floor pass on record: nothing shows its work was checked"]
    p = merge_problem(root, story, cache)
    return [p] if p else []


def done_problems(root: Path, story: Artifact) -> list[str]:
    """What the move to Done needs beyond `status.problems`, on top of the floor: never outside
    `pr sync` with pull requests; evidence for the current commit; no undeclared path; the merge."""
    from . import profile
    if through_pr(root, story, profile.effective(root)["integration"]):
        return [f"{story.id}: with a pull request a story is Done only through `nu-sdlc pr sync {story.id}`, "
                "which sees the merge"]
    out = [p for p in (evidence_problem(root, story),) if p]
    out += checked_coverage(root, story)       # A1 evidence: the move to Done is a release-time path check
    out += [p for p in (merge_problem(root, story),) if p]
    return out


# ---------- the base branch: verify base, the repo-wide gate, the release record ----------

_BASE_CHECK = re.compile(r"^(verify base|release gate) (ok|fail) commit=([0-9a-f]+)")
_RECORD = re.compile(r"^release recorded (?P<tag>\S+) commit=(?P<commit>[0-9a-f]{40,64}) auth=(?P<nonce>[0-9a-f]{16})$")
_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
RECORD_NOTE = "release recorded"


def base_tip(root: Path) -> tuple[str | None, str | None]:
    from . import profile
    base = profile.effective(root)["base_branch"]
    return base, (gitio.branch_tip(root, base) if base else None)


def base_checks(root: Path, tip: str | None) -> dict[str, str]:
    """On the base tip `tip`: {'latest': ok|fail of the latest `verify base` or repo-wide gate, 'gate':
    ok|fail of the latest repo-wide gate}; a key is missing when nothing ran on that commit."""
    out: dict[str, str] = {}
    if not tip:
        return out
    for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=""):
        m = _BASE_CHECK.match(e["note"])
        if m and m.group(3) == tip:
            out["latest"] = m.group(2)
            if m.group(1) == "release gate":
                out["gate"] = m.group(2)
    return out


def gate_record(root: Path, tip: str | None) -> tuple[str, str] | None:
    """(ok | fail, time) of the latest repo-wide release gate logged on `tip`, or None: what RELEASE_READY
    reads. A record, not a recomputation: `gate --release` and `release record` run the checks again."""
    found = None
    if tip:
        for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=""):
            m = _BASE_CHECK.match(e["note"])
            if m and m.group(1) == "release gate" and m.group(3) == tip:
                found = (m.group(2), e["ts"])
    return found


def record_nonce(root: Path, tip: str | None) -> str | None:
    """The authorization the latest release record of `tip` that `released` counts cites, or None."""
    from . import human
    found = None
    for e in memory.read_events(root, stage=STAGE) if tip else []:
        m = _RECORD.match(e["note"])
        if m and m["commit"] == tip and human.cited_problem(root, m["nonce"], "release-record", f"{m['tag']}@{tip}") is None:
            found = m["nonce"]
    return found


def released(root: Path, tip: str | None) -> bool:
    """A release of `tip` on record: a human's `release record` for that commit, whose authorization
    is in the ledger. Nothing else counts: a tag, local or on a remote, can be made by anyone."""
    from . import human
    if not tip:
        return False
    for e in memory.read_events(root, stage=STAGE):
        m = _RECORD.match(e["note"])
        if m and m["commit"] == tip and human.cited_problem(root, m["nonce"], "release-record",
                                                            f"{m['tag']}@{tip}") is None:
            return True
    return False


def _recheck_before_record(root: Path, base: str | None, tip: str | None) -> None:
    """The release gate runs again here, on the base tip, before the human is asked: a `release gate ok`
    already in the ledger is a record any process running as the user can write, and the human must
    authorize what was just checked. Refuses unless the checkout is the clean base branch at its tip."""
    from . import gate
    if not base or not tip:
        raise SystemExit("no base branch with a commit; a human sets `base_branch` in the profile; nothing was recorded")
    if gitio.current_branch(root) != base or gitio.head(root) != tip:
        raise SystemExit(f"release record checks the commit it records: run it on {base} at its tip "
                         f"({tip[:7]}); nothing was recorded")
    errs = gate.run(root, release=True)          # re-runs every Verify line, logs `release gate <ok|fail> commit=<tip>`
    if errs:
        raise SystemExit(f"the release gate, run again on {base} at {tip[:7]}, fails ({len(errs)} violation(s)): "
                         + "; ".join(errs[:5]) + ("; ..." if len(errs) > 5 else "") + "; nothing was recorded")


_SNAPSHOT_FILES = ("config.json", "decisions.jsonl", "stage-registry.json", "paused.json", "baseline.json")
# the CLI's other state: a quick epic's fit and the interview answers, the accepted plans, the pull
# request records (audit R-5); every file in them, at any depth
_SNAPSHOT_TREES = ("interviews", "plans", "pr")


def _snapshot(root: Path, tip: str | None) -> dict[str, str]:
    """What a release record stands on, as hashes: the base tip and the checkout's commit, every epic,
    story and review file, config.json (the profile, release paths, sign-off tiers), the decisions,
    the stage registry, a pause, the baseline, the interviews, plans and pull request records. A file
    outside the state folder is no part of it: the release is of a commit."""
    from .artifacts import state_root
    sr = state_root(root)
    out = {"the base branch's tip": tip or "", "the checkout's commit": gitio.head(root) or ""}
    for sub in ("epics", "stories", "reviews"):
        for f in sorted((sr / sub).glob("*.md")) if (sr / sub).is_dir() else []:
            out[f"{sub}/{f.name}"] = hashlib.sha256(f.read_bytes()).hexdigest()
    for sub in _SNAPSHOT_TREES:
        for f in sorted(p for p in (sr / sub).rglob("*") if p.is_file()) if (sr / sub).is_dir() else []:
            out[f.relative_to(sr).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    for name in _SNAPSHOT_FILES:
        f = sr / name
        out[name] = hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else "absent"
    return out


def _moved(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def _summary(root: Path, tag: str, base: str | None, tip: str) -> list[str]:
    """What the human is asked to release, before the passphrase (audit R-4): the stories, the
    project's test command and its result on the tip as the gate just logged it, and the commits since
    the last recorded release of this branch."""
    from . import profile
    from .artifacts import load_all
    done = [s for s in load_all(root, "story") if s.status == "Done"]
    named = "; ".join(f"{s.id} {s.title}" for s in done[:5]) + (f"; and {len(done) - 5} more" if len(done) > 5 else "")
    lines = [f"record release {tag} of {base or ''} at {tip[:7]}",
             f"{len(done)} {'story' if len(done) == 1 else 'stories'} Done" + (f": {named}" if named else "")]
    commands = profile.effective(root)["commands"]
    if "test" not in commands:
        lines.append("no test command is set")
    elif commands["test"] is None:
        lines.append("the test command is switched off (a human set it to null)")
    else:
        result = _base_check(root, tip, "verify base")
        lines.append(f"test command `{commands['test']}`: {'passed' if result == 'ok' else 'FAILED' if result else 'not run'} on {tip[:7]}")
    since = [(t, c) for t, c in _recorded_tags(root).items() if c != tip and gitio.is_ancestor(root, c, tip)]
    if since:
        last_tag, last = since[-1]
        count = gitio.out(root, "rev-list", "--count", f"{last}..{tip}") or "?"
        stat = gitio.out(root, "diff", "--shortstat", last, tip) or ""
        lines.append(f"{count} commit(s) since {last_tag} ({last[:7]})" + (f": {stat.strip()}" if stat.strip() else ""))
    else:
        lines.append(f"{gitio.out(root, 'rev-list', '--count', tip) or '?'} commit(s) since the start of the history "
                     "(no earlier release of this branch on record)")
    return lines


def _base_check(root: Path, tip: str | None, kind: str) -> str | None:
    """ok | fail of the latest `verify base` or `release gate` (kind) logged on `tip`, or None."""
    found = None
    for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id="") if tip else []:
        m = _BASE_CHECK.match(e["note"])
        if m and m.group(1) == kind and m.group(3) == tip:
            found = m.group(2)
    return found


EVALS_NOTE = "evals"
# O4 (docs/audit-100-readiness/level5-contracts.proposed.json): one eval run recorded on a commit, judged at
# once against the `evals.min_pass_rate` in force, under the reserved name, which `nu-sdlc log` refuses:
#   evals ok|fail pass_rate=<r> threshold=<t|edited> runs=<n> repeat=<n> commit=<sha>
#   evals unchecked pass_rate=<r> threshold=- runs=<n> repeat=<n> commit=<sha>   (no key set: nothing gated)
#   evals refused reason=<uncommitted|commit> commit=<sha|->                   (evals/run.py records nothing)
# `threshold=edited`: config.json differs from the policy on record for the key (a hand edit or removal),
# so no threshold is trusted and the run is a failure.
EVALS_OK_NOTE = "evals ok"
EVALS_FAIL_NOTE = "evals fail"
EVALS_UNCHECKED_NOTE = "evals unchecked"
EVALS_REFUSED_NOTE = "evals refused"
EVALS_LEGACY_NOTE = "evals pass_rate="                  # the format before O4, still read by evals_result
EVALS_REFUSAL_REASONS = ("uncommitted", "commit")
_EVALS = re.compile(r"^evals (?:(?:ok|fail|unchecked) )?pass_rate=(?P<rate>[01]\.[0-9]{3}) "
                    r"(?:threshold=(?:[01]\.[0-9]{3}|-|edited) )?runs=(?P<runs>[0-9]+) repeat=(?P<repeat>[0-9]+) "
                    r"commit=(?P<commit>[0-9a-f]{40,64})$")


def _evals_threshold(root: Path) -> str:
    """The `evals.min_pass_rate` in force as written in the O4 note: `0.900`, `-` (no key) or `edited`
    (config.json no longer holds the policy on record for the key)."""
    from . import profile
    if any("evals.min_pass_rate" in p for p in profile.policy_problems(root)):
        return "edited"
    threshold = profile.effective(root)["evals_min_pass_rate"]
    if threshold is None:
        return "-"
    try:
        t = float(threshold)
    except (TypeError, ValueError):
        return "edited"
    return f"{t:.3f}" if 0.0 <= t <= 1.0 else "edited"


def evals_note(pass_rate: float, threshold: str, *, runs: int, repeat: int, commit: str) -> str:
    """The O4 note of one eval run: ok at or above the threshold, fail under it or with no trusted one."""
    rate = f"{pass_rate:.3f}"
    if threshold == "-":
        head = EVALS_UNCHECKED_NOTE
    elif threshold != "edited" and float(rate) >= float(threshold):
        head = EVALS_OK_NOTE
    else:
        head = EVALS_FAIL_NOTE
    return f"{head} pass_rate={rate} threshold={threshold} runs={int(runs)} repeat={int(repeat)} commit={commit}"


def log_evals(root: Path, pass_rate: float, *, runs: int, repeat: int, commit: str) -> None:
    """The overall pass rate of an eval run (`evals/run.py --record-in`), under the reserved name, which
    `nu-sdlc log` refuses, bound to the commit the evals ran on and judged against the threshold in force."""
    if not 0.0 <= pass_rate <= 1.0 or not re.fullmatch(r"[0-9a-f]{40,64}", commit or ""):
        raise ValueError(f"not an eval result: pass_rate={pass_rate!r} commit={commit!r}")
    note = evals_note(pass_rate, _evals_threshold(root), runs=runs, repeat=repeat, commit=commit)
    memory.log_event(root, STAGE, AGENT, "", "fail" if note.startswith(EVALS_FAIL_NOTE + " ") else "info", note=note)


def log_evals_refused(root: Path, reason: str, commit: str | None) -> None:
    """Bounded evidence that an eval run was not recorded (memory.log_refusal: best effort, once a minute)."""
    assert reason in EVALS_REFUSAL_REASONS, reason
    c = commit if re.fullmatch(r"[0-9a-f]{40,64}", commit or "") else "-"
    memory.log_refusal(root, STAGE, "", f"{EVALS_REFUSED_NOTE} reason={reason} commit={c}")


def evals_result(root: Path, tip: str | None) -> float | None:
    """The pass rate of the latest eval run the CLI recorded on exactly `tip`, or None. A run of fewer cases
    does not replace one of more: a smoke run that passes says nothing about the full run that failed."""
    found, most = None, 0
    for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id="") if tip else []:
        m = _EVALS.match(e["note"])
        if m and m["commit"] == tip and (cases := int(m["runs"]) // max(1, int(m["repeat"]))) >= most:
            found, most = float(m["rate"]), cases
    return found


def evals_problem(root: Path, tip: str | None) -> str | None:
    """Why the release of `tip` is refused for its evals, or None. Only with the human-set
    `evals.min_pass_rate`: no key, no check."""
    from . import profile
    threshold = profile.effective(root)["evals_min_pass_rate"]
    if threshold is None:
        return None
    rate = evals_result(root, tip)
    if rate is None:
        return (f"no eval result on record for {(tip or 'no commit')[:7]}: run `python3 evals/run.py --repeat N "
                "--record-in <repo>` on this commit; nothing was recorded")
    if rate < float(threshold):
        return (f"the eval pass rate on {tip[:7]}: {rate:.3f} is under {threshold} (evals.min_pass_rate); "
                "nothing was recorded")
    return None


def _ledger_grew_otherwise(before: bytes, after: bytes) -> bool:
    """The ledger holds more than the authorization the prompt wrote: it was cut back or rewritten, or
    another event (a verify run, a review, a move) landed while the passphrase was asked."""
    if not after.startswith(before):
        return True
    for raw in after[len(before):].splitlines():
        try:
            e = json.loads(raw) if raw.strip() else {}
        except ValueError:
            return True
        # the authorization, and the keyed verdict `authorize` writes just before it (human.check_note)
        if e and not (e.get("agent") == "nu-sdlc" and e.get("stage") == "human"
                      and str(e.get("note", "")).startswith(("auth ", "auth-check ok "))):
            return True
    return False


def record(root: Path, tag: str, by: str | None = None) -> dict:
    """`nu-sdlc release record --tag <v>`: a human records that the gated base commit is released, after
    the passphrase at a terminal; the event cites the authorization (human.problems checks it). The
    release gate runs again first, and the base tip must not move while the passphrase is asked."""
    from . import human, status
    if not _TAG.fullmatch(tag or ""):
        _record_refused(root, "tag", None)
        raise SystemExit("a tag is letters, digits, `.`, `_`, `+` or `-` (at most 64), and starts with a letter or digit")
    base, tip = base_tip(root)
    # fixed before the gate runs again, so the gate judges this state and nothing changed meanwhile (R-5)
    before_gate = _snapshot(root, tip)
    try:
        _recheck_before_record(root, base, tip)
    except SystemExit as e:
        _record_refused(root, "gate" if "release gate, run again" in str(e) else "branch", tip)
        raise
    if (moved := _moved(before_gate, _snapshot(root, base_tip(root)[1]))):
        _record_refused(root, "moved", tip)
        raise SystemExit(f"changed while the release gate ran again: {', '.join(moved[:10])}"
                         + (" ..." if len(moved) > 10 else "") + "; nothing was recorded. Run `nu-sdlc release "
                         "record` again")
    state = status.completion(root)
    if state not in (status.RELEASE_READY, status.RELEASED):
        _record_refused(root, "state", tip)
        raise SystemExit(f"the repo is {state}, not RELEASE_READY: every story Done and merged, every hard-gate "
                         f"story signed, and `nu-sdlc gate --release` passed on {base} at its tip; nothing was recorded")
    if (problem := evals_problem(root, tip)):
        _record_refused(root, "evals", tip)
        raise SystemExit(problem)
    by = human.default_name(root, by)
    # `authorize` checks every authorization `by` made with the key (a forged one refuses the record);
    # those of other enrolled humans it cannot check: the human is told how many before typing
    others = human.unchecked_by_others(root, by) if by else 0
    # what the human authorizes: this state exactly. Compared again after the prompt, which can wait 120 s
    before, ledger = _snapshot(root, tip), memory._events_path(root)
    ledger_before = ledger.read_bytes() if ledger.exists() else b""
    shown = _summary(root, human.show(tag, 64), human.show(base or "", 64), tip)
    if others:
        shown.append(f"{others} authorization(s) by other humans are not checked by this passphrase, their own "
                     "audit checks them")
    try:
        nonce = human.authorize(root, "release-record", f"{tag}@{tip}", by, detail="\n".join(shown))
    except SystemExit:
        _record_refused(root, "auth", tip)
        raise
    moved = _moved(before, _snapshot(root, base_tip(root)[1]))
    if _ledger_grew_otherwise(ledger_before, ledger.read_bytes() if ledger.exists() else b""):
        moved.append("the ledger (an event other than this authorization)")
    if moved:
        _record_refused(root, "moved", tip)
        raise SystemExit(f"changed while the passphrase was asked: {', '.join(moved[:10])}"
                         + (" ..." if len(moved) > 10 else "") + f"; nothing was recorded. Run `nu-sdlc release "
                         "record` again: it checks everything again, on the base tip as it is now")
    memory.log_event(root, STAGE, by, "", "info", note=f"{RECORD_NOTE} {tag} commit={tip} {human.cite(nonce)}")
    with contextlib.suppress(Exception, SystemExit):      # D1 evidence: the record cites the gate it relied on
        memory.log_event(root, STAGE, AGENT, "", "info", note=f"{RECORD_OK_NOTE} {tag} commit={tip} gate=ok "
                                                             f"gate_at={(gate_record(root, tip) or ('', '-'))[1]}")
    return {"tag": tag, "branch": base, "commit": tip, "by": by, "unchecked_authorizations_by_others": others}


ROLLBACK_NOTE = "release rolled back"
_ROLLBACK = re.compile(r"^release rolled back (?P<tag>\S+) commit=(?P<commit>[0-9a-f]{40,64}) auth=(?P<nonce>[0-9a-f]{16})$")
_DEPLOY = re.compile(r"^deploy (?P<word>started|failed) commit=(?P<commit>[0-9a-f]{7,64})\b")
LIFECYCLE = ("RELEASE_NOT_READY", "RELEASE_READY", "RELEASE_IN_PROGRESS", "RELEASED", "RELEASE_FAILED", "ROLLED_BACK")


def _recorded_tags(root: Path) -> dict[str, str]:
    """tag -> commit of every release a human recorded (authorization checked)."""
    from . import human
    out = {}
    for e in memory.read_events(root, stage=STAGE):
        m = _RECORD.match(e["note"])
        if m and human.cited_problem(root, m["nonce"], "release-record", f"{m['tag']}@{m['commit']}") is None:
            out[m["tag"]] = m["commit"]
    return out


def rolled_back(root: Path, tip: str | None) -> bool:
    from . import human
    for e in memory.read_events(root, stage=STAGE):
        m = _ROLLBACK.match(e["note"])
        if m and m["commit"] == tip and human.cited_problem(root, m["nonce"], "release-rollback",
                                                            f"{m['tag']}@{m['commit']}") is None:
            return True
    return False


def rollback(root: Path, tag: str, by: str | None = None) -> dict:
    """`nu-sdlc release rollback --tag <v>`: a human records that a recorded release was rolled back,
    after the passphrase at a terminal. The release record stays; the lifecycle reads ROLLED_BACK."""
    from . import human
    commit = _recorded_tags(root).get(tag or "")
    if commit is None:
        raise SystemExit(f"no recorded release {tag!r}; only a recorded release can be rolled back")
    by = human.default_name(root, by)
    nonce = human.authorize(root, "release-rollback", f"{tag}@{commit}", by,
                            detail=f"record that release {human.show(tag, 64)} at {commit[:7]} was rolled back")
    memory.log_event(root, STAGE, by, "", "info", note=f"{ROLLBACK_NOTE} {tag} commit={commit} {human.cite(nonce)}")
    return {"tag": tag, "commit": commit, "by": by, "lifecycle": "ROLLED_BACK",
            "reverted": "nothing: this is a record of a rollback a human made with the deploy tool; "
                        "`release smoke` on the release rolled back to verifies it"}


SMOKE_NOTE = "post-deploy smoke"

# Evidence (D2): the verdict on an authorized rollback, under the reserved name, written by `release smoke`
# right after its own record, on the FIRST smoke of another recorded release after the rollback record:
#   rollback verified <tag> commit=<rolled-back sha> rollback=<auth nonce> to=<tag> to_commit=<sha> env=<e> class=<c> reason=-
#   rollback unverified <tag> commit=<sha> rollback=<nonce> to=<tag> to_commit=<sha> env=<e> class=<c> reason=<why>
# Verified only when that smoke passed, its health check did not fail, the environment is classified, and the
# version probe showed the environment running the release rolled back to (deployed == to_commit). Otherwise
# unverified, with reason= the smoke's own reason (smoke-failed|timeout|probe-failed|wrong-commit|wrong-artifact)
# or health-failed | unclassified | no-probe. One verdict per authorized rollback record (by its nonce); a rollback
# whose first later smoke of another release came before this code (no verdict then) is never judged late.
# `nu-sdlc log` refuses both prefixes under any name.
ROLLBACK_VERIFIED_NOTE = "rollback verified"
ROLLBACK_UNVERIFIED_NOTE = "rollback unverified"
_ROLLBACK_VERDICT = re.compile(r"^rollback (?:verified|unverified) \S+ commit=[0-9a-f]+ rollback=(?P<nonce>[0-9a-f]{16}) ")


def _rollback_reason(ok: bool, reason: str, health: str, cls: str, deployed: str, commit: str) -> str:
    if not ok:
        return reason if reason not in ("", "-") else "smoke-failed"
    if health == "failed":
        return "health-failed"
    if cls == "unclassified":
        return "unclassified"
    if deployed != commit:
        return "no-probe"
    return "-"


def judge_rollbacks(root: Path, *, tag: str, commit: str, env: str, cls: str, ok: bool,
                    reason: str = "-", health: str = "-", deployed: str = "-") -> int:
    """After `release smoke` recorded the smoke of release `tag` at `commit`: one verdict on every authorized
    rollback of another commit that has none yet and that no smoke of another release followed before this
    one. Best effort: the smoke's own record and answer stand. Returns how many verdicts were written."""
    from . import human
    written = 0
    with contextlib.suppress(Exception, SystemExit):
        events = memory.read_events(root, stage=STAGE)
        smokes = smoke_results(root)
        if not smokes or smokes[-1]["commit"] != commit:
            return 0                                 # this smoke's own record is not the last one: judge nothing
        own = smokes[-1]["i"]
        judged = {m["nonce"] for e in events
                  if e.get("agent") == AGENT and (m := _ROLLBACK_VERDICT.match(e.get("note") or ""))}
        why = _rollback_reason(ok, reason, health, cls, deployed, commit)
        word = ROLLBACK_VERIFIED_NOTE if why == "-" else ROLLBACK_UNVERIFIED_NOTE
        for i, e in enumerate(events):
            m = _ROLLBACK.match(e.get("note") or "")
            if not m or i > own or m["commit"] == commit or m["nonce"] in judged:
                continue
            if any(i < s["i"] < own and s["commit"] != m["commit"] for s in smokes):
                continue                             # not the first smoke of another release after it
            if human.cited_problem(root, m["nonce"], "release-rollback", f"{m['tag']}@{m['commit']}") is not None:
                continue                             # an unauthorized rollback record is no rollback
            memory.log_event(root, STAGE, AGENT, "", "info" if word == ROLLBACK_VERIFIED_NOTE else "fail",
                             note=f"{word} {m['tag']} commit={m['commit']} rollback={m['nonce']} to={tag} "
                                  f"to_commit={commit} env={env} class={cls} reason={why}")
            judged.add(m["nonce"])
            written += 1
    return written



def smoke(root: Path, tag: str, env: str) -> dict:
    """`nu-sdlc release smoke --tag <v> --env <name>`: after a human deployed a recorded release (or rolled
    back to one), the CLI runs the profile's `release.smoke` (and `release.health`, `release.version_probe`
    when set) against that environment and logs the result under the reserved name, which `nu-sdlc log`
    refuses (deploy.py). nu-sdlc deploys and reverts nothing itself."""
    from . import deploy
    return deploy.smoke(root, tag, env)


def smoke_results(root: Path) -> list[dict]:
    """Every post-deploy smoke the CLI logged, oldest first (events under another name are ignored)."""
    from . import deploy
    return deploy.results(root)


def post_deploy_failure(root: Path) -> dict | None:
    """A deployed release is failing: in some environment the latest post-deploy smoke on record failed,
    and no authorized rollback of that release came after it. Each environment is judged on its own
    latest smoke, so a pass in `test` never lifts a failure in `production`. `next` then hands out only
    hotfix stories (loop._waits_for), until a passing smoke in that environment or a human's rollback
    record. None when nothing is failing; otherwise the most recent failing environment."""
    latest: dict[str, dict] = {}
    for s in smoke_results(root):
        latest[s["env"]] = s
    events = None
    failing = []
    for last in latest.values():
        if last["word"] != "failed":
            continue
        if rolled_back(root, last["commit"]):
            events = events if events is not None else memory.read_events(root, stage=STAGE)
            if any(i > last["i"] and (m := _ROLLBACK.match(e.get("note") or "")) and m["commit"] == last["commit"]
                   for i, e in enumerate(events)):
                continue
        failing.append(last)
    if not failing:
        return None
    last = max(failing, key=lambda s: s["i"])
    return {"tag": last["tag"], "env": last["env"], "commit": last["commit"], "ts": last["ts"]}


SBOM_NOTE = "sbom recorded"
_SBOM = re.compile(r"^sbom recorded (?P<tag>\S+) commit=(?P<commit>[0-9a-f]{40,64}) sha256=(?P<sha256>[0-9a-f]{64}) "
                   r"format=(?P<format>cyclonedx|spdx) components=(?P<components>[0-9]+)$")
SBOM_TIMEOUT_SEC = 900


def _sbom_path(root: Path, tag: str) -> Path:
    from .artifacts import state_root
    return state_root(root) / "sbom" / f"{tag}.json"


def _sbom_shape(text: str) -> tuple[str, int] | None:
    """(format, number of components) when the text is a CycloneDX or SPDX JSON document, else None."""
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    if doc.get("bomFormat") == "CycloneDX" and isinstance(doc.get("components"), list):
        return "cyclonedx", len(doc["components"])
    if str(doc.get("spdxVersion", "")).startswith("SPDX-") and isinstance(doc.get("packages"), list):
        return "spdx", len(doc["packages"])
    return None


def sbom(root: Path, tag: str) -> dict:
    """`nu-sdlc release sbom --tag <v>`: for a release a human recorded, the CLI runs the profile's
    `release.sbom` (it gets NU_SDLC_RELEASE_TAG and NU_SDLC_COMMIT), keeps its stdout as
    `<state>/sbom/<tag>.json` when it is a CycloneDX or SPDX JSON document, and logs the file's sha256 with
    the tag and commit under the reserved name. That record is the release's provenance; `sbom_problems`
    (part of the gate) fails when the kept file no longer matches it."""
    import os
    import subprocess
    from . import profile
    cmd = profile.effective(root).get("release_sbom")
    if not cmd:
        raise SystemExit("no SBOM command: a human sets `nu-sdlc profile set release.sbom <command>` "
                         "(`nu-sdlc profile show` suggests one); nothing was run or recorded")
    commit = _recorded_tags(root).get(tag or "")
    if commit is None:
        raise SystemExit(f"no recorded release {tag!r}; an SBOM is evidence for a release a human recorded")
    if not _TAG.fullmatch(tag):
        raise SystemExit(f"the tag {tag!r} is not a plain name; nothing was written")
    environ = {**os.environ, "NU_SDLC_RELEASE_TAG": tag, "NU_SDLC_COMMIT": commit}
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, env=environ,
                              timeout=SBOM_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        sbom_check(root, tag, commit, "timeout")
        raise SystemExit(f"release.sbom did not finish in {SBOM_TIMEOUT_SEC}s; nothing was recorded") from None
    if proc.returncode != 0:
        sbom_check(root, tag, commit, "exit")
        raise SystemExit(f"release.sbom exited {proc.returncode}; nothing was recorded: "
                         f"{' | '.join(proc.stderr.strip().splitlines()[-3:])}")
    shape = _sbom_shape(proc.stdout)
    if shape is None:
        sbom_check(root, tag, commit, "shape")
        raise SystemExit("release.sbom did not print a CycloneDX (bomFormat, components) or SPDX (spdxVersion, "
                         "packages) JSON document; nothing was recorded")
    data = proc.stdout.encode("utf-8")
    path = _sbom_path(root, tag)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    digest = hashlib.sha256(data).hexdigest()
    fmt, count = shape
    memory.log_event(root, STAGE, AGENT, "", "info",
                     note=f"{SBOM_NOTE} {tag} commit={commit} sha256={digest} format={fmt} components={count}")
    shown = path.relative_to(root) if path.is_relative_to(root) else path
    return {"tag": tag, "commit": commit, "format": fmt, "components": count, "sha256": digest, "file": str(shown)}


def sbom_results(root: Path) -> dict[str, dict]:
    """The latest SBOM the CLI recorded for each tag (events under another name are ignored)."""
    out: dict[str, dict] = {}
    for e in memory.read_events(root, stage=STAGE):
        if e.get("agent") == AGENT and (m := _SBOM.match(e.get("note") or "")):
            out[m["tag"]] = {**m.groupdict(), "components": int(m["components"])}
    return out


# Evidence (S6): one verdict per recorded release, under the reserved name, written when it changes:
#   sbom check ok <tag> commit=<sha> sha256=<first 12>        the kept SBOM matches the one on record
#   sbom check fail <tag> commit=<sha> reason=<reason>        no provenance for that release
# reason: `missing` (a recorded release with no SBOM on record when the release gate runs again),
# `file-missing` or `changed` (the kept file is gone or differs), `exit`, `timeout` or `shape` (release.sbom
# failed for it). `nu-sdlc log` refuses the prefix under any name.
SBOM_CHECK_NOTE = "sbom check"
SBOM_FAIL_REASONS = ("missing", "file-missing", "changed", "exit", "timeout", "shape")


def sbom_check(root: Path, tag: str, commit: str, reason: str = "", sha256: str = "") -> bool:
    """Write one verdict on the release `tag`, unless the last verdict on it says the same. Best effort:
    it never changes the refusal or the gate's answer it records. True when an event was written."""
    note = (f"{SBOM_CHECK_NOTE} fail {tag} commit={commit} reason={reason}" if reason
            else f"{SBOM_CHECK_NOTE} ok {tag} commit={commit} sha256={sha256[:12]}")
    try:
        last = next((e["note"] for e in reversed(memory.read_events(root, stage=STAGE))
                     if e["agent"] == AGENT and e["note"].startswith((f"{SBOM_CHECK_NOTE} ok {tag} ",
                                                                      f"{SBOM_CHECK_NOTE} fail {tag} "))), None)
        if last == note:
            return False
        memory.log_event(root, STAGE, AGENT, "", "info", note=note)
        return True
    except (Exception, SystemExit):
        return False


def record_sbom_checks(root: Path) -> int:
    """The repo-wide release gate's verdict on every recorded release's SBOM (a release with none on record
    is `missing`: by then the next release is being gated). How many events were written."""
    results = sbom_results(root)
    written = 0
    for tag, commit in _recorded_tags(root).items():
        rec = results.get(tag)
        path = _sbom_path(root, tag)
        if rec is None or rec["commit"] != commit:
            reason = "missing"
        elif not path.is_file():
            reason = "file-missing"
        elif hashlib.sha256(path.read_bytes()).hexdigest() != rec["sha256"]:
            reason = "changed"
        else:
            reason = ""
        written += sbom_check(root, tag, commit, reason, rec["sha256"] if rec else "")
    return written


def sbom_problems(root: Path) -> list[str]:
    """A kept SBOM that is gone, or whose bytes no longer match the sha256 on record."""
    problems = []
    for tag, rec in sbom_results(root).items():
        path = _sbom_path(root, tag)
        if not path.is_file():
            problems.append(f"sbom of release {tag} is missing: {SBOM_NOTE} sha256={rec['sha256'][:12]}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != rec["sha256"]:
            problems.append(f"sbom of release {tag} changed after it was recorded (sha256 on record "
                            f"{rec['sha256'][:12]}); run `nu-sdlc release sbom --tag {tag}` again")
    return problems


def _post_deploy(root: Path, tip: str | None) -> dict:
    """What the record shows after deploy: the last smoke of the tip, each environment's evidence by class
    (deploy.evidence), and whether a rollback of the tip was followed by a passing smoke of another
    recorded release."""
    from . import deploy
    smokes = smoke_results(root)
    mine = [s for s in smokes if s["commit"] == tip]
    out: dict = {"smoke": ({k: mine[-1][k] for k in ("word", "tag", "env", "ts")} if mine else None),
                 **deploy.evidence(root, tip)}
    events = memory.read_events(root, stage=STAGE)
    backs = [i for i, e in enumerate(events) if (m := _ROLLBACK.match(e.get("note") or "")) and m["commit"] == tip]
    if backs and rolled_back(root, tip):          # the rollback record carries a human's authorization
        later = [s for s in smokes if s["i"] > backs[-1] and s["commit"] != tip]
        out["rollback_verified"] = bool(later) and later[-1]["word"] == "ok"
    return out


def lifecycle(root: Path) -> dict:
    """The release of the base tip, one of LIFECYCLE, from evidence on record:
    RELEASE_NOT_READY  the repo is not RELEASE_READY (status.completion says why)
    RELEASE_READY      every story Done and merged, hard-gate stories signed, release gate passed on the tip
    RELEASE_IN_PROGRESS  ready, and the release agent logged `deploy started commit=<tip>` with nothing after
    RELEASE_FAILED     the base check failed on the tip, or the last deploy event of the tip is `deploy failed`
    RELEASED           a human's release record of the tip
                       (RELEASE_FAILED instead when the tip's last `release smoke` failed)
    ROLLED_BACK        a human's release rollback of the tip, after its release record
    A deploy event is a fact the release agent reports; only the human-run commands record success or rollback."""
    from . import status
    base, tip = base_tip(root)
    state = status.completion(root)
    deploys = [m for e in memory.read_events(root, stage=STAGE, artifact_id="")
               if (m := _DEPLOY.match(e["note"])) and tip and tip.startswith(m["commit"])]
    if tip and rolled_back(root, tip):
        word = "ROLLED_BACK"
    elif state == status.RELEASED:
        word = "RELEASED"
    elif state == status.FAILED or (deploys and deploys[-1]["word"] == "failed"):
        word = "RELEASE_FAILED"
    elif state == status.RELEASE_READY:
        word = "RELEASE_IN_PROGRESS" if deploys else "RELEASE_READY"
    else:
        word = "RELEASE_NOT_READY"
    post = _post_deploy(root, tip)
    if word == "RELEASED" and post["smoke"] and post["smoke"]["word"] == "failed":
        word = "RELEASE_FAILED"          # recorded, deployed, and its post-deploy check fails now
    ev = status.evidence(root)
    mine = [r for r in sbom_results(root).values() if r["commit"] == tip]
    sbom_of_tip = ({k: mine[-1][k] for k in ("tag", "format", "components", "sha256")} if mine else None)
    return {"lifecycle": word, "completion": state, "branch": base, "commit": tip, "post_deploy": post,
            "sbom": sbom_of_tip,
            # where the word comes from: records on file; what was run again; what only a passphrase checks
            "evidence": {"source": "records any process running as this user can write",
                         "release_gate": ev["release_gate"], "authorizations": ev["authorizations"],
                         "authorizations_checked_by": "nu-sdlc human audit (the passphrase); the gate cannot",
                         "last_keyed_check": ev["last_keyed_check"], "not_checkable_here": ev["not_checkable_here"]}}


def evidence_problem(root: Path, story: Artifact) -> str | None:
    """Why the story's evidence is not for its current commit, or None. The latest release re-check
    decides when it is on the current commit; else every shell criterion's `Verified:` line must name
    a commit that is current. Outside git there is no commit to bind evidence to."""
    if gitio.head(root) is None:
        return None
    tip = story_tip(root, story)
    last = last_reverify(root, story.id)
    if last is not None and current(root, last[1], tip):
        if last[0]:
            return None
        return (f"{story.id}: the release re-verify failed on {last[1][:7]}, the story's current commit - "
                f"route it: `nu-sdlc route 12-release {story.id}`")
    stale = []
    for ac in story.acs:
        if not (ac.verify or "").startswith("shell "):
            continue                       # a manual criterion: a human's mark, checked by the gate
        m = _STAMP_COMMIT.search(ac.verified)
        if not ac.passed or not m or not current(root, _resolve(root, m.group(1)), tip):
            stale.append(str(ac.n))
    if not stale:
        return None
    return (f"{story.id}: the evidence of AC {', '.join(stale)} is not for the story's current commit "
            f"{(tip or 'none')[:7]} (no commit named, or code changed since) - run `nu-sdlc verify run {story.id}` again")
