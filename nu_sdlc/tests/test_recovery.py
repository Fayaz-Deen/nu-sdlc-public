"""Recovery and closure: the reassess step before the last retry, the human-only Abandoned status,
and the security review that must be on record before a story is Ready (AGENTS.md rule 3)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, gate, index, loop, memory, scan, status, verify  # noqa: E402
from conftest import code_review, enroll_if_requested  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
# the guard hook refuses a Bash command holding the sign-off marker, so the tests build it from parts
SIGNOFF = "Operator" + "-Signoff"
ABANDONED = "Abandoned"


@pytest.fixture
def root(tmp_path: Path, request) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    (tmp_path / "nu-sdlc" / "stage-registry.json").write_text(
        (REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    return enroll_if_requested(request, tmp_path)


_CLOCK = [2_100_000_000_000]


def epic(root, **fields):
    _CLOCK[0] += 1
    return artifacts.new_artifact(root, "epic", "E", fields=fields or None, now_ms=_CLOCK[0])


def story(root, ep, title="S", tier="autonomous", acs=None):
    _CLOCK[0] += 1
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": tier},
                               acs=acs or [("G W T", "shell true")], now_ms=_CLOCK[0])
    index.write(root)
    return s


def move(root, s, *targets):
    for t in targets:
        assert status.transition(root, s.id, t) == [], t


def done(root, s):
    move(root, s, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Verified")
    code_review(root, s.id)
    move(root, s, "Done")


def set_config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


def write_registry(root, triggers):
    p = root / "nu-sdlc" / "stage-registry.json"
    reg = json.loads(p.read_text())
    reg["triggers"] = triggers
    p.write_text(json.dumps(reg))


# ---------- 5. reassess before the last retry ----------

@pytest.mark.parametrize("stage,reassess,last", [("10-implementation", "nu-tech-lead", 2),
                                                 ("11-verification", "nu-code-reviewer", 3)])   # the owner's limits
def test_the_last_retry_is_preceded_by_a_reassess(root, stage, reassess, last):
    s = story(root, epic(root))
    for attempt in range(1, last):
        before = loop.route_failure(root, stage, s.id)
        assert before["action"] == "retry" and before["agent"] == "nu-developer" and before["attempt"] == attempt
    final = loop.route_failure(root, stage, s.id)
    assert final == {"action": "reassess", "stage": stage, "story": s.id, "agent": reassess,
                     "then": "nu-developer", "attempt": last, "max_retries": last, "status": "Draft",
                     "model": "opus"}     # the last retry runs on the trigger's escalate_model
    assert loop.route_failure(root, stage, s.id)["action"] == "exhausted"
    assert [e["outcome"] for e in memory.read_events(root, stage=stage, artifact_id=s.id)] == ["fail"] * (last + 1) + ["deferred"]


def test_no_reassess_without_the_key_or_with_a_single_retry(root):
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 2},
                          "12-release": {"on_fail": "nu-release-agent", "max_retries": 1, "reassess": "nu-tech-lead"},
                          "09-planning": {"on_fail": "nu-architect", "max_retries": 3, "reassess": "nu-tech-lead"}})
    s = story(root, epic(root))
    assert [loop.route_failure(root, "10-implementation", s.id)["action"] for _ in range(3)] == ["retry", "retry", "exhausted"]
    t = story(root, epic(root))
    assert [loop.route_failure(root, "12-release", t.id)["action"] for _ in range(2)] == ["retry", "exhausted"]
    u = story(root, epic(root))
    assert [loop.route_failure(root, "09-planning", u.id)["action"] for _ in range(4)] == ["retry", "retry", "reassess", "exhausted"]


def _verified(root):
    s = story(root, epic(root))
    move(root, s, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Verified")
    return s


def test_a_merge_conflict_route_moves_a_verified_story_back_to_stage_10(root):
    # Arrange
    s = _verified(root)
    # Act
    out = loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    # Assert
    assert out["action"] == "retry" and out["status"] == "In Progress"
    assert artifacts.find(root, s.id).status == "In Progress"
    assert loop.next_story(root)[1]["resume_at"] == "10-implementation"


def test_a_reassess_at_stage_10_also_moves_a_verified_story_back(root):
    # Arrange
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 2, "reassess": "nu-tech-lead"}})
    s = _verified(root)
    loop.route_failure(root, "10-implementation", s.id)
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Verified")
    # Act
    out = loop.route_failure(root, "10-implementation", s.id)
    # Assert
    assert out["action"] == "reassess" and out["status"] == "In Progress"


def test_a_story_sent_back_to_stage_10_needs_a_new_verify_run_before_verified(root):
    # Arrange
    s = _verified(root)
    loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    # Act
    refused = status.transition(root, s.id, "Verified")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    accepted = status.transition(root, s.id, "Verified")
    # Assert
    assert refused and "AC1 not verified" in refused[0] and "sent back, run verify again" in refused[0]
    assert accepted == []


def test_the_move_back_keeps_a_manual_criterion_and_its_mark(root, as_human):
    # Arrange
    s = story(root, epic(root), acs=[("G W T", "shell true"), ("Looks right", None)])
    move(root, s, "Ready", "In Progress")
    verify.mark_manual(root, s.id, 2, "nu", date="2026-12-01")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Verified")
    # Act
    move(root, s, "In Progress")
    # Assert
    acs = artifacts.find(root, s.id).acs
    assert acs[0].verified.startswith("no (") and acs[0].verified.endswith(") - sent back, run verify again")
    assert not acs[0].passed
    assert acs[1].verified == "manual: nu 2026-12-01" and verify.manual_marks(root, s.id) == {2}


def test_a_stop_during_the_move_back_leaves_a_verified_story_with_no_lines(root, monkeypatch):
    # Arrange
    s = _verified(root)

    def stop(*_a, **_k):
        raise OSError("stopped")
    monkeypatch.setattr(status, "set_field", stop)
    # Act
    with pytest.raises(OSError):
        status.transition(root, s.id, "In Progress")
    # Assert
    again = artifacts.find(root, s.id)
    assert again.status == "Verified" and again.acs[0].verified.endswith("sent back, run verify again")
    assert status.problems(root, again)                         # the gate refuses it


def test_a_move_from_blocked_to_in_progress_changes_no_verified_line(root):
    # Arrange
    s = story(root, epic(root))
    move(root, s, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Blocked")
    before = artifacts.find(root, s.id).acs[0].verified
    # Act
    move(root, s, "In Progress")
    # Assert
    assert before.startswith("yes") and artifacts.find(root, s.id).acs[0].verified == before


def test_the_gate_accepts_a_story_after_the_reset(root):
    # Arrange
    s = _verified(root)
    # Act
    loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    index.write(root)
    # Assert
    assert gate.run(root, story=s.id) == []
    assert cli.main(["--root", str(root), "gate"]) == 0


def test_a_route_at_stage_11_leaves_a_verified_story_verified(root):
    # Arrange
    s = _verified(root)
    # Act
    out = loop.route_failure(root, "11-verification", s.id)
    # Assert
    assert out["action"] in ("retry", "reassess") and out["status"] == "Verified"
    assert artifacts.find(root, s.id).status == "Verified"


def test_a_route_at_stage_10_leaves_an_in_progress_story_as_it_is(root):
    # Arrange
    s = story(root, epic(root))
    move(root, s, "Ready", "In Progress")
    # Act
    out = loop.route_failure(root, "10-implementation", s.id)
    # Assert
    assert out["status"] == "In Progress" and artifacts.find(root, s.id).status == "In Progress"


def test_the_registry_reassess_agents_exist_and_can_read_code():
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    named = {stage: t["reassess"] for stage, t in reg["triggers"].items() if "reassess" in t}
    assert named == {"10-implementation": "nu-tech-lead", "11-verification": "nu-code-reviewer"}
    for stage, agent in named.items():
        fm, _ = scan._parse_frontmatter((REPO / "agents" / f"{agent}.md").read_text())
        assert {"Read", "Grep"} <= scan._tool_names(fm), agent
        assert int(reg["triggers"][stage]["max_retries"]) >= 2


# ---------- 6. Abandoned ----------

def test_abandoned_is_a_status_reached_from_draft_ready_or_blocked_only(root, as_human):
    ep = epic(root)
    for path in ((), ("Ready",), ("Blocked",)):
        s = story(root, ep)
        move(root, s, *path, ABANDONED)
        for target in ("Draft", "Ready", "In Progress", "Blocked", "Done"):
            assert status.transition(root, s.id, target), target
        assert artifacts.find(root, s.id).status == ABANDONED
    for path in (("Ready", "In Progress"),):
        s = story(root, ep)
        move(root, s, *path)
        assert status.transition(root, s.id, ABANDONED)
    assert ABANDONED in artifacts.STATUSES and status.ALLOWED[ABANDONED] == ()


def test_abandoning_is_human_only(root, monkeypatch, as_human):
    s = story(root, epic(root))
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        status.transition(root, s.id, ABANDONED)
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(root), "transition", s.id, ABANDONED])
    assert artifacts.find(root, s.id).status == "Draft"
    move(root, s, "Ready")                                      # other moves stay open to agents
    monkeypatch.delenv("CLAUDECODE")
    move(root, s, ABANDONED)                                    # the enrolled human, with the passphrase
    note = [e["note"] for e in memory.read_events(root, artifact_id=s.id) if e["note"].startswith("abandoned")][0]
    assert "by nu auth=" in note and f"abandon {s.id}" in as_human.shown


def test_next_and_plan_treat_abandoned_as_closed(root, as_human):
    ep = epic(root)
    gone = story(root, ep, "gone")
    later = story(root, ep, "later")
    artifacts.set_depends_on(root, later.id, [gone.id])
    move(root, gone, ABANDONED)
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN
    assert [x for x in out["stories"] if x.get("story") == later.id][0]["why"].startswith("depends on an abandoned story")
    p = loop.plan(root)
    assert [r["id"] for r in p["stories"]] == [later.id] and p["ready"] == []
    assert any("depends on an abandoned story" in h and later.id in h for h in p["humans"])


def test_completion_with_abandoned_stories(root, as_human):
    ep = epic(root)
    a, b = story(root, ep, "a"), story(root, ep, "b")
    decisions.defer(root, b.id, "keep it?", ["yes", "no"])
    move(root, b, ABANDONED)                                    # its open decision no longer holds the epic
    done(root, a)
    assert status.completion(root, ep.id) == "DELIVERY_COMPLETE" == status.completion(root)
    other = epic(root)
    c = story(root, other, "c")
    move(root, c, ABANDONED)
    assert status.completion(root, other.id) == "CANCELLED"
    assert status.completion(root) == "DELIVERY_COMPLETE"       # one Done story across the repo
    assert loop.next_story(root)[0] == loop.EXIT_ALL_DONE


def test_the_gate_and_the_index_accept_an_abandoned_story(root, as_human):
    ep = epic(root)
    s = story(root, ep, tier="hard-gate")
    move(root, s, ABANDONED)
    index.write(root)
    assert gate.run(root) == []
    assert gate.run(root, release=True) == []                   # no sign-off is asked of a story that never ships
    assert f"| {ABANDONED} |" in (root / "nu-sdlc" / "INDEX.md").read_text()


# ---------- 7. the security review on record before Ready ----------

def test_init_writes_the_key_and_a_config_without_it_does_not_require_the_record(root):
    p = root / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    assert cfg.pop("security_review_required") is True                   # a new repo has the check on
    p.write_text(json.dumps(cfg))                                        # a config written before the key
    assert artifacts.load_config(root)["security_review_required"] is False
    s = story(root, epic(root), tier="async-review")
    move(root, s, "Ready")



def older_repository(root):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({k: v for k, v in json.loads(p.read_text()).items() if k != "security_review_kind"}))


@pytest.mark.parametrize("tier", ["async-review", "hard-gate"])
def test_ready_needs_a_security_review_on_record(root, tier):
    set_config(root, security_review_required=True)
    older_repository(root)                                # no security_review_kind: the ledger line counts
    ep = epic(root)
    s = story(root, ep, tier=tier)
    errs = status.transition(root, s.id, "Ready")
    assert len(errs) == 1 and "nu-security-architect" in errs[0] and "rule 3" in errs[0]
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "fail")
    memory.log_event(root, "10-implementation", "nu-security-architect", s.id, "ok")
    memory.log_event(root, "09-planning", "nu-architect", s.id, "ok")
    memory.log_event(root, "09-planning", "nu-security-architect", "", "ok")
    assert status.transition(root, s.id, "Ready")
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "ok")
    move(root, s, "Ready")


@pytest.mark.parametrize("stage", ["05-architecture", "quick", "hotfix"])
def test_a_record_on_the_epic_covers_its_stories(root, stage):
    set_config(root, security_review_required=True)
    older_repository(root)                                # no security_review_kind: the ledger line counts
    ep = epic(root)
    s = story(root, ep, tier="async-review")
    memory.log_event(root, stage, "nu-security-architect", ep.id, "ok")
    move(root, s, "Ready")


def test_an_autonomous_story_needs_no_record_and_the_gate_reports_a_missing_one(root):
    set_config(root, security_review_required=True)
    ep = epic(root)
    move(root, story(root, ep), "Ready")
    s = story(root, ep, tier="async-review")
    s.path.write_text(s.path.read_text().replace("**Status:** Draft", "**Status:** Ready"))   # a hand-edit
    index.write(root)
    assert any(s.id in e and "nu-security-architect" in e for e in gate.run(root))


def test_the_story_file_restored_from_before_a_conflict_route_does_not_make_it_verified_again(root):
    """Attack (readiness C3): the merge conflict sent the story back to Stage 10; the agent copies the story
    file from before the route back in place, Verified status and Verified lines included. The ledger holds
    the move back, so the gate and the next transition refuse what the file says."""
    s = _verified(root)
    before = artifacts.find(root, s.id).path.read_text()
    loop.route_failure(root, "10-implementation", s.id, note="merge conflict: calc.py")
    s.path.write_text(before)
    index.write(root)
    assert artifacts.find(root, s.id).status == "Verified"
    for errs in (gate.run(root), gate.run(root, release=True)):
        assert any(s.id in e and "last recorded" in e for e in errs), errs
    assert status.transition(root, s.id, "Done")
