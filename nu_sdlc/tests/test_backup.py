"""Backup and verify of the state folder (backup.py, G17): a backup holds every file of nu-sdlc/ with
a manifest; verify finds a changed, added, missing or linked file, a cut-back or rewritten ledger copy,
and says what a restore would do to the live ledger. A restore is a human's: the guard refuses an
agent that copies a backup's state out or removes a backup."""

import json
import os
from pathlib import Path

import pytest

from nu_sdlc import artifacts, backup, cli, human, memory
from nu_sdlc._hooks import block_handwritten_state as guard


def _log(root, n=3, note="event"):
    for i in range(n):
        memory.log_event(root, "10-implementation", "nu-developer", "", "info", note=f"{note} {i}")


def _files(top: Path) -> set[str]:
    return {p.relative_to(top).as_posix() for p in top.rglob("*") if p.is_file() and not p.is_symlink()}


@pytest.fixture
def taken(repo, tmp_path_factory):
    _log(repo)
    sr = artifacts.state_root(repo)
    (sr / "stories").mkdir(exist_ok=True)
    (sr / "stories" / "US-TEST.md").write_text("# a story\n")
    (sr / "deep" / "er").mkdir(parents=True)
    (sr / "deep" / "er" / "x.bin").write_bytes(bytes(range(256)))
    m = backup.create(repo, tmp_path_factory.mktemp("backups"))
    return repo, Path(m["path"]), m


# ---------- normal ----------

def test_a_backup_holds_every_file_of_the_state_folder_byte_for_byte(taken):
    repo, arc, m = taken
    sr = artifacts.state_root(repo)
    live = _files(sr)
    assert live and set(m["files"]) == live == _files(arc / "nu-sdlc")
    for rel in live:
        assert (arc / "nu-sdlc" / rel).read_bytes() == (sr / rel).read_bytes(), rel
    for need in ("config.json", ".ledger/events.jsonl", "stories/US-TEST.md", "deep/er/x.bin"):
        assert need in m["files"]
    assert m["skipped"] == []


def test_the_manifest_records_the_live_chain_head(taken):
    repo, arc, m = taken
    r = memory.chain_report(repo)
    on_disk = json.loads((arc / backup.MANIFEST).read_text())
    assert on_disk["ledger"]["head"] == m["ledger"]["head"] == r["head"]
    assert on_disk["ledger"]["chained"] == r["chained"] and on_disk["ledger"]["problems"] == []
    assert on_disk["ledger_id"] == json.loads((artifacts.state_root(repo) / "config.json").read_text())["ledger_id"]


def test_a_fresh_backup_verifies_and_matches_the_live_ledger(taken):
    repo, arc, m = taken
    r = backup.verify(arc, repo, expect_head=m["ledger"]["head"])
    assert r["ok"], r["problems"]
    assert r["current"]["relation"] == "same" and r["current"]["checkpoint"] == "none"


def test_a_backup_writes_nothing_into_the_repository(repo, tmp_path_factory):
    before = memory.chain_report(repo)["head"]
    backup.create(repo, tmp_path_factory.mktemp("b"))
    assert memory.chain_report(repo)["head"] == before


def test_no_partial_folder_is_left_and_names_are_unique(repo, tmp_path_factory):
    dest = tmp_path_factory.mktemp("b")
    a, b = backup.create(repo, dest)["path"], backup.create(repo, dest)["path"]
    assert a != b
    assert sorted(p.name for p in dest.iterdir()) == sorted([Path(a).name, Path(b).name])


def test_the_cli_creates_and_verifies(repo, tmp_path_factory, capsys):
    dest = tmp_path_factory.mktemp("b")
    assert cli.main(["--root", str(repo), "backup", "create", str(dest)]) == 0
    out = capsys.readouterr().out
    arc = next(dest.glob("nu-sdlc-backup-*"))
    assert str(arc.name) in out and "chain head" in out
    assert cli.main(["--root", str(repo), "backup", "verify", str(arc)]) == 0
    assert "backup verify: PASS" in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "backup", "verify", str(arc), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


# ---------- adversarial: the backup ----------

def test_a_changed_file_fails_verify(taken):
    repo, arc, _ = taken
    p = arc / "nu-sdlc" / "stories" / "US-TEST.md"
    p.write_text("# a story, edited\n")
    r = backup.verify(arc, repo)
    assert not r["ok"] and any("stories/US-TEST.md" in e and "sha256" in e for e in r["problems"])


def test_an_edited_ledger_line_fails_both_the_hash_and_the_chain(taken):
    repo, arc, _ = taken
    p = arc / "nu-sdlc" / ".ledger" / "events.jsonl"
    p.write_bytes(p.read_bytes().replace(b"event 1", b"event X"))
    probs = backup.verify(arc, repo)["problems"]
    assert any(".ledger/events.jsonl" in e and "sha256" in e for e in probs)
    assert any(e.startswith("backup ledger chain:") for e in probs)


def test_a_cut_back_ledger_copy_is_detected_though_its_chain_still_links(taken):
    repo, arc, _ = taken
    p = arc / "nu-sdlc" / ".ledger" / "events.jsonl"
    lines = p.read_bytes().splitlines(keepends=True)
    p.write_bytes(b"".join(lines[:-1]))
    assert memory.chain_of(p.read_bytes(), memory.genesis_of(arc / "nu-sdlc" / "config.json"))["problems"] == []
    probs = backup.verify(arc, repo)["problems"]
    assert any("events.jsonl" in e and "sha256" in e for e in probs)
    assert any(e.startswith("backup ledger head") for e in probs) and any(e.startswith("backup ledger lines") for e in probs)


def test_a_consistently_rewritten_backup_is_caught_only_by_the_head_recorded_elsewhere(taken):
    repo, arc, m = taken
    p = arc / "nu-sdlc" / ".ledger" / "events.jsonl"
    p.write_bytes(b"".join(p.read_bytes().splitlines(keepends=True)[:-1]))
    man = json.loads((arc / backup.MANIFEST).read_text())
    data = p.read_bytes()
    man["files"][".ledger/events.jsonl"] = {"sha256": backup._sha(data), "size": len(data)}
    facts = backup._ledger_facts(data, memory.genesis_of(arc / "nu-sdlc" / "config.json"))
    man["ledger"].update({k: facts[k] for k in ("head", "lines", "chained", "sha256", "size")})
    (arc / backup.MANIFEST).write_text(json.dumps(man))
    assert backup.verify(arc, repo)["ok"]             # the manifest is not signed: the documented limit
    r = backup.verify(arc, repo, expect_head=m["ledger"]["head"])
    assert not r["ok"] and any("expected" in e for e in r["problems"])


def test_an_added_file_fails_verify(taken):
    repo, arc, _ = taken
    (arc / "nu-sdlc" / "stories" / "US-EXTRA.md").write_text("# planted\n")
    probs = backup.verify(arc, repo)["problems"]
    assert any("US-EXTRA.md" in e and "not in the manifest" in e for e in probs)


def test_a_missing_file_fails_verify(taken):
    repo, arc, _ = taken
    (arc / "nu-sdlc" / "deep" / "er" / "x.bin").unlink()
    probs = backup.verify(arc, repo)["problems"]
    assert any("deep/er/x.bin" in e and "missing" in e for e in probs)


def test_a_file_swapped_for_a_link_fails_verify(taken, tmp_path):
    repo, arc, _ = taken
    p = arc / "nu-sdlc" / "stories" / "US-TEST.md"
    (tmp_path / "elsewhere.md").write_bytes(p.read_bytes())
    p.unlink()
    p.symlink_to(tmp_path / "elsewhere.md")
    probs = backup.verify(arc, repo)["problems"]
    assert any("US-TEST.md" in e and "not a regular file" in e for e in probs)


def test_a_manifest_path_outside_the_backup_is_refused(taken):
    repo, arc, _ = taken
    man = json.loads((arc / backup.MANIFEST).read_text())
    man["files"]["../../etc/passwd"] = {"sha256": "0" * 64, "size": 1}
    (arc / backup.MANIFEST).write_text(json.dumps(man))
    assert any("not a relative path" in e for e in backup.verify(arc, repo)["problems"])


def test_a_missing_or_foreign_manifest_fails(taken):
    repo, arc, _ = taken
    (arc / backup.MANIFEST).write_text(json.dumps({"format": "something-else"}))
    assert not backup.verify(arc, repo)["ok"]
    (arc / backup.MANIFEST).unlink()
    assert not backup.verify(arc, repo)["ok"]


def test_the_cli_exits_1_on_a_tampered_backup(taken, capsys):
    repo, arc, _ = taken
    (arc / "nu-sdlc" / "config.json").write_text("{}\n")
    assert cli.main(["--root", str(repo), "backup", "verify", str(arc)]) == 1
    assert "backup verify: FAIL" in capsys.readouterr().out


# ---------- what a restore would do: the backup against the live ledger ----------

def test_a_live_ledger_cut_back_after_the_backup_is_seen_as_the_backup_ahead(taken):
    repo, arc, _ = taken
    p = artifacts.state_root(repo) / ".ledger" / "events.jsonl"
    p.write_bytes(b"".join(p.read_bytes().splitlines(keepends=True)[:-2]))
    cur = backup.verify(arc, repo)["current"]
    assert cur["relation"] == "ahead" and cur["missing_lines"] == 2


def test_a_restore_that_would_drop_later_events_says_so(taken):
    repo, arc, _ = taken
    _log(repo, 2, note="later")
    r = backup.verify(arc, repo)
    assert r["ok"] and r["current"]["relation"] == "behind" and r["current"]["dropped_lines"] == 2
    assert "DROP" in r["current"]["meaning"]


def test_a_rewritten_live_ledger_is_diverged(taken):
    repo, arc, _ = taken
    p = artifacts.state_root(repo) / ".ledger" / "events.jsonl"
    p.write_bytes(p.read_bytes().replace(b"event 0", b"event Z"))
    assert backup.verify(arc, repo)["current"]["relation"] == "diverged"


def test_another_projects_backup_is_named_as_such(taken, tmp_path_factory, git):
    _, arc, _ = taken
    other = tmp_path_factory.mktemp("other")
    git(other, "init", "-q", "-b", "main")
    assert cli.main(["--root", str(other), "init", "--product", "o", "--no-install", "--no-hooks"]) == 0
    assert backup.verify(arc, other)["current"]["relation"] == "other-project"


def test_a_backup_from_before_the_last_keyed_check_would_trip_the_checkpoint(repo, as_human, tmp_path_factory):
    as_human.enroll(repo)
    dest = tmp_path_factory.mktemp("b")
    old = Path(backup.create(repo, dest)["path"])
    human.authorize(repo, "pause", "backup test")          # a human action: saves this machine's checkpoint
    new = Path(backup.create(repo, dest)["path"])
    assert backup.verify(old, repo)["current"]["checkpoint"] == "would-trip"
    assert backup.verify(new, repo)["current"]["checkpoint"] == "holds"


# ---------- what create refuses ----------

def test_a_backup_inside_the_state_folder_is_refused(repo):
    with pytest.raises(SystemExit, match="inside the state folder"):
        backup.create(repo, artifacts.state_root(repo) / "backups")
    assert not (artifacts.state_root(repo) / "backups").exists()


def test_no_state_folder_no_backup(tmp_path):
    with pytest.raises(SystemExit, match="no initialised"):
        backup.create(tmp_path, tmp_path / "out")


def test_a_link_in_the_state_folder_is_reported_not_followed(repo, tmp_path_factory, tmp_path):
    secret = tmp_path / "outside.txt"
    secret.write_text("not state\n")
    os.symlink(secret, artifacts.state_root(repo) / "link.txt")
    m = backup.create(repo, tmp_path_factory.mktemp("b"))
    assert m["skipped"] == ["link.txt"] and "link.txt" not in m["files"]
    assert backup.verify(Path(m["path"]), repo)["ok"]


# ---------- the guard: backup and verify are an agent's, a restore is not ----------

def _verdict(cmd):
    return guard.decide({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/w/product"})


@pytest.mark.parametrize("cmd", [
    "nu-sdlc backup create ../backups",
    "python3 -m nu_sdlc backup verify ../backups/nu-sdlc-backup-20260101T000000Z-abcdef --json",
    "ls ../backups/nu-sdlc-backup-20260101T000000Z-abcdef/nu-sdlc",
    "diff -r ../backups/nu-sdlc-backup-20260101T000000Z-abcdef/nu-sdlc nu-sdlc",
    "cp -R ../backups/nu-sdlc-backup-20260101T000000Z-abcdef /mnt/offsite/",
    "git checkout main -- src/app.py",
    "git checkout -b feat/nu-sdlc-x",
    "git diff HEAD~2 -- nu-sdlc",
])
def test_an_agent_may_back_up_verify_and_read_a_backup(cmd):
    assert _verdict(cmd) == (0, "")


@pytest.mark.parametrize("cmd", [
    "rsync -a ../backups/nu-sdlc-backup-20260101T000000Z-abcdef/nu-sdlc/ nu-sdlc/",
    "cp -R ../backups/nu-sdlc-backup-20260101T000000Z-abcdef/nu-sdlc .",
    "cp ../backups/nu-sdlc-backup-x/nu-sdlc/.ledger/events.jsonl /tmp/e",
    "rm -rf ../backups/nu-sdlc-backup-20260101T000000Z-abcdef",
    "mv ../backups/nu-sdlc-backup-x /tmp/gone",
    "git checkout abc123 -- nu-sdlc",
    "git checkout HEAD~3 -- nu-sdlc/.ledger/events.jsonl",
    "git restore --source=HEAD~2 nu-sdlc",
    "git restore -s HEAD~2 -- ./nu-sdlc/config.json",
])
def test_an_agent_may_not_restore_or_remove_a_backup(cmd):
    assert _verdict(cmd) == (2, guard.R_RESTORE)
