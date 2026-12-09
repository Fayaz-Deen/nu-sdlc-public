"""A security review is a review file of kind `security` with a findings table that sets its verdict
(brief C4 Part 2). The old ledger line counts only in a repository without `security_review_kind`."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, decisions, floor, gate, index, memory, reviews, status, verify  # noqa: E402
from conftest import older_repository  # noqa: E402

CLEAN = "No findings.\n\nChecked: artifacts/09-planning/threat-model.md\n"


def set_config(repo, **changes):
    p = repo / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo, tmp_path_factory, monkeypatch):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    ws = tmp_path_factory.mktemp("workspace")
    monkeypatch.setenv("NU_SDLC_WORKSPACE_ROOT", str(ws))
    return repo


def ws() -> Path:
    return Path(os.environ["NU_SDLC_WORKSPACE_ROOT"])


def findings(text, name="threat-model.md"):
    p = ws() / "nu-project-docs" / "2026" / "e" / "artifacts" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return str(p)


def table(*rows, checked="artifacts/09-planning/threat-model.md"):
    head = "| Finding | Severity | Disposition |\n|---|---|---|\n"
    return head + "".join(f"| {f} | {s} | {d} |\n" for f, s, d in rows) + f"\nChecked: {checked}\n"


def story(rp, tier="async-review", radius="app.py, src/"):
    ep = artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": tier, "Blast-Radius": radius},
                               acs=[("G W T", "shell true")])
    index.write(rp)
    return s


def security(rp, aid, text=CLEAN, *, epic=False, reviewer="nu-security-architect", extra=()):
    assert cli.main(["--root", str(rp), "review", "request", aid, "--kind", "security", "--by", "nu-architect"]) == 0
    assert cli.main(["--root", str(rp), "new", "review", "Threat model", "--kind", "security",
                     "--epic" if epic else "--story", aid, "--reviewer", reviewer,
                     "--findings-file", findings(text), *extra]) == 0
    return status.reviews_for(rp, aid)[-1]


def commit(rp, git, message="change"):
    git(rp, "add", "-A")
    git(rp, "commit", "-q", "-m", message)


def started(rp, git, s, files=("app.py",)):
    assert status.transition(rp, s.id, "Ready") == []
    branch.start(rp, s.id)
    assert status.transition(rp, s.id, "In Progress") == []
    for f in files:
        (rp / f).parent.mkdir(parents=True, exist_ok=True)
        (rp / f).write_text("x = 1\n")
    commit(rp, git, "work")
    memory.log_event(rp, "10-implementation", "nu-backend-engineer", s.id, "ok")


def code_review(rp, sid, checked="app.py"):
    assert cli.main(["--root", str(rp), "review", "request", sid, "--kind", "code", "--by", "nu-qa-reviewer"]) == 0
    assert cli.main(["--root", str(rp), "new", "review", "Code", "--story", sid, "--reviewer", "nu-code-reviewer",
                     "--body", f"No findings.\n\nChecked: {checked}\n"]) == 0


def to_merged(rp, git, s, checked="app.py"):
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    code_review(rp, s.id, checked)
    assert status.transition(rp, s.id, "Verified") == []
    git(rp, "switch", "-q", "main")
    git(rp, "merge", "-q", "--no-ff", "-m", "merge", f"feature/{s.id}-s")


# ---------- the findings file ----------

def test_init_writes_the_review_kind_for_a_new_repository(rp):
    assert json.loads((rp / "nu-sdlc" / "config.json").read_text())["security_review_kind"] == "review"


def test_the_findings_file_lies_in_the_repo_or_the_workspace_with_no_dotdot_and_no_symlink(rp, tmp_path_factory):
    s = story(rp)
    assert cli.main(["--root", str(rp), "review", "request", s.id, "--kind", "security", "--by", "nu-architect"]) == 0
    outside = tmp_path_factory.mktemp("elsewhere") / "t.md"
    outside.write_text(CLEAN)
    link = Path(findings(CLEAN, "real.md")).with_name("link.md")
    link.symlink_to(outside)
    dotdot = str(ws() / "nu-project-docs" / ".." / "t.md")
    for given, why in ((str(outside), "outside"), (str(link), "symlink"), (dotdot, r"\.\."),
                       (str(ws() / "missing.md"), "no such file")):
        with pytest.raises(SystemExit, match=why):
            cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id,
                      "--reviewer", "nu-security-architect", "--findings-file", given])
    with pytest.raises(SystemExit, match="findings-file"):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id,
                  "--reviewer", "nu-security-architect", "--body", CLEAN])
    assert status.reviews_for(rp, s.id) == []


@pytest.mark.parametrize("text, why", [
    ("We looked at it.\n", "No findings"),
    ("No findings.\n", "Checked"),
    (table(("Token in logs", "severe", "open")), "Severity"),
    (table(("Token in logs", "high", "mitigated")), "Disposition"),
])
def test_a_findings_file_without_a_table_or_no_findings_and_checked_is_refused(rp, text, why):
    s = story(rp)
    assert cli.main(["--root", str(rp), "review", "request", s.id, "--kind", "security", "--by", "nu-architect"]) == 0
    with pytest.raises(SystemExit, match=why):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id,
                  "--reviewer", "nu-security-architect", "--findings-file", findings(text)])


# ---------- the verdict ----------

def test_an_open_critical_or_high_finding_fails_and_a_medium_one_does_not(rp):
    s = story(rp)
    r = security(rp, s.id, table(("Token in logs", "high", "open")), extra=("--verdict", "pass"))
    assert r.fields["Verdict"] == "fail"
    t = story(rp)
    r = security(rp, t.id, table(("Verbose error page", "medium", "open")))
    assert r.fields["Verdict"] == "pass"
    u = story(rp)
    r = security(rp, u.id, table(("Verbose error page", "medium", "open")), extra=("--verdict", "fail"))
    assert r.fields["Verdict"] == "fail"                      # the caller may only be stricter


def test_accepted_needs_a_decision_a_human_resolved_and_mitigated_closes(rp, git, as_human):
    s = story(rp)
    d = decisions.defer(rp, s.id, "Token in logs", ["accept the risk", "fix it"])
    r = security(rp, s.id, table(("Token in logs", "critical", f"accepted {d['id']}")))
    assert r.fields["Verdict"] == "fail"
    decisions.resolve(rp, d["id"], "accept the risk", by="nu")
    r = security(rp, s.id, table(("Token in logs", "critical", f"accepted {d['id']}")))
    assert r.fields["Verdict"] == "pass"
    t = story(rp, radius="app.py, src/, tests/")
    security(rp, t.id)                                                      # at planning, for Ready
    started(rp, git, t, files=("app.py", "tests/test_logs.py"))                # a test of the story's own
    (rp / "tests" / "test_logs.py").write_text("def test_no_token():\n    assert True\n")
    commit(rp, git, "the test")
    r = security(rp, t.id, table(("Token in logs", "high", "mitigated tests/test_logs.py::test_no_token")))
    assert r.fields["Verdict"] == "pass"


def test_the_next_security_review_must_answer_the_open_findings_of_the_last(rp):
    s = story(rp)
    security(rp, s.id, table(("Token in logs", "high", "open")))
    r = security(rp, s.id, CLEAN)                              # `No findings.` leaves the high one out
    assert r.fields["Verdict"] == "fail"


def test_the_cli_stamps_findings_hash_and_scope(rp, git):
    s = story(rp, radius="app.py, src/")
    r = security(rp, s.id)
    assert r.fields["Kind"] == "security" and r.fields["Scope-Paths"] == "none"
    assert r.fields["Findings-SHA256"] == reviews.findings_sha256(CLEAN)
    assert reviews.state(rp, r)["problems"] == []
    e = security(rp, s.fields["Epic"], epic=True)
    assert e.fields["Scope-Paths"] == "design" and e.fields["Epic"] == s.fields["Epic"] and "Story" not in e.fields


def test_a_security_reviewer_sits_in_the_security_seat(rp):
    s = story(rp)
    assert cli.main(["--root", str(rp), "review", "request", s.id, "--kind", "security", "--by", "nu-architect"]) == 0
    with pytest.raises(SystemExit, match="Security seat"):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id,
                  "--reviewer", "nu-code-reviewer", "--findings-file", findings(CLEAN)])


# ---------- Ready ----------

def test_with_the_key_the_ledger_line_no_longer_counts_and_a_review_does(rp):
    s = story(rp)
    memory.log_event(rp, "09-planning", "nu-security-architect", s.id, "ok")
    errs = status.transition(rp, s.id, "Ready")
    assert any("needs a security review" in e and "--kind security" in e for e in errs)
    security(rp, s.id)
    assert status.transition(rp, s.id, "Ready") == []


def test_an_epic_design_review_counts_for_every_story_of_the_epic(rp):
    s = story(rp)
    security(rp, s.fields["Epic"], epic=True)
    assert status.transition(rp, s.id, "Ready") == []


def test_an_existing_repository_without_the_key_keeps_the_ledger_line(rp):
    cfg = json.loads((rp / "nu-sdlc" / "config.json").read_text())
    cfg.pop("security_review_kind")
    (rp / "nu-sdlc" / "config.json").write_text(json.dumps(cfg))
    s = story(rp)
    memory.log_event(rp, "09-planning", "nu-security-architect", s.id, "ok")
    assert status.transition(rp, s.id, "Ready") == []


def test_an_open_critical_finding_blocks_ready_whatever_else_is_on_record(rp):
    s = story(rp)
    security(rp, s.fields["Epic"], table(("No rate limit on sign-in", "critical", "open")), epic=True)
    security(rp, s.id)
    errs = status.transition(rp, s.id, "Ready")
    assert any("unresolved critical or high" in e for e in errs)


def test_a_log_line_or_a_review_by_another_route_does_not_count(rp):
    s = story(rp)
    with pytest.raises(SystemExit):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id,
                  "--reviewer", "nu-security-architect", "--findings-file", findings(CLEAN)])   # no request
    artifacts.new_artifact(rp, "review", "by hand", fields={"Story": s.id, "Author": "Engineering",
                                                            "Reviewer": "nu-security-architect", "Verdict": "pass"},
                           body=CLEAN)
    assert any("needs a security review" in e for e in status.transition(rp, s.id, "Ready"))


# ---------- Done ----------

def test_done_of_a_hard_gate_story_needs_a_story_level_security_review(rp, git, as_human):
    s = story(rp, tier="hard-gate")
    security(rp, s.fields["Epic"], epic=True)                  # enough for Ready, not for Done
    started(rp, git, s)
    to_merged(rp, git, s)
    from nu_sdlc import loop
    loop.signoff(rp, s.id)
    errs = status.transition(rp, s.id, "Done")
    assert any("story-level security review" in e for e in errs)
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    security(rp, s.id)
    git(rp, "switch", "-q", "main")
    assert status.transition(rp, s.id, "Done") == []


def test_a_sensitive_path_outside_the_scope_of_the_story_review_makes_it_stale(rp, git):
    s = story(rp)
    security(rp, s.id)                                          # at planning: nothing changed yet, scope none
    started(rp, git, s, files=("app.py", "src/auth_token.py"))
    to_merged(rp, git, s, checked="app.py, src/auth_token.py")
    errs = status.transition(rp, s.id, "Done")
    assert any("stale" in e and "src/auth_token.py" in e for e in errs)
    git(rp, "switch", "-q", f"feature/{s.id}-s")
    r = security(rp, s.id)
    assert r.fields["Scope-Paths"] == "src/auth_token.py"
    git(rp, "switch", "-q", "main")
    assert status.transition(rp, s.id, "Done") == []


def test_a_done_story_with_the_old_ledger_line_keeps_passing_after_the_key(rp, git):
    older_repository(rp)                                      # a repository from before the review file and the records
    cfg = json.loads((rp / "nu-sdlc" / "config.json").read_text())
    cfg.pop("security_review_kind")
    (rp / "nu-sdlc" / "config.json").write_text(json.dumps(cfg))
    s = story(rp)
    memory.log_event(rp, "09-planning", "nu-security-architect", s.id, "ok")
    started(rp, git, s)
    to_merged(rp, git, s)
    assert status.transition(rp, s.id, "Done") == []
    set_config(rp, security_review_kind="review")             # the owner adds the key later
    index.write(rp)
    assert gate.run(rp) == []


@pytest.mark.parametrize("origin", ["quick", "hotfix"])
def test_a_lane_storys_security_request_is_logged_under_the_lane_key(rp, origin):
    """A quick or hotfix story never enters Stages 05 to 09, and the ledger says so."""
    from nu_sdlc import interview
    ep = artifacts.new_artifact(rp, "epic", "E", fields={"Origin": origin})
    if origin == "quick":
        interview.record_fit(rp, ep.id, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": "async-review"},
                               acs=[("G W T", "shell true")])
    security(rp, s.id)
    [e] = [e for e in memory.read_events(rp, artifact_id=s.id) if e["note"].startswith("review requested")]
    assert e["stage"] == origin


# ---------- round 2 of the review (brief C4 fixes) ----------

def test_fix_2_a_carried_security_finding_keeps_its_severity(rp):
    s = story(rp)
    security(rp, s.id, table(("SQLi in login", "critical", "open")))
    assert cli.main(["--root", str(rp), "review", "request", s.id, "--kind", "security", "--by", "nu-architect"]) == 0
    with pytest.raises(SystemExit, match="keeps its severity"):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--story", s.id, "--reviewer",
                  "nu-security-architect", "--findings-file", findings(table(("SQLi in login", "low", "open")))])
    assert any("unresolved critical or high" in e for e in status.transition(rp, s.id, "Ready"))


@pytest.mark.parametrize("test_ref", ["x", "app.py", "tests/test_missing.py", "tests/test_missing.py::test_a"])
def test_fix_5_mitigated_needs_a_test_file_that_exists_at_the_tip(rp, test_ref):
    s = story(rp)
    r = security(rp, s.id, table(("RCE in upload", "critical", f"mitigated {test_ref}")))
    assert r.fields["Verdict"] == "fail"


def test_fix_5_a_repository_that_switched_the_rule_off_is_asked_for_nothing(rp, git):
    set_config(rp, security_review_required=False)
    s = story(rp, tier="hard-gate", radius="app.py, src/")
    security(rp, s.id, table(("SQLi in login", "critical", "open")))        # even an open critical blocks nothing
    started(rp, git, s, files=("app.py", "src/auth_token.py"))
    assert reviews.security_problems(rp, artifacts.find(rp, s.id), status.reviews_by_story(rp), set(), False) == []
    assert reviews.release_problems(rp, artifacts.find(rp, s.id)) == []


def test_fix_5_a_later_edit_to_a_scoped_sensitive_path_makes_the_review_stale(rp, git):
    s = story(rp)
    security(rp, s.fields["Epic"], epic=True)
    started(rp, git, s, files=("app.py", "src/auth_token.py"))
    security(rp, s.id)                                                      # after the code: scope holds the file
    assert reviews.release_problems(rp, artifacts.find(rp, s.id)) == []
    (rp / "src" / "auth_token.py").write_text("password = 'hunter2'\n")
    commit(rp, git, "after the security review")
    errs = reviews.release_problems(rp, artifacts.find(rp, s.id))
    assert any("stale" in e and "src/auth_token.py" in e for e in errs)


def test_fix_8_the_hint_names_the_agent_of_the_stage_the_story_is_in(rp, git):
    s = story(rp, tier="hard-gate")
    errs = status.transition(rp, s.id, "Ready")                             # Stage 09: the architect records it
    assert any("--by nu-architect" in e for e in errs)
    security(rp, s.id)
    started(rp, git, s, files=("app.py", "src/auth_token.py"))
    errs = reviews.release_problems(rp, artifacts.find(rp, s.id))           # Stage 11 or 12: the QA reviewer
    assert any("--kind security --by nu-qa-reviewer" in e for e in errs)


# ---------- round 3 of the review (brief C4 fixes 2) ----------

@pytest.mark.parametrize("options, answer", [
    (["accept", "reject"], "Accepted? no"),                 # a free answer that is no option
    (["Accepted? no", "fix it"], "Accepted? no"),            # an option that is no `accept`
    (["acceptable only with a fix", "y"], "acceptable only with a fix"),
    (["accept nothing, fix it", "fix it"], "accept nothing, fix it"),   # starts with the word, means no
])
def test_r3_5_accepted_needs_an_answer_that_is_an_accept_option_of_the_decision(rp, as_human, options, answer):
    s = story(rp)
    d = decisions.defer(rp, s.id, "RCE in upload", options)
    decisions.resolve(rp, d["id"], answer, by="nu")
    r = security(rp, s.id, table(("RCE in upload", "critical", f"accepted {d['id']}")))
    assert r.fields["Verdict"] == "fail"


def test_r3_5_the_accept_option_closes_the_row(rp, as_human):
    s = story(rp)
    d = decisions.defer(rp, s.id, "RCE in upload", ["accept the risk", "fix it"])
    decisions.resolve(rp, d["id"], "accept the risk", by="nu")
    assert security(rp, s.id, table(("RCE in upload", "critical", f"accepted {d['id']}"))).fields["Verdict"] == "pass"


def test_r3_6_mitigated_needs_a_non_empty_test_file_the_storys_own_commits_changed(rp, git):
    s = story(rp, radius="app.py, src/, tests/")
    security(rp, s.id)                                                      # at planning, for Ready
    started(rp, git, s, files=("app.py", "src/auth_token.py", "tests/test_empty.py"))
    (rp / "tests" / "test_empty.py").write_text("")
    (rp / "tests" / "test_upload.py").write_text("def test_no_rce():\n    assert True\n")
    commit(rp, git, "tests")
    for ref, verdict in (("tests/test_app.py", "fail"),             # exists, but the story never touched it
                         ("tests/test_empty.py", "fail"),           # the story's own, but empty
                         ("tests/test_upload.py::test_no_rce", "pass")):
        r = security(rp, s.id, table(("RCE in upload", "critical", f"mitigated {ref}")))
        assert r.fields["Verdict"] == verdict, ref


@pytest.mark.parametrize("disposition", ["mitigated tests/test_app.py", "fixed abcdef1"])
def test_r3_6_an_epic_design_review_takes_open_or_accepted_only(rp, disposition):
    s = story(rp)
    ep = s.fields["Epic"]
    assert cli.main(["--root", str(rp), "review", "request", ep, "--kind", "security", "--by", "nu-architect"]) == 0
    with pytest.raises(SystemExit, match="open or accepted"):
        cli.main(["--root", str(rp), "new", "review", "T", "--kind", "security", "--epic", ep, "--reviewer",
                  "nu-security-architect", "--findings-file", findings(table(("RCE in upload", "critical", disposition)))])
