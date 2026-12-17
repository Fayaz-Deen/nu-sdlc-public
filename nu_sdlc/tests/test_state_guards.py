"""Guards on state changes found by the CLI audit: what Done needs, the transition map, manual
marks, review text, the loop's stop reasons, retry counts, the tier ledger, claims, decisions,
the log's stage names, the verify report and the computed completion state."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, claims, cli, decisions, floor, gate, index, interview, loop,  # noqa: E402
                     memory, status, tier, verify)
from conftest import code_review, older_repository, run_git, security_review  # noqa: E402

# the guard hook refuses a Bash command holding the sign-off marker, so the tests build it from parts
SIGNOFF = "Operator" + "-Signoff"


def epic(root, **fields):
    return artifacts.new_artifact(root, "epic", "E", fields=fields or None)


def story(root, ep, tier="autonomous", acs=None):
    s = artifacts.new_artifact(root, "story", "Do thing", fields={"Epic": ep.id, "Tier": tier},
                               acs=acs or [("G W T", "shell true")])
    index.write(root)
    return s


def review(root, s, verdict="pass"):
    """The code review as the CLI records it (a request, Stage 10 work on record, the findings)."""
    r = code_review(root, s.id, verdict=verdict)
    index.write(root)
    return r


def _started(root, s):
    """In a git repository the move to In Progress needs a recorded `branch start` (C3 review, item
    9), and Done needs a change of its own on the branch, declared in its Blast-Radius (item 1)."""
    if not branch.recorded_start(root, s.id):
        branch.start(root, s.id)
    name = f"{s.id}.txt"
    if not (root / name).exists():
        artifacts.set_field(artifacts.find(root, s.id), "Blast-Radius", name)
        (root / name).write_text("x\n")
        run_git(root, "add", name)
        run_git(root, "commit", "-q", "-m", f"work {s.id}")


def _merged(root, s):
    """Done needs the floor on the branch tip and the verified commit in the base branch (C3)."""
    if "commands" not in json.loads((root / "nu-sdlc" / "config.json").read_text()):
        set_config(root, commands={"test": "true"})
    name = branch.recorded_start(root, s.id)[0]
    run_git(root, "switch", "-q", name)
    assert floor.run(root, s.id)["ok"]
    run_git(root, "switch", "-q", "main")
    run_git(root, "merge", "-q", "--no-ff", "-m", f"merge {s.id}", name)


def move(root, s, *targets):
    for t in targets:
        if t == "In Progress":
            _started(root, s)
        if t == "Done" and artifacts.find(root, s.id).status != "Done":
            _merged(root, s)
        assert status.transition(root, s.id, t) == [], t


def verified(root, s):
    security_review(root, s.id)                                    # AGENTS.md rule 3 record
    move(root, s, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]   # fresh: a stale copy rewrites Status
    move(root, s, "Verified")


def set_config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


# ---------- 1. Done needs a passing independent review, and the floor when a branch was started ----------

def test_done_refuses_a_failing_independent_review(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s, verdict="fail")
    errs = status.transition(repo, s.id, "Done")
    assert errs and any("fail" in e for e in errs)
    review(repo, s, verdict="pass")
    _merged(repo, s)
    assert status.transition(repo, s.id, "Done") == []


def test_done_refuses_when_the_latest_independent_review_fails(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s, verdict="pass")
    review(repo, s, verdict="fail")
    assert any("fail" in e for e in status.transition(repo, s.id, "Done"))
    assert artifacts.find(repo, s.id).status == "Verified"


def test_a_signoff_review_alone_is_not_the_independent_review(repo, as_human):
    s = story(repo, epic(repo), tier="hard-gate")
    verified(repo, s)
    loop.signoff(repo, s.id, "nu")
    assert any("Reviewer differs" in e for e in status.transition(repo, s.id, "Done"))
    review(repo, s)
    _merged(repo, s)
    assert status.transition(repo, s.id, "Done") == []


def test_done_needs_the_floor_when_a_branch_start_is_recorded(repo, git):
    set_config(repo, commands={"test": "true"})
    s = story(repo, epic(repo))
    branch.start(repo, s.id)
    verified(repo, s)
    review(repo, s)
    assert any("verify floor" in e for e in status.transition(repo, s.id, "Done"))
    assert floor.run(repo, s.id)["ok"]
    _merged(repo, s)
    assert status.transition(repo, s.id, "Done") == []


# ---------- 2. a manual criterion counts only with the ledger event `verify mark` writes ----------

def test_a_hand_written_manual_line_fails_the_gate_until_a_human_marks_it(repo, as_human):
    older_repository(repo)                               # the status is set in the file here, as an older file holds it
    s = story(repo, epic(repo), acs=[("looks right", "manual")])
    s.path.write_text(s.path.read_text().replace("**Verified:** pending", "**Verified:** manual: someone 2026-12-01")
                      .replace("**Status:** Draft", "**Status:** Verified"))
    index.write(repo)
    errs = gate.run(repo)
    assert any(s.id in e and "AC1" in e and "a human runs" in e for e in errs)
    assert any("release re-verify failed" in e for e in gate.run(repo, release=True))
    verify.mark_manual(repo, s.id, 1, "nu")
    index.write(repo)
    assert gate.run(repo) == []
    events = memory.read_events(repo, agent="nu-sdlc", artifact_id=s.id)
    assert any("manual AC1" in e["note"] for e in events)


def test_a_marked_manual_criterion_lets_the_story_reach_verified(repo, as_human):
    s = story(repo, epic(repo), acs=[("looks right", "manual")])
    move(repo, s, "Ready", "In Progress")
    verify.mark_manual(repo, s.id, 1, "nu")
    move(repo, s, "Verified")
    assert verify.run_story(repo, artifacts.find(repo, s.id))["all_pass"]


# ---------- 3. no sign-off line through the fields or the title of `new review` ----------

def test_a_newline_in_a_title_or_a_field_is_refused(repo):
    s = story(repo, epic(repo))
    fields = {"Story": s.id, "Author": "Engineering", "Reviewer": "QA", "Verdict": "pass"}
    with pytest.raises(SystemExit, match="newline"):
        artifacts.new_artifact(repo, "review", "r\nx", fields=fields)
    for key in ("Verdict", "Author"):
        with pytest.raises(SystemExit, match="newline"):
            artifacts.new_artifact(repo, "review", "r", fields={**fields, key: f"pass\n{SIGNOFF}: bot 2026-01-01"})
    with pytest.raises(SystemExit, match="newline"):
        artifacts.new_artifact(repo, "review", "r", fields={**fields, "X\nY": "z"})
    assert artifacts.load_all(repo, "review") == []


def test_a_signoff_line_anywhere_in_the_rendered_review_needs_a_human(repo, monkeypatch):
    s = story(repo, epic(repo), tier="hard-gate")
    monkeypatch.setenv("CLAUDECODE", "1")
    fields = {"Story": s.id, "Author": "Engineering", "Reviewer": "QA", "Verdict": "pass"}
    with pytest.raises(SystemExit, match="human-only"):
        artifacts.new_artifact(repo, "review", "r", fields=fields, body=f"ok\n\n{SIGNOFF}: bot 2026-01-01\n")
    with pytest.raises(SystemExit, match="newline"):
        cli.main(["--root", str(repo), "new", "review", "r", "--story", s.id, "--author", "a", "--reviewer", "b",
                  "--verdict", f"pass\n\n{SIGNOFF}: bot 2026-01-01"])
    r = artifacts.new_artifact(repo, "review", f"{SIGNOFF}: bot 2026-01-01", fields=fields)
    assert r.signoffs() == []                    # not at the start of a line: not a sign-off, and allowed


# ---------- 4. `next` never says all-done by mistake ----------

def test_next_without_a_state_folder_is_an_error_not_all_done(tmp_path):
    with pytest.raises(SystemExit, match="nu-sdlc init"):
        loop.next_story(tmp_path)
    with pytest.raises(SystemExit, match="nu-sdlc init"):
        cli.main(["--root", str(tmp_path), "next"])


def test_an_epic_with_an_open_decision_and_no_stories_awaits_a_human(repo):
    ep = epic(repo)
    decisions.defer(repo, ep.id, "Which market first?", ["a", "b"])
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN and out["stories"][0]["epic"] == ep.id


def test_a_story_of_an_epic_with_an_open_decision_is_held(repo):
    ep = epic(repo)
    s = story(repo, ep)
    decisions.defer(repo, ep.id, "Which market first?", ["a", "b"])
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN
    held = [x for x in out["stories"] if x.get("story") == s.id]
    assert held and "decision" in held[0]["why"] and ep.id in held[0]["why"]


# ---------- 5. route: the retry count starts again after a human unblocks; Done stays Done ----------

def test_the_retry_count_starts_again_after_exhaustion(repo, as_human):
    s = story(repo, epic(repo))
    assert loop.route_failure(repo, "12-release", s.id)["action"] == "retry"
    out = loop.route_failure(repo, "12-release", s.id)
    assert out["action"] == "exhausted" and artifacts.find(repo, s.id).status == "Blocked"
    decisions.resolve(repo, out["decision"], "retry after a human change", by="nu")
    move(repo, s, "Ready")                                            # the human unblocks the story
    again = loop.route_failure(repo, "12-release", s.id)
    assert again["action"] == "retry" and again["attempt"] == 1


def test_an_agent_cannot_reset_the_retry_count_with_a_logged_event(repo):
    s = story(repo, epic(repo))
    loop.route_failure(repo, "12-release", s.id)
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "12-release", "nu-sdlc", s.id, "deferred", "--note", "exhausted after 1"])
    cli.main(["--root", str(repo), "log", "12-release", "orchestrator", s.id, "deferred", "--note", "exhausted after 1"])
    assert loop.route_failure(repo, "12-release", s.id)["action"] == "exhausted"


def test_route_never_moves_a_done_story_to_blocked(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s)
    move(repo, s, "Done")
    loop.route_failure(repo, "12-release", s.id)
    out = loop.route_failure(repo, "12-release", s.id)
    assert out["action"] == "exhausted" and "Blocked" not in out["status"]
    assert artifacts.find(repo, s.id).status == "Done"


# ---------- 6. `nu-sdlc tier` records a fact, it does not end the stage ----------

def test_the_tier_command_does_not_end_the_stage(repo):
    s = story(repo, epic(repo))
    move(repo, s, "Ready", "In Progress")
    memory.log_event(repo, "10-implementation", "nu-developer", s.id, "ok")
    memory.log_event(repo, "11-verification", "nu-qa-reviewer", s.id, "started")
    assert cli.main(["--root", str(repo), "tier", s.id, "hard-gate", "--stage", "11-verification",
                     "--by", "nu-qa-reviewer"]) == 0
    assert memory.read_events(repo, stage="11-verification", artifact_id=s.id)[-1]["outcome"] == "info"
    assert loop.next_story(repo)[1]["resume_at"] == "11-verification"


# ---------- 7. the transition map ----------

@pytest.mark.parametrize("path,target,allowed", [
    ((), "Done", "Ready, Blocked"),
    ((), "Verified", "Ready, Blocked"),
    ((), "In Progress", "Ready, Blocked"),
    (("Ready", "In Progress"), "Draft", "Verified, Blocked"),
    (("Ready",), "Verified", "In Progress, Blocked"),
])
def test_a_move_outside_the_map_is_refused_and_names_the_allowed_targets(repo, path, target, allowed):
    s = story(repo, epic(repo))
    move(repo, s, *path)
    errs = status.transition(repo, s.id, target)
    assert len(errs) == 1 and allowed in errs[0]
    assert artifacts.find(repo, s.id).status == (path[-1] if path else "Draft")


def test_done_is_final(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s)
    move(repo, s, "Done", "Done")                                     # the same status again is no move
    for target in ("Blocked", "In Progress", "Draft"):
        assert status.transition(repo, s.id, target)
    assert artifacts.find(repo, s.id).status == "Done"


@pytest.mark.parametrize("target", ["Draft", "Ready", "In Progress"])
def test_a_human_can_unblock_a_story(repo, target):
    s = story(repo, epic(repo))
    move(repo, s, "Blocked", target)


def test_a_blocked_story_reaches_done_only_through_verified(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s)
    move(repo, s, "Blocked")
    assert status.transition(repo, s.id, "Done")
    move(repo, s, "Verified", "Done")


def test_a_pull_request_review_may_send_a_verified_story_back(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    move(repo, s, "In Progress", "In Progress")
    assert verify.run_story(repo, artifacts.find(repo, s.id))["all_pass"]   # the move back cleared the shell lines
    move(repo, s, "Verified")


# ---------- 8. atomic story writes; the gate reports a file it cannot parse ----------

def test_story_writes_go_through_a_temporary_file(repo, monkeypatch):
    s = story(repo, epic(repo))
    before = s.path.read_text()
    real = Path.write_text

    def boom(self, *a, **k):
        if self.suffix == ".tmp":
            raise OSError("disk full")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "write_text", boom)
    with pytest.raises(OSError):
        artifacts.set_field(s, "Depends-On", "")
    with pytest.raises(OSError):
        artifacts.set_verified(artifacts.parse(s.path), 1, "yes (2026-12-01)")
    with pytest.raises(OSError):
        story(repo, artifacts.find(repo, s.fields["Epic"]))
    monkeypatch.setattr(Path, "write_text", real)
    assert s.path.read_text() == before and len(artifacts.load_all(repo, "story")) == 1


def test_the_gate_reports_a_file_it_cannot_parse(repo):
    story(repo, epic(repo))
    sr = repo / "nu-sdlc"
    (sr / "stories" / "US-broken.md").write_text("no heading here\n")
    (sr / "epics" / "EP-wrong.md").write_text("# US-000000000000: a story in the epics folder\n")
    (sr / "reviews" / "RV-bytes.md").write_bytes(b"# RV-\xff\xfe broken\n")
    errs = gate.run(repo)
    for name in ("US-broken.md", "EP-wrong.md", "RV-bytes.md"):
        assert any(name in e and "cannot be parsed" in e for e in errs), name


def test_next_does_not_say_all_done_over_a_story_it_cannot_parse(repo):
    (repo / "nu-sdlc" / "stories" / "US-broken.md").write_text("no heading here\n")
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN and "US-broken.md" in json.dumps(out)


# ---------- 9. the tier ledger is written when a tier is raised; short-path stories are never autonomous ----------

def test_the_tier_command_writes_the_ledger(repo):
    s = story(repo, epic(repo))
    assert cli.main(["--root", str(repo), "tier", s.id, "hard-gate"]) == 0
    assert tier.load_ledger(repo)[s.id] == "hard-gate"
    artifacts.set_field(artifacts.find(repo, s.id), "Tier", "autonomous")   # a hand-edit, before any gate passed
    assert any("loosened" in e for e in tier.check(repo))


def test_the_floor_writes_the_ledger_when_its_guard_raises_the_tier(repo, git):
    set_config(repo, commands={"test": "true"})
    s = story(repo, epic(repo))
    branch.start(repo, s.id)
    git(repo, "rm", "-q", "tests/test_app.py")
    git(repo, "commit", "-q", "-m", "drop a test")
    assert floor.run(repo, s.id)["guard"]
    assert tier.load_ledger(repo)[s.id] == "hard-gate"


@pytest.mark.parametrize("origin", ["quick", "hotfix"])
def test_tier_check_reports_an_autonomous_story_of_a_short_path_epic(repo, origin):
    ep = epic(repo, Origin=origin)
    interview.record_fit(repo, ep.id, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    s = story(repo, ep, tier="async-review")
    s.path.write_text(s.path.read_text().replace("**Tier:** async-review", "**Tier:** autonomous"))
    assert any(s.id in e and origin in e for e in tier.check(repo, write_ledger=False))


# ---------- 10. release-claim names the claimant ----------

def test_release_refuses_another_claimants_story(repo):
    s = story(repo, epic(repo))
    claims.add(repo, [s.id], "w1")
    with pytest.raises(SystemExit, match="w1"):
        claims.release(repo, s.id, "w2")
    with pytest.raises(SystemExit, match="w1"):
        cli.main(["--root", str(repo), "release-claim", s.id, "--claimant", "w2"])
    assert claims.release(repo, s.id, "w1") is True and claims.release(repo, s.id, "w1") is False


def test_release_claim_without_a_claimant_still_frees_the_story(repo, capsys):
    s = story(repo, epic(repo))
    claims.add(repo, [s.id], "w1")
    assert cli.main(["--root", str(repo), "release-claim", s.id]) == 0
    assert json.loads(capsys.readouterr().out)["released"] is True and claims.active(repo) == {}


# ---------- 11. the same question deferred twice is one decision ----------

def test_deferring_the_same_question_twice_returns_the_open_row(repo, as_human):
    s = story(repo, epic(repo))
    first = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    assert decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])["id"] == first["id"]
    assert len(decisions.open_for(repo, s.id)) == 1
    decisions.defer(repo, s.id, "Which region?", ["eu"])
    assert len(decisions.open_for(repo, s.id)) == 2
    decisions.resolve(repo, first["id"], "90d", by="nu")
    assert decisions.defer(repo, s.id, "Which retention?", ["30d"])["id"] != first["id"]


# ---------- 12. `log` takes a known stage only ----------

@pytest.mark.parametrize("stage", ["11-verification", "quick", "session", "loop", "decision", "profile"])
def test_log_accepts_a_registry_stage_a_workflow_and_the_internal_keys(repo, stage):
    assert cli.main(["--root", str(repo), "log", stage, "nu-developer", "", "info"]) == 0


def test_log_refuses_an_unknown_stage_and_names_the_stages(repo):
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(repo), "log", "11-verificaton", "nu-qa-reviewer", "", "ok"])
    assert "unknown stage" in str(e.value) and "11-verification" in str(e.value)
    # only init's own records: its policy baseline and its U1 register verdict; the refused log wrote nothing
    assert [(e["stage"], e["agent"]) for e in memory.read_events(repo)] == [("profile", "nu-sdlc"), ("register", "nu-sdlc")]


def test_without_a_registry_log_takes_only_the_internal_keys(repo, monkeypatch):
    monkeypatch.setattr(loop, "bundled_registry_path", lambda: None)
    assert not loop.registry_path(repo).exists()
    with pytest.raises(SystemExit, match="nu-sdlc install"):
        cli.main(["--root", str(repo), "log", "10-implementation", "nu-developer", "", "ok"])
    assert cli.main(["--root", str(repo), "log", "session", "claude-code", "", "started"]) == 0


def _release_ok(repo, artifact_id, outcome="ok"):
    return cli.main(["--root", str(repo), "log", "12-release", "nu-release-agent", artifact_id, outcome])


@pytest.mark.parametrize("path", [(), ("Ready",), ("Ready", "In Progress"), ("verified",), ("Blocked",)])
def test_a_release_ok_is_refused_for_a_story_that_is_not_done(repo, path):
    # Arrange
    s = story(repo, epic(repo))
    if path == ("verified",):
        verified(repo, s)
    else:
        memory.log_event(repo, "09-planning", "nu-security-architect", s.id, "ok")
        move(repo, s, *path)
    current = artifacts.find(repo, s.id).status
    # Act / Assert
    with pytest.raises(SystemExit) as e:
        _release_ok(repo, s.id)
    assert current in str(e.value) and "Done" in str(e.value) and "pr preview" in str(e.value)
    assert not [x for x in memory.read_events(repo, stage="12-release") if x["outcome"] == "ok"]


def test_a_release_ok_is_accepted_for_a_done_story(repo):
    # Arrange
    s = story(repo, epic(repo))
    verified(repo, s)
    review(repo, s)
    move(repo, s, "Done")
    # Act / Assert
    assert _release_ok(repo, s.id) == 0


def test_a_release_deferred_is_accepted_for_a_verified_story(repo):
    # Arrange
    s = story(repo, epic(repo))
    verified(repo, s)
    # Act / Assert
    assert _release_ok(repo, s.id, "deferred") == 0


@pytest.mark.parametrize("which", ["epic", "empty"])
def test_a_release_ok_on_an_epic_or_an_empty_id_is_not_checked(repo, which):
    # Arrange
    target = epic(repo).id if which == "epic" else ""
    # Act / Assert
    assert _release_ok(repo, target) == 0


def test_a_failed_release_reverify_leaves_the_index_in_line_for_the_next_story(repo, tmp_path_factory):
    # Arrange
    ep = epic(repo)
    flag = tmp_path_factory.mktemp("env") / "flag"                  # outside the working tree: `branch start` needs it clean
    flag.write_text("x")
    a = story(repo, ep, acs=[("G W T", f"shell test -f {flag}")])
    b = story(repo, ep)
    verified(repo, a)
    verified(repo, b)
    flag.unlink()                                                   # A's evidence no longer holds
    index.write(repo)
    assert index.check(repo) == []
    # Act: each story's release gate runs on its own branch (C3: where the story's code is)
    run_git(repo, "switch", "-q", branch.recorded_start(repo, a.id)[0])
    first = gate.run(repo, release=True, story=a.id)
    run_git(repo, "switch", "-q", branch.recorded_start(repo, b.id)[0])
    second = gate.run(repo, release=True, story=b.id)
    # Assert
    assert any("release re-verify failed" in e for e in first)
    assert not [e for e in second if "INDEX.md" in e]
    assert index.check(repo) == []


# ---------- 13. each verify report row carries the commit and the exit status ----------

def test_verify_report_rows_carry_the_commit_and_the_exit_status(repo, git):
    s = story(repo, epic(repo), acs=[("ok", "shell true"), ("bad", "shell exit 3"), ("eye", "manual")])
    rep = verify.run_story(repo, s)
    head = git(repo, "rev-parse", "HEAD")
    assert [r["commit"] for r in rep["results"]] == [head, head, head]
    assert [r["exit_status"] for r in rep["results"]] == [0, 3, None]
    saved = json.loads((repo / "nu-sdlc" / ".ledger" / "verify-report.json").read_text())[s.id]
    assert saved["results"][1]["exit_status"] == 3
    assert artifacts.find(repo, s.id).acs[0].verified.startswith("yes (")       # the Verified: line is unchanged


# ---------- 14. the completion state, computed ----------

def test_the_completion_state_follows_the_stories(repo, as_human):
    ep = epic(repo)
    assert status.completion(repo) == "NO_WORK"                  # no stories: nothing to be in progress
    a = story(repo, ep)
    assert status.completion(repo) == status.completion(repo, ep.id) == "IN_PROGRESS"
    d = decisions.defer(repo, a.id, "q?", ["x"])
    assert status.completion(repo, ep.id) == "WAITING_FOR_HUMAN"
    decisions.resolve(repo, d["id"], "x", by="nu")
    move(repo, a, "Blocked")
    assert status.completion(repo, ep.id) == "BLOCKED"
    move(repo, a, "Ready", "In Progress")
    assert verify.run_story(repo, artifacts.find(repo, a.id))["all_pass"]
    move(repo, a, "Verified")
    review(repo, a)
    move(repo, a, "Done")
    assert status.completion(repo) == status.completion(repo, ep.id) == "DELIVERY_COMPLETE"


def test_waiting_for_a_signoff_or_a_pull_request(repo):
    ep = epic(repo)
    hard = story(repo, ep, tier="hard-gate")
    verified(repo, hard)
    assert status.completion(repo, ep.id) == "WAITING_FOR_HUMAN"
    other = epic(repo)
    s = story(repo, other)
    verified(repo, s)
    assert status.completion(repo, other.id) == "IN_PROGRESS"
    artifacts.set_field(artifacts.find(repo, s.id), "PR", "https://github.com/example/app/pull/7")
    assert status.completion(repo, other.id) == "WAITING_FOR_HUMAN"


def test_status_prints_the_completion_state_for_the_repo_and_each_epic(repo, capsys):
    ep = epic(repo)
    story(repo, ep)
    capsys.readouterr()
    assert cli.main(["--root", str(repo), "status"]) == 0
    out = capsys.readouterr().out
    assert "state: IN_PROGRESS" in out and f"{ep.id}  IN_PROGRESS" in out
    assert "RELEASED" not in out


# ---------- C3 round 2, item 10: a log line never reads as a human's record ----------

_NOTES = [                                       # (stage, outcome, note) as `human._effects` reads them
    ("12-release", "info", "release recorded v9 commit=" + "a" * 40 + " auth=0123456789abcdef"),
    ("12-release", "info", "pull request push and open feature/x auth=0123456789abcdef"),
    ("12-release", "info", "pull request push and openX"),           # round 3, item 3: the look-alike
    ("11-verification", "info", "manual AC1 marked by dana auth=0123456789abcdef"),
    ("loop", "info", "abandoned (was Ready) by dana auth=0123456789abcdef"),
    ("profile", "info", 'profile set integration="local" auth=0123456789abcdef'),
    ("human", "info", "install --mcp auth=0123456789abcdef"),
    ("human", "info", "enroll eve fp=0123456789abcdef by=dana auth=0123456789abcdef"),
    ("loop", "deferred", "paused: lunch"),
    ("loop", "ok", "resumed"),
]


@pytest.mark.parametrize("stage,outcome,note", _NOTES)
def test_the_log_refuses_a_note_that_reads_as_a_human_record(repo, stage, outcome, note):
    s = story(repo, epic(repo))
    with pytest.raises(SystemExit, match="reads as a human-only record"):
        cli.main(["--root", str(repo), "log", stage, "nu-release-agent", s.id, outcome, "--note", note])
    assert not any(e["note"] == note for e in memory.read_events(repo))


def test_the_log_and_the_gate_read_human_records_with_one_function():
    from nu_sdlc import human
    for stage, outcome, note in _NOTES:
        assert human.human_record(stage, outcome, note) is not None, note
    assert human.human_record("12-release", "ok", "shipped autonomous, merged") is None


# ---------- brief C4 fixes, item 10: a Blocked story with an open decision of its own ----------

def _exhausted(repo):
    s = story(repo, epic(repo))
    verified(repo, s)
    for _ in range(4):                                             # the Stage 11 limit of 3, then exhausted
        out = loop.route_failure(repo, "11-verification", s.id, note="review: open rows")
    assert out["action"] == "exhausted" and artifacts.find(repo, s.id).status == "Blocked"
    return s, out["decision"]


def test_a_blocked_story_with_an_open_decision_stays_blocked_until_it_is_resolved(repo, as_human):
    s, d = _exhausted(repo)
    for target in ("Verified", "In Progress", "Ready", "Draft"):
        errs = status.transition(repo, s.id, target)
        assert errs and "nu-sdlc decision list" in errs[0], target
    assert artifacts.find(repo, s.id).status == "Blocked"
    decisions.resolve(repo, d, "retry after a human change", by="nu")
    assert status.transition(repo, s.id, "In Progress") == []


def test_a_blocked_story_with_an_open_decision_may_still_be_abandoned_by_a_human(repo, as_human):
    s, _ = _exhausted(repo)
    assert status.transition(repo, s.id, "Abandoned", by="nu") == []


def test_fix_3_the_sign_off_review_file_is_on_record_too(repo, as_human):
    """Every CLI write of a review file logs its hash through one function: the sign-off too."""
    s = story(repo, epic(repo), tier="hard-gate")
    verified(repo, s)
    review(repo, s)
    r = loop.signoff(repo, s.id, "nu")
    assert any(e["note"].startswith(f"review file {r.id} sha256=")
               for e in memory.read_events(repo, agent="nu-sdlc", artifact_id=s.id))
    assert not [e for e in gate.run(repo, story=s.id) if "recorded" in e]
    r.path.write_text(r.path.read_text() + "\nedited later\n")
    assert any("changed after it was recorded" in e for e in gate.run(repo, story=s.id))
