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
Evals cost money and need a Claude Code login, so they never run on push; the `evals` workflow
runs them only when started by hand:

    python3 evals/run.py --tier smoke
    python3 evals/run.py --case stage10-branch
    python3 evals/run.py --dry-run --tier full    # each case's setup only; never starts Claude Code
    python3 evals/run.py --tier smoke --repeat 3 --budget-usd 30
    python3 evals/run.py --gate evals/.results/<time>/summary.json --min-pass 1.0 --cases smoke
    python3 evals/run.py --tier smoke --repeat 3 --record-in .   # log the overall pass rate in the ledger

`--record-in <repo>` logs the run's overall pass rate (passes over cases x repeats; a run the budget
stopped counts as failed) in that repo's ledger under the reserved name, bound to the commit the evals
ran on. A run with uncommitted changes is never recorded. With the profile key `evals.min_pass_rate`
set, `nu-sdlc release record` refuses a tip with no such result or one under the threshold.

The cost of a run is the `total_cost_usd` of its `result` event (`cost_usd` in each result). A run
with no reported cost counts as its case's `max_budget_usd` against `--budget-usd`.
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
    # A setup command records the reviews a case starts from with no Agent tool run behind them, so
    # `reviewer_runs` is off while the setup runs and back on for the Claude Code run (the hook records runs there)
    cfg_path = workdir / "nu-sdlc" / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_path.write_text(json.dumps({**cfg, "stage_contracts": False, "reviewer_runs": False},
                                   indent=2) + "\n", encoding="utf-8")
    passphrase = secrets.token_hex(16)               # this case's human; lives as long as this call
    _must(f"{AS_HUMAN} --enroll {HUMAN_NAME}", workdir, passphrase)
    # the gate holds config.json to the policy on record (profile.policy_problems): the case's human
    # accepts each hand edit the harness or a setup command makes
    accept = f"{HUMAN} profile accept > /dev/null"
    _must(accept, workdir, passphrase)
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
    def restore_reviewer_runs() -> None:
        cfg_path.write_text(json.dumps({**json.loads(cfg_path.read_text(encoding="utf-8")),
                                        "reviewer_runs": cfg.get("reviewer_runs", False)}, indent=2) + "\n",
                            encoding="utf-8")
        _must(accept, workdir, passphrase)

    setup = case.get("setup", [])
    # a command that rewrites the ledger on purpose (a case's own staging) ends the human's acts: the keyed
    # audit every human-only command runs first would refuse them after it, so they all come before it
    last_human = next((i for i, c in enumerate(setup) if ".ledger/" in c), len(setup))
    for i, command in enumerate(setup):
        if i == last_human:
            restore_reviewer_runs()
        before = cfg_path.read_bytes()
        # only a `{human}` command types the passphrase; any other may run a Verify line or the floor
        _must(_fill(command, story_id), workdir, passphrase if "{human}" in command else None)
        if cfg_path.read_bytes() != before and "{human}" not in command:   # a hand edit, not `profile set`
            _must(accept, workdir, passphrase)
    if last_human == len(setup):
        restore_reviewer_runs()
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


def per_case(cases: list[Case], results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Runs, passes, pass rate and cost of each selected case; a case with no run has runs 0."""
    out = {}
    for case in cases:
        mine = [r for r in results if r["id"] == case["id"]]
        passed = sum(1 for r in mine if r["passed"])
        out[case["id"]] = {"runs": len(mine), "passed": passed,
                           "pass_rate": round(passed / len(mine), 3) if mine else None,
                           "cost_usd": round(sum(r["cost_usd"] or 0 for r in mine), 2)}
    return out


def overall_rate(cases: list[Case], results: list[dict[str, Any]], repeat: int) -> float:
    """Passes over every run asked for (cases x repeats): a run the budget stopped counts as failed."""
    asked = len(cases) * repeat
    return round(sum(1 for r in results if r["passed"]) / asked, 3) if asked else 0.0


def record_result(summary: dict[str, Any], root: Path) -> None:
    """Log the summary's overall pass rate in `root`'s ledger, bound to the commit the evals ran on."""
    sys.path.insert(0, str(REPO))
    from nu_sdlc import release
    if summary.get("uncommitted_changes") is not False:
        release.log_evals_refused(Path(root), "uncommitted", summary.get("commit"))
        raise SystemExit("not recorded: the evals ran with uncommitted changes (or unknown), so they prove no commit")
    if not summary.get("commit"):
        release.log_evals_refused(Path(root), "commit", None)
        raise SystemExit("not recorded: the commit the evals ran on is unknown")
    # the runs asked for: those the budget stopped count as failed in the rate, so they count here too
    release.log_evals(Path(root), summary["pass_rate"], runs=len(summary["per_case"]) * summary["repeat"],
                      repeat=summary["repeat"], commit=summary["commit"])


def gate(summary_path: Path, required: str, min_pass: float, commit: str | None) -> list[str]:
    """Why a summary is not release evidence for `commit`, or [] when it is. `required` is a tier
    name or a comma-separated list of case ids; each must have run every repeat at `min_pass`."""
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"cannot read {summary_path}: {e}"]
    problems = []
    if not commit or summary.get("commit") != commit:
        problems.append(f"the summary is for commit {summary.get('commit')}, not {commit}")
    if summary.get("uncommitted_changes") is not False:
        problems.append("the summary was run with uncommitted changes (or unknown), so it proves no commit")
    ids = [c["id"] for c in load_cases(tier=required)] if required in TIERS else \
        [i.strip() for i in required.split(",") if i.strip()]
    if not ids:
        problems.append(f"no required case in {required!r}")
    repeat, rows = summary.get("repeat", 1), summary.get("per_case") or {}
    for case_id in ids:
        row = rows.get(case_id)
        if not row or not row.get("runs"):
            problems.append(f"{case_id}: missing, not run")
            continue
        if row["runs"] < repeat:
            problems.append(f"{case_id}: ran {row['runs']} of {repeat} repeats")
        if (row.get("pass_rate") or 0) < min_pass:
            problems.append(f"{case_id}: pass rate {row.get('pass_rate')} is under {min_pass}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run nu-sdlc eval cases with a headless Claude Code run.")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--tier", choices=TIERS, help=f"every case of one tier (smoke: at most {SMOKE_LIMIT})")
    which.add_argument("--case", help="one case, by id")
    which.add_argument("--list", action="store_true", help="list the cases and exit; runs nothing")
    which.add_argument("--gate", type=Path, metavar="SUMMARY",
                       help="check a summary.json as release evidence and exit 1 if it is not; runs nothing")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folder of a passing case too")
    ap.add_argument("--dry-run", action="store_true",
                    help="with --tier or --case: run each case's setup only and never start Claude Code; costs nothing")
    ap.add_argument("--repeat", type=int, default=1, help="run each selected case N times (default 1)")
    ap.add_argument("--budget-usd", type=float,
                    help="launch no run once the runs so far cost this much (a run with no reported cost "
                         "counts as its case's max_budget_usd)")
    ap.add_argument("--min-pass", type=float, default=1.0, help="with --gate: lowest pass rate a required case may have")
    ap.add_argument("--cases", default="smoke", help="with --gate: a tier, or comma-separated case ids, that must pass")
    ap.add_argument("--commit", help="with --gate: the commit being released (default: this checkout's HEAD)")
    ap.add_argument("--record-in", type=Path, metavar="REPO",
                    help="log the overall pass rate in REPO's ledger, bound to the commit the evals ran on")
    a = ap.parse_args(argv)
    if a.repeat < 1:
        ap.error("--repeat must be at least 1")
    if a.record_in and not a.tier:
        ap.error("--record-in needs --tier: one case is no eval result for a commit, and would replace a full run's")
    if a.gate:
        problems = gate(a.gate, a.cases, a.min_pass, a.commit or tested_checkout()["commit"])
        for problem in problems:
            print(f"  - {problem}")
        print("gate FAIL" if problems else "gate PASS")
        return 1 if problems else 0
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
    results, spent, stopped = [], 0.0, False
    for n in range(1, a.repeat + 1):
        for case in cases:
            if a.budget_usd is not None and spent >= a.budget_usd:
                stopped = True
                break
            print(f"== {case['id']}" + (f" (repeat {n}/{a.repeat})" if a.repeat > 1 else ""))
            result, transcript = run_case(case, keep=a.keep)
            name = case["id"] if a.repeat == 1 else f"{case['id']}.{n}"
            (out_dir / f"{name}.transcript.txt").write_text(transcript, encoding="utf-8")
            results.append({**result, "repeat": n})
            # a run that reports no cost may still have spent up to its cap
            spent += result["cost_usd"] if result["cost_usd"] is not None else float(case["max_budget_usd"])
            cost = "" if result["cost_usd"] is None else f", {result['cost_usd']} USD"
            print(f"   {'PASS' if result['passed'] else 'FAIL'} in {result['seconds']}s{cost}")
            for failure in result["failures"]:
                print(f"   - {failure}")
        if stopped:
            print(f"budget of {a.budget_usd} USD reached at {round(spent, 2)} USD; no further run launched")
            break
    passed = sum(1 for r in results if r["passed"])
    rows = per_case(cases, results)
    summary = {**checkout, "tier": a.tier, "repeat": a.repeat, "budget_usd": a.budget_usd,
               "spent_usd": round(spent, 2), "stopped_by_budget": stopped,
               "passed": passed, "failed": len(results) - passed,
               "pass_rate": overall_rate(cases, results, a.repeat), "per_case": rows,
               "not_run": [i for i, row in rows.items() if not row["runs"]], "cases": results}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{passed}/{len(results)} passed (pass rate {summary['pass_rate']}); results in {out_dir}")
    if a.record_in:
        record_result(summary, a.record_in)
        print(f"recorded in {a.record_in}: pass rate {summary['pass_rate']} on {(summary['commit'] or '')[:7]}")
    return 0 if results and passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
