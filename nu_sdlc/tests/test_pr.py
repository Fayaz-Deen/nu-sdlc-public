"""The pull request commands. `gh` is replaced by a stub; the push goes to a local bare
repository. The enrolled test human `nu` is at a fake terminal in every test (`pr open` is a
human's and asks for the passphrase)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, floor, gate, index, loop, memory, pr, profile, status, verify  # noqa: E402
from conftest import code_review, run_git  # noqa: E402

pytestmark = pytest.mark.usefixtures("as_human")
PR_URL = "https://github.com/example/app/pull/7"


def make_story(repo, tier="autonomous", fields=None):
    epic = artifacts.new_artifact(repo, "epic", "E")
    story = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic.id, "Tier": tier, **(fields or {})},
                                   acs=[("G W T", "shell true")])
    index.write(repo)
    return story


def set_config(repo, **changes):
    path = repo / "nu-sdlc" / "config.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))


def verified(repo):
    """A story on its branch with a declared change of its own, floor passed, reviewed, Verified, and
    its release gate passed on the tip: what the pull-request route starts from (C3: `pr preview` and
    `pr open` read `gate --release --story <id> --check`)."""
    s = make_story(repo, fields={"Blast-Radius": "feature.txt"})
    set_config(repo, commands={"test": "true"})
    branch.start(repo, s.id)
    (repo / "feature.txt").write_text("x\n")
    run_git(repo, "add", "feature.txt")
    run_git(repo, "commit", "-q", "-m", "the story's change")
    for target in ("Ready", "In Progress"):
        assert status.transition(repo, s.id, target) == []
    assert cli.main(["--root", str(repo), "verify", "run", s.id]) == 0
    assert floor.run(repo, s.id)["ok"]
    code_review(repo, s.id)
    assert status.transition(repo, s.id, "Verified") == []
    index.write(repo)
    assert gate.run(repo, release=True, story=s.id) == []
    return artifacts.find(repo, s.id)


@pytest.fixture
def origin(repo, git, tmp_path_factory):
    """A bare repository as `origin`, and a profile that asks for pull requests."""
    bare = tmp_path_factory.mktemp("origin") / "app.git"
    git(repo, "init", "-q", "--bare", "-b", "main", str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    set_config(repo, integration="pr")
    return bare


@pytest.fixture
def gh(monkeypatch):
    """Replace `gh`: records each `gh pr` call in `calls` and answers it from `gh.answers` (a list of
    (rc, stdout, stderr)). A `gh api` call goes to `api_calls` and is answered from `gh.api` (path
    fragment -> answer); with no entry, the check-runs API answers with the CheckRun items of the last
    `pr view` as `github-actions` runs at its head, and the branch-protection reads find no protection."""
    class Stub:
        calls = []
        answers = []
        api_calls = []
        api = {}
        last_view = None

        def __call__(self, root, *args):
            if args[:1] == ("api",):
                self.api_calls.append(args)
                return self.api_answer(args[-1])
            self.calls.append(args)
            answer = self.answers.pop(0)
            self.last_view = answer
            return answer

        def api_answer(self, path):
            for fragment, answer in self.api.items():
                if fragment in path:
                    return answer
            if "/check-runs" in path:
                return check_runs_from(self.last_view)
            if "/rules/branches/" in path:
                return 0, "[]", ""
            return 1, json.dumps({"message": "Branch not protected"}), "gh: Branch not protected (HTTP 404)"
    stub = Stub()
    monkeypatch.setattr(pr, "_gh", stub)
    monkeypatch.setattr(pr, "has_gh", lambda: True)
    return stub


# ---------- pr preview ----------

def test_pr_preview_writes_the_file_and_nothing_else(repo, git):
    s = verified(repo)
    before = s.path.read_text()
    out = pr.preview(repo, s.id)
    text = (repo / "nu-sdlc" / "pr" / f"{s.id}.md").read_text()
    assert out["preview"].endswith(f"nu-sdlc/pr/{s.id}.md") and out["integration"] == "local"
    assert text.startswith(f"# {s.id}: Do thing\n")
    assert "- AC1: G W T (verified, yes" in text and "ok on commit" in text and "reviewer QA, verdict pass" in text
    assert s.path.read_text() == before and "PR" not in artifacts.find(repo, s.id).fields
    assert artifacts.find(repo, s.id).status == "Verified"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == s.fields["Branch"]
    events = memory.read_events(repo, stage="12-release", artifact_id=s.id)
    # the preview is written on a pass of the release gate (C3): its re-verify event, then that gate's A1 path
    # verdict for the story (not Done yet, so done=no), then the preview
    tip = git(repo, "rev-parse", "HEAD")
    assert [(e["agent"], e["outcome"], e["note"]) for e in events] == [
        ("nu-sdlc", "info", f"release re-verify ok commit={tip} floor=ok same=yes"),
        ("nu-sdlc", "info", f"release paths ok story={s.id} done=no commit={tip}"),
        ("nu-sdlc", "info", "pr preview written")]


def test_with_pull_requests_the_loop_holds_the_story_after_the_preview(repo, origin):
    s = verified(repo)
    assert loop.next_story(repo)[1]["resume_at"] == "12-release"
    assert pr.preview(repo, s.id)["integration"] == "pr"
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN and f"pr open {s.id}" in out["stories"][0]["why"]


def test_a_preview_of_a_story_that_is_not_verified_does_not_hold_it(repo, origin):
    s = make_story(repo)
    assert pr.preview(repo, s.id)["integration"] == "pr"
    assert [e["outcome"] for e in memory.read_events(repo, stage="12-release", artifact_id=s.id)] == ["info"]


@pytest.mark.parametrize("integration", ["pr", "local"])
def test_a_preview_of_a_story_that_is_not_verified_names_no_move_to_done(repo, integration):
    """C3 round 3, item 6 (walk_b1, case 1a): the next step is Stage 11, not a transition."""
    set_config(repo, integration=integration)
    s = make_story(repo)
    out = pr.preview(repo, s.id)
    assert "transition" not in out["next"] and "Verified" in out["next"]


def test_the_hold_ends_when_the_repo_stops_using_pull_requests(repo, origin):
    s = verified(repo)
    pr.preview(repo, s.id)
    assert loop.next_story(repo)[0] == loop.EXIT_AWAITING_HUMAN
    set_config(repo, integration="local")
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_WORK and out["resume_at"] == "12-release"


# ---------- pr open ----------

def test_pr_open_is_refused_for_an_agent(repo, origin, gh, monkeypatch):
    s = verified(repo)
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(repo), "pr", "open", s.id])
    assert gh.calls == [] and "PR" not in artifacts.find(repo, s.id).fields


def test_pr_open_pushes_and_opens_a_draft_with_a_title_and_an_empty_body(repo, origin, gh, git):
    s = verified(repo)
    gh.answers = [(0, f"Creating pull request\n{PR_URL}\n", "")]
    out = pr.open_pr(repo, s.id)
    assert out["action"] == "opened" and out["pr"] == PR_URL
    assert gh.calls == [("pr", "create", "--title", f"{s.id}: Do thing", "--body", "", "--base", "main",
                         "--head", s.fields["Branch"], "--draft")]
    assert git(origin, "rev-parse", s.fields["Branch"]) == git(repo, "rev-parse", "HEAD")     # pushed
    assert artifacts.find(repo, s.id).fields["PR"] == PR_URL
    assert pr.open_pr(repo, s.id)["action"] == "updated" and len(gh.calls) == 1               # second call only pushes


def test_pr_open_cites_its_authorization_before_the_network_and_logs_the_outcome_apart(repo, origin, gh, monkeypatch):
    """A slow push or `gh` must not leave the effect outside the window of its authorization."""
    import time as _time
    from nu_sdlc import human
    monkeypatch.setattr(human, "MAX_AGE_SEC", 1)
    s = verified(repo)

    def slow_gh(root, *args):
        _time.sleep(2.2)
        gh.calls.append(args)
        return 0, f"{PR_URL}\n", ""
    monkeypatch.setattr(pr, "_gh", slow_gh)
    assert pr.open_pr(repo, s.id)["action"] == "opened"
    notes = [e["note"] for e in memory.read_events(repo, stage="12-release", artifact_id=s.id)]
    cited = [n for n in notes if n.startswith("pull request push and open")]
    assert len(cited) == 1 and "auth=" in cited[0]
    assert notes.index(cited[0]) < notes.index(f"pull request opened: {PR_URL}")
    assert human.problems(repo) == []


def test_a_failed_push_is_logged_as_an_outcome_after_the_citation(repo, gh, git):
    s = verified(repo)
    set_config(repo, integration="pr")
    git(repo, "remote", "add", "origin", "/nonexistent/remote.git")
    with pytest.raises(SystemExit, match="git push failed"):
        pr.open_pr(repo, s.id)
    notes = [e["note"] for e in memory.read_events(repo, stage="12-release", artifact_id=s.id)]
    assert any(n.startswith("pull request push and open") for n in notes)
    assert any(n.startswith("pull request failed: git push") for n in notes) and gh.calls == []


def test_pr_open_ready_drops_the_draft_flag(repo, origin, gh):
    s = verified(repo)
    gh.answers = [(0, PR_URL + "\n", "")]
    assert cli.main(["--root", str(repo), "pr", "open", s.id, "--ready"]) == 0
    assert "--draft" not in gh.calls[0]


def test_without_gh_pr_open_prints_the_steps_and_changes_nothing(repo, origin, git, monkeypatch):
    s = verified(repo)
    monkeypatch.setattr(pr, "has_gh", lambda: False)
    out = pr.open_pr(repo, s.id)
    assert out["action"] == "manual" and out["steps"][0] == f"git push -u origin {s.fields['Branch']}"
    assert git(origin, "branch", "--list") == "" and "PR" not in artifacts.find(repo, s.id).fields


def test_pr_open_is_only_for_repos_that_use_pull_requests(repo, gh):
    s = verified(repo)
    with pytest.raises(SystemExit, match="local"):
        pr.open_pr(repo, s.id)


def test_pr_open_links_a_pull_request_that_already_exists(repo, origin, gh):
    s = verified(repo)
    gh.answers = [(1, "", "a pull request for this branch already exists"),
                  (0, json.dumps({"url": PR_URL, "state": "OPEN"}), "")]
    out = pr.open_pr(repo, s.id)
    assert out["action"] == "linked" and artifacts.find(repo, s.id).fields["PR"] == PR_URL
    assert gh.calls[-1] == ("pr", "view", s.fields["Branch"], "--json", "url,state")


def test_pr_open_does_not_link_a_closed_pull_request(repo, origin, gh):
    s = verified(repo)
    gh.answers = [(1, "", "could not create"), (0, json.dumps({"url": PR_URL, "state": "CLOSED"}), "")]
    with pytest.raises(SystemExit, match="gh pr create"):
        pr.open_pr(repo, s.id)
    assert "PR" not in artifacts.find(repo, s.id).fields


def test_pr_open_needs_a_floor_pass_on_the_commit_it_pushes(repo, origin, gh, git):
    s = verified(repo)
    (repo / "app.py").write_text("VALUE = 9\n")
    git(repo, "commit", "-q", "-am", "after the floor")
    with pytest.raises(SystemExit, match="verify floor"):
        pr.open_pr(repo, s.id)
    assert gh.calls == [] and git(origin, "branch", "--list") == ""


def test_a_cleared_pr_field_does_not_swallow_the_field_after_it(repo, origin, gh):
    s = opened(repo, gh)
    artifacts.set_field(artifacts.find(repo, s.id), "Depends-On", "US-000000000000")
    gh.answers = [view("CLOSED")]
    pr.sync(repo, s.id)
    fields = artifacts.find(repo, s.id).fields
    assert fields["PR"] == "" and fields["Depends-On"] == "US-000000000000"


def test_pr_open_fails_in_plain_words_when_gh_names_no_pull_request(repo, origin, gh):
    s = verified(repo)
    gh.answers = [(0, "", ""), (1, "", "no pull requests found")]
    with pytest.raises(SystemExit, match="gh pr create"):
        pr.open_pr(repo, s.id)
    assert "PR" not in artifacts.find(repo, s.id).fields


def test_pr_open_needs_a_base_branch(repo, origin, gh, git, monkeypatch):
    s = verified(repo)
    real = profile.effective(repo)
    monkeypatch.setattr(profile, "effective", lambda root: {**real, "base_branch": None})
    with pytest.raises(SystemExit, match="no base branch"):
        pr.open_pr(repo, s.id)
    assert gh.calls == [] and git(origin, "branch", "--list") == ""


# ---------- pr sync ----------

def opened(repo, gh):
    s = verified(repo)
    pr.preview(repo, s.id)
    gh.answers = [(0, PR_URL + "\n", "")]
    pr.open_pr(repo, s.id)
    return s


GREEN = [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}]


def check_runs_from(view_answer, app="github-actions"):
    """What the check-runs API answers for the CheckRun items of a `gh pr view` answer: the same runs,
    made by `app`, at the pull request's head."""
    data = json.loads(view_answer[1]) if view_answer and view_answer[0] == 0 else {}
    runs = [{"id": 1000 + i, "name": c["name"], "head_sha": data.get("headRefOid"),
             "status": str(c.get("status") or "").lower(), "conclusion": str(c.get("conclusion") or "").lower() or None,
             "completed_at": "2026-12-01T10:00:00Z", "app": {"slug": app}}
            for i, c in enumerate(data.get("statusCheckRollup") or []) if "name" in c]
    return 0, json.dumps({"total_count": len(runs), "check_runs": runs}), ""


def view(state, decision="", reviews=(), comments=(), head=None, checks=GREEN):
    """What `gh pr view` answers; `gh` names the head commit of every pull request and its checks."""
    answer = {"state": state, "url": PR_URL, "reviewDecision": decision,
              "reviews": list(reviews), "comments": list(comments), "statusCheckRollup": list(checks)}
    return (0, json.dumps({**answer, **({"headRefOid": head} if head else {})}), "")


def merged_view(repo, s, checks=GREEN):
    """A merged pull request whose head is the commit the floor passed on, as `pr open` pushed it."""
    return view("MERGED", head=floor.last_result(repo, s.id)[1], checks=checks)


def test_pr_sync_moves_a_merged_story_to_done(repo, origin, gh):
    s = opened(repo, gh)
    assert "pr sync" in loop.next_story(repo)[1]["stories"][0]["why"]
    gh.answers = [merged_view(repo, s)]
    assert cli.main(["--root", str(repo), "pr", "sync", s.id]) == 0
    assert gh.calls[-1] == ("pr", "view", PR_URL, "--json", "state,url,reviewDecision,reviews,comments,headRefOid,"
                                                     "baseRefName,statusCheckRollup")
    assert artifacts.find(repo, s.id).status == "Done"
    assert memory.read_events(repo, artifact_id=s.id)[-1]["note"] == f"merged {PR_URL}"
    assert loop.next_story(repo)[0] == loop.EXIT_ALL_DONE


# ---------- the product's CI as evidence (config pr_ci) ----------

def test_pr_sync_records_the_ci_at_the_head_once(repo, origin, gh):
    s = opened(repo, gh)
    head = floor.last_result(repo, s.id)[1]
    gh.answers = [view("OPEN", head=head)] * 2
    pr.sync(repo, s.id)
    pr.sync(repo, s.id)
    notes = [e["note"] for e in memory.read_events(repo, artifact_id=s.id) if e["note"].startswith("ci=")]
    # D4: the record names the check's kind, app, completion time and run id (it was `ci=green ...: test=success`)
    assert notes == [f"ci=passing commit={head}: run:test@github-actions=success,2026-12-01T10:00:00Z,1000,trusted"]
    assert pr.latest_ci(repo, s.id) == ("passing", head, [("test", "success")])


def test_green_ci_lets_the_merged_story_be_done(repo, origin, gh):
    s = opened(repo, gh)
    gh.answers = [merged_view(repo, s)]
    assert pr.sync(repo, s.id)["action"] == "done"
    assert artifacts.find(repo, s.id).status == "Done"


@pytest.mark.parametrize("checks, words", [
    ([GREEN[0], {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "FAILURE"}],
     "is red: lint (failure)"),
    ([{"__typename": "StatusContext", "context": "ci/build", "state": "ERROR"}], "is red: ci/build (error)"),
    ([GREEN[0], {"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS", "conclusion": ""}],
     "is pending: e2e (in_progress)"),
])
def test_red_or_pending_ci_refuses_done_and_names_the_checks(repo, origin, gh, checks, words):
    s = opened(repo, gh)
    gh.answers = [merged_view(repo, s, checks=checks)]
    out = pr.sync(repo, s.id)
    assert out["action"] == "none" and any(words in e for e in out["errors"]), out
    assert artifacts.find(repo, s.id).status == "Verified"


def test_no_checks_refuses_done_unless_the_config_allows_none(repo, origin, gh):
    s = opened(repo, gh)
    gh.answers = [merged_view(repo, s, checks=())]
    out = pr.sync(repo, s.id)
    assert any("no CI checks" in e and "allow-none" in e for e in out["errors"])
    set_config(repo, pr_ci="allow-none")
    gh.answers = [merged_view(repo, s, checks=())]
    assert pr.sync(repo, s.id)["action"] == "done"


def test_allow_none_still_refuses_red_ci(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci="allow-none")
    gh.answers = [merged_view(repo, s, checks=[{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}])]
    assert any("is red: test (failure)" in e for e in pr.sync(repo, s.id)["errors"])


def test_a_repo_from_before_pr_ci_moves_to_done_as_before(repo, origin, gh):
    s = opened(repo, gh)
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({k: v for k, v in json.loads(cfg.read_text()).items() if k != "pr_ci"}))
    gh.answers = [merged_view(repo, s, checks=[{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}])]
    assert pr.sync(repo, s.id)["action"] == "done"


def test_ci_recorded_for_another_commit_is_not_evidence(repo, origin, gh, git):
    s = opened(repo, gh)
    (repo / "feature.txt").write_text("y\n")
    git(repo, "commit", "-qam", "pushed on the host, never floored")
    other = git(repo, "rev-parse", "HEAD")
    gh.answers = [view("MERGED", head=other)]
    out = pr.sync(repo, s.id)
    assert out["action"] == "none" and any("not the commit the verify floor passed on" in e for e in out["errors"])
    assert pr.latest_ci(repo, s.id)[1] == other
    assert pr.ci_problem(repo, s.id, floor.last_result(repo, s.id)[1]).startswith(f"{s.id}: no CI result")


def merged_and_branch_deleted(repo, git, s):
    """What a human does after the merge: back on the base branch, which has moved on (the merge
    commit), and the local story branch gone."""
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-D", s.fields["Branch"])
    git(repo, "commit", "-q", "--allow-empty", "-m", "Merge pull request #7")


def test_pr_sync_moves_a_merged_story_to_done_after_its_branch_is_deleted(repo, origin, gh, git):
    s = opened(repo, gh)
    merged_and_branch_deleted(repo, git, s)
    gh.answers = [merged_view(repo, s)]
    out = pr.sync(repo, s.id)
    assert out["action"] == "done" and "errors" not in out
    assert artifacts.find(repo, s.id).status == "Done"


def test_pr_sync_still_needs_a_passing_independent_review(repo, origin, gh, git):
    s = opened(repo, gh)
    artifacts.new_artifact(repo, "review", "again", fields={"Story": s.id, "Author": "Engineering", "Reviewer": "QA",
                                                            "Verdict": "fail"})
    index.write(repo)
    merged_and_branch_deleted(repo, git, s)
    gh.answers = [merged_view(repo, s)]
    out = pr.sync(repo, s.id)
    assert out["action"] == "none" and any("Verdict fail" in e for e in out["errors"])
    assert artifacts.find(repo, s.id).status == "Verified"


def test_the_transition_command_still_needs_the_floor_after_the_branch_is_deleted(repo, origin, gh, git):
    s = opened(repo, gh)
    merged_and_branch_deleted(repo, git, s)
    assert cli.main(["--root", str(repo), "transition", s.id, "Done"]) == 1
    assert artifacts.find(repo, s.id).status == "Verified"


def asks_for_changes(when, body="Handle zero."):
    return {"author": {"login": "ana"}, "state": "CHANGES_REQUESTED", "body": body, "submittedAt": when}


def test_pr_sync_sends_requested_changes_back_to_stage_10(repo, origin, gh):
    s = opened(repo, gh)
    first = asks_for_changes("2026-12-01T10:00:00Z")
    gh.answers = [view("OPEN", "CHANGES_REQUESTED", reviews=[first],
                       comments=[{"author": {"login": "raj"}, "body": "Rename it."}])]
    out = pr.sync(repo, s.id)
    assert out["action"] == "changes-requested" and out["route"]["action"] == "retry"
    assert out["route"]["category"] == "implementation"           # classified, so C1 reads the route as held
    [verdict] = [e["note"] for e in memory.read_events(repo, stage="loop", artifact_id=s.id)
                 if e["agent"] == "nu-sdlc" and e["note"].startswith(loop.ROUTE_VERDICT_NOTE)]
    assert verdict.startswith("route verdict ok ") and "category=implementation" in verdict.split()
    assert out["comments"] == ["ana [CHANGES_REQUESTED]: Handle zero.", "raj: Rename it."]
    assert artifacts.find(repo, s.id).status == "In Progress"
    rc, nxt = loop.next_story(repo)
    assert rc == loop.EXIT_WORK and nxt["resume_at"] == "10-implementation"


def test_one_review_sends_the_story_back_one_time(repo, origin, gh):
    s = opened(repo, gh)
    first = asks_for_changes("2026-12-01T10:00:00Z")
    gh.answers = [view("OPEN", "CHANGES_REQUESTED", reviews=[first])]
    assert pr.sync(repo, s.id)["route"]["attempt"] == 1
    assert verify.run_story(repo, artifacts.find(repo, s.id))["all_pass"]   # the move back cleared the shell lines
    assert status.transition(repo, s.id, "Verified") == []         # reworked and verified; the reviewer has not looked again
    pr.preview(repo, s.id)
    gh.answers = [view("OPEN", "CHANGES_REQUESTED", reviews=[first])]
    out = pr.sync(repo, s.id)
    assert out["action"] == "none" and "already" in out["note"]
    assert artifacts.find(repo, s.id).status == "Verified"
    gh.answers = [view("OPEN", "CHANGES_REQUESTED", reviews=[first, asks_for_changes("2026-12-02T09:00:00Z", "Still wrong.")])]
    again = pr.sync(repo, s.id)["route"]
    assert again["attempt"] == 2                                   # a new review is new work
    # the same kind of failure twice in a row: the same fix again is not a strategy (C1)
    assert again["action"] in ("reassess", "exhausted") and again.get("category") == "implementation"


def test_the_hold_asks_for_a_push_when_the_branch_has_new_commits(repo, origin, gh, git):
    s = opened(repo, gh)
    (repo / "app.py").write_text("VALUE = 5\n")
    git(repo, "commit", "-q", "-am", "rework")
    why = loop.next_story(repo)[1]["stories"][0]["why"]
    assert f"pr open {s.id}" in why and "not pushed" in why


def test_pr_sync_on_a_closed_pull_request_clears_it(repo, origin, gh):
    s = opened(repo, gh)
    gh.answers = [view("CLOSED")]
    out = pr.sync(repo, s.id)
    assert out["action"] == "closed" and not artifacts.find(repo, s.id).fields.get("PR")
    assert f"pr open {s.id}" in loop.next_story(repo)[1]["stories"][0]["why"]


@pytest.mark.parametrize("value", ["--web", "https://example.com/x", PR_URL + " --web"])
def test_pr_sync_refuses_a_pr_field_that_is_not_a_pull_request_url(repo, origin, gh, value):
    s = verified(repo)
    artifacts.set_field(artifacts.find(repo, s.id), "PR", value)
    with pytest.raises(SystemExit, match="not a pull request URL"):
        pr.sync(repo, s.id)
    assert gh.calls == []


def test_pr_sync_on_an_open_pull_request_changes_nothing(repo, origin, gh):
    s = opened(repo, gh)
    gh.answers = [view("OPEN", comments=[{"author": {"login": "raj"}, "body": "Looks fine."}])]
    out = pr.sync(repo, s.id)
    assert out["state"] == "open" and out["action"] == "none" and out["comments"] == ["raj: Looks fine."]
    assert artifacts.find(repo, s.id).status == "Verified"


def test_without_gh_pr_sync_prints_the_steps_and_changes_nothing(repo, origin, gh, monkeypatch):
    s = opened(repo, gh)
    monkeypatch.setattr(pr, "has_gh", lambda: False)
    out = pr.sync(repo, s.id)
    assert out["state"] == "manual" and PR_URL in out["steps"][0]
    assert artifacts.find(repo, s.id).status == "Verified"


def test_pr_sync_without_a_pull_request_says_so(repo):
    s = make_story(repo)
    assert pr.sync(repo, s.id)["state"] == "none"
