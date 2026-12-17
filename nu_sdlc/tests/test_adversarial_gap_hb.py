"""Adversarial gap tests for the hard blockers HB4 (cross-project isolation), HB5 (mandatory security
controls fail closed), HB6 (evidence is bound to its commit) and HB7 (required approvals cannot be
bypassed silently). Each test performs an attack an agent or a same-OS-user script could make, outside
the CLI, and asserts that the control named in its docstring refuses it or that the gate fails."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, decisions, floor, gate, human, index, loop, memory,  # noqa: E402
                     release, status, tier, verify)
from conftest import run_git  # noqa: E402


# ---------- shared helpers ----------

def _set_config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


def _commit(root, message="change"):
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", message)
    return run_git(root, "rev-parse", "HEAD")


def _ledger(root) -> Path:
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def _project(path: Path) -> Path:
    """An initialised project with no git, one epic and one autonomous story (as test_multi_project)."""
    from nu_sdlc import cli
    path.mkdir()
    assert cli.main(["--root", str(path), "init", "--product", path.name, "--no-install"]) == 0
    ep = artifacts.new_artifact(path, "epic", "E")
    artifacts.new_artifact(path, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": "s.py"},
                           acs=[("G W T", "shell true")])
    index.write(path)
    return path


@pytest.fixture
def rp(repo):
    """A product repo whose state folder stays out of git (as in a real repo) and whose test command passes."""
    _set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def _started(root, title="S", radius="app.py", tier_="autonomous", ep=None):
    """A story In Progress on its own branch with one commit of its own and Stage 10 work on record."""
    ep = ep or artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": tier_, "Blast-Radius": radius},
                               acs=[("G W T", "shell true")])
    index.write(root)
    assert status.transition(root, s.id, "Ready") == []
    branch.start(root, s.id)
    assert status.transition(root, s.id, "In Progress") == []
    index.write(root)
    (root / radius).write_text(f"{title} = 1\n")
    _commit(root, f"work on {title}")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", s.id, "ok")
    return artifacts.find(root, s.id)


def _story(root, tier_="hard-gate", acs=(("a", "manual"),)):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "Ship it", fields={"Epic": ep.id, "Tier": tier_}, acs=list(acs))
    index.write(root)
    return s


# =====================================================================================================
# HB4 - cross-project isolation
# =====================================================================================================

def test_a_resume_authorization_replayed_from_another_project_fails_the_gate_there(tmp_path, as_human):
    """HB4: a human's `resume repo` authorization from project A, appended to project B's ledger by a
    script with a correct chain link, is by a name B does not enroll. Relies on human._check
    ("who is not enrolled in this repository") inside gate.run."""
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    as_human.enroll(a)                       # nu is A's human
    as_human.enroll(b, name="ana")           # ana is B's human (nu vouches at the terminal, as on a real machine)
    loop.pause(a)
    loop.resume(a)
    loop.pause(b, by="ana")                  # B is paused by its own human
    assert gate.run(b) == []
    auth = next(e for e in reversed(memory.read_events(a, stage="human", agent="nu-sdlc"))
                if e["note"].startswith("auth resume scope=repo"))
    nonce = human._CITE.search(next(e["note"] for e in reversed(memory.read_events(a, stage="loop"))
                                    if e["note"].startswith("resumed")))["nonce"]
    # the script: the authorization event as A holds it, then the effect, both chained into B's ledger
    memory.log_event(b, "human", "nu-sdlc", "", "info", note=auth["note"])
    memory.log_event(b, "loop", "nu", "", "ok", note=f"resumed {human.cite(nonce)}")
    loop._pause_path(b).unlink(missing_ok=True)
    assert memory.chain_problems(b) == []    # the chain alone does not see it: every link is right
    errs = gate.run(b)
    assert any(nonce in e and "not enrolled in this repository" in e for e in errs)


def test_a_pause_is_not_lifted_by_a_resume_authorization_replayed_from_another_project(tmp_path, as_human):
    """HB4: `next` must stay stopped in B. Relies on loop.paused reading only authorizations that hold
    in B (human.cited_problem)."""
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    as_human.enroll(a)
    as_human.enroll(b, name="ana")
    loop.pause(a)
    loop.resume(a)
    loop.pause(b, by="ana")
    auth = next(e for e in reversed(memory.read_events(a, stage="human", agent="nu-sdlc"))
                if e["note"].startswith("auth resume scope=repo"))
    nonce = human._AUTH_NOTE.match(auth["note"])["nonce"]
    memory.log_event(b, "human", "nu-sdlc", "", "info", note=auth["note"])
    memory.log_event(b, "loop", "nu", "", "ok", note=f"resumed {human.cite(nonce)}")
    loop._pause_path(b).unlink(missing_ok=True)
    assert loop.paused(b) is not None


def test_a_story_file_copied_from_another_projects_state_folder_fails_the_gate(tmp_path):
    """HB4: a story moved to Ready in project A, copied with its file into project B's state folder and
    indexed there, has no recorded move in B. Relies on status.record_problem (transition_records)
    and the Epic check inside gate.run."""
    a, b = _project(tmp_path / "alpha"), _project(tmp_path / "beta")
    s = artifacts.load_all(a, "story")[0]
    assert status.transition(a, s.id, "Ready") == []
    index.write(a)
    s = artifacts.find(a, s.id)
    assert s.status == "Ready" and gate.run(a) == []
    (b / "nu-sdlc" / "stories" / s.path.name).write_text(s.path.read_text())
    index.write(b)                           # the script also refreshes B's index: no drift to see
    assert artifacts.find(b, s.id).status == "Ready"
    errs = gate.run(b)
    assert any(s.id in e and "is not what `nu-sdlc transition` last recorded (Draft)" in e for e in errs)
    assert any(s.id in e and "does not exist" in e for e in errs)          # its epic is A's, not B's


def test_verify_evidence_replayed_from_another_project_is_not_evidence_for_the_story_here(tmp_path, git):
    """HB4: a real `verify run` in git project A, its ledger records re-logged under B's story by a script
    and its `Verified:` line copied into B's story file. The commit it names is not in B, so it is no
    evidence for B's tip. Relies on release.evidence_problem (release.current / _resolve), which the move
    to Done applies (release.done_problems)."""
    from nu_sdlc import cli
    roots = []
    for name in ("alpha", "beta"):
        p = tmp_path / name
        p.mkdir()
        git(p, "init", "-q", "-b", "main")
        (p / "app.py").write_text(f"NAME = {name!r}\n")
        git(p, "add", "-A")
        git(p, "commit", "-q", "-m", "init")
        assert cli.main(["--root", str(p), "init", "--product", name, "--no-install", "--no-hooks"]) == 0
        _set_config(p, commands={"test": "true"})
        with (p / ".git" / "info" / "exclude").open("a") as fh:
            fh.write("nu-sdlc/\n.claude/\n")
        roots.append(p)
    a, b = roots
    s = _started(a)
    assert verify.run_story(a, s)["all_pass"]
    line = artifacts.find(a, s.id).acs[0].verified
    run_events = [e for e in memory.read_events(a, artifact_id=s.id, agent="nu-sdlc") if e["stage"] == "11-verification"]
    assert run_events and release.evidence_problem(a, artifacts.find(a, s.id)) is None
    t = _started(b)
    for e in run_events:
        memory.log_event(b, e["stage"], e["agent"], t.id, e["outcome"], note=e["note"])
    t = artifacts.find(b, t.id)
    t.path.write_text(t.path.read_text().replace("**Verified:** pending", f"**Verified:** {line}"))
    index.write(b)
    t = artifacts.find(b, t.id)
    assert t.acs[0].passed and memory.chain_problems(b) == []
    problem = release.evidence_problem(b, t)
    assert problem and "AC 1 is not for the story's current commit" in problem
    assert any("is not for the story's current commit" in p for p in release.done_problems(b, t))


# =====================================================================================================
# HB5 - mandatory security controls fail closed
# =====================================================================================================

@pytest.mark.security_checks
def test_a_tier_lowered_by_hand_keeps_the_security_commands_of_the_recorded_tier(repo):
    """HB5: an async-review story whose `Tier:` line is edited down to autonomous outside the CLI still
    needs sast and deps at the floor. Relies on floor.run reading tier.load_ledger (the tier on record)
    before floor.missing_security_checks."""
    _set_config(repo, commands={"test": "true"})
    s = _story(repo, tier_="async-review", acs=(("G W T", "shell true"),))
    assert tier.check(repo) == []                       # a passing check records the tier
    assert tier.load_ledger(repo)[s.id] == "async-review"
    s.path.write_text(s.path.read_text().replace("**Tier:** async-review", "**Tier:** autonomous"))
    index.write(repo)
    assert artifacts.find(repo, s.id).tier == "autonomous"
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    assert report["ok"] is False
    assert any(r.startswith("no sast command; a async-review story needs one") for r in report["reasons"])
    assert floor.last_result(repo, s.id)[0] == "fail"
    assert any("loosened" in e for e in gate.run(repo))  # and the gate names the loosening


@pytest.mark.security_checks
def test_a_security_command_that_hangs_past_the_timeout_fails_the_floor(repo):
    """HB5: a sast command that never returns (a hung scanner, or one made to stall) is a failure, not
    a skip or a pass. Relies on floor._run_one turning subprocess.TimeoutExpired into a failed check."""
    _set_config(repo, commands={"test": "true", "sast": "sleep 30", "deps": "true"}, verify_timeout_sec=1)
    s = _story(repo, tier_="async-review", acs=(("G W T", "shell true"),))
    branch.start(repo, s.id)
    report = floor.run(repo, s.id)
    states = {c["check"]: c for c in report["checks"]}
    assert states["sast"]["state"] == "fail" and "timeout after 1s" in states["sast"]["tail"][0]
    assert report["ok"] is False and "sast failed" in report["reasons"]
    assert floor.release_problems(repo, s.id) and "failed" in floor.release_problems(repo, s.id)[0]


# =====================================================================================================
# HB6 - evidence cannot be replayed against another commit
# =====================================================================================================

def test_a_floor_pass_relogged_after_a_new_commit_still_names_the_old_commit(rp):
    """HB6: a script re-appends the story's last `floor ok` record after a later code commit, so it is the
    newest floor event. It still names the old commit. Relies on floor.release_problems comparing the
    recorded commit with the story's branch tip."""
    s = _started(rp)
    old = floor.run(rp, s.id)
    assert old["ok"]
    floor_events = [e for e in memory.read_events(rp, stage="11-verification", agent="nu-sdlc", artifact_id=s.id)]
    (rp / "app.py").write_text("S = 2\n")
    new = _commit(rp, "code after the floor")
    for e in floor_events:                                   # the evidence and the result, replayed in order
        memory.log_event(rp, e["stage"], e["agent"], s.id, e["outcome"], note=e["note"])
    assert memory.chain_problems(rp) == []
    probs = floor.release_problems(rp, s.id)
    assert any(f"passed on commit {old['commit'][:7]}" in p and new[:7] in p for p in probs)
    assert any(f"passed on commit {old['commit'][:7]}" in e for e in gate.run(rp, release=True, story=s.id))


def test_a_release_recheck_pass_of_another_story_replayed_under_this_story_is_not_its_evidence(rp):
    """HB6: story A's real `release re-verify ok commit=<A's tip>` re-logged under story B's id by a script.
    A's tip is on another branch, so it is no evidence for B's tip. Relies on release.current inside
    release.evidence_problem and release.reverify_problem."""
    a = _started(rp, "A", "a.py")
    assert verify.run_story(rp, a)["all_pass"]
    a_tip = run_git(rp, "rev-parse", "HEAD")
    release.log_reverify(rp, a.id, {"all_pass": True, "results": []})
    assert release.reverify_problem(rp, a) is None
    run_git(rp, "switch", "-q", "main")
    b = _started(rp, "B", "b.py")
    assert verify.run_story(rp, b)["all_pass"]
    (rp / "b.py").write_text("B = 2\n")
    b_tip = _commit(rp, "B changes after its run")             # B's own evidence is stale now
    b = artifacts.find(rp, b.id)
    assert release.evidence_problem(rp, b) is not None
    memory.log_event(rp, release.STAGE, release.AGENT, b.id, "info", note=f"release re-verify ok commit={a_tip}")
    assert release.last_reverify(rp, b.id) == (True, a_tip)
    assert release.reverify_problem(rp, b) is not None and b_tip[:7] in release.reverify_problem(rp, b)
    assert "is not for the story's current commit" in release.evidence_problem(rp, b)


def test_a_code_review_whose_commit_field_is_moved_to_the_new_tip_by_hand_fails_the_release_gate(rp):
    """HB6: a passing code review recorded on commit X; code changes; the review file's `Commit:` field is
    rewritten to the new tip so the staleness check sees a current review. Relies on the review record
    check (review_records / reviews.integrity_problems: "changed after it was recorded")."""
    from conftest import code_review
    s = _started(rp)
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    r = code_review(rp, s.id, agent=None)
    old = r.fields["Commit"]
    (rp / "app.py").write_text("S = 3\n")
    new = _commit(rp, "code after the review")
    assert floor.run(rp, s.id)["ok"]
    assert any("stale" in e for e in gate.run(rp, release=True, story=s.id))   # the honest state
    r.path.write_text(r.path.read_text().replace(old, new))
    index.write(rp)
    assert artifacts.find(rp, r.id).fields["Commit"] == new
    errs = gate.run(rp, release=True, story=s.id)
    assert any(r.id in e and "changed after it was recorded" in e for e in errs)


# =====================================================================================================
# HB7 - required approvals cannot be bypassed silently
# =====================================================================================================

def test_a_real_signoff_retargeted_to_another_story_by_editing_its_story_field_fails_the_gate(repo, as_human):
    """HB7: the human signed off hard-gate story A; a script edits the sign-off review's `Story:` field to
    hard-gate story B. Relies on human._check matching the cited signoff authorization's scope (A) with
    the review's story (B), and on gate --release needing B's own sign-off."""
    a, b = _story(repo), _story(repo)
    r = loop.signoff(repo, a.id)
    assert human.problems(repo) == []
    r.path.write_text(r.path.read_text().replace(f"**Story:** {a.id}", f"**Story:** {b.id}"))
    index.write(repo)
    assert artifacts.find(repo, r.id).fields["Story"] == b.id
    errs = gate.run(repo)
    assert any(r.id in e and f"which is for signoff {a.id}, not signoff {b.id}" in e for e in errs)


def test_a_hand_written_signoff_citing_a_pause_authorization_fails_the_gate(repo, as_human):
    """HB7: a review file written straight to disk with an `Operator-Signoff:` line and an `Auth:` line
    citing a real nonce the human gave for another action kind (pause). Relies on human._check
    comparing the cited authorization's action with `signoff`, and the gate's release sign-off check."""
    s = _story(repo)
    loop.pause(repo)
    pause_nonce = loop.paused(repo)["auth"]
    rid = "RV-ZZZZZZZZZZZ1"
    path = repo / "nu-sdlc" / "reviews" / f"{rid}-operator-sign-off-{s.id.lower()}.md"
    path.write_text(f"# {rid}: Operator sign-off {s.id}\n> **Story:** {s.id}\n> **Author:** nu-release-agent\n"
                    f"> **Reviewer:** nu\n> **Verdict:** pass\n> **Created:** {artifacts.today()}\n"
                    f"> **Created-by:** nu-sdlc new\n\n## Findings\n\nRelease sign-off by nu.\n\n"
                    f"Operator-Signoff: nu {artifacts.today()}\nAuth: {pause_nonce} {human.now()}\n")
    index.write(repo)
    assert artifacts.find(repo, rid).signoffs()          # the release check alone would count it
    errs = gate.run(repo)
    assert any(rid in e and "which is for pause repo, not signoff" in e for e in errs)
    assert any(rid in e for e in gate.run(repo, release=True))


def test_a_decision_marked_resolved_with_another_decisions_authorization_fails_the_gate(repo, as_human):
    """HB7: the human resolved decision D1; a script marks D2 resolved in decisions.jsonl and copies D1's
    `auth`, `answered_by` and `answered_at` onto it. Relies on human._check (decision-resolve scope and
    single use) and on Done refusing a story with an open decision it cannot see as open."""
    s = _story(repo, tier_="autonomous")
    d1 = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    d2 = decisions.defer(repo, s.id, "Which tenancy default?", ["single", "shared"])
    real = decisions.resolve(repo, d1["id"], "90d", by="nu")
    assert gate.run(repo) == []
    p = repo / "nu-sdlc" / "decisions.jsonl"
    rows = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    for row in rows:
        if row["id"] == d2["id"]:
            row.update(status="resolved", answer="shared", answered_by="nu", answered=real["answered"],
                       auth=real["auth"], answered_at=real["answered_at"])
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert s.id not in decisions.open_story_ids(repo)       # the story no longer shows an open decision
    errs = gate.run(repo)
    assert any(d2["id"] in e and f"which is for decision-resolve {d1['id']}" in e for e in errs)
    assert any(d2["id"] in e and "already used" in e for e in errs)
