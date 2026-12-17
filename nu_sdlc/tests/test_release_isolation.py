"""Part 1: a release re-check reports and never rewrites a story, runs only where the story's code is,
binds evidence to its commit, and is judged per story. The audit's probes B1, B2 and B3 as tests."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, cli, floor, gate, gitio, index, loop, memory, release,  # noqa: E402
                     status, verify)
from conftest import code_review  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as guard  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def set_config(repo, **changes):
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:     # state stays out of git, as in a real repo
        fh.write("nu-sdlc/\n")
    return repo


def epic(root):
    return artifacts.new_artifact(root, "epic", "E")


def new_story(root, ep, title, verify_line, radius):
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": "autonomous",
                                                             "Blast-Radius": radius},
                               acs=[("G W T", verify_line)])
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "ok")
    index.write(root)
    return s


def move(root, sid, *targets):
    for t in targets:
        assert status.transition(root, sid, t) == [], t
    index.write(root)


def commit(root, git, message="change"):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def to_verified(root, git, s, fname, text="x\n"):
    """Stage 10 and 11 on the story's own branch; the checkout stays on that branch."""
    git(root, "switch", "-q", "main")
    move(root, s.id, "Ready")
    branch.start(root, s.id)
    move(root, s.id, "In Progress")
    (root / fname).write_text(text)
    commit(root, git, f"work {s.id}")
    assert floor.run(root, s.id)["ok"]
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s.id, "Verified")
    code_review(root, s.id)
    index.write(root)


def text_of(root, sid):
    return artifacts.find(root, sid).path.read_text()


def reverify_events(root, sid):
    return [e for e in memory.read_events(root, stage="12-release", agent="nu-sdlc", artifact_id=sid)
            if e["note"].startswith("release re-verify")]


# ---------- 3. evidence carries its commit ----------

def test_verify_run_stamps_the_commit_it_ran_on(rp, git):
    s = new_story(rp, epic(rp), "S", "shell true", "a.txt")
    verify.run_story(rp, s)
    head = git(rp, "rev-parse", "HEAD")
    line = artifacts.find(rp, s.id).acs[0].verified
    assert re.fullmatch(rf"yes \(\d{{4}}-\d{{2}}-\d{{2}} @{head[:7]}\)", line)
    assert artifacts.find(rp, s.id).acs[0].passed


def test_outside_git_the_stamp_has_no_commit(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    s = artifacts.new_artifact(tmp_path, "story", "S", fields={"Epic": epic(tmp_path).id}, acs=[("x", "shell true")])
    verify.run_story(tmp_path, s)
    assert re.fullmatch(r"yes \(\d{4}-\d{2}-\d{2}\)", artifacts.find(tmp_path, s.id).acs[0].verified)


# ---------- 1. the re-check reports; B2 and B3 ----------

def test_the_repo_wide_recheck_from_main_never_stamps_stories_that_are_not_merged(rp, git):
    ep = epic(rp)
    a = new_story(rp, ep, "A", "shell test -f a.txt", "a.txt")
    b = new_story(rp, ep, "B", "shell test -f b.txt", "b.txt")
    to_verified(rp, git, a, "a.txt")
    to_verified(rp, git, b, "b.txt")
    git(rp, "switch", "-q", "main")
    before = {s.id: text_of(rp, s.id) for s in (a, b)}
    errs = gate.run(rp, release=True)
    for s in (a, b):
        assert any(e.startswith(f"cannot re-verify {s.id} here: the checkout is on ") and
                   e.endswith(f"the story's code is on feature/{s.id}-{s.title.lower()}") for e in errs)
        assert text_of(rp, s.id) == before[s.id]                 # B2: nothing stamped
        assert reverify_events(rp, s.id) == []                   # no criterion failure logged
    assert gate.run(rp) == []


def test_a_done_story_that_later_fails_the_recheck_is_reported_not_rewritten(rp, git):
    ep = epic(rp)
    d = new_story(rp, ep, "D", "shell grep -q 1 app.py", "d.txt")
    to_verified(rp, git, d, "d.txt")
    git(rp, "switch", "-q", "main")
    git(rp, "merge", "-q", "--no-ff", "-m", "merge D", f"feature/{d.id}-d")
    move(rp, d.id, "Done")
    (rp / "app.py").write_text("VALUE = 2\n")
    tip = commit(rp, git, "a later story changes app.py")
    before = text_of(rp, d.id)
    errs = gate.run(rp, release=True)
    assert f"{d.id}: release re-verify failed on AC 1" in errs
    assert text_of(rp, d.id) == before                           # B3: the Done story keeps its lines
    assert gate.run(rp) == []                                    # and the plain gate does not fail for it
    ev = reverify_events(rp, d.id)[-1]
    assert ev["outcome"] == "fail" and ev["note"] == f"release re-verify failed AC 1 commit={tip} floor=ok same=no"


def test_a_passing_recheck_logs_one_info_event_with_the_commit(rp, git):
    s = new_story(rp, epic(rp), "S", "shell test -f s.txt", "s.txt")
    to_verified(rp, git, s, "s.txt")
    tip = git(rp, "rev-parse", "HEAD")
    assert gate.run(rp, release=True, story=s.id) == []
    ev = reverify_events(rp, s.id)
    same = "yes" if floor.last_result(rp, s.id)[1] == tip else "no"
    assert [(e["outcome"], e["note"]) for e in ev] == [("info", f"release re-verify ok commit={tip} floor=ok same={same}")]


def test_a_reverify_carries_the_floor_verdict_and_whether_it_ran_on_the_same_commit(rp, git):
    """IG3: Verified evidence that did not hold (floor ok, re-verify failed on that same commit) is one event."""
    s = new_story(rp, epic(rp), "S", "shell test -f s.txt", "s.txt")
    report = {"all_pass": False, "results": [{"ac": 1, "pass": False}]}
    release.log_reverify(rp, s.id, report)                       # no floor on record yet
    assert reverify_events(rp, s.id)[-1]["note"].endswith(" floor=none same=no")
    to_verified(rp, git, s, "s.txt")
    floor.run(rp, s.id)
    tip = git(rp, "rev-parse", "HEAD")
    assert floor.last_result(rp, s.id) == ("ok", tip)
    release.log_reverify(rp, s.id, report)
    ev = reverify_events(rp, s.id)[-1]
    assert ev["note"] == f"release re-verify failed AC 1 commit={tip} floor=ok same=yes"
    assert release.last_reverify(rp, s.id) == (False, tip)       # the reader takes the new form
    memory.log_event(rp, "12-release", "nu-sdlc", s.id, "info", note=f"release re-verify ok commit={tip}")
    assert release.last_reverify(rp, s.id) == (True, tip)        # and still the form written before IG3


# ---------- 2. the re-check runs only where the story's code is ----------

def test_the_per_story_recheck_from_the_main_checkout_runs_nothing(rp, git, tmp_path_factory):
    marker = tmp_path_factory.mktemp("m") / "ran"
    s = new_story(rp, epic(rp), "S", f"shell touch {marker}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    marker.unlink()
    git(rp, "switch", "-q", "main")
    before = text_of(rp, s.id)
    errs = gate.run(rp, release=True, story=s.id)
    main = git(rp, "rev-parse", "HEAD")
    assert f"cannot re-verify {s.id} here: the checkout is on {main[:7]}, the story's code is on feature/{s.id}-s" in errs
    assert not marker.exists() and text_of(rp, s.id) == before and reverify_events(rp, s.id) == []


# ---------- 3. Done and the per-story gate need evidence on the current tip ----------

def test_evidence_goes_stale_after_a_code_commit_and_not_after_a_docs_commit(rp, git):
    s = new_story(rp, epic(rp), "S", "shell test -f s.txt", "s.txt")
    to_verified(rp, git, s, "s.txt")
    story = artifacts.find(rp, s.id)
    assert release.evidence_problem(rp, story) is None
    (rp / "README.md").write_text("docs\n")
    (rp / "docs").mkdir()
    (rp / "docs" / "page.txt").write_text("a page\n")
    commit(rp, git, "docs")
    assert release.evidence_problem(rp, story) is None           # release paths only: still current
    (rp / "s.txt").write_text("changed\n")
    tip = commit(rp, git, "code")
    problem = release.evidence_problem(rp, story)
    assert problem and tip[:7] in problem and f"nu-sdlc verify run {s.id}" in problem


def test_a_legacy_stamp_without_a_commit_is_not_evidence_for_a_new_done(rp, git):
    s = new_story(rp, epic(rp), "S", "shell true", "s.txt")
    to_verified(rp, git, s, "s.txt")
    story = artifacts.find(rp, s.id)
    artifacts.set_verified(story, 1, "yes (2026-01-01)")
    assert "verify run" in release.evidence_problem(rp, story)


def test_a_failed_recheck_on_the_tip_outweighs_older_passing_stamps(rp, git, tmp_path_factory):
    flag = tmp_path_factory.mktemp("env") / "broken"
    s = new_story(rp, epic(rp), "S", f"shell test ! -f {flag}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    flag.write_text("x")
    assert gate.run(rp, release=True, story=s.id)
    flag.unlink()
    assert "release re-verify failed" in release.evidence_problem(rp, artifacts.find(rp, s.id))


# ---------- 4. the per-story gate and the commit check judge one story ----------

def _broken(root, sid):
    """A violation of one story: a Verified story whose criterion reads `no`."""
    artifacts.set_verified(artifacts.find(root, sid), 1, "no (2026-12-04)")
    index.write(root)


def test_the_per_story_release_gate_does_not_fail_for_another_storys_violation(rp, git, capsys):
    ep = epic(rp)
    one = new_story(rp, ep, "One", "shell test -f one.txt", "one.txt")
    two = new_story(rp, ep, "Two", "shell test -f two.txt", "two.txt")
    to_verified(rp, git, one, "one.txt")
    to_verified(rp, git, two, "two.txt")
    _broken(rp, one.id)
    failing, others = gate.check(rp, release=True, story=two.id)
    assert failing == [] and any(e.startswith(f"{one.id}: AC1 not verified") for e in others)
    assert cli.main(["--root", str(rp), "gate", "--release", "--story", two.id]) == 0
    out = capsys.readouterr().out
    assert "other stories (they do not fail this one):" in out and one.id in out
    git(rp, "switch", "-q", f"feature/{one.id}-one")
    assert any(one.id in e for e in gate.run(rp, release=True, story=one.id))
    assert any(one.id in e for e in gate.run(rp))                # the plain gate stays repo-wide


def test_a_repo_wide_check_fails_every_story(rp, git):
    s = new_story(rp, epic(rp), "S", "shell true", "s.txt")
    to_verified(rp, git, s, "s.txt")
    (rp / "nu-sdlc" / "INDEX.md").write_text("stale\n")
    assert any("INDEX.md" in e for e in gate.run(rp, release=True, story=s.id))


def _decide_commit(root):
    return guard.decide({"tool_name": "Bash", "tool_input": {"command": "git commit -q -m work"}, "cwd": str(root)})


def test_the_commit_check_on_a_storys_branch_judges_that_story(rp, git):
    ep = epic(rp)
    one = new_story(rp, ep, "One", "shell test -f one.txt", "one.txt")
    two = new_story(rp, ep, "Two", "shell test -f two.txt", "two.txt")
    to_verified(rp, git, one, "one.txt")
    to_verified(rp, git, two, "two.txt")
    _broken(rp, one.id)
    git(rp, "switch", "-q", f"feature/{two.id}-two")
    assert _decide_commit(rp) == (0, "")                         # another story's violation: allowed
    git(rp, "switch", "-q", f"feature/{one.id}-one")
    rc, why = _decide_commit(rp)
    assert rc == 2 and one.id in why
    git(rp, "switch", "-q", "main")
    assert _decide_commit(rp)[0] == 2                            # a branch no story owns: the full gate


# ---------- 5 and 6. one route; a failure blocks the story and its dependents only (probe B1) ----------

def test_probe_b1_one_failed_recheck_stops_only_that_story_and_its_dependents(rp, git, tmp_path_factory, capsys):
    flag = tmp_path_factory.mktemp("env") / "broken"            # outside the repo: an environment fault
    ep = epic(rp)
    s1 = new_story(rp, ep, "One", f"shell test -f one.txt && test ! -f {flag}", "one.txt")
    s2 = new_story(rp, ep, "Two", "shell test -f two.txt", "two.txt")
    s3 = new_story(rp, ep, "Three", "shell true", "three.txt")
    artifacts.set_depends_on(rp, s3.id, [s1.id])
    to_verified(rp, git, s1, "one.txt")
    to_verified(rp, git, s2, "two.txt")
    git(rp, "switch", "-q", "main")
    move(rp, s3.id, "Ready")

    git(rp, "switch", "-q", f"feature/{s1.id}-one")
    before = text_of(rp, s1.id)
    flag.write_text("x")
    assert f"{s1.id}: release re-verify failed on AC 1" in gate.run(rp, release=True, story=s1.id)
    flag.unlink()
    assert text_of(rp, s1.id) == before and artifacts.find(rp, s1.id).status == "Verified"
    assert gate.run(rp) == []                                    # the plain gate passes between failure and route

    git(rp, "switch", "-q", f"feature/{s2.id}-two")
    assert _decide_commit(rp)[0] == 0                            # S2's commits go on
    assert gate.run(rp, release=True, story=s2.id) == []         # S2's own release gate passes
    p = loop.plan(rp)
    assert s2.id in p["ready"] and s3.id not in p["ready"]
    assert [w["kind"] for w in next(r for r in p["stories"] if r["id"] == s3.id)["waits_for"]] == ["dependency"]

    assert cli.main(["--root", str(rp), "route", "12-release", s1.id, "--note", "release re-verify failed"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["action"], out["agent"], out["then"]) == ("reassess", "nu-code-reviewer", "nu-developer")
    assert out["stage"] == "11-verification" and out["routed_from"] == "12-release"
    s1_now = artifacts.find(rp, s1.id)
    assert s1_now.status == "In Progress" and s1_now.acs[0].verified.endswith("sent back, run verify again")
    assert gate.run(rp) == []
    rc, work = loop.next_story(rp)
    assert rc == loop.EXIT_WORK and work["story"] == s1.id and work["resume_at"] == "10-implementation"
    p = loop.plan(rp)
    assert s3.id not in p["ready"] and s2.id in p["ready"]


def test_route_after_a_floor_failure_keeps_the_stage_12_routing(rp, git):
    s = new_story(rp, epic(rp), "S", "shell test -f s.txt", "s.txt")
    to_verified(rp, git, s, "s.txt")
    assert gate.run(rp, release=True, story=s.id) == []          # the re-check passed on this tip
    out = loop.route_failure(rp, "12-release", s.id, note="floor: test failed")
    assert (out["action"], out["agent"], out["stage"]) == ("retry", "nu-release-agent", "12-release")
    assert artifacts.find(rp, s.id).status == "Verified"


def test_the_gates_own_fail_events_are_not_route_attempts(rp, git, tmp_path_factory):
    flag = tmp_path_factory.mktemp("env") / "broken"
    s = new_story(rp, epic(rp), "S", f"shell test ! -f {flag}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    flag.write_text("x")
    for _ in range(3):
        assert gate.run(rp, release=True, story=s.id)            # three failed re-checks, none routed
    flag.unlink()
    (rp / "s.txt").write_text("y\n")
    commit(rp, git, "new tip: the failures above are for an older commit")
    out = loop.route_failure(rp, "12-release", s.id, note="floor: stale")
    assert out["action"] == "retry" and out["attempt"] == 1


def test_a_recheck_route_that_runs_out_blocks_the_story_and_defers_a_decision(rp, git, tmp_path_factory):
    flag = tmp_path_factory.mktemp("env") / "broken"
    s = new_story(rp, epic(rp), "S", f"shell test ! -f {flag}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    actions = []
    for _ in range(4):                                           # the Stage 11 budget is 3 (the owner's limit)
        flag.write_text("x")
        assert gate.run(rp, release=True, story=s.id)
        flag.unlink()
        out = loop.route_failure(rp, "12-release", s.id, note="release re-verify failed")
        actions.append(out["action"])
        if out["action"] != "exhausted":
            assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
            move(rp, s.id, "Verified")
    assert actions == ["reassess", "reassess", "reassess", "exhausted"]
    assert artifacts.find(rp, s.id).status == "Blocked" and out["decision"]


# ---------- 7. the integrator's read-only check ----------

def test_the_check_form_reads_the_recorded_result_and_runs_nothing(rp, git, tmp_path_factory, capsys):
    marker = tmp_path_factory.mktemp("m") / "ran"
    s = new_story(rp, epic(rp), "S", f"shell touch {marker}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    git(rp, "switch", "-q", "main")
    assert any("release gate has not passed" in e for e in gate.run(rp, release=True, story=s.id, check_only=True))
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    assert gate.run(rp, release=True, story=s.id) == []
    git(rp, "switch", "-q", "main")
    marker.unlink()
    state = rp / "nu-sdlc"
    files = [artifacts.find(rp, s.id).path, state / "INDEX.md", state / ".ledger" / "verify-report.json",
             state / ".ledger" / "events.jsonl"]
    before = [p.read_bytes() for p in files]
    assert cli.main(["--root", str(rp), "gate", "--release", "--story", s.id, "--check"]) == 0
    assert not marker.exists() and [p.read_bytes() for p in files] == before   # item 13: byte for byte
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    (rp / "s.txt").write_text("changed\n")
    commit(rp, git, "code after the gate")
    git(rp, "switch", "-q", "main")
    assert cli.main(["--root", str(rp), "gate", "--release", "--story", s.id, "--check"]) == 1
    capsys.readouterr()


def test_check_needs_the_story_and_the_release_flag(rp):
    with pytest.raises(SystemExit, match="--check"):
        cli.main(["--root", str(rp), "gate", "--check"])


# ---------- review fixes: items 3, 5, 10 and 12 ----------

def test_the_release_gate_refuses_a_dirty_tree_and_runs_nothing(rp, git, tmp_path_factory):
    """Item 3 (probe p3): an untracked file would decide a criterion the commit does not hold."""
    marker = tmp_path_factory.mktemp("m") / "ran"
    s = new_story(rp, epic(rp), "S", f"shell touch {marker}", "s.txt")
    to_verified(rp, git, s, "s.txt")
    marker.unlink()
    (rp / "ok.flag").write_text("x\n")                          # untracked, never committed
    events = len(memory.read_events(rp))
    for errs in (gate.run(rp, release=True), gate.run(rp, release=True, story=s.id)):
        assert "the release gate checks a commit; commit or remove these first: ok.flag" in errs
    assert not marker.exists() and len(memory.read_events(rp)) == events
    assert cli.main(["--root", str(rp), "gate", "--release"]) == 1


def test_evidence_on_a_side_commit_that_holds_the_tip_is_not_evidence_for_the_tip(rp, git):
    """Item 5 (probe p7): the criterion passed only with an extra code commit on a side branch."""
    s = new_story(rp, epic(rp), "S", "shell test -f fix.flag", "a/, fix.flag")
    git(rp, "switch", "-q", "main")
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "a").mkdir()
    (rp / "a" / "x.py").write_text("x = 1\n")
    tip = commit(rp, git, "story work (the criterion fails here)")
    git(rp, "switch", "-q", "-c", "scratch")
    (rp / "fix.flag").write_text("x\n")
    commit(rp, git, "an extra commit")
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    problem = release.evidence_problem(rp, artifacts.find(rp, s.id))
    assert problem and tip[:7] in problem
    side = git(rp, "rev-parse", "scratch")
    assert not release.current(rp, side, tip) and not release.current(rp, tip, side)


def test_evidence_on_a_commit_that_adds_only_docs_to_the_tip_still_counts(rp, git):
    s = new_story(rp, epic(rp), "S", "shell true", "s.txt")
    to_verified(rp, git, s, "s.txt")
    tip = git(rp, "rev-parse", "HEAD")
    (rp / "NOTES.md").write_text("notes\n")
    later = commit(rp, git, "docs")
    assert release.current(rp, later, tip) and release.current(rp, tip, later)


@pytest.mark.parametrize("form", [{}, {"release": True}, {"release": True, "check_only": True}])
def test_an_unknown_story_fails_every_form_of_the_gate(rp, form):
    """Item 10 (probe p10)."""
    assert "US-DOESNOTEXIST: no such story" in gate.run(rp, story="US-DOESNOTEXIST", **form)


def test_an_unknown_story_fails_the_gate_command(rp, capsys):
    assert cli.main(["--root", str(rp), "gate", "--story", "US-DOESNOTEXIST"]) == 1


def test_the_commit_check_judges_the_whole_repo_on_a_branch_whose_owner_is_not_running(rp, git):
    """Item 12: only an In Progress or Verified owner is judged alone."""
    ep = epic(rp)
    one = new_story(rp, ep, "One", "shell test -f one.txt", "one.txt")
    two = new_story(rp, ep, "Two", "shell true", "two.txt")
    to_verified(rp, git, one, "one.txt")
    _broken(rp, one.id)
    git(rp, "switch", "-q", "main")
    move(rp, two.id, "Ready")
    branch.start(rp, two.id)                                     # its branch, its story still Ready
    rc, why = _decide_commit(rp)
    assert rc == 2 and one.id in why
    move(rp, two.id, "In Progress")
    assert _decide_commit(rp) == (0, "")


# ---------- prompts ----------

_STAGES = "skills/enterprise-skills/nu-sdlc-workflow/stages"


def _flat(rel):
    return " ".join((REPO / rel).read_text().split())


@pytest.mark.parametrize("path,needles", [
    ("agents/nu-integrator.md", ["nu_sdlc gate --release --story <ticket-id> --check",
                                 "never runs the release gate itself", "Never resolve a conflict yourself"]),
    (f"{_STAGES}/12-release.md", ["does not run the release gate from the main checkout",
                                  "nu-sdlc gate --release --story <US-id> --check",
                                  "`nu-sdlc route 12-release <US-id>` once"]),
    (f"{_STAGES}/run-parallel.md", ["nu-sdlc gate --release --story <US-id> --check"]),
])
def test_the_release_prompts_name_the_read_only_check(path, needles):
    text = _flat(path)
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


def test_the_integrator_no_longer_runs_the_gate_from_the_main_checkout():
    text = _flat("agents/nu-integrator.md")
    assert "Run `python3 -m nu_sdlc gate --release --story <ticket-id>`." not in text


# ---------- round 2: items 3, 5 and 6 ----------

def _hand_set(root, sid, value):
    """A status written into the file by hand (the guard would refuse it; the gate must catch it)."""
    p = artifacts.find(root, sid).path
    field = "Sta" + "tus"
    p.write_text(re.sub(rf"(\*\*{field}:\*\*) [\w ]+", rf"\1 {value}", p.read_text(), count=1))
    index.write(root)


def test_a_false_done_on_another_story_fails_the_commit_check_and_the_story_gate(rp, git):
    """Item 3 (attack e1): another story's unfinished state does not block a commit; a false final one does."""
    ep = epic(rp)
    a = new_story(rp, ep, "A", "shell true", "a.txt")
    b = new_story(rp, ep, "B", "shell true", "b.txt")
    git(rp, "switch", "-q", "main")
    move(rp, a.id, "Ready")
    branch.start(rp, a.id)
    move(rp, a.id, "In Progress")
    _hand_set(rp, b.id, "Done")                                  # no review, no evidence, no branch
    assert any(b.id in e for e in gate.run(rp, story=a.id))
    assert _decide_commit(rp)[0] == 2
    _hand_set(rp, b.id, "Verified")                              # unfinished: B's own problem
    assert gate.run(rp, story=a.id) == [] and _decide_commit(rp) == (0, "")
    assert any(b.id in e for e in gate.run(rp, story=b.id))
    assert status.transition(rp, b.id, "Done")


def _decide_merge(root, command):
    return guard.decide({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(root)})


def test_an_agents_merge_into_the_base_branch_needs_a_story_whose_release_check_is_clean(rp, git):
    """Item 5: the integrator's merge passes after a clean gate; anything else onto the base branch does not."""
    ep = epic(rp)
    s = new_story(rp, ep, "S", "shell true", "s.txt")
    to_verified(rp, git, s, "s.txt")
    br = f"feature/{s.id}-s"
    git(rp, "switch", "-q", "main")
    rc, why = _decide_merge(rp, f"git merge --no-ff -m 'merge {s.id}' {br}")
    assert rc == 2 and f"gate --release --story {s.id} --check" in why          # its gate has not passed yet
    git(rp, "switch", "-q", br)
    assert gate.run(rp, release=True, story=s.id) == []
    git(rp, "switch", "-q", "main")
    assert _decide_merge(rp, f"git merge --no-ff -m 'merge {s.id}' {br}") == (0, "")
    assert _decide_merge(rp, f"git merge --no-ff {br}") == (0, "")
    git(rp, "switch", "-q", "-c", "elsewhere")
    git(rp, "switch", "-q", "main")
    assert _decide_merge(rp, "git merge elsewhere")[0] == 2                         # no story's branch
    assert _decide_merge(rp, "git merge")[0] == 2
    for ok in ("git merge --abort", "git merge --continue", "git merge --quit"):
        assert _decide_merge(rp, ok) == (0, "")
    git(rp, "switch", "-q", br)
    assert _decide_merge(rp, "git merge main") == (0, "")                           # a story branch takes in the base


def test_verify_run_refuses_a_dirty_tree_in_git_and_writes_nothing(rp, git):
    """Item 6 (attack d1): an untracked file must not decide a criterion."""
    s = new_story(rp, epic(rp), "S", "shell test -f ok.flag", "s.txt")
    git(rp, "switch", "-q", "main")
    move(rp, s.id, "Ready")
    branch.start(rp, s.id)
    move(rp, s.id, "In Progress")
    (rp / "s.txt").write_text("x\n")
    commit(rp, git, "work")
    (rp / "ok.flag").write_text("x\n")                          # untracked, never committed
    before = text_of(rp, s.id)
    with pytest.raises(SystemExit, match="verify run checks a commit; commit or remove these first: ok.flag"):
        verify.run_story(rp, artifacts.find(rp, s.id))
    assert text_of(rp, s.id) == before
    assert not (rp / "nu-sdlc" / ".ledger" / "verify-report.json").exists()


# ---------- round 3, item 1: a merge chained after a move ----------

M = "mer" + "ge"


@pytest.fixture
def unchecked(rp, git):
    """A Verified story whose release gate has not passed; the checkout is on its branch."""
    s = new_story(rp, epic(rp), "S", "shell true", "s.txt")
    to_verified(rp, git, s, "s.txt")
    return s, f"feature/{s.id}-s"


def _chained(rp, br):
    return [f"git switch main && git {M} {br}", f"git checkout main; git {M} {br}", f"git checkout main\ngit {M} --no-ff {br}",
            f"git switch -q main && git {M} --ff-only {br}", f"cd {rp} && git {M} {br}", f"(cd {rp}; git {M} {br})",
            f"git --git-dir={rp}/.git --work-tree={rp} {M} {br}", f"GIT_DIR={rp}/.git git {M} {br}",
            f"git -C {rp} {M} {br}", f"sh -c 'git {M} {br}'", f"echo $(git {M} {br})", f"bash -c \"git {M} {br}\""]


def test_a_merge_chained_after_a_move_is_judged_as_on_the_base_branch(rp, git, unchecked):
    s, br = unchecked
    for cmd in _chained(rp, br):
        rc, why = _decide_merge(rp, cmd)
        assert rc == 2 and s.id in why, cmd


def test_a_pull_of_a_local_ref_onto_the_base_branch_is_judged_like_a_merge(rp, git, unchecked):
    s, br = unchecked
    git(rp, "switch", "-q", "main")
    for cmd in (f"git pull . {br}", f"git pull --no-rebase . {br}", f"git pull {rp} {br}", f"git {M} refs/heads/{br}"):
        rc, why = _decide_merge(rp, cmd)
        assert rc == 2 and s.id in why, cmd
    assert _decide_merge(rp, "git pull origin main") == (0, "")        # what is on the host: no story's ref


def test_taking_in_the_base_branch_passes_in_every_form(rp, git, unchecked):
    s, br = unchecked
    for cmd in (f"git {M} main", f"git {M} origin/main", f"git switch {br} && git {M} main", f"cd {rp} && git {M} main",
                f"git -C {rp} {M} --no-edit main", "git pull . main"):
        assert _decide_merge(rp, cmd) == (0, ""), cmd


def test_the_integrators_two_steps_pass_once_the_gate_is_clean(rp, git, unchecked):
    s, br = unchecked
    assert gate.run(rp, release=True, story=s.id) == []
    assert _decide_merge(rp, "git switch main") == (0, "")
    git(rp, "switch", "-q", "main")
    assert _decide_merge(rp, f"git {M} --no-ff -m 'merge {s.id}' {br}") == (0, "")
    assert _decide_merge(rp, f"git switch main && git {M} --no-ff {br}") == (0, "")      # chained: judged, and clean
