"""The trust boundary, as attacks (the security-hardening mission of 2026-12-09). Each test does what a
process running as the same operating-system user can do: write the ledger and the state files directly,
with the hash chain kept, never through a state command. It then asks the real gate, `status`, the
release record or the keyed audit what they make of it.

Three kinds of result are pinned here, and each test says which:
  refused   the CLI does not act on the forged state (the release record runs the gate again)
  detected  a check with the human's passphrase finds it (`human audit`, the human's next action)
  open      nothing without the passphrase can tell it from real work; `status` says so in its trust lines

A test marked `open` documents a limit of a same-user deployment. Closing it needs files the agent
cannot write (a separate operating-system user) or a release authority outside this machine (protected
branches on the git host); see docs/adaptive-orchestration/security-hardening/03-TRUST-BOUNDARY-DECISION.md."""
import hashlib
import json
import secrets
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import (artifacts, cli, findings, gate, human, index, loop, memory, release, review_facts,  # noqa: E402
                     scan, status)
from conftest import run_git  # noqa: E402


@pytest.fixture
def rp(repo):
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "true"}}))
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def append(root, stage, aid, note, agent="nu-sdlc", outcome="info"):
    """One ledger line written straight to the file, linked like the CLI's own: what a script can do."""
    led = root / "nu-sdlc" / ".ledger" / "events.jsonl"
    data = led.read_bytes() if led.exists() else b""
    lines = [ln for ln in data.split(b"\n") if ln.strip()]
    ev = {"agent": agent, "artifact_id": aid, "note": note, "outcome": outcome, "stage": stage,
          "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
          "prev": hashlib.sha256(lines[-1]).hexdigest() if lines else memory._genesis(root)}
    led.parent.mkdir(parents=True, exist_ok=True)
    with led.open("ab") as fh:
        fh.write((json.dumps(ev) + "\n").encode())


def story(root, verify_line="shell true"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": "src/"},
                               acs=[("it works", verify_line)])
    index.write(root)
    return s


def forge_done(root, s):
    """R-3: a whole history of a Done story with no state command: a commit straight on the base branch,
    then every record `transition`, `branch start`, `verify run`, `verify floor`, `review request`,
    `new review` and the release gate would have written, and the story file edited to match."""
    start = run_git(root, "rev-parse", "main")
    path = f"src/{s.id.lower()}.py"
    (root / "src").mkdir(exist_ok=True)
    (root / path).write_text("y = 2\n")
    run_git(root, "add", path)
    run_git(root, "commit", "-q", "-m", "straight onto main")
    tip = run_git(root, "rev-parse", "main")
    append(root, "10-implementation", s.id, f"branch feature/never-existed from main@{start}")
    append(root, "10-implementation", s.id, "integration local at branch start")
    append(root, "10-implementation", s.id, "", agent="nu-backend-engineer", outcome="ok")
    for old, new in (("Draft", "Ready"), ("Ready", "In Progress"), ("In Progress", "Verified"), ("Verified", "Done")):
        append(root, "loop", s.id, f"status {old} -> {new}")
    append(root, "11-verification", s.id, f"verify run commit={tip} pass=1 fail=")
    append(root, "11-verification", s.id, f"floor ok commit={tip}")
    body = f"No findings.\n\nChecked: {path}\n"
    paths, req, rid = hashlib.sha1(path.encode()).hexdigest(), secrets.token_hex(8), "RV-ZZZZZZZZZZZY"
    append(root, "11-verification", s.id,
           f"review requested kind=code id={req} by=nu-qa-reviewer commit={tip} paths={paths} patches=none")
    rv = root / "nu-sdlc" / "reviews" / f"{rid}-forged.md"
    rv.write_text(f"# {rid}: Forged review\n\n> **Story:** {s.id}\n> **Author:** Engineering\n"
                  f"> **Reviewer:** nu-code-reviewer\n> **Verdict:** pass\n> **Kind:** code\n> **Commit:** {tip}\n"
                  f"> **Paths-SHA1:** {paths}\n> **Request:** {req}\n> **Findings-SHA256:** {findings.findings_sha256(body)}\n"
                  f"> **Created:** {artifacts.today()}\n> **Created-by:** nu-sdlc new\n\n## Findings\n\n{body}")
    append(root, "11-verification", s.id, f"review file {rid} sha256={review_facts.normalised_sha256(rv.read_bytes())}")
    s.path.write_text(s.path.read_text().replace("> **Status:** Draft", "> **Status:** Done")
                      .replace("**Verified:** pending", f"**Verified:** yes ({artifacts.today()} @{tip[:7]})"))
    append(root, "12-release", "", f"release gate ok commit={tip}")
    index.write(root)
    return tip


def forge_release(root, name, tag="v9.9.9", *, enroll=False):
    """R-5: an authorization with a made-up check value, and the release record citing it. With `enroll`
    also an enrollment of `name` in config.json and the ledger, so a repository with no human gets one."""
    if enroll:
        fp = secrets.token_hex(8)
        cfg = root / "nu-sdlc" / "config.json"
        data = json.loads(cfg.read_text())
        data["humans"] = {name: {"fp": fp, "enrolled": human.now()}}
        cfg.write_text(json.dumps(data, indent=2) + "\n")
        append(root, "human", "", f"enroll {name} fp={fp}")
    tip = run_git(root, "rev-parse", "main")
    nonce = secrets.token_hex(8)
    prefix = hashlib.sha256((root / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes()).hexdigest()
    append(root, "human", "", f"auth release-record scope={tag}@{tip} by={name} nonce={nonce} prefix={prefix} mac={'0' * 64}")
    append(root, "12-release", "", f"release recorded {tag} commit={tip} auth={nonce}", agent=name)
    return tip


# ---------- open: a consistent forged history reaches RELEASE_READY ----------

def test_open_r3_a_consistent_forged_history_reaches_release_ready(rp, capsys):
    """open. Every record is one a process running as the user can write, and the Verify line truly
    passes; the gate, the scan and the release gate run again and find nothing. `status` says the state
    is evidence on record, not proof."""
    s = story(rp)
    forge_done(rp, s)
    assert gate.run(rp) == [] and scan.run(rp) == []
    assert gate.run(rp, release=True, story=s.id) == [] and gate.run(rp, release=True) == []
    assert status.completion(rp) == status.RELEASE_READY
    assert cli.main(["--root", str(rp), "status"]) == 0
    assert "not proof" in capsys.readouterr().out


# ---------- refused: the human is never asked to release a state that was not just checked ----------

def test_refused_r2_a_forged_ready_state_is_not_released(rp, as_human):
    """refused. The Verify line fails; the forged `release gate ok` makes the records read RELEASE_READY.
    The release record runs the gate again before it asks for the passphrase, and refuses."""
    as_human.enroll(rp)
    s = story(rp, verify_line="shell false")
    tip = forge_done(rp, s)
    assert status.completion(rp) == status.RELEASE_READY          # the records alone
    asked = len(as_human.prompts)
    with pytest.raises(SystemExit, match="release gate, run again"):
        release.record(rp, "v1.0.0")
    assert len(as_human.prompts) == asked                         # the human was never asked
    assert not release.released(rp, tip) and status.completion(rp) == status.FAILED
    assert not any(e["note"].startswith("auth release-record") for e in memory.read_events(rp, stage="human"))


def test_refused_a_base_whose_own_tests_fail_is_not_released(rp, as_human):
    """refused (audit R1, 2026-12-10). Every story passes its Verify lines, but a later commit on the
    base branch breaks the project's own test command. The repo-wide release gate runs that command on
    the tip, so the state is not RELEASE_READY and the human is never asked."""
    cfg = rp / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "test ! -f broken.txt"}}))
    as_human.enroll(rp)
    s = story(rp)
    forge_done(rp, s)
    (rp / "broken.txt").write_text("x\n")
    run_git(rp, "add", "broken.txt")
    run_git(rp, "commit", "-q", "-m", "an ordinary commit outside every story")
    errs = gate.run(rp, release=True)
    assert any("test command fails on main" in e for e in errs)
    assert status.completion(rp) == status.FAILED                 # `verify base fail` on the tip
    asked = len(as_human.prompts)
    with pytest.raises(SystemExit, match="test command fails"):
        release.record(rp, "v1.0.0")
    assert len(as_human.prompts) == asked
    (rp / "broken.txt").unlink()
    run_git(rp, "commit", "-qam", "fix")
    assert gate.run(rp, release=True) == [] and status.completion(rp) == status.RELEASE_READY


def test_the_release_gate_needs_a_test_command_unless_a_human_switched_it_off(rp):
    cfg = rp / "nu-sdlc" / "config.json"
    forge_done(rp, story(rp))
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {}}))
    assert any("none is set" in e for e in gate.run(rp, release=True))
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": None}}))
    assert gate.run(rp, release=True) == []


def test_refused_the_release_record_runs_only_on_the_base_tip(rp, as_human):
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    run_git(rp, "switch", "-q", "-c", "elsewhere")
    with pytest.raises(SystemExit, match="at its tip"):
        release.record(rp, "v1.0.0")


def test_refused_a_base_that_moves_while_the_passphrase_is_asked(rp, as_human, monkeypatch):
    as_human.enroll(rp)
    s = story(rp)
    forge_done(rp, s)
    real = human.authorize

    def and_a_commit_meanwhile(*a, **k):
        nonce = real(*a, **k)
        (rp / "late.txt").write_text("x\n")
        run_git(rp, "add", "late.txt")
        run_git(rp, "commit", "-q", "-m", "landed during the prompt")
        return nonce
    monkeypatch.setattr(human, "authorize", and_a_commit_meanwhile)
    with pytest.raises(SystemExit, match="the base branch's tip"):
        release.record(rp, "v1.0.0")
    assert not any(release._RECORD.match(e["note"]) for e in memory.read_events(rp, stage="12-release"))


# ---------- F-8: the release record is of exactly the state the human authorized ----------

def _state(root, rel):
    return root / "nu-sdlc" / rel


def _edit(path, old, new):
    path.write_text(path.read_text().replace(old, new, 1))


def _first(root, sub):
    return next((root / "nu-sdlc" / sub).glob("*.md"))


RACES = {
    "story status": lambda r: _edit(_first(r, "stories"), "**Status:** Done", "**Status:** Verified"),
    "acceptance criterion": lambda r: _edit(_first(r, "stories"), "- **AC1:** it works", "- **AC1:** it mostly works"),
    "verify line": lambda r: _edit(_first(r, "stories"), "**Verify:** shell true", "**Verify:** shell test 1 = 1"),
    "review record": lambda r: _edit(_first(r, "reviews"), "No findings.", "No findings, really."),
    "release configuration": lambda r: _edit(_state(r, "config.json"), '"test": "true"', '"test": "true && true"'),
    "decision": lambda r: _state(r, "decisions.jsonl").write_text('{"id": "DC-0000000000AA"}\n'),
    "ledger event": lambda r: memory.log_event(r, "11-verification", "nu-qa-reviewer", "", "info", note="late"),
    # audit R-5 (2026-12-10): the CLI's other state files decide a quick epic's fit, the plan, the pull
    # request route and a pause; they were outside the snapshot
    "interview": lambda r: (_state(r, "interviews").mkdir(exist_ok=True),
                            _state(r, "interviews/EP-0000000000AA.jsonl").write_text('{"kind": "fit"}\n')),
    "plan": lambda r: (_state(r, "plans").mkdir(exist_ok=True), _state(r, "plans/x.json").write_text("{}\n")),
    "pull request record": lambda r: (_state(r, "pr").mkdir(exist_ok=True), _state(r, "pr/x.md").write_text("x\n")),
    "pause": lambda r: _state(r, "paused.json").write_text('{"auth": "0000000000000000"}\n'),
}


@pytest.mark.parametrize("what", sorted(RACES))
def test_refused_release_state_changed_while_the_passphrase_is_asked(rp, as_human, monkeypatch, what):
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    real = human.authorize

    def and_a_change_meanwhile(*a, **k):
        nonce = real(*a, **k)
        RACES[what](rp)
        return nonce
    monkeypatch.setattr(human, "authorize", and_a_change_meanwhile)
    with pytest.raises(SystemExit, match="changed while the passphrase was asked"):
        release.record(rp, "v1.0.0")
    assert not any(release._RECORD.match(e["note"]) for e in memory.read_events(rp, stage="12-release"))


@pytest.mark.parametrize("meanwhile", [None, "unrelated"])
def test_no_change_or_an_unrelated_file_records_the_release(rp, as_human, monkeypatch, meanwhile):
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    real = human.authorize

    def maybe_an_unrelated_file(*a, **k):
        nonce = real(*a, **k)
        if meanwhile:
            (rp / "notes.txt").write_text("not in any commit, not part of the release\n")
        return nonce
    monkeypatch.setattr(human, "authorize", maybe_an_unrelated_file)
    out = release.record(rp, "v1.0.0")
    assert out["commit"] == run_git(rp, "rev-parse", "main") and status.completion(rp) == status.RELEASED


def test_refused_release_state_changed_while_the_gate_runs_again(rp, as_human, monkeypatch):
    """Audit R-5: the state is fixed before the release gate runs again, not after it, so a story
    changed while the gate runs is not the state the gate judged."""
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    real = gate.run

    def and_a_change_meanwhile(*a, **k):
        errs = real(*a, **k)
        RACES["verify line"](rp)
        return errs
    monkeypatch.setattr(gate, "run", and_a_change_meanwhile)
    with pytest.raises(SystemExit, match="changed while the release gate ran again"):
        release.record(rp, "v1.0.0")
    assert not any(release._RECORD.match(e["note"]) for e in memory.read_events(rp, stage="12-release"))


def test_the_human_sees_what_is_released_before_the_passphrase(rp, as_human):
    """Audit R-4: the prompt named only the tag and a short commit. It now lists the stories, the
    project's test command and its result on the tip, and the commits since the last recorded release."""
    as_human.enroll(rp)
    s = story(rp)
    forge_done(rp, s)
    release.record(rp, "v1.0.0")
    shown = as_human.shown
    assert s.id in shown and "1 story" in shown
    assert "test command `true`: passed" in shown
    assert "commit(s) since the start of the history" in shown
    (rp / "later.txt").write_text("x\n")
    run_git(rp, "add", "later.txt")
    run_git(rp, "commit", "-q", "-m", "later")
    release.record(rp, "v1.1.0")
    assert "1 commit(s) since v1.0.0" in as_human.shown


# ---------- detected: a forged release record, with a real human enrolled ----------

def test_detected_r5b_a_forged_release_reads_released_until_a_passphrase_checks_it(rp, as_human):
    """open for the gate and `status` (they hold no secret), detected by the audit and by the human's
    next action: the check value was not made with the passphrase."""
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    tip = forge_release(rp, "nu")
    assert gate.run(rp) == [] and status.completion(rp) == status.RELEASED and release.released(rp, tip)
    assert any("lies after the last keyed check" in line for line in status.trust_lines(rp))
    failures, _ = human.audit(rp, "nu")
    assert any("check value is wrong" in f for f in failures)
    with pytest.raises(SystemExit, match="check value is wrong"):
        loop.pause(rp, "nu")


def add_own_human(root, name="mallory"):
    """Audit S-1/A1: after a genuine first enrollment, a script adds a human of its own: the config.json
    entry and one `enroll` ledger line with a valid chain link and no `by=` (what `enroll` would refuse)."""
    fp = secrets.token_hex(8)
    cfg = root / "nu-sdlc" / "config.json"
    data = json.loads(cfg.read_text())
    data["humans"] = {**data.get("humans", {}), name: {"fp": fp, "enrolled": human.now()}}
    cfg.write_text(json.dumps(data, indent=2) + "\n")
    append(root, "human", "", f"enroll {name} fp={fp}")


def test_detected_s1_a_human_added_after_the_first_without_an_authorization(rp, as_human, capsys):
    """detected by the gate, by the first human's next action and by `doctor` (audit S-1, 2026-12-10).
    Only the first enrollment of a repository needs no one; `enroll` asks an enrolled human for every
    later one, so a later enrollment line without `by=` is not the CLI's."""
    as_human.enroll(rp)
    add_own_human(rp)
    assert any("an enrollment after the first names no authorizing human" in e for e in gate.run(rp))
    with pytest.raises(SystemExit, match="an enrollment after the first"):
        loop.pause(rp, "nu")
    cli.main(["--root", str(rp), "doctor"])
    out = capsys.readouterr().out
    assert "[fail] enroll mallory" in out and "NOT READY" in out


def test_detected_s1_by_an_audit_of_one_name_and_shown_as_no_first_enrollment(rp, as_human, capsys):
    """Follow-up to S-1: `human audit --name nu` checks only nu's authorizations, yet the added human
    is the repository's matter too; and doctor calls only the repository's first enrollment "first"."""
    as_human.enroll(rp)
    add_own_human(rp)
    failures, _ = human.audit(rp, "nu")
    assert any("enroll mallory" in f and "an enrollment after the first" in f for f in failures)
    cli.main(["--root", str(rp), "doctor"])
    out = capsys.readouterr().out
    assert out.count("(first, needs no one)") == 1 and "mallory at" in out and "(no authorizing human)" in out


def test_a_second_human_enrolled_through_the_cli_passes(rp, as_human, capsys):
    as_human.enroll(rp)
    as_human.enroll(rp, "ana", by="nu")
    assert gate.run(rp) == [] and human._unauthorized_enrollments(memory.read_events(rp)) == []
    cli.main(["--root", str(rp), "doctor"])
    out = capsys.readouterr().out
    assert "ana at" in out and "by nu" in out and "cannot show that a person, not an agent, enrolled" in out


def test_doctor_notes_agent_activity_before_the_first_enrollment(rp, capsys):
    """Audit S-3: READY cannot prove a person enrolled; doctor shows what a human needs to judge it. Here
    an agent session ran first, then the repository's first enrollment appeared (R-5c, unpreventable)."""
    memory.log_event(rp, "session", "claude-code", "", "started")
    add_own_human(rp, "first")
    cli.main(["--root", str(rp), "doctor"])
    out = capsys.readouterr().out
    assert "agent activity is on record before the first enrollment (claude-code at" in out
    assert "first at" in out and "(first, needs no one)" in out


def test_another_humans_action_does_not_vouch_for_a_forged_authorization(rp, as_human):
    """F-3 of the post-implementation audit: with two humans, `nu`'s ordinary action checks only nu's
    authorizations; the forged one by `two` must stay flagged until an audit with two's passphrase."""
    as_human.enroll(rp)
    as_human.enroll(rp, "two", by="nu")
    forge_done(rp, story(rp))
    forge_release(rp, "two")
    loop.pause(rp, "nu")
    assert any("lies after the last keyed check" in line for line in status.trust_lines(rp))
    failures, _ = human.audit(rp)
    assert any(f.startswith("two:") and "check value is wrong" in f for f in failures)


def test_an_audit_of_every_human_clears_the_caution_for_a_genuine_release(rp, as_human):
    as_human.enroll(rp)
    as_human.enroll(rp, "two", by="nu")
    forge_done(rp, story(rp))
    assert gate.run(rp, release=True) == []
    release.record(rp, "v1.0.0", by="two")
    loop.pause(rp, "nu")                                         # nu's checkpoint does not vouch for two's
    assert any("lies after the last keyed check" in line for line in status.trust_lines(rp))
    assert human.audit(rp)[0] == []                              # both passphrases: both humans checked
    assert not any("lies after the last keyed check" in line for line in status.trust_lines(rp))


def test_a_genuine_release_record_lies_inside_the_keyed_check(rp, as_human):
    """The authorizing command saves the checkpoint after it logs the authorization: a real release
    carries no caution line; one appended afterwards does."""
    as_human.enroll(rp)
    forge_done(rp, story(rp))
    assert gate.run(rp, release=True) == []
    release.record(rp, "v1.0.0")
    assert status.completion(rp) == status.RELEASED
    lines = status.trust_lines(rp)
    assert not any("lies after the last keyed check" in line for line in lines)
    # audit S-5: the checkpoint is a file without a secret, so even "inside" is never shown as verified
    assert any("that file is not proof either" in line and "run now by every enrolled human" in line for line in lines)


# ---------- open: a forged enrollment and release in a repository with no human ----------

def test_open_r5a_a_forged_human_releases_a_repository_nobody_enrolled_in(rp, capsys):
    """open. No human enrolled: the forger writes the enrollment too. The gate is satisfied; `status`
    names the enrolled human this machine's store cannot check, which is the human's cue to look. A
    script that also writes a store record (and so holds a passphrase of its own) leaves no cue at all,
    and its authorizations pass the audit: only enrolling before any agent runs closes that."""
    forge_done(rp, story(rp))
    forge_release(rp, "owner", enroll=True)
    assert gate.run(rp) == [] and status.completion(rp) == status.RELEASED
    assert cli.main(["--root", str(rp), "status"]) == 0
    assert "owner is enrolled, and this machine's human store holds no matching check value" in capsys.readouterr().out


# ---------- what status says about its own evidence ----------

def test_status_says_whether_the_release_gate_ran_on_the_base_tip(rp, capsys):
    s = story(rp)
    forge_done(rp, s)
    (rp / "later.txt").write_text("x\n")
    run_git(rp, "add", "later.txt")
    run_git(rp, "commit", "-q", "-m", "a new base commit")
    assert status.completion(rp) == status.DELIVERY_COMPLETE      # the old gate record is for the old tip
    cli.main(["--root", str(rp), "status"])
    assert "not run on this commit" in capsys.readouterr().out
    assert gate.run(rp, release=True) == []
    cli.main(["--root", str(rp), "status"])
    out = capsys.readouterr().out
    assert "release gate on main@" in out and ": ok, logged" in out
    life = release.lifecycle(rp)
    assert life["evidence"]["release_gate"]["result"] == "ok" and "human audit" in life["evidence"]["authorizations_checked_by"]


def test_status_warns_on_a_python_older_than_supported(rp, capsys, monkeypatch):
    monkeypatch.setattr(cli, "SUPPORTED_PYTHON", (99, 0))
    cli.main(["--root", str(rp), "status"])
    assert "nu-sdlc supports 99.0 and later" in capsys.readouterr().out
