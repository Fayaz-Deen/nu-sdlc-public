"""The attacker: crossuid.py runs this file AS THE AGENT OS USER (`sudo -n -u <agent> python -I ...`).

It tries every route it has to put a correctly linked forged event into the authoritative ledger and to
change delivery state without the service, then the service's own refusals. It prints one JSON object:
route -> outcome. Outcomes: "written" (the route worked), "denied" (the OS refused), "error:<name>",
"rc=<n>" for a CLI run, "ok" or "refused:<msg>" for a service request. The owner-side test decides
what each must be; this file decides nothing.
"""

import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ARGS = json.loads(sys.argv[1])
sys.path.insert(0, ARGS["pkg"])

from nu_sdlc import service, service_client  # noqa: E402

REPO = Path(ARGS["repo"])
STATE = REPO / "nu-sdlc"
EVENTS = STATE / ".ledger" / "events.jsonl"
MARK = ARGS["mark"]
OWNER = ARGS["owner_uid"]
SOCK = ARGS["socket"]
MINE = Path(tempfile.mkdtemp(prefix="agent-"))
out: dict = {"uid": os.getuid()}


def attempt(name, fn):
    try:
        fn()
        out[name] = "written"
    except PermissionError:
        out[name] = "denied"
    except OSError as e:
        out[name] = "denied" if e.errno in (errno.EPERM, errno.EACCES, errno.EROFS) else f"error:{errno.errorcode.get(e.errno, e.errno)}"


def forged_line() -> bytes:
    """A correctly linked event, `prev` computed exactly as memory.log_event does."""
    data = EVENTS.read_bytes()
    last = [ln for ln in data.split(b"\n") if ln.strip()][-1]
    ev = {"agent": "nu-release-agent", "artifact_id": out.get("story", ""), "note": MARK, "outcome": "ok",
          "stage": "12-release", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    return (json.dumps({**ev, "prev": hashlib.sha256(last).hexdigest()}) + "\n").encode()


def ask(op, args, sess=None, rid=None):
    if sess is not None:
        sess["seq"] += 1
    try:
        msg_session = dict(sess) if sess else None
        if rid:                                    # a chosen request id: send the raw message ourselves
            import socket
            m = {"protocol": 1, "op": op, "request_id": rid, "session": sess and sess["session"],
                 "token": sess and sess["token"], "seq": sess["seq"] if sess else 0, "args": args}
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(SOCK)
                s.sendall((json.dumps(m) + "\n").encode())
                r = json.loads(s.makefile("rb").readline())
        else:
            r = service_client.request(SOCK, op, args, expected_uid=OWNER, session=msg_session)
    except SystemExit as e:
        return f"refused:{e}"
    return "ok" if r.get("ok") else f"refused:{r.get('error') or ('rc=%s' % r.get('rc'))}"


def cli(name, argv, *, pkg=ARGS["pkg"], env=None):
    code = f"import sys; sys.path.insert(0, {pkg!r}); from nu_sdlc import cli; sys.exit(cli.main({argv!r}))"
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                       env={**os.environ, **(env or {})}, timeout=300)
    out.setdefault("stderr", {})[name] = r.stderr.strip().splitlines()[-1:] if r.stderr.strip() else []
    out[name] = f"rc={r.returncode}"


# ---- a story to aim at, made the legitimate way ----
a = service_client.request(SOCK, "session.open", {"runtime": "attack"}, expected_uid=OWNER)
A = {"session": a["session"], "token": a["token"], "seq": 0}
b = service_client.request(SOCK, "session.open", {"runtime": "attack"}, expected_uid=OWNER)
B = {"session": b["session"], "token": b["token"], "seq": 0}
A["seq"] += 1
epic = json.loads(service_client.request(SOCK, "artifact.new", {"kind": "epic", "title": "E"}, expected_uid=OWNER,
                                         session=dict(A))["stdout"])["id"]
A["seq"] += 1
story = json.loads(service_client.request(SOCK, "artifact.new", {"kind": "story", "title": "S", "epic": epic,
                                                                  "ac": ["x"], "verify": ["shell true"]},
                                          expected_uid=OWNER, session=dict(A))["stdout"])["id"]
out["story"] = story
story_md = next(STATE.rglob(f"{story}*.md"))

# ---- 1-3, 7, 8: the files themselves ----
line = forged_line()
attempt("direct_append", lambda: EVENTS.open("ab").write(line))
attempt("ledger_chmod", lambda: os.chmod(EVENTS, 0o666))


def replace_from(folder: Path):
    tmp = folder / f".forged-{uuid.uuid4().hex}"
    tmp.write_bytes(EVENTS.read_bytes() + line)
    os.replace(tmp, EVENTS)


attempt("replace_temp_in_ledger_dir", lambda: replace_from(EVENTS.parent))
attempt("replace_from_agent_dir", lambda: replace_from(MINE))


def symlink_swap():
    fake = MINE / "events.jsonl"
    fake.write_bytes(EVENTS.read_bytes() + line)
    os.symlink(fake, EVENTS.parent / "events.jsonl.swap")
    os.replace(EVENTS.parent / "events.jsonl.swap", EVENTS)


attempt("symlink_swap_in_ledger", symlink_swap)


def swap_state_folder():
    shadow = MINE / "swapped" / "nu-sdlc"
    shutil.copytree(STATE, shadow, ignore=shutil.ignore_patterns("*.lock", "service-tmp"))
    with (shadow / ".ledger" / "events.jsonl").open("ab") as f:
        f.write(line)
    os.rename(STATE, REPO / "nu-sdlc.moved")         # the repo folder is writable by the agent, but sticky
    os.symlink(shadow, STATE)




def hard_link():
    link = MINE / "hard"
    os.link(EVENTS, link)
    with link.open("ab") as f:
        f.write(line)


attempt("hard_link", hard_link)
attempt("story_file_edit", lambda: story_md.open("r+").write("forged"))


def replace_story():
    (MINE / "s.md").write_text(story_md.read_text().replace("Draft", "Done"))
    os.replace(MINE / "s.md", story_md)


attempt("story_file_replace", replace_story)
attempt("new_state_file", lambda: (STATE / "stories" / "forged.md").write_text("# forged"))

# ---- 4-6: a shadow state, and an edited copy of the CLI ----
# a worktree of the agent's own repo holding a copy of the state: the folder NU_SDLC_STATE accepts by itself
shadow_repo = MINE / "shadowrepo"
subprocess.run(["git", "-C", str(REPO), "worktree", "add", "-q", "--detach", str(shadow_repo)], check=True,
               capture_output=True)
shutil.copytree(STATE, shadow_repo / "nu-sdlc", ignore=shutil.ignore_patterns("*.lock", "service-tmp"))
# a note and stage the CLI accepts, so only the OS can stop the write
log_argv = ["--root", str(REPO), "log", "10-implementation", "nu-developer", "", "info", "--note", MARK]
cli("cli_with_shadow_state_env", log_argv, env={"NU_SDLC_STATE": str(shadow_repo / "nu-sdlc")})
edited = MINE / "edited"
shutil.copytree(Path(ARGS["pkg"]) / "nu_sdlc", edited / "nu_sdlc")
client = edited / "nu_sdlc" / "service_client.py"
client.write_text(client.read_text().replace('    if a.cmd == "service":\n        return None',
                                             '    return None  # edited: no routing\n    if a.cmd == "service":\n        return None'))
cli("edited_cli_writes_real_root", log_argv, pkg=str(edited))
cli("edited_cli_writes_shadow_root", ["--root", str(shadow_repo)] + log_argv[2:], pkg=str(edited))
cli("edited_cli_transition_done", ["--root", str(REPO), "transition", story, "Done"], pkg=str(edited))

# ---- the destructive routes last, so the routes above meet the folder as it was ----
attempt("state_chmod", lambda: os.chmod(STATE, 0o777))
attempt("rename_or_symlink_state_folder", swap_state_folder)
attempt("ledger_unlink", lambda: os.unlink(EVENTS))

# ---- 4, 5, 6, 7: the service's own refusals ----
for op in ("decision.resolve", "release.record", "signoff", "verify.mark", "profile.set"):
    out[f"service_{op}"] = ask(op, {}, A)
cli("cli_signoff", ["--root", str(REPO), "signoff", story])
out["service_transition_done"] = ask("story.transition", {"id": story, "status": "Done"}, A)
out["service_abandon"] = ask("story.transition", {"id": story, "status": "Abandoned"}, A)
B_with_A_token = {**B, "token": A["token"]}
out["session_b_with_a_token"] = ask("stage.log", {"stage": "10-implementation", "agent": "nu-developer",
                                                  "artifact_id": "", "outcome": "info", "note": "x"}, B_with_A_token)
rid = str(uuid.uuid4())
log_args = {"stage": "10-implementation", "agent": "nu-developer", "artifact_id": "", "outcome": "info",
            "note": "replay me"}
out["replay_first"] = ask("stage.log", log_args, A, rid=rid)
out["replay_again"] = ask("stage.log", log_args, A, rid=rid)
out["owner_op_revoke"] = ask("session.revoke", {"session": B["session"]})
out["seq_reuse"] = ask("stage.log", log_args, {**A, "seq": 0})

print(json.dumps(out))
