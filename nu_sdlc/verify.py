"""Execute a story's `Verify:` lines and stamp `Verified:`. The only writer of that line.

Verify forms:
    shell <command>      run in the repo root; exit 0 = pass
    manual               a human confirms with `nu-sdlc verify mark <story> --ac N [--by <name>]`

A manual criterion counts only when the ledger holds the event `verify mark` writes under the
reserved agent name `nu-sdlc` (which `nu-sdlc log` refuses): a hand-written `manual:` line does not.
That event cites the human's authorization, which the gate checks (human.problems).
Each row of the report carries the commit it ran on and the command's exit status, and a shell
criterion's line names it too: `yes (<date> @<sha7>)`. The release re-check runs the same lines with
`write=False`: it never writes a `Verified:` line. `run_base` (`nu-sdlc verify base`) runs the test
command on the base branch and logs the result with the commit.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from . import gitio, human, locks, memory
from .artifacts import Artifact, find, load_config, set_verified, state_root, today

STAGE = "11-verification"
AGENT = "nu-sdlc"
_MARK_NOTE = re.compile(r"^manual AC(\d+) marked by ")


def manual_marks(root: Path, story_id: str) -> set[int]:
    """The criteria of the story that `verify mark` marked, from its ledger events."""
    return {int(m.group(1)) for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)
            if e["outcome"] == "info" and (m := _MARK_NOTE.match(e["note"]))}


_RUN_NOTE = re.compile(r"^verify run commit=(?P<commit>\S+) pass=(?P<ok>[\d,]*) fail=(?P<bad>[\d,]*)"
                       r"(?: checks=(?P<checks>[0-9a-f]{16}))?(?: acs=(?P<acs>[0-9a-f:,]*))?$")
_STAMP_COMMIT = re.compile(r"@([0-9a-f]{7,64})\)")


def checks_hash(story: Artifact) -> str:
    """The story's criteria as checks: each number with its Verify line. A run is bound to it, so a
    Verify line changed after the run (`shell pytest` to `shell true`) is not the line that passed."""
    lines = "\n".join(f"AC{ac.n}|{ac.verify or ''}" for ac in story.acs)
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()[:16]


def _criterion_keys(story: Artifact) -> list[str]:
    """One key per criterion, in order: its text, and for the 2nd, 3rd ... criterion with the same text
    also its occurrence, so two criteria that share a text keep two entries (one cannot hide behind the
    other when it is reworded and its check weakened)."""
    seen: dict[str, int] = {}
    keys = []
    for ac in story.acs:
        text = ac.text.strip()
        n = seen[text] = seen.get(text, 0) + 1
        keys.append(_h8(text if n == 1 else f"{text}\0{n}"))
    return keys


def criteria_map(story: Artifact) -> dict[str, str]:
    """Each criterion, keyed by its text (so a renumbering or a reorder is no change), to its Verify
    line, both as short hashes: what a later run compares to see a check changed or removed."""
    return {k: _h8(ac.verify or "") for k, ac in zip(_criterion_keys(story), story.acs)}


def _h8(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:8]


def _acs_note(m: dict[str, str]) -> str:
    return ",".join(f"{k}:{v}" for k, v in sorted(m.items()))


def _parse_acs(raw: str | None) -> dict[str, str] | None:
    return None if raw is None else dict(x.split(":", 1) for x in raw.split(",") if ":" in x)


def recorded_runs(root: Path, cache: dict | None = None
                  ) -> dict[str, tuple[str, set[int], str | None, dict[str, str] | None]]:
    """Story id -> (commit, the shell criteria that passed, the checks hash, the criteria map) of its
    latest `verify run`, from the ledger events `run_story` writes under the reserved name; an older
    run has no checks hash or no map (None). One read per call's `cache`."""
    cache = {} if cache is None else cache
    if "verify_runs" not in cache:
        out: dict[str, tuple[str, set[int], str | None, dict[str, str] | None]] = {}
        for e in memory.read_events(root, stage=STAGE, agent=AGENT):
            if e["outcome"] == "info" and (m := _RUN_NOTE.match(e["note"])):
                out[e["artifact_id"]] = (m["commit"], {int(x) for x in m["ok"].split(",") if x}, m["checks"],
                                         _parse_acs(m["acs"]))
        cache["verify_runs"] = out
    return cache["verify_runs"]


def unrecorded_passes(root: Path, story: Artifact, cache: dict | None = None) -> list[str]:
    """Shell criteria whose `Verified:` line reads as passed while the latest recorded `verify run`
    did not pass them, ran on another commit than the line names, or ran other Verify lines than the
    story holds now (config `transition_records`): a line written by another route than `verify run`,
    or a check swapped after it passed, proves nothing."""
    run = recorded_runs(root, cache).get(story.id)
    swapped = run is not None and run[2] is not None and run[2] != checks_hash(story)
    out = []
    for ac in story.acs:
        if not ac.passed or not (ac.verify or "").startswith("shell "):
            continue
        named = _STAMP_COMMIT.search(ac.verified)
        if swapped:
            out.append(f"{story.id}: AC{ac.n} reads as verified, and the Verify lines changed after the last recorded "
                       f"`nu-sdlc verify run` - run `nu-sdlc verify run {story.id}` again")
        elif (run is None or ac.n not in run[1]
                or (run[0] != "none" and not (named and run[0].startswith(named.group(1))))):
            out.append(f"{story.id}: AC{ac.n} reads as verified, and no `nu-sdlc verify run` on record passed it on that "
                       f"commit - run `nu-sdlc verify run {story.id}`")
    return out


FREEZE_STAGE = "10-implementation"            # the freeze is the start of Stage 10, not a verification
_FREEZE_NOTE = re.compile(r"^acceptance frozen checks=(?P<checks>[0-9a-f]{16}) acs=(?P<acs>[0-9a-f:,]*)$")


def frozen(root: Path, story_id: str) -> tuple[str, dict[str, str]] | None:
    """(checks hash, criteria map) the story's acceptance was frozen with at `branch start`, or None."""
    for e in memory.read_events(root, stage=FREEZE_STAGE, agent=AGENT, artifact_id=story_id):
        if e["outcome"] == "info" and (m := _FREEZE_NOTE.match(e["note"])):
            return m["checks"], _parse_acs(m["acs"]) or {}
    return None


def freeze(root: Path, story: Artifact) -> None:
    """At `branch start` (Stage 10 begins), record the criteria and Verify lines the planning stages wrote,
    under the reserved name. The implementer did not write them; from here a changed or removed check goes
    to a human (`_guard_changed_checks`), even before the first `verify run`. Recorded once per story."""
    if frozen(root, story.id) is None:
        memory.log_event(root, FREEZE_STAGE, AGENT, story.id, "info",
                         note=f"acceptance frozen checks={checks_hash(story)} acs={_acs_note(criteria_map(story))}")


CHECKS_CHANGED_QUESTION = "The Verify lines changed after a recorded verify run"
CHECKS_CHANGED_OPTIONS = ["accept the changed checks", "restore the original checks"]
CHECKS_CHANGED_BY = "nu-sdlc verify run"        # decisions.py: only a human answers it, never `decide`


ACCEPTANCE_NOTE = "acceptance check "         # R4: one per recorded `verify run`, written by `_log_acceptance`


def _log_acceptance(root: Path, story_id: str, verdict: str, ref: str, now: dict[str, str], now_hash: str,
                    decision: str | None = None, old: dict[str, str] | None = None) -> None:
    """Evidence (R4): what the Verify lines of this run were held to, one event per recorded run under the
    reserved name, which `nu-sdlc log` refuses. `same`: the lines are the reference's (`ref=frozen`, the
    acceptance frozen at branch start, or `ref=run`, the last recorded run); `changed`: they differ and a
    human-only decision was opened (`decision=<id>`); `unfrozen`: nothing to hold them to, as the acceptance
    was never frozen and no run is on record, so a changed check could not be seen. `frozen=` compares with
    the freeze itself (`same`, `changed` or `none`), whatever the reference was.
    Evidence (R5): `acs_same=` compares the criteria map (`acs=`, keyed by each criterion's text) with the
    reference's `old` (`_acs_same`), so a reworded criterion whose Verify line stayed the same is seen."""
    fz = frozen(root, story_id)
    vs_freeze = "none" if fz is None else "same" if (fz[0] == now_hash or fz[1] == now) else "changed"
    memory.log_event(root, STAGE, AGENT, story_id, "info",
                     note=f"{ACCEPTANCE_NOTE}{verdict} ref={ref} checks={now_hash} frozen={vs_freeze}"
                          + (f" decision={decision}" if decision else "") + f" acs_same={_acs_same(old, now)}")


def _acs_same(old: dict[str, str] | None, now: dict[str, str]) -> str:
    """R5: `yes` the criteria map is the reference's; `added` only new criteria; `no` a criterion was
    removed or reworded, or its check changed (always with a human-only decision, `_guard_changed_checks`);
    `none` no reference map (unfrozen, or an older run that kept none), so a reworded criterion is not seen."""
    if old is None:
        return "none"
    if old == now:
        return "yes"
    return "added" if all(now.get(k) == v for k, v in old.items()) else "no"


def _guard_changed_checks(root: Path, story: Artifact, now: dict[str, str], now_hash: str) -> None:
    """A run after a criterion's Verify line was changed, or a criterion removed, since the story's last
    recorded run. A changed check cannot be told from a weakened one (`shell false` corrected to
    `shell true` is both), so a human looks at it: one human-only decision, which holds Done until it is
    resolved. A new criterion, a reorder or a renumbering is no change. Policy: README "Verify lines".
    Every call logs one `acceptance check` event (`_log_acceptance`), the decision first when one opens."""
    before = recorded_runs(root).get(story.id)
    since, ref = "a recorded run", "run"
    if before is None or before[2] is None:
        fz = frozen(root, story.id)
        if fz is None:
            _log_acceptance(root, story.id, "unfrozen", "none", now, now_hash)
            return
        before, since, ref = ("", set(), fz[0], fz[1]), "the acceptance was frozen at branch start", "frozen"
    old = before[3]
    # the Verify lines alone miss a reworded criterion whose check stayed the same; the map, keyed by the
    # criterion's text, sees it as the old text gone
    if before[2] == now_hash and (old is None or old == now):
        _log_acceptance(root, story.id, "same", ref, now, now_hash, old=old)
        return
    if old is None:                                  # an older run with no map: any change counts
        shown = ["the Verify lines (an older run kept no list of them)"]
    else:
        by_key = dict(zip(_criterion_keys(story), story.acs))
        shown = [f"a criterion removed or reworded ({k})" for k in sorted(set(old) - set(now))]
        shown += [f"AC{by_key[k].n}: {by_key[k].verify}" for k in sorted(set(old) & set(now)) if old[k] != now[k]]
    if not shown:
        _log_acceptance(root, story.id, "same", ref, now, now_hash, old=old)    # a new criterion, a reorder: no change
        return
    from . import decisions
    row = decisions.defer(root, story.id, CHECKS_CHANGED_QUESTION, CHECKS_CHANGED_OPTIONS,
                          asked_by=CHECKS_CHANGED_BY, paths=shown)
    memory.log_event(root, STAGE, AGENT, story.id, "info",
                     note=f"test guard: Verify lines changed after {since}: " + "; ".join(shown)
                          + f" (checks {before[2]} -> {now_hash}); a human decides")
    _log_acceptance(root, story.id, "changed", ref, now, now_hash, decision=row["id"], old=old)


def stamp(word: str, date: str, commit: str | None) -> str:
    """`yes (<date> @<sha7>)`: the evidence names the commit it ran on; outside git, `yes (<date>)`."""
    return f"{word} ({date}{f' @{commit[:7]}' if commit else ''})"


def run_story(root: Path, story: Artifact, *, date: str | None = None, write: bool = True) -> dict:
    """Run the story's Verify lines. `write=False` is the release re-check: it writes the report
    only and never a `Verified:` line, whatever the checkout holds."""
    cfg = load_config(root)
    date = date or today()
    commit = gitio.head(root)
    if write and commit is not None and (uncommitted := gitio.dirty(root)):
        # the evidence names a commit: a file the commit does not hold must not decide a criterion
        raise SystemExit("verify run checks a commit; commit or remove these first: " + ", ".join(uncommitted[:10]))
    marks: set[int] | None = None
    results = []
    for ac in story.acs:
        if not ac.verify or ac.verify == "manual":
            if marks is None:
                marks = manual_marks(root, story.id)
            results.append({"ac": ac.n, "kind": "manual", "pass": ac.passed and ac.n in marks,
                            "commit": commit, "exit_status": None})
            continue
        if not ac.verify.startswith("shell "):
            if write:
                set_verified(story, ac.n, f"no ({date}) - unknown Verify form")
            results.append({"ac": ac.n, "kind": "unknown", "pass": False, "commit": commit, "exit_status": None})
            continue
        cmd = ac.verify[len("shell "):]
        try:
            proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True,
                                  timeout=cfg["verify_timeout_sec"])
            ok, code = proc.returncode == 0, proc.returncode
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-3:]
        except subprocess.TimeoutExpired:
            ok, code, tail = False, None, [f"timeout after {cfg['verify_timeout_sec']}s"]
        if write:
            set_verified(story, ac.n, stamp("yes" if ok else "no", date, commit))
        results.append({"ac": ac.n, "kind": "shell", "pass": ok, "cmd": cmd, "tail": tail,
                        "commit": commit, "exit_status": code})
    report = {"story": story.id, "date": date, "results": results,
              "all_pass": all(r["pass"] for r in results)}
    rp = state_root(root) / ".ledger" / "verify-report.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    with locks.locked(root, "artifacts"):        # the lock of the story writers: no run's row is lost
        existing = json.loads(rp.read_text()) if rp.exists() else {}
        existing[story.id] = report
        rp.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")
    if write and cfg.get("transition_records"):
        # the record a `Verified:` line is held to (unrecorded_passes): which shell criteria passed, on which
        # commit, with which Verify lines
        shell = [r for r in results if r["kind"] == "shell"]
        checks, crit = checks_hash(story), criteria_map(story)
        _guard_changed_checks(root, story, crit, checks)
        memory.log_event(root, STAGE, AGENT, story.id, "info",
                         note=f"verify run commit={commit or 'none'} pass={','.join(str(r['ac']) for r in shell if r['pass'])} "
                              f"fail={','.join(str(r['ac']) for r in shell if not r['pass'])} checks={checks} acs={_acs_note(crit)}")
    return report


def run_base(root: Path) -> dict:
    """`nu-sdlc verify base`: the repo's test command on the base branch (after a merge), logged under
    the reserved name with the commit, so FAILED is computed from a record, not from a reply."""
    from . import profile
    prof = profile.effective(root)
    base = prof["base_branch"]
    if not base:
        raise SystemExit("no base branch found; a human sets `base_branch` in the profile")
    on = gitio.current_branch(root)
    if on != base:
        raise SystemExit(f"verify base runs on the base branch {base}; the checkout is on {on or 'a detached HEAD'}")
    if uncommitted := gitio.dirty(root):
        raise SystemExit("verify base checks a commit; commit or remove these first: " + ", ".join(uncommitted[:10]))
    if "test" not in prof["commands"]:
        raise SystemExit("no test command; a human sets `commands.test` in the profile")
    cmd = prof["commands"]["test"]
    if cmd is None:
        raise SystemExit("the test command is off (a human set it to null): nothing to run on the base branch")
    commit = gitio.head(root)
    timeout = load_config(root)["verify_timeout_sec"]
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=timeout)
        ok, tail = proc.returncode == 0, (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    except subprocess.TimeoutExpired:
        ok, tail = False, [f"timeout after {timeout}s"]
    note = f"verify base {'ok' if ok else 'fail'} commit={commit}" + ("" if ok else ": " + " | ".join(tail)[:300])
    memory.log_event(root, "12-release", AGENT, "", "info" if ok else "fail", note=note)
    return {"branch": base, "commit": commit, "cmd": cmd, "ok": ok, "tail": [] if ok else tail}


def _manual_ac(root: Path, story_id: str, n: int) -> tuple[Artifact, object]:
    story = find(root, story_id)
    ac = next((a for a in story.acs if a.n == n), None)
    if ac is None:
        raise SystemExit(f"{story_id} has no AC{n}")
    if ac.verify and ac.verify != "manual":
        raise SystemExit(f"AC{n} has an executable Verify line; run `nu-sdlc verify run` instead of marking it by hand")
    return story, ac


def mark_manual(root: Path, story_id: str, n: int, by: str | None = None, *, date: str | None = None) -> None:
    """A human confirms a manual criterion, after the passphrase at a terminal; the ledger event
    cites the authorization."""
    story, ac = _manual_ac(root, story_id, n)
    by = human.default_name(root, by)
    nonce = human.authorize(root, "verify-mark", f"{story_id}#AC{n}", by,
                            detail=f"mark {story_id} AC{n} as passed by hand: {human.show(ac.text)}")
    story, _ = _manual_ac(root, story_id, n)        # read again: the prompt may have waited
    set_verified(story, n, f"manual: {by} {date or today()}")
    memory.log_event(root, STAGE, AGENT, story_id, "info", note=f"manual AC{n} marked by {by} {human.cite(nonce)}")
