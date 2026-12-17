"""Part 3: Done needs merge evidence, `verify base`, the repo-wide release gate's record, the release
record and the completion states, each from evidence on record."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, cli, decisions, floor, gate, human, index, memory, pr, release,  # noqa: E402
                     status, verify)
from nu_sdlc._hooks import block_handwritten_state as guard  # noqa: E402
from conftest import code_review, older_repository, run_git  # noqa: E402


def set_config(repo, **changes):
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def epic(root):
    return artifacts.new_artifact(root, "epic", "E")


def new_story(root, ep, title, radius="", tier="autonomous", verify_line="shell true"):
    fields = {"Epic": ep.id, "Tier": tier, **({"Blast-Radius": radius} if radius else {})}
    s = artifacts.new_artifact(root, "story", title, fields=fields, acs=[("G W T", verify_line)])
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "ok")
    index.write(root)
    return s


def move(root, sid, *targets):
    for t in targets:
        assert status.transition(root, sid, t) == [], t
    index.write(root)


def commit(root, message="change"):
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", message)
    return run_git(root, "rev-parse", "HEAD")


def released_ready(root, s, fname):
    """Stages 10 to 12 on the story's branch: the release gate passed; the checkout is on the branch."""
    run_git(root, "switch", "-q", "main")
    move(root, s.id, "Ready")
    branch.start(root, s.id)
    move(root, s.id, "In Progress")
    (root / fname).write_text("x\n")
    commit(root, f"work {s.id}")
    assert floor.run(root, s.id)["ok"]
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s.id, "Verified")
    code_review(root, s.id)
    index.write(root)
    assert gate.run(root, release=True, story=s.id) == []


def merge(root, s):
    run_git(root, "switch", "-q", "main")
    run_git(root, "merge", "-q", "--no-ff", "-m", f"merge {s.id}", branch.recorded_start(root, s.id)[0])


def done(root, s, fname):
    released_ready(root, s, fname)
    merge(root, s)
    move(root, s.id, "Done")


# ---------- 2. Done needs merge evidence ----------

def test_done_is_refused_until_the_verified_commit_is_in_the_base_branch(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    errs = status.transition(rp, s.id, "Done")
    assert any("is not in main" in e for e in errs) and artifacts.find(rp, s.id).status == "Verified"
    merge(rp, s)
    assert status.transition(rp, s.id, "Done") == []


def test_with_pull_requests_done_comes_only_through_pr_sync(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    merge(rp, s)
    set_config(rp, integration="pr")
    errs = status.transition(rp, s.id, "Done")
    assert any("pr sync" in e for e in errs)


def test_done_is_refused_after_a_code_commit_on_the_branch(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    (rp / "s.txt").write_text("more\n")
    commit(rp, "code after the gate")
    assert floor.run(rp, s.id)["ok"]
    merge(rp, s)
    assert any("verify run" in e for e in status.transition(rp, s.id, "Done"))


def test_done_is_refused_for_a_path_outside_the_blast_radius(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    (rp / "lib").mkdir()
    (rp / "lib" / "x.py").write_text("x = 1\n")
    commit(rp, "outside the radius")
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    merge(rp, s)
    errs = status.transition(rp, s.id, "Done")
    assert any("lib/x.py" in e and "Blast-Radius" in e for e in errs)


@pytest.fixture
def gh(monkeypatch):
    calls, answers, last = [], [], [None]

    def stub(root, *args):
        calls.append(args)
        if args[:1] == ("api",):        # D4 reads: check runs of the last `pr view`, no branch protection
            if "/check-runs" in args[-1]:
                from test_pr import check_runs_from
                return check_runs_from(last[0])
            if "/rules/branches/" in args[-1]:
                return 0, "[]", ""
            return 1, json.dumps({"message": "Branch not protected"}), "gh: Branch not protected (HTTP 404)"
        last[0] = answers.pop(0)
        return last[0]
    monkeypatch.setattr(pr, "_gh", stub)
    monkeypatch.setattr(pr, "has_gh", lambda: True)
    return answers


def test_pr_sync_compares_the_merged_head_with_the_floor_commit(rp, gh):
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    set_config(rp, integration="pr")
    url = "https://github.com/example/app/pull/7"
    artifacts.set_field(artifacts.find(rp, s.id), "PR", url)
    (rp / "s.txt").write_text("pushed on the host, never floored\n")
    other = commit(rp, "a commit the floor never saw")
    gh.append((0, json.dumps({"state": "MERGED", "url": url, "headRefOid": other}), ""))
    out = pr.sync(rp, s.id)
    assert out["action"] == "none" and any("floor" in e for e in out["errors"])
    assert artifacts.find(rp, s.id).status == "Verified"
    floor_commit = floor.last_result(rp, s.id)[1]
    gh.append((0, json.dumps({"state": "MERGED", "url": url, "headRefOid": floor_commit,
                                   "statusCheckRollup": [{"name": "test", "status": "COMPLETED",
                                                          "conclusion": "SUCCESS"}]}), ""))
    assert pr.sync(rp, s.id)["action"] == "done"
    assert release.merge_problem(rp, artifacts.find(rp, s.id)) is None


def test_a_done_story_without_merge_evidence_is_listed_once_and_passes_the_gate(rp, capsys):
    older_repository(rp)                                # with the records, the next test: it fails the gate
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    run_git(rp, "switch", "-q", "main")
    artifacts.set_field(artifacts.find(rp, s.id), "Status", "Done")   # Done before this check, never merged
    index.write(rp)
    assert gate.run(rp) == []
    capsys.readouterr()
    assert cli.main(["--root", str(rp), "status"]) == 0
    out = capsys.readouterr().out
    assert out.count("merge not on record") == 1 and s.id in out.split("merge not on record")[1]
    assert status.completion(rp) == "WAITING_FOR_HUMAN"


def test_with_the_records_a_done_story_must_show_its_merge(rp):
    """A status the CLI recorded and a branch that never reached the base branch (the merge undone
    after the move, or the record forged): Done is judged again on every gate run."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    run_git(rp, "switch", "-q", "main")
    memory.log_event(rp, "loop", "nu-sdlc", s.id, "info", note="status Verified -> Done")
    artifacts.set_field(artifacts.find(rp, s.id), "Status", "Done")
    index.write(rp)
    assert any("is not in main" in e for e in gate.run(rp))


# ---------- 3. verify base; 4. the repo-wide gate's record ----------

def test_verify_base_runs_the_test_command_on_the_base_branch_and_logs_the_commit(rp, capsys):
    head = run_git(rp, "rev-parse", "HEAD")
    assert cli.main(["--root", str(rp), "verify", "base"]) == 0
    ev = memory.read_events(rp, stage="12-release", agent="nu-sdlc")[-1]
    assert (ev["outcome"], ev["note"]) == ("info", f"verify base ok commit={head}")
    set_config(rp, commands={"test": "echo broken; exit 3"})
    assert cli.main(["--root", str(rp), "verify", "base"]) == 1
    ev = memory.read_events(rp, stage="12-release", agent="nu-sdlc")[-1]
    assert ev["outcome"] == "fail" and ev["note"].startswith(f"verify base fail commit={head}")
    run_git(rp, "switch", "-q", "-c", "elsewhere")
    with pytest.raises(SystemExit, match="base branch"):
        cli.main(["--root", str(rp), "verify", "base"])


def test_the_repo_wide_release_gate_logs_its_result_with_the_commit(rp):
    head = run_git(rp, "rev-parse", "HEAD")
    assert gate.run(rp, release=True) == []
    ev = memory.read_events(rp, stage="12-release", agent="nu-sdlc")[-1]
    assert (ev["outcome"], ev["note"]) == ("info", f"release gate ok commit={head} released=no")
    assert gate.run(rp, release=True, story=None, check_only=False) == []


# ---------- 5 and 6. completion states ----------

def test_no_stories_is_no_work(rp):
    assert status.completion(rp) == "NO_WORK"
    ep = epic(rp)
    assert status.completion(rp, ep.id) == "NO_WORK"


def test_an_open_decision_on_one_story_with_another_ready_is_in_progress(rp):
    ep = epic(rp)
    a, b = new_story(rp, ep, "A", "a/"), new_story(rp, ep, "B", "b/")
    decisions.defer(rp, a.id, "which?", ["x", "y"])
    assert status.completion(rp) == "IN_PROGRESS"
    move(rp, b.id, "Blocked")
    assert status.completion(rp) == "BLOCKED"


def test_only_a_human_can_move_it_is_waiting_for_a_human(rp):
    ep = epic(rp)
    a = new_story(rp, ep, "A", "a/")
    decisions.defer(rp, a.id, "which?", ["x", "y"])
    assert status.completion(rp) == "WAITING_FOR_HUMAN"


def test_delivery_complete_then_release_ready_then_back_after_a_new_base_commit(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert status.completion(rp) == "DELIVERY_COMPLETE"
    assert gate.run(rp, release=True) == []                      # on main, the base tip
    assert status.completion(rp) == "RELEASE_READY"
    (rp / "later.txt").write_text("x\n")
    commit(rp, "a new commit on the base branch")
    assert status.completion(rp) == "DELIVERY_COMPLETE"


def test_failed_when_the_base_branch_fails_after_delivery(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    set_config(rp, commands={"test": "false"})
    assert cli.main(["--root", str(rp), "verify", "base"]) == 1
    assert status.completion(rp) == "FAILED"
    set_config(rp, commands={"test": "true"})
    assert cli.main(["--root", str(rp), "verify", "base"]) == 0
    assert status.completion(rp) == "DELIVERY_COMPLETE"


def test_released_never_without_the_human_record(rp, as_human, capsys):
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    assert status.completion(rp) == "RELEASE_READY"
    run_git(rp, "tag", "v1.0.0")                                  # a local tag is no record: an agent can make one
    assert status.completion(rp) == "RELEASE_READY"
    memory.log_event(rp, "12-release", "nu-release-agent", "", "info",
                     note=f"release recorded v1.0.0 commit={run_git(rp, 'rev-parse', 'HEAD')}")
    assert status.completion(rp) == "RELEASE_READY"              # a record with no authorization counts for nothing
    assert any("release record" in e for e in gate.run(rp))
    capsys.readouterr()


def test_a_forged_authorization_refuses_the_release_record(rp, as_human):
    """The gate has no secret, so a forged authorization passes it; the release record has the human's
    key in hand and checks every authorization by that human before it writes anything."""
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    memory.log_event(rp, "human", "nu-sdlc", "", "info",
                     note=f"auth pause scope=repo by=nu nonce={'f' * 16} prefix={'0' * 64} mac={'1' * 64}")
    with pytest.raises(SystemExit, match="check value is wrong"):
        release.record(rp, "v1.0.0")
    assert status.completion(rp) == "RELEASE_READY" and not release.released(rp, run_git(rp, "rev-parse", "HEAD"))


def test_the_human_release_record_makes_it_released(rp, as_human):
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    out = release.record(rp, "v1.0.0")
    assert out["commit"] == run_git(rp, "rev-parse", "HEAD")
    assert status.completion(rp) == "RELEASED"
    assert gate.run(rp) == []
    (rp / "later.txt").write_text("x\n")
    commit(rp, "after the release")
    assert status.completion(rp) == "DELIVERY_COMPLETE"


def test_release_record_is_refused_before_release_ready_and_without_a_human(rp, as_human):
    as_human.enroll(rp)
    with pytest.raises(SystemExit, match="RELEASE_READY"):
        release.record(rp, "v1")


def test_release_record_without_a_terminal_is_refused(rp):
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    with pytest.raises(SystemExit):
        release.record(rp, "v1")
    assert status.completion(rp) == "RELEASE_READY"


# ---------- D1 evidence: each release-record decision, and a released commit's later gate ----------

def _d1(note):
    import importlib.util
    root_dir = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("es", root_dir / "scripts/evidence_snapshot.py")
    es = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(es)
    c = json.loads((root_dir / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["D1"]
    ev = {"stage": "12-release", "agent": "nu-sdlc", "note": note}
    if not es._matches(c["opportunity"], ev):
        return None
    return "failed" if es._matches(c["failure"], ev) or not es._matches(c["observation"], ev) else "observed"


def _d1_notes(rp):
    return [e["note"] for e in memory.read_events(rp, stage="12-release", agent="nu-sdlc")
            if e["note"].startswith(("release record ", "release gate "))]


def test_d1_a_release_record_cites_the_gate_and_a_released_commits_later_fail_is_a_failure(rp, as_human, monkeypatch):
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    head = run_git(rp, "rev-parse", "HEAD")
    release.record(rp, "v1.0.0")
    ok = _d1_notes(rp)[-1]
    assert ok.startswith(f"release record ok v1.0.0 commit={head} gate=ok gate_at=20") and _d1(ok) == "observed"
    assert gate.run(rp, release=True) == []
    assert _d1_notes(rp)[-1] == f"release gate ok commit={head} released=yes"
    monkeypatch.setattr(gate, "_base_test_problems", lambda root: ["the test command fails now"])
    assert gate.run(rp, release=True)
    escape = _d1_notes(rp)[-1]
    assert escape == f"release gate fail commit={head} released=yes" and _d1(escape) == "failed"


def test_d1_refused_release_records_are_recorded_once_a_minute(rp, as_human):
    as_human.enroll(rp)
    for _ in range(3):
        with pytest.raises(SystemExit, match="RELEASE_READY"):
            release.record(rp, "v1")
    refused = [n for n in _d1_notes(rp) if n.startswith("release record refused")]
    assert refused == [f"release record refused reason=state commit={run_git(rp, 'rev-parse', 'HEAD')}"]
    with pytest.raises(SystemExit, match="a tag is"):
        release.record(rp, "not a tag!")
    assert _d1_notes(rp)[-1] == "release record refused reason=tag commit=-"
    assert {_d1(n) for n in _d1_notes(rp)} == {"observed"}


def test_d1_a_record_refused_for_want_of_a_terminal_is_recorded_and_still_refused(rp, monkeypatch):
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    with pytest.raises(SystemExit):
        release.record(rp, "v1")
    assert _d1_notes(rp)[-1].startswith("release record refused reason=auth commit=")
    monkeypatch.setattr(memory, "log_refusal", lambda *a, **k: False)     # not recorded: still refused
    with pytest.raises(SystemExit):
        release.record(rp, "v1")
    assert status.completion(rp) == "RELEASE_READY"


@pytest.mark.parametrize("note", ["release record ok v1 commit=abc gate=ok gate_at=-",
                                  "release record refused reason=gate commit=-"])
def test_d1_log_refuses_a_copy_under_any_name(rp, note):
    with pytest.raises(SystemExit, match="evidence the CLI writes itself"):
        cli.main(["--root", str(rp), "log", "12-release", "nu-release-agent", "", "info", "--note", note])


def test_the_guard_refuses_release_record_for_an_agent():
    cmd = "python3 -m nu_sdlc release " + "record --tag v1"
    assert guard.decide({"tool_name": "Bash", "tool_input": {"command": cmd}})[0] == 2
    assert "release record" in human.HUMAN_ONLY


# ---------- review fixes: items 6, 7, 9 and 11 ----------

def test_a_tag_on_a_remote_never_makes_it_released(rp, tmp_path, capsys):
    """Item 6 (probe p8): RELEASED comes only from a human's release record."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    assert gate.run(rp, release=True) == []
    tip = run_git(rp, "rev-parse", "HEAD")
    fake = tmp_path / "fake.git"
    run_git(tmp_path, "clone", "-q", "--bare", str(rp), str(fake))
    run_git(fake, "tag", "v9.9", tip)
    run_git(rp, "remote", "add", "origin", str(fake))
    assert status.completion(rp) == "RELEASE_READY"
    with pytest.raises(TypeError):
        release.released(rp, tip, remote=True)
    with pytest.raises(SystemExit):
        cli.main(["--root", str(rp), "status", "--remote"])
    capsys.readouterr()


def test_a_story_with_a_pull_request_on_record_is_done_only_through_pr_sync(rp):
    """Item 7 (probe p6): removing the remote turns `integration` to local; the record still holds."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    artifacts.set_field(artifacts.find(rp, s.id), "PR", "https://github.com/example/app/pull/7")
    merge(rp, s)
    errs = status.transition(rp, s.id, "Done")
    assert any("pr sync" in e for e in errs) and artifacts.find(rp, s.id).status == "Verified"


def test_a_pull_request_opened_and_then_cleared_still_needs_pr_sync(rp, gh, as_human, tmp_path_factory):
    """A real `pr open` (the human's, with its authorization), then the field cleared and the repo
    back on `local`: the record still keeps the story on `pr sync`."""
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")                               # started under `local`
    bare = tmp_path_factory.mktemp("origin") / "app.git"         # outside the working tree
    run_git(rp, "init", "-q", "--bare", str(bare))
    run_git(rp, "remote", "add", "origin", str(bare))
    set_config(rp, integration="pr")
    gh.append((0, "https://github.com/example/app/pull/7\n", ""))
    assert pr.open_pr(rp, s.id)["action"] == "opened"
    artifacts.set_field(artifacts.find(rp, s.id), "PR", "")
    set_config(rp, integration="local")
    merge(rp, s)
    assert any("pr sync" in e for e in status.transition(rp, s.id, "Done"))


def test_a_forged_pull_request_record_does_not_force_the_pull_request_route(rp):
    """Round 3, item 3 (walk_b10): only a record the gate accepts as the human's counts."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    for note in (f"{pr.PR_OPEN_NOTE} feature/{s.id}-s auth=0123456789abcdef", "pull request push and openX"):
        memory.log_event(rp, "12-release", "nu-release-agent", s.id, "info", note=note)
    merge(rp, s)
    assert status.transition(rp, s.id, "Done") == []


def test_a_second_branch_start_does_not_rewrite_the_recorded_integration(rp):
    """Round 3, item 2 (walk_b3): started under `pr`; the remote removed by a route the guard does
    not read; a second `branch start`; a local merge: still only `pr sync`."""
    run_git(rp, "remote", "add", "origin", "git@github.com:o/r.git")
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    run_git(rp, "remote", "remove", "origin")
    branch.start(rp, s.id)                                       # again, now under `local`
    merge(rp, s)
    assert any("pr sync" in e for e in status.transition(rp, s.id, "Done"))
    notes = [e["note"] for e in memory.read_events(rp, artifact_id=s.id) if e["note"].startswith("integration ")]
    assert notes == ["integration pr at branch start"]


def test_pr_sync_refuses_a_merge_whose_head_is_not_known(rp, gh):
    """Round 3, item 4 (walk_b2)."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    set_config(rp, integration="pr")
    url = "https://github.com/example/app/pull/7"
    artifacts.set_field(artifacts.find(rp, s.id), "PR", url)
    gh.append((0, json.dumps({"state": "MERGED", "url": url}), ""))
    out = pr.sync(rp, s.id)
    assert any("the merged head is not known; a human looks" in e for e in out["errors"])
    assert artifacts.find(rp, s.id).status == "Verified"


@pytest.mark.parametrize("target", ["In Progress", "Verified", "Done"])
def test_in_git_a_story_needs_a_recorded_branch_start_to_move_on(rp, target):
    """Item 9 (probe 3)."""
    older_repository(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    move(rp, s.id, "Ready")
    if target != "In Progress":   # an older story, moved before the rule
        artifacts.set_field(artifacts.find(rp, s.id), "Status", {"Verified": "In Progress", "Done": "Verified"}[target])
        index.write(rp)
    errs = status.transition(rp, s.id, target)
    assert any(f"nu-sdlc branch start {s.id}" in e for e in errs)


@pytest.mark.parametrize("with_git", [False, True])
def test_outside_git_or_before_the_first_commit_nothing_changes(tmp_path, with_git):
    if with_git:
        run_git(tmp_path, "init", "-q", "-b", "main")             # a repository with no commit yet
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = new_story(tmp_path, epic(tmp_path), "S", "a/")
    move(tmp_path, s.id, "Ready", "In Progress")
    assert verify.run_story(tmp_path, artifacts.find(tmp_path, s.id))["all_pass"]
    move(tmp_path, s.id, "Verified")


def test_a_done_story_whose_branch_was_deleted_passes_its_release_gate(rp):
    """Item 11 (probe p2): its paths and floor were checked at the move to Done."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    run_git(rp, "branch", "-q", "-d", f"feature/{s.id}-s")
    assert gate.run(rp, release=True, story=s.id) == []


def test_a_squash_merged_done_story_is_rechecked_on_the_base_branch(rp, gh):
    s = new_story(rp, epic(rp), "S", "s.txt", verify_line="shell test -f s.txt")
    released_ready(rp, s, "s.txt")
    set_config(rp, integration="pr")
    url = "https://github.com/example/app/pull/7"
    artifacts.set_field(artifacts.find(rp, s.id), "PR", url)
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--squash", f"feature/{s.id}-s")
    run_git(rp, "commit", "-q", "-m", "squash S")
    gh.append((0, json.dumps({"state": "MERGED", "url": url, "headRefOid": floor.last_result(rp, s.id)[1],
                                   # a check run always has a status; one without is read as pending (ci.py)
                                   "statusCheckRollup": [{"name": "test", "status": "COMPLETED",
                                                          "conclusion": "SUCCESS"}]}), ""))
    assert pr.sync(rp, s.id)["action"] == "done"
    errs = gate.run(rp, release=True)
    assert not any("cannot re-verify" in e for e in errs), errs
    last = release.last_reverify(rp, s.id)
    assert last == (True, run_git(rp, "rev-parse", "HEAD"))


# ---------- round 2: items 1, 2 and 9 ----------

def _undeclared_but_verified(rp, s):
    """Stages 10 to 12 on the branch, with a change outside the story's Blast-Radius (walk_pr2)."""
    run_git(rp, "switch", "-q", "main")
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "s.txt").write_text("x\n")
    (rp / "lib").mkdir()
    (rp / "lib" / "extra.py").write_text("x = 1\n")
    commit(rp, "work, one path undeclared")
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    move(rp, s.id, "Verified")
    code_review(rp, s.id)
    index.write(rp)
    errs = gate.run(rp, release=True, story=s.id)                # the release gate refuses, the agent goes on
    assert any("lib/extra.py" in e for e in errs)


def test_a_story_that_changes_the_agent_configuration_is_not_released(rp):
    """Audit R-2 (2026-12-10): `.claude/` is left out of a story's measured paths, so a story that
    emptied the committed hooks file passed Blast-Radius, review, floor and release. It is asked for
    separately now: the release gate of the story and the move to Done refuse it."""
    hooks = rp / ".claude" / "settings.json"
    hooks.parent.mkdir(exist_ok=True)
    hooks.write_text('{"hooks": {"PreToolUse": []}}\n')
    run_git(rp, "add", "-f", str(hooks))
    commit(rp, "the installed guard, on the base branch")
    s = new_story(rp, epic(rp), "S", "s.txt")
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "s.txt").write_text("x\n")
    hooks.write_text("{}\n")
    run_git(rp, "add", "-f", str(hooks))
    commit(rp, "work, and the guard emptied")
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    move(rp, s.id, "Verified")
    code_review(rp, s.id)
    index.write(rp)
    errs = gate.run(rp, release=True, story=s.id)
    assert any("changes the agent configuration (.claude/settings.json)" in e for e in errs)
    assert release.coverage_problems(rp, artifacts.find(rp, s.id))


def test_an_uncommitted_install_is_not_a_story_change_of_the_agent_configuration(rp):
    """Follow-up to R-2: right after `nu-sdlc init` the installed `.claude/` sits untracked in the
    worktree. A story that commits only its own file must not be refused for it: only what the story's
    branch commits under `.claude/` counts, not the worktree's untracked or unstaged files."""
    exclude = rp / ".git" / "info" / "exclude"
    exclude.write_text("".join(ln for ln in exclude.read_text().splitlines(keepends=True) if ln.strip() != ".claude/"))
    hooks = rp / ".claude" / "settings.json"
    hooks.parent.mkdir(exist_ok=True)
    hooks.write_text('{"hooks": {"PreToolUse": []}}\n')          # the install, never committed
    s = new_story(rp, epic(rp), "S", "s.txt")
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "s.txt").write_text("x\n")
    run_git(rp, "add", "s.txt")
    run_git(rp, "commit", "-q", "-m", "work only")
    assert "?? .claude/" in run_git(rp, "status", "--porcelain")
    assert release.coverage_problems(rp, artifacts.find(rp, s.id)) == []


def test_pr_preview_and_pr_open_refuse_a_story_whose_release_check_is_not_clean(rp, gh, as_human, tmp_path):
    """Item 1 (walk_pr2): the pull-request route reads the same check as the integrator."""
    as_human.enroll(rp)
    set_config(rp, integration="pr")
    s = new_story(rp, epic(rp), "S", "s.txt")
    _undeclared_but_verified(rp, s)
    out = pr.preview(rp, s.id)
    assert any("lib/extra.py" in e for e in out["errors"])
    assert not (rp / "nu-sdlc" / "pr" / f"{s.id}.md").exists()
    assert not any(e["outcome"] == "deferred" for e in memory.read_events(rp, stage="12-release", artifact_id=s.id))
    with pytest.raises(SystemExit, match="lib/extra.py"):
        pr.open_pr(rp, s.id)
    assert gh == [] and "PR" not in artifacts.find(rp, s.id).fields


def test_pr_open_goes_on_once_the_release_check_is_clean(rp, gh, as_human):
    as_human.enroll(rp)
    set_config(rp, integration="pr")
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    assert "errors" not in pr.preview(rp, s.id)
    assert cli.main(["--root", str(rp), "gate", "--release", "--story", s.id, "--check"]) == 0


def test_a_story_started_under_pull_requests_is_done_only_through_pr_sync(rp):
    """Item 2 (attack c6): a git config edit turns `pr` into `local`; the start recorded `pr`."""
    run_git(rp, "remote", "add", "origin", "git@github.com:o/r.git")
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    run_git(rp, "config", "remote.origin.url", "/tmp/not-github.git")
    from nu_sdlc import profile
    assert profile.effective(rp)["integration"] == "local"
    merge(rp, s)
    assert any("pr sync" in e for e in status.transition(rp, s.id, "Done"))


def test_a_humans_profile_set_after_the_start_wins(rp, as_human):
    as_human.enroll(rp)
    run_git(rp, "remote", "add", "origin", "git@github.com:o/r.git")
    s = new_story(rp, epic(rp), "S", "s.txt")
    released_ready(rp, s, "s.txt")
    from nu_sdlc import profile
    profile.set_key(rp, "integration", "local")
    merge(rp, s)
    assert status.transition(rp, s.id, "Done") == []


def test_a_done_story_whose_branch_is_gone_is_rechecked_only_where_the_base_tip_is(rp):
    """Item 9: like the squash-merged one."""
    s = new_story(rp, epic(rp), "S", "s.txt")
    done(rp, s, "s.txt")
    run_git(rp, "branch", "-q", "-d", f"feature/{s.id}-s")
    run_git(rp, "switch", "-q", "-c", "older", "HEAD~1")         # a checkout that lacks the merge
    errs = gate.run(rp, release=True, story=s.id)
    assert any(e.startswith(f"cannot re-verify {s.id} here") for e in errs)
    run_git(rp, "switch", "-q", "main")
    assert gate.run(rp, release=True, story=s.id) == []


REPO = Path(__file__).resolve().parents[2]
_STAGES = "skills/enterprise-skills/nu-sdlc-workflow/stages"


@pytest.mark.parametrize("path,needles", [
    ("agents/nu-integrator.md", ["python3 -m nu_sdlc verify base", "do not run the test command by hand"]),
    (f"{_STAGES}/12-release.md", ["`nu-sdlc verify base`", "changed outside its Blast-Radius",
                                  "The move to Done is refused until the story's verified commit is in the base branch",
                                  "`overlap with <US-id>`"]),
    (f"{_STAGES}/run-parallel.md", ["`nu-sdlc verify base`"]),
    ("skills/enterprise-skills/nu-sdlc-workflow/SKILL.md", ["`NO_WORK`", "`FAILED`", "`RELEASE_READY`", "`RELEASED`",
                                                            "nu-sdlc release record --tag <v>", "`runs_alone`"]),
    ("AGENTS.md", ["A story is Done only once it is merged"]),
    ("README.md", ["release record --tag", "**Upgrading an existing repository.**", "**Measured paths.**",
                   "`verify base`", "`--check`"]),
])
def test_the_prompts_and_docs_name_merge_evidence_and_the_states(path, needles):
    text = " ".join((REPO / path).read_text().split())
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


def test_cancelled_when_every_story_is_abandoned(rp, as_human):
    as_human.enroll(rp)
    s = new_story(rp, epic(rp), "S", "s.txt")
    status.transition(rp, s.id, "Abandoned")
    assert status.completion(rp) == "CANCELLED"
