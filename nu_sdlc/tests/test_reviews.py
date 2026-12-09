"""Code reviews are requested, performed, validated by the CLI, accepted or rejected, and go stale
(brief C4 Part 1, the developer and QA fix loop, and Part 4: the seat check with several Stage 10
agents). Every record another route could write is tried here too."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, cli, decisions, floor, gate, gitio, index, loop, memory,  # noqa: E402
                     reviews, status, verify)
from conftest import older_repository  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as guard  # noqa: E402

CLEAN = "No findings.\n\nChecked: app.py\n"


def set_config(repo, **changes):
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:     # state stays out of git, as in a real repo
        fh.write("nu-sdlc/\n")
    return repo


def commit(root, git, message="change"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def move(root, sid, *targets):
    for t in targets:
        assert status.transition(root, sid, t) == [], t
    index.write(root)


def started(rp, git, *, agents=("nu-backend-engineer",), radius="app.py, b.py, README.md, docs/", ep=None):
    """A story In Progress on its branch with one commit of its own and Stage 10 work on record."""
    ep = ep or artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": radius},
                               acs=[("G W T", "shell true")])
    index.write(rp)
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "app.py").write_text("VALUE = 2\n")
    commit(rp, git, "work")
    for a in agents:
        memory.log_event(rp, "10-implementation", a, s.id, "ok")
    return artifacts.find(rp, s.id)


def table(*rows, checked="app.py"):
    head = "| Finding | Severity | Disposition |\n|---|---|---|\n"
    return head + "".join(f"| {f} | {s} | {d} |\n" for f, s, d in rows) + f"\nChecked: {checked}\n"


def request(rp, sid, kind="code", by="nu-qa-reviewer"):
    return cli.main(["--root", str(rp), "review", "request", sid, "--kind", kind, "--by", by])


def new_review(rp, sid, body=CLEAN, reviewer="nu-code-reviewer", *extra):
    return cli.main(["--root", str(rp), "new", "review", "R", "--story", sid, "--reviewer", reviewer,
                     "--body", body, *extra])


def reviewed(rp, sid, body=CLEAN, reviewer="nu-code-reviewer", *extra):
    assert request(rp, sid) == 0
    assert new_review(rp, sid, body, reviewer, *extra) == 0
    return status.reviews_for(rp, sid)[-1]


def to_verified(rp, git, s, body=CLEAN):
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    r = reviewed(rp, s.id, body)
    move(rp, s.id, "Verified")
    return r


def merge(rp, git, s):
    git(rp, "switch", "-q", "main")
    git(rp, "merge", "-q", "--no-ff", "-m", f"merge {s.id}", f"feature/{s.id}-s")


def requests(rp, sid):
    return [e for e in memory.read_events(rp, artifact_id=sid) if e["note"].startswith("review requested")]


# ---------- 1. requested ----------

def test_a_request_logs_the_kind_the_tip_and_a_hash_of_the_measured_paths_under_the_reserved_name(rp, git):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    [e] = requests(rp, s.id)
    tip = gitio.branch_tip(rp, f"feature/{s.id}-s")
    assert e["agent"] == "nu-sdlc" and e["stage"] == "11-verification"
    assert f"kind=code" in e["note"] and f"commit={tip}" in e["note"] and "by=nu-qa-reviewer" in e["note"]
    assert f"paths={reviews.paths_sha1(rp, {'app.py'})}" in e["note"]


def test_a_request_is_refused_when_the_tip_is_unknown_or_the_paths_cannot_be_measured(rp, git):
    s = started(rp, git)
    git(rp, "switch", "-q", "main")
    git(rp, "branch", "-q", "-D", f"feature/{s.id}-s")
    with pytest.raises(SystemExit, match="cannot be measured|tip"):
        request(rp, s.id)
    assert requests(rp, s.id) == []


def test_a_request_is_refused_for_a_closed_story_and_a_reserved_or_odd_name(rp, git):
    s = started(rp, git)
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        request(rp, s.id, by="nu-sdlc")
    with pytest.raises(SystemExit, match="one word"):
        request(rp, s.id, by="two words")
    with pytest.raises(SystemExit, match="story"):
        request(rp, s.fields["Epic"])                          # a code review is of a story


def test_a_request_or_a_review_on_a_dirty_checkout_is_refused(rp, git):
    s = started(rp, git)
    (rp / "app.py").write_text("VALUE = 3\n")
    with pytest.raises(SystemExit, match="uncommitted"):
        request(rp, s.id)
    git(rp, "checkout", "--", "app.py")
    assert request(rp, s.id) == 0
    (rp / "app.py").write_text("VALUE = 3\n")
    with pytest.raises(SystemExit, match="uncommitted"):
        new_review(rp, s.id)


# ---------- 2. performed ----------

def test_a_review_is_refused_without_an_open_request_of_that_kind(rp, git):
    s = started(rp, git)
    with pytest.raises(SystemExit, match="review request"):
        new_review(rp, s.id)
    assert status.reviews_for(rp, s.id) == []


def test_a_request_logged_by_another_route_opens_nothing(rp, git):
    s = started(rp, git)
    tip = gitio.branch_tip(rp, f"feature/{s.id}-s")
    note = f"review requested kind=code id=0123456789abcdef by=x commit={tip} paths={reviews.paths_sha1(rp, {'app.py'})}"
    assert cli.main(["--root", str(rp), "log", "11-verification", "nu-qa-reviewer", s.id, "info", "--note", note]) == 0
    with pytest.raises(SystemExit):
        cli.main(["--root", str(rp), "log", "11-verification", "nu-sdlc", s.id, "info", "--note", note])
    with pytest.raises(SystemExit, match="review request"):
        new_review(rp, s.id)


def test_a_review_is_refused_when_the_story_moved_after_the_request(rp, git):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    (rp / "b.py").write_text("B = 1\n")
    commit(rp, git, "more work")
    with pytest.raises(SystemExit, match="request again"):
        new_review(rp, s.id)


def test_one_request_records_one_review(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id)
    with pytest.raises(SystemExit, match="review request"):
        new_review(rp, s.id)


def test_the_cli_stamps_kind_commit_paths_request_and_the_findings_hash(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    tip = gitio.branch_tip(rp, f"feature/{s.id}-s")
    req = requests(rp, s.id)[-1]["note"]
    assert r.fields["Kind"] == "code" and r.fields["Commit"] == tip
    assert r.fields["Paths-SHA1"] == reviews.paths_sha1(rp, {"app.py"})
    assert f"id={r.fields['Request']}" in req
    assert r.fields["Findings-SHA256"] == reviews.findings_sha256(CLEAN)
    assert r.fields["Author"] == "Engineering" and r.fields["Verdict"] == "pass"
    assert reviews.state(rp, r)["problems"] == []


@pytest.mark.parametrize("key", ["Kind", "Commit", "Paths-SHA1", "Request", "Findings-SHA256", "Scope-Paths", "Story"])
def test_new_review_field_refuses_every_review_field(rp, git, key):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="not allowed"):
        new_review(rp, s.id, CLEAN, "nu-code-reviewer", "--field", f"{key}=x")


@pytest.mark.parametrize("field", ["Kind", "Commit", "Paths-SHA1", "Request", "Findings-SHA256", "Scope-Paths"])
def test_the_guard_refuses_a_hand_written_review_field(rp, field):
    path = str(rp / "nu-sdlc" / "reviews" / "RV-01ABCDEFGHJK-r.md")
    rc, why = guard.decide({"tool_name": "Edit", "tool_input": {
        "file_path": path, "old_string": "> **Verdict:** fail", "new_string": f"> **{field}:** x"}})
    assert rc == 2 and field in why
    rc, _ = guard.decide({"tool_name": "Bash", "tool_input": {
        "command": f"printf '> **{field}:** x\\n' >> {path}"}})
    assert rc == 2


# ---------- 3. validated ----------

BAD_BODIES = [
    ("", "Findings"),
    ("...", "Findings"),
    ("| Finding | Severity | Disposition |\n|---|---|---|\n\nChecked: app.py\n", "no row"),
    (table(("a", "high", "open")) + "No findings.\n", "together"),
    ("No findings.\n", "Checked"),
    ("No findings.\n\nChecked: *\n", "measured path"),
    ("No findings.\n\nChecked: ./\n", "measured path"),
    ("No findings.\n\nChecked: src/\n", "measured path"),
    ("No findings.\n\nChecked: other.py\n", "measured path"),
    (table(("a | b", "high", "open")), "cells"),
    ("| Finding | Severity | Disposition |\n|---|---|---|\n| a\n| high | open |\n\nChecked: app.py\n", "cells"),
    (table(("a", "high", "fixed")), "Disposition"),
    (table(("a", "high", "fixed abc; rm -rf /")), "Disposition"),
    (table(("a", "urgent", "open")), "Severity"),
    (table(("a", "high", "mitigated test_a")), "Disposition"),           # a code review: open, fixed or accepted
    (table(("a", "high", "open"), ("A", "low", "open")), "twice"),
    ("No findings.\n\n## Verdict\n\nChecked: app.py\n", "heading"),
]


@pytest.mark.parametrize("body, why", BAD_BODIES)
def test_a_findings_section_that_says_nothing_or_too_much_is_refused(rp, git, body, why):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match=why):
        new_review(rp, s.id, body)
    assert status.reviews_for(rp, s.id) == []


def test_a_review_made_from_a_side_branch_is_stamped_with_the_storys_tip(rp, git):
    s = started(rp, git)
    tip = gitio.branch_tip(rp, f"feature/{s.id}-s")
    git(rp, "switch", "-q", "-c", "side", "main")
    (rp / "c.py").write_text("C = 1\n")
    commit(rp, git, "side work")
    r = reviewed(rp, s.id)
    assert r.fields["Commit"] == tip


def test_validation_is_computed_on_every_call_and_catches_a_hand_edit(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    git(rp, "switch", "-q", "-c", "side", "main")
    (rp / "c.py").write_text("C = 1\n")
    side = commit(rp, git, "side work")
    text = r.path.read_text()
    r.path.write_text(text.replace(r.fields["Commit"], side))          # the guard stops this edit; a script may not
    assert any("not behind" in p for p in reviews.state(rp, artifacts.parse(r.path))["problems"])
    r.path.write_text(text.replace("Checked: app.py", "Checked: app.py, b.py"))
    assert any("findings changed" in p for p in reviews.state(rp, artifacts.parse(r.path))["problems"])
    r.path.write_text(text.replace(r.fields["Request"], "0123456789abcdef"))
    assert any("request" in p for p in reviews.state(rp, artifacts.parse(r.path))["problems"])
    r.path.write_text(text)
    assert reviews.state(rp, artifacts.parse(r.path))["problems"] == []


def test_the_move_to_done_needs_a_validated_review_and_an_old_review_needs_one_new(rp, git):
    s = started(rp, git)
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    move(rp, s.id, "Verified")
    artifacts.new_artifact(rp, "review", "old", fields={"Story": s.id, "Author": "Engineering", "Reviewer": "QA",
                                                        "Verdict": "pass"}, body="Fine.")
    merge(rp, git, s)
    errs = status.transition(rp, s.id, "Done")
    assert any("one new review" in e and "review request" in e for e in errs)
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    reviewed(rp, s.id)
    git(rp, "switch", "-q", "main")
    assert status.transition(rp, s.id, "Done") == []


def test_an_old_review_still_holds_for_a_story_that_is_already_done(rp, git):
    older_repository(rp)                                             # with `transition_records`, Done is judged again
    s = started(rp, git)
    to_verified(rp, git, s)
    merge(rp, git, s)
    move(rp, s.id, "Done")
    for r in status.reviews_for(rp, s.id):                       # as a review from before this change reads
        r.path.write_text("\n".join(ln for ln in r.path.read_text().splitlines()
                                    if not ln.startswith(("> **Kind:", "> **Commit:", "> **Request:"))) + "\n")
    index.write(rp)
    assert gate.run(rp) == []


# ---------- 4. stale (F-02) ----------

def test_a_code_commit_after_the_review_makes_it_stale_for_done_and_the_release_gate(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    (rp / "app.py").write_text("VALUE = 3\n")
    commit(rp, git, "a commit after the review")
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    errs = gate.run(rp, release=True, story=s.id)
    assert any("stale" in e and "request and record a new review" in e for e in errs)
    assert gate.run(rp) == []                                    # the plain gate never asks
    merge(rp, git, s)
    assert any("stale" in e for e in status.transition(rp, s.id, "Done"))


def test_a_documentation_commit_after_the_review_leaves_it_current(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    (rp / "README.md").write_text("# notes\n")
    (rp / "docs").mkdir()
    (rp / "docs" / "x.md").write_text("x\n")
    commit(rp, git, "changelog and docs")
    assert floor.run(rp, s.id)["ok"]
    assert gate.run(rp, release=True, story=s.id) == []
    merge(rp, git, s)
    assert status.transition(rp, s.id, "Done") == []


def test_a_changed_path_set_at_the_same_commit_makes_the_review_stale(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    (rp / "b.py").write_text("B = 1\n")                         # untracked in the story's worktree: measured
    errs = reviews.release_problems(rp, artifacts.find(rp, s.id))
    assert any("stale" in e and "paths" in e for e in errs)


# ---------- the developer and QA fix loop ----------

def test_an_open_finding_sets_the_verdict_fail_whatever_the_caller_says(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")), "nu-code-reviewer",
                 "--verdict", "pass")
    assert r.fields["Verdict"] == "fail"
    assert [x.finding for x in reviews.open_findings(rp, artifacts.find(rp, s.id))] == ["Null input crashes parse"]
    r2 = reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")), "nu-code-reviewer")
    assert r2.fields["Verdict"] == "fail"


def test_the_caller_may_only_make_the_verdict_stricter(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id, CLEAN, "nu-code-reviewer", "--verdict", "fail")
    assert r.fields["Verdict"] == "fail"


def test_the_next_review_answers_every_open_finding_with_a_later_commit(rp, git):
    s = started(rp, git)
    first = reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open"),
                                     ("Log line leaks the token", "high", "open")))
    assert first.fields["Verdict"] == "fail"
    (rp / "app.py").write_text("VALUE = 4\n")
    fix = commit(rp, git, "fix both")
    left_out = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {fix}")))
    assert left_out.fields["Verdict"] == "fail"                 # the token finding was left out
    assert [x.finding for x in reviews.open_findings(rp, artifacts.find(rp, s.id))] == ["Log line leaks the token"]
    still = reviewed(rp, s.id, table(("null input  crashes parse", "medium", f"fixed {fix[:7]}"),
                                     ("Log line leaks the token", "high", "open")))
    assert still.fields["Verdict"] == "fail"
    same = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {fix}"),
                                    ("Log line leaks the token", "high", f"fixed {fix}")))
    assert same.fields["Verdict"] == "fail"                     # QA saw it open on that very commit
    (rp / "app.py").write_text("VALUE = 5\n")
    fix2 = commit(rp, git, "fix the token line")
    done = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {fix}"),
                                    ("Log line leaks the token", "high", f"fixed {fix2}")))
    assert done.fields["Verdict"] == "pass" and reviews.open_findings(rp, artifacts.find(rp, s.id)) == []


def test_fixed_needs_a_commit_in_the_branch_that_is_later_than_the_failing_review(rp, git):
    s = started(rp, git)
    before = gitio.branch_tip(rp, f"feature/{s.id}-s")
    reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")))
    git(rp, "switch", "-q", "-c", "side", "main")
    (rp / "c.py").write_text("C = 1\n")
    side = commit(rp, git, "side")
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    (rp / "app.py").write_text("VALUE = 5\n")
    commit(rp, git, "a later commit")
    for sha in ("0" * 40, "deadbee", before, side):           # missing, missing, not later, not in the branch
        r = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {sha}")))
        assert r.fields["Verdict"] == "fail", sha


def test_accepted_needs_a_decision_of_this_story_that_a_human_resolved(rp, git, as_human):
    s = started(rp, git)
    reviewed(rp, s.id, table(("Slow on 10k rows", "low", "open")))
    other = artifacts.new_artifact(rp, "story", "Other", fields={"Epic": s.fields["Epic"], "Tier": "autonomous"},
                                   acs=[("G W T", "shell true")])
    d_open = decisions.defer(rp, s.id, "Slow on 10k rows", ["accept the risk", "fix it"])
    d_other = decisions.defer(rp, other.id, "Slow on 10k rows", ["accept the risk", "fix it"])
    decisions.resolve(rp, d_other["id"], "accept the risk", by="nu")
    for d in (d_open, d_other):
        r = reviewed(rp, s.id, table(("Slow on 10k rows", "low", f"accepted {d['id']}")))
        assert r.fields["Verdict"] == "fail", d["id"]
    decisions.resolve(rp, d_open["id"], "accept the risk", by="nu")
    r = reviewed(rp, s.id, table(("Slow on 10k rows", "low", f"accepted {d_open['id']}")))
    assert r.fields["Verdict"] == "pass"


def test_verified_and_done_are_refused_while_the_latest_code_review_has_an_open_finding(rp, git):
    s = started(rp, git)
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")))
    errs = status.transition(rp, s.id, "Verified")
    assert any("open finding" in e for e in errs)
    s_path = artifacts.find(rp, s.id).path
    s_path.write_text(s_path.read_text().replace("**Status:** In Progress", "**Status:** Verified"))
    index.write(rp)
    assert any("open finding" in e for e in gate.run(rp, story=s.id))     # the gate holds it too


def test_a_failing_review_of_a_verified_story_routes_as_today_and_the_story_can_go_back(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    (rp / "app.py").write_text("VALUE = 6\n")
    commit(rp, git, "a change after Stage 11")
    reviewed(rp, s.id, table(("Off by one", "medium", "open")))
    assert any("open finding" in e for e in gate.run(rp, story=s.id))     # Verified with an open finding
    out = loop.route_failure(rp, "11-verification", s.id, note="review: 1 open finding")
    assert out["action"] == "retry" and out["status"] == "Verified"     # the route is as it was
    assert status.transition(rp, s.id, "In Progress") == []             # back to the developer, by hand
    assert not any("open finding" in e for e in gate.run(rp, story=s.id))  # a commit of the fix is allowed


def test_status_shows_the_count_of_open_findings_per_story(rp, git, capsys):
    s = started(rp, git)
    reviewed(rp, s.id, table(("a", "low", "open"), ("b", "high", "open")))
    capsys.readouterr()
    assert cli.main(["--root", str(rp), "status"]) == 0
    line = next(ln for ln in capsys.readouterr().out.splitlines() if s.id in ln and "ACs" in ln)
    assert "open findings 2" in line


# ---------- Part 4: seats come from Stage 10 work on record ----------

def test_with_no_stage_10_work_on_record_the_author_is_unknown_and_the_review_refused(rp, git):
    s = started(rp, git, agents=())
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="Stage 10 work"):
        new_review(rp, s.id)


def test_two_specialists_of_different_seats_refuse_a_reviewer_of_either_seat(rp, git):
    s = started(rp, git, agents=("nu-backend-engineer", "nu-performance-engineer"))
    assert request(rp, s.id) == 0
    for reviewer in ("nu-code-reviewer", "nu-qa-reviewer", "nu-developer"):
        with pytest.raises(SystemExit, match="did Stage 10 work"):
            new_review(rp, s.id, CLEAN, reviewer)
    assert new_review(rp, s.id, CLEAN, "nu-tech-lead") == 0
    assert status.reviews_for(rp, s.id)[-1].fields["Author"] == "Engineering, QA"


def test_a_typed_author_cannot_make_a_review_independent(rp, git):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="ledger"):
        new_review(rp, s.id, CLEAN, "nu-code-reviewer", "--author", "Product")


def test_the_reviewer_is_an_agent_of_a_seat_not_a_seat_name(rp, git):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    for name in ("QA", "alice"):
        with pytest.raises(SystemExit, match="agent"):
            new_review(rp, s.id, CLEAN, name)


def test_stage_10_work_by_a_name_no_seat_holds_is_unsafe(rp, git):
    s = started(rp, git, agents=("nu-backend-engineer", "someone-else"))
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="unknown is unsafe"):
        new_review(rp, s.id)


def test_the_seat_check_is_repeated_on_every_call(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    memory.log_event(rp, "10-implementation", "nu-code-reviewer", s.id, "ok")   # it worked on the code after all
    assert any("did Stage 10 work" in p for p in reviews.state(rp, r)["problems"])


# ---------- round 2 of the review (brief C4 fixes) ----------

def record_time_of(rp, rid):
    return next(e["ts"] for e in memory.read_events(rp, agent="nu-sdlc") if e["note"].startswith(f"review file {rid} "))


def test_fix_1_a_fix_after_a_rebase_on_the_base_branch_still_closes_the_row(rp, git):
    """The prompts send the developer to rebase; the failing review's commit is then no longer on the
    branch. No commit time decides (brief C4 fixes 2, item 1): a new change of the story's own does."""
    s = started(rp, git)
    reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")))
    git(rp, "switch", "-q", "main")
    (rp / "other.py").write_text("1\n")
    moved = commit(rp, git, "main moves on")
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    git(rp, "rebase", "-q", "main")
    (rp / "app.py").write_text("VALUE = 8\n")
    late = commit(rp, git, "the fix")
    r = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {moved}")))    # not the story's own
    assert r.fields["Verdict"] == "fail"
    r = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {late}")))
    assert r.fields["Verdict"] == "pass"


def test_fix_2_a_carried_finding_keeps_its_severity(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id, table(("SQL built from input in search", "critical", "open")))
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="keeps its severity"):
        new_review(rp, s.id, table(("SQL built from input in search", "low", "open")))
    r = reviewed(rp, s.id, table(("SQL built from input in search", "critical", "open")))   # the same, or higher
    assert r.fields["Verdict"] == "fail"


def test_fix_3_a_review_file_rewritten_after_it_was_recorded_is_invalid(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    bad = reviewed(rp, s.id, table(("SQL built from input", "critical", "open")))
    [e] = [e for e in memory.read_events(rp, agent="nu-sdlc", artifact_id=s.id) if e["note"].startswith(f"review file {bad.id} ")]
    from nu_sdlc.review_facts import normalised_sha256
    assert e["note"].endswith(f"sha256={normalised_sha256(bad.path.read_bytes())}")
    with pytest.raises(SystemExit):                                     # the record is the CLI's alone
        cli.main(["--root", str(rp), "log", "11-verification", "nu-sdlc", s.id, "info", "--note", e["note"]])
    original = bad.path.read_text()
    bad.path.write_text(f"# {bad.id}: x\n")                              # the heading alone: no Story field left
    index.write(rp)
    story = artifacts.find(rp, s.id)
    why = "changed after it was recorded"
    assert any(why in p for p in reviews.done_problems(rp, story, status.reviews_for(rp, s.id)))
    assert any(why in p for p in gate.run(rp, story=s.id))              # the plain gate on a Verified story
    assert any(why in p for p in gate.run(rp, release=True, story=s.id))
    bad.path.unlink()                                                    # gone altogether
    index.write(rp)
    assert any("gone" in p for p in reviews.done_problems(rp, story, status.reviews_for(rp, s.id)))
    bad.path.write_text(original.replace("| critical | open |", "| critical | fixed abcdef1 |"))
    index.write(rp)
    assert any(why in p for p in reviews.done_problems(rp, story, status.reviews_for(rp, s.id)))


def test_fix_3_a_stamped_looking_review_the_cli_never_recorded_is_invalid(rp, git):
    s = started(rp, git)
    good = reviewed(rp, s.id)
    forged = good.path.with_name(good.path.name.replace(good.id, "RV-ZZZZZZZZZZZZ"))
    forged.write_text(good.path.read_text().replace(good.id, "RV-ZZZZZZZZZZZZ"))
    assert any("changed after it was recorded" in p for p in reviews.state(rp, artifacts.parse(forged))["problems"])


def test_fix_4_a_story_whose_branch_is_gone_after_the_merge_is_not_stale(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    merge(rp, git, s)
    git(rp, "branch", "-q", "-D", f"feature/{s.id}-s")
    story = artifacts.find(rp, s.id)
    assert reviews.release_problems(rp, story) == []
    assert reviews.done_problems(rp, story, status.reviews_for(rp, s.id)) == []
    assert status.transition(rp, s.id, "Done", floor_checked=True) == []


def test_fix_6_accepted_needs_an_accept_answer_on_a_decision_about_that_finding(rp, git, as_human):
    s = started(rp, git)
    reviewed(rp, s.id, table(("Slow on 10k rows", "low", "open")))
    about_else = decisions.defer(rp, s.id, "What colour should the button be?", ["accept the risk", "fix it"])
    decisions.resolve(rp, about_else["id"], "accept the risk", by="nu")
    fix_it = decisions.defer(rp, s.id, "Slow on 10k rows: accept it?", ["accept the risk", "fix it"])
    decisions.resolve(rp, fix_it["id"], "fix it", by="nu")
    for d in (about_else, fix_it):
        r = reviewed(rp, s.id, table(("Slow on 10k rows", "low", f"accepted {d['id']}")))
        assert r.fields["Verdict"] == "fail", d["id"]


def test_fix_6_fixed_needs_a_commit_that_changes_code(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id, table(("Null input crashes parse", "medium", "open")))
    git(rp, "commit", "-q", "--allow-empty", "-m", "nothing")
    empty = git(rp, "rev-parse", "HEAD")
    (rp / "README.md").write_text("# notes\n")
    docs = commit(rp, git, "documentation only")
    for sha in (empty, docs):
        r = reviewed(rp, s.id, table(("Null input crashes parse", "medium", f"fixed {sha}")))
        assert r.fields["Verdict"] == "fail", sha


def test_fix_7_one_call_reads_the_ledger_and_parses_each_review_a_bounded_number_of_times(rp, git, monkeypatch):
    """`status` and the plain gate share one context per call: the ledger is read a fixed number of
    times whatever the number of stories, and each review is parsed once."""
    counts = {}

    def counting(module, name):
        real = getattr(module, name)

        def wrapped(*a, **k):
            counts[name] = counts.get(name, 0) + 1
            return real(*a, **k)
        monkeypatch.setattr(module, name, wrapped)

    ep = artifacts.new_artifact(rp, "epic", "E")        # one epic: `status` asks the state once per epic

    def run(n):
        for _ in range(n):
            s = started(rp, git, ep=ep)
            reviewed(rp, s.id, table(("x", "low", "open")))
            git(rp, "switch", "-q", "main")
        index.write(rp)
        counts.clear()
        assert cli.main(["--root", str(rp), "status"]) == 0
        assert gate.run(rp) is not None
        return dict(counts)

    counting(memory, "read_events")
    counting(reviews, "parse")
    two = run(2)
    four = run(2)                                                      # four stories now
    assert four["read_events"] == two["read_events"], (two, four)
    assert four.get("parse", 0) <= 2 * 4                               # once per review in each of the two calls


# ---------- round 3 of the review (brief C4 fixes 2) ----------

def patch_ids_of(rp, sid):
    [e] = [e for e in memory.read_events(rp, agent="nu-sdlc", artifact_id=sid) if e["note"].startswith("review requested")][-1:]
    return e["note"].split(" patches=", 1)[1].split(",")


def test_r3_1_the_request_records_the_patch_ids_of_the_storys_own_commits(rp, git):
    s = started(rp, git)
    work = git(rp, "rev-parse", "HEAD")
    assert request(rp, s.id) == 0
    import subprocess
    out = subprocess.run(["git", "-C", str(rp), "patch-id", "--stable"], input=git(rp, "show", work) + "\n",
                         capture_output=True, text=True).stdout.split()[0]
    assert out[:16] in patch_ids_of(rp, s.id)


def test_r3_1_a_rebased_copy_of_the_original_work_closes_nothing(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id, table(("SQL built from input", "high", "open"), checked="app.py, b.py"))
    git(rp, "switch", "-q", "main")
    (rp / "other.py").write_text("1\n")
    commit(rp, git, "main moves on")
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    git(rp, "rebase", "-q", "main")
    rebased = git(rp, "rev-parse", "HEAD")                       # the original work, rewritten
    r = reviewed(rp, s.id, table(("SQL built from input", "high", f"fixed {rebased}"), checked="app.py, b.py"))
    assert r.fields["Verdict"] == "fail"
    (rp / "app.py").write_text("VALUE = 9\n")
    new = commit(rp, git, "the real fix, after the rebase")
    r = reviewed(rp, s.id, table(("SQL built from input", "high", f"fixed {new}")))
    assert r.fields["Verdict"] == "pass"


def test_r3_1_a_message_only_amend_closes_nothing_and_a_new_commit_does(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id, table(("SQL built from input", "high", "open"), checked="app.py, b.py"))
    git(rp, "commit", "-q", "--amend", "-m", "fix: the SQL")
    amended = git(rp, "rev-parse", "HEAD")
    r = reviewed(rp, s.id, table(("SQL built from input", "high", f"fixed {amended}")))
    assert r.fields["Verdict"] == "fail"
    (rp / "app.py").write_text("VALUE = 9\n")
    new = commit(rp, git, "the fix")
    r = reviewed(rp, s.id, table(("SQL built from input", "high", f"fixed {new}")))
    assert r.fields["Verdict"] == "pass"


def test_r3_1_a_rebased_copy_is_refused_when_the_base_changed_lines_near_it(rp, git):
    lines = "".join(f"line{i} = {i}\n" for i in range(1, 13))
    (rp / "b.py").write_text(lines)
    commit(rp, git, "b.py on main")
    s = started(rp, git)
    (rp / "b.py").write_text(lines.replace("line5 = 5", "line5 = 55"))
    commit(rp, git, "the reviewed work")
    reviewed(rp, s.id, table(("SQL built from input", "high", "open"), checked="app.py, b.py"))
    git(rp, "switch", "-q", "main")
    (rp / "b.py").write_text(lines.replace("line7 = 7", "line7 = 77"))   # inside the default 3 lines of context
    commit(rp, git, "main changes a nearby line")
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    git(rp, "rebase", "-q", "main")
    rebased = git(rp, "rev-parse", "HEAD")
    r = reviewed(rp, s.id, table(("SQL built from input", "high", f"fixed {rebased}"), checked="app.py, b.py"))
    assert r.fields["Verdict"] == "fail"


@pytest.mark.parametrize("change", ["trailing newline", "crlf", "trailing spaces"])
def test_r3_2_a_formatters_change_to_a_recorded_review_is_no_change(rp, git, change):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    raw = r.path.read_bytes()
    r.path.write_bytes({"trailing newline": raw + b"\n\n", "crlf": raw.replace(b"\n", b"\r\n"),
                        "trailing spaces": raw.replace(b"\n", b"  \t\n")}[change])
    story = artifacts.find(rp, s.id)
    assert reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)) == []
    assert reviews.state(rp, artifacts.parse(r.path))["problems"] == []


def test_r3_2_the_guard_refuses_an_agents_edit_of_a_recorded_review_file(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    for tool, inp in (("Edit", {"file_path": str(r.path), "old_string": "No findings.", "new_string": "Nothing."}),
                      ("Write", {"file_path": str(r.path), "content": "anything"}),
                      ("MultiEdit", {"file_path": str(r.path), "edits": [{"old_string": "a", "new_string": "b"}]})):
        rc, why = guard.decide({"tool_name": tool, "tool_input": inp, "cwd": str(rp)})
        assert rc == 2 and "a recorded review is not edited" in why, tool
    legacy = artifacts.new_artifact(rp, "review", "old", fields={"Story": s.id, "Author": "Engineering",
                                                                 "Reviewer": "QA", "Verdict": "pass"}, body="Fine.")
    rc, _ = guard.decide({"tool_name": "Edit", "tool_input": {"file_path": str(legacy.path), "old_string": "Fine.",
                                                               "new_string": "Fine, read twice."}, "cwd": str(rp)})
    assert rc == 0                                              # a review the CLI never recorded: its text stays editable


def test_r3_2_a_human_restamps_a_changed_review_and_withdraws_a_gone_one(rp, git, as_human):
    s = started(rp, git)
    keep = reviewed(rp, s.id)
    keep.path.write_text(keep.path.read_text().replace("No findings.", "No findings, read twice."))
    story = artifacts.find(rp, s.id)
    errs = reviews.verified_problems(rp, story, status.reviews_for(rp, s.id))
    assert any("nu-sdlc review restamp" in e for e in errs)
    assert cli.main(["--root", str(rp), "review", "restamp", keep.id, "--by", "nu"]) == 0
    assert not [e for e in reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)) if "recorded" in e]
    index.write(rp)
    assert not [e for e in gate.run(rp) if "auth" in e.lower() or "recorded" in e]      # the citation holds
    gone = reviewed(rp, s.id)
    gone.path.unlink()
    assert any("gone" in e for e in reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)))
    assert cli.main(["--root", str(rp), "review", "restamp", gone.id, "--by", "nu"]) == 0
    assert not [e for e in reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)) if "gone" in e]
    assert any(e["note"].startswith(f"review withdrawn {gone.id} ") for e in memory.read_events(rp, agent="nu-sdlc"))


def test_r3_2_restamp_is_a_humans(rp, git):
    s = started(rp, git)
    r = reviewed(rp, s.id)
    r.path.write_text(r.path.read_text().replace("No findings.", "No findings, read twice."))
    with pytest.raises(SystemExit, match="terminal"):
        cli.main(["--root", str(rp), "review", "restamp", r.id])
    rc, _ = guard.decide({"tool_name": "Bash", "tool_input": {"command": f"python3 -m nu_sdlc review restamp {r.id}"},
                          "cwd": str(rp)})
    assert rc == 2
    sha = __import__("hashlib").sha256(b"x").hexdigest()
    with pytest.raises(SystemExit):                                  # a look-alike of the human's record
        cli.main(["--root", str(rp), "log", "11-verification", "nu-qa-reviewer", s.id, "info", "--note",
                  f"review restamped {r.id} sha256={sha} by=nu auth=0123456789abcdef"])


def test_r3_3_a_hand_made_review_with_no_record_is_reported_where_the_story_is_verified(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    failing = reviewed(rp, s.id, table(("SQL built from input", "critical", "open")))
    (rp / "b.py").write_text("Y = 1\n")
    sha = commit(rp, git, "unrelated")
    text = failing.path.read_text().replace(failing.id, "RV-ZZZZZZZZZZZZ").replace("| critical | open |",
                                                                                  f"| critical | fixed {sha} |")
    failing.path.with_name("RV-ZZZZZZZZZZZZ-forged.md").write_text(text.replace(failing.fields["Commit"], sha))
    index.write(rp)
    story = artifacts.find(rp, s.id)
    why = "no valid record"
    assert any(why in e for e in reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)))
    assert any(why in e for e in gate.run(rp, story=s.id))


def test_r3_3_a_review_without_the_stamped_fields_after_a_recorded_one_is_reported(rp, git):
    s = started(rp, git)
    reviewed(rp, s.id, table(("SQL built from input", "critical", "open")))
    artifacts.new_artifact(rp, "review", "by hand", fields={"Story": s.id, "Author": "Engineering", "Reviewer": "QA",
                                                            "Verdict": "pass"}, body="No findings.")
    story = artifacts.find(rp, s.id)
    assert any("no valid record" in e for e in reviews.verified_problems(rp, story, status.reviews_for(rp, s.id)))


def test_r3_10_a_findings_table_holds_at_most_200_rows(rp, git):
    s = started(rp, git)
    assert request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="200 rows"):
        new_review(rp, s.id, table(*((f"finding {i}", "low", "open") for i in range(201))))
    assert new_review(rp, s.id, table(*((f"finding {i}", "low", "open") for i in range(200)))) == 0
