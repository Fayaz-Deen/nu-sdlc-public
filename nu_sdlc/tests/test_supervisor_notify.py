"""scripts/run.sh's opt-in notifier (audit gap G18): NU_SDLC_NOTIFY, a command the human sets, runs with
argv [event, message] when the supervisor stops, sleeps at a usage limit, awaits a human or gives up.
It never runs through a shell, and a notifier that fails or hangs never stops or holds up the run."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_loop import epic, root, story  # noqa: E402,F401  (fixtures and the story helper)
from test_supervisor import RUN_SH, fake_env, sup_dir, supervise  # noqa: E402

FAKE_NOTIFIER = """#!{python}
import json, os, sys, time
with open(os.environ["NOTIFY_CALLS"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
mode = os.environ.get("NOTIFY_MODE", "ok")
if mode == "fail":
    sys.exit(7)
if mode == "hang":
    time.sleep(300)
"""

# `nu-sdlc next` replaced by a script: prints FAKE_NEXT_OUT and exits FAKE_NEXT_RC; nothing else is called
FAKE_NEXT = """#!{python}
import os, sys
print(os.environ.get("FAKE_NEXT_OUT", "{{}}"))
sys.exit(int(os.environ["FAKE_NEXT_RC"]))
"""


def notifier(tmp_path_factory, mode="ok"):
    d = tmp_path_factory.mktemp("notify")
    exe = d / "notify me"                          # a space in the path: the setting is quoted, not split on it
    exe.write_text(FAKE_NOTIFIER.format(python=sys.executable))
    exe.chmod(0o755)
    return {"NU_SDLC_NOTIFY": f"'{exe}'", "NOTIFY_CALLS": str(d / "calls.jsonl"), "NOTIFY_MODE": mode}


def notified(env):
    calls = Path(env["NOTIFY_CALLS"])
    return [json.loads(ln) for ln in calls.read_text().splitlines()] if calls.exists() else []


def fake_next_env(tmp_path_factory, rc, out="{}", **over):
    d = tmp_path_factory.mktemp("nextbin")
    nxt = d / "fake-next"
    nxt.write_text(FAKE_NEXT.format(python=sys.executable))
    nxt.chmod(0o755)
    env = fake_env(tmp_path_factory, NU_SDLC_CMD=str(nxt), FAKE_NEXT_RC=str(rc), FAKE_NEXT_OUT=out)
    return {**env, **notifier(tmp_path_factory, over.pop("notify_mode", "ok")), **over}


def run_sh(cwd, env, timeout=120):
    return subprocess.run(["bash", str(RUN_SH)], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


@pytest.fixture
def bare(tmp_path):
    (tmp_path / "nu-sdlc").mkdir()
    return tmp_path


# ---------- each event, with its arguments ----------

def test_awaiting_a_human_notifies_with_the_reason(root, epic, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory), **notifier(tmp_path_factory)}
    calls, log = supervise(root, tmp_path_factory, env=env)
    assert calls == []
    [n] = notified(env)
    assert n[0] == "awaiting_human" and "no human is enrolled" in n[1] and "finished after 0 run(s)" in n[1]
    assert str(root) in n[1]


@pytest.mark.parametrize("rc,event,words", [
    (4, "done", "every story is Done or Abandoned"),
    (5, "paused", "paused by a human"),
    (2, "failed", "`nu-sdlc next` failed with exit 2"),
])
def test_each_stop_of_next_notifies_its_event(bare, tmp_path_factory, rc, event, words):
    env = fake_next_env(tmp_path_factory, rc)
    run_sh(bare, env)
    [n] = notified(env)
    assert n[0] == event and words in n[1]


def test_work_without_story_ids_notifies_a_failure(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 0, out='{"stories": []}')
    run_sh(bare, env)
    assert [n[0] for n in notified(env)] == ["failed"] and "without story ids" in notified(env)[0][1]


def test_the_stop_file_notifies_stopped(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 4)
    sup_dir(bare).mkdir(parents=True)
    (sup_dir(bare) / "stop").touch()
    run_sh(bare, env)
    [n] = notified(env)
    assert n[0] == "stopped" and "stop file found" in n[1]


def test_the_run_limit_notifies_stopped(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory), **notifier(tmp_path_factory)}
    calls, _ = supervise(root, tmp_path_factory, env=env)
    assert len(calls) == 1
    assert notified(env) == [["stopped", f"reached NU_SDLC_MAX_RUNS (1); finished after 1 run(s) in {root}"]]


def test_repeated_fast_deaths_notify_a_failure(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory, "die", NU_SDLC_MAX_RUNS="10"), **notifier(tmp_path_factory)}
    calls, _ = supervise(root, tmp_path_factory, env=env)
    assert len(calls) == 5
    [n] = notified(env)
    assert n[0] == "failed" and "5 runs in a row died" in n[1]


def test_a_usage_limit_sleep_notifies_then_the_run_goes_on(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory, "limit_twice", FAKE_RESET_IN="-115"), **notifier(tmp_path_factory)}
    calls, log = supervise(root, tmp_path_factory, env=env)
    assert len(calls) == 3 and "supervisor finished after 1 run(s)" in log
    events = notified(env)
    assert [e[0] for e in events] == ["usage_limit", "stopped"]
    assert "usage limit on claude-opus-5-5" in events[0][1] and "sleeping" in events[0][1]


def test_no_setting_runs_nothing(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 4)
    env.pop("NU_SDLC_NOTIFY")
    r = run_sh(bare, env)
    assert r.returncode == 0 and notified(env) == []
    assert "notifier " not in (sup_dir(bare) / "supervisor.log").read_text()


# ---------- a broken notifier never stops or holds up the run ----------

def test_a_failing_notifier_is_logged_and_the_run_goes_on(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory, "limit_twice", FAKE_RESET_IN="-115"), **notifier(tmp_path_factory, "fail")}
    calls, log = supervise(root, tmp_path_factory, env=env)
    assert len(calls) == 3 and "supervisor finished after 1 run(s)" in log        # it slept and resumed
    assert [e[0] for e in notified(env)] == ["usage_limit", "stopped"]
    assert "usage_limit: notifier exited 7" in log and "stopped: notifier exited 7" in log


def test_a_missing_notifier_is_logged_and_the_run_goes_on(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 4, NU_SDLC_NOTIFY="/nonexistent/notify-me")
    r = run_sh(bare, env)
    log = (sup_dir(bare) / "supervisor.log").read_text()
    assert r.returncode == 0 and "done: notifier not run" in log and "supervisor finished" in log


def test_an_unparsable_setting_is_logged_and_the_run_goes_on(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 4, NU_SDLC_NOTIFY="'unterminated")
    r = run_sh(bare, env)
    assert r.returncode == 0 and "done: notifier not run" in (sup_dir(bare) / "supervisor.log").read_text()


def test_a_hanging_notifier_is_killed_at_its_timeout(root, epic, as_human, tmp_path_factory):
    story(root, epic)
    env = {**fake_env(tmp_path_factory, "limit_twice", FAKE_RESET_IN="-115", NU_SDLC_NOTIFY_TIMEOUT="2"),
           **notifier(tmp_path_factory, "hang")}
    began = time.time()
    calls, log = supervise(root, tmp_path_factory, env=env)
    assert time.time() - began < 90                                    # not the notifier's 300 s, twice
    assert len(calls) == 3 and "supervisor finished after 1 run(s)" in log
    assert log.count("notifier timed out after 2s and was killed") == 2


# ---------- attacks: the message is text an agent can influence ----------

def test_hostile_message_text_reaches_the_notifier_as_one_argument_and_runs_nothing(bare, tmp_path_factory):
    hostile = ('$(touch PWNED1) `touch PWNED2`; touch PWNED3 && "q\' | touch PWNED4 ${HOME} '
               '\nsecond line --flag -e x')    # the supervisor runs in `bare`: a relative touch lands there
    env = fake_next_env(tmp_path_factory, 3, out=json.dumps({"reason": hostile}))
    run_sh(bare, env)
    [n] = notified(env)
    assert len(n) == 2 and n[0] == "awaiting_human"
    # verbatim, except the newline: control characters are flattened so a message stays one line
    assert n[1].startswith("awaiting a human: " + hostile.replace("\n", " ") + "; finished after 0 run(s)")
    assert not list(bare.glob("PWNED*"))


def test_a_long_message_is_cut(bare, tmp_path_factory):
    env = fake_next_env(tmp_path_factory, 3, out=json.dumps({"reason": "x" * 5000}))
    run_sh(bare, env)
    [n] = notified(env)
    assert len(n[1]) == 500
