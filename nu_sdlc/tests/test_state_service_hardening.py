"""The state service's hardening under ONE OS user: pruning, ACL parsing, crashed requests, adversarial
inputs, a swapped folder, squatting, a burst of clients, the preflight. Same limits as
test_state_service.py: these show the protocol's checks, never the OS boundary (that is
test_state_service_boundary.py with a real second user).
"""

import errno
import json
import os
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from nu_sdlc import acl, artifacts, cli, gate, interview, memory, reviews, service, service_client
from test_state_service import UID, Harness, cfg, svc  # noqa: F401  (fixtures)

LOG = {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "", "outcome": "info"}


def _rows(svc, sql, *args):
    with svc.service.lock:
        return svc.service.db.execute(sql, args).fetchall()


# ---------- 1. pruning without reopening replay ----------

def test_pruning_drops_old_sessions_and_their_ids_and_a_replay_is_still_refused(svc, repo):
    old, recent, live = svc.open(), svc.open(), svc.open()
    rid = str(uuid.uuid4())
    assert svc.call("stage.log", {**LOG, "note": "once"}, old, request_id=rid)["ok"]
    assert svc.log(recent, "recent")["ok"] and svc.log(live, "live")["ok"]
    now = time.time()
    with svc.service.lock, svc.service.db:
        svc.service.db.execute("UPDATE sessions SET expires=? WHERE id=?", (now - service.PRUNE_GRACE_SEC - 1, old["session"]))
        svc.service.db.execute("UPDATE sessions SET expires=? WHERE id=?", (now - 10, recent["session"]))
    with svc.service.lock:
        assert svc.service.prune() == 1
    assert _rows(svc, "SELECT id FROM sessions WHERE id=?", old["session"]) == []
    assert _rows(svc, "SELECT 1 FROM requests WHERE request_id=?", rid) == []
    # expired within the grace, and alive: their sessions and request ids stay
    for s in (recent, live):
        assert _rows(svc, "SELECT 1 FROM sessions WHERE id=?", s["session"])
        assert _rows(svc, "SELECT COUNT(*) FROM requests WHERE session=?", s["session"])[0][0] == 1
    # the exact request again: its session is unknown now, so it is refused before its id is looked at
    for _ in range(2):
        r = svc.call("stage.log", {**LOG, "note": "once"}, old, request_id=rid)
        assert "unknown session" in r["error"], r
        svc.restart()
    assert sum(e["note"] == "once" for e in memory.read_events(repo)) == 1


def test_opening_a_session_prunes(svc):
    old = svc.open()
    with svc.service.lock, svc.service.db:
        svc.service.db.execute("UPDATE sessions SET expires=0 WHERE id=?", (old["session"],))
    svc.open()
    assert _rows(svc, "SELECT 1 FROM sessions WHERE id=?", old["session"]) == []


def test_an_interrupted_request_is_never_pruned(svc):
    rid = str(uuid.uuid4())
    with svc.service.lock, svc.service.db:
        svc.service.db.execute("INSERT INTO requests VALUES (?,NULL,0,'stage.log','{}',0,0,0,'begin',NULL,0,NULL)", (rid,))
    svc.restart()
    with svc.service.lock:
        svc.service.prune(now=time.time() + 10 * service.PRUNE_GRACE_SEC)
    assert svc.call("service.status")["interrupted"] == [rid]


# ---------- 2. ACLs ----------

MAC_LS = """\
drwxr-xr-x@ 266 owner  staff  8512 Dec 11 14:25 /Users/owner
 0: group:everyone deny delete
drwxr-xr-x+  5 owner  staff   160 Dec 11 10:00 /srv/my repo/nu-sdlc
 0: user:nu-agent allow add_file,add_subdirectory,delete_child,list
 1: user:owner allow list,add_file,delete_child
-rw-r--r--+  1 owner  staff    12 Dec 11 10:00 /srv/my repo/nu-sdlc/config.json
 0: group:nu-agents inherited allow read,write,append
 1: user:other allow read,readattr
-rw-r--r--   1 owner  staff    12 Dec 11 10:00 /srv/my repo/nu-sdlc/INDEX.md
"""


def test_the_macos_acl_parser_flags_write_grants_and_unreadable_paths():
    paths = ["/Users/owner", "/srv/my repo/nu-sdlc", "/srv/my repo/nu-sdlc/config.json",
             "/srv/my repo/nu-sdlc/INDEX.md", "/srv/my repo/nu-sdlc/gone.md"]
    got = acl.parse_macos_acl(MAC_LS, paths, "owner")
    assert got == ["/srv/my repo/nu-sdlc: an ACL lets user:nu-agent add_file,add_subdirectory,delete_child",
                   "/srv/my repo/nu-sdlc/config.json: an ACL lets group:nu-agents append,write",
                   "/srv/my repo/nu-sdlc/gone.md: its ACL could not be read"]
    assert acl.parse_macos_acl(MAC_LS + "garbage\n", paths[:4], "owner")[-1].startswith("unexpected")
    assert "belongs to no path" in acl.parse_macos_acl(" 0: user:x allow write\n", [], "owner")[0]


def _posix_acl(*entries):
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *e) for e in entries)


def test_the_posix_acl_parser_flags_named_entries_with_write():
    # uids that are not this process's own (a CI runner is often uid 1001): the owner's entry is never a finding
    other, reader = [u for u in range(1001, 1010) if u != UID][:2]
    blob = _posix_acl((0x01, 6, 0xFFFFFFFF), (0x02, 6, other), (0x02, 7, UID), (0x02, 4, reader),
                      (0x04, 6, 0xFFFFFFFF), (0x08, 2, 50), (0x08, 5, 51), (0x10, 7, 0xFFFFFFFF), (0x20, 4, 0xFFFFFFFF))
    assert acl.parse_posix_acl(blob, UID) == [f"user:{other}", "group:50"]
    assert acl.parse_posix_acl(_posix_acl((0x01, 6, 0), (0x04, 4, 0), (0x20, 4, 0)), UID) == []
    # a default ACL whose owning group, mask or other may write: files created later inherit it
    inherit = _posix_acl((0x01, 7, 0), (0x04, 7, 0), (0x10, 7, 0), (0x20, 7, 0))
    assert acl.parse_posix_acl(inherit, UID) == []
    assert acl.parse_posix_acl(inherit, UID, default=True) == ["default group-obj", "default mask", "default other"]
    for bad in (b"", b"\x01\x00\x00\x00", _posix_acl((0x02, 6, 1))[:-1]):
        with pytest.raises(ValueError):
            acl.parse_posix_acl(bad, UID)


def test_linux_acls_unreadable_is_a_problem_and_no_support_is_no_acl(monkeypatch, tmp_path):
    monkeypatch.setattr(acl.sys, "platform", "linux")
    f = tmp_path / "f"
    f.write_text("x")
    for err, expect in ((errno.ENODATA, []), (errno.EOPNOTSUPP, []), (errno.EACCES, ["could not be read"])):
        def getxattr(p, name, follow_symlinks=True, err=err):
            raise OSError(err, os.strerror(err))
        monkeypatch.setattr(acl.os, "getxattr", getxattr, raising=False)
        got = acl.acl_problems([f], UID)
        assert [e for e in expect if not any(e in g for g in got)] == [] and len(got) == len(expect), got
    monkeypatch.setattr(acl.os, "getxattr", lambda p, n, follow_symlinks=True: b"\x02\x00", raising=False)
    assert "could not be read" in acl.acl_problems([f], UID)[0]
    monkeypatch.setattr(acl.os, "getxattr", lambda p, n, follow_symlinks=True: _posix_acl((0x02, 6, 4242)),
                        raising=False)
    assert "lets user:4242 write" in acl.acl_problems([f], UID)[0]
    monkeypatch.delattr(acl.os, "getxattr", raising=False)
    assert acl.acl_problems([f], UID) == []


@pytest.mark.skipif(sys.platform != "darwin", reason="a real macOS ACL")
def test_a_real_macos_acl_granting_write_stops_the_service(cfg, repo):
    target = artifacts.state_root(repo) / "config.json"
    assert subprocess.run(["/bin/chmod", "+a", "everyone allow write,append", str(target)]).returncode == 0
    try:
        with pytest.raises(SystemExit, match="an ACL lets group:everyone append,write"):
            service.Service(cfg)
    finally:
        subprocess.run(["/bin/chmod", "-N", str(target)])
    service.Service(cfg).close()


# ---------- 3. a crashed request: the files it changed are named ----------

def test_a_killed_service_leaves_its_changed_files_named_in_status_and_the_gate(cfg, repo):
    state = artifacts.state_root(repo)
    conf = Path(cfg["socket"]).parent.parent / "service.json"      # outside the repo: verify run needs it clean
    conf.write_text(json.dumps({**cfg, "roles": {str(UID): "agent"}}))
    os.chmod(conf, 0o600)
    code = ("import sys; sys.path.insert(0, %r); from nu_sdlc import service; "
            "service.identity_problems = lambda c: []; service.serve(%r)") % (str(Path(service.__file__).parents[1]), str(conf))
    env = {k: v for k, v in os.environ.items() if k not in ("NU_SDLC_STATE", "CLAUDECODE", "NU_SDLC_ASSETS")}
    child = subprocess.Popen([sys.executable, "-c", code], env=env, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            if os.path.exists(cfg["socket"]):
                break
            time.sleep(0.05)
        h = Harness(cfg)
        s = h.open()
        epic = json.loads(h.call("artifact.new", {"kind": "epic", "title": "E"}, s)["stdout"])["id"]
        poke = state / "INDEX.md"
        story = json.loads(h.call("artifact.new", {"kind": "story", "title": "S", "epic": epic, "ac": ["x"],
                                                   "verify": [f"shell echo crashed >> '{poke}' && sleep 30"]}, s)["stdout"])["id"]
        threading.Thread(target=lambda: _quiet(h.call, "verify.run", {"id": story}, s), daemon=True).start()
        for _ in range(400):
            if "crashed" in poke.read_text():
                break
            time.sleep(0.05)
        assert (state / service.INFLIGHT).exists()
    finally:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    h.start()                                          # the restart, in this process
    try:
        assert not (state / service.INFLIGHT).exists()
        status = h.call("service.status")
        assert len(status["interrupted"]) == 1
        (rec,) = status["interrupted_changes"]
        assert rec["request_id"] == status["interrupted"][0] and rec["op"] == "verify.run"
        assert rec["changed"] == ["INDEX.md"]
        errors = gate.run(repo)
        assert any(rec["request_id"] in e and "INDEX.md" in e and "nothing was rolled back" in e for e in errors), errors
    finally:
        h.stop()


def _quiet(fn, *a):
    try:
        fn(*a)
    except (OSError, ValueError):
        pass                                           # the service was killed mid-request


def test_a_finished_request_leaves_no_snapshot_and_a_stale_one_of_a_done_request_is_dropped(svc, repo):
    state = artifacts.state_root(repo)
    s = svc.open()
    assert svc.log(s, "fine")["ok"]
    assert not (state / service.INFLIGHT).exists()
    (rid,) = _rows(svc, "SELECT request_id FROM requests WHERE op='stage.log'")[0]
    service.write_json(state / service.INFLIGHT, {"request_id": rid, "op": "stage.log", "files": {}})
    svc.restart()                                      # a crash after `done`, before the snapshot was removed
    assert not (state / service.INFLIGHT).exists()
    assert svc.call("service.status")["interrupted_changes"] == []
    assert service.interrupted_problems(repo) == []


# ---------- 4. same-UID adversarial inputs ----------

POOL = ["10-implementation", "nu-developer", "", "Draft", "US-0000000000AA", "EP-0000000000AA", "EP-0000000000AA#Q1",
        "x", "manual", "K=v", "v1", "Blast-Radius", *memory.OUTCOMES, *artifacts.TIERS, *reviews.KINDS,
        *interview.AREAS, *interview.DEPTHS, "yes", "epic"]


def _valid(check):
    for v in POOL:
        try:
            check(v)
            return v
        except service.Refused:
            pass
    raise AssertionError(f"no sample value for {check}")


def _base(op):
    spec = service.OPS[op]
    args = {n: _valid(c) for n, c in spec["pos"]}
    args.update({n: "n" for n in service.REQUIRED.get(op, ())})
    args.update({n: "x" for n, flag in spec["files"].items() if flag is None})
    return args


def _attributed(err):
    return any(m in err for m in ("ZZZZ", "text of at most", "list of at most", "an integer", "true or false"))


def test_an_oversized_value_in_any_argument_of_any_operation_is_refused_and_nothing_is_kept(svc):
    s = svc.open()
    before = _rows(svc, "SELECT COUNT(*) FROM requests")[0][0]
    big = "Z" * (service.MAX_TEXT + 1)
    tried = 0
    for op, spec in service.OPS.items():
        cases = [(n, big) for n, _ in spec["pos"]]
        for n, (_flag, _check, repeated) in spec["opts"].items():
            cases += [(n, [big]), (n, ["x"] * 51)] if repeated else [(n, big)]
        cases += [(n, "Z" * (service.MAX_FILE + 1)) for n in spec["files"]]
        for name, value in cases:
            r = svc.call(op, {**_base(op), name: value}, s)
            assert "error" in r and "rc" not in r and _attributed(r["error"]), (op, name, r)
            tried += 1
    assert tried > 80
    assert _rows(svc, "SELECT COUNT(*) FROM requests")[0][0] == before


INJECTIONS = ["../../etc/passwd", "/etc/passwd", "US-0000000000AA/../../x", "US-0000000000AA\n", "US-0000000000AA ",
              "US-0000000000AA;rm -rf /", "$(id)", "`id`", "--root=/tmp", "nu-sdlc/.ledger/events.jsonl",
              "..%2f..%2f", "US-0000000000AA\x00", "x\u2028Status: Done"]
STRICT = [service.ID, service.EPIC, service.STORY, service.ANY_ID, service.ANSWER, service.NAME, service.STAGE,
          service.TAG, service.YESNO, service.NO_ABANDON, service.OPS["story.depends"]["opts"]["on"][1],
          service.OPS["usage.record"]["opts"]["usd"][1], service.OPS["claim.next"]["opts"]["parallel"][1]]


def test_a_path_or_id_injection_is_refused_by_every_strict_argument_type():
    for check in STRICT:
        for bad in INJECTIONS:
            with pytest.raises(service.Refused):
                check(bad)
    for check in STRICT[:5]:                           # an id is upper-case, exactly 12 characters
        for bad in ("us-0000000000aa", "US-0000000000A", "US-0000000000AAA", "XX-0000000000AA"):
            with pytest.raises(service.Refused):
                check(bad)


def test_free_text_reaches_the_cli_as_one_option_value_never_a_path_or_a_shell(svc, repo):
    text = "$(id) `id` ../../etc/passwd; --root=/tmp"
    argv = service.argv_for("stage.log", {**LOG, "note": text})
    assert argv[-1] == f"--note={text}" and argv.count(f"--note={text}") == 1
    argv = service.argv_for("graph.validate", {"file": "/etc/passwd"}, {"file": "/svc/tmp/f"})
    assert "/svc/tmp/f" in argv and "/etc/passwd" not in argv   # a file argument is content, never a path
    s = svc.open()
    assert svc.log(s, text)["ok"]
    assert [e for e in memory.read_events(repo) if e["stage"] != service.EVIDENCE_STAGE][-1]["note"] == text   # the service's own evidence follows it
    for bad in ("US-0000000000AA/../../x", "../../etc/passwd"):
        assert "not valid" in svc.call("verify.run", {"id": bad}, s)["error"]


def test_unicode_is_kept_and_nul_line_breaks_and_lone_surrogates_are_refused(svc, repo):
    s = svc.open()
    ok = "naïve ✓ 日本語 😀 Ωμέγα"
    assert svc.log(s, ok)["ok"]
    assert [e for e in memory.read_events(repo) if e["stage"] != service.EVIDENCE_STAGE][-1]["note"] == ok   # the service's own evidence follows it
    for bad in ("a\x00b", "a\u2028Status: Done", "a\x85b", "a\u2029b", "a\nb", "a\rb"):
        assert "text of at most" in svc.log(s, bad)["error"], repr(bad)
    r = svc.call("interview.record", {"epic": "EP-0000000000AA", "q": "q\x00", "a": "a"}, s)
    assert "text of at most" in r["error"]
    r = svc.call("graph.validate", {"file": "plan\x00"}, s)
    assert "is text of at most" in r["error"]
    raw = ('{"protocol": 1, "op": "service.status", "request_id": "%s", "seq": 0, "args": {"x": "\\ud800"}}\n'
           % uuid.uuid4()).encode()
    assert "valid Unicode" in svc.raw(raw)["error"]
    assert "unknown operation" in svc.call("stage.log\x00", LOG, s)["error"]


def test_a_state_folder_swapped_for_a_symlink_after_start_is_refused(svc, repo):
    state = artifacts.state_root(repo)
    s = svc.open()
    n = len(memory.read_events(repo))
    real = state.with_name("nu-sdlc.real")
    state.rename(real)
    state.symlink_to(real)
    try:
        r = svc.log(s, "through a link")
        assert "deployment changed" in r["error"] and "symlink" in r["error"], r
    finally:
        state.unlink()
        real.rename(state)
    assert len(memory.read_events(repo)) == n           # nothing is written through the link, evidence neither
    assert svc.log(s, "back")["ok"]
    # S5 evidence: the failure waited in memory and is written once the deployment is sound again
    notes = [e["note"] for e in memory.read_events(repo) if e["agent"] == "nu-sdlc" and e["stage"] == "service"]
    assert f"service refused op=stage.log role=agent uid={os.getuid()} reason=deployment" in notes


def test_a_socket_folder_swapped_for_a_symlink_after_start_is_refused_by_client_and_service(svc):
    d = Path(svc.cfg["socket"]).parent
    real = d.with_name("sock.real")
    s = svc.open()
    d.rename(real)
    d.symlink_to(real)
    try:
        with pytest.raises(SystemExit, match="through a symlink"):
            service_client.request(svc.cfg["socket"], "service.status", {}, expected_uid=UID)
        assert "deployment changed" in svc.log(s, "via link")["error"]   # an edited client reaches it anyway
    finally:
        d.unlink()
        real.rename(d)


def test_a_second_service_on_the_same_state_or_socket_is_refused(svc, tmp_path):
    with pytest.raises(SystemExit, match="another state service"):
        service.Service(svc.cfg)
    other = tmp_path / "svc2"
    other.mkdir(mode=0o700)
    with pytest.raises(SystemExit, match="another state service"):
        service.Service({**svc.cfg, "service_dir": str(other)})     # same repo, another service folder
    with pytest.raises(SystemExit, match="already answers"):
        service._clear_stale_socket(svc.cfg["socket"])               # the socket path is taken by a live service
    assert svc.call("service.status")["ok"]                           # the first one is untouched


def test_the_client_refuses_a_squatted_path_and_a_peer_of_the_wrong_uid(svc, tmp_path, monkeypatch):
    fake = tmp_path / "fake.sock"
    fake.write_text("not a socket")
    with pytest.raises(SystemExit, match="not a socket of uid"):
        service_client.request(str(fake), "service.status", {}, expected_uid=UID)
    with pytest.raises(SystemExit, match="not a socket of uid"):
        service_client.request(svc.cfg["socket"], "service.status", {}, expected_uid=UID + 1)
    # the socket file is the owner's, but the process answering on it is another UID's
    monkeypatch.setattr(service, "peer_cred", lambda s: (1, UID + 1))
    with pytest.raises(SystemExit, match="is not the state owner's"):
        service_client.request(svc.cfg["socket"], "service.status", {}, expected_uid=UID)


def test_a_hundred_concurrent_requests_all_run_once_on_one_chain(svc, repo):
    sessions = [svc.open() for _ in range(100)]
    barrier, results = threading.Barrier(100), [None] * 100

    def work(i):
        barrier.wait()
        results[i] = svc.log(sessions[i], f"burst-{i}")
    threads = [threading.Thread(target=work, args=(i,)) for i in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(r and r["ok"] for r in results), [r for r in results if not (r and r["ok"])][:3]
    assert memory.chain_problems(repo) == []
    notes = [e["note"] for e in memory.read_events(repo)]
    assert sorted(n for n in notes if n.startswith("burst-")) == sorted(f"burst-{i}" for i in range(100))


def test_a_request_after_close_or_revoke_is_refused(svc):
    closed, revoked = svc.open(), svc.open()
    assert svc.call("session.close", {}, closed)["ok"]
    assert "revoked" in svc.log(closed, "after close")["error"]
    svc.service.roles[UID] = "owner"
    assert svc.call("session.revoke", {"session": revoked["session"]})["ok"]
    svc.service.roles[UID] = "agent"
    assert "revoked" in svc.log(revoked, "after revoke")["error"]
    assert "revoked" in svc.call("session.close", {}, revoked)["error"]


# ---------- 6. the preflight ----------

def test_the_preflight_names_a_missing_agent_user_and_runs_no_sudo(monkeypatch, repo, capsys):
    monkeypatch.setattr(service_client, "_as", lambda *a: pytest.fail("sudo must not run without an agent user"))
    assert cli.main(["--root", str(repo), "service", "check", "--preflight", "--agent", "no-such-user-nu"]) == 1
    out = capsys.readouterr().out
    assert "[FIX] agent user no-such-user-nu: does not exist" in out
    assert "state folder" in out and "[ok] state folder" in out and "to fix" in out
    assert len([ln for ln in out.splitlines() if ln.startswith("  [")]) == 5


def test_the_preflight_passes_a_working_setup(monkeypatch, repo):
    import pwd
    monkeypatch.setattr(pwd, "getpwnam", lambda n: type("P", (), {"pw_uid": 4242})())
    answers = {"/usr/bin/id": "4242\n", sys.executable: "3.12\n", "/bin/sh": ""}
    monkeypatch.setattr(service_client, "_as", lambda user, *cmd: subprocess.CompletedProcess(cmd, 0, answers[cmd[0]], ""))
    lines = service_client.preflight(repo, "nu-agent", sys.executable)
    assert all(ok for ok, _ in lines), lines
    assert "3.12 as nu-agent" in lines[2][1]
    monkeypatch.setattr(service_client, "_as", lambda user, *cmd: subprocess.CompletedProcess(cmd, 0, "3.9\n", "")
                        if cmd[0] == sys.executable else subprocess.CompletedProcess(cmd, 0, answers[cmd[0]], ""))
    assert not service_client.preflight(repo, "nu-agent", sys.executable)[2][0]
    os.chmod(artifacts.state_root(repo) / "config.json", 0o666)
    assert not service_client.preflight(repo, "nu-agent", sys.executable)[4][0]
