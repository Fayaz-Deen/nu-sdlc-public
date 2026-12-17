"""Tests run the same whether pytest is launched from a human terminal or from inside Claude Code
(which exports CLAUDECODE=1). No test reaches the real terminal or the user's human store: by
default there is no terminal, so every human-only action is refused. A test that acts as the
human requests `as_human`: a test human enrolled in a temporary store with a low iteration count,
and a fake terminal that answers the passphrase prompt (test_human_auth.py also runs the real
terminal code under a pseudo-terminal)."""
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# a throwaway string for test stores only
TEST_PASSPHRASE = "test passphrase, not a secret"


def _no_terminal():
    raise OSError("no terminal in a test")


def pytest_configure(config):
    config.addinivalue_line("markers", "fail_first: run the floor's check-must-fail-first guard for real")
    config.addinivalue_line("markers", "enrollment_gate: `next` refuses work until a human is enrolled, for real")
    config.addinivalue_line("markers", "reviewer_runs: `new review` needs a recorded run of the reviewer, for real")
    config.addinivalue_line("markers", "security_checks: the floor requires the tier's security commands, for real")
    config.addinivalue_line("markers", "signed_policy: the gate holds config.json to the policy last recorded, for real")


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch, tmp_path_factory, request):
    from nu_sdlc import cli, floor, human, keychain, profile, reviews
    # never the real keychain: no compiler, no helper of the user's (test_human_keychain.py brings a fake)
    monkeypatch.setattr(keychain, "SWIFTC", "/nonexistent/swiftc")
    kcbin = tmp_path_factory.mktemp("kcbin")
    monkeypatch.setattr(keychain, "helper_dir", lambda: kcbin)
    if request.node.get_closest_marker("signed_policy") is None:
        # many tests set a config key by writing the file; the check has its own tests
        monkeypatch.setattr(profile, "policy_problems", lambda root: [])
    if request.node.get_closest_marker("enrollment_gate") is None:
        # most tests hand out work in a repository nobody enrolled in; the gate has its own tests
        monkeypatch.setattr(cli, "no_human_yet", lambda root: None)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("NU_SDLC_ASSETS", raising=False)       # the host's global install points elsewhere
    if request.node.get_closest_marker("fail_first") is None:
        # most stories here verify with `shell true`, which passes on any commit; the guard has its own tests
        monkeypatch.setattr(floor, "passing_without_change", lambda *a, **k: [])
    if request.node.get_closest_marker("reviewer_runs") is None:
        # most tests record a review with no Agent tool run behind it; the check has its own tests
        monkeypatch.setattr(reviews, "_run_problem", lambda *a, **k: None)
    if request.node.get_closest_marker("security_checks") is None:
        # most test repos have no sast or deps command; the requirement has its own tests
        monkeypatch.setattr(floor, "missing_security_checks", lambda *a, **k: [])
    monkeypatch.delenv("NU_SDLC_STATE", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)   # the guard's commit check reads it
    monkeypatch.delenv("NU_SDLC_EVAL_PASSPHRASE", raising=False)
    monkeypatch.setenv(human.STORE_ENV, str(tmp_path_factory.mktemp("store") / "humans.json"))
    monkeypatch.setattr(human, "_open_tty", _no_terminal)
    monkeypatch.setattr(human, "_interactive", lambda: False)
    # This checkout's own nu-sdlc/ state is a real ledger (and, in an operating clone, real evidence).
    # A test writes to temporary repositories only; an event aimed at this checkout fails the test.
    from nu_sdlc import artifacts, memory
    real_log = memory.log_event

    def _guarded_log(root, *args, **kwargs):
        try:
            target = artifacts.state_root(Path(root)).resolve()
        except (OSError, SystemExit):
            target = None
        if target == _OWN_STATE:
            pytest.fail(f"a test wrote an event to this checkout's own ledger ({_OWN_STATE}); "
                        "give it a temporary repository")
        return real_log(root, *args, **kwargs)

    monkeypatch.setattr(memory, "log_event", _guarded_log)


_OWN_STATE = (Path(__file__).resolve().parents[2] / "nu-sdlc").resolve()
_OWN_LEDGER = _OWN_STATE / ".ledger" / "events.jsonl"
_LEDGER_AT_START: list[int] = []


def pytest_sessionstart(session):
    _LEDGER_AT_START.append(_OWN_LEDGER.stat().st_size if _OWN_LEDGER.is_file() else -1)


def pytest_sessionfinish(session, exitstatus):
    """The in-process guard above cannot see a subprocess (a hook started with `sh -c`) that records in its
    working folder's project. Whatever wrote it, this checkout's ledger must be the same size at the end."""
    now = _OWN_LEDGER.stat().st_size if _OWN_LEDGER.is_file() else -1
    if _LEDGER_AT_START and now != _LEDGER_AT_START[0]:
        session.config.get_terminal_writer().line(
            f"FAILED: this checkout's own ledger changed during the run ({_LEDGER_AT_START[0]} -> {now} bytes); "
            "a test (or a subprocess it started) wrote to it. Give it a temporary repository.", red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED

class _Screen(io.BytesIO):
    def close(self):        # keep what was shown for the test to read
        pass


class FakeHuman:
    """The human at a fake terminal. `passphrases` answers each prompt by the name in it; `shown`
    is what each prompt put on the terminal."""

    def __init__(self, monkeypatch):
        from nu_sdlc import human
        self.module = human
        self.name = "nu"
        self.passphrases = {"nu": TEST_PASSPHRASE}
        self.prompts: list[str] = []
        self.screens: list[_Screen] = []
        monkeypatch.setattr(human, "ITERATIONS", 1000)
        monkeypatch.setattr(human, "_open_tty", self._open)
        monkeypatch.setattr(human, "_read_secret", self._read)

    def _open(self):
        s = _Screen()
        self.screens.append(s)
        return s

    def _read(self, tty, prompt, *, echo=False):
        self.prompts.append(prompt)
        if echo:
            return self.name
        m = re.search(r"for ([^\s:,]+)", prompt)
        return self.passphrases.get(m.group(1) if m else self.name, TEST_PASSPHRASE)

    @property
    def shown(self) -> str:
        return "".join(s.getvalue().decode() for s in self.screens)

    def enroll(self, root, name="nu", by=None):
        self.passphrases.setdefault(name, TEST_PASSPHRASE + " " + name)
        return self.module.enroll(root, name, by=by)


@pytest.fixture
def as_human(monkeypatch):
    return FakeHuman(monkeypatch)


@pytest.fixture
def approver(tmp_path_factory, as_human):
    """An initialised state root with the test human `nu` enrolled: where `nu-sdlc readiness approve`
    records readiness approvals (approvals.py), outside every other test folder."""
    from nu_sdlc import cli
    root = tmp_path_factory.mktemp("approver")
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    as_human.enroll(root)
    return root


def enroll_if_requested(request, root):
    """A repo fixture's last step: when the test requests `as_human`, enroll the test human `nu`."""
    if "as_human" in request.fixturenames:
        request.getfixturevalue("as_human").enroll(root)
    return root


def older_repository(root):
    """The config of a repository made before `transition_records`: a status is not held to a record and
    a Done story keeps the rules it was Done under. For a test that sets a status the way such a
    repository's files hold it."""
    p = Path(root) / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg.pop("transition_records", None)
    p.write_text(json.dumps(cfg))
    return root


def run_git(path, *args):
    """git with a fixed author and no signing, so a test needs no machine configuration."""
    r = subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def git():
    return run_git


@pytest.fixture
def repo(tmp_path, git, request):
    """A product repo: a git repository on `main` with one commit, one test file and an
    initialised state root. With `as_human` in the test, the test human `nu` is enrolled."""
    from nu_sdlc import cli
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text("VALUE = 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_value():\n    assert True\n")
    (tmp_path / ".gitignore").write_text("__pycache__/\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    # the installed hooks are the human's to commit on the base branch; a story's `git add -A` must not
    # carry them, or the release check refuses the story for changing the agent configuration (audit R-2)
    with (tmp_path / ".git" / "info" / "exclude").open("a") as fh:
        fh.write(".claude/\n")
    return enroll_if_requested(request, tmp_path)


# ---------- reviews as the CLI records them (reviews.py) ----------

def reviewer_run(root, aid, agent="nu-code-reviewer", run="toolu_test"):
    """What the Agent tool hook logs when `agent` is started with `aid` in its prompt (_hooks/agent_run.py)."""
    from nu_sdlc import memory
    from nu_sdlc._hooks.agent_run import STAGE
    memory.log_event(root, STAGE, "nu-sdlc", aid, "info", note=f"agent-run {agent} run={run}")


def code_review(root, sid, *, agent="nu-backend-engineer", reviewer="nu-code-reviewer", body=None,
                verdict=None):
    """The Stage 11 code review a test needs for Done: Stage 10 work on record (the author's seat),
    a request, and findings that name a path the story changed."""
    from nu_sdlc import artifacts, gitio, memory, release, reviews
    if agent and not reviews.stage10_agents(root, sid):
        memory.log_event(root, "10-implementation", agent, sid, "ok")
    if body is None:
        found = gitio.measured_paths(root, artifacts.find(root, sid)) if gitio.head(root) else None
        usable, _ = release.release_paths(root)
        named = sorted(p for p in found or () if not release.is_release_path(p, usable)) or sorted(found or ())
        body = f"No findings.\n\nChecked: {', '.join(named) if named else 'the story'}\n"
    reviews.request(root, sid, "code", "nu-qa-reviewer")
    reviewer_run(root, sid, reviewer)
    return reviews.record(root, "Code review", kind="code", story=sid, reviewer=reviewer, body=body,
                          verdict=verdict)


def security_review(root, aid, *, text="No findings.\n\nChecked: the story\n"):
    """AGENTS.md rule 3 as a review file: a request, then the findings file the security architect wrote."""
    from nu_sdlc import artifacts, reviews
    findings = artifacts.state_root(root) / f"threat-model-{aid}.md"   # inside the repo, never a dirty path
    findings.write_text(text)
    reviews.request(root, aid, "security", "nu-architect")
    reviewer_run(root, aid, "nu-security-architect")
    epic = artifacts.find(root, aid).kind == "epic"
    return reviews.record(root, "Threat model", kind="security", story=None if epic else aid,
                          epic=aid if epic else None, reviewer="nu-security-architect", findings_file=str(findings))
