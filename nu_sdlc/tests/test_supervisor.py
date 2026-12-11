"""scripts/run.sh, the unattended supervisor (roadmap 2.1): it gets its work from `nu-sdlc next` and
launches a fake `claude` on PATH. The CLI runs as a subprocess, so the conftest stub of
`no_human_yet` does not reach it: a test that wants work enrolls the test human for real."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_loop import epic, root, story  # noqa: E402,F401  (fixtures and the story helper)

REPO = Path(__file__).resolve().parents[2]
RUN_SH = REPO / "scripts" / "run.sh"

FAKE_CLAUDE = """#!{python}
import json, os, sys, time
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "die":
    sys.exit(1)
if mode == "limit" and "--model" not in sys.argv:
    print(json.dumps({{"type": "rate_limit_event",
                      "rate_limit_info": {{"status": "rejected", "resetsAt": int(time.time()) + 3600}}}}))
    print(json.dumps({{"type": "result", "is_error": True, "api_error_status": 429, "result": "limit"}}))
    sys.exit(1)
print(json.dumps({{"type": "result", "is_error": False, "result": "done"}}))
"""


def supervise(root, tmp_path_factory, mode="ok", **env_over):
    """Run the supervisor once in `root`; return (each claude call's argv, the supervisor log)."""
    bin_dir = tmp_path_factory.mktemp("bin")
    fake = bin_dir / "claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable))
    fake.chmod(0o755)
    calls = bin_dir / "calls.jsonl"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_CALLS": str(calls),
           "FAKE_MODE": mode, "PYTHONPATH": str(REPO), "NU_SDLC_PYTHON": sys.executable,
           "NU_SDLC_CMD": f"{sys.executable} -m nu_sdlc", "NU_SDLC_PAUSE_BASE": "0", "NU_SDLC_MAX_RUNS": "1",
           **env_over}
    subprocess.run(["bash", str(RUN_SH)], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    sup = root / "nu-sdlc" / ".ledger" / "supervisor"
    got = [json.loads(ln) for ln in calls.read_text().splitlines()] if calls.exists() else []
    assert not (sup / "runner.pid").exists()
    return got, (sup / "supervisor.log").read_text()


def test_no_human_enrolled_launches_nothing(root, epic, tmp_path_factory):
    story(root, epic)
    calls, log = supervise(root, tmp_path_factory)
    assert calls == [] and "awaiting a human: no human is enrolled" in log


def test_one_story_is_one_launch_in_accept_edits_mode(root, epic, as_human, tmp_path_factory):
    s = story(root, epic)
    calls, log = supervise(root, tmp_path_factory)
    assert len(calls) == 1
    argv = calls[0]
    assert argv[0] == "-p" and argv[1].startswith(f"/nu-sdlc run {s.id}\n")
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert "--session-id" in argv and "--model" not in argv
    assert f"launch 1 of 1 for {s.id}" in log and "supervisor finished after 1 run(s)" in log


def test_stop_file_launches_nothing(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    sup = root / "nu-sdlc" / ".ledger" / "supervisor"
    sup.mkdir(parents=True)
    (sup / "stop").touch()
    calls, log = supervise(root, tmp_path_factory)
    assert calls == [] and "stop file found" in log


def test_usage_limit_moves_the_next_launch_to_the_fallback_model(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    calls, log = supervise(root, tmp_path_factory, mode="limit")
    assert len(calls) == 2 and "--model" not in calls[0]
    assert calls[1][calls[1].index("--model") + 1] == "claude-opus-5-5"
    assert "usage limit on default" in log and "run 1 not counted" in log


def test_five_fast_deaths_give_up(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    calls, log = supervise(root, tmp_path_factory, mode="die", NU_SDLC_MAX_RUNS="10")
    assert len(calls) == 5 and "giving up" in log
