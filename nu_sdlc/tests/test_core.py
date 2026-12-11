import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, gate, ids, index, loop, memory, status, tier, verify  # noqa: E402
from conftest import code_review, enroll_if_requested, security_review  # noqa: E402


# ---------- fixtures ----------

@pytest.fixture
def root(tmp_path: Path, request) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    return enroll_if_requested(request, tmp_path)


@pytest.fixture
def epic(root):
    ep = artifacts.new_artifact(root, "epic", "Export")
    security_review(root, ep.id)                     # AGENTS.md rule 3 record: a security review of the design
    return ep


def story(root, epic, *, tier="async-review", acs=None, title="Do thing"):
    acs = acs or [("Given x When y Then z", "shell true")]
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": epic.id, "Tier": tier}, acs=acs)
    index.write(root)
    return s


def review(root, s, *, author="nu-backend-engineer", reviewer="nu-code-reviewer"):
    """The code review as the CLI records it: Stage 10 work by `author`, a request, then the review."""
    memory.log_event(root, "10-implementation", author, s.id, "ok")
    r = code_review(root, s.id, agent=None, reviewer=reviewer)
    index.write(root)
    return r


def reload(s):
    return artifacts.parse(s.path)


def advance(root, s, *targets):
    """Walks the story along the transition map: a move may not skip a status."""
    for t in targets or ("Ready", "In Progress", "Verified"):
        assert status.transition(root, s.id, t) == [], t


# ---------- ids ----------

def test_ids_unique_and_sortable():
    a = ids.new_id("story", now_ms=1_800_000_000_000)
    b = ids.new_id("story", now_ms=1_800_000_001_000)
    assert a != b and a[:11] < b[:11] and ids.is_id(a, "story") and not ids.is_id("US0001")


def test_ids_made_in_one_millisecond_keep_their_order(monkeypatch):
    # the 3.13 flake of test_probe_c1: two stories filed in one millisecond sorted by the random tail
    monkeypatch.setattr(ids.time, "time", lambda: 1_800_000_000.0)
    monkeypatch.setattr(ids, "_last_ms", 0)        # restored after: later ids must not start in 2027
    made = [ids.new_id("story") for _ in range(50)]
    assert sorted(made) == made and len(set(made)) == 50


def test_ids_reject_unknown_kind():
    with pytest.raises(ValueError):
        ids.new_id("banana")


# ---------- artifacts ----------

def test_story_needs_epic_and_ac(root, epic):
    with pytest.raises(SystemExit):
        artifacts.new_artifact(root, "story", "x", fields={"Tier": "autonomous"}, acs=[("a", None)])
    with pytest.raises(SystemExit):
        artifacts.new_artifact(root, "story", "x", fields={"Epic": epic.id})


def test_story_roundtrip(root, epic):
    s = story(root, epic, acs=[("first", "shell true"), ("second", None)])
    s = reload(s)
    assert s.status == "Draft" and s.tier == "async-review" and s.fields["Epic"] == epic.id
    assert [(a.n, a.verify, a.verified) for a in s.acs] == [(1, "shell true", "pending"), (2, "manual", "pending")]


def test_set_verified_only_touches_that_ac(root, epic):
    s = story(root, epic, acs=[("a", "shell true"), ("b", "shell true")])
    artifacts.set_verified(s, 2, "yes (2026-09-19)")
    s = reload(s)
    assert s.acs[1].verified == "yes (2026-09-19)" and s.acs[0].verified == "pending"


def test_bad_tier_refused(root, epic):
    with pytest.raises(SystemExit):
        story(root, epic, tier="probably-fine")


# ---------- index ----------

def test_index_drift_detected(root, epic):
    story(root, epic)
    assert index.check(root) == []
    index.path(root).write_text("# edited by hand\n")
    assert index.check(root) and "stale" in index.check(root)[0]


# ---------- verify ----------

def test_verify_runs_shell_and_stamps(root, epic):
    s = story(root, epic, acs=[("ok", "shell true"), ("bad", "shell false")])
    rep = verify.run_story(root, s, date="2026-09-19")
    s = reload(s)
    assert rep["all_pass"] is False
    assert s.acs[0].verified == "yes (2026-09-19)" and s.acs[1].verified == "no (2026-09-19)"
    ledger = json.loads((root / "nu-sdlc/.ledger/verify-report.json").read_text())
    assert ledger[s.id]["results"][1]["pass"] is False


def test_verify_timeout_is_a_fail(root, epic):
    (root / "nu-sdlc/config.json").write_text(json.dumps({"verify_timeout_sec": 1}))
    s = story(root, epic, acs=[("slow", "shell sleep 5")])
    assert verify.run_story(root, s)["all_pass"] is False


def test_manual_mark_refused_on_executable_ac(root, epic):
    s = story(root, epic, acs=[("a", "shell true")])
    with pytest.raises(SystemExit):
        verify.mark_manual(root, s.id, 1, "Nu")


def test_manual_mark_on_manual_ac(root, epic, as_human):
    s = story(root, epic, acs=[("a", None)])
    verify.mark_manual(root, s.id, 1, "nu", date="2026-09-19")
    assert reload(s).acs[0].verified == "manual: nu 2026-09-19"


# ---------- status ----------

def test_ready_needs_verify_lines(root, epic):
    s = story(root, epic, acs=[("a", None)])
    # 'manual' counts as a Verify line; strip it to simulate a missing one
    s.path.write_text(s.path.read_text().replace("  - **Verify:** manual\n", ""))
    assert status.transition(root, s.id, "Ready")


def test_verified_needs_all_acs_passed(root, epic):
    s = story(root, epic, acs=[("a", "shell true"), ("b", "shell false")])
    verify.run_story(root, s)
    advance(root, s, "Ready", "In Progress")
    errs = status.transition(root, s.id, "Verified")
    assert errs and "AC2 not verified" in errs[0]


def test_done_needs_independent_review(root, epic):
    s = story(root, epic)
    verify.run_story(root, s)
    advance(root, s)
    assert any("Reviewer differs" in e for e in status.transition(root, s.id, "Done"))
    with pytest.raises(SystemExit, match="did Stage 10 work"):       # QA worked on it: QA cannot review it
        review(root, s, author="nu-qa-automation-engineer", reviewer="nu-code-reviewer")
    assert any("Reviewer differs" in e for e in status.transition(root, s.id, "Done"))
    review(root, s, author="nu-backend-engineer", reviewer="nu-tech-lead")
    assert status.transition(root, s.id, "Done") == []
    assert reload(s).status == "Done"


def test_done_hard_gate_needs_operator_signoff(root, epic, as_human):
    s = story(root, epic, tier="hard-gate")
    verify.run_story(root, s)
    advance(root, s)
    review(root, s)
    errs = status.transition(root, s.id, "Done")
    assert errs and "Operator-Signoff" in errs[0]
    loop.signoff(root, s.id)
    assert status.transition(root, s.id, "Done") == []


def test_done_blocked_by_open_decision(root, epic, as_human):
    s = story(root, epic)
    verify.run_story(root, s)
    advance(root, s)
    review(root, s)
    d = decisions.defer(root, s.id, "Which retention?", ["30d", "90d"])
    assert any("open decisions" in e for e in status.transition(root, s.id, "Done"))
    decisions.resolve(root, d["id"], "90d", by="nu")
    assert status.transition(root, s.id, "Done") == []


def test_blocked_from_anywhere(root, epic):
    s = story(root, epic)
    assert status.transition(root, s.id, "Blocked") == []


# ---------- tier ----------

def test_tier_may_tighten_not_loosen(root, epic):
    s = story(root, epic, tier="async-review")
    assert tier.check(root) == []
    artifacts.set_field(s, "Tier", "hard-gate")
    assert tier.check(root) == []
    artifacts.set_field(s, "Tier", "autonomous")
    errs = tier.check(root)
    assert errs and "loosened" in errs[0]
    assert json.loads((root / "nu-sdlc/.ledger/tier-ledger.json").read_text())[s.id] == "hard-gate"


# ---------- gate ----------

def test_gate_clean_project_passes(root, epic):
    story(root, epic)
    assert gate.run(root) == []


def test_gate_catches_hand_edited_status(root, epic):
    s = story(root, epic)
    s.path.write_text(s.path.read_text().replace("**Status:** Draft", "**Status:** Done"))
    index.write(root)
    errs = gate.run(root)
    assert any("Reviewer differs" in e for e in errs)


def test_gate_catches_hand_edited_verified(root, epic):
    s = story(root, epic, acs=[("a", "shell false")])
    s.path.write_text(s.path.read_text().replace("**Verified:** pending", "**Verified:** yes (2026-09-19)")
                      .replace("**Status:** Draft", "**Status:** Verified"))
    review(root, s)
    index.write(root)
    errs = gate.run(root)                            # the cheap gate: neither the status nor the line has a record
    assert any("last recorded" in e for e in errs) and any("no `nu-sdlc verify run` on record" in e for e in errs)
    errs = gate.run(root, release=True)              # and the release gate runs the command again
    assert any("release re-verify failed" in e for e in errs)


def test_gate_release_requires_signoff_regardless_of_status(root, epic, as_human):
    s = story(root, epic, tier="hard-gate")
    assert gate.run(root) == []
    errs = gate.run(root, release=True)
    assert errs and "cannot release" in errs[0]
    loop.signoff(root, s.id)
    assert gate.run(root, release=True) == []


def test_gate_catches_self_review(root, epic):
    s = story(root, epic)
    artifacts.new_artifact(root, "review", "older", fields={"Story": s.id, "Author": "qa", "Reviewer": "qa",
                                                          "Verdict": "pass"})   # a review from before stamping
    assert any("never reviews its own work" in e for e in gate.run(root))


def test_gate_catches_index_drift_and_missing_epic(root, epic):
    s = story(root, epic)
    s.path.write_text(s.path.read_text().replace(epic.id, "EP-000000000000"))
    errs = gate.run(root)
    assert any("does not exist" in e for e in errs) and any("INDEX" in e for e in errs)


# ---------- cli ----------

def test_cli_end_to_end(root, capsys, as_human):
    r = str(root)
    assert cli.main(["--root", r, "new", "epic", "E"]) == 0
    ep = json.loads(capsys.readouterr().out)["id"]
    assert cli.main(["--root", r, "new", "story", "S", "--epic", ep, "--tier", "hard-gate",
                     "--ac", "works", "--verify", "shell true"]) == 0
    us = json.loads(capsys.readouterr().out)["id"]
    assert cli.main(["--root", r, "verify", "run", us]) == 0
    assert cli.main(["--root", r, "transition", us, "Ready"]) == 1      # no security review on record
    (root / "nu-sdlc" / "threat.md").write_text("No findings.\n\nChecked: the story\n")
    assert cli.main(["--root", r, "review", "request", us, "--kind", "security", "--by", "nu-architect"]) == 0
    assert cli.main(["--root", r, "new", "review", "Threat model", "--kind", "security", "--story", us, "--reviewer",
                     "nu-security-architect", "--findings-file", str(root / "nu-sdlc" / "threat.md")]) == 0
    assert cli.main(["--root", r, "transition", us, "Ready"]) == 0
    assert cli.main(["--root", r, "transition", us, "In Progress"]) == 0
    assert cli.main(["--root", r, "transition", us, "Verified"]) == 0
    assert cli.main(["--root", r, "gate"]) == 0
    assert cli.main(["--root", r, "gate", "--release"]) == 1
    # the independent review of the work; the sign-off review below records the release decision only
    assert cli.main(["--root", r, "log", "10-implementation", "nu-backend-engineer", us, "ok"]) == 0
    assert cli.main(["--root", r, "review", "request", us, "--kind", "code", "--by", "nu-qa-reviewer"]) == 0
    assert cli.main(["--root", r, "new", "review", "Code", "--story", us, "--author", "engineering",
                     "--reviewer", "nu-code-reviewer", "--body", "No findings.\n\nChecked: the story\n"]) == 0
    with pytest.raises(SystemExit, match="human-only"):    # a sign-off line is never written by `new`
        cli.main(["--root", r, "new", "review", "R", "--story", us, "--author", "engineering",
                  "--reviewer", "qa", "--verdict", "pass", "--body", "ok\n\nOperator" + "-Signoff: Nu 2026-09-19"])
    assert cli.main(["--root", r, "sign" + "off", us]) == 0
    capsys.readouterr()
    assert cli.main(["--root", r, "transition", us, "Done"]) == 0
    assert cli.main(["--root", r, "gate", "--release"]) == 0
    assert cli.main(["--root", r, "index", "--check"]) == 0
    assert cli.main(["--root", r, "status"]) == 0
