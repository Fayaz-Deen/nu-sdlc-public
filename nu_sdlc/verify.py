"""Execute a story's `Verify:` lines and stamp `Verified:`. The only writer of that line.

Verify forms:
    shell <command>      run in the repo root; exit 0 = pass
    manual               a human confirms with `nu-sdlc verify mark <story> --ac N [--by <name>]`

A manual criterion counts only when the ledger holds the event `verify mark` writes under the
reserved agent name `nu-sdlc` (which `nu-sdlc log` refuses): a hand-written `manual:` line does not.
That event cites the human's authorization, which the gate checks (human.problems).
Each row of the report carries the commit it ran on and the command's exit status.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import gitio, human, memory
from .artifacts import Artifact, find, load_config, set_verified, state_root, today

STAGE = "11-verification"
AGENT = "nu-sdlc"
_MARK_NOTE = re.compile(r"^manual AC(\d+) marked by ")


def manual_marks(root: Path, story_id: str) -> set[int]:
    """The criteria of the story that `verify mark` marked, from its ledger events."""
    return {int(m.group(1)) for e in memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)
            if e["outcome"] == "info" and (m := _MARK_NOTE.match(e["note"]))}


def run_story(root: Path, story: Artifact, *, date: str | None = None) -> dict:
    cfg = load_config(root)
    date = date or today()
    commit = gitio.head(root)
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
        set_verified(story, ac.n, f"{'yes' if ok else 'no'} ({date})")
        results.append({"ac": ac.n, "kind": "shell", "pass": ok, "cmd": cmd, "tail": tail,
                        "commit": commit, "exit_status": code})
    report = {"story": story.id, "date": date, "results": results,
              "all_pass": all(r["pass"] for r in results)}
    rp = state_root(root) / ".ledger" / "verify-report.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(rp.read_text()) if rp.exists() else {}
    existing[story.id] = report
    rp.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")
    return report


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
