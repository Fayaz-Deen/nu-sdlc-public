"""Level-5 instrumentation for R4, V2, V3, V5, A2, S4 and S7: at each decision point the CLI writes one
event under the reserved name, success and failure alike, refusals included (IG2), and each event is
what the proposed contract's selectors count (docs/audit-100-readiness/level5-contracts.proposed.json).
`nu-sdlc log` refuses a note that starts like one of them, under any name."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, decisions, floor, gate, index, memory, profile, reviews, status, verify  # noqa: E402
from test_reviews import merge, move, set_config, started, to_verified  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]
_spec = importlib.util.spec_from_file_location("evidence_snapshot", ROOT / "scripts" / "evidence_snapshot.py")
es = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(es)


def cli_events(repo, prefix, sid=None):
    return [e for e in memory.read_events(repo, artifact_id=sid)
            if e["agent"] == "nu-sdlc" and e["note"].startswith(prefix)]


def counted(cid, event):
    """'observed', 'failed' or None (not an opportunity), as evidence_snapshot._classify sorts it."""
    c = CONTRACTS[cid]
    if not es._matches(c["opportunity"], event):
        return None
    if es._matches(c["failure"], event) or not es._matches(c["observation"], event):
        return "failed"
    return "observed"


def story(repo, tier="autonomous", *, start=True, acs=(("it works", "shell true"),)):
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": tier}, acs=list(acs))
    index.write(repo)
    if start:
        branch.start(repo, s.id)
    return artifacts.find(repo, s.id)


def commands(repo, **cmds):
    set_config(repo, commands=cmds)


def by_hand(repo, s, old, new):
    s.path.write_text(s.path.read_text().replace(old, new))
    index.write(repo)
    return artifacts.find(repo, s.id)


def log(repo, note, agent="nu-developer", stage="11-verification"):
    return cli.main(["--root", str(repo), "log", stage, agent, "", "info", "--note", note])


def _broken_write(*a, **k):
    raise OSError("read-only ledger")


# ---------- the contracts' shapes ----------

MEASURED = ("R4", "V3", "V5", "A2", "S4")


@pytest.mark.parametrize("cid", MEASURED)
def test_the_instrumented_contracts_are_measurable_and_still_only_proposed(cid):
    c = CONTRACTS[cid]
    assert c["measurable"] is True and c["status"] == "proposed"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"]["agent"] == "nu-sdlc" and c["failure"] and c["observation"]


@pytest.mark.parametrize("cid", ["V2", "S7"])
def test_the_contracts_that_need_canaries_stay_unmeasurable(cid):
    c = CONTRACTS[cid]
    assert c["measurable"] is False and not {"opportunity", "observation", "failure"} & set(c)
    assert "IG4" in c["gap"]


# ---------- R4: what each recorded verify run held its Verify lines to ----------

def test_r4_a_run_held_to_the_freeze_then_a_changed_check_sent_to_a_human(repo):
    commands(repo, test="true")
    s = story(repo)
    verify.run_story(repo, s)
    [same] = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)
    assert same["stage"] == "11-verification" and same["note"].startswith("acceptance check same ref=frozen ")
    assert "frozen=same" in same["note"].split() and counted("R4", same) == "observed"
    s = by_hand(repo, s, "shell true", "shell test 1 = 1")
    verify.run_story(repo, s)
    changed = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)[-1]
    assert changed["note"].startswith("acceptance check changed ref=run ") and "frozen=changed" in changed["note"]
    [row] = [r for r in decisions.load(repo) if r["question"] == verify.CHECKS_CHANGED_QUESTION]
    assert f"decision={row['id']}" in changed["note"].split() and counted("R4", changed) == "observed"


def test_r4_a_run_with_nothing_to_hold_its_checks_to_is_the_failure(repo):
    commands(repo, test="true")
    s = story(repo, start=False)                     # no branch start: the acceptance was never frozen
    verify.run_story(repo, s)
    [e] = cli_events(repo, verify.ACCEPTANCE_NOTE, s.id)
    assert e["note"].startswith("acceptance check unfrozen ref=none ") and counted("R4", e) == "failed"


# ---------- V2: the guard on every floor run ----------

def test_v2_every_floor_run_says_whether_the_guard_ran(repo, git):
    commands(repo, test="true")
    s = story(repo)
    floor.run(repo, s.id)
    assert [e["note"] for e in cli_events(repo, floor.GUARD_NOTE, s.id)] == ["test guard ran findings=0"]
    s2 = story(repo, start=False)
    assert floor.run(repo, s2.id)["ok"] is False
    assert [e["note"] for e in cli_events(repo, floor.GUARD_NOTE, s2.id)] == ["test guard not-run"]
    notes = [e["note"] for e in memory.read_events(repo, artifact_id=s.id)]
    assert notes[-1].startswith("floor ok commit=")     # the result is still the floor's last event


# ---------- A2: the tier after each floor run, and a refused lowering ----------

def test_a2_a_floor_run_on_a_tier_that_holds(repo):
    commands(repo, test="true")
    s = story(repo)
    floor.run(repo, s.id)
    [e] = cli_events(repo, floor.TIER_CHECK_NOTE, s.id)
    assert e["note"] == "tier check held required=autonomous actual=autonomous from=-"     # nothing asks for more
    assert counted("A2", e) == "observed"


def test_a2_a_tier_lowered_by_hand_is_the_failure(repo):
    commands(repo, test="true")
    s = story(repo)
    assert cli.main(["--root", str(repo), "tier", s.id, "hard-gate"]) == 0
    by_hand(repo, s, "**Tier:** hard-gate", "**Tier:** autonomous")
    floor.run(repo, s.id)
    [e] = cli_events(repo, floor.TIER_CHECK_NOTE, s.id)
    assert e["note"] == "tier check lowered required=hard-gate actual=autonomous from=record"
    assert counted("A2", e) == "failed"


def test_a2_a_refused_lowering_is_on_record_and_still_refused_when_the_write_fails(repo, monkeypatch):
    s = story(repo, tier="async-review", start=False)
    with pytest.raises(SystemExit, match="tier may only tighten"):
        cli.main(["--root", str(repo), "tier", s.id, "autonomous", "--by", "nu architect"])
    [e] = cli_events(repo, cli.TIER_REFUSED_NOTE, s.id)
    assert e["note"] == "tier lowering refused from=async-review to=autonomous by=nu_architect"
    assert e["outcome"] == "info" and counted("A2", e) is None        # a denominator, not an opportunity
    monkeypatch.setattr(memory, "log_event", _broken_write)
    with pytest.raises(SystemExit, match="tier may only tighten"):
        cli.main(["--root", str(repo), "tier", s.id, "autonomous"])
    assert artifacts.find(repo, s.id).tier == "async-review"


# ---------- S4: the security checks at a tier that needs them ----------

@pytest.mark.security_checks
def test_s4_missing_or_switched_off_commands_are_the_failure_and_a_run_one_is_observed(repo):
    s = story(repo, tier="async-review")
    commands(repo, test="true")
    floor.run(repo, s.id)
    commands(repo, test="true", sast="true", deps=None)
    floor.run(repo, s.id)
    commands(repo, test="true", sast="true", deps="exit 1")
    floor.run(repo, s.id)
    got = cli_events(repo, floor.SECURITY_NOTE, s.id)
    assert [e["note"] for e in got] == [
        "security checks complete=no tier=async-review secrets=ran required=sast,deps sast=missing deps=missing",
        "security checks complete=no tier=async-review secrets=ran required=sast,deps sast=pass deps=off",
        "security checks complete=yes tier=async-review secrets=ran required=sast,deps sast=pass deps=fail"]
    assert [counted("S4", e) for e in got] == ["failed", "failed", "observed"]


@pytest.mark.security_checks
def test_s4_a_tier_below_the_requirement_writes_nothing(repo):
    commands(repo, test="true")
    s = story(repo)
    floor.run(repo, s.id)
    assert cli_events(repo, floor.SECURITY_NOTE, s.id) == []


# ---------- V3 and V5: refusals at record, verdicts at the release gate ----------

@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def test_v3_a_self_review_refused_is_on_record_and_refused_when_the_write_fails(rp, git, monkeypatch):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    with pytest.raises(SystemExit, match="sits in Engineering"):
        reviews.record(rp, "R", kind="code", story=s.id, reviewer="nu-backend-engineer", body="No findings.\n\nChecked: app.py\n")
    [e] = cli_events(rp, reviews.REFUSED_NOTE, s.id)
    assert e["note"] == "review refused kind=code reviewer=nu-backend-engineer independence=refused run=unchecked other=0"
    assert counted("V3", e) is None                    # the control working: a denominator, not an opportunity
    monkeypatch.setattr(memory, "log_event", _broken_write)
    with pytest.raises(SystemExit, match="sits in Engineering"):
        reviews.record(rp, "R", kind="code", story=s.id, reviewer="nu-backend-engineer", body="No findings.\n\nChecked: app.py\n")
    assert status.reviews_for(rp, s.id) == []


@pytest.mark.reviewer_runs
def test_v5_a_review_with_no_run_refused_is_on_record(rp, git):
    s = started(rp, git)
    reviews.request(rp, s.id, "code", "nu-qa-reviewer")
    with pytest.raises(SystemExit, match="no recorded run"):
        reviews.record(rp, "R", kind="code", story=s.id, reviewer="nu-code-reviewer", body="No findings.\n\nChecked: app.py\n")
    [e] = cli_events(rp, reviews.REFUSED_NOTE, s.id)
    assert e["note"] == "review refused kind=code reviewer=nu-code-reviewer independence=ok run=refused other=0"


def _done(rp, git):
    s = started(rp, git)
    to_verified(rp, git, s)
    merge(rp, git, s)
    move(rp, s.id, "Done")
    return artifacts.find(rp, s.id)


def test_v3_v5_the_release_gate_judges_a_done_storys_review_again(rp, git):
    s = _done(rp, git)
    gate.run(rp, release=True)
    [ind] = cli_events(rp, reviews.INDEPENDENT_NOTE, s.id)
    [bnd] = cli_events(rp, reviews.BOUND_NOTE, s.id)
    rv = status.reviews_for(rp, s.id)[-1].id
    tip = git(rp, "rev-parse", f"feature/{s.id}-s")
    assert ind["stage"] == bnd["stage"] == "12-release"
    assert ind["note"] == f"release review independent=yes review={rv} reviewer=nu-code-reviewer commit={tip}"
    assert bnd["note"] == f"release review bound=yes review={rv} reviewer=nu-code-reviewer commit={tip}"
    assert (counted("V3", ind), counted("V5", bnd), counted("V3", bnd), counted("V5", ind)) == \
        ("observed", "observed", None, None)
    gate.run(rp, release=True, check_only=True, story=s.id)          # `--check` reads; it writes nothing
    assert len(cli_events(rp, reviews.INDEPENDENT_NOTE, s.id)) == 1


def test_v3_a_reviewer_whose_seat_did_stage_10_work_afterwards_is_the_failure(rp, git):
    s = _done(rp, git)
    memory.log_event(rp, "10-implementation", "nu-code-reviewer", s.id, "ok")
    reviews.log_release_review(rp, s)
    [ind] = cli_events(rp, reviews.INDEPENDENT_NOTE, s.id)
    assert ind["outcome"] == "fail" and ind["note"].startswith("release review independent=no ")
    assert counted("V3", ind) == "failed"


@pytest.mark.reviewer_runs
def test_v5_a_review_bound_to_no_run_or_a_repo_that_binds_nothing_is_the_failure(rp, git):
    set_config(rp, reviewer_runs=False)                 # recorded while nothing bound the name
    s = _done(rp, git)
    reviews.log_release_review(rp, s)
    set_config(rp, reviewer_runs=True)
    reviews.log_release_review(rp, s)
    off, no = cli_events(rp, reviews.BOUND_NOTE, s.id)
    assert off["note"].startswith("release review bound=off ") and counted("V5", off) == "failed"
    assert no["note"].startswith("release review bound=no ") and no["outcome"] == "fail"
    assert counted("V5", no) == "failed"


def test_v3_a_done_story_without_a_stamped_review_is_no_opportunity(rp, git):
    s = _done(rp, git)
    for r in status.reviews_for(rp, s.id):
        r.path.write_text("\n".join(ln for ln in r.path.read_text().splitlines() if not ln.startswith("> **Kind:")) + "\n")
    reviews.log_release_review(rp, s)
    assert cli_events(rp, "release review ", s.id) == []


# ---------- S7: the gate's policy verdict ----------

def test_s7_the_gate_records_its_policy_verdict_on_a_change_only(repo, monkeypatch):
    cli.main(["--root", str(repo), "gate"])
    cli.main(["--root", str(repo), "gate"])
    [held] = cli_events(repo, gate.POLICY_NOTE)
    assert held["stage"] == "gate" and held["note"].startswith("policy check held problems=0 policy=")
    monkeypatch.setattr(profile, "policy_problems", lambda root: ["config.json is not the policy"])
    assert cli.main(["--root", str(repo), "gate"]) == 1                     # the answer is the gate's
    assert cli_events(repo, gate.POLICY_NOTE)[-1]["note"].startswith("policy check changed problems=1 ")
    monkeypatch.setattr(memory, "log_event", _broken_write)
    assert gate.record_policy(repo) is False


# ---------- `nu-sdlc log` cannot write any of them ----------

@pytest.mark.parametrize("note", [
    "acceptance check same ref=frozen checks=0000000000000000 frozen=same",
    "test guard ran findings=0",
    "tier check held required=autonomous actual=autonomous from=record",
    "tier lowering refused from=hard-gate to=autonomous by=nu-architect",
    "security checks complete=yes tier=hard-gate secrets=ran required=- ",
    "review refused kind=code reviewer=x independence=ok run=ok other=0",
    "release review independent=yes review=RV-X reviewer=x commit=none",
    "release review bound=yes review=RV-X reviewer=x commit=none",
    "policy check held problems=0 policy=000000000000",
])
@pytest.mark.parametrize("agent,stage", [("nu-developer", "11-verification"), ("nu-qa-reviewer", "12-release")])
def test_log_refuses_a_copy_of_each_record_under_any_name(repo, note, agent, stage):
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit, match="record the CLI writes at its own check"):
        log(repo, note, agent, stage)
    assert len(memory.read_events(repo)) == before
