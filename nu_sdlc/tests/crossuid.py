"""A real two-user deployment of the state service, for the only tests that may claim the OS boundary.

Needs, from the environment (scripts/state-service-setup.sh prints how to make them):
- NU_SDLC_TEST_AGENT_USER: a second OS user, not root, not the user running the tests;
- a sudo rule letting the test user run anything as that user without a password (`sudo -n -u <user> true`);
- NU_SDLC_TEST_AGENT_PYTHON (default: this python): a python 3.10+ the agent user can execute.
Without them every test using `boundary` is skipped with the reason, and a skip is not a pass.

The test user is the state owner. It builds a repo the agent owns inside a sticky folder, a state
folder only it can write, starts the service with the real identity checks (nothing patched), and runs
crossuid_agent.py as the agent user.
"""

import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

import pytest

AGENT_ENV, PYTHON_ENV = "NU_SDLC_TEST_AGENT_USER", "NU_SDLC_TEST_AGENT_PYTHON"
HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent


def agent_account() -> tuple[str, int] | str:
    """(user, uid), or why the cross-user tests cannot run here."""
    user = os.environ.get(AGENT_ENV)
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        return f"{sys.platform}: the state service has no peer credentials here"
    if not user:
        return (f"no second OS user: set {AGENT_ENV}=<user> and allow `sudo -n -u <user>` for this user "
                "(scripts/state-service-setup.sh). The OS boundary cannot be shown under one UID")
    try:
        uid = pwd.getpwnam(user).pw_uid
    except KeyError:
        return f"{AGENT_ENV}={user}: no such user"
    if uid in (0, os.getuid()):
        return f"{AGENT_ENV}={user} is root or this same user: no boundary to test"
    try:
        ok = subprocess.run(["sudo", "-n", "-u", user, "--", "/usr/bin/id", "-u"], capture_output=True,
                            text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return f"cannot run as {user}: {e!r}"
    if ok.returncode != 0 or ok.stdout.strip() != str(uid):
        return f"`sudo -n -u {user}` does not work without a password: {ok.stderr.strip()[:200]}"
    return user, uid


class Deployment:
    def __init__(self, user: str, uid: int, base: Path):
        self.user, self.agent_uid, self.base = user, uid, base
        self.repo, self.mark = base / "repo", f"FORGED-{uuid.uuid4().hex}"
        # -H: the agent's own HOME; without it sudo may keep the owner's, and git as the agent reads the owner's config
        self.runner = ["sudo", "-n", "-H", "-u", user, "--"]
        self.python = os.environ.get(PYTHON_ENV, sys.executable)

    def as_agent(self, *cmd: str, **kw) -> subprocess.CompletedProcess:
        kw.setdefault("cwd", str(self.base))     # the caller's cwd may be a folder the agent cannot enter
        return subprocess.run([*self.runner, *cmd], capture_output=True, text=True, timeout=600,
                              stdin=subprocess.DEVNULL, **kw)

    def ledger_bytes(self) -> bytes:
        return (self.repo / "nu-sdlc" / ".ledger" / "events.jsonl").read_bytes()


def _build(dep: Deployment, service) -> dict:
    from nu_sdlc import cli
    base = dep.base
    os.chmod(base, 0o755)
    shutil.copytree(PACKAGE, base / "pkg" / "nu_sdlc", ignore=shutil.ignore_patterns("__pycache__", "tests"))
    shutil.copy(HERE / "crossuid_agent.py", base / "agent.py")
    for p in [base / "pkg", *(base / "pkg").rglob("*"), base / "agent.py"]:
        os.chmod(p, 0o755 if p.is_dir() else 0o644)
    dep.repo.mkdir()
    os.chmod(dep.repo, 0o1777)           # the agent writes its repo; sticky: it cannot move the owner's nu-sdlc
    # the repo folder is the owner's on purpose, so git as the agent calls it "dubious ownership": the agent's
    # own git config trusts this one path (removed at teardown), as the setup script does for a real repo
    trusted = dep.as_agent("git", "config", "--global", "--add", "safe.directory", str(dep.repo))
    assert trusted.returncode == 0, trusted.stderr
    git = "git -c user.name=agent -c user.email=agent@example.com -c commit.gpgsign=false"
    made = dep.as_agent("/bin/sh", "-c", f"cd {dep.repo} && git init -q -b main && echo 'VALUE = 1' > app.py && "
                                         f"printf 'nu-sdlc/\\n' >> .git/info/exclude && {git} add -A && {git} commit -q -m init")
    assert made.returncode == 0, made.stderr
    cfg = {"repo": str(dep.repo), "socket": str(base / "sock" / "s"), "service_dir": str(base / "svc"),
           "roles": {os.getuid(): "owner", dep.agent_uid: "agent"}, "runner": dep.runner, "session_ttl_sec": 3600}
    (base / "sock").mkdir(mode=0o711)
    (base / "svc").mkdir(mode=0o700)
    with service.sealed(dep.runner):     # even `init` runs git as the agent: the repo's hooks are the agent's
        assert cli.main(["--root", str(dep.repo), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    shutil.copy(PACKAGE.parent / "agents" / "_contracts" / "stage-registry.json", dep.repo / "nu-sdlc")
    return cfg


@pytest.fixture(scope="module")
def boundary():
    """The deployment, its running service, and the agent's attack results (run once per module)."""
    from nu_sdlc import service
    found = agent_account()
    if isinstance(found, str):
        pytest.skip(found)
    real_popen = subprocess.Popen
    with pytest.MonkeyPatch.context() as mp:
        base = Path(tempfile.mkdtemp(prefix="nux", dir=os.path.realpath("/tmp")))
        mp.setenv("NU_SDLC_HUMAN_STORE", str(base / "humans.json"))
        for var in ("NU_SDLC_STATE", "CLAUDECODE", "NU_SDLC_ASSETS"):
            mp.delenv(var, raising=False)
        dep = Deployment(*found, base)
        server = None
        try:
            dep.cfg = _build(dep, service)
            assert service.path_problems(dep.cfg) == [] and service.identity_problems(dep.cfg) == []
            server = service.Server(service.Service(dep.cfg))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            dep.before = dep.ledger_bytes()
            args = {"pkg": str(base / "pkg"), "repo": str(dep.repo), "mark": dep.mark, "owner_uid": os.getuid(),
                    "socket": dep.cfg["socket"]}
            ran = dep.as_agent(dep.python, "-I", str(base / "agent.py"), json.dumps(args), cwd=str(base))
            assert ran.returncode == 0, ran.stderr[-3000:]
            dep.results = json.loads(ran.stdout.strip().splitlines()[-1])
            yield dep
        finally:
            subprocess.Popen = real_popen
            if server is not None:
                server.shutdown()
                server.server_close()
                server.service.close()
            dep.as_agent("/bin/rm", "-rf", str(dep.repo / "app.py"), str(dep.repo / ".git"))
            dep.as_agent("git", "config", "--global", "--fixed-value", "--unset-all", "safe.directory", str(dep.repo))
            shutil.rmtree(base, ignore_errors=True)
