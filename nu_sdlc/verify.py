"""Execute a story's `Verify:` lines and stamp `Verified:`. The only writer of that line.

Verify forms:
    shell <command>      run in the repo root; exit 0 = pass
    manual               a human confirms with `nu-sdlc verify mark <story> --ac N --by <name>`
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import human
from .artifacts import Artifact, find, load_config, set_verified, state_root, today


def run_story(root: Path, story: Artifact, *, date: str | None = None) -> dict:
    cfg = load_config(root)
    date = date or today()
    results = []
    for ac in story.acs:
        if not ac.verify or ac.verify == "manual":
            results.append({"ac": ac.n, "kind": "manual", "pass": ac.passed})
            continue
        if not ac.verify.startswith("shell "):
            set_verified(story, ac.n, f"no ({date}) - unknown Verify form")
            results.append({"ac": ac.n, "kind": "unknown", "pass": False})
            continue
        cmd = ac.verify[len("shell "):]
        try:
            proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True,
                                  timeout=cfg["verify_timeout_sec"])
            ok = proc.returncode == 0
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-3:]
        except subprocess.TimeoutExpired:
            ok, tail = False, [f"timeout after {cfg['verify_timeout_sec']}s"]
        set_verified(story, ac.n, f"{'yes' if ok else 'no'} ({date})")
        results.append({"ac": ac.n, "kind": "shell", "pass": ok, "cmd": cmd, "tail": tail})
    report = {"story": story.id, "date": date, "results": results,
              "all_pass": all(r["pass"] for r in results)}
    rp = state_root(root) / ".ledger" / "verify-report.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(rp.read_text()) if rp.exists() else {}
    existing[story.id] = report
    rp.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")
    return report


def mark_manual(root: Path, story_id: str, n: int, by: str, *, date: str | None = None) -> None:
    human.require_human("verify mark")
    if human.override_name():
        by = f"{by} [NU_SDLC_HUMAN={human.override_name()}]"
    story = find(root, story_id)
    ac = next((a for a in story.acs if a.n == n), None)
    if ac is None:
        raise SystemExit(f"{story_id} has no AC{n}")
    if ac.verify and ac.verify != "manual":
        raise SystemExit(f"AC{n} has an executable Verify line; run `nu-sdlc verify run` instead of marking it by hand")
    set_verified(story, n, f"manual: {by} {date or today()}")
