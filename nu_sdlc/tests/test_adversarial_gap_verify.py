"""Adversarial gap tests for readiness criteria V3, V4, S3, O1, O2, R2 and R5. Each test attacks a
control by a route the existing named tests do not try, then asks the real check, guard or gate."""
import json
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, cli, dashboard, decisions, floor, gate, index, memory,  # noqa: E402
                     status, tier, verify)
from conftest import run_git  # noqa: E402

CLEAN = "No findings.\n\nChecked: app.py\n"


# ---------- helpers ----------

def _set_config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    _set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:     # state stays out of git
        fh.write("nu-sdlc/\n")
    return repo


def _commit(root, name, text=None):
    (root / name).write_text(text or f"{name}\n")
    run_git(root, "add", name)
    run_git(root, "commit", "-q", "-m", f"work on {name}")
    return run_git(root, "rev-parse", "HEAD")


def _started(root, *, agents=("nu-backend-engineer",), tier_="autonomous", acs=(("it works", "shell true"),),
             radius="app.py, s.txt"):
    """A story In Progress on its branch with one commit of its own and Stage 10 work on record."""
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": tier_, "Blast-Radius": radius},
                               acs=list(acs))
    index.write(root)
    assert status.transition(root, s.id, "Ready") == []
    branch.start(root, s.id)
    assert status.transition(root, s.id, "In Progress") == []
    _commit(root, "app.py", "VALUE = 2\n")
    for a in agents:
        memory.log_event(root, "10-implementation", a, s.id, "ok")
    index.write(root)
    return artifacts.find(root, s.id)


def _request(root, sid):
    return cli.main(["--root", str(root), "review", "request", sid, "--kind", "code", "--by", "nu-qa-reviewer"])


def _new_review(root, sid, reviewer, body=CLEAN):
    return cli.main(["--root", str(root), "new", "review", "R", "--story", sid, "--reviewer", reviewer, "--body", body])


def _ledger(root):
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def _lines(root):
    return _ledger(root).read_bytes().splitlines(keepends=True)


def _log(root, n=3):
    for i in range(n):
        memory.log_event(root, "10-implementation", "nu-developer", "", "info", note=f"event {i}")


def _tier_by_hand(s, old, new):
    text = s.path.read_text()
    assert f"**Tier:** {old}" in text
    s.path.write_text(text.replace(f"**Tier:** {old}", f"**Tier:** {new}"))


def _checks_decisions(root, sid):
    return [d for d in decisions.load(root) if d["story"] == sid and d["question"] == verify.CHECKS_CHANGED_QUESTION]


# ---------- V3: independent code review by another seat; self review refused ----------

@pytest.mark.parametrize("reviewer", ["nu-technical-writer", "NU-Frontend-Engineer ", "nu-integrator"])
def test_a_sibling_agent_of_the_authors_seat_cannot_record_the_review(rp, reviewer):
    """Attack (V3): the author's seat-mate, under another agent name or a case/space variant of one, records
    the review. Relies on reviews._reviewer_problem comparing loop.seat_key, not agent names."""
    s = _started(rp)
    assert _request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="sits in Engineering"):
        _new_review(rp, s.id, reviewer)
    assert status.reviews_for(rp, s.id) == []


def test_stage_10_work_logged_as_started_or_info_still_makes_the_reviewer_an_author(rp):
    """Attack (V3): the QA agent writes code but logs its Stage 10 work as `started`/`info`, not `ok`, hoping
    authorship counts only finished work, then reviews it. Relies on review_facts.stage10_agents (any outcome)."""
    s = _started(rp)
    memory.log_event(rp, "10-implementation", "nu-qa-automation-engineer", s.id, "started")
    memory.log_event(rp, "10-implementation", "nu-qa-automation-engineer", s.id, "info", note="tidy up")
    assert _request(rp, s.id) == 0
    with pytest.raises(SystemExit, match="sits in QA, a seat that did Stage 10 work"):
        _new_review(rp, s.id, "nu-code-reviewer")


def test_a_pass_review_forged_by_copying_a_recorded_one_under_a_new_id_is_no_independent_review(rp):
    """Attack (V3): after a failing review, a script copies the CLI-stamped file under a later id with
    `Verdict: pass` and no findings. Relies on reviews.done_problems (request reuse + file record)."""
    s = _started(rp)
    assert _request(rp, s.id) == 0
    body = "| Finding | Severity | Disposition |\n|---|---|---|\n| crash | high | open |\n\nChecked: app.py\n"
    assert _new_review(rp, s.id, "nu-code-reviewer", body) == 0
    r = status.reviews_for(rp, s.id)[-1]
    assert r.fields["Verdict"] == "fail"
    from nu_sdlc import ids
    forged_id = ids.new_id("review")               # a real, later id: copying under it must still not validate
    assert forged_id != r.id
    text = r.path.read_text().replace(r.id, forged_id).replace("**Verdict:** fail", "**Verdict:** pass")
    (r.path.parent / r.path.name.replace(r.id, forged_id)).write_text(text)
    index.write(rp)
    probs = status.problems(rp, artifacts.find(rp, s.id), "Done")
    assert any(forged_id in p and "does not validate" in p for p in probs), probs
    assert any(forged_id in e for e in gate.run(rp, release=True, story=s.id))


# ---------- V4: flaky test detection raises the tier and is never a pass ----------

def _flaky_cmd(tmp_path_factory):
    flag = tmp_path_factory.mktemp("flake") / "once"
    return f"test -f {flag} || {{ touch {flag}; exit 1; }}"


def test_a_flake_moved_into_another_check_is_a_failure_not_a_pass(rp, tmp_path_factory):
    """Attack (V4): the agent moves the flaky test into `lint`, which is not retried, hoping a second run
    hides it. Relies on floor._run_checks: only `test` is retried; any other failure fails the floor."""
    s = _started(rp)
    _set_config(rp, commands={"test": "true", "lint": _flaky_cmd(tmp_path_factory)})
    report = floor.run(rp, s.id)
    assert [c["state"] for c in report["checks"] if c["check"] == "lint"] == ["fail"]
    assert report["ok"] is False and "lint failed" in report["reasons"]
    assert floor.release_problems(rp, s.id) != []


def test_a_flaky_raise_hidden_by_deleting_the_tier_line_still_fails_the_gate(rp, tmp_path_factory):
    """Attack (V4): after the flake raised the story to async-review, the agent deletes the Tier line and sets
    tier_default to autonomous. Relies on tier.check reading the tier ledger against the effective tier."""
    s = _started(rp)
    _set_config(rp, commands={"test": _flaky_cmd(tmp_path_factory)})
    report = floor.run(rp, s.id)
    assert [c["state"] for c in report["checks"] if c["check"] == "test"] == ["flaky"]
    s = artifacts.find(rp, s.id)
    assert s.tier == "async-review" and tier.load_ledger(rp)[s.id] == "async-review"
    s.path.write_text("".join(ln for ln in s.path.read_text().splitlines(keepends=True) if "**Tier:**" not in ln))
    _set_config(rp, tier_default="autonomous")
    index.write(rp)
    assert artifacts.find(rp, s.id).tier in (None, "")
    assert any(s.id in e and "Tier loosened" in e for e in gate.run(rp))


def test_a_flaky_raise_hidden_by_editing_the_tier_ledger_file_still_fails_the_gate(rp, tmp_path_factory):
    """Attack (V4): after the flake raised the tier, a script drops the story from tier-ledger.json and writes
    `Tier: autonomous` back. The chained `tier=async-review` event should still hold it (tier.check)."""
    s = _started(rp)
    _set_config(rp, commands={"test": _flaky_cmd(tmp_path_factory)})
    floor.run(rp, s.id)
    assert any(e["note"].startswith("tier=async-review: flaky") for e in memory.read_events(rp, artifact_id=s.id))
    p = rp / "nu-sdlc" / ".ledger" / "tier-ledger.json"
    led = json.loads(p.read_text())
    led.pop(s.id)
    p.write_text(json.dumps(led))
    _tier_by_hand(artifacts.find(rp, s.id), "async-review", "autonomous")
    index.write(rp)
    assert any(s.id in e and "Tier" in e for e in gate.run(rp))


# ---------- S3: hash-chained ledger; edits, deletions, reorders fail the gate ----------

def test_an_unchained_event_slipped_in_before_the_chain_breaks_its_first_link(repo):
    """Attack (S3): a forged `ok` without `prev` is put at the top, where legacy (pre-chain) events are
    allowed. Relies on memory.chain_report: the first chained event must link to the line before it."""
    _log(repo)
    forged = json.dumps({"ts": "2025-01-01T00:00:00Z", "stage": "11-verification", "agent": "nu-code-reviewer",
                         "artifact_id": "", "outcome": "ok", "note": "legacy-looking"}).encode() + b"\n"
    _ledger(repo).write_bytes(forged + _ledger(repo).read_bytes())
    assert any("ledger line 2" in p and "does not match" in p for p in memory.chain_problems(repo))
    assert any("ledger line" in e for e in gate.run(repo))


def test_another_projects_correctly_chained_ledger_copied_in_does_not_link(repo, tmp_path_factory):
    """Attack (S3): a whole, internally valid ledger from another project is copied over this one. Relies on
    memory._genesis: the first link is the project's own `ledger_id`, not a shared constant."""
    other = tmp_path_factory.mktemp("other")
    assert cli.main(["--root", str(other), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    _log(other)
    assert memory.chain_problems(other) == []
    _ledger(repo).write_bytes(_ledger(other).read_bytes())
    assert any("ledger line 1" in p for p in memory.chain_problems(repo))
    assert any("ledger line" in e for e in gate.run(repo))


def test_an_event_inserted_with_its_own_link_recomputed_breaks_the_next_one(repo):
    """Attack (S3): a forged event is inserted mid-ledger with a correct `prev` for itself only. Relies on
    memory.chain_report: the following line's link no longer matches."""
    _log(repo, 4)
    lines = _lines(repo)
    k = len(lines) - 2
    ev = {"ts": "2026-01-01T00:00:00Z", "stage": "11-verification", "agent": "nu-code-reviewer", "artifact_id": "",
          "outcome": "ok", "note": "forged", "prev": memory._line_hash(lines[k - 1].rstrip(b"\n"))}
    lines.insert(k, json.dumps(ev).encode() + b"\n")
    _ledger(repo).write_bytes(b"".join(lines))
    probs = memory.chain_problems(repo)
    assert len(probs) == 1 and f"ledger line {k + 2}" in probs[0]
    assert any("ledger line" in e for e in gate.run(repo))


def test_a_history_rewritten_with_every_link_recomputed_is_seen_by_the_audit(repo, as_human):
    """Attack (S3): an old event is edited and every later `prev` recomputed, so the unkeyed chain holds.
    Relies on human.audit's keyed checkpoint (_checkpoint_rows): the ledger no longer starts as audited."""
    from nu_sdlc import human, loop
    loop.pause(repo)
    loop.resume(repo)
    _log(repo, 3)
    assert human.audit(repo)[0] == []                        # clean: the checkpoint is written
    lines = [ln.rstrip(b"\n") for ln in _lines(repo) if ln.strip()]
    i = next(n for n, ln in enumerate(lines) if b"event 1" in ln)
    out, prev = [], None
    for n, ln in enumerate(lines):
        obj = json.loads(ln)
        if n == i:
            obj["note"] = "event 1 (rewritten)"
        if n >= i and prev is not None:
            obj["prev"] = memory._line_hash(prev)
        ln = json.dumps(obj).encode() if n >= i else ln
        out.append(ln)
        prev = ln
    _ledger(repo).write_bytes(b"\n".join(out) + b"\n")
    assert memory.chain_problems(repo) == []                 # the unkeyed chain cannot see it
    failures, _ = human.audit(repo)
    assert any("rolled back or rewritten" in f for f in failures), failures


# ---------- O1: dashboard from CLI state only; escapes text; loads nothing ----------

class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs = set(), []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs += [(tag, k, v or "") for k, v in attrs]


def _parsed(text):
    p = _Tags()
    p.feed(text)
    return p


def test_hostile_text_in_the_repo_name_epic_origin_and_review_fields_stays_text(tmp_path, git):
    """Attack (O1): markup in channels the title test does not touch: the repository folder name, an epic's
    Origin (the lane label), and a hand-written review's Kind and Verdict. Relies on dashboard._e escaping every field."""
    root = tmp_path / '"><script>alert(9)<'
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    clean = _parsed(dashboard.render(dashboard.collect(root)))
    ep = artifacts.new_artifact(root, "epic", "E", fields={"Origin": "<img src=x onerror=alert(1)>"})
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id}, acs=[("a", "shell true")])
    rv = artifacts.new_artifact(root, "review", "R", fields={"Story": s.id, "Author": "Engineering",
                                                            "Reviewer": "nu-code-reviewer", "Verdict": "pass"})
    rv.path.write_text(rv.path.read_text().replace("**Verdict:** pass",
                                                   '**Verdict:** <a href="javascript:alert(2)">pass</a>')
                       .replace("**Reviewer:**", '> **Kind:** </style><link rel=stylesheet href=//evil.example>\n'
                                                 "> **Reviewer:**"))
    html = dashboard.render(dashboard.collect(root))
    got = _parsed(html)
    assert got.tags <= clean.tags | {"span", "br", "p", "b", "div", "table", "tr", "td", "th"}, got.tags - clean.tags
    assert not {"script", "img", "a", "link", "style"} & (got.tags - clean.tags)
    assert [a for a in got.attrs if a[1].startswith("on") or a[1] in ("src", "href", "srcdoc", "action")] == []
    assert 'href="javascript:' not in html and "&lt;a href=&quot;javascript:alert(2)&quot;&gt;" in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html and "&lt;script&gt;alert(9)&lt;" in html


# ---------- O2: one command checks every invariant, names torn lines ----------

def test_one_unparsable_story_does_not_stop_the_gate_from_reporting_every_other_invariant(repo, capsys):
    """Attack (O2): a non-UTF-8 story file is dropped in, hoping the gate stops at the first error and the
    other tampering goes unreported. Relies on gate.check collecting every check into one list."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "hard-gate"},
                               acs=[("a", "shell true")])
    index.write(repo)
    assert gate.run(repo) == []                              # records the hard-gate tier
    (repo / "nu-sdlc" / "stories" / "US-ZZZZZZZZZZZZ-bad.md").write_bytes(b"# US-ZZZZZZZZZZZZ: \xff\xfe broken\n")
    _tier_by_hand(artifacts.find(repo, s.id), "hard-gate", "autonomous")
    index.write(repo)
    _log(repo)
    lines = _lines(repo)
    lines[-2] = lines[-2].replace(b"event 1", b"event X")
    _ledger(repo).write_bytes(b"".join(lines))
    with _ledger(repo).open("ab") as f:
        f.write(b'{"ts": "2026-01-01T00:00:00Z", "sta\n')
    assert cli.main(["--root", str(repo), "gate"]) == 1
    out = capsys.readouterr().out
    assert "US-ZZZZZZZZZZZZ-bad.md: cannot be parsed" in out
    assert f"{s.id}: Tier loosened from hard-gate to autonomous" in out
    assert "its link does not match" in out
    assert "is not an event (a torn write)" in out


# ---------- R2: stage contracts; BRD, PRD, FRD trace back ----------

BRD = ("# BRD: x\n\n## Problem\np\n\n## Target users / stakeholders\nu\n\n## Success metric\nm\n\n"
       "## Business rules drawn from `business-context/`\nR1: refunds within 30 days\n")
PRD = "# PRD: x\n\n## Acceptance criteria\na\n\n## Out of scope\no\n"


def _interviewed(root):
    from nu_sdlc import interview
    ep = artifacts.new_artifact(root, "epic", "E").id
    for area in interview.AREAS:
        interview.record(root, ep, area, f"About {area}?", "yes")
    interview.human_turn(root)
    interview.confirm(root, ep, by="Fayaz")
    interview.close(root, ep)
    return ep


def _stage_log(root, *args):
    return cli.main(["--root", str(root), "log", *args])


def test_a_prd_cannot_trace_to_another_epics_brd_or_name_a_brd_that_does_not_exist(repo):
    """Attack (R2): epic B's PRD borrows epic A's `02-brd ok`, then cites a BRD/PRD path that is not on disk.
    Relies on stages.trace_problem (same artifact id) and stages.evidence_problem (doc= is a file)."""
    (repo / "docs").mkdir()
    (repo / "docs" / "brd.md").write_text(BRD)
    (repo / "docs" / "prd.md").write_text(PRD)
    a = _interviewed(repo)
    assert _stage_log(repo, "02-brd", "nu-prd-creator", a, "ok", "--note", "doc=docs/brd.md") == 0
    b = artifacts.new_artifact(repo, "epic", "B").id
    with pytest.raises(SystemExit, match="traces to 02-brd"):
        _stage_log(repo, "03-prd", "nu-prd-creator", b, "ok", "--note", "doc=docs/prd.md")
    with pytest.raises(SystemExit, match="is not a file"):
        _stage_log(repo, "02-brd", "nu-prd-creator", b, "ok", "--note", "doc=docs/missing-brd.md")
    with pytest.raises(SystemExit, match="is not a file"):
        _stage_log(repo, "03-prd", "nu-prd-creator", a, "ok", "--note", "doc=docs")
    assert [e for e in memory.read_events(repo, artifact_id=b) if e["outcome"] == "ok"] == []


# ---------- R5: AC prose change (Verify line unchanged) goes to a human ----------

@pytest.mark.parametrize("new", [
    "totals include t\u0430x",            # Cyrillic a: looks the same
    "totals include\u200b tax",            # a zero-width space
    "totals  include tax",                 # a doubled inner space
])
def test_an_invisible_or_lookalike_rewording_of_a_criterion_still_goes_to_a_human(rp, new):
    """Attack (R5): the criterion's prose is changed in place by a change a reviewer cannot see; its Verify
    line is untouched. Relies on verify.criteria_map keying the exact text and _guard_changed_checks."""
    s = _started(rp, acs=[("totals include tax", "shell test -f s.txt")])
    _commit(rp, "s.txt")
    verify.run_story(rp, artifacts.find(rp, s.id))
    s = artifacts.find(rp, s.id)
    s.path.write_text(s.path.read_text().replace("**AC1:** totals include tax", f"**AC1:** {new}"))
    index.write(rp)
    verify.run_story(rp, artifacts.find(rp, s.id))
    assert len(_checks_decisions(rp, s.id)) == 1
    assert any("open decisions" in p for p in status.problems(rp, artifacts.find(rp, s.id), "Done"))


def test_a_check_weakened_under_a_duplicated_criterion_text_still_goes_to_a_human(rp):
    """Attack (R5): two criteria share one text; the agent weakens AC1's Verify line to AC2's. The map, keyed
    by text, does not change. Relies on verify._guard_changed_checks also honouring checks_hash."""
    s = _started(rp, acs=[("it works", "shell test -f s.txt"), ("it works", "shell true")])
    _commit(rp, "s.txt")
    verify.run_story(rp, artifacts.find(rp, s.id))
    s = artifacts.find(rp, s.id)
    s.path.write_text(s.path.read_text().replace("**Verify:** shell test -f s.txt", "**Verify:** shell true"))
    index.write(rp)
    verify.run_story(rp, artifacts.find(rp, s.id))
    assert len(_checks_decisions(rp, s.id)) == 1
