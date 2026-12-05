"""The quick lane's fit check follows the real diff (brief C4 Part 3; the audit's A-6, A-7, A-8 and
claim check 2)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, decisions, floor, gate, index, interview, memory, status, tier  # noqa: E402

ALL_YES = dict.fromkeys(interview.FIT_LINES, "yes")


def set_commands(repo, **commands):
    path = repo / "nu-sdlc" / "config.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "commands": commands}))


def commit(repo, git, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def change(repo, git, rel, text="x = 1\n"):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return commit(repo, git)


def lane_story(repo, origin="quick"):
    ep = artifacts.new_artifact(repo, "epic", "Fix the footer", fields={"Origin": origin})
    if origin == "quick":
        interview.record_fit(repo, ep.id, ALL_YES, "nu-prd-creator")
    s = artifacts.new_artifact(repo, "story", "Footer", fields={"Epic": ep.id, "Tier": "async-review"},
                               acs=[("G W T", "shell true")])
    index.write(repo)
    set_commands(repo, test="true")
    branch.start(repo, s.id)
    return s


def not_quick_rows(repo, sid):
    return [d for d in decisions.load(repo) if d["story"] == sid and d["question"] == floor.NOT_QUICK_QUESTION]


# ---------- 1. sensitive paths count for a quick story ----------

@pytest.mark.parametrize("path", ["src/auth/login.py", "payments/charge.py", "app/session_store.py"])
def test_a_quick_story_that_touches_a_sensitive_path_fails_the_floor(repo, git, path):
    s = lane_story(repo)
    change(repo, git, path)
    report = floor.run(repo, s.id)
    assert report["ok"] is False and f"not quick: {path}" in report["reasons"]
    [row] = not_quick_rows(repo, s.id)
    assert row["paths"] == [path] and row["status"] == "open"


def test_a_quick_story_whose_paths_cannot_be_measured_fails_the_floor(repo, git):
    s = lane_story(repo)
    change(repo, git, "footer.html", "<footer>2026</footer>\n")
    git(repo, "branch", "-q", "-D", "main")                    # no base branch: nothing to measure from
    report = floor.run(repo, s.id)
    assert report["ok"] is False
    assert any("cannot be measured" in r for r in report["reasons"])


def test_a_small_quick_change_still_passes(repo, git):
    s = lane_story(repo)
    change(repo, git, "footer.html", "<footer>2026</footer>\n")
    assert floor.run(repo, s.id)["ok"] is True


# ---------- 2. an acceptance covers only the paths it was asked about (A-7) ----------

def test_the_decision_lists_the_sorted_paths(repo, git):
    s = lane_story(repo)
    change(repo, git, "db/schema.sql")
    change(repo, git, "api/openapi.yaml")
    floor.run(repo, s.id)
    [row] = not_quick_rows(repo, s.id)
    assert row["paths"] == ["api/openapi.yaml", "db/schema.sql"]


def test_a_human_acceptance_covers_only_the_paths_its_question_listed(repo, git, as_human, capsys):
    s = lane_story(repo)
    change(repo, git, "migrations/001.sql")
    floor.run(repo, s.id)
    [row] = not_quick_rows(repo, s.id)
    decisions.resolve(repo, row["id"], floor.NOT_QUICK_OPTIONS[1], by="nu")
    assert floor.run(repo, s.id)["ok"] is True
    change(repo, git, "openapi.yaml")
    change(repo, git, "infra/main.tf")
    report = floor.run(repo, s.id)
    assert report["ok"] is False and "not quick: infra/main.tf, migrations/001.sql, openapi.yaml" in report["reasons"]
    rows = not_quick_rows(repo, s.id)
    assert [r["status"] for r in rows] == ["resolved", "open"]
    assert rows[-1]["paths"] == ["infra/main.tf", "migrations/001.sql", "openapi.yaml"]
    capsys.readouterr()
    assert cli.main(["--root", str(repo), "decision", "list"]) == 0
    assert "infra/main.tf" in capsys.readouterr().out             # the human sees what is asked


def test_an_acceptance_from_before_paths_were_listed_covers_nothing(repo, git, as_human):
    s = lane_story(repo)
    change(repo, git, "migrations/001.sql")
    floor.run(repo, s.id)
    rows = decisions.load(repo)
    for r in rows:
        r.pop("paths", None)                                    # a row as an older version wrote it
    decisions._save(repo, rows)
    decisions.resolve(repo, not_quick_rows(repo, s.id)[0]["id"], floor.NOT_QUICK_OPTIONS[1], by="nu")
    assert floor.run(repo, s.id)["ok"] is False


# ---------- 3. a fits record after a does-not-fit record needs a human (A-8) ----------

def test_fits_after_does_not_fit_needs_the_human(repo):
    ep = artifacts.new_artifact(repo, "epic", "Footer", fields={"Origin": "quick"}).id
    interview.record_fit(repo, ep, {**ALL_YES, "small": "no"}, "nu-prd-creator")
    with pytest.raises(SystemExit):                              # an agent's shell: no terminal
        interview.record_fit(repo, ep, ALL_YES, "nu-prd-creator")
    assert interview.fits(repo, ep) is False


def test_the_human_may_say_it_fits_after_all(repo, as_human):
    ep = artifacts.new_artifact(repo, "epic", "Footer", fields={"Origin": "quick"}).id
    interview.record_fit(repo, ep, {**ALL_YES, "small": "no"}, "nu-prd-creator")
    out = interview.record_fit(repo, ep, ALL_YES, "nu")
    assert out["fits"] and interview.fits(repo, ep) is True
    note = memory.read_events(repo, stage="quick", artifact_id=ep)[-1]["note"]
    assert "auth=" in note
    index.write(repo)
    assert gate.run(repo) == []                                  # the citation holds


def test_a_forged_fits_record_after_a_does_not_fit_does_not_count(repo):
    ep = artifacts.new_artifact(repo, "epic", "Footer", fields={"Origin": "quick"}).id
    interview.record_fit(repo, ep, {**ALL_YES, "small": "no"}, "nu-prd-creator")
    lines = "; ".join(f"{k}=yes" for k in interview.FIT_LINES)
    memory.log_event(repo, "quick", "nu-sdlc", ep, "info", note=f"fit fits: {lines}; by=x auth=0123456789abcdef")
    memory.log_event(repo, "quick", "nu-sdlc", ep, "info", note=f"fit fits: {lines}; by=x")
    assert interview.fits(repo, ep) is False


def test_the_first_fits_record_needs_no_human(repo):
    ep = artifacts.new_artifact(repo, "epic", "Footer", fields={"Origin": "quick"}).id
    interview.record_fit(repo, ep, ALL_YES, "nu-prd-creator")
    assert interview.fits(repo, ep) is True


# ---------- 4. a lane never lowers a tier nor skips a raise (claim check 2) ----------

@pytest.mark.parametrize("origin", ["quick", "hotfix"])
def test_a_lane_story_is_never_autonomous_and_its_tier_never_loosens(repo, origin):
    ep = artifacts.new_artifact(repo, "epic", "E", fields={"Origin": origin})
    if origin == "quick":
        interview.record_fit(repo, ep.id, ALL_YES, "nu-prd-creator")
    with pytest.raises(SystemExit, match="never autonomous"):
        artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "async-review"},
                               acs=[("G W T", "shell true")])
    with pytest.raises(SystemExit, match="only tighten"):
        artifacts.set_tier(repo, s.id, "autonomous")
    artifacts.set_field(s, "Tier", "autonomous")               # a hand edit
    index.write(repo)
    assert any(s.id in e for e in tier.check(repo))


@pytest.mark.parametrize("origin", ["quick", "hotfix"])
def test_a_sensitive_path_in_a_lane_story_keeps_the_tier_and_asks_for_a_security_review(repo, git, origin):
    s = lane_story(repo, origin)
    change(repo, git, "src/auth/login.py")
    report = floor.run(repo, s.id)
    assert artifacts.find(repo, s.id).tier == "async-review"     # never lowered
    notes = [e["note"] for e in memory.read_events(repo, artifact_id=s.id) if e["outcome"] == "info"]
    assert any("sensitive paths: src/auth/login.py" in n for n in notes)   # the raise rule ran
    if origin == "quick":
        assert report["ok"] is False                             # and the quick lane stops
    else:
        from nu_sdlc import reviews
        errs = reviews.release_problems(repo, artifacts.find(repo, s.id))
        assert any("story-level security review" in e for e in errs)
