"""The state service under ONE OS user (service.py, protocol v1).

What these tests show: the protocol's own checks (schema, sizes, versions, the operation allowlist,
sessions, replay, sequence, roles, the deployment's paths and modes) and that operations go through the
CLI's existing state model, one at a time, keeping one chain.

What they cannot show: the OS boundary. The test's UID is mapped to role `agent` and also owns the
state, so it could write the files directly; `service.identity_problems` (the owner is not an agent, the
runner is another UID) is replaced here because one UID cannot pass it. The boundary is tested only by
test_state_service_boundary.py with a real second user.
"""

import json
import os
import shutil
import socket
import tempfile
import threading
import uuid
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, human, memory, service, service_client

UID = os.getuid()


class Harness:
    def __init__(self, cfg):
        self.cfg = cfg
        self.server = None

    def start(self):
        self.server = service.Server(service.Service(self.cfg))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.service.close()

    def restart(self):
        self.stop()
        self.start()

    @property
    def service(self):
        return self.server.service

    def raw(self, data: bytes) -> dict:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(60)
            s.connect(self.cfg["socket"])
            try:
                s.sendall(data)
                s.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            return json.loads(s.makefile("rb").readline())

    def call(self, op, args=None, sess=None, *, seq=None, request_id=None, token=None, protocol=1):
        msg = {"protocol": protocol, "op": op, "request_id": request_id or str(uuid.uuid4()),
               "session": None, "seq": 0, "args": args or {}}
        if sess is not None:
            sess["seq"] += 1
            msg.update(session=sess["session"], token=token or sess["token"], seq=sess["seq"] if seq is None else seq)
        return self.raw((json.dumps(msg) + "\n").encode())

    def open(self, **args):
        r = self.call("session.open", {"runtime": "test", **args})
        assert r["ok"], r
        return {"session": r["session"], "token": r["token"], "seq": 0}

    def log(self, sess, note):
        return self.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "",
                                       "outcome": "info", "note": note}, sess)


def _config(repo):
    base = Path(tempfile.mkdtemp(prefix="nus", dir=os.path.realpath("/tmp")))   # a socket path stays short
    os.chmod(base, 0o700)
    (base / "sock").mkdir(mode=0o700)
    (base / "svc").mkdir(mode=0o700)
    return {"repo": str(repo), "socket": str(base / "sock" / "s"), "service_dir": str(base / "svc"),
            "roles": {UID: "agent"}, "runner": ["/usr/bin/env", "NU_SDLC_RUNNER_MARK=1"], "session_ttl_sec": 3600}


@pytest.fixture
def cfg(repo, monkeypatch):
    # one UID cannot pass the identity checks (owner != agent, runner is another UID): they need a second user
    monkeypatch.setattr(service, "identity_problems", lambda cfg: [])
    c = _config(repo)
    yield c
    shutil.rmtree(Path(c["socket"]).parent.parent, ignore_errors=True)
    (artifacts.state_root(repo) / service.MARKER).unlink(missing_ok=True)


@pytest.fixture
def svc(cfg):
    h = Harness(cfg)
    h.start()
    yield h
    h.stop()


# ---------- the request itself ----------

def test_invalid_oversized_and_unknown_version_requests_are_refused(svc):
    assert "one JSON object" in svc.raw(b"not json\n")["error"]
    assert "one JSON object" in svc.raw(b"[1, 2]\n")["error"]
    assert "protocol" in svc.call("service.status", protocol=2)["error"]
    assert "protocol" in svc.call("service.status", protocol="1")["error"]
    assert "one line of at most" in svc.raw(b"{" + b" " * (service.MAX_LINE + 100))["error"]
    assert "uuid4" in svc.call("service.status", request_id=str(uuid.uuid1()))["error"]
    extra = json.dumps({"protocol": 1, "op": "service.status", "request_id": str(uuid.uuid4()), "seq": 0, "x": 1})
    assert "unknown request field" in svc.raw(extra.encode() + b"\n")["error"]


def test_unknown_ops_are_refused_and_there_is_no_generic_write(svc):
    s = svc.open()
    for op in ("ledger.append", "file.write", "command.run", "cli.main", "nope"):
        assert "unknown operation" in svc.call(op, {}, s)["error"]
    for name, spec in service.OPS.items():
        assert spec["words"][0] not in ("init", "adopt", "install", "hooks", "human", "profile", "feedback"), name
    r = svc.call("stage.log", {"stage": "x", "agent": "nu-developer", "artifact_id": "", "outcome": "info",
                               "note": "n", "path": "/etc/passwd"}, s)
    assert "unknown argument" in r["error"]


def test_no_operation_is_a_human_only_verb(svc):
    for name, spec in service.OPS.items():
        words = " ".join(spec["words"])
        assert not any(words == h or words.startswith(h + " ") or h.startswith(words + " --") for h in human.HUMAN_ONLY), name
    s = svc.open()
    for op in ("decision.resolve", "verify.mark", "signoff", "release.record", "profile.set", "interview.confirm",
               "pr.open", "human.enroll"):
        assert "unknown operation" in svc.call(op, {}, s)["error"]
    r = svc.call("story.transition", {"id": "US-0000000000AA", "status": "Abandoned"}, s)
    assert "is not one of" in r["error"]


def test_argument_values_cannot_become_options(svc):
    s = svc.open()
    r = svc.call("stage.log", {"stage": "10-implementation", "agent": "--help", "artifact_id": "", "outcome": "info"}, s)
    assert "not valid" in r["error"]
    r = svc.call("artifact.new", {"kind": "epic", "title": "--root=/tmp"}, s)
    assert "may not start with '-'" in r["error"]


# ---------- sessions, replay, sequence, roles ----------

def test_a_request_without_a_session_is_refused(svc):
    r = svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "",
                               "outcome": "info"})
    assert "no session" in r["error"]


def test_a_replayed_request_id_is_refused_also_after_a_restart(svc, repo):
    s = svc.open()
    rid = str(uuid.uuid4())
    first = svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "",
                                   "outcome": "info", "note": "once"}, s, request_id=rid)
    assert first["ok"], first
    assert "replay" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                              "artifact_id": "", "outcome": "info", "note": "once"}, s, request_id=rid)["error"]
    svc.restart()
    assert "replay" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                              "artifact_id": "", "outcome": "info", "note": "once"}, s, request_id=rid)["error"]
    assert sum(e["note"] == "once" for e in memory.read_events(repo)) == 1


def test_a_sequence_number_that_does_not_rise_is_refused(svc):
    s = svc.open()
    assert svc.log(s, "one")["ok"]
    assert "not above" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                                 "artifact_id": "", "outcome": "info"}, s, seq=1)["error"]
    assert "not above" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                                 "artifact_id": "", "outcome": "info"}, s, seq=0)["error"]


def test_expired_and_revoked_sessions_are_refused(svc):
    old, gone = svc.open(), svc.open()
    with svc.service.lock, svc.service.db:
        svc.service.db.execute("UPDATE sessions SET expires=0 WHERE id=?", (old["session"],))
    assert "expired" in svc.log(old, "late")["error"]
    svc.service.roles[UID] = "owner"                  # the owner revokes; one UID plays both roles here
    assert svc.call("session.revoke", {"session": gone["session"]})["ok"]
    svc.service.roles[UID] = "agent"
    assert "revoked" in svc.log(gone, "after revoke")["error"]


def test_one_sessions_token_does_not_open_another_session(svc):
    a, b = svc.open(), svc.open()
    assert "not this session's" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                                          "artifact_id": "", "outcome": "info"}, b, token=a["token"])["error"]


def test_a_uid_with_no_role_is_refused(svc):
    svc.service.roles.clear()
    assert "has no role" in svc.call("service.status")["error"]


def test_owner_operations_are_not_an_agents_and_agent_operations_not_the_owners(svc):
    s = svc.open()
    assert "not an operation of role agent" in svc.call("session.revoke", {"session": s["session"]})["error"]
    svc.service.roles[UID] = "owner"
    assert "not an operation of role owner" in svc.log(s, "as owner")["error"]


def test_a_session_scoped_to_a_story_cannot_act_on_another(svc):
    s = svc.open(story="US-0000000000AA")
    r = svc.call("verify.run", {"id": "US-0000000000BB"}, s)
    assert "scoped to US-0000000000AA" in r["error"]


# ---------- the single writer and the state model ----------

def test_concurrent_requests_keep_one_unbroken_chain(svc, repo):
    sessions = [svc.open() for _ in range(6)]
    results = []

    def work(i, s):
        for n in range(5):
            results.append(svc.log(s, f"w{i}-{n}")["ok"])
    threads = [threading.Thread(target=work, args=(i, s)) for i, s in enumerate(sessions)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(results) and len(results) == 30
    assert memory.chain_problems(repo) == []
    notes = [e["note"] for e in memory.read_events(repo)]
    assert all(f"w{i}-{n}" in notes for i in range(6) for n in range(5))
    for i in range(6):                                  # each session's events in the order it sent them
        mine = [x for x in notes if x.startswith(f"w{i}-")]
        assert mine == [f"w{i}-{n}" for n in range(5)]


def test_a_restart_keeps_the_chain(svc, repo):
    s = svc.open()
    assert svc.log(s, "before")["ok"]
    svc.restart()
    assert svc.log(s, "after")["ok"]
    assert memory.chain_problems(repo) == []
    status = svc.call("service.status")
    assert status["ok"] and status["chain_problems"] == [] and status["interrupted"] == []


def test_an_interrupted_request_stays_consumed_and_is_reported(svc):
    rid = str(uuid.uuid4())
    with svc.service.lock, svc.service.db:          # what a crash between `begin` and `done` leaves
        svc.service.db.execute("INSERT INTO requests VALUES (?,NULL,0,'stage.log','{}',0,0,0,'begin',NULL,0,NULL)", (rid,))
    svc.restart()
    assert svc.call("service.status")["interrupted"] == [rid]
    s = svc.open()
    assert "replay" in svc.call("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                              "artifact_id": "", "outcome": "info"}, s, request_id=rid)["error"]


def _new(svc, s, **args):
    r = svc.call("artifact.new", args, s)
    assert r["ok"], r
    return json.loads(r["stdout"])["id"]


def test_a_transition_the_state_model_forbids_is_refused_through_the_service(svc, repo):
    s = svc.open()
    epic = _new(svc, s, kind="epic", title="E")
    story = _new(svc, s, kind="story", title="S", epic=epic, ac=["works"], verify=["shell true"])
    r = svc.call("story.transition", {"id": story, "status": "Done"}, s)
    assert not r["ok"] and r["rc"] != 0
    assert artifacts.find(repo, story).status == "Draft"


def test_untrusted_commands_run_through_the_runner(svc, repo, git):
    s = svc.open()
    epic = _new(svc, s, kind="epic", title="E")
    story = _new(svc, s, kind="story", title="S", epic=epic, ac=["ran as the runner"],
                 verify=['shell test "$NU_SDLC_RUNNER_MARK" = 1'])
    r = svc.call("verify.run", {"id": story}, s)
    assert r["ok"], r                                  # the variable only the runner prefix sets was there
    assert "NU_SDLC_RUNNER_MARK" not in os.environ


def test_the_runner_wraps_every_program_and_none_starts_without_one():
    import subprocess
    popen = service.runner_popen(subprocess.Popen, ["/usr/bin/env", "X_MARK=7"])
    with popen("echo $X_MARK", shell=True, stdout=subprocess.PIPE, text=True) as p:
        assert p.communicate()[0].strip() == "7"
    with pytest.raises(OSError, match="no runner"):
        service.runner_popen(subprocess.Popen, [])(["true"])


def test_identity_checks_fail_under_one_uid(repo):
    # the real checks, unpatched: one UID is never a boundary, so `service check` must say so
    c = _config(repo)
    try:
        problems = service.identity_problems({**c, "runner": []}) + service.identity_problems(c)
        assert any("mapped to role agent" in p for p in problems)
        assert any("no runner" in p for p in problems)
        assert any("never the owner" in p for p in problems)
    finally:
        shutil.rmtree(Path(c["socket"]).parent.parent, ignore_errors=True)


def test_peer_credentials_name_the_calling_process():
    a, b = socket.socketpair(socket.AF_UNIX)
    with a, b:
        assert service.peer_cred(a) == (os.getpid(), UID)


# ---------- the deployment's paths and modes ----------

def test_unsafe_state_permissions_stop_the_service(cfg, repo):
    state = artifacts.state_root(repo)
    os.chmod(state, 0o777)
    with pytest.raises(SystemExit, match="writable by group or others"):
        service.Service(cfg)
    os.chmod(state, 0o755)
    os.chmod(state / "config.json", 0o666)
    with pytest.raises(SystemExit, match="config.json"):
        service.Service(cfg)
    os.chmod(state / "config.json", 0o644)
    (state / "epics" / "link.md").symlink_to("/etc/hosts")
    with pytest.raises(SystemExit, match="symlink"):
        service.Service(cfg)


def test_a_symlinked_repo_path_stops_the_service(cfg, repo, tmp_path_factory):
    link = tmp_path_factory.mktemp("l") / "repo"
    link.symlink_to(repo)
    with pytest.raises(SystemExit, match="symlink"):
        service.Service({**cfg, "repo": str(link)})


def test_unsafe_socket_or_service_folders_stop_the_service(cfg):
    sock_dir, svc_dir = Path(cfg["socket"]).parent, Path(cfg["service_dir"])
    os.chmod(sock_dir, 0o777)
    with pytest.raises(SystemExit, match="socket_dir"):
        service.Service(cfg)
    os.chmod(sock_dir, 0o700)
    os.chmod(svc_dir, 0o750)
    with pytest.raises(SystemExit, match="service_dir"):
        service.Service(cfg)


def test_a_file_squatting_the_socket_path_stops_the_service(cfg):
    Path(cfg["socket"]).write_text("not a socket")
    with pytest.raises(SystemExit, match="not this user's socket"):
        service.Server(service.Service(cfg))


def test_the_config_must_be_the_owners_and_unwritable_by_others(cfg, tmp_path):
    p = tmp_path / "service.json"
    p.write_text(json.dumps({**cfg, "roles": {str(UID): "agent"}}))
    os.chmod(p, 0o600)
    assert service.load_config(p)["roles"] == {UID: "agent"}
    os.chmod(p, 0o666)
    with pytest.raises(SystemExit, match="writable"):
        service.load_config(p)


# ---------- the CLI as a client ----------

def test_the_cli_sends_writes_to_the_service_and_refuses_the_rest(svc, repo, monkeypatch, tmp_path):
    monkeypatch.setenv(service.SOCKET_ENV, svc.cfg["socket"])
    session_file = tmp_path / "session.json"
    assert cli.main(["--root", str(repo), "service", "open", "--runtime", "test", "--out", str(session_file)]) == 0
    assert oct(session_file.stat().st_mode & 0o777) == "0o600"
    monkeypatch.setenv(service_client.SESSION_ENV, str(session_file))
    assert cli.main(["--root", str(repo), "log", "10-implementation", "nu-developer", "", "info",
                     "--note", "through the service"]) == 0
    assert [e for e in memory.read_events(repo) if e["stage"] != service.EVIDENCE_STAGE][-1]["note"] == "through the service"   # the service's own evidence follows it
    with svc.service.lock:
        ops = [r[0] for r in svc.service.db.execute("SELECT op FROM requests")]
    assert ops[-1] == "stage.log"
    assert cli.main(["--root", str(repo), "history", "--limit", "1"]) == 0           # a read runs locally
    with pytest.raises(SystemExit, match="not an operation of the state service"):
        cli.main(["--root", str(repo), "signoff", "US-0000000000AA"])
    with pytest.raises(SystemExit, match="not an operation of the state service"):
        cli.main(["--root", str(repo), "decision", "resolve", "DC-0000000000AA", "yes"])
    monkeypatch.setenv("NU_SDLC_STATE", str(artifacts.state_root(repo)))
    with pytest.raises(SystemExit, match="NU_SDLC_STATE is refused"):
        cli.main(["--root", str(repo), "log", "10-implementation", "nu-developer", "", "info"])


def test_the_client_refuses_a_socket_another_uid_owns(svc, repo):
    with pytest.raises(SystemExit, match="not a socket of uid"):
        service_client.request(svc.cfg["socket"], "service.status", {}, expected_uid=UID + 1)


# ---------- S5 evidence: each decision of the boundary, in the ledger, under the reserved name ----------

_CONTRACT = json.loads((Path(__file__).resolve().parents[2] / "docs/audit-100-readiness/level5-contracts.proposed.json")
                       .read_text())["contracts"]["S5"]


def _s5(event):
    """None (not an S5 opportunity), 'observed' or 'failed', as the proposed contract sorts it."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("es", Path(__file__).resolve().parents[2] / "scripts/evidence_snapshot.py")
    es = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(es)
    if not es._matches(_CONTRACT["opportunity"], event):
        return None
    failed = es._matches(_CONTRACT["failure"], event) or not es._matches(_CONTRACT["observation"], event)
    return "failed" if failed else "observed"


def _service_events(repo):
    return [e for e in memory.read_events(repo, stage=service.EVIDENCE_STAGE) if e["agent"] == "nu-sdlc"]


def test_s5_an_accepted_operation_is_recorded_after_it_ran(svc, repo):
    s = svc.open()
    assert svc.log(s, "secret-looking text sk-0000")["ok"]
    [e] = _service_events(repo)
    assert e["note"] == f"service ran op=stage.log role=agent uid={UID} rc=0 deployment=ok"
    assert _s5(e) == "observed" and "sk-0000" not in e["note"] and s["token"] not in e["note"]
    assert memory.chain_problems(repo) == []


def test_s5_a_refusal_is_recorded_by_kind_once_a_minute(svc, repo):
    svc.service.roles.clear()
    for _ in range(3):
        assert "has no role" in svc.call("service.status")["error"]
    [e] = _service_events(repo)
    assert e["note"] == f"service refused op=service.status role=none uid={UID} reason=no-role" and _s5(e) == "observed"
    svc.service.roles[UID] = "agent"
    assert "unknown operation" in svc.call("file.write", {"path": "/etc/passwd"})["error"]
    assert _service_events(repo)[-1]["note"] == f"service refused op=other role=agent uid={UID} reason=unknown-op"


def test_s5_refusals_cannot_flood_the_ledger_and_a_deployment_failure_is_never_capped(svc, repo, monkeypatch):
    monkeypatch.setattr(service, "REFUSAL_EVENTS_PER_MIN", 3)
    for op in ("a", "b", "c", "d", "e"):
        svc.service._record_refusal(op, "agent", UID, "args")
    assert len(_service_events(repo)) == 3
    assert svc.service._record_refusal("stage.log", "agent", UID, service.FAILURE_REASON) is True
    assert svc.service._record_refusal("stage.log", "agent", UID, service.FAILURE_REASON) is False   # deduped
    e = _service_events(repo)[-1]
    assert e["note"].endswith(" reason=deployment") and _s5(e) == "failed"


def test_s5_a_refusal_that_cannot_be_recorded_is_still_a_refusal(svc, monkeypatch):
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    svc.service.roles.clear()
    assert svc.call("service.status")["ok"] is False


@pytest.mark.parametrize("note", [f"service ran op=stage.log role=agent uid={UID} rc=0 deployment=ok",
                                  "service refused op=other role=none uid=1 reason=no-role", "service ranking"])
def test_s5_log_refuses_a_copy_under_any_name(repo, note):
    with pytest.raises(SystemExit, match="evidence the CLI writes itself"):
        cli.main(["--root", str(repo), "log", "service", "nu-developer", "", "info", "--note", note])
