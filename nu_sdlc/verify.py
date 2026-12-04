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
