"""What the release checks read from git and the ledger: where a story's code is, whether its
evidence is for its current commit, the release re-check's events, the paths a story changed
outside its Blast-Radius, merge evidence for Done, the base branch's checks (`verify base`, the
repo-wide release gate) and the human's release record. Nothing here is stored apart from ledger
events written under the reserved name.

A release re-check (`gate --release`) never writes a story file. It logs one event per story under
the reserved agent name, stage 12-release: `fail` with `release re-verify failed AC <n> commit=<sha>`,
or `info` with `release re-verify ok commit=<sha>`. `nu-sdlc log` refuses the reserved name, so an
agent cannot write one.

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

import hashlib
import json
import re
from pathlib import Path

from . import branch, gitio, memory
from .artifacts import Artifact, load_config

STAGE = "12-release"
AGENT = "nu-sdlc"
_REVERIFY = re.compile(r"^release re-verify (?:ok|failed AC [0-9, ]+) commit=([0-9a-f]{40,64})$")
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
    commit = gitio.head(root) or ""
    if report["all_pass"]:
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"release re-verify ok commit={commit}")
    else:
        failed = ", ".join(str(x["ac"]) for x in report["results"] if not x["pass"])
        memory.log_event(root, STAGE, AGENT, story_id, "fail", note=f"release re-verify failed AC {failed} commit={commit}")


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
    found, why, _ = gitio.measure(root, story)
    try:
        if found is not None and _nothing_of_its_own(root, story, found):
            return [f"{story.id}: the story's branch holds no change of its own - its work is not on its branch; "
                    "a human abandons a story that needs no change"]
    except ValueError:
        pass                                   # an unreadable Blast-Radius: reported below
    out, why = undeclared(root, story)
    if out is None:
        return [f"{story.id}: the paths it changed cannot be measured ({why}) - its branch and worktree are put back "
                "where `nu-sdlc branch start` left them before it is released"]
    if out:
        shown = ", ".join(out[:10]) + (" ..." if len(out) > 10 else "")
        return [f"{story.id}: changed outside its Blast-Radius: {shown} - `nu-architect` widens it with "
                f"`nu-sdlc field {story.id} Blast-Radius <paths>` when the change belongs to the story"]
    return []


def log_release_gate(root: Path, *, ok: bool) -> None:
    """The repo-wide `gate --release` result with the commit it ran on: RELEASE_READY and FAILED read it."""
    commit = gitio.head(root) or ""
    memory.log_event(root, STAGE, AGENT, "", "info" if ok else "fail",
                     note=f"release gate {'ok' if ok else 'fail'} commit={commit}")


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


_PROFILE_INTEGRATION = re.compile(r'^profile set (?P<scope>integration="[a-z]+") auth=(?P<nonce>[0-9a-f]{16})$')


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
    out += coverage_problems(root, story)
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
        if e and not (e.get("agent") == "nu-sdlc" and e.get("stage") == "human"
                      and str(e.get("note", "")).startswith("auth ")):
            return True
    return False


def record(root: Path, tag: str, by: str | None = None) -> dict:
    """`nu-sdlc release record --tag <v>`: a human records that the gated base commit is released, after
    the passphrase at a terminal; the event cites the authorization (human.problems checks it). The
    release gate runs again first, and the base tip must not move while the passphrase is asked."""
    from . import human, status
    if not _TAG.fullmatch(tag or ""):
        raise SystemExit("a tag is letters, digits, `.`, `_`, `+` or `-` (at most 64), and starts with a letter or digit")
    base, tip = base_tip(root)
    # fixed before the gate runs again, so the gate judges this state and nothing changed meanwhile (R-5)
    before_gate = _snapshot(root, tip)
    _recheck_before_record(root, base, tip)
    if (moved := _moved(before_gate, _snapshot(root, base_tip(root)[1]))):
        raise SystemExit(f"changed while the release gate ran again: {', '.join(moved[:10])}"
                         + (" ..." if len(moved) > 10 else "") + "; nothing was recorded. Run `nu-sdlc release "
                         "record` again")
    state = status.completion(root)
    if state not in (status.RELEASE_READY, status.RELEASED):
        raise SystemExit(f"the repo is {state}, not RELEASE_READY: every story Done and merged, every hard-gate "
                         f"story signed, and `nu-sdlc gate --release` passed on {base} at its tip; nothing was recorded")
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
    nonce = human.authorize(root, "release-record", f"{tag}@{tip}", by, detail="\n".join(shown))
    moved = _moved(before, _snapshot(root, base_tip(root)[1]))
    if _ledger_grew_otherwise(ledger_before, ledger.read_bytes() if ledger.exists() else b""):
        moved.append("the ledger (an event other than this authorization)")
    if moved:
        raise SystemExit(f"changed while the passphrase was asked: {', '.join(moved[:10])}"
                         + (" ..." if len(moved) > 10 else "") + f"; nothing was recorded. Run `nu-sdlc release "
                         "record` again: it checks everything again, on the base tip as it is now")
    memory.log_event(root, STAGE, by, "", "info", note=f"{RECORD_NOTE} {tag} commit={tip} {human.cite(nonce)}")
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
    return {"tag": tag, "commit": commit, "by": by, "lifecycle": "ROLLED_BACK"}


def lifecycle(root: Path) -> dict:
    """The release of the base tip, one of LIFECYCLE, from evidence on record:
    RELEASE_NOT_READY  the repo is not RELEASE_READY (status.completion says why)
    RELEASE_READY      every story Done and merged, hard-gate stories signed, release gate passed on the tip
    RELEASE_IN_PROGRESS  ready, and the release agent logged `deploy started commit=<tip>` with nothing after
    RELEASE_FAILED     the base check failed on the tip, or the last deploy event of the tip is `deploy failed`
    RELEASED           a human's release record of the tip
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
    ev = status.evidence(root)
    return {"lifecycle": word, "completion": state, "branch": base, "commit": tip,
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
