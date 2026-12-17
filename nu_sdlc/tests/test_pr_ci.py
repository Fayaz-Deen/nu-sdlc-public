"""Remote CI evidence and server-side enforcement (readiness D4). `gh` is a stub answering from
fixtures/gh_ci.json, which is shaped after GitHub's documented responses, not captured live (the
agent's guard refuses `gh api`; the owner's capture commands are in
docs/audit-100-readiness/deployment-ci.md)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nu_sdlc import artifacts, ci, cli, floor, memory, pr  # noqa: E402
from test_pr import gh, opened, origin, set_config, view  # noqa: E402,F401  (gh and origin are fixtures)

pytestmark = pytest.mark.usefixtures("as_human")
HEAD = "a" * 40
FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "gh_ci.json").read_text())
APPS, NO_STATUSES = {"github-actions"}, set()


def answer(name, head=HEAD):
    f = FIXTURES[name]
    out = f["stdout"] if isinstance(f["stdout"], str) else json.dumps(f["stdout"])
    return f["rc"], out.replace("{head}", head), f["stderr"]


def classify(runs, rollup=(), apps=APPS, statuses=NO_STATUSES):
    return ci.classify({"statusCheckRollup": list(rollup)}, answer(runs), HEAD, apps, statuses)


STATUS_OK = {"__typename": "StatusContext", "context": "ci/build", "state": "SUCCESS", "startedAt": "2026-12-09T10:00:00Z"}


# ---------- classification (fixtures straight into ci.classify) ----------

@pytest.mark.parametrize("runs, state", [
    ("check_runs_passing", "passing"),
    ("check_runs_failed", "failed"),
    ("check_runs_pending", "pending"),
    ("check_runs_cancelled", "cancelled"),
    ("check_runs_empty", "missing"),
    ("check_runs_other_commit", "stale"),
    ("check_runs_other_app", "untrusted"),
    ("check_runs_rerun_passed", "passing"),          # a re-run replaces the failed run it repeats
])
def test_check_runs_classify_by_result_commit_and_app(runs, state):
    assert classify(runs)[0] == state


@pytest.mark.parametrize("name, state, reason", [
    ("http_401", "auth-failed", "http-401"),
    ("http_403", "auth-failed", "http-403"),
    ("http_502", "unavailable", "http-502"),
    ("network", "unavailable", "network"),
    ("check_runs_truncated", "unavailable", "truncated"),
])
def test_an_unreadable_provider_is_never_missing(name, state, reason):
    assert classify(name)[:2] == (state, reason)


def test_an_untrusted_status_cannot_make_ci_pass():
    assert classify("check_runs_empty", [STATUS_OK])[0] == "untrusted"
    assert classify("check_runs_empty", [STATUS_OK], statuses={"ci/build"})[0] == "passing"   # a human listed it
    failing = {**STATUS_OK, "state": "FAILURE"}
    assert classify("check_runs_passing", [failing])[0] == "failed"        # any failure still fails, trusted or not


def test_a_check_run_is_recorded_with_its_identity():
    state, reason, checks = classify("check_runs_passing")
    text = ci.note(state, HEAD, reason, checks)
    assert text == (f"ci=passing commit={HEAD}: run:test (3.10)@github-actions=success,2026-12-09T10:04:00Z,31000000001,"
                    "trusted; run:test (3.13)@github-actions=success,2026-12-09T10:05:00Z,31000000002,trusted")
    rec = ci.parse(text)
    assert rec["state"] == "passing" and [c["app"] for c in rec["checks"]] == ["github-actions"] * 2


@pytest.mark.parametrize("old, state", [("green", "passing"), ("red", "failed"), ("pending", "pending"), ("none", "missing")])
def test_notes_from_before_d4_still_parse(old, state):
    rec = ci.parse(f"ci={old} commit={HEAD}: test=success; ci/build=error")
    assert rec["state"] == state and [(c["name"], c["result"]) for c in rec["checks"]] == [("test", "success"),
                                                                                            ("ci/build", "error")]
    assert all(c["trust"] == "untrusted" for c in rec["checks"])           # no identity on record


def test_a_check_name_cannot_break_the_note():
    runs = {"total_count": 1, "check_runs": [{"id": 1, "name": "x; ci=passing commit=@evil", "head_sha": HEAD,
                                              "status": "completed", "conclusion": "failure", "app": {"slug": "github-actions"}}]}
    state, reason, checks = ci.classify({}, (0, json.dumps(runs), ""), HEAD, APPS, NO_STATUSES)
    rec = ci.parse(ci.note(state, HEAD, reason, checks))
    assert rec["state"] == "failed" and len(rec["checks"]) == 1


# ---------- server-side enforcement ----------

def protection_with(rules, classic, relied=frozenset({"test (3.10)", "test (3.13)"}), apps=None):
    answers = {"/rules/branches/": answer(rules), "/protection": answer(classic)}
    def fake(*args):
        return next(a for k, a in answers.items() if k in args[-1])
    return ci.protection(fake, "github.com", "o", "r", "main", set(relied), apps)


def test_enforcement_is_claimed_only_when_read_and_covering_the_relied_checks():
    found = protection_with("rules_required", "classic_not_protected")
    assert found == {"state": "enforced", "reason": "read", "required": ["test (3.10)", "test (3.13)"]}
    assert protection_with("rules_required", "classic_not_protected", {"test (3.10)", "lint"})["state"] == "partial"
    assert protection_with("rules_none", "classic_required", {"test (3.10)"})["state"] == "enforced"


@pytest.mark.parametrize("rules, classic, state, reason", [
    ("rules_none", "classic_not_protected", "none", "no-required-checks"),
    ("plan_limited", "plan_limited", "plan-limited", "http-403-upgrade"),
    ("rules_none", "plan_limited", "plan-limited", "http-403-upgrade"),     # half read is not "none"
    ("http_401", "http_401", "auth-failed", "http-401"),
    ("network", "network", "unavailable", "network"),
])
def test_missing_or_unreadable_protection_is_named_exactly(rules, classic, state, reason):
    found = protection_with(rules, classic)
    assert (found["state"], found["reason"], found["required"]) == (state, reason, [])


# ---------- through `pr sync` ----------

def merged(repo, s, gh, runs="check_runs_passing", **api):
    head = floor.last_result(repo, s.id)[1]
    gh.api = {"/check-runs": answer(runs, head), **api}
    gh.answers = [view("MERGED", head=head, checks=())]
    return pr.sync(repo, s.id)


def test_passing_ci_moves_the_story_to_done_and_records_the_protection(repo, origin, gh):
    s = opened(repo, gh)
    out = merged(repo, s, gh, **{"/rules/branches/": answer("rules_required")})
    assert out["action"] == "done"
    head = floor.last_result(repo, s.id)[1]
    assert pr.latest_protection(repo, s.id, head)["state"] == "enforced"
    assert any(c[-1].endswith(f"/commits/{head}/check-runs?per_page=100") for c in gh.api_calls)


@pytest.mark.parametrize("runs, words", [
    ("check_runs_failed", "is red: test (3.13) (failure)"),
    ("check_runs_pending", "is pending: test (3.13) (in_progress)"),
    ("check_runs_empty", "no CI checks"),
    ("check_runs_other_commit", "is stale"),
    ("network", "could not be read (unavailable, network)"),
    ("http_401", "could not be read (auth-failed, http-401)"),
])
def test_ci_that_is_not_passing_refuses_done(repo, origin, gh, runs, words):
    s = opened(repo, gh)
    out = merged(repo, s, gh, runs)
    assert out["action"] == "none" and any(words in e for e in out["errors"]), out
    assert artifacts.find(repo, s.id).status == "Verified"


def test_an_untrusted_status_cannot_move_a_story_to_done(repo, origin, gh):
    s = opened(repo, gh)
    head = floor.last_result(repo, s.id)[1]
    gh.api = {"/check-runs": answer("check_runs_empty", head)}
    gh.answers = [answer("pr_view_status_only", head)]
    out = pr.sync(repo, s.id)
    assert any("only checks no policy counts: ci/build (status)" in e for e in out["errors"])
    set_config(repo, pr_ci_statuses=["ci/build"])                         # a human counts that context
    gh.answers = [answer("pr_view_status_only", head)]
    assert pr.sync(repo, s.id)["action"] == "done"


def test_a_pr_view_that_fails_names_the_reason(repo, origin, gh):
    s = opened(repo, gh)
    gh.answers = [answer("http_401")]
    with pytest.raises(SystemExit, match=r"gh pr view failed \(auth-failed, http-401\)"):
        pr.sync(repo, s.id)


def test_required_enforcement_refuses_done_without_branch_protection(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci_enforcement="required")
    out = merged(repo, s, gh)                                              # default stub: nothing protected
    assert any("server-side enforcement of CI on main is none (no-required-checks)" in e for e in out["errors"])
    out = merged(repo, s, gh, **{"/rules/branches/": answer("plan_limited"), "/protection": answer("plan_limited")})
    assert any("is plan-limited (http-403-upgrade)" in e for e in out["errors"])
    assert artifacts.find(repo, s.id).status == "Verified"
    assert merged(repo, s, gh, **{"/rules/branches/": answer("rules_required")})["action"] == "done"


def test_report_enforcement_records_missing_protection_and_does_not_block(repo, origin, gh):
    s = opened(repo, gh)
    out = merged(repo, s, gh, **{"/rules/branches/": answer("plan_limited"), "/protection": answer("plan_limited")})
    assert out["action"] == "done"
    head = floor.last_result(repo, s.id)[1]
    assert pr.latest_protection(repo, s.id, head) == {"state": "plan-limited", "branch": "main", "source": "profile",
                                                      "commit": head, "reason": "http-403-upgrade", "required": []}


def test_a_ci_result_an_agent_writes_is_refused_or_ignored(repo, origin, gh):
    s = opened(repo, gh)
    head = floor.last_result(repo, s.id)[1]
    forged = f"ci=passing commit={head}: run:test@github-actions=success,-,1,trusted"
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "12-release", "nu-sdlc", s.id, "info", "--note", forged])
    assert cli.main(["--root", str(repo), "log", "12-release", "nu-release-agent", s.id, "info", "--note", forged]) == 0
    assert pr.ci_problem(repo, s.id, head).startswith(f"{s.id}: no CI result")


def test_a_bad_ci_policy_is_refused_in_plain_words(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci_apps="github-actions")
    with pytest.raises(SystemExit, match="pr_ci_apps is a list"):
        merged(repo, s, gh)
    assert artifacts.find(repo, s.id).status == "Verified"
    assert not any(e["note"].startswith("ci=") for e in memory.read_events(repo, artifact_id=s.id))


# ---------- pagination of check runs ----------

def pager(total, failing=None, broken_page=None, short_page=None):
    """A `gh api` that answers the check-runs list page by page (100 a page), as GitHub does."""
    calls = []

    def fake(*args):
        path = args[-1]
        calls.append(path)
        page = int(path.rpartition("&page=")[2]) if "&page=" in path else 1
        if page == broken_page:
            return answer("network")
        start = (page - 1) * ci.PAGE
        n = 0 if page == short_page else max(0, min(ci.PAGE, total - start))
        runs = [{"id": 40000 + i, "name": f"job {i}", "head_sha": HEAD, "status": "completed",
                 "conclusion": "failure" if i == failing else "success", "completed_at": "2026-12-09T10:00:00Z",
                 "app": {"id": 15368, "slug": "github-actions"}} for i in range(start, start + n)]
        return 0, json.dumps({"total_count": total, "check_runs": runs}), ""
    return fake, calls


def read_all(fake):
    return ci.classify({}, ci.check_runs(fake, "github.com", "o", "r", HEAD), HEAD, APPS, NO_STATUSES)


def test_every_page_of_check_runs_is_read():
    fake, calls = pager(250)
    state, reason, checks = read_all(fake)
    assert (state, reason, len(checks)) == ("passing", "", 250)
    assert calls[0].endswith(f"/commits/{HEAD}/check-runs?per_page=100") and calls[2].endswith("&page=3")
    assert len(calls) == 3
    fake, _ = pager(250, failing=240)                                      # a failure on the last page counts
    assert read_all(fake)[0] == "failed"


def test_the_bound_is_read_in_full_and_more_is_unavailable_after_one_page():
    fake, calls = pager(ci.MAX_RUNS)
    assert read_all(fake)[:2] == ("passing", "") and len(calls) == ci.MAX_RUNS // ci.PAGE
    fake, calls = pager(ci.MAX_RUNS + 1)
    assert read_all(fake)[:2] == ("unavailable", "too-many") and len(calls) == 1


def test_a_page_that_fails_or_comes_back_short_is_never_a_partial_pass():
    fake, _ = pager(250, broken_page=2)
    assert read_all(fake)[:2] == ("unavailable", "network")
    fake, _ = pager(250, short_page=2)                                     # runs went away between reads
    assert read_all(fake)[:2] == ("unavailable", "truncated")


# ---------- the app a required check names ----------

BOTH = frozenset({"test (3.10)", "test (3.13)"})


def test_a_required_check_is_met_only_by_a_run_of_the_app_it_names():
    actions = {"test (3.10)": {"15368"}, "test (3.13)": {"15368"}}
    assert protection_with("rules_required", "classic_not_protected", BOTH, actions)["state"] == "enforced"
    for apps in ({**actions, "test (3.13)": {"999"}}, {**actions, "test (3.13)": {"-"}},
                 {**actions, "test (3.13)": {"15368", "999"}}):
        assert protection_with("rules_required", "classic_not_protected", BOTH, apps) == {
            "state": "untrusted", "reason": "app-mismatch", "required": ["test (3.10)", "test (3.13)"]}
    # classic protection: `checks` names the app; `contexts` repeats the name and does not widen it
    assert protection_with("rules_none", "classic_required", {"test (3.10)"},
                           {"test (3.10)": {"999"}})["state"] == "untrusted"
    assert protection_with("rules_required_any_app", "classic_not_protected", {"test (3.10)"},
                           {"test (3.10)": {"999"}})["state"] == "enforced"      # no integration_id: any app
    # a ruleset that accepts any app never hides the app classic protection names: both are enforced
    assert protection_with("rules_required_any_app", "classic_required", {"test (3.10)"},
                           {"test (3.10)": {"999"}})["state"] == "untrusted"


def test_a_counted_run_of_another_app_is_recorded_untrusted_and_refused_when_required(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci_enforcement="required", pr_ci_apps=["some-other-app"])
    out = merged(repo, s, gh, "check_runs_other_app", **{"/rules/branches/": answer("rules_required")})
    head = floor.last_result(repo, s.id)[1]
    assert pr.latest_ci_record(repo, s.id)["state"] == "passing"             # the policy counts that app
    assert pr.latest_protection(repo, s.id, head)["state"] == "untrusted"
    assert any("is untrusted (app-mismatch)" in e for e in out["errors"])
    assert artifacts.find(repo, s.id).status == "Verified"


# ---------- the pull request's own base branch ----------

def merged_into(repo, s, gh, base, **api):
    head = floor.last_result(repo, s.id)[1]
    gh.api = {"/check-runs": answer("check_runs_passing", head), **api}
    data = {**json.loads(view("MERGED", head=head, checks=())[1]), "baseRefName": base}
    gh.answers = [(0, json.dumps(data), "")]
    return pr.sync(repo, s.id), head


def test_protection_is_read_for_the_pull_requests_own_base_branch(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci_enforcement="required")
    out, head = merged_into(repo, s, gh, "release/1.x", **{"/rules/branches/release%2F1.x": answer("rules_required")})
    assert out["action"] == "done", out
    rec = pr.latest_protection(repo, s.id, head)
    assert (rec["state"], rec["branch"], rec["source"]) == ("enforced", "release/1.x", "pr")
    reads = [c[-1] for c in gh.api_calls if "/check-runs" not in c[-1]]
    assert reads and all("release%2F1.x" in r for r in reads)               # never the profile's main


def test_a_base_branch_name_that_is_not_a_branch_name_is_not_read(repo, origin, gh):
    s = opened(repo, gh)
    set_config(repo, pr_ci_enforcement="required")
    out, head = merged_into(repo, s, gh, "main; rm -rf /")
    assert pr.latest_protection(repo, s.id, head) is None
    assert any("the base branch is not read" in e for e in out["errors"])
    assert not [c for c in gh.api_calls if "/check-runs" not in c[-1]]


# ---------- a CI result is bound to its head ----------

def test_a_ci_pass_on_one_head_is_never_used_after_a_force_push(repo, origin, gh, git):
    s = opened(repo, gh)
    first = floor.last_result(repo, s.id)[1]
    gh.api = {"/check-runs": answer("check_runs_passing", first)}
    gh.answers = [view("OPEN", head=first, checks=())]
    pr.sync(repo, s.id)
    assert pr.latest_ci_record(repo, s.id)["state"] == "passing"
    git(repo, "commit", "-q", "--amend", "-m", "rewritten and force-pushed")
    second = git(repo, "rev-parse", "HEAD")
    assert second != first
    assert pr.ci_problem(repo, s.id, first) is None
    assert pr.ci_problem(repo, s.id, second).startswith(f"{s.id}: no CI result is on record for the merged head")
    gh.answers = [view("MERGED", head=second, checks=())]                 # the host still lists the old runs
    out = pr.sync(repo, s.id)
    assert out["action"] == "none" and artifacts.find(repo, s.id).status == "Verified"
    rec = pr.latest_ci_record(repo, s.id)
    assert (rec["commit"], rec["state"]) == (second, "stale")
    assert "is stale" in pr.ci_problem(repo, s.id, second)


# ---------- the owner's live capture (docs/audit-100-readiness/deployment-ci.md, section 4) ----------

LIVE = Path(__file__).parent / "fixtures" / "gh_ci_live"


def captured(name):
    """(rc, stdout, stderr) of one `gh` call the owner captured as <name>.rc / .out / .err."""
    return (int((LIVE / f"{name}.rc").read_text().strip()), (LIVE / f"{name}.out").read_text(),
            (LIVE / f"{name}.err").read_text())


@pytest.mark.skipif(not (LIVE / "pr-view.rc").is_file(), reason="no live capture; see deployment-ci.md section 4")
def test_a_live_capture_of_a_passing_protected_pull_request():
    data = json.loads(captured("pr-view")[1])
    head, base = data["headRefOid"], data["baseRefName"]
    pages = json.loads(captured("check-runs")[1])                         # `gh api --paginate --slurp`: a list of pages

    def fake(*args):
        path = args[-1]
        if "/check-runs" in path:
            return 0, json.dumps(pages[int(path.rpartition("&page=")[2]) - 1 if "&page=" in path else 0]), ""
        return captured("rules" if "/rules/branches/" in path else "protection")
    state, reason, checks = ci.classify(data, ci.check_runs(fake, "github.com", "o", "r", head), head, APPS, NO_STATUSES)
    assert state == "passing", (reason, checks)
    assert all("app" not in c for c in data.get("statusCheckRollup") or [])  # the assumption: gh names no app there
    trusted = [c for c in checks if c["trust"] == "trusted"]
    apps = {c["name"]: {x["app_id"] for x in trusted if x["name"] == c["name"]} for c in trusted}
    found = ci.protection(fake, "github.com", "o", "r", base, set(apps), apps)
    assert found["state"] == "enforced", found


@pytest.mark.skipif(not (LIVE / "rules-private.rc").is_file(), reason="no live capture of the private repository")
def test_a_live_capture_of_a_free_private_repository_is_plan_limited():
    def fake(*args):
        return captured("rules-private" if "/rules/branches/" in args[-1] else "protection-private")
    found = ci.protection(fake, "github.com", "o", "r", "main", {"test"}, {"test": {"15368"}})
    assert (found["state"], found["reason"]) == ("plan-limited", "http-403-upgrade"), found
