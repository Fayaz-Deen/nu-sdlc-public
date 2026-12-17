"""Adversarial probes for readiness A1, A2, A3, E5, C2 and C3: each test attacks one control by a route the
named tests do not take, and asserts the control refuses it or the gate fails."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, branch, claims, cli, codemap, floor, gate, index, loop, memory,  # noqa: E402
                     release, status, tier, verify)
from conftest import code_review, enroll_if_requested, run_git  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def _config(root, **changes):
    p = root / "nu-sdlc" / "config.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), **changes}))


@pytest.fixture
def rp(repo):
    """A product repo whose test command passes; the state folder stays out of the story's commits."""
    _config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


@pytest.fixture
def plain(tmp_path, request):
    """A state root outside git with the shipped stage registry (as in test_recovery / test_loop)."""
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    (tmp_path / "nu-sdlc" / "stage-registry.json").write_text(
        (REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    return enroll_if_requested(request, tmp_path)


def _plain_story(root, title="S"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    index.write(root)
    return s


def _commit(root, message="work"):
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", message)


def _started(root, radius, tier_="autonomous", verify_line="shell true"):
    """A story In Progress the way the CLI gets it there: Ready, then its branch."""
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": tier_, "Blast-Radius": radius},
                               acs=[("it works", verify_line)])
    assert status.transition(root, s.id, "Ready") == []
    branch.start(root, s.id)
    assert status.transition(root, s.id, "In Progress") == []
    index.write(root)
    return artifacts.find(root, s.id)


def _write(root, rel, text="x\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


# ---------- A1: Blast-Radius declared and measured ----------

def test_a_sibling_path_that_only_shares_the_radius_prefix_is_undeclared(rp):
    """Attack (A1): radius `src/api` and the change lands in `src/api_admin.py`, a string-prefix sibling.
    release.undeclared / paths.covers compare by path segment, so the release gate refuses it."""
    _write(rp, "src/api/x.py")
    _commit(rp, "base")
    s = _started(rp, "src/api")
    _write(rp, "src/api/x.py", "y\n")
    _write(rp, "src/api_admin.py")
    _commit(rp)
    out, _ = release.undeclared(rp, artifacts.find(rp, s.id))
    assert out == ["src/api_admin.py"]
    errs = release.coverage_problems(rp, artifacts.find(rp, s.id))
    assert any("src/api_admin.py" in e and "Blast-Radius" in e for e in errs), errs


def test_a_write_through_a_symlink_inside_the_radius_is_measured_at_its_target(rp):
    """Attack (A1): a symlink inside the declared folder points at an undeclared file; the agent writes
    through the link. gitio.measure sees the target change and release.coverage_problems refuses it."""
    _write(rp, "lib/secret.py", "KEY = 1\n")
    (rp / "src").mkdir()
    os.symlink("../lib/secret.py", rp / "src" / "link.py")
    _commit(rp, "base with a link")
    s = _started(rp, "src/")
    (rp / "src" / "link.py").write_text("KEY = 2\n")          # follows the link
    _write(rp, "src/own.py")
    _commit(rp)
    errs = release.coverage_problems(rp, artifacts.find(rp, s.id))
    assert any("lib/secret.py" in e and "Blast-Radius" in e for e in errs), errs


def test_the_field_command_refuses_a_radius_widened_to_the_whole_repo_by_another_spelling(rp):
    """Attack (A1): after the change left the radius, the agent widens it with `nu-sdlc field` to `src/..`,
    `./` or `lib/../..`. cli._blast_radius_value (paths.normalise / too_wide) refuses every spelling."""
    s = _started(rp, "s.txt")
    _write(rp, "s.txt")
    _write(rp, "lib/x.py")
    _commit(rp)
    before = artifacts.find(rp, s.id).fields["Blast-Radius"]
    for value in ("s.txt, ./", "s.txt, src/..", "s.txt, lib/../..", "s.txt, /lib", "s.txt, */x.py"):
        with pytest.raises(SystemExit):
            cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", value])
    assert artifacts.find(rp, s.id).fields["Blast-Radius"] == before
    assert any("lib/x.py" in e for e in release.coverage_problems(rp, artifacts.find(rp, s.id)))


def test_a_blast_radius_widened_by_a_script_outside_the_cli_does_not_reach_done(rp):
    """Attack (A1): a same-user script rewrites the story file's Blast-Radius line to cover an undeclared path,
    bypassing `nu-sdlc field` and its ledger event, then the story runs to Done. Relies on release.coverage_problems."""
    s = _started(rp, "s.txt")
    assert cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", "s.txt"]) == 0   # the radius on record
    _write(rp, "s.txt")
    _write(rp, "lib/x.py")
    _commit(rp)
    s = artifacts.find(rp, s.id)
    s.path.write_text(s.path.read_text().replace("**Blast-Radius:** s.txt", "**Blast-Radius:** s.txt, lib/"))
    index.write(rp)
    assert floor.run(rp, s.id)["ok"]
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    assert status.transition(rp, s.id, "Verified") == []
    code_review(rp, s.id)
    index.write(rp)
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--no-ff", "-m", f"merge {s.id}", branch.recorded_start(rp, s.id)[0])
    errs = status.transition(rp, s.id, "Done") + gate.run(rp, release=True, story=s.id)
    assert any("lib/x.py" in e or "Blast-Radius" in e for e in errs), errs


def _cli_story(root, *extra, tier_="autonomous"):
    """A story as an agent creates it: through `nu-sdlc new`, so its creation is on record."""
    ep = artifacts.new_artifact(root, "epic", "E")
    assert cli.main(["--root", str(root), "new", "story", "S", "--epic", ep.id, "--tier", tier_, "--ac", "a",
                     "--verify", "shell true", *extra]) == 0
    return artifacts.load_all(root, "story")[-1]


@pytest.mark.parametrize("extra", [(), ("--field", "Blast-Radius=s.txt")])
def test_a_radius_a_script_writes_into_a_new_story_fails_the_gate(rp, extra):
    """Attack (A1): the story was created with no radius, or a narrow one, and `nu-sdlc field` never ran; a
    script writes a wide one into the file. `new story` puts the radius on record, also when there is none."""
    s = _cli_story(rp, *extra)
    assert not any("Blast-Radius" in e for e in gate.run(rp))
    artifacts.set_field(s, "Blast-Radius", "lib/, src/")
    index.write(rp)
    assert any("Blast-Radius" in e and "on record" in e for e in gate.run(rp))
    assert cli.main(["--root", str(rp), "field", s.id, "Blast-Radius", "lib/"]) == 0      # the CLI's own route
    assert not any("Blast-Radius" in e for e in gate.run(rp))


# ---------- A2: sensitive paths raise the tier; tier never lowers ----------

def test_deleting_a_sensitive_file_raises_the_tier(rp):
    """Attack (A2): the change touches auth code only by deleting it, hoping a removal is not a change.
    gitio.measure keeps deletions and floor._raise_for_sensitive raises the story to async-review."""
    _write(rp, "src/auth/login.py")
    _commit(rp, "base")
    s = _started(rp, "src/")
    (rp / "src" / "auth" / "login.py").unlink()
    _write(rp, "src/ui.py")
    _commit(rp)
    floor.run(rp, s.id)
    assert artifacts.find(rp, s.id).tier == "async-review"
    assert tier.load_ledger(rp)[s.id] == "async-review"


def test_the_tier_command_cannot_lower_a_tier_the_floor_raised(rp):
    """Attack (A2): after the floor raised the tier for a sensitive path, the agent calls `nu-sdlc tier`
    to put it back. artifacts.set_tier refuses to loosen; the file, the tier ledger and the events keep it."""
    s = _started(rp, "s.txt, src/")
    _write(rp, "src/payments/charge.py")
    _commit(rp)
    floor.run(rp, s.id)
    assert artifacts.find(rp, s.id).tier == "async-review"
    before = len(memory.read_events(rp, artifact_id=s.id))
    with pytest.raises(SystemExit, match="tier may only tighten"):
        cli.main(["--root", str(rp), "tier", s.id, "autonomous", "--by", "nu-architect"])
    assert artifacts.find(rp, s.id).tier == "async-review"
    assert tier.load_ledger(rp)[s.id] == "async-review"
    added = memory.read_events(rp, artifact_id=s.id)[before:]
    # the refusal itself is on record under the reserved name (IG2), and nothing else: no tier record
    assert [(e["agent"], e["note"]) for e in added] == \
        [("nu-sdlc", "tier lowering refused from=async-review to=autonomous by=nu-architect")]
    assert not any("Tier" in e for e in gate.run(rp))


def test_deleting_the_tier_ledger_does_not_let_a_hand_lowered_tier_pass_the_gate(rp):
    """Attack (A2): the agent deletes the tier ledger, then writes the old tier back into the story file.
    Relies on tier.check (part of gate.run)."""
    s = _started(rp, "s.txt, src/")
    _write(rp, "src/auth/login.py")
    _commit(rp)
    floor.run(rp, s.id)
    s = artifacts.find(rp, s.id)
    assert s.tier == "async-review"
    (rp / "nu-sdlc" / ".ledger" / "tier-ledger.json").unlink()
    s.path.write_text(s.path.read_text().replace("**Tier:** async-review", "**Tier:** autonomous"))
    index.write(rp)
    assert any(s.id in e and "Tier" in e for e in gate.run(rp))


@pytest.mark.parametrize("ledger", ["deleted", "edited"])
def test_the_tier_a_story_was_created_with_holds_without_the_tier_ledger(rp, ledger):
    """Attack (A2): no raise ever happened; the story was created hard-gate. A script removes or edits the
    tier ledger (outside the chain) and lowers the Tier line. The chained creation event still holds it."""
    s = _cli_story(rp, tier_="hard-gate")
    assert not any("Tier" in e for e in gate.run(rp))
    f = rp / "nu-sdlc" / ".ledger" / "tier-ledger.json"
    f.unlink(missing_ok=True)
    if ledger == "edited":
        f.write_text(json.dumps({s.id: "autonomous"}))
    s.path.write_text(s.path.read_text().replace("**Tier:** hard-gate", "**Tier:** autonomous"))
    index.write(rp)
    assert any(s.id in e and "Tier loosened from hard-gate" in e for e in gate.run(rp))


def test_an_adopted_in_flight_story_has_its_tier_and_radius_on_record(rp):
    """Attack (A1, A2): `adopt` opens stories without `new story`; a script lowers the tier and writes a radius."""
    (rp / "app.py").write_text("VALUE = 2\n")                 # uncommitted work: one in-flight story
    assert cli.main(["--root", str(rp), "adopt"]) == 0
    (s,) = [x for x in artifacts.load_all(rp, "story") if x.fields.get("Origin") == "in-flight"]
    before = gate.run(rp)
    assert not any("Tier" in e or "Blast-Radius" in e for e in before), before
    (rp / "nu-sdlc" / ".ledger" / "tier-ledger.json").unlink(missing_ok=True)
    s.path.write_text(s.path.read_text().replace("**Tier:** async-review", "**Tier:** autonomous"))
    artifacts.set_field(artifacts.find(rp, s.id), "Blast-Radius", "src/")
    index.write(rp)
    errs = gate.run(rp)
    assert any("Tier loosened" in e for e in errs) and any("Blast-Radius" in e for e in errs)


def test_a_plan_naming_a_sensitive_path_as_a_bare_string_is_not_autonomous():
    """Attack (A2): the plan gives a task's `paths` as one string, not a list. Relies on graph.validate's
    sensitive-path minimum (_sensitive_hit)."""
    from test_graph import check, plan_ui
    p = plan_ui()
    p["tasks"][0]["paths"] = "payments.py"
    out = check(p)
    assert not out["ok"] and any("T1" in e for e in out["errors"]), out


# ---------- A3: the codebase index ----------

_LAYERED = {"web/view.py": "import db.models\n", "db/__init__.py": "", "db/models.py": "X = 1\n",
            "tests/test_models.py": "from db import models\n"}
_RULES = [{"name": "no web to db", "from": "web/*", "not_to": "db/*"}]


def _layered(root):
    for rel, text in _LAYERED.items():
        _write(root, rel, text)
    _commit(root, "layers")


def test_a_forged_index_for_an_older_commit_is_rebuilt_not_trusted(rp):
    """Attack (A3): a script writes codemap.json with no imports, stamped with the previous commit, hoping the
    floor's architecture check and `codemap impact` read it. codemap.load rebuilds an index whose head is not HEAD."""
    old = run_git(rp, "rev-parse", "HEAD")
    _layered(rp)
    codemap.path(rp).write_text(json.dumps({"head": old, "files": 0, "imports": {}, "dependents": {}, "tests": {}}))
    assert codemap.boundary_problems(rp, _RULES, ["web/view.py"]) == [
        "architecture rule 'no web to db': web/view.py imports db/models.py"]
    out = codemap.impact(rp, ["db/models.py"])
    assert out["dependents"] == ["web/view.py"] and out["tests"] == ["tests/test_models.py"]
    assert json.loads(codemap.path(rp).read_text())["head"] == run_git(rp, "rev-parse", "HEAD")


def test_a_forged_index_stamped_with_the_current_head_does_not_hide_a_forbidden_import(rp):
    """Attack (A3): a script empties the imports of codemap.json and keeps `head` = HEAD. Relies on
    codemap.load / boundary_problems."""
    _layered(rp)
    data = codemap.load(rp)
    codemap.path(rp).write_text(json.dumps({**data, "imports": {}, "dependents": {}, "tests": {}}))
    assert codemap.boundary_problems(rp, _RULES, ["web/view.py"]) != []


# ---------- E5: fencing of late writes; log renews the lease ----------

def test_a_log_from_another_claimant_cannot_renew_or_take_a_live_lease(plain):
    """Attack (E5): worker w2 logs about a story w1 holds, to steal or extend its lease. claims.heartbeat
    refuses another claimant's live lease; nothing is written and w1's lease is unchanged."""
    a = _plain_story(plain)
    claims.add(plain, [a.id], "w1", now=time.time() - 3600)
    lease = claims.active(plain)[a.id]
    before = len(memory.read_events(plain))
    with pytest.raises(SystemExit, match="claimed by w1, not w2"):
        cli.main(["--root", str(plain), "log", "10-implementation", "nu-developer", a.id, "info", "--claimant", "w2"])
    added = memory.read_events(plain)[before:]             # only the CLI's records of the refusal (E2: lease, E5: write)
    assert [(e["agent"], e["note"]) for e in added] == [("nu-sdlc", "claim refused reason=fenced by=w2 holder=w1"),
                                                        ("nu-sdlc", "fenced write refused by=w2 holder=w1")]
    assert claims.active(plain)[a.id] == lease


def test_a_late_log_after_the_lease_expired_does_not_bring_the_claim_back(plain):
    """Attack (E5): a dead run's worker wakes after its lease ran out and nobody reclaimed the story. With its
    name it is fenced (claims.heartbeat); without it, the plain log's heartbeat (claims.renew) revives nothing."""
    a = _plain_story(plain)
    claims.add(plain, [a.id], "w1", now=time.time() - 3 * 3600)
    assert a.id not in claims.active(plain)
    before = len(memory.read_events(plain))
    with pytest.raises(SystemExit, match="holds no live claim"):
        cli.main(["--root", str(plain), "log", "10-implementation", "nu-developer", a.id, "info", "--claimant", "w1"])
    added = memory.read_events(plain)[before:]             # only the CLI's records of the refusal (E2: lease, E5: write)
    assert [(e["agent"], e["note"]) for e in added] == [("nu-sdlc", "claim refused reason=fenced by=w1 holder=none"),
                                                        ("nu-sdlc", "fenced write refused by=w1 holder=none")]
    assert cli.main(["--root", str(plain), "log", "10-implementation", "nu-developer", a.id, "info"]) == 0
    assert a.id not in claims.active(plain)
    assert [w["story"] for w in loop.next_stories(plain, 1, "w2")[1]["stories"]] == [a.id]
    assert claims.active(plain)[a.id]["claimant"] == "w2"


# ---------- C2: torn ledger lines ----------

def test_an_event_overwritten_to_look_like_a_torn_write_breaks_the_chain(rp):
    """Attack (C2): a script cuts an earlier event short so it reads as a crash's partial line the readers skip.
    A crash only tears the last line; memory.chain_problems (in gate.run) names the broken link."""
    for n in range(3):
        memory.log_event(rp, "10-implementation", "nu-developer", "", "info", note=f"event {n}")
    p = rp / "nu-sdlc" / ".ledger" / "events.jsonl"
    lines = p.read_bytes().split(b"\n")
    target = next(i for i, ln in enumerate(lines) if b"event 1" in ln)
    lines[target] = lines[target][: len(lines[target]) // 2]
    p.write_bytes(b"\n".join(lines))
    memory.log_event(rp, "10-implementation", "nu-developer", "", "info", note="after")
    report = memory.chain_report(rp)
    assert report["partial"] == [target + 1]
    assert any(f"ledger line {target + 2}" in x for x in report["problems"]), report
    assert any("link does not match" in e for e in gate.run(rp))


def test_an_event_appended_past_a_torn_line_without_linking_to_it_is_refused(rp):
    """Attack (C2): after a crash tore the last line, a script appends a chained event that links to the whole
    line before the tear, so the tear can later be cut without trace. memory.chain_report refuses the link."""
    import hashlib
    memory.log_event(rp, "10-implementation", "nu-developer", "", "info", note="whole")
    p = rp / "nu-sdlc" / ".ledger" / "events.jsonl"
    whole = [ln for ln in p.read_bytes().split(b"\n") if ln.strip()][-1]
    with p.open("ab") as fh:
        fh.write(b'{"agent": "dying", "note": "torn')
    forged = {"agent": "x", "artifact_id": "", "note": "skip the tear", "outcome": "info",
              "stage": "10-implementation", "ts": "2026-12-16T00:00:00Z", "prev": hashlib.sha256(whole).hexdigest()}
    with p.open("ab") as fh:
        fh.write(b"\n" + json.dumps(forged).encode() + b"\n")
    assert memory.chain_problems(rp), memory.chain_report(rp)


# ---------- C3: a merge conflict routes the story back to Stage 10 ----------

def _verified(root):
    s = _plain_story(root)
    for t in ("Ready", "In Progress"):
        assert status.transition(root, s.id, t) == []
    assert verify.run_story(root, artifacts.find(root, s.id))["all_pass"]
    assert status.transition(root, s.id, "Verified") == []
    return artifacts.find(root, s.id)


def test_a_story_sent_back_by_a_conflict_cannot_skip_stage_11_on_its_old_evidence(plain):
    """Attack (C3): right after the conflict route, the agent moves the story straight on to Verified and Done
    without running verify again. The route cleared the Verified lines (status.transition) and Done is no
    move from In Progress."""
    s = _verified(plain)
    assert loop.route_failure(plain, "10-implementation", s.id, note="merge conflict: calc.py")["status"] == "In Progress"
    assert status.transition(plain, s.id, "Done")
    errs = status.transition(plain, s.id, "Verified")
    assert any("AC1 not verified" in e for e in errs), errs
    assert artifacts.find(plain, s.id).status == "In Progress"


def test_verified_lines_replayed_onto_the_conflict_resolution_commit_do_not_reach_done(rp):
    """Attack (C3): the conflict is resolved with a new commit that breaks the criterion; a script writes the old
    `Verified: yes` lines back and the story is pushed on. The release re-check (gate._recheck, then
    release.evidence_problem) runs the Verify line on the resolution commit and refuses the release and Done."""
    s = _started(rp, "s.txt", verify_line="shell grep -qx x s.txt")
    _write(rp, "s.txt", "x\n")
    _commit(rp)
    assert verify.run_story(rp, artifacts.find(rp, s.id))["all_pass"]
    assert status.transition(rp, s.id, "Verified") == []
    old = artifacts.find(rp, s.id).path.read_text()
    assert loop.route_failure(rp, "10-implementation", s.id, note="merge conflict: s.txt")["status"] == "In Progress"
    _write(rp, "s.txt", "resolved\n")
    _commit(rp, "resolve the conflict")
    s = artifacts.find(rp, s.id)
    stamp = [ln for ln in old.splitlines() if "Verified:" in ln]
    text = s.path.read_text()
    now = [ln for ln in text.splitlines() if "Verified:" in ln]
    assert stamp and len(stamp) == len(now) and stamp != now
    for new_line, old_line in zip(now, stamp):
        text = text.replace(new_line, old_line)
    s.path.write_text(text)
    index.write(rp)
    assert artifacts.find(rp, s.id).acs[0].passed                    # the file reads as verified again
    status.transition(rp, s.id, "Verified")
    assert floor.run(rp, s.id)["ok"]
    code_review(rp, s.id)
    index.write(rp)
    errs = gate.run(rp, release=True, story=s.id)
    assert any(s.id in e and "re-verify failed" in e for e in errs), errs
    run_git(rp, "switch", "-q", "main")
    run_git(rp, "merge", "-q", "--no-ff", "-m", f"merge {s.id}", branch.recorded_start(rp, s.id)[0])
    assert status.transition(rp, s.id, "Done")
    assert artifacts.find(rp, s.id).status != "Done"
