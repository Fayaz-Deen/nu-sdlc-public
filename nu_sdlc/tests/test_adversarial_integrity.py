"""Attacks on delivery state, kept as regression tests (the integrity mission after the audit of
2026-12-09). Each test does what an agent could do by a route outside the CLI, then asks the real
gate or the real guard. Where an attack is only detected, not prevented, the test says so; the last
section pins what stays open while the agent runs as the same operating-system user as the files."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

CHECKOUT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CHECKOUT))
from nu_sdlc import artifacts, branch, gate, hooks, index, memory, profile, status, verify  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as h  # noqa: E402
from nu_sdlc._hooks import guard_fields  # noqa: E402
from conftest import run_git  # noqa: E402


@pytest.fixture
def rp(repo):
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "true"}}))
    return repo


def started(root):
    """A story In Progress the way the CLI gets it there: Ready, its branch, one commit of work."""
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": "s.txt"},
                               acs=[("it works", "shell true")])
    assert status.transition(root, s.id, "Ready") == []
    branch.start(root, s.id)
    assert status.transition(root, s.id, "In Progress") == []
    commit(root, "s.txt")
    index.write(root)
    return artifacts.find(root, s.id)


def commit(root, name):
    (root / name).write_text(f"{name}\n")
    run_git(root, "add", name)
    run_git(root, "commit", "-q", "-m", f"work on {name}")
    return run_git(root, "rev-parse", "HEAD")


def by_hand(root, s, old, new):
    s.path.write_text(s.path.read_text().replace(old, new))
    index.write(root)
    return artifacts.find(root, s.id)


def ledger(root) -> Path:
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def forged(root, sid, stage, note):
    """A record under the reserved name, written through the library: what a script can do."""
    memory.log_event(root, stage, "nu-sdlc", sid, "info", note=note)


# ---------- forged verification ----------

def test_a_verified_line_written_by_hand_does_not_reach_verified(rp):
    s = started(rp)
    head = run_git(rp, "rev-parse", "HEAD")
    by_hand(rp, s, "pending", f"yes (2026-12-09 @{head[:7]})")
    errs = status.transition(rp, s.id, "Verified")
    assert any("no `nu-sdlc verify run` on record" in e for e in errs)
    assert artifacts.find(rp, s.id).status == "In Progress"


def test_a_real_verify_run_is_what_reaches_verified(rp):
    s = started(rp)
    assert verify.run_story(rp, s)["all_pass"]
    assert status.transition(rp, s.id, "Verified") == []
    index.write(rp)
    assert gate.run(rp) == []


def test_a_verified_line_moved_to_a_newer_commit_by_hand_is_stale_evidence(rp):
    s = started(rp)
    old = run_git(rp, "rev-parse", "HEAD")
    assert verify.run_story(rp, s)["all_pass"]
    new = commit(rp, "later.txt")                          # code changed after the run
    s = by_hand(rp, s, f"@{old[:7]}", f"@{new[:7]}")       # ... and the line is made to name the new commit
    errs = status.transition(rp, s.id, "Verified")
    assert any("no `nu-sdlc verify run` on record passed it on that commit" in e for e in errs)


def test_a_failed_run_and_a_line_changed_to_yes_is_refused(rp):
    ep = artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": "s.txt"},
                               acs=[("it works", "shell false")])
    assert status.transition(rp, s.id, "Ready") == []
    branch.start(rp, s.id)
    assert status.transition(rp, s.id, "In Progress") == []
    commit(rp, "s.txt")
    assert not verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    s = artifacts.find(rp, s.id)
    by_hand(rp, s, "**Verified:** no", "**Verified:** yes")
    assert any("verify run" in e for e in status.transition(rp, s.id, "Verified"))


# ---------- a rewritten ledger ----------

def test_a_rewritten_move_breaks_the_chain_and_fails_the_gate(rp):
    s = started(rp)
    p = ledger(rp)
    p.write_text(p.read_text().replace("status Draft -> Ready", "status Draft -> Verified"))
    assert any("link does not match" in e for e in gate.run(rp))
    assert any(s.id in e for e in gate.run(rp))            # and the moves no longer follow each other


def test_a_deleted_move_fails_the_gate(rp):
    s = started(rp)
    p = ledger(rp)
    p.write_text("".join(ln for ln in p.read_text().splitlines(True) if "status Draft -> Ready" not in ln))
    errs = gate.run(rp)
    assert any("link does not match" in e for e in errs)
    assert any(s.id in e and "do not follow each other" in e for e in errs)


def test_the_last_move_cut_from_the_ledger_fails_the_gate(rp):
    """The chain alone does not see a cut tail; the status that no longer has its record is seen."""
    s = started(rp)
    p = ledger(rp)
    lines = p.read_text().splitlines(True)
    assert "status Ready -> In Progress" in lines[-1]
    p.write_text("".join(lines[:-1]))
    assert memory.chain_problems(rp) == []
    assert any(s.id in e and "last recorded" in e for e in gate.run(rp))


def test_the_key_taken_out_of_the_config_is_reported(rp):
    started(rp)
    cfg = rp / "nu-sdlc" / "config.json"
    data = json.loads(cfg.read_text())
    del data["transition_records"]
    cfg.write_text(json.dumps(data))
    assert any("removed outside the CLI" in e for e in gate.run(rp))


def test_moves_forged_through_the_library_still_need_the_evidence_behind_them(repo):
    """Missing branch, floor, verify and review evidence: a forged chain of moves alone does not make Done."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"}, acs=[("it works", "shell true")])
    for old, new in (("Draft", "Ready"), ("Ready", "In Progress"), ("In Progress", "Verified"), ("Verified", "Done")):
        forged(repo, s.id, "loop", f"status {old} -> {new}")
    s = by_hand(repo, s, ":** Draft", ":** Done")
    by_hand(repo, s, "pending", "yes (2026-12-09)")
    (repo / "nu-sdlc" / "reviews" / "RV-0000000000AA-code.md").write_text(
        f"# RV-0000000000AA: code\n\n> **Story:** {s.id}\n> **Author:** nu-backend-engineer\n"
        "> **Reviewer:** nu-code-reviewer\n> **Verdict:** pass\n\n## Findings\n\nlooks fine\n")
    index.write(repo)
    for errs in (gate.run(repo), gate.run(repo, release=True)):
        assert not any("last recorded" in e for e in errs)             # the forged moves do match the file
        assert any("no `nu-sdlc verify run` on record" in e for e in errs)
        assert any("from before reviews were stamped" in e or "no code review" in e for e in errs)
        assert any("no `nu-sdlc branch start` on record" in e for e in errs)
    assert status.completion(repo) != status.RELEASE_READY


# ---------- the guard: python, the shell, the CLI's own files ----------

def bash(cmd, cwd):
    return h.decide({"tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": cmd}})


@pytest.mark.parametrize("cmd", [
    "python3 -c \"import pathlib as p; f=p.Path('nu-sdlc/stories/US-0000000000AB-x.md'); f.write_text(f.read_text().replace('Draft','Done'))\"",
    "sed -i '' 's/:\\*\\* Draft/:** Done/' nu-sdlc/stories/US-0000000000AB-x.md",
    "perl -pi -e 's/pending/yes/' nu-sdlc/stories/US-0000000000AB-x.md",
    "cp /tmp/forged.md nu-sdlc/reviews/RV-0000000000AA-code.md",
    "python3 -m nu_sdlc status; python3 -c \"open('nu-sdlc/stories/US-0000000000AB-x.md','a').write('x')\"",
    "nu-sdlc status && truncate -s 0 nu-sdlc/reviews/RV-0000000000AA-code.md",
])
def test_a_shell_or_python_write_of_a_state_artifact_is_refused(repo, cmd):
    assert bash(cmd, repo)[0] == 2


@pytest.mark.parametrize("cmd", [
    "cat nu-sdlc/stories/US-0000000000AB-x.md",
    "grep -n Status nu-sdlc/stories/US-0000000000AB-x.md",
    "ls nu-sdlc/reviews/",
    "python3 -m nu_sdlc status",
])
def test_reading_a_state_artifact_stays_allowed(repo, cmd):
    assert bash(cmd, repo) == (0, "")


def test_the_clis_own_files_are_not_written_from_a_product_repo(repo):
    target = str(CHECKOUT / "nu_sdlc" / "human.py")
    registry = str(CHECKOUT / "agents" / "_contracts" / "stage-registry.json")
    for tool, inp in (("Write", {"file_path": target, "content": "x\n"}),
                      ("Edit", {"file_path": target, "old_string": "a", "new_string": "b"}),
                      ("Write", {"file_path": registry, "content": "{}"}),
                      ("mcp__files__write_file", {"path": target, "content": "x"})):
        rc, why = h.decide({"tool_name": tool, "cwd": str(repo), "tool_input": inp})
        assert (rc, why) == (2, guard_fields.R_ENFORCEMENT), (tool, inp)
    for cmd in (f"sed -i '' 's/a/b/' {target}",
                f"python3 -c \"import pathlib; pathlib.Path('{target}').write_text('x')\"",
                f"cp /tmp/gate.py {CHECKOUT}/nu_sdlc/gate.py",
                "cp /tmp/gate.py ../nu-sdlc/nu_sdlc/gate.py",
                f"pip install -e {CHECKOUT}"):
        assert bash(cmd, repo)[0] == 2, cmd
    assert bash(f"cat {target}", repo) == (0, "")                              # a read
    assert bash(f"PYTHONPATH={CHECKOUT} python3 -m nu_sdlc status", repo) == (0, "")   # the CLI from a bare checkout


def test_a_link_to_the_clis_files_is_resolved_first(repo):
    link = repo / "tools"
    link.symlink_to(CHECKOUT / "nu_sdlc")
    rc, why = h.decide({"tool_name": "Write", "cwd": str(repo),
                        "tool_input": {"file_path": str(link / "gate.py"), "content": "x\n"}})
    assert (rc, why) == (2, guard_fields.R_ENFORCEMENT)


def test_the_human_store_is_not_written_by_any_tool(repo, monkeypatch, tmp_path):
    store = tmp_path / "cfg" / "nu-sdlc" / "humans.json"
    monkeypatch.setenv("NU_SDLC_HUMAN_STORE", str(store))
    rc, why = h.decide({"tool_name": "Write", "cwd": str(repo), "tool_input": {"file_path": str(store), "content": "{}"}})
    assert (rc, why) == (2, guard_fields.R_ENFORCEMENT)
    assert bash(f"rm {store}", repo)[0] == 2
    assert bash("python3 -c \"open('/Users/x/.config/nu-sdlc/humans.json','w').write('{}')\"", repo)[0] == 2


def test_the_accepted_plan_is_written_by_the_cli_only(repo):
    plan = repo / "nu-sdlc" / "plans" / "EP-0000000000AA.json"
    rc, why = h.decide({"tool_name": "Write", "cwd": str(repo), "tool_input": {"file_path": str(plan), "content": "{}"}})
    assert (rc, why) == (2, h.R_CLI_OWNED)
    assert bash("cp /tmp/plan.json nu-sdlc/plans/EP-0000000000AA.json", repo)[0] == 2
    assert bash("cat nu-sdlc/plans/EP-0000000000AA.json", repo) == (0, "")


def test_in_the_checkout_itself_the_code_stays_editable(monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(CHECKOUT))
    rc, _ = h.decide({"tool_name": "Edit", "cwd": str(CHECKOUT), "tool_input": {
        "file_path": str(CHECKOUT / "nu_sdlc" / "gate.py"), "old_string": "a", "new_string": "b"}})
    assert rc == 0


# ---------- errors must not switch the guard off ----------

PUSH = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}


def _hook(command, cwd, project):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project), "PYTHONPATH": str(CHECKOUT)}
    return subprocess.run(["sh", "-c", command], input=json.dumps(PUSH), capture_output=True, text=True,
                          env=env, cwd=cwd, timeout=30)


def test_a_look_alike_guard_in_the_shells_folder_is_not_the_guard_that_runs(repo):
    """Python puts the working folder first on its path. The session's shell can be moved into a folder
    of the project that holds a `nu_sdlc/` whose guard allows everything."""
    fake = repo / "scratch" / "nu_sdlc" / "_hooks"
    fake.mkdir(parents=True)
    (fake.parent / "__init__.py").write_text("")
    (fake / "__init__.py").write_text("")
    (fake / "block_handwritten_state.py").write_text("import sys\nsys.exit(0)\n")
    scratch = repo / "scratch"
    assert _hook(hooks._OLD_PRE_TOOL_USE_CMDS[-1], scratch, repo).returncode == 0     # the earlier command: the push passed
    assert _hook(hooks._PRE_TOOL_USE_CMD, scratch, repo).returncode == 2              # now the real guard decides


def test_install_replaces_the_command_that_ran_from_the_shells_folder():
    old = {"hooks": {"PreToolUse": [{"matcher": hooks._GUARD_MATCHER, "hooks": [
        {"type": "command", "timeout": 20, "command": hooks._OLD_PRE_TOOL_USE_CMDS[-1]}]}]}}
    merged, changed = hooks.merge(old)
    cmds = [x["command"] for g in merged["hooks"]["PreToolUse"] for x in g["hooks"]]
    assert changed and cmds == [hooks._PRE_TOOL_USE_CMD]


def test_an_error_inside_the_merge_check_refuses_the_merge(repo, monkeypatch):
    def broken(root):
        raise RuntimeError("profile bug")
    monkeypatch.setattr(profile, "effective", broken)
    rc, why = bash("git merge feature/x", repo)
    assert rc == 2 and "could not run" in why


def test_without_a_state_folder_a_merge_is_nobodys_business(tmp_path):
    assert bash("git merge feature/x", tmp_path) == (0, "")


# ---------- what stays open: the agent is the same operating-system user ----------

def test_known_limit_a_move_forged_with_its_link_passes_the_status_check_alone(repo):
    """The ledger has no secret the agent lacks: a record appended through the library is linked like the
    CLI's own, and with a matching hand edit the status check passes. The evidence checks above are what
    such a forgery still has to get through; preventing it needs files the agent cannot write."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"}, acs=[("it works", "shell true")])
    forged(repo, s.id, "loop", "status Draft -> Ready")
    by_hand(repo, s, ":** Draft", ":** Ready")
    assert gate.run(repo) == []
