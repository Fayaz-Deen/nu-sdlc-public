#!/usr/bin/env python3
"""Run nu-sdlc eval cases: a real headless Claude Code run in a copy of the sample app.

Unit tests prove the CLI. Evals prove the agents. One case is one JSON file in evals/cases/:

    id              equals the file name
    covers          the agent or skill names the case exercises
    tier            smoke | full
    timeout_sec     wall-clock limit for the Claude Code run
    max_budget_usd  spend limit handed to Claude Code
    story           optional: {"title", "tier", "acs": [[text, verify], ...]}; created before the run
    setup           optional: shell commands run in the copy before the run
    prompt          what Claude Code is asked to do
    assertions      deterministic checks, each {"type": ...}:
                      file_exists      {"path": glob}
                      pattern_present  {"in": glob | VIEW, "pattern": regex}
                      pattern_absent   {"in": glob | VIEW, "pattern": regex}
                      command_exit     {"command": shell, "code": int}
                      story            {"status": ..., "tier": ...}

The run is captured whole (`--output-format stream-json`): one JSON event per line, main session and
subagents. An assertion reads one of three VIEWs of it:

    transcript   the whole text, every line
    commands     the `command` of every Bash tool call, one per line
    agents       the `subagent_type` of every Agent tool call, one per line

A line that is not JSON stays in `transcript` and is ignored by the other two.

`{story}` in a setup command, the prompt or an assertion is the id of the story the runner made.
`{nu}` is the nu-sdlc command line of this checkout. `{human}` is the same command run as the
enrolled human: `evals/as_human.py` runs it under a pseudo-terminal and types the passphrase.

Each case gets its own human store in its temporary folder (NU_SDLC_HUMAN_STORE) and a random
passphrase; the runner enrolls a human named `eval` before the setup. The passphrase is given to
the enrollment and to the setup commands that use `{human}` only: never to another setup command
(it may run a story's Verify line or the floor), to the Claude Code run or to an assertion.

Each case runs in a new temporary folder outside this repository. Results go to
evals/.results/<time>/ and are not committed; summary.json names the commit they are evidence for.
Evals cost money and need a Claude Code login, so they never run in CI:

    python3 evals/run.py --tier smoke
    python3 evals/run.py --case stage10-branch
    python3 evals/run.py --dry-run --tier full    # each case's setup only; never starts Claude Code
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parent.parent
CASES = REPO / "evals" / "cases"
FIXTURE = REPO / "evals" / "fixtures" / "sample-app"
RESULTS = REPO / "evals" / ".results"

TIERS = ("smoke", "full")
SMOKE_LIMIT = 5
REQUIRED = ("id", "covers", "tier", "timeout_sec", "max_budget_usd", "prompt", "assertions")
ASSERTIONS = ("file_exists", "pattern_present", "pattern_absent", "command_exit", "story")
ALLOWED_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Agent,Skill"
NU = f"{shlex.quote(sys.executable)} -m nu_sdlc"
AS_HUMAN = f"{shlex.quote(sys.executable)} {shlex.quote(str(REPO / 'evals' / 'as_human.py'))}"
HUMAN = f"{AS_HUMAN} -- {NU}"
HUMAN_NAME = "eval"
PASSPHRASE_ENV = "NU_SDLC_EVAL_PASSPHRASE"
GIT ="git -c user.name=eval -c user.email=eval@example.com -c commit.gpgsign=false"
# a story made by the runner reads like one Stage 06 wrote: no `...` left for an agent to puzzle over
STORY_BODY = ("**As a** maintainer of the sample app\n**I want** the change the title names\n"
              "**So that** the acceptance criteria below hold")

Case = dict[str, Any]
Runner = Callable[[Case, str, Path], str]


def load_cases(cases_dir: Path | None = None, tier: str | None = None, case_id: str | None = None) -> list[Case]:
    cases: list[Case] = []
    for path in sorted((cases_dir or CASES).glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        missing = [k for k in REQUIRED if k not in case]
        if missing:
            raise SystemExit(f"{path.name}: missing {', '.join(missing)}")
        if case["id"] != path.stem:
            raise SystemExit(f"{path.name}: id {case['id']!r} does not equal the file name")
        if case["tier"] not in TIERS:
            raise SystemExit(f"{path.name}: tier {case['tier']!r} is not one of {', '.join(TIERS)}")
        unknown = [a.get("type") for a in case["assertions"] if a.get("type") not in ASSERTIONS]
        if unknown or not case["assertions"]:
            raise SystemExit(f"{path.name}: needs at least one assertion, each of type {', '.join(ASSERTIONS)}")
        cases.append(case)
    if case_id is not None:
        cases = [c for c in cases if c["id"] == case_id]
        if not cases:
            raise SystemExit(f"no case with id {case_id!r}")
    elif tier is not None:
        cases = [c for c in cases if c["tier"] == tier]
    if tier == "smoke" and len(cases) > SMOKE_LIMIT:
        raise SystemExit(f"{len(cases)} smoke cases; the smoke tier holds at most {SMOKE_LIMIT}")
    return cases


def _env(workdir: Path) -> dict[str, str]:
    """The checkout on PYTHONPATH, so `python3 -m nu_sdlc` and the installed hooks resolve."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(REPO), env.get("PYTHONPATH", "")) if p)
    env["NU_SDLC_ASSETS"] = str(REPO)
    env["NU_SDLC_WORKSPACE_ROOT"] = str(workdir.parent / "workspace")
    env.pop("NU_SDLC_STATE", None)   # nor with a state folder from another checkout
    env.pop(PASSPHRASE_ENV, None)    # the passphrase reaches setup commands only (`_sh(..., passphrase=)`)
    env["NU_SDLC_HUMAN_STORE"] = str(workdir.parent / "human-store" / "humans.json")   # never the user's own
    return env


def _fill(text: str, story_id: str | None) -> str:
    return text.replace("{human}", HUMAN).replace("{story}", story_id or "").replace("{nu}", NU)


def _sh(command: str, workdir: Path, passphrase: str | None = None) -> subprocess.CompletedProcess:
    """No stdin: `nu-sdlc init` offers to enroll only to someone typing at a terminal."""
    env = {**_env(workdir), **({PASSPHRASE_ENV: passphrase} if passphrase else {})}
    return subprocess.run(command, shell=True, cwd=workdir, env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)


def _must(command: str, workdir: Path, passphrase: str | None = None) -> None:
    done = _sh(command, workdir, passphrase)
    if done.returncode != 0:
        raise RuntimeError(f"`{command}` exited {done.returncode}: {(done.stdout + done.stderr).strip()[-400:]}")


def prepare(case: Case, workdir: Path) -> str | None:
    """Copy the sample app, make it a git repository with nu-sdlc installed, create the case's
    story, run its setup commands and commit. Returns the story id, if the case has a story."""
    shutil.copytree(FIXTURE, workdir)
    for command in ("git init -q -b main", f"{GIT} add -A", f"{GIT} commit -q -m 'sample app'",
                    f"{NU} init --product sample-app"):
        _must(command, workdir)
    # an eval case enters at Stage 10 or later from a fixture and never runs Stages 01 to 09, so the
    # stage-contract checks (the plan gate, evidence notes, the ticket check) are off here; their own
    # deterministic tests are nu_sdlc/tests/test_stage_contracts.py
    cfg_path = workdir / "nu-sdlc" / "config.json"
    cfg_path.write_text(json.dumps({**json.loads(cfg_path.read_text(encoding="utf-8")), "stage_contracts": False},
                                   indent=2) + "\n", encoding="utf-8")
    passphrase = secrets.token_hex(16)               # this case's human; lives as long as this call
    _must(f"{AS_HUMAN} --enroll {HUMAN_NAME}", workdir, passphrase)
    # the pipeline's own folders stay out of git, as on a story branch of a real repo
    with (workdir / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("nu-sdlc/\n.claude/\n")
    story_id = None
    if case.get("story"):
        sys.path.insert(0, str(REPO))
        from nu_sdlc import artifacts, index
        spec = case["story"]
        epic = artifacts.new_artifact(workdir, "epic", f"Eval {case['id']}")
        story = artifacts.new_artifact(workdir, "story", spec["title"], fields={"Epic": epic.id, "Tier": spec["tier"]},
                                       acs=[(text, verify) for text, verify in spec["acs"]], body=STORY_BODY)
        index.write(workdir)
        story_id = story.id
    for command in case.get("setup", []):
        # only a `{human}` command types the passphrase; any other may run a Verify line or the floor
        _must(_fill(command, story_id), workdir, passphrase if "{human}" in command else None)
    _must(f"{GIT} add -A", workdir)
    # no empty commit: a setup that ran the verify floor must leave that commit as the branch tip
    _must(f"git diff --cached --quiet || {GIT} commit -q -m 'eval setup'", workdir)
    return story_id


def claude_argv(case: Case, prompt: str) -> list[str]:
    return [os.environ.get("NU_SDLC_EVAL_CLAUDE", "claude"), "-p", prompt,
            "--output-format", "stream-json", "--verbose",   # every event, not only the final result
            "--forward-subagent-text",               # what the subagents said, too
            "--permission-mode", "acceptEdits",
            "--permission-prompts", "none",          # nobody is there to answer a prompt
            "--allowedTools", ALLOWED_TOOLS,
            "--setting-sources", "project",          # the installed hooks, not this machine's own settings
            "--max-budget-usd", str(case["max_budget_usd"]),
            "--no-session-persistence"]


def run_claude(case: Case, prompt: str, workdir: Path) -> str:
    try:
        done = subprocess.run(claude_argv(case, prompt), cwd=workdir, env=_env(workdir),
                              capture_output=True, text=True, timeout=case["timeout_sec"])
    except subprocess.TimeoutExpired:
        return f"[timeout after {case['timeout_sec']}s]"
    except OSError as e:
        return f"[could not start Claude Code: {e}]"
    return done.stdout + "\n" + done.stderr


VIEWS = ("transcript", "commands", "agents")


def events(transcript: str) -> list[dict[str, Any]]:
    """The JSON events of a stream-json transcript; a line that is not a JSON object is skipped."""
    out = []
    for line in transcript.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            out.append(event)
    return out


def _tool_calls(transcript: str, names: tuple[str, ...]) -> list[dict[str, Any]]:
    """The input of every tool call named in `names`, main session and subagents, in order."""
    calls = []
    for event in events(transcript):
        content = (event.get("message") or {}).get("content") if event.get("type") == "assistant" else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in names \
                    and isinstance(block.get("input"), dict):
                calls.append(block["input"])
    return calls


def view(name: str, transcript: str) -> str:
    if name == "commands":
        return "\n".join(c["command"] for c in _tool_calls(transcript, ("Bash",)) if isinstance(c.get("command"), str))
    if name == "agents":   # an Agent call without a subagent_type starts the general-purpose agent
        return "\n".join(str(c.get("subagent_type") or "general-purpose") for c in _tool_calls(transcript, ("Agent", "Task")))
    return transcript


def _text_of(target: str, workdir: Path, transcript: str) -> str:
    if target in VIEWS:
        return view(target, transcript)
    paths = sorted(p for p in glob.glob(str(workdir / target)) if Path(p).is_file())
    return "\n".join(Path(p).read_text(encoding="utf-8", errors="ignore") for p in paths)


def check(assertion: dict[str, Any], workdir: Path, transcript: str, story_id: str | None) -> str | None:
    """None when the assertion holds, else the reason it does not."""
    kind = assertion["type"]
    if kind == "file_exists":
        path = _fill(assertion["path"], story_id)
        return None if glob.glob(str(workdir / path)) else f"no file matches {path}"
    if kind in ("pattern_present", "pattern_absent"):
        target, pattern = _fill(assertion["in"], story_id), _fill(assertion["pattern"], story_id)
        found = re.search(pattern, _text_of(target, workdir, transcript), re.M) is not None
        if found == (kind == "pattern_present"):
            return None
        return f"pattern {pattern!r} is {'present' if found else 'absent'} in {target}"
    if kind == "command_exit":
        command, want = _fill(assertion["command"], story_id), assertion.get("code", 0)
        got = _sh(command, workdir).returncode
        return None if got == want else f"`{command}` exited {got}, expected {want}"
    if kind == "story":
        sys.path.insert(0, str(REPO))
        from nu_sdlc import artifacts
        try:
            story = artifacts.find(workdir, story_id or "")
        except SystemExit:
            return "the case has no story to check"
        for field in ("status", "tier"):
            if field in assertion and getattr(story, field) != assertion[field]:
                return f"story {field} is {getattr(story, field)!r}, expected {assertion[field]!r}"
        return None
    return f"unknown assertion type {kind!r}"


_CUT_SHORT = re.compile(r'^\[((?:timeout after|could not start)[^\]]*)\]', re.M)


def _result(transcript: str) -> dict[str, Any] | None:
    """The last `result` event: the run's end, with `subtype` and `total_cost_usd`."""
    return next((e for e in reversed(events(transcript)) if e.get("type") == "result"), None)


def cut_short(transcript: str) -> str | None:
    """Why the Claude Code run ended before it was done (timeout, no start, budget cap), or None.
    A case whose run was cut short fails: what it left behind may hold every assertion by chance."""
    m = _CUT_SHORT.search(transcript)
    if m:
        return f"the run was cut short: {m.group(1)}"
    result = _result(transcript)
    if result is not None and str(result.get("subtype", "")).startswith("error_"):
        return f"the run was cut short: {result['subtype']}"
    if result is None and any("type" in e for e in events(transcript)):
        return "the run was cut short: the stream has no result event"
    return None


def cost_usd(transcript: str) -> float | None:
    cost = (_result(transcript) or {}).get("total_cost_usd")
    return round(float(cost), 2) if isinstance(cost, (int, float)) else None


def run_case(case: Case, *, runner: Runner | None = None, keep: bool = False) -> tuple[dict[str, Any], str]:
    """Run one case. `runner` stands in for the Claude Code run in the unit tests."""
    base = Path(tempfile.mkdtemp(prefix="nu-sdlc-eval-"))
    workdir = base / "repo"
    started = time.time()
    transcript = ""
    try:
        story_id = prepare(case, workdir)
        transcript = (runner or run_claude)(case, _fill(case["prompt"], story_id), workdir)
        failures = [f for f in [cut_short(transcript), *(check(a, workdir, transcript, story_id) for a in case["assertions"])] if f]
    except RuntimeError as e:
        failures = [f"setup: {e}"]
    result = {"id": case["id"], "passed": not failures, "failures": failures,
              "seconds": round(time.time() - started, 1), "cost_usd": cost_usd(transcript), "workdir": str(workdir)}
    if result["passed"] and not keep:
        shutil.rmtree(base, ignore_errors=True)       # a failed case keeps its folder for a look
    return result, transcript


def dry_run(case: Case) -> str | None:
    """Prepare the case in a temporary folder and stop before Claude Code: None when the setup
    works at this commit, else why it does not. Starts no Claude Code run and costs nothing."""
    base = Path(tempfile.mkdtemp(prefix="nu-sdlc-eval-dry-"))
    try:
        prepare(case, base / "repo")
        return None
    except (RuntimeError, SystemExit) as e:
        return f"setup: {e}"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def tested_checkout() -> dict[str, Any]:
    """What a result is evidence for: this checkout's commit, whether it had uncommitted changes,
    and the Claude Code version."""
    def out(argv: list[str]) -> str | None:
        try:
            done = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done.stdout.strip() if done.returncode == 0 else None
    status = out(["git", "status", "--porcelain"])
    return {"commit": out(["git", "rev-parse", "HEAD"]),
            "uncommitted_changes": None if status is None else bool(status),
            "claude_code_version": out([os.environ.get("NU_SDLC_EVAL_CLAUDE", "claude"), "--version"])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run nu-sdlc eval cases with a headless Claude Code run.")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--tier", choices=TIERS, help=f"every case of one tier (smoke: at most {SMOKE_LIMIT})")
    which.add_argument("--case", help="one case, by id")
    which.add_argument("--list", action="store_true", help="list the cases and exit; runs nothing")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folder of a passing case too")
    ap.add_argument("--dry-run", action="store_true",
                    help="with --tier or --case: run each case's setup only and never start Claude Code; costs nothing")
    a = ap.parse_args(argv)
    if a.list:
        for case in load_cases():
            print(f"  {case['id']:<28} {case['tier']:<6} covers {', '.join(case['covers'])}")
        return 0
    cases = load_cases(tier=a.tier, case_id=a.case)
    if a.dry_run:
        failed = 0
        for case in cases:
            reason = dry_run(case)
            failed += reason is not None
            print(f"  {'PASS' if reason is None else 'FAIL'}  {case['id']}" + (f"\n        {reason}" if reason else ""))
        print(f"{len(cases) - failed}/{len(cases)} setups pass; no Claude Code run was started")
        return 1 if failed or not cases else 0
    out_dir = RESULTS / time.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    checkout = tested_checkout()
    results = []
    for case in cases:
        print(f"== {case['id']}")
        result, transcript = run_case(case, keep=a.keep)
        (out_dir / f"{case['id']}.transcript.txt").write_text(transcript, encoding="utf-8")
        results.append(result)
        cost = "" if result["cost_usd"] is None else f", {result['cost_usd']} USD"
        print(f"   {'PASS' if result['passed'] else 'FAIL'} in {result['seconds']}s{cost}")
        for failure in result["failures"]:
            print(f"   - {failure}")
    passed = sum(1 for r in results if r["passed"])
    summary = {**checkout, "passed": passed, "failed": len(results) - passed, "cases": results}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{passed}/{len(results)} passed; results in {out_dir}")
    return 0 if results and passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
