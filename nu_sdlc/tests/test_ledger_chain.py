"""The ledger's hash chain: edits, deletions, reorders and hand-appended events break it and fail the
gate; a crash's partial line does not; an old ledger with no chain stays readable."""

import json
import multiprocessing
import os

from crossuid import boundary  # noqa: F401  (a real second OS user; skipped without one)
from nu_sdlc import gate, memory


def _ledger(root):
    return root / "nu-sdlc" / ".ledger" / "events.jsonl"


def _log(root, n=3):
    for i in range(n):
        memory.log_event(root, "10-implementation", "nu-developer", "", "info", note=f"event {i}")


def _lines(root):
    return _ledger(root).read_bytes().splitlines(keepends=True)


def test_every_new_event_links_to_the_line_before(repo):
    _log(repo)
    r = memory.chain_report(repo)
    assert r["problems"] == [] and r["chained"] >= 3
    lines = [ln.rstrip(b"\n") for ln in _lines(repo) if ln.strip()]
    assert json.loads(lines[-1])["prev"] == memory._line_hash(lines[-2])


def test_edited_event_breaks_the_chain_and_fails_the_gate(repo):
    _log(repo)
    lines = _lines(repo)
    lines[-2] = lines[-2].replace(b"event 1", b"event X")
    _ledger(repo).write_bytes(b"".join(lines))
    assert memory.chain_problems(repo)
    assert any("ledger line" in e for e in gate.run(repo))


def test_deleted_event_breaks_the_chain(repo):
    _log(repo)
    lines = _lines(repo)
    del lines[-2]
    _ledger(repo).write_bytes(b"".join(lines))
    assert any("does not match" in p for p in memory.chain_problems(repo))


def test_reordered_events_break_the_chain(repo):
    _log(repo)
    lines = _lines(repo)
    lines[-1], lines[-2] = lines[-2], lines[-1]
    _ledger(repo).write_bytes(b"".join(lines))
    assert memory.chain_problems(repo)


def test_hand_appended_event_without_link_is_a_problem(repo):
    _log(repo)
    with _ledger(repo).open("a") as f:
        f.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "stage": "x", "agent": "a", "outcome": "ok"}) + "\n")
    assert any("without a chain link" in p for p in memory.chain_problems(repo))


def test_hand_appended_event_with_forged_link_is_accepted_by_the_unkeyed_chain(repo):
    # the documented limit: the chain has no secret, so a writer who recomputes the link passes it
    _log(repo)
    last = [ln.rstrip(b"\n") for ln in _lines(repo) if ln.strip()][-1]
    ev = {"ts": "2026-01-01T00:00:00Z", "stage": "x", "agent": "a", "outcome": "ok", "prev": memory._line_hash(last)}
    with _ledger(repo).open("a") as f:
        f.write(json.dumps(ev) + "\n")
    assert memory.chain_problems(repo) == []


def test_hand_appended_event_with_forged_link_is_rejected(boundary):
    # HB3 / S5, the closing half of the test above: the same correctly linked event (`prev` recomputed as
    # memory does), written by a process of the AGENT's OS user against a state folder the service's user
    # owns. Cross-UID only (crossuid.py): skipped, never passed, where no second user is available.
    for route in ("direct_append", "replace_temp_in_ledger_dir", "replace_from_agent_dir", "symlink_swap_in_ledger",
                  "rename_or_symlink_state_folder", "hard_link"):
        assert boundary.results[route] != "written", (route, boundary.results[route])
    assert boundary.results["edited_cli_writes_real_root"] != "rc=0"
    assert boundary.mark.encode() not in boundary.ledger_bytes()
    assert memory.chain_problems(boundary.repo) == []


def test_truncated_tail_is_not_detected_by_the_chain_alone(repo):
    # rollback: a shorter prefix is a valid chain. Only a checkpoint outside the repo can see it.
    _log(repo)
    _ledger(repo).write_bytes(b"".join(_lines(repo)[:-1]))
    assert memory.chain_problems(repo) == []


# ---- one parse per read-only command (F-7 of the post-implementation audit) ----

def test_one_read_parses_once_filters_and_hands_out_copies(repo, monkeypatch):
    _log(repo)
    parses = []
    real = memory._parse
    monkeypatch.setattr(memory, "_parse", lambda p: parses.append(p) or real(p))
    with memory.one_read():
        every = memory.read_events(repo)
        mine = memory.read_events(repo, agent="nu-developer")
        every[0]["note"] = "changed by a caller"
        again = memory.read_events(repo)
    assert len(parses) == 1 and len(mine) == 3 and again[0]["note"] != "changed by a caller"


def test_a_write_inside_one_read_is_seen_and_outside_nothing_is_kept(repo, monkeypatch):
    _log(repo, 1)
    with memory.one_read():
        before = len(memory.read_events(repo))
        memory.log_event(repo, "loop", "nu-developer", "", "info", note="written inside")
        assert len(memory.read_events(repo)) == before + 1
    parses = []
    real = memory._parse
    monkeypatch.setattr(memory, "_parse", lambda p: parses.append(p) or real(p))
    memory.read_events(repo)
    memory.read_events(repo)
    assert len(parses) == 2                                    # no copy outlives the block


def test_status_prints_the_same_with_one_read(repo, capsys):
    from nu_sdlc import cli, status
    _log(repo)
    cli.main(["--root", str(repo), "status"])
    once = capsys.readouterr().out
    assert cli._status(repo) == 0                              # the same body, every read parsing the file
    assert capsys.readouterr().out == once and status.trust_lines(repo) is not None


def test_partial_line_from_a_crash_is_reported_not_a_violation(repo):
    _log(repo)
    with _ledger(repo).open("ab") as f:
        f.write(b'{"ts": "2026-01-01T00:00:00Z", "sta')          # a crash mid-write
    memory.log_event(repo, "10-implementation", "nu-developer", "", "info", note="after the crash")
    r = memory.chain_report(repo)
    assert r["problems"] == [] and r["partial"]
    assert memory.read_events(repo)[-1]["note"] == "after the crash"


def test_gate_names_a_torn_ledger_line(repo, capsys):
    from nu_sdlc import cli
    _log(repo)
    with _ledger(repo).open("ab") as f:
        f.write(b'{"ts": "2026-01-01T00:00:00Z", "sta')
    memory.log_event(repo, "10-implementation", "nu-developer", "", "info", note="after the crash")
    cli.main(["--root", str(repo), "gate"])
    assert "is not an event (a torn write)" in capsys.readouterr().out


def test_legacy_ledger_without_links_stays_readable_and_chains_after(repo):
    legacy = b"".join(json.dumps({"ts": "2026-01-01T00:00:00Z", "stage": "s", "agent": "a", "outcome": "ok",
                                  "note": f"old {i}"}).encode() + b"\n" for i in range(3))
    _ledger(repo).write_bytes(legacy)
    _log(repo, 2)
    r = memory.chain_report(repo)
    assert r["problems"] == [] and r["legacy"] == 3 and r["chained"] == 2
    assert len(memory.read_events(repo)) == 5


def _writer(root, k):
    for i in range(10):
        memory.log_event(root, "10-implementation", f"w{k}", "", "info", note=f"{k}-{i}")


def test_concurrent_writers_keep_one_unbroken_chain(repo):
    procs = [multiprocessing.get_context("fork").Process(target=_writer, args=(repo, k)) for k in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    assert all(p.exitcode == 0 for p in procs)
    r = memory.chain_report(repo)
    assert r["problems"] == [] and r["partial"] == []
    assert sum(1 for e in memory.read_events(repo) if e["agent"].startswith("w")) == 40


def test_killed_writer_leaves_no_broken_chain(repo):
    # a process killed after its write: the next writer links to the last whole line
    pid = os.fork()
    if pid == 0:
        memory.log_event(repo, "10-implementation", "dying", "", "info", note="last words")
        os._exit(0)
    os.waitpid(pid, 0)
    memory.log_event(repo, "10-implementation", "next", "", "info")
    assert memory.chain_problems(repo) == []


# ---- rollback: the checkpoint the last clean audit keeps in the user's store ----

def test_audit_checkpoint_sees_a_rollback(repo, as_human):
    from nu_sdlc import human, loop
    loop.pause(repo)
    loop.resume(repo)
    assert human.audit(repo)[0] == []                   # clean: the checkpoint is written
    before = _ledger(repo).read_bytes()
    _log(repo, 2)
    assert human.audit(repo)[0] == []                   # the ledger grew: still extends the checkpoint
    _ledger(repo).write_bytes(before)                   # cut back to an older, valid chain
    assert memory.chain_problems(repo) == []            # the chain alone cannot see it
    failures, _ = human.audit(repo)
    assert any("rolled back" in f for f in failures)


def test_audit_checkpoint_tampering_is_seen(repo, as_human):
    from nu_sdlc import human, loop
    loop.pause(repo)
    assert human.audit(repo)[0] == []
    store = human._store()
    cp = next(iter(store[human._CHECKPOINTS].values()))
    cp["length"] = 1
    human._save_store(store)
    assert any("wrong check value" in f for f in human.audit(repo)[0])


def test_audit_reports_a_broken_chain(repo, as_human):
    from nu_sdlc import human, loop
    loop.pause(repo)
    lines = _lines(repo)
    lines.insert(1, lines[0])
    _ledger(repo).write_bytes(b"".join(lines))
    assert any("hash chain" in f for f in human.audit(repo)[0])


# ---- the state folder: NU_SDLC_STATE may only name this repository's own state folder ----

import subprocess  # noqa: E402

import pytest  # noqa: E402

from nu_sdlc import artifacts  # noqa: E402
from conftest import run_git  # noqa: E402


@pytest.fixture
def fresh_checks(monkeypatch):
    monkeypatch.setattr(artifacts, "_STATE_CHECKS", {})


def test_state_override_to_another_repository_is_refused(repo, tmp_path, monkeypatch, fresh_checks):
    other = tmp_path / "other"
    (other / "nu-sdlc").mkdir(parents=True)
    (other / "nu-sdlc" / "config.json").write_text("{}")
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    monkeypatch.setenv("NU_SDLC_STATE", str(other / "nu-sdlc"))
    with pytest.raises(SystemExit, match="another git repository"):
        artifacts.state_root(repo)


def test_state_override_to_a_plain_folder_is_refused(repo, tmp_path, monkeypatch, fresh_checks):
    weak = tmp_path / "weak"
    weak.mkdir()
    monkeypatch.setenv("NU_SDLC_STATE", str(weak))
    with pytest.raises(SystemExit, match="refused"):
        artifacts.state_root(repo)


def test_state_override_through_a_symlink_to_elsewhere_is_refused(repo, tmp_path, monkeypatch, fresh_checks):
    other = tmp_path / "x" / "nu-sdlc"
    other.mkdir(parents=True)
    (other / "config.json").write_text("{}")
    (tmp_path / "links").mkdir()
    link = tmp_path / "links" / "nu-sdlc"
    link.symlink_to(other)
    monkeypatch.setenv("NU_SDLC_STATE", str(link))
    with pytest.raises(SystemExit):
        artifacts.state_root(repo)


def test_state_override_with_dotdot_to_own_state_is_accepted(repo, monkeypatch, fresh_checks):
    monkeypatch.setenv("NU_SDLC_STATE", str(repo / "nu-sdlc" / ".." / "nu-sdlc"))
    assert artifacts.state_root(repo).resolve() == (repo / "nu-sdlc").resolve()


def test_state_override_from_a_worktree_of_the_same_repository_is_accepted(repo, tmp_path, monkeypatch, fresh_checks):
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "x", "--allow-empty")
    wt = tmp_path / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(wt)], check=True, capture_output=True)
    monkeypatch.setenv("NU_SDLC_STATE", str(repo / "nu-sdlc"))
    assert artifacts.state_root(wt) == repo / "nu-sdlc"


def test_missing_state_folder_refuses_logging(tmp_path):
    with pytest.raises(SystemExit, match="nu-sdlc init"):
        memory.log_event(tmp_path, "s", "a", "", "info")


# ---- first enrollment: a new repository on a machine with a human needs that human to vouch ----

def test_first_enrollment_of_a_new_name_needs_a_vouch_from_the_machines_human(tmp_path, as_human):
    from nu_sdlc import cli as c, human
    one, two = tmp_path / "one", tmp_path / "two"
    for r in (one, two):
        assert c.main(["--root", str(r), "init", "--product", "t", "--no-install"]) == 0
    as_human.enroll(one, "nu")                                   # the machine's first human: nobody to ask
    as_human.passphrases["intruder"] = "x" * 20
    as_human.passphrases["nu"] = "wrong passphrase entirely"     # who types does not know nu's passphrase
    with pytest.raises(SystemExit, match="wrong passphrase"):
        as_human.enroll(two, "intruder")
    assert human.enrolled(two) == {}
    assert any("auth-fail enroll" in e["note"] for e in memory.read_events(two))


def test_known_limit_an_empty_store_named_by_the_environment_needs_no_vouch(tmp_path, as_human, monkeypatch):
    """open. The vouch reads the store in use only: a process that points NU_SDLC_HUMAN_STORE at an empty
    file (or writes config.json and the ledger itself) becomes the first human of a new repository. A
    check of the account's own store was tried and dropped (security-hardening 12): it broke the
    throwaway enrollments of validate.sh and the evals once a real human enrolled, and a script skips
    it anyway. Enrolling a human right after `init` is what closes this."""
    from nu_sdlc import cli as c, human
    one, two = tmp_path / "one", tmp_path / "two"
    for r in (one, two):
        assert c.main(["--root", str(r), "init", "--product", "t", "--no-install"]) == 0
    as_human.enroll(one, "nu")                                   # the machine's human, in the store in use
    monkeypatch.setenv(human.STORE_ENV, str(tmp_path / "empty" / "humans.json"))
    as_human.passphrases["intruder"] = "x" * 20
    as_human.enroll(two, "intruder")
    assert "intruder" in human.enrolled(two)


def test_first_enrollment_with_a_correct_vouch_succeeds(tmp_path, as_human):
    from nu_sdlc import cli as c, human
    one, two = tmp_path / "one", tmp_path / "two"
    for r in (one, two):
        assert c.main(["--root", str(r), "init", "--product", "t", "--no-install"]) == 0
    as_human.enroll(one, "nu")
    as_human.passphrases["second"] = "y" * 20
    as_human.enroll(two, "second")
    assert "second" in human.enrolled(two)
    assert any("vouches" in p or "passphrase for nu" in p for p in as_human.prompts)


def test_a_write_torn_inside_a_character_is_named_and_the_gate_still_runs(repo, capsys):
    """Attack (readiness O2): a crash, or a script, leaves half of a multi-byte character at the end of a
    line in the ledger and in decisions.jsonl. The readers keep going and the gate names each torn line."""
    from nu_sdlc import cli, decisions
    _log(repo)
    with _ledger(repo).open("ab") as f:
        f.write('{"ts": "2026-01-01T00:00:00Z", "note": "café'.encode()[:-1] + b"\n")
    memory.log_event(repo, "10-implementation", "nu-developer", "", "info", note="after the crash")
    with decisions._path(repo).open("ab") as f:
        f.write('{"id": "DEC-1", "question": "café'.encode()[:-1] + b"\n")
    assert memory.read_events(repo)[-1]["note"] == "after the crash"
    assert cli.main(["--root", str(repo), "gate"]) == 1
    out = capsys.readouterr().out
    assert "is not an event (a torn write)" in out and "decisions.jsonl line 1 is not a well-formed decision" in out
