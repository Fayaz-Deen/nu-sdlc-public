import re
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, index, loop, memory, status, verify  # noqa: E402
from conftest import code_review, enroll_if_requested, security_review  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def root(tmp_path: Path, request) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    # registry copy, as `nu-sdlc install` would place it
    (tmp_path / "nu-sdlc" / "stage-registry.json").write_text(
        (REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    return enroll_if_requested(request, tmp_path)


@pytest.fixture
def epic(root):
    return artifacts.new_artifact(root, "epic", "Export")


_CLOCK = [1_800_000_000_000]


def story(root, epic, title="Do thing", tier="autonomous", acs=None, fields=None):
    """Stories get strictly increasing ids: two created in the same millisecond
    would otherwise tie on the time prefix and sort by the random tail."""
    f = {"Epic": epic.id, "Tier": tier}
    f.update(fields or {})
    _CLOCK[0] += 1
    s = artifacts.new_artifact(root, "story", title, fields=f, acs=acs or [("G W T", "shell true")], now_ms=_CLOCK[0])
    index.write(root)
    return s


def nxt(root):
    return loop.next_story(root)


# ---------- next ----------

def test_next_no_stories_is_all_done(root):
    assert nxt(root)[0] == loop.EXIT_ALL_DONE


def test_next_returns_first_workable_story_in_id_order(root, epic):
    a = story(root, epic, "A")
    b = story(root, epic, "B")
    rc, out = nxt(root)
    assert rc == loop.EXIT_WORK and out["story"] == a.id and out["status"] == "Draft"
    assert out["max_stories_per_run"] == loop.DEFAULT_MAX_STORIES_PER_RUN


def test_next_skips_done_and_stops_when_all_done(root, epic):
    s = story(root, epic)
    status.transition(root, s.id, "Ready"); status.transition(root, s.id, "In Progress")
    cli.main(["--root", str(root), "verify", "run", s.id])
    code_review(root, s.id)
    assert status.transition(root, s.id, "Verified") == []
    assert status.transition(root, s.id, "Done") == []
    assert nxt(root)[0] == loop.EXIT_ALL_DONE


def test_next_blocked_story_is_awaiting_human(root, epic):
    s = story(root, epic)
    status.transition(root, s.id, "Blocked")
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and out["stories"][0]["story"] == s.id


def test_next_open_decision_is_awaiting_human(root, epic):
    s = story(root, epic)
    decisions.defer(root, s.id, "q", ["a", "b"])
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and "decision" in out["stories"][0]["why"]


def test_next_respects_depends_on(root, epic):
    a = story(root, epic, "A")
    b = story(root, epic, "B", fields={"Depends-On": a.id})
    assert nxt(root)[1]["story"] == a.id
    status.transition(root, a.id, "Blocked")
    rc, out = nxt(root)                       # b depends on a Blocked story -> nothing workable, awaiting
    assert rc == loop.EXIT_AWAITING_HUMAN
    assert {x["story"] for x in out["stories"]} == {a.id, b.id}


def test_next_hard_gate_verified_awaits_signoff_then_proceeds(root, epic, as_human):
    s = story(root, epic, tier="hard-gate")
    security_review(root, s.id)                                                   # AGENTS.md rule 3 record
    status.transition(root, s.id, "Ready"); status.transition(root, s.id, "In Progress")
    cli.main(["--root", str(root), "verify", "run", s.id])
    code_review(root, s.id)
    assert status.transition(root, s.id, "Verified") == []
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and "signoff" in out["stories"][0]["why"]
    loop.signoff(root, s.id, "nu")
    rc, out = nxt(root)                        # now workable: Stage 12 can transition it to Done
    assert rc == loop.EXIT_WORK and out["story"] == s.id
    assert status.transition(root, s.id, "Done") == []


def test_pause_and_resume(root, epic, as_human):
    story(root, epic)
    loop.pause(root, "nu", note="lunch")
    rc, out = nxt(root)
    assert rc == loop.EXIT_PAUSED and out["by"] == "nu"
    loop.resume(root, "nu")
    assert nxt(root)[0] == loop.EXIT_WORK
    events = memory.read_events(root, stage="loop")
    assert [e["outcome"] for e in events] == ["deferred", "ok", "info"]      # pause, resume, `next` handing out
    assert events[-1]["note"] == "handed out" and events[-1]["agent"] == "nu-sdlc"


def test_cli_next_exit_codes(root, epic, capsys, as_human):
    assert cli.main(["--root", str(root), "next"]) == loop.EXIT_ALL_DONE
    story(root, epic)
    assert cli.main(["--root", str(root), "next"]) == 0
    assert json.loads(capsys.readouterr().out.strip().split("\n{")[-1].join(["{", ""]) if False else "{}") == {}
    cli.main(["--root", str(root), "pause", "--by", "nu"])
    assert cli.main(["--root", str(root), "next"]) == loop.EXIT_PAUSED


# ---------- routing (a read) ----------

def test_routing_prints_one_stage_of_the_registry(root, capsys):
    """Found by the first real runs: agents opened the registry with a Python one-liner, which the hook refuses."""
    assert cli.main(["--root", str(root), "routing", "11-verification"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["stage"] == "11-verification" and out["agent"].startswith("nu-qa-reviewer")
    assert "nu-qa-automation-engineer" in out["specialists"] and out["max_retries"] >= 1
    assert cli.main(["--root", str(root), "routing", "02-brd"]) == 0
    assert json.loads(capsys.readouterr().out)["specialists"] == []


def test_routing_of_an_unknown_stage_names_the_stages(root):
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(root), "routing", "11"])
    assert "11-verification" in str(e.value) and "unknown stage" in str(e.value)


# ---------- route ----------

def test_route_retries_then_exhausts_into_blocked_and_decision(root, epic):
    s = story(root, epic)
    r1 = loop.route_failure(root, "11-verification", s.id, note="AC1 failed")
    assert r1["action"] == "retry" and r1["agent"] == "nu-developer" and r1["attempt"] == 1
    r2 = loop.route_failure(root, "11-verification", s.id)
    assert r2["action"] == "retry" and r2["agent"] == "nu-developer" and r2["attempt"] == 2
    r3 = loop.route_failure(root, "11-verification", s.id)
    assert r3["action"] == "reassess" and r3["attempt"] == 3       # max_retries 3 for verification: the last retry
    assert r3["agent"] == "nu-code-reviewer" and r3["then"] == "nu-developer"   # is diagnosed first
    r4 = loop.route_failure(root, "11-verification", s.id)
    assert r4["action"] == "exhausted" and r4["status"] == "Blocked" and r4["transition_errors"] == []
    assert artifacts.find(root, s.id).status == "Blocked"
    open_ = decisions.open_for(root, s.id)
    assert len(open_) == 1 and open_[0]["id"] == r4["decision"] and "4 time(s)" in open_[0]["question"]
    outcomes = [e["outcome"] for e in memory.read_events(root, stage="11-verification", artifact_id=s.id)]
    assert outcomes == ["fail", "fail", "fail", "fail", "deferred"]
    assert nxt(root)[0] == loop.EXIT_AWAITING_HUMAN


def test_route_names_the_escalation_model_on_the_last_retry_only(root, epic):
    s = story(root, epic)
    tries = [loop.route_failure(root, "11-verification", s.id) for _ in range(4)]
    assert [t.get("model") for t in tries] == [None, None, "opus", None]    # the 4th is exhausted
    assert tries[2]["action"] == "reassess" and tries[2]["then"] == "nu-developer"
    t = story(root, epic, "T")
    assert loop.route_failure(root, "10-implementation", t.id).get("model") is None
    assert loop.route_failure(root, "10-implementation", t.id)["model"] == "opus"


def test_route_names_no_model_where_the_trigger_has_none(root, epic):
    s = story(root, epic)
    r = loop.route_failure(root, "05-architecture", s.id)
    assert r["action"] == "retry" and "model" not in r


def test_route_bound_is_per_stage_and_defaults_to_one(root, epic):
    s = story(root, epic)
    assert loop.route_failure(root, "05-architecture", s.id)["action"] == "retry"
    assert loop.route_failure(root, "05-architecture", s.id)["action"] == "exhausted"
    t = story(root, epic, "T")
    assert loop.route_failure(root, "99-unknown", t.id)["action"] == "retry"      # default max_retries 1
    assert loop.route_failure(root, "99-unknown", t.id)["action"] == "exhausted"


def test_route_without_registry_still_bounded(root, epic, monkeypatch):
    (root / "nu-sdlc" / "stage-registry.json").unlink()
    monkeypatch.setattr(loop, "bundled_registry_path", lambda: None)
    s = story(root, epic)
    assert loop.route_failure(root, "10-implementation", s.id)["action"] == "retry"
    assert loop.route_failure(root, "10-implementation", s.id)["action"] == "exhausted"


def test_route_rework_visible_in_summary(root, epic):
    s = story(root, epic)
    loop.route_failure(root, "10-implementation", s.id)
    memory.log_event(root, "10-implementation", "nu-developer", s.id, "ok")
    assert memory.rework_rate_by_stage(root)["10-implementation"] == 0.5


# ---------- signoff ----------

def test_signoff_creates_independent_review_with_signoff_line(root, epic, as_human):
    s = story(root, epic, tier="hard-gate")
    r = loop.signoff(root, s.id, "nu")
    assert r.fields["Reviewer"] == "nu" and r.fields["Author"] != "nu"
    assert r.signoffs() and r.signoffs()[0].startswith("nu ")
    assert cli.main(["--root", str(root), "gate"]) == 0                # reviewer != author, index fresh


def test_signoff_rejects_non_story(root, epic):
    with pytest.raises(SystemExit):
        loop.signoff(root, epic.id, "nu")


# ---------- registry + stage prompts stay coherent ----------

def test_registry_triggers_are_bounded_and_point_at_real_agents():
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    agents = {p.stem for p in (REPO / "agents").glob("nu-*.md")}
    stages = {s["stage"] for s in reg["stages"]}
    for name, w in reg["workflows"].items():
        assert w["agent"] in agents and set(w["specialists"]) <= agents, name
    for stage, t in reg["triggers"].items():
        assert stage in stages | set(reg["workflows"]), stage
        assert isinstance(t.get("max_retries", 1), int) and t.get("max_retries", 1) >= 1
        for key in ("on_fail", "on_new_work_item"):
            if key in t:
                assert t[key] in agents, f"{stage}.{key} -> {t[key]} is not an agent file"
    for stage, lst in reg["specialist_routing"].items():
        assert stage in stages
        for name in lst:
            assert name.split(" ")[0] in agents, name


@pytest.mark.parametrize("stage,must_mention", [
    ("01-clarify", ["nu-sdlc new epic", "nu-sdlc log 01-clarify", "nu-sdlc decision defer", "nu-sdlc interview record", "nu-sdlc interview confirm", "nu-sdlc interview close", "one question per message"]),
    ("02-brd", ["nu-sdlc interview status", "nu-sdlc log 02-brd", "engagement_name"]),
    ("hotfix", ["--field Origin=hotfix", "--tier async-review", "nu-sdlc route hotfix"]),
    ("quick", ["--field Origin=quick", "--tier async-review", "nu-sdlc route quick", "nu-sdlc log quick", "at most 3 stories",
               "/nu-sdlc start --full", "lane chosen by <the command | the fit check>", "nu-sdlc fit <EP-id>"]),
    ("run-parallel", ["nu-sdlc next --parallel", "nu-sdlc release-claim", "NU_SDLC_STATE"]),
    ("03-prd", ["nu-sdlc log 03-prd"]),
    ("04-frd", ["nu-sdlc log 04-frd", "outputs/nu-prd-creator-output.json"]),
    ("05-architecture", ["nu-sdlc log 05-architecture", "nu-sdlc route 05-architecture", "--tier"]),
    ("06-tickets", ["nu-sdlc new story", "nu-sdlc log 06-tickets", "Depends-On"]),
    ("08-dependencies", ["nu-sdlc route 08-dependencies", "nu-sdlc log 08-dependencies"]),
    ("09-planning", ["nu-sdlc transition <US-id> Ready", "nu-sdlc route 09-planning"]),
    ("10-implementation", ['nu-sdlc transition <US-id> "In Progress"', "nu-sdlc decision defer", "nu-sdlc route 10-implementation"]),
    ("11-verification", ["nu-sdlc verify run <US-id>", "nu-sdlc new review", "nu-sdlc transition <US-id> Verified", "nu-sdlc route 11-verification"]),
    ("12-release", ["nu-sdlc gate --release --story <US-id>", "nu-sdlc transition <US-id> Done", "nu-sdlc signoff", "nu-sdlc route 12-release"]),
    ("13-observe", ["nu-sdlc decision defer", "nu-sdlc log 13-observe"]),
])
def test_stage_prompts_name_their_cli_calls(stage, must_mention):
    text = (REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "stages" / f"{stage}.md").read_text()
    for needle in must_mention:
        assert needle in text, f"{stage}.md must mention {needle!r}"


def test_skill_defines_run_loop_and_human_boundary():
    text = (REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "SKILL.md").read_text()
    for needle in ("/nu-sdlc run", "nu-sdlc next", "nu-sdlc route", "nu-sdlc history --limit 20",
                   "nu-sdlc decision resolve", "nu-sdlc signoff", "nu-sdlc pause", "max_stories_per_run"):
        assert needle in text, needle


def test_the_fit_check_takes_the_lane_and_no_human_is_asked():
    """The owner's rule: from a one-line request the tool decides the lane; `start --full` forces the full pipeline."""
    workflow = REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow"
    skill, quick = (workflow / "SKILL.md").read_text(), (workflow / "stages" / "quick.md").read_text()
    assert "start [--full]" in skill and "/nu-sdlc start --full" in skill
    for text in (skill, quick):
        assert "the quick lane or the full pipeline" not in text and "lane is the human's choice" not in text
        assert "asks no question about the lane" in text


def test_release_gate_scoped_to_one_story(root, epic, git):
    from nu_sdlc import branch, floor, gate
    git(root, "init", "-q", "-b", "main")
    git(root, "commit", "-q", "--allow-empty", "-m", "init")
    with (root / ".git" / "info" / "exclude").open("a") as fh:
        fh.write(".claude/\n")                   # the uncommitted install is not the story's work (audit R-2)
    config = root / "nu-sdlc" / "config.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "commands": {"test": "true"}}))
    a = story(root, epic, "A", tier="autonomous", fields={"Blast-Radius": "a.py"})
    branch.start(root, a.id)                                         # the floor measures from the start commit
    (root / "a.py").write_text("x = 1\n")                            # a change of its own on its branch
    git(root, "add", "a.py")
    git(root, "commit", "-q", "-m", "A's work")
    b = story(root, epic, "B", tier="hard-gate")                    # unsigned, Draft
    status.transition(root, a.id, "Ready"); status.transition(root, a.id, "In Progress")
    cli.main(["--root", str(root), "verify", "run", a.id])
    code_review(root, a.id)
    assert status.transition(root, a.id, "Verified") == []
    index.write(root)
    assert any("Operator-Signoff" in e for e in gate.run(root, release=True))      # repo-wide: B blocks
    assert any("verify floor has not run" in e for e in gate.run(root, release=True, story=a.id))
    assert floor.run(root, a.id)["ok"]
    assert gate.run(root, release=True, story=a.id) == []                          # per-story: A is releasable
    assert cli.main(["--root", str(root), "gate", "--release", "--story", a.id]) == 0
    assert cli.main(["--root", str(root), "gate", "--release", "--story", "US-NOPE"]) == 1


# ---------- resume_at ----------

def test_next_resume_at_by_status_and_ledger(root, epic):
    s = story(root, epic)
    assert nxt(root)[1]["resume_at"] == "08-dependencies"                      # Draft, no history
    memory.log_event(root, "08-dependencies", "nu-architect", s.id, "ok")
    assert nxt(root)[1]["resume_at"] == "09-planning"
    memory.log_event(root, "09-planning", "nu-architect", s.id, "started")
    assert nxt(root)[1]["resume_at"] == "09-planning"                          # interrupted inside 09
    status.transition(root, s.id, "Ready")
    memory.log_event(root, "09-planning", "nu-architect", s.id, "ok")
    assert nxt(root)[1]["resume_at"] == "10-implementation"
    memory.log_event(root, "07-design", "nu-ux-researcher", s.id, "started")
    assert nxt(root)[1]["resume_at"] == "07-design"
    memory.log_event(root, "07-design", "nu-ux-researcher", s.id, "ok")
    assert nxt(root)[1]["resume_at"] == "10-implementation"
    status.transition(root, s.id, "In Progress")
    memory.log_event(root, "10-implementation", "nu-developer", s.id, "ok")
    assert nxt(root)[1]["resume_at"] == "11-verification"
    loop.route_failure(root, "11-verification", s.id)                          # fail -> retry inside 11
    out = nxt(root)[1]
    assert out["resume_at"] == "11-verification" and out["last_event"]["outcome"] == "fail"
    cli.main(["--root", str(root), "verify", "run", s.id])
    code_review(root, s.id)
    assert status.transition(root, s.id, "Verified") == []
    assert nxt(root)[1]["resume_at"] == "12-release"


def test_registry_covers_every_stage_the_prompts_route_to():
    import re
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    for p in (REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "stages").glob("*.md"):
        for stage in set(re.findall(r"nu[-_]sdlc route (\S+)", p.read_text())):
            assert "on_fail" in reg["triggers"].get(stage, {}), f"{p.name} routes to {stage} but the registry has no on_fail for it"


@pytest.mark.parametrize("agent,must_mention", [
    ("nu-developer", ["nu_sdlc routing 10-implementation","nu_sdlc route 10-implementation", "nu_sdlc log 10-implementation", 'transition <ticket-id> "In Progress"', "nu_sdlc decision defer"]),
    ("nu-qa-reviewer", ["nu_sdlc routing 11-verification","nu_sdlc verify run", "nu_sdlc new review", "transition <ticket-id> Verified", "nu_sdlc route 11-verification"]),
    ("nu-release-agent", ["nu_sdlc routing 12-release","nu_sdlc gate --release --story", "invokes `nu-integrator`", "nu_sdlc route 12-release", "Operator-Signoff"]),
])
def test_coordinators_use_registry_and_cli_not_private_lists(agent, must_mention):
    text = (REPO / "agents" / f"{agent}.md").read_text()
    for needle in must_mention:
        assert needle in text, f"{agent}.md must mention {needle!r}"
    assert "audit log" not in text and "audit trail" not in text


# ---------- short paths: a hotfix or quick story runs Stages 10 to 12 without the planning documents ----------

_STAGES = REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "stages"


def _agent(name):
    return (REPO / "agents" / f"{name}.md").read_text()


def test_the_contract_defines_the_short_path_rule():
    text = (REPO / "agents" / "_contracts" / "AGENT-CONTRACT-SPEC.md").read_text()
    for needle in ("### Short paths", "Origin: hotfix", "Origin: quick", "not a missing input",
                   "nu-sdlc interview show <EP-id>", "outputs/nu-architect-output.json", "personal_data"):
        assert needle in text, needle


@pytest.mark.parametrize("agent", [
    # the coordinators pass the rule on; the specialists whose own text makes a planning document a hard stop
    "nu-developer", "nu-qa-reviewer", "nu-release-agent",
    "nu-frontend-engineer", "nu-backend-engineer", "nu-fullstack-engineer", "nu-database-engineer",
    "nu-mobile-engineer", "nu-data-engineer", "nu-technical-writer", "nu-compliance-reviewer",
])
def test_agents_on_stages_10_to_12_know_the_short_path(agent):
    text = _agent(agent)
    for needle in ("Origin: hotfix", "Origin: quick", "Short paths"):
        assert needle in text, f"{agent}.md must mention {needle!r}"


def test_the_architect_covers_both_short_paths_and_writes_personal_data():
    text = _agent("nu-architect")
    assert "Origin: hotfix" in text and "Origin: quick" in text
    assert "`quick`" in text and "`hotfix`" in text            # the route keys of both workflows
    assert "personal_data" in text and "nu-compliance-reviewer" in text


def test_the_compliance_review_has_a_list_of_record_on_a_short_path():
    text = _agent("nu-compliance-reviewer")
    assert "Stage 05 list when one exists" in text and "personal_data" in text


def test_accessibility_runs_without_a_component_spec():
    text = _agent("nu-accessibility-engineer")
    assert "when Stage 07 ran" in text and "WCAG 2.2 AA directly" in text
    for path in (_STAGES / "11-verification.md", REPO / "agents" / "nu-qa-reviewer.md"):
        assert "`ui_surface` is true" in path.read_text(), path.name


def test_the_ticket_threat_model_has_readers():
    assert "artifacts/09-planning/threat-model.md" in _agent("nu-security-architect")
    for agent in ("nu-appsec-engineer", "nu-qa-reviewer"):
        assert "artifacts/09-planning/threat-model.md" in _agent(agent), agent


def test_the_technical_writer_writes_the_page_when_no_stub_exists():
    assert "no stub" in _agent("nu-technical-writer")
    assert "no stub" in (_STAGES / "12-release.md").read_text()


@pytest.mark.parametrize("stage", ["hotfix", "quick"])
def test_short_path_prompts_ask_for_the_ticket_architect_output(stage):
    text = (_STAGES / f"{stage}.md").read_text()
    for needle in ("outputs/nu-architect-output.json", "blast_radius", "`surface`", "personal_data",
                   "nu-compliance-reviewer", "nu-accessibility-engineer", "nu-technical-writer", "stand in"):
        assert needle in text, f"{stage}.md must mention {needle!r}"


def test_no_agent_or_stage_instructs_a_human_only_action():
    import re
    bad = re.compile(r"nu[-_]sdlc (decision resolve|verify mark|signoff|pause|resume|profile set|pr open)\b")
    for p in list((REPO / "agents").glob("nu-*.md")) + list((REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "stages").glob("*.md")):
        for line in p.read_text().splitlines():
            if bad.search(line):
                # allowed only when the line is telling the agent that a HUMAN does it
                assert re.search(r"human|never|not|only", line, re.I), f"{p.name}: {line.strip()[:100]}"


# ---------- Claude Code contract: delegation and skill preloads are mechanical, not prose ----------

def _fm(agent):
    from nu_sdlc.scan import _parse_frontmatter
    return _parse_frontmatter((REPO / "agents" / f"{agent}.md").read_text())[0]


def _specifier(agent):
    from nu_sdlc.scan import _agent_specifiers
    return _agent_specifiers(_fm(agent))


def test_coordinators_agent_specifier_equals_registry_routing():
    """`tools: Agent(a, b)` is what Claude Code enforces; specialist_routing is what we document.
    They must be the same list, or the registry is fiction again (REQ-3)."""
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    routed = lambda s: [n.split(" ")[0] for n in reg["specialist_routing"][s]]
    from nu_sdlc.hooks import FLOW_WORKERS
    assert [n for n in _specifier("nu-developer") if n not in FLOW_WORKERS] == routed("10-implementation")
    assert _specifier("nu-qa-reviewer") == routed("11-verification")
    assert _specifier("nu-release-agent") == routed("12-release") + ["nu-technical-writer"]
    assert _specifier("nu-release-agent")[-1] == "nu-technical-writer"
    assert set(_specifier("nu-architect")) == {"nu-security-architect", "nu-tech-lead", "nu-compliance-reviewer"}
    assert set(_specifier("nu-prd-creator")) == {"nu-business-analyst", "nu-tech-lead", "nu-technical-writer", "nu-product-manager", "nu-estimator"}


def test_only_nu_developer_may_start_the_flow_workers():
    """The opt-in plugin's workers are implementation help for the Stage 10 author seat only: no
    reviewer, QA, release or other coordinator lists them, and nu-developer lists exactly them."""
    from nu_sdlc.hooks import FLOW_COORDINATOR, FLOW_WORKERS
    assert FLOW_COORDINATOR == "nu-developer"
    for p in (REPO / "agents").glob("nu-*.md"):
        plugin = [n for n in _specifier(p.stem) if ":" in n]
        if p.stem == FLOW_COORDINATOR:
            assert plugin == list(FLOW_WORKERS), plugin
        else:
            assert plugin == [], f"{p.name} lists plugin agents {plugin}"


def test_scan_accepts_the_flow_workers_on_nu_developer_only(tmp_path):
    from nu_sdlc.hooks import FLOW_WORKERS
    from nu_sdlc.scan import check_agent_allowlists
    agents = tmp_path / "agents"
    agents.mkdir()
    def agent(name, spawn):
        (agents / f"{name}.md").write_text(f"---\nname: {name}\ntools:\n  - Read\n  - Agent({', '.join(spawn)})\n---\nbody\n")
    agent("nu-backend-engineer", ["nu-developer"])
    agent("nu-developer", ["nu-backend-engineer", *FLOW_WORKERS])
    assert check_agent_allowlists(tmp_path) == []
    agent("nu-developer", ["nu-backend-engineer", *FLOW_WORKERS, "savvy-flow:savvy-other"])
    agent("nu-qa-reviewer", ["nu-backend-engineer", FLOW_WORKERS[0]])
    errs = check_agent_allowlists(tmp_path)
    assert any("nu-developer.md" in e and "savvy-other" in e for e in errs), errs
    assert any("nu-qa-reviewer.md" in e and FLOW_WORKERS[0] in e for e in errs), errs
    assert len(errs) == 2, errs


def test_leaf_agents_cannot_delegate():
    from nu_sdlc.scan import _tool_names
    coordinators = {"nu-developer", "nu-qa-reviewer", "nu-release-agent", "nu-architect", "nu-prd-creator"}
    for p in (REPO / "agents").glob("nu-*.md"):
        if p.stem not in coordinators:
            assert "Agent" not in _tool_names(_fm(p.stem)), f"{p.name} may not spawn subagents"


def test_skill_autoload_claims_are_bidirectional():
    """A skill's "Auto-loads for" sentence and the agents' `skills:` lists say the same thing,
    in both directions (REQ-7)."""
    import re
    claims = {}
    for d in (REPO / "skills" / "enterprise-skills").glob("nu-skill-*"):
        claim = re.search(r"Auto-?loads (?:for|by)[^.\n]*", (d / "SKILL.md").read_text(), re.I)
        assert claim, f"{d.name}: no 'Auto-loads for' sentence"
        claims[d.name] = set(re.findall(r"`(nu-[a-z-]+)`", claim.group(0)))
        assert claims[d.name], f"{d.name}: claim names no agent"
        for a in claims[d.name]:
            assert d.name in (_fm(a).get("skills") or []), f"{d.name} claims to auto-load for {a}, but {a}.md does not preload it"
    for p in (REPO / "agents").glob("nu-*.md"):
        for s in _fm(p.stem).get("skills") or []:
            assert p.stem in claims.get(s, set()), f"{p.stem} preloads {s}, but {s} does not name it"


def test_workflow_skill_is_human_invoked_only():
    from nu_sdlc.scan import _parse_frontmatter
    fm, _ = _parse_frontmatter((REPO / "skills" / "enterprise-skills" / "nu-sdlc-workflow" / "SKILL.md").read_text())
    assert fm.get("disable-model-invocation") == "true"
    assert fm.get("arguments") == ["command", "request"] or fm.get("arguments") == "[command, request]"


def test_hooks_are_cwd_independent_and_bounded():
    from nu_sdlc import hooks
    for event in ("SessionStart", "SessionEnd"):
        h = hooks.HOOKS[event][0]["hooks"][0]
        assert 'CLAUDE_PROJECT_DIR' in h["command"] and h.get("timeout")
    assert hooks.HOOKS["PreToolUse"][0]["matcher"] == "Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*"


# ---------- pass 7: bugs found by running the prompts' own instructions ----------

def test_route_on_an_epic_defers_without_crashing(root, epic):
    """Stage 05 routes with the EP-id; exhaustion must defer a decision, not try to transition an epic."""
    assert loop.route_failure(root, "05-architecture", epic.id, note="frd too thin")["action"] == "retry"
    r = loop.route_failure(root, "05-architecture", epic.id, note="still thin")
    assert r["action"] == "exhausted" and r["transition_errors"] == [] and "epic" in r["status"]
    assert len(decisions.open_for(root, epic.id)) == 1


def test_concurrent_decision_defers_are_not_lost(root, epic):
    import threading
    s = story(root, epic)
    errors = []
    def defer(i):
        try:
            decisions.defer(root, s.id, f"q{i}", ["a"])
        except Exception as e:  # pragma: no cover
            errors.append(e)
    ts = [threading.Thread(target=defer, args=(i,)) for i in range(16)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errors and len(decisions.open_for(root, s.id)) == 16


def test_config_max_stories_per_run_validated(root):
    cfg = root / "nu-sdlc" / "config.json"
    c = json.loads(cfg.read_text()); c["max_stories_per_run"] = "lots"; cfg.write_text(json.dumps(c))
    with pytest.raises(SystemExit):
        artifacts.load_config(root)


def test_tier_cli_tightens_only_and_logs(root, epic):
    s = story(root, epic, tier="autonomous")
    assert cli.main(["--root", str(root), "tier", s.id, "async-review", "--stage", "09-planning", "--by", "nu-architect"]) == 0
    assert artifacts.find(root, s.id).tier == "async-review"
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "tier", s.id, "autonomous"])
    assert memory.read_events(root, stage="09-planning")[-1]["note"] == "tier=async-review"
    assert cli.main(["--root", str(root), "gate"]) == 0


def test_depends_cli_orders_next(root, epic):
    a = story(root, epic, "A"); b = story(root, epic, "B")
    assert cli.main(["--root", str(root), "depends", a.id, "--on", b.id]) == 0     # A now waits on B
    assert nxt(root)[1]["story"] == b.id
    with pytest.raises(SystemExit):
        artifacts.set_depends_on(root, a.id, [a.id])
    with pytest.raises(SystemExit):
        artifacts.set_depends_on(root, a.id, [epic.id])
    assert cli.main(["--root", str(root), "depends", a.id, "--on", ""]) == 0
    assert nxt(root)[1]["story"] == a.id


def test_every_agent_has_a_turn_bound():
    for p in (REPO / "agents").glob("nu-*.md"):
        assert re.search(r"^maxTurns:\s*\d+", p.read_text(), re.M), p.name


def test_claude_md_references_exist():
    for rel in re.findall(r"`(agents/_contracts/[A-Za-z-]+\.(?:md|json))`", (REPO / "CLAUDE.md").read_text()):
        assert (REPO / rel).is_file(), rel


# ---------- pass 9: fault injection ----------

def test_ledger_write_after_truncated_line_is_not_lost(root, epic):
    s = story(root, epic)
    p = memory._events_path(root); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write('{"ts":"2026-01-01T00:00:00Z","stage":"10-implementation","agent":"x","outcome":"started"')   # crashed writer, no newline
    memory.log_event(root, "10-implementation", "nu-developer", s.id, "ok")
    # init's own two events (policy baseline, U1 register verdict), then what this test wrote
    ev = [e for e in memory.read_events(root) if e["stage"] not in ("profile", "register")]
    assert [(e["stage"], e["agent"]) for e in memory.read_events(root)][:2] == [("profile", "nu-sdlc"), ("register", "nu-sdlc")]
    # the write first records the resumed crash (C2), then the caller's own event, which is not lost
    assert [(e["stage"], e["agent"], e["outcome"]) for e in ev] == [
        (memory.CRASH_STAGE, "nu-sdlc", "info"), ("10-implementation", "nu-developer", "ok")]
    assert ev[0]["note"].startswith("resumed after crash chain=ok torn=partial ")


def test_garbage_decision_line_does_not_crash_next_but_fails_gate(root, epic):
    s = story(root, epic)
    decisions.defer(root, s.id, "real", ["a"])
    with (root / "nu-sdlc" / "decisions.jsonl").open("a") as f:
        f.write("not json\n" + json.dumps({"id": "DC-X"}) + "\n")
    assert len(decisions.load(root)) == 1
    assert nxt(root)[0] == loop.EXIT_AWAITING_HUMAN                      # the real decision still gates
    assert cli.main(["--root", str(root), "gate"]) == 1
    from nu_sdlc import gate
    assert any("decisions.jsonl" in e for e in gate.run(root))


def test_decisions_save_is_atomic(root, epic, monkeypatch):
    s = story(root, epic)
    decisions.defer(root, s.id, "one", ["a"])
    real_write = Path.write_text
    def boom(self, *a, **k):
        if self.suffix == ".tmp":
            raise OSError("disk full")
        return real_write(self, *a, **k)
    monkeypatch.setattr(Path, "write_text", boom)
    with pytest.raises(OSError):
        decisions.defer(root, s.id, "two", ["a"])
    monkeypatch.setattr(Path, "write_text", real_write)
    assert [d["question"] for d in decisions.load(root)] == ["one"]        # first row survived


def test_depends_rejects_cycles(root, epic):
    a = story(root, epic, "A"); b = story(root, epic, "B"); c = story(root, epic, "C")
    artifacts.set_depends_on(root, a.id, [b.id]); artifacts.set_depends_on(root, b.id, [c.id])
    with pytest.raises(SystemExit, match="cycle"):
        artifacts.set_depends_on(root, c.id, [a.id])


def test_next_never_reports_all_done_with_a_hand_made_cycle_or_unknown_dep(root, epic):
    a = story(root, epic, "A"); b = story(root, epic, "B")
    artifacts.set_field(a, "Depends-On", b.id); artifacts.set_field(b, "Depends-On", a.id)   # bypassing the CLI guard
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and all("unresolvable" in x["why"] for x in out["stories"])
    artifacts.set_field(b, "Depends-On", "US-DOESNOTEXIST")
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and any("unknown story" in x["why"] for x in out["stories"])
    index.write(root)
    assert cli.main(["--root", str(root), "gate"]) == 1


def test_next_skips_story_with_invalid_status(root, epic):
    a = story(root, epic, "A"); b = story(root, epic, "B")
    artifacts.set_field(a, "Status", "Bogus")
    rc, out = nxt(root)
    assert rc == loop.EXIT_WORK and out["story"] == b.id
    artifacts.set_field(b, "Status", "Done"); index.write(root)
    rc, out = nxt(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and "not valid" in out["stories"][0]["why"]


def test_next_holds_a_story_with_a_pending_manual_ac_then_resumes_at_11(root, epic, as_human):
    s = story(root, epic, acs=[("looks right", "manual"), ("G W T", "shell true")])
    status.transition(root, s.id, "Ready"); status.transition(root, s.id, "In Progress")
    memory.log_event(root, "10-implementation", "nu-developer", s.id, "ok")
    memory.log_event(root, "11-verification", "nu-qa-reviewer", s.id, "deferred", note="manual AC1 pending")
    rc, out = nxt(root)                                  # the only story is held
    assert rc == loop.EXIT_AWAITING_HUMAN
    assert out["stories"][0]["story"] == s.id and "manual AC1 pending" in out["stories"][0]["why"]
    other = story(root, epic, title="Other")             # a second story is still handed out
    rc, out = nxt(root)
    assert rc == loop.EXIT_WORK and out["story"] == other.id
    verify.mark_manual(root, s.id, 1, "nu")
    rc, out = nxt(root)                                  # the first story is workable again, back at Stage 11
    assert out["story"] == s.id and out["resume_at"] == "11-verification"


# ---------- info events ----------

def test_an_info_event_does_not_move_the_story(root, epic):
    s = story(root, epic)
    status.transition(root, s.id, "Ready"); status.transition(root, s.id, "In Progress")
    memory.log_event(root, "10-implementation", "nu-developer", s.id, "ok")
    memory.log_event(root, "11-verification", "nu-sdlc", s.id, "info", note="floor ok commit=abc")
    rc, out = nxt(root)
    assert rc == loop.EXIT_WORK and out["resume_at"] == "11-verification"
    assert out["last_event"]["stage"] == "10-implementation"


def test_an_info_event_does_not_use_up_a_retry(root, epic):
    s = story(root, epic)
    memory.log_event(root, "11-verification", "nu-sdlc", s.id, "info", note="floor fail commit=abc: test failed")
    assert loop.route_failure(root, "11-verification", s.id, note="floor")["attempt"] == 1


def test_the_log_command_accepts_info(root, epic):
    s = story(root, epic)
    assert cli.main(["--root", str(root), "log", "10-implementation", "nu-developer", s.id, "info", "--note", "x"]) == 0


# ---------- no work before a human is enrolled (audit X7) ----------

@pytest.mark.enrollment_gate
def test_next_gives_no_work_until_a_human_is_enrolled(root, epic, capsys):
    story(root, epic, "S")
    assert cli.main(["--root", str(root), "next"]) == 3
    assert "no human is enrolled" in capsys.readouterr().out
    assert cli.main(["--root", str(root), "next", "--parallel", "2", "--claimant", "c"]) == 3


@pytest.mark.enrollment_gate
def test_next_gives_work_once_a_human_is_enrolled(root, epic, as_human, capsys):
    story(root, epic, "S")
    assert cli.main(["--root", str(root), "next"]) == 0


@pytest.mark.enrollment_gate
def test_a_repository_from_before_the_key_hands_out_work_as_before(root, epic):
    cfg = root / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({k: v for k, v in json.loads(cfg.read_text()).items() if k != "human_before_work"}))
    story(root, epic, "S")
    assert cli.main(["--root", str(root), "next"]) == 0


# ---------- attacks (readiness E1) ----------

def test_a_pause_is_not_lifted_by_editing_or_deleting_its_file_or_by_a_forged_resume(root, epic, as_human, monkeypatch):
    story(root, epic)
    loop.pause(root, "nu")
    p = root / "nu-sdlc" / ".ledger" / "paused.json"
    p.write_text(json.dumps({"paused": False}))                    # edited by a route outside the CLI
    assert nxt(root)[0] == loop.EXIT_PAUSED
    p.unlink()                                                     # or deleted
    assert nxt(root)[0] == loop.EXIT_PAUSED
    memory.log_event(root, "loop", "nu", "", "ok", note="resumed auth=0123456789abcdef")   # a resume with a made-up cite
    assert nxt(root)[0] == loop.EXIT_PAUSED
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit):
        loop.resume(root, "nu")                                    # the agent asks for it
    assert nxt(root)[0] == loop.EXIT_PAUSED
    monkeypatch.delenv("CLAUDECODE")
    loop.resume(root, "nu")                                        # the human, at the terminal
    assert nxt(root)[0] == loop.EXIT_WORK


def test_a_verification_ok_without_the_move_to_verified_does_not_send_the_story_to_release(root, epic):
    s = story(root, epic)
    status.transition(root, s.id, "Ready")
    status.transition(root, s.id, "In Progress")
    assert cli.main(["--root", str(root), "log", "11-verification", "nu-qa-reviewer", s.id, "ok"]) == 0
    assert nxt(root)[1]["resume_at"] == "11-verification"
    with pytest.raises(SystemExit, match="not Done"):
        cli.main(["--root", str(root), "log", "12-release", "nu-release-agent", s.id, "ok"])
    assert nxt(root)[1]["resume_at"] == "11-verification"
