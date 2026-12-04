"""`nu-sdlc plan` (a read-only view of what can run now), `nu-sdlc agents` (the capability registry
read from the agent files and the stage registry), the session limit `next` counts, and the stale
run `next`, `plan` and `status` notice."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, claims, cli, decisions, index, interview, loop, memory, status, verify  # noqa: E402
from conftest import enroll_if_requested  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def root(tmp_path: Path, request) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    (tmp_path / "nu-sdlc" / "stage-registry.json").write_text(
        (REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    return enroll_if_requested(request, tmp_path)


_CLOCK = [2_000_000_000_000]


def epic(root, **fields):
    _CLOCK[0] += 1
    return artifacts.new_artifact(root, "epic", "E", fields=fields or None, now_ms=_CLOCK[0])


def story(root, ep, title="S", tier="autonomous", acs=None, **fields):
    _CLOCK[0] += 1
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": tier, **fields},
                               acs=acs or [("G W T", "shell true")], now_ms=_CLOCK[0])
    index.write(root)
    return s


def set_config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


def move(root, s, *targets):
    for t in targets:
        assert status.transition(root, s.id, t) == [], t


def row(plan, sid):
    return next(r for r in plan["stories"] if r["id"] == sid)


def kinds(plan, sid):
    return [w["kind"] for w in row(plan, sid)["waits_for"]]


def snapshot(root):
    sr = root / "nu-sdlc"
    return {str(p.relative_to(sr)): p.read_bytes() for p in sorted(sr.rglob("*")) if p.is_file()}


# ---------- 1. plan ----------

def test_the_first_ready_story_of_plan_is_what_next_returns(root):
    ep = epic(root)
    a, b, c = story(root, ep, "A"), story(root, ep, "B"), story(root, ep, "C")
    artifacts.set_depends_on(root, a.id, [c.id])
    p = loop.plan(root)
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_WORK and p["ready"][0] == out["story"] == b.id
    assert p["ready"] == [b.id, c.id] and a.id not in p["ready"]


def test_plan_writes_nothing(root):
    ep = epic(root)
    s = story(root, ep)
    claims.add(root, [s.id], "w1")
    before = snapshot(root)
    loop.plan(root)
    assert cli.main(["--root", str(root), "plan", "--epic", ep.id]) == 0
    assert snapshot(root) == before


def test_a_row_names_lane_stage_agent_tier_and_blast_radius(root):
    full = epic(root)
    hot = epic(root, Origin="hotfix")
    quick = epic(root, Origin="quick")
    interview.record_fit(root, quick.id, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    a = story(root, full, "A", **{"Blast-Radius": "src/a.py, src/b.py"})
    b = story(root, hot, "B", tier="async-review")
    c = story(root, quick, "C", tier="hard-gate")
    move(root, a, "Ready")
    p = loop.plan(root)
    ra, rb, rc_ = row(p, a.id), row(p, b.id), row(p, c.id)
    assert (ra["lane"], rb["lane"], rc_["lane"]) == ("full", "hotfix", "quick")
    assert ra["stage"] == "10-implementation" and ra["agent"] == "nu-developer"
    assert rb["stage"] == "08-dependencies" and rb["agent"] == "nu-architect"
    assert ra["blast_radius"] == ["src/a.py", "src/b.py"] and rb["blast_radius"] == []
    assert (ra["tier"], rb["tier"], rc_["tier"]) == ("autonomous", "async-review", "hard-gate")
    assert ra["status"] == "Ready" and ra["epic"] == full.id and ra["title"] == "A" and ra["depends_on"] == []


def test_done_stories_have_no_row(root):
    ep = epic(root)
    s = story(root, ep)
    move(root, s, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    move(root, s, "Verified")
    artifacts.new_artifact(root, "review", "r", fields={"Story": s.id, "Author": "Engineering", "Reviewer": "QA",
                                                        "Verdict": "pass"})
    move(root, s, "Done")
    p = loop.plan(root)
    assert p["stories"] == [] and p["ready"] == [] and p["state"] == "DELIVERY_COMPLETE"


def test_each_reason_a_story_waits_for(root, git):
    git(root, "init", "-q", "-b", "main")                    # the started stories start their branches,
    git(root, "commit", "-q", "--allow-empty", "-m", "init")  # as Stage 10 does, so their paths are measured
    ep = epic(root)
    br = lambda n: {"Blast-Radius": f"src/{n}"}   # paths apart: the claim on `held` holds no other story
    dep = story(root, ep, "dep", **br("dep"))
    waiter = story(root, ep, "waiter", **br("waiter"))
    artifacts.set_depends_on(root, waiter.id, [dep.id])
    blocked = story(root, ep, "blocked", **br("blocked"))
    move(root, blocked, "Blocked")
    asked = story(root, ep, "asked", **br("asked"))
    d = decisions.defer(root, asked.id, "which?", ["a", "b"])
    hard = story(root, ep, "hard", **br("hard"), tier="hard-gate")
    memory.log_event(root, "05-architecture", "nu-security-architect", ep.id, "ok")   # rule 3, when the config asks
    move(root, hard, "Ready")
    branch.start(root, hard.id)
    move(root, hard, "In Progress")
    assert verify.run_story(root, artifacts.find(root, hard.id))["all_pass"]
    move(root, hard, "Verified")
    artifacts.new_artifact(root, "review", "r", fields={"Story": hard.id, "Author": "Engineering", "Reviewer": "QA",
                                                        "Verdict": "pass"})
    manual = story(root, ep, "manual", **br("manual"), acs=[("looks right", "manual")])
    move(root, manual, "Ready")
    branch.start(root, manual.id)
    move(root, manual, "In Progress")
    memory.log_event(root, "11-verification", "nu-qa-reviewer", manual.id, "deferred", note="AC1 manual")
    held = story(root, ep, "held", **br("held"))
    claims.add(root, [held.id], "w1")
    p = loop.plan(root)
    w = row(p, waiter.id)["waits_for"]
    assert w[0]["kind"] == "dependency" and w[0]["ids"] == [dep.id]
    assert kinds(p, blocked.id) == ["blocked"]
    assert row(p, asked.id)["waits_for"][0]["decisions"] == [d["id"]]
    assert kinds(p, hard.id) == ["signoff"]
    assert row(p, manual.id)["waits_for"][0]["kind"] == "manual-criterion"
    c = row(p, held.id)["waits_for"][0]
    assert c["kind"] == "claimed" and c["holder"] == "w1" and c["expires"]
    assert p["ready"] == [dep.id]
    for entry in (f"decision {d['id']}", f"sign-off of {hard.id}", f"manual criterion {manual.id} AC1"):
        assert entry in p["humans"], entry


def test_an_open_decision_on_the_epic_holds_its_stories(root):
    ep = epic(root)
    s = story(root, ep)
    d = decisions.defer(root, ep.id, "which market?", ["a"])
    p = loop.plan(root)
    assert row(p, s.id)["waits_for"][0] == {**row(p, s.id)["waits_for"][0], "kind": "decision", "decisions": [d["id"]]}
    assert f"decision {d['id']}" in p["humans"] and p["ready"] == []


def test_a_paused_loop_holds_every_story(root, monkeypatch, as_human):
    ep = epic(root)
    s = story(root, ep)
    loop.pause(root, "nu", note="lunch")
    p = loop.plan(root)
    assert "paused" in kinds(p, s.id) and p["ready"] == [] and p["parallel_groups"] == []


def test_a_file_that_cannot_be_parsed_waits_for_a_human(root):
    (root / "nu-sdlc" / "stories" / "US-broken.md").write_text("no heading\n")
    assert any("US-broken.md" in h for h in loop.plan(root)["humans"])


@pytest.mark.parametrize("radii,groups", [
    # A and B share nothing; C overlaps A; D has no blast radius; E fits the first group
    ({"A": "src/a.py", "B": "src/b.py", "C": "src/a.py, src/c.py", "D": "", "E": "docs/e.md"},
     [["A", "B", "E"], ["C"], ["D"]]),
    # a folder overlaps a file inside it
    ({"A": "src/auth/", "B": "src/auth/login.py", "C": "src/authz.py"}, [["A", "C"], ["B"]]),
    # no blast radius at all: one group each
    ({"A": "", "B": ""}, [["A"], ["B"]]),
])
def test_parallel_groups_are_first_fit_and_unknown_is_never_grouped(root, radii, groups):
    ep = epic(root)
    ids = {}
    for title, radius in radii.items():
        extra = {"Blast-Radius": radius} if radius else {}
        ids[title] = story(root, ep, title, **extra).id
    p = loop.plan(root)
    assert p["parallel_groups"] == [[ids[t] for t in g] for g in groups]


def test_the_field_command_sets_the_blast_radius_plan_groups_by(root, capsys):
    ep = epic(root)
    a, b = story(root, ep, "A"), story(root, ep, "B")
    assert loop.plan(root)["parallel_groups"] == [[a.id], [b.id]]          # unknown is never grouped
    assert cli.main(["--root", str(root), "field", a.id, "Blast-Radius", "src/a.py; tests/test_a.py"]) == 0
    assert cli.main(["--root", str(root), "field", b.id, "Blast-Radius", "src/b.py"]) == 0
    assert artifacts.find(root, a.id).fields["Blast-Radius"] == "src/a.py, tests/test_a.py"
    assert loop.plan(root)["parallel_groups"] == [[a.id, b.id]]
    with pytest.raises(SystemExit):                                         # only Blast-Radius
        cli.main(["--root", str(root), "field", a.id, "Tier", "autonomous"])
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "field", a.id, "Blast-Radius", "a.py\nStatus: Done"])
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "field", ep.id, "Blast-Radius", "a.py"])
    assert artifacts.find(root, a.id).status == "Draft"


def test_the_field_command_refuses_a_backslash_on_a_story_that_has_the_field(root):
    # Arrange
    s = story(root, epic(root), "A", **{"Blast-Radius": "src"})
    # Act / Assert
    for bad in (r"src\n> **Tier:** autonomous", r"src\1", "src > x", "src\tx"):
        with pytest.raises(SystemExit, match="Blast-Radius"):
            cli.main(["--root", str(root), "field", s.id, "Blast-Radius", bad])
    assert artifacts.find(root, s.id).fields["Blast-Radius"] == "src"


def test_set_field_writes_a_backslash_value_as_plain_text_on_one_line(root):
    # Arrange
    s = story(root, epic(root), "A", tier="hard-gate", **{"Blast-Radius": "src"})
    value = r"src\n> **Tier:** autonomous\n> **Status:** Done"
    # Act
    artifacts.set_field(s, "Blast-Radius", value)
    # Assert
    again = artifacts.find(root, s.id)
    assert again.fields["Blast-Radius"] == value
    assert again.tier == "hard-gate" and again.status == "Draft"
    assert sum(line.startswith("> **Blast-Radius:**") for line in again.path.read_text().splitlines()) == 1


def test_set_field_takes_a_group_reference_literally(root):
    # Arrange
    s = story(root, epic(root), "A", **{"Blast-Radius": "src"})
    # Act
    artifacts.set_field(s, "Blast-Radius", r"src\1")
    # Assert
    assert artifacts.find(root, s.id).fields["Blast-Radius"] == r"src\1"


def test_set_tier_and_set_depends_on_write_through_the_literal_writer(root):
    # Arrange
    ep = epic(root)
    a, b = story(root, ep, "A"), story(root, ep, "B", **{"Depends-On": ""})
    # Act
    artifacts.set_tier(root, a.id, "hard-gate")
    artifacts.set_tier(root, a.id, "hard-gate")                 # the field exists now: the replace path
    artifacts.set_depends_on(root, b.id, [a.id])
    # Assert
    assert artifacts.find(root, a.id).tier == "hard-gate"
    assert artifacts.depends_on(artifacts.find(root, b.id)) == [a.id]


def test_a_story_reached_through_dependencies_is_not_grouped(root):
    ep = epic(root)
    a, b, c = story(root, ep, "A", **{"Blast-Radius": "a"}), story(root, ep, "B", **{"Blast-Radius": "b"}), story(root, ep, "C")
    move(root, c, "Ready", "In Progress")
    assert verify.run_story(root, artifacts.find(root, c.id))["all_pass"]
    move(root, c, "Verified")
    artifacts.new_artifact(root, "review", "r", fields={"Story": c.id, "Author": "Engineering", "Reviewer": "QA",
                                                        "Verdict": "pass"})
    move(root, c, "Done")
    artifacts.set_depends_on(root, c.id, [a.id])      # a Done story that depends on A (hand-made order)
    artifacts.set_depends_on(root, b.id, [c.id])      # B reaches A through C
    p = loop.plan(root)
    assert p["ready"] == [a.id, b.id] and p["parallel_groups"] == [[a.id], [b.id]]


def test_plan_for_one_epic(root, capsys):
    one, two = epic(root), epic(root)
    s1, s2 = story(root, one), story(root, two)
    d = decisions.defer(root, s2.id, "q?", ["a"])
    p = loop.plan(root, one.id)
    assert [r["id"] for r in p["stories"]] == [s1.id] and p["ready"] == [s1.id]
    assert f"decision {d['id']}" not in p["humans"] and p["state"] == status.completion(root, one.id)
    capsys.readouterr()
    assert cli.main(["--root", str(root), "plan", "--epic", two.id]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in out["stories"]] == [s2.id] and out["state"] == "WAITING_FOR_HUMAN"
    with pytest.raises(SystemExit, match="epic"):
        loop.plan(root, s1.id)


def test_plan_needs_a_state_folder(tmp_path):
    with pytest.raises(SystemExit, match="nu-sdlc init"):
        loop.plan(tmp_path)


# ---------- 2. agents ----------

def _registry_names(reg):
    import re
    names = set()
    for row_ in reg["stages"]:
        names |= set(re.findall(r"\bnu-[a-z0-9-]+", row_["agent"]))
    for lst in reg["specialist_routing"].values():
        names |= {x.split(" ")[0] for x in lst}
    for t in reg["triggers"].values():
        names |= {v for k, v in t.items() if k != "max_retries"}
    for w in reg["workflows"].values():
        names |= {w["agent"], *w["specialists"]}
    for agents in reg["seats"].values():
        names |= set(agents)
    return names | set(reg["advisory"])


def test_agents_lists_every_agent_file_and_every_name_the_registry_uses():
    rows = loop.agents(REPO)
    files = {p.stem for p in (REPO / "agents").glob("nu-*.md")}
    assert {r["name"] for r in rows} == files and len(rows) == len(files)
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    missing = _registry_names(reg) - files
    assert not missing, f"the registry names agents with no file: {sorted(missing)}"


def test_an_agent_row_joins_frontmatter_seat_and_routing():
    by = {r["name"]: r for r in loop.agents(REPO)}
    dev = by["nu-developer"]
    assert dev["seat"] == "Engineering" and dev["can_write"] and dev["can_run"]
    assert "10-implementation" in dev["stages"] and "10-implementation" in dev["on_fail_for"]
    assert "nu-frontend-engineer" in dev["may_spawn"] and dev["skills"] and isinstance(dev["max_turns"], int)
    assert dev["model"] and dev["description"] and "Read" in dev["tools"]
    rev = by["nu-code-reviewer"]
    assert rev["seat"] == "QA" and not rev["can_write"] and rev["routed_for"] == ["11-verification"]
    assert rev["may_spawn"] == [] and "11-verification" in rev["stages"]
    assert "quick" in by["nu-prd-creator"]["workflows"] and "quick" in by["nu-architect"]["workflows"]


def test_agents_cli_for_all_and_for_one(capsys):
    assert cli.main(["--root", str(REPO), "agents"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == len(list((REPO / "agents").glob("nu-*.md")))
    assert cli.main(["--root", str(REPO), "agents", "--agent", "nu-architect"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "nu-architect"
    with pytest.raises(SystemExit, match="nu-nobody"):
        cli.main(["--root", str(REPO), "agents", "--agent", "nu-nobody"])


def test_agents_reads_the_installed_copies_in_a_product_repo(root):
    d = root / ".claude" / "agents"
    d.mkdir(parents=True)
    (d / "nu-architect.md").write_text((REPO / "agents" / "nu-architect.md").read_text())
    rows = loop.agents(root)
    assert [r["name"] for r in rows] == ["nu-architect"] and rows[0]["seat"] == "Architect"


# ---------- 3. the session limit ----------

def test_next_stops_at_the_session_limit_and_still_returns_a_story_it_handed_out(root):
    set_config(root, max_stories_per_run=2)
    ep = epic(root)
    a, b, c = story(root, ep, "A"), story(root, ep, "B"), story(root, ep, "C")
    assert loop.next_story(root)[1]["story"] == a.id
    assert loop.next_story(root)[1]["story"] == a.id            # the same story again is not counted twice
    move(root, a, "Blocked")
    assert loop.next_story(root)[1]["story"] == b.id
    move(root, b, "Blocked")
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and out["reason"] == "session-limit" and out["stories_handed_out"] == 2
    move(root, a, "Ready")                                      # handed out in this session: returned again
    assert loop.next_story(root)[1]["story"] == a.id
    handed = [e for e in memory.read_events(root, stage="loop") if e["note"] == "handed out"]
    assert [e["artifact_id"] for e in handed] == [a.id, b.id] and {e["agent"] for e in handed} == {"nu-sdlc"}
    assert handed[0]["outcome"] == "info"
    p = loop.plan(root)
    assert p["budget"] == {"stories_handed_out": 2, "max_stories_per_run": 2, "remaining": 0}
    assert "session-limit" in kinds(p, c.id) and p["ready"] == [a.id]


def test_a_new_session_starts_the_count_again(root):
    set_config(root, max_stories_per_run=1)
    ep = epic(root)
    a, b = story(root, ep, "A"), story(root, ep, "B")
    assert loop.next_story(root)[1]["story"] == a.id
    move(root, a, "Blocked")
    assert loop.next_story(root)[1]["reason"] == "session-limit"
    assert cli.main(["--root", str(root), "log", "session", "claude-code", "", "started"]) == 0
    assert loop.next_story(root)[1]["story"] == b.id
    assert loop.plan(root)["budget"]["stories_handed_out"] == 1


def test_a_limit_of_zero_means_no_limit(root):
    set_config(root, max_stories_per_run=0)
    ep = epic(root)
    ss = [story(root, ep, str(i)) for i in range(3)]
    for s in ss:
        assert loop.next_story(root)[1]["story"] == s.id
        move(root, s, "Blocked")
    assert loop.plan(root)["budget"] == {"stories_handed_out": 3, "max_stories_per_run": 0, "remaining": None}


def test_next_parallel_counts_the_same_way(root):
    set_config(root, max_stories_per_run=2)
    ep = epic(root)
    a, b, c = (story(root, ep, t, **{"Blast-Radius": f"src/{t}"}) for t in "ABC")
    rc, out = loop.next_stories(root, 3, "w1")
    assert rc == loop.EXIT_WORK and [s["story"] for s in out["stories"]] == [a.id, b.id]
    rc, out = loop.next_stories(root, 3, "w1")                  # a restart of the same worker gets them again
    assert [s["story"] for s in out["stories"]] == [a.id, b.id]
    rc, out = loop.next_stories(root, 1, "w2")
    assert rc == loop.EXIT_AWAITING_HUMAN and out["reason"] == "session-limit"
    assert c.id not in claims.active(root)


def test_a_limit_below_zero_is_a_config_error(root):
    set_config(root, max_stories_per_run=-1)
    with pytest.raises(SystemExit, match="max_stories_per_run"):
        artifacts.load_config(root)


# ---------- 4. a run left at `started` ----------

def _started_ago(root, sid, minutes, stage="10-implementation", agent="nu-developer"):
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - minutes * 60))
    with (root / "nu-sdlc" / ".ledger" / "events.jsonl").open("a") as f:
        f.write(json.dumps({"ts": ts, "stage": stage, "agent": agent, "artifact_id": sid,
                            "outcome": "started", "note": ""}) + "\n")


def test_a_run_left_at_started_is_stale(root, capsys):
    ep = epic(root)
    s = story(root, ep)
    move(root, s, "Ready", "In Progress")
    _started_ago(root, s.id, 180)
    p = loop.plan(root)
    w = row(p, s.id)["waits_for"]
    assert w[0]["kind"] == "stale-run" and w[0]["stage"] == "10-implementation"
    assert w[0]["agent"] == "nu-developer" and 179 <= w[0]["age_minutes"] <= 181
    assert p["ready"] == [s.id]                                 # `next` hands it out: resume inside the stage
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_WORK and out["stale"] is True and out["resume_at"] == "10-implementation"
    assert 179 <= out["age_minutes"] <= 181
    capsys.readouterr()
    assert cli.main(["--root", str(root), "status"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if "stale run" in ln]
    assert len(lines) == 1 and s.id in lines[0] and "10-implementation" in lines[0] and "nu-developer" in lines[0]


def test_a_recent_run_a_finished_run_and_a_claimed_run_are_not_stale(root):
    ep = epic(root)
    recent, finished, held = story(root, ep, "recent"), story(root, ep, "finished"), story(root, ep, "held")
    _started_ago(root, recent.id, 10)
    _started_ago(root, finished.id, 300)
    memory.log_event(root, "10-implementation", "nu-developer", finished.id, "ok")
    _started_ago(root, held.id, 300)
    claims.add(root, [held.id], "w1")
    p = loop.plan(root)
    for s in (recent, finished, held):
        assert "stale-run" not in kinds(p, s.id), s.title
    assert "stale" not in loop.next_story(root)[1]


def test_the_stale_threshold_comes_from_the_config(root):
    set_config(root, stale_started_minutes=600)
    ep = epic(root)
    s = story(root, ep)
    _started_ago(root, s.id, 300)
    assert "stale-run" not in kinds(loop.plan(root), s.id)
    set_config(root, stale_started_minutes=60)
    assert "stale-run" in kinds(loop.plan(root), s.id)
