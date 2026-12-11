"""scripts/run.sh, the unattended supervisor (roadmap 2.1): it gets its work from `nu-sdlc next` and
launches a fake `claude` on PATH. The CLI runs as a subprocess, so the conftest stub of
`no_human_yet` does not reach it: a test that wants work enrolls the test human for real."""

import json
import os
import signal
import subprocess
import sys
import time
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
with open(os.environ["FAKE_CALLS"]) as f:
    n = len(f.read().splitlines())          # this call's number, 1 first
if mode == "die":
    sys.exit(1)
if mode == "hang_first" and n == 1:
    # starts Stage 09 on its story, then hangs until it is killed
    sid = sys.argv[2].split()[2]
    os.system(f"{{os.environ['NU_SDLC_CMD']}} log 09-planning nu-architect {{sid}} started >/dev/null 2>&1")
    with open(os.environ["FAKE_PID"], "w") as f:
        f.write(str(os.getpid()))
    time.sleep(300)
if mode == "limit_twice" and n <= 2:
    reset = int(time.time()) + int(os.environ.get("FAKE_RESET_IN", "3600"))
    print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": {{"status": "rejected", "resetsAt": reset}}}}))
    print(json.dumps({{"type": "result", "is_error": True, "api_error_status": 429, "result": "limit"}}))
    sys.exit(1)
if mode == "limit" and "--model" not in sys.argv:
    print(json.dumps({{"type": "rate_limit_event",
                      "rate_limit_info": {{"status": "rejected", "resetsAt": int(time.time()) + 3600}}}}))
    print(json.dumps({{"type": "result", "is_error": True, "api_error_status": 429, "result": "limit"}}))
    sys.exit(1)
print(json.dumps({{"type": "result", "is_error": False, "result": "done", "total_cost_usd": 0.25,
                  "duration_ms": 900, "usage": {{"input_tokens": 50, "output_tokens": 9}}, "modelUsage": {{"model-a": {{}}}}}}))
"""


def fake_env(tmp_path_factory, mode="ok", **env_over):
    """A fake `claude` first on PATH, and the supervisor's settings for a fast test run."""
    bin_dir = tmp_path_factory.mktemp("bin")
    fake = bin_dir / "claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable))
    fake.chmod(0o755)
    return {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_CALLS": str(bin_dir / "calls.jsonl"), "FAKE_PID": str(bin_dir / "claude.pid"),
            "FAKE_MODE": mode, "PYTHONPATH": str(REPO), "NU_SDLC_PYTHON": sys.executable,
            "NU_SDLC_CMD": f"{sys.executable} -m nu_sdlc", "NU_SDLC_PAUSE_BASE": "0", "NU_SDLC_MAX_RUNS": "1",
            **env_over}


def calls_of(env):
    calls = Path(env["FAKE_CALLS"])
    return [json.loads(ln) for ln in calls.read_text().splitlines()] if calls.exists() else []


def sup_dir(root):
    return root / "nu-sdlc" / ".ledger" / "supervisor"


def supervise(root, tmp_path_factory, mode="ok", env=None, **env_over):
    """Run the supervisor once in `root`; return (each claude call's argv, the supervisor log)."""
    env = env or fake_env(tmp_path_factory, mode, **env_over)
    subprocess.run(["bash", str(RUN_SH)], cwd=root, env=env, capture_output=True, text=True, timeout=120)
    assert not (sup_dir(root) / "runner.pid").exists()
    return calls_of(env), (sup_dir(root) / "supervisor.log").read_text()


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
    # headless: nobody answers a prompt, so the tools are allowed up front and the project's hooks apply
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    assert argv[argv.index("--allowedTools") + 1] == "Bash,Read,Write,Edit,Glob,Grep,Agent,Skill"
    assert argv[argv.index("--setting-sources") + 1] == "project"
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


def test_each_session_records_its_provider_usage_on_the_story(root, epic, as_human, tmp_path_factory):
    from nu_sdlc import memory, usage
    s = story(root, epic)
    supervise(root, tmp_path_factory)
    [run] = usage.runs(memory.read_events(root))
    assert run["story"] == s.id and run["source"] == "provider" and run["usd"] == 0.25 and run["model"] == "model-a"


def test_a_session_with_no_result_line_records_no_usage(root, epic, as_human, tmp_path_factory):
    from nu_sdlc import memory, usage
    story(root, epic)
    supervise(root, tmp_path_factory, mode="die")
    assert usage.runs(memory.read_events(root)) == []


# ---------- roadmap 4.3: live restarts and the usage limit (audit STRESS-TEST-RESULTS rows 1, 8, 9) ----------
# Real processes: the supervisor, the CLI and a fake `claude` that hangs until it is killed with SIGKILL.

def wait_for(cond, secs=60):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return
        time.sleep(0.2)
    raise AssertionError(f"timed out after {secs}s")


def start(root, env):
    return subprocess.Popen(["bash", str(RUN_SH)], cwd=root, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kill_fake(env):
    os.kill(int(Path(env["FAKE_PID"]).read_text()), signal.SIGKILL)


def handed(root, env, claimant="supervisor"):
    """What `next` hands this claimant now: (exit code, the first story's row)."""
    r = subprocess.run([sys.executable, "-m", "nu_sdlc", "--root", str(root), "next", "--parallel", "1",
                        "--claimant", claimant], env=env, capture_output=True, text=True)
    rows = json.loads(r.stdout).get("stories") or [{}] if r.stdout.strip() else [{}]
    return r.returncode, rows[0]


def test_a_session_killed_mid_run_is_relaunched_on_the_same_story_and_stage(root, epic, as_human,
                                                                            tmp_path_factory):
    from nu_sdlc import claims
    s = story(root, epic)
    env = fake_env(tmp_path_factory, "hang_first", NU_SDLC_MAX_RUNS="2")
    sup = start(root, env)
    try:
        wait_for(Path(env["FAKE_PID"]).exists)
        kill_fake(env)
        sup.wait(timeout=120)
    finally:
        if sup.poll() is None:
            sup.kill()
    calls, log = calls_of(env), (sup_dir(root) / "supervisor.log").read_text()
    assert len(calls) == 2 and all(c[1].startswith(f"/nu-sdlc run {s.id}\n") for c in calls)
    assert "run 1 exited 137" in log and "supervisor finished after 2 run(s)" in log
    assert not (sup_dir(root) / "runner.pid").exists()
    # one lease, still the supervisor's; and the story resumes at the stage the killed session started
    assert {k: v["claimant"] for k, v in claims.active(root).items()} == {s.id: "supervisor"}
    rc, row = handed(root, env)
    assert rc == 0 and row["story"] == s.id and row["resume_at"] == "09-planning"


def test_a_killed_supervisor_leaves_a_stale_lock_the_next_one_takes_over(root, epic, as_human, tmp_path_factory):
    s = story(root, epic)
    env = fake_env(tmp_path_factory, "hang_first")
    lock = sup_dir(root) / "runner.pid"
    first = start(root, env)
    try:
        wait_for(Path(env["FAKE_PID"]).exists)
        # while the first one lives, a second supervisor does not start
        second = subprocess.run(["bash", str(RUN_SH)], cwd=root, env=env, capture_output=True, text=True, timeout=60)
        assert second.returncode == 1 and lock.read_text().strip() == str(first.pid)
        assert "another supervisor is running" in (sup_dir(root) / "supervisor.log").read_text()
        first.send_signal(signal.SIGKILL)       # no EXIT trap runs: the lock stays behind
        first.wait(timeout=30)
        kill_fake(env)
    finally:
        if first.poll() is None:
            first.kill()
    assert lock.exists()
    calls, log = supervise(root, tmp_path_factory, env=env)     # the stale lock is taken over, then removed
    assert len(calls) == 2 and calls[1][1].startswith(f"/nu-sdlc run {s.id}\n")
    assert log.count("started in") == 2 and "supervisor finished after 1 run(s)" in log


def test_a_limit_on_the_fallback_too_sleeps_until_the_reset_then_resumes_on_the_default(root, epic, as_human,
                                                                                    tmp_path_factory):
    story(root, epic)
    began = time.time()
    # the reset is 5 s away once the two minutes of margin are added
    calls, log = supervise(root, tmp_path_factory, mode="limit_twice", FAKE_RESET_IN="-115")
    models = [c[c.index("--model") + 1] if "--model" in c else "default" for c in calls]
    assert models == ["default", "claude-opus-5-5", "default"]
    assert "usage limit on default" in log and "usage limit on claude-opus-5-5" in log and "sleeping" in log
    assert "supervisor finished after 1 run(s)" in log and time.time() - began < 90
