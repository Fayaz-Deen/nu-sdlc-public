"""The registry's stage contracts as the CLI enforces them: which stages a request must run, how a
stage is skipped, the validated-plan gate, the Stage 06 ticket check, the Stage 01 depth, Stage 13
findings, route idempotency, the release lifecycle and the registry's own consistency."""
import json
import shutil
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, decisions, graph, interview, loop, memory, release, scan, stages, status

ROOT = Path(__file__).resolve().parents[2]
REG = loop.load_registry(Path("/nonexistent"))          # the bundled registry of this checkout
ALL_YES = ["--small", "yes", "--no-data-store", "yes", "--no-shared-contract", "yes",
           "--no-signin-payment-infra", "yes"]


# ---------- helpers ----------

def epic(root, origin=None):
    return artifacts.new_artifact(root, "epic", "E", fields={"Origin": origin} if origin else {}).id


def story(root, ep, **fields):
    return artifacts.new_artifact(root, "story", "S", fields={"Epic": ep, "Tier": "async-review", **fields},
                                  acs=[("It works", "shell true")]).id


def quick_epic(root):
    ep = epic(root, "quick")
    assert cli.main(["--root", str(root), "fit", ep, *ALL_YES, "--by", "nu-prd-creator"]) == 0
    return ep


def stage_section(lane, risk, adopted=False):
    """Run what is required or optional (except 00 and 13); skip the rest with the registry's reason."""
    out = {}
    for s in stages.contracts(REG):
        need, why = stages.requirement(REG, s, lane=lane, risk=set(risk), adopted=adopted)
        run = need == "required" or (need == "optional" and s not in ("00-adopt", "13-observe"))
        out[s] = {"run": run} if run else {"run": False, "reason": f"does not apply: {why}"}
    return out


def task(tid, cap, agent, deps=(), paths=None, tier="async-review", evidence=None):
    t = {"id": tid, "objective": tid, "capability": cap, "agent": agent, "depends_on": list(deps), "risk_tier": tier}
    if paths is not None:
        t["paths"] = paths
    if evidence is not None:
        t["evidence"] = evidence
    return t


def plan(lane, risk, tasks, tier="async-review"):
    for t in tasks:
        t["risk_tier"] = tier
    return {"objective": "o", "acceptance": ["a"], "risk": risk, "tasks": tasks, "stages": stage_section(lane, risk)}


def record(root, ep, p):
    return stages.record_plan(root, ep, p, artifacts.load_config(root)["sensitive_paths"], loop.load_seats(root))


def log(root, *args):
    return cli.main(["--root", str(root), "log", *args])


# ---------- stage contracts in the registry ----------

def test_every_stage_has_a_contract_and_a_trigger_including_stage_01():
    c = stages.contracts(REG)
    assert list(c) == [f"{n:02d}-{s}" for n, s in enumerate(
        ["adopt", "clarify", "brd", "prd", "frd", "architecture", "tickets", "design", "dependencies", "planning",
         "implementation", "verification", "release", "observe"])]
    assert all(v.get("mandatory") in stages.MANDATORY for v in c.values())
    assert REG["triggers"]["01-clarify"] == {"on_fail": "nu-interviewer", "max_retries": 1}
    assert loop.routing(Path("/nonexistent"), "01-clarify")["agent"] == "nu-interviewer"


def test_quick_and_hotfix_exemptions_are_one_set_of_origins_and_cover_the_interview_skips():
    assert set(loop._LANES) == set(interview.EXEMPT_ORIGINS) == set(artifacts.SHORT_PATH_ORIGINS)
    for lane in artifacts.SHORT_PATH_ORIGINS:
        skips = stages.lane_skips(REG, lane)
        assert set(interview.SKIPPED_BY_EXEMPT) <= skips and "01-clarify" in skips
        assert not skips & {"10-implementation", "11-verification", "12-release"}


def test_brd_prd_frd_are_distinct_contracts_that_trace_back():
    c = stages.contracts(REG)
    assert c["03-prd"]["traces_to"] == "02-brd" and c["04-frd"]["traces_to"] == "03-prd"
    assert len({tuple(c[s]["outputs"]) for s in ("02-brd", "03-prd", "04-frd")}) == 3
    assert "acceptance measures" in c["02-brd"]["outputs"] and "edge cases" in c["04-frd"]["outputs"]


def test_requirement_per_lane_and_risk():
    r = lambda s, lane="full", risk=(), adopted=False: stages.requirement(REG, s, lane=lane, risk=set(risk),
                                                                           adopted=adopted)[0]
    assert r("01-clarify") == "required" and r("01-clarify", "quick") == "not-applicable"
    assert r("02-brd") == "required" and r("02-brd", "hotfix") == "not-applicable"
    assert r("07-design") == "not-applicable" and r("07-design", risk=["ui"]) == "required"
    assert r("07-design", "quick", ["ui"]) == "required" and r("07-design", "hotfix", ["ui"]) == "not-applicable"
    assert r("08-dependencies", "hotfix") == "optional"          # the root-cause story runs 08 and 09
    assert r("08-dependencies", "quick") == "not-applicable" and r("08-dependencies") == "required"
    assert all(r(s, lane) == "required" for s in ("10-implementation", "11-verification", "12-release")
               for lane in ("full", "quick", "hotfix"))
    assert r("00-adopt") == "optional" and r("00-adopt", adopted=True) == "not-applicable"
    assert r("13-observe") == "optional"


# ---------- the stage plan ----------

def test_stage_plan_refuses_a_skipped_mandatory_stage_a_missing_reason_and_a_stage_that_does_not_apply():
    s = stage_section("full", [])
    assert stages.validate_stage_plan(REG, s, lane="full", risk=set(), adopted=False) == []
    bad = json.loads(json.dumps(s))
    bad["11-verification"] = {"run": False, "reason": "we are in a hurry today"}
    bad["01-clarify"] = {"run": False, "reason": "the request is obvious"}
    bad["13-observe"] = {"run": False}
    bad["07-design"] = {"run": True}
    bad["99-extra"] = {"run": True}
    del bad["08-dependencies"]
    errs = " | ".join(stages.validate_stage_plan(REG, bad, lane="full", risk=set(), adopted=False))
    for want in ("11-verification: required", "01-clarify: required", "13-observe: a skip needs a reason",
                 "07-design: does not apply", "'99-extra' is not a stage", "08-dependencies: missing"):
        assert want in errs
    assert "the plan has no `stages` section" in stages.validate_stage_plan(REG, None, lane="full", risk=set(),
                                                                            adopted=False)[0]


def test_adopt_runs_once_a_plan_that_runs_it_again_is_refused(repo):
    assert cli.main(["--root", str(repo), "adopt"]) == 0
    s = stage_section("full", [])
    s["00-adopt"] = {"run": True}
    errs = stages.validate_stage_plan(REG, s, lane="full", risk=set(), adopted=stages.adopted(repo))
    assert any("00-adopt: does not apply" in e and "already adopted" in e for e in errs)


# ---------- adaptive examples A to D: the CLI derives what must run ----------

def test_example_a_ui_fix_in_the_quick_lane(repo):
    ep = quick_epic(repo)
    tasks = [task("T1", "implement", "nu-frontend-engineer", paths=["web/Button.tsx"], evidence=["unit test"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    p = plan("quick", ["ui"], tasks, tier="autonomous")
    out = record(repo, ep, p)
    assert not out["ok"] and any("needs a accessibility task" in e for e in out["errors"])
    p["tasks"].append(task("T4", "accessibility", "nu-accessibility-engineer", ["T1"], tier="autonomous"))
    out = record(repo, ep, p)
    assert out["ok"] and out["recorded"] and out["lane"] == "quick", out["errors"]
    assert p["stages"]["07-design"]["run"] and not p["stages"]["09-planning"]["run"]


def test_example_b_backend_api_needs_the_api_contract_check(repo):
    ep = epic(repo)
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["api/orders.py"], evidence=["unit test"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    p = plan("full", ["public-api"], tasks)
    assert any("needs a api-contract task" in e for e in record(repo, ep, p)["errors"])
    p["tasks"].append(task("T4", "api-contract", "nu-api-contract-engineer", ["T1"]))
    out = record(repo, ep, p)
    assert out["ok"], out["errors"]
    assert out["min_tier"] == "async-review" and not p["stages"]["07-design"]["run"]


def test_example_c_database_migration_needs_the_database_engineer_and_rollback_analysis(repo):
    ep = epic(repo)
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["db/migrations/0042.sql"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    p = plan("full", ["database", "migration"], tasks)
    errs = " | ".join(record(repo, ep, p)["errors"])
    assert "no task is nu-database-engineer's" in errs and "needs a rollback-analysis task" in errs
    p["tasks"][0]["agent"] = "nu-database-engineer"
    p["tasks"].append(task("T4", "rollback-analysis", "nu-sre-engineer", ["T1"]))
    out = record(repo, ep, p)
    assert out["ok"], out["errors"]


def test_example_d_auth_vulnerability_hotfix_needs_threat_model_security_review_and_signoff(repo):
    ep = epic(repo, "hotfix")
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["src/auth/session.py"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    p = plan("hotfix", ["auth"], tasks, tier="async-review")
    errs = " | ".join(record(repo, ep, p)["errors"])
    for want in ("understates the risk; at least hard-gate", "no security review follows it",
                 "needs a threat-model task", "needs a signoff task"):
        assert want in errs
    p = plan("hotfix", ["auth"], tasks + [
        task("T0", "threat-model", "nu-security-architect"),
        task("T4", "security-review", "nu-appsec-engineer", ["T1"]),
        task("T5", "signoff", "human", ["T3", "T4"])], tier="hard-gate")
    out = record(repo, ep, p)
    assert out["ok"] and out["min_tier"] == "hard-gate", out["errors"]
    assert not p["stages"]["07-design"]["run"]          # the hotfix lane skips it even when asked


def test_an_invalid_graph_is_not_recorded(repo):
    ep = epic(repo)
    p = plan("full", ["ui"], [task("T1", "implement", "nu-frontend-engineer", ["T2"], paths=["a"], evidence=["t"]),
                              task("T2", "test", "nu-qa-automation-engineer", ["T1"])])
    out = record(repo, ep, p)
    assert not out["ok"] and not out["recorded"] and any("cycle" in e for e in out["errors"])
    assert stages.recorded_plan(repo, ep) is None


def test_replanning_reports_which_tasks_keep_their_evidence(repo):
    ep = epic(repo)
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["api/x.py"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    assert record(repo, ep, plan("full", ["tests"], tasks))["ok"]
    p2 = plan("full", ["tests"], json.loads(json.dumps(tasks)))
    p2["tasks"][1]["objective"] = "test the new edge case too"
    out = record(repo, ep, p2)
    assert out["replan"] == {"keep": ["T1"], "redo": ["T2", "T3"], "dropped": []}
    assert stages.recorded_plan(repo, ep) == p2


def test_graph_record_through_the_cli_and_a_tampered_copy_is_not_the_plan(repo, tmp_path):
    ep = epic(repo)
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["api/x.py"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan("full", ["tests"], tasks)))
    with pytest.raises(SystemExit, match="--record needs --epic"):
        cli.main(["--root", str(repo), "graph", str(f), "--record"])
    assert cli.main(["--root", str(repo), "graph", str(f), "--epic", ep, "--record"]) == 0
    assert stages.recorded_plan(repo, ep) is not None
    stored = repo / "nu-sdlc" / "plans" / f"{ep}.json"
    stored.write_text(stored.read_text().replace('"run": true', '"run": false', 1))
    assert stages.recorded_plan(repo, ep) is None


# ---------- skipping a stage ----------

def test_a_skip_needs_a_reason_and_is_refused_for_a_required_stage(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    with pytest.raises(SystemExit, match="needs --note"):
        log(repo, "07-design", "nu-architect", sid, "skipped")
    with pytest.raises(SystemExit, match="11-verification is required"):
        log(repo, "11-verification", "nu-qa-reviewer", sid, "skipped", "--note", "tests are slow today")
    with pytest.raises(SystemExit, match="01-clarify is required"):
        log(repo, "01-clarify", "nu-interviewer", ep, "skipped", "--note", "the request is clear enough")
    assert log(repo, "07-design", "nu-architect", sid, "skipped", "--note", "no UI surface: an API change") == 0
    last = memory.read_events(repo, stage="07-design", artifact_id=sid)[-1]
    assert last["outcome"] == "skipped" and "no UI surface" in last["note"]


def test_a_skip_of_a_stage_the_recorded_plan_runs_is_refused(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    tasks = [task("T1", "implement", "nu-frontend-engineer", paths=["web/a.tsx"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"]),
             task("T4", "accessibility", "nu-accessibility-engineer", ["T1"])]
    assert record(repo, ep, plan("full", ["ui"], tasks))["ok"]
    with pytest.raises(SystemExit, match="07-design is required"):
        log(repo, "07-design", "nu-architect", sid, "skipped", "--note", "the designer is away this week")


def test_a_skipped_stage_moves_the_story_on(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    s = artifacts.find(repo, sid)
    assert loop._resume_at(s, {"stage": "07-design", "outcome": "skipped", "note": "x"}) == "10-implementation"


# ---------- the validated-plan gate ----------

def test_stage_10_of_a_full_pipeline_story_waits_for_a_recorded_plan(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    with pytest.raises(SystemExit, match="no validated plan is recorded"):
        log(repo, "10-implementation", "nu-developer", sid, "started")
    with pytest.raises(SystemExit, match="no validated plan is recorded"):
        log(repo, "09-planning", "nu-architect", sid, "ok")
    tasks = [task("T1", "implement", "nu-backend-engineer", paths=["api/x.py"], evidence=["t"]),
             task("T2", "test", "nu-qa-automation-engineer", ["T1"]),
             task("T3", "code-review", "nu-code-reviewer", ["T2"])]
    assert record(repo, ep, plan("full", ["tests"], tasks))["ok"]
    assert log(repo, "09-planning", "nu-architect", sid, "ok") == 0
    assert log(repo, "10-implementation", "nu-developer", sid, "started") == 0


def test_the_plan_gate_does_not_apply_to_the_quick_lane_or_when_the_config_is_off(repo):
    sid = story(repo, quick_epic(repo))
    assert log(repo, "10-implementation", "nu-developer", sid, "started") == 0
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "stage_contracts": False}))
    sid2 = story(repo, epic(repo))
    assert log(repo, "10-implementation", "nu-developer", sid2, "started") == 0


def test_an_agent_cannot_forge_a_plan_record(repo):
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        log(repo, "09-planning", "nu-sdlc", epic(repo), "info", "--note", "plan recorded sha=" + "0" * 64 + " x")


# ---------- Stage 02-04 and 07 evidence; Stage 06 ticket check ----------

BRD = "# BRD: x\n\n## Problem\np\n\n## Target users / stakeholders\nu\n\n## Success metric\nm\n\n## Business rules drawn from `business-context/`\nR1: refunds within 30 days\n"
PRD = "# PRD: x\n\n## Acceptance criteria\na\n\n## Out of scope\no\n"


def interviewed(root):
    """An epic whose interview is closed: `02-brd ok` traces to 01-clarify, whose `ok` `interview close` writes."""
    ep = epic(root)
    for area in interview.AREAS:
        interview.record(root, ep, area, f"About {area}?", "yes")
    interview.human_turn(root)
    interview.confirm(root, ep, by="Fayaz")
    interview.close(root, ep)
    return ep


def test_a_document_stage_ok_names_its_evidence(repo):
    ep = epic(repo)
    with pytest.raises(SystemExit, match="names its evidence"):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok")
    with pytest.raises(SystemExit, match="names its evidence"):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "engagement_name=shop")


def test_the_evidence_document_must_exist_and_have_the_contract_sections(repo):
    ep = interviewed(repo)
    with pytest.raises(SystemExit, match="is not a file"):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/brd.md")
    (repo / "docs").mkdir()
    (repo / "docs" / "brd.md").write_text("# BRD: x\n\n## Problem\np\n")
    with pytest.raises(SystemExit, match="no heading for stakeholders, Success metric, Business rules"):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "engagement_name=shop doc=docs/brd.md")
    (repo / "docs" / "brd.md").write_text(BRD)
    assert log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "engagement_name=shop doc=docs/brd.md") == 0
    (repo / "docs" / "prd.md").write_text(PRD)
    assert log(repo, "03-prd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/prd.md") == 0
    (repo / "docs" / "frd.md").write_text("# FRD\n\n## Behaviour\nFR-1: a refund\n\n## Edge cases\ne\n")
    assert log(repo, "04-frd", "nu-prd-creator", ep, "ok", "--note", f"doc={repo / 'docs' / 'frd.md'}") == 0
    (repo / "docs" / "spec.md").write_text("# Spec\n\n## Components\nc\n")
    with pytest.raises(SystemExit, match="no heading for Visual direction"):
        log(repo, "07-design", "nu-ux-researcher", story(repo, ep), "ok", "--note", "stitch: used doc=docs/spec.md")


def test_traces_must_name_ids_the_requirement_documents_contain(repo):
    ep = interviewed(repo)
    (repo / "docs").mkdir()
    (repo / "docs" / "brd.md").write_text(BRD)
    (repo / "docs" / "prd.md").write_text(PRD)
    (repo / "docs" / "frd.md").write_text("# FRD\n\n## Behavior\nFR-1: a refund\n\n## Edge cases\ne\n")
    assert log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/brd.md") == 0
    assert log(repo, "03-prd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/prd.md") == 0
    assert log(repo, "04-frd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/frd.md") == 0
    sid = story(repo, ep, **{"Blast-Radius": "src/", "Traces": "FR-1, docs/frd.md#FR-9"})
    assert stages.ticket_problems(repo, ep) == [f"{sid}: Traces docs/frd.md#FR-9 not found in the epic's BRD, PRD or FRD"]
    artifacts.set_field(artifacts.find(repo, sid), "Traces", "docs/frd.md#FR-1, BRD#R1")
    assert stages.ticket_problems(repo, ep) == []


def test_a_requirement_document_cannot_skip_the_stage_it_traces_to(repo):
    """Attack (readiness R2): an agent writes the PRD or the FRD first, or the BRD on an open interview,
    each document with the right headings. Its `ok` traces to nothing, so it is refused until the
    stage before it has its own `ok`."""
    ep = epic(repo)
    (repo / "docs").mkdir()
    for name, text in (("brd", BRD), ("prd", PRD), ("frd", "# FRD\n\n## Behavior\nFR-1\n\n## Edge cases\ne\n")):
        (repo / "docs" / f"{name}.md").write_text(text)
    for stage, prior in (("04-frd", "03-prd"), ("03-prd", "02-brd"), ("02-brd", "01-clarify")):
        with pytest.raises(SystemExit, match=f"traces to {prior}"):
            log(repo, stage, "nu-prd-creator", ep, "ok", "--note", f"doc=docs/{stage[3:]}.md")
    log(repo, "01-clarify", "nu-interviewer", ep, "info", "--note", "01-clarify ok")      # a look-alike note is no `ok`
    with pytest.raises(SystemExit, match="traces to 01-clarify"):
        log(repo, "02-brd", "nu-prd-creator", ep, "ok", "--note", "doc=docs/brd.md")
    closed = interviewed(repo)
    for stage in ("02-brd", "03-prd", "04-frd"):
        assert log(repo, stage, "nu-prd-creator", closed, "ok", "--note", f"doc=docs/{stage[3:]}.md") == 0
    assert [e["stage"] for e in memory.read_events(repo, artifact_id=ep) if e["outcome"] == "ok"] == []


def test_ticket_check_refuses_missing_fields_cycles_and_open_decisions(repo):
    ep = epic(repo)
    a, b = story(repo, ep), story(repo, ep)
    artifacts.set_depends_on(repo, a, [b])
    artifacts.set_field(artifacts.find(repo, b), "Depends-On", a)      # a hand edit: `depends` refuses a cycle
    decisions.defer(repo, ep, "Which currency?", ["EUR", "USD"], asked_by="nu-prd-creator")
    with pytest.raises(SystemExit) as e:
        log(repo, "06-tickets", "nu-prd-creator", ep, "ok")
    msg = str(e.value)
    for want in ("no Blast-Radius", "no Traces", "dependency cycle", "open decision"):
        assert want in msg


def test_ticket_check_passes_when_every_story_is_traceable(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    assert stages.ticket_problems(repo, ep) != []
    assert cli.main(["--root", str(repo), "field", sid, "Blast-Radius", "src/"]) == 0
    assert cli.main(["--root", str(repo), "field", sid, "Traces", "FRD-1, docs/frd.md#R2"]) == 0
    assert stages.ticket_problems(repo, ep) == []
    assert log(repo, "06-tickets", "nu-prd-creator", ep, "ok") == 0


def test_ticket_check_finds_an_orphan_story_and_an_unknown_dependency(repo):
    ep = epic(repo)
    sid = story(repo, ep)
    orphan = story(repo, ep)
    artifacts.set_field(artifacts.find(repo, orphan), "Epic", "EP-NOPE")
    artifacts.set_field(artifacts.find(repo, sid), "Depends-On", "US-NOPE")
    probs = " | ".join(stages.ticket_problems(repo, ep))
    assert f"{orphan}: Epic EP-NOPE is not an epic" in probs and "Depends-On US-NOPE, which is not a story" in probs


# ---------- Stage 01 depth ----------

def _answer(repo, ep, areas):
    for area in areas:
        interview.record(repo, ep, area, f"What about {area}?", f"answer for {area}")
    interview.human_turn(repo)
    interview.confirm(repo, ep, by="Fayaz")


def test_minimal_depth_needs_a_fit_record_that_holds(repo):
    ep = epic(repo)
    with pytest.raises(SystemExit, match="minimal depth needs a fit record"):
        interview.set_depth(repo, ep, "minimal")
    assert cli.main(["--root", str(repo), "fit", ep, *ALL_YES, "--by", "nu-prd-creator"]) == 0
    st = interview.set_depth(repo, ep, "minimal")
    assert st["open"] == ["scope", "success", "out-of-scope"]
    _answer(repo, ep, st["open"])
    assert interview.close(repo, ep)["closed"] and interview.status(repo, ep) == "closed"
    assert "depth minimal" in memory.read_events(repo, stage="01-clarify", artifact_id=ep)[-1]["note"]


def test_targeted_depth_adds_data_and_security_when_the_fit_does_not_rule_them_out(repo):
    ep = epic(repo)
    st = interview.set_depth(repo, ep, "targeted")
    assert {"data", "security"} <= set(st["open"]) and "quality" not in st["open"]
    with pytest.raises(SystemExit, match="cannot close"):
        interview.close(repo, ep)


def test_integration_depth_does_not_let_a_file_cover_data(repo, tmp_path):
    ep = epic(repo)
    (repo / "business-context").mkdir()
    (repo / "business-context" / "shop.md").write_text("# shop\n")
    interview.set_depth(repo, ep, "integration")
    interview.cover(repo, ep, "data", "business-context/shop.md")
    assert interview.state(repo, ep)["areas"]["data"] == "open"
    interview.cover(repo, ep, "users", "business-context/shop.md")
    assert interview.state(repo, ep)["areas"]["users"].startswith("covered by")


def test_a_depth_change_needs_a_new_read_back(repo):
    ep = epic(repo)
    _answer(repo, ep, interview.AREAS)
    assert interview.state(repo, ep)["confirmed"]
    interview.set_depth(repo, ep, "integration")
    assert not interview.state(repo, ep)["confirmed"]


# ---------- Stage 13 ----------

def test_observe_names_a_severity_and_a_serious_finding_waits_for_a_human(repo):
    sid = story(repo, epic(repo))
    with pytest.raises(SystemExit, match="severity="):
        log(repo, "13-observe", "nu-sre-engineer", sid, "info", "--note", "latency is up")
    with pytest.raises(SystemExit, match="logged `deferred`"):
        log(repo, "13-observe", "nu-sre-engineer", sid, "info", "--note", "severity=critical p99 doubled")
    assert log(repo, "13-observe", "nu-sre-engineer", sid, "info", "--note", "severity=monitor p99 up 5%") == 0
    assert decisions.open_for(repo, sid) == []
    assert log(repo, "13-observe", "nu-sre-engineer", sid, "deferred", "--note", "severity=remediation errors") == 0
    [d] = decisions.open_for(repo, sid)
    assert artifacts.load_all(repo, "epic").__len__() == 1      # no epic was opened
    with pytest.raises(SystemExit, match="stays with a human"):
        decisions.decide(repo, d["id"], "no action", basis="business-context/x.md", reason="r", by="nu-decision-maker")


# ---------- recovery: idempotent route ----------

def test_a_duplicate_route_with_the_same_key_counts_once(repo):
    sid = story(repo, epic(repo))
    first = loop.route_failure(repo, "10-implementation", sid, note="tests fail", key="run-7")
    again = loop.route_failure(repo, "10-implementation", sid, note="tests fail", key="run-7")
    assert first["attempt"] == 1 and again["action"] == "duplicate"
    second = loop.route_failure(repo, "10-implementation", sid, note="tests fail", key="run-8")
    assert second["attempt"] == 2
    with pytest.raises(SystemExit, match="--key is"):
        loop.route_failure(repo, "10-implementation", sid, key="bad key!")


def test_a_stage_01_failure_routes_to_the_interviewer(repo):
    ep = epic(repo)
    out = loop.route_failure(repo, "01-clarify", ep, note="the read-back was refused")
    assert out["action"] == "retry" and out["agent"] == "nu-interviewer"
    out = loop.route_failure(repo, "01-clarify", ep, note="refused again")
    assert out["action"] == "exhausted"


# ---------- release lifecycle ----------

def test_release_lifecycle_from_evidence(repo, monkeypatch):
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_NOT_READY"
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASE_READY)
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_READY"
    tip = release.base_tip(repo)[1]
    memory.log_event(repo, "12-release", "nu-release-agent", "", "started", note=f"deploy started commit={tip}")
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_IN_PROGRESS"
    memory.log_event(repo, "12-release", "nu-release-agent", "", "fail", note=f"deploy failed commit={tip}")
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_FAILED"
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASED)
    assert release.lifecycle(repo)["lifecycle"] == "RELEASED"
    monkeypatch.setattr(release, "rolled_back", lambda root, t: t == tip)
    assert release.lifecycle(repo)["lifecycle"] == "ROLLED_BACK"
    assert set(stages.contracts(REG)["12-release"]["lifecycle"]) == set(release.LIFECYCLE)


def test_rollback_needs_a_recorded_release_and_is_human_only(repo):
    with pytest.raises(SystemExit, match="no recorded release"):
        release.rollback(repo, "v1")
    from nu_sdlc import human
    from nu_sdlc._hooks import block_handwritten_state as guard
    assert "release rollback" in human.HUMAN_ONLY
    assert guard._HUMAN_ONLY_CLI.search("nu-sdlc release " + "rollback --tag v1")
    assert human.human_record("12-release", "info", "release rolled back v1 commit=" + "a" * 40, "")[1] == "release-rollback"


def test_an_agent_cannot_log_a_rollback(repo):
    with pytest.raises(SystemExit, match="human-only record"):
        log(repo, "12-release", "nu-release-agent", "", "info", "--note", "release rolled back v1 commit=" + "a" * 40)


# ---------- the registry checks itself ----------

@pytest.fixture
def checkout(tmp_path):
    (tmp_path / "agents" / "_contracts").mkdir(parents=True)
    for p in (ROOT / "agents").glob("nu-*.md"):
        shutil.copy(p, tmp_path / "agents" / p.name)
    shutil.copy(ROOT / scan._REGISTRY, tmp_path / scan._REGISTRY)
    return tmp_path


def _edit(root, fn):
    p = root / scan._REGISTRY
    reg = json.loads(p.read_text())
    fn(reg)
    p.write_text(json.dumps(reg))


def test_registry_check_passes_on_this_checkout(checkout):
    assert scan.check_registry(checkout) == []
    assert len(list((checkout / "agents").glob("nu-*.md"))) == 42 and len(REG["seats"]) == 5


@pytest.mark.parametrize("change, want", [
    (lambda r: r["specialist_routing"]["11-verification"].append("nu-ghost-engineer"), "names nu-ghost-engineer"),
    (lambda r: r["triggers"].pop("01-clarify"), "stage 01-clarify has no trigger"),
    (lambda r: r["triggers"]["10-implementation"].update(max_retries=50), "max_retries 50"),
    (lambda r: r["triggers"]["09-planning"].update(reassess="nu-tech-lead"), "needs max_retries 2 or more"),
    (lambda r: r["triggers"]["10-implementation"].update(escalate_model="Opus 5!"), "escalate_model 'Opus 5!'"),
    (lambda r: r["triggers"]["10-implementation"].update(escalate_model=3), "escalate_model 3"),
    (lambda r: r["seats"]["QA"].append("nu-developer"), "nu-developer sits in 2 seats"),
    (lambda r: r["seats"]["QA"].remove("nu-code-reviewer"), "nu-code-reviewer sits in 0 seats"),
    (lambda r: r["stages"][7].pop("contract"), "stage 07-design has no contract"),
    (lambda r: r["workflows"]["quick"]["skips"].append("15-party"), "skips '15-party'"),
    (lambda r: r["triggers"].update({"ship-it": {"on_fail": "nu-developer"}}), "trigger 'ship-it' names no stage"),
    (lambda r: r["specialist_routing"].update({"14-x": []}), "specialist_routing '14-x' is not a stage"),
])
def test_registry_check_finds_each_inconsistency(checkout, change, want):
    _edit(checkout, change)
    assert any(want in e for e in scan.check_registry(checkout)), scan.check_registry(checkout)


def test_review_independence_a_self_review_is_refused_by_the_graph():
    p = {"objective": "o", "acceptance": ["a"], "risk": ["tests"], "tasks": [
        task("T1", "implement", "nu-code-reviewer", paths=["a"], evidence=["t"], tier="autonomous"),
        task("T2", "test", "nu-qa-automation-engineer", ["T1"], tier="autonomous"),
        task("T3", "code-review", "nu-code-reviewer", ["T2"], tier="autonomous")]}
    errs = " | ".join(graph.validate(p, sensitive_paths=[], seats=REG["seats"])["errors"])
    assert "cannot take implement" in errs and "would review its own work" in errs
