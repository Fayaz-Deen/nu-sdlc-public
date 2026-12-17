"""A story's status is what `nu-sdlc transition` last recorded (config `transition_records`, which
`nu-sdlc init` writes true). A status put in the file by another route fails the gate: the audit of
2026-12-09 made a story Done with three hand edits and both gates passed."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, gate, index, memory, status  # noqa: E402


def new_story(root, tier="autonomous"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": tier}, acs=[("it works", "shell true")])
    index.write(root)
    return s


def by_hand(root, s, old, new):
    """What a route outside the CLI does: the file's text changes, and nothing else."""
    s.path.write_text(s.path.read_text().replace(old, new))
    index.write(root)


def records(root, sid):
    return [e["note"] for e in memory.read_events(root, stage="loop", agent="nu-sdlc", artifact_id=sid)
            if e["note"].startswith("status ")]


def test_init_switches_the_records_on(repo):
    assert json.loads((repo / "nu-sdlc" / "config.json").read_text())["transition_records"] is True


def test_a_transition_is_recorded_under_the_reserved_name(repo):
    s = new_story(repo)
    assert status.transition(repo, s.id, "Ready") == []
    assert records(repo, s.id) == ["status Draft -> Ready"]
    index.write(repo)
    assert gate.run(repo) == []


def test_a_refused_transition_records_nothing(repo):
    s = new_story(repo)
    assert status.transition(repo, s.id, "Done") != []
    assert records(repo, s.id) == []


def test_the_same_status_again_records_nothing(repo):
    s = new_story(repo)
    assert status.transition(repo, s.id, "Ready") == []
    assert status.transition(repo, s.id, "Ready") == []
    assert records(repo, s.id) == ["status Draft -> Ready"]


def test_a_status_changed_by_hand_fails_the_gate(repo):
    s = new_story(repo)
    assert gate.run(repo) == []
    by_hand(repo, s, ":** Draft", ":** Ready")
    assert any(s.id in e and "last recorded" in e for e in gate.run(repo))


def test_a_status_moved_back_by_hand_fails_the_gate(repo):
    s = new_story(repo)
    assert status.transition(repo, s.id, "Ready") == []
    by_hand(repo, s, ":** Ready", ":** Draft")
    assert any(s.id in e and "last recorded" in e for e in gate.run(repo))


def test_a_hand_made_done_story_fails_the_gate_and_the_release_gate(repo):
    """The audit's probe: Status and Verified edited, two review files written by hand, no transition."""
    s = new_story(repo, tier="async-review")
    by_hand(repo, s, ":** Draft", ":** Done")
    by_hand(repo, s, "pending", "yes (2026-12-09)")
    rdir = repo / "nu-sdlc" / "reviews"
    (rdir / "RV-0000000000AA-code.md").write_text(
        f"# RV-0000000000AA: code\n\n> **Story:** {s.id}\n> **Author:** nu-backend-engineer\n"
        "> **Reviewer:** nu-code-reviewer\n> **Verdict:** pass\n\n## Findings\n\nlooks fine\n")
    (rdir / "RV-0000000000AB-sec.md").write_text(
        f"# RV-0000000000AB: sec\n\n> **Story:** {s.id}\n> **Kind:** security\n> **Author:** nu-backend-engineer\n"
        "> **Reviewer:** nu-security-architect\n> **Verdict:** pass\n\n## Findings\n\nlooks fine\n")
    index.write(repo)
    assert any("last recorded" in e for e in gate.run(repo))
    assert any("last recorded" in e for e in gate.run(repo, release=True))
    assert status.completion(repo) != status.RELEASE_READY


def test_a_look_alike_logged_by_an_agent_is_no_record(repo):
    s = new_story(repo)
    memory.log_event(repo, "loop", "nu-developer", s.id, "info", note="status Draft -> Ready")
    by_hand(repo, s, ":** Draft", ":** Ready")
    assert any("last recorded" in e for e in gate.run(repo))


def test_a_transition_cut_short_is_repaired_by_the_same_move_again(repo, monkeypatch):
    s = new_story(repo)

    def stop(*a, **k):
        raise SystemExit("stopped before the file was written")
    monkeypatch.setattr(status, "set_field", stop)
    with pytest.raises(SystemExit):
        status.transition(repo, s.id, "Ready")
    monkeypatch.undo()
    assert any("last recorded" in e for e in gate.run(repo))      # the record says Ready, the file Draft
    assert status.transition(repo, s.id, "Ready") == []
    assert records(repo, s.id) == ["status Draft -> Ready"]       # one record, not two
    index.write(repo)
    assert gate.run(repo) == []


def test_a_repository_without_the_key_is_asked_for_no_record(repo):
    cfgp = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(cfgp.read_text())
    del cfg["transition_records"]
    cfgp.write_text(json.dumps(cfg))
    s = new_story(repo)
    by_hand(repo, s, ":** Draft", ":** Ready")
    assert gate.run(repo) == []


def status_out(root, capsys):
    from nu_sdlc import cli
    assert cli.main(["--root", str(root), "status"]) == 0
    return capsys.readouterr().out


def test_status_marks_a_status_the_ledger_does_not_hold(repo, capsys):
    """Audit G7: `status` showed a hand-made status as real until someone ran the gate."""
    s, t = new_story(repo), new_story(repo)
    assert "?" not in status_out(repo, capsys).split(s.id)[1].split("\n")[0]
    by_hand(repo, s, ":** Draft", ":** Done")
    out = status_out(repo, capsys)
    assert "warning: 1 story(ies) show a status the ledger does not hold" in out
    assert f"{s.id}: Status Done is not what `nu-sdlc transition` last recorded (Draft)" in out
    row = next(ln for ln in out.splitlines() if ln.startswith(f"  {s.id}  "))
    other = next(ln for ln in out.splitlines() if ln.startswith(f"  {t.id}  "))
    assert "Done?" in row and "?" not in other.split()[1]


def test_status_marks_nothing_without_the_key(repo, capsys):
    cfgp = repo / "nu-sdlc" / "config.json"
    cfgp.write_text(json.dumps({k: v for k, v in json.loads(cfgp.read_text()).items() if k != "transition_records"}))
    s = new_story(repo)
    by_hand(repo, s, ":** Draft", ":** Done")
    out = status_out(repo, capsys)
    assert "does not hold" not in out and "Done?" not in out
