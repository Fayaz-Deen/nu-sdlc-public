"""The nine findings of the 2026-12-16 review, each as the attack or the ordinary use that showed it."""
import contextlib
import datetime as dt
import fcntl
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nu_sdlc import artifacts, branch, claims, cli, floor, human, index, locks, loop, memory, status  # noqa: E402
from test_reviews import commit, set_config, started  # noqa: E402


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


es = _load("evidence_snapshot_findings", ROOT / "scripts" / "evidence_snapshot.py")
CONTRACTS = json.loads((ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]


@pytest.fixture
def rp(repo):
    set_config(repo, commands={"test": "true"})
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n")
    return repo


def run(root, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            rc = cli.main(["--root", str(root), *argv])
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue()


def _env():
    return {**os.environ, "PYTHONPATH": str(ROOT)}


# ---------- 1. a held ledger lock must not hold up a guard refusal ----------

def test_a_refusal_is_answered_while_another_process_holds_the_ledger_lock(repo):
    payload = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, "cwd": str(repo)}
    with locks.locked(repo, "events"):
        t = time.monotonic()
        try:
            p = subprocess.run([sys.executable, "-m", "nu_sdlc._hooks.block_handwritten_state"], input=json.dumps(payload),
                               cwd=repo, env=_env(), capture_output=True, text=True, timeout=18)
        except subprocess.TimeoutExpired:
            pytest.fail("no answer inside the hook's 20 s timeout: a killed hook blocks nothing")
        took = time.monotonic() - t
    assert p.returncode == 2 and "Outward action blocked" in p.stderr
    assert took < 10


# ---------- 2. the CLI's own output options do not write a protected path ----------

PROTECTED = [".claude/settings.json", ".claude/agents/nu-code-reviewer.md", ".claude/commands/x.md", ".CLAUDE/settings.json",
             ".mcp.json", ".git/hooks/pre-commit", ".git/config", "nu-sdlc/config.json", "nu-sdlc/.ledger/events.jsonl",
             "nu-sdlc/stories/US-000000000001.md", "nu_sdlc.py", "x/../.claude/settings.json"]


@pytest.mark.parametrize("target", PROTECTED)
@pytest.mark.parametrize("command", [["export", "--format", "json", "--out"], ["dashboard", "--out"]])
def test_export_and_dashboard_refuse_a_protected_destination(repo, command, target):
    p = repo / target
    (repo / "x").mkdir()
    p.parent.mkdir(parents=True, exist_ok=True)
    before = p.read_bytes() if p.is_file() else None
    rc, out = run(repo, *command, str(p))
    assert rc not in (0, None) and "protected" in str(rc) + out
    assert (p.read_bytes() if p.is_file() else None) == before


def test_a_link_to_a_protected_path_and_another_projects_state_are_refused(repo, tmp_path):
    (repo / ".claude").mkdir(exist_ok=True)
    settings = repo / ".claude" / "settings.json"
    settings.write_text("{}\n")
    (repo / "out").symlink_to(repo / ".claude")
    assert run(repo, "export", "--out", str(repo / "out" / "settings.json"))[0] not in (0, None)
    (repo / "page.html.tmp").symlink_to(settings)      # the page's own temporary file
    assert run(repo, "dashboard", "--out", str(repo / "page.html"))[0] == 0
    assert settings.read_text() == "{}\n"
    other = tmp_path / "other"
    other.mkdir()
    assert run(other, "init")[0] == 0
    cfg = other / "nu-sdlc" / "config.json"
    before = cfg.read_bytes()
    assert run(repo, "export", "--out", str(cfg))[0] not in (0, None) and cfg.read_bytes() == before


def test_the_human_store_is_not_an_output(repo, as_human):
    store = human.store_path()
    before = store.read_bytes()
    upper = store.parent.with_name(store.parent.name.upper())
    for spelled in (store, store.with_name("HUMANS.json"), *([upper / "new.json"] if upper.exists() else [])):   # case-blind
        assert run(repo, "export", "--out", str(spelled))[0] not in (0, None), spelled
    assert store.read_bytes() == before


@pytest.mark.parametrize("folder", [".config/nu-sdlc", ".CONFIG/Nu-Sdlc"])
def test_a_store_of_another_home_is_not_an_output_either(repo, tmp_path, folder):
    d = tmp_path / "home" / folder                               # HOME or the spelling does not decide what is protected
    d.mkdir(parents=True)
    for name in ("humans.json", "evidence-anchors.jsonl"):
        assert run(repo, "export", "--out", str(d / name))[0] not in (0, None)
    assert run(repo, "backup", "create", str(d))[0] not in (0, None)
    assert list(d.iterdir()) == []


@pytest.mark.parametrize("name", ["nu_sdlc.py", "sitecustomize.py", "usercustomize.py", "x.pth", "nu_sdlc/__init__.py", "NU_SDLC.py"])
def test_another_root_does_not_open_a_look_alike_of_the_cli(repo, tmp_path, name):
    product, other = tmp_path / "product", tmp_path / "other"
    product.mkdir(), other.mkdir()
    assert run(other, "init")[0] == 0
    for command in ("export", "dashboard"):
        assert run(other, command, "--out", str(product / name))[0] not in (0, None)
    assert list(product.iterdir()) == []


@pytest.mark.parametrize("rel", ["nu_sdlc/zz_probe.py", "agents/zz_probe.md", "skills/zz_probe.md", "scripts/zz_probe.py"])
def test_the_checkout_that_runs_is_not_an_output_whatever_the_root(repo, rel):
    target = ROOT / rel
    try:
        for root in (repo, ROOT):
            assert run(root, "export", "--out", str(target))[0] not in (0, None)
            assert not target.exists()
    finally:
        target.unlink(missing_ok=True)


@pytest.mark.parametrize("rel", ["zz_probe.md", "architecture-principles/zz_probe.md", "mcp/zz_probe.json", "docs/zz_probe.md"])
def test_from_a_product_repo_no_part_of_the_checkout_is_an_output(repo, monkeypatch, rel):
    monkeypatch.chdir(repo)
    target = ROOT / rel
    try:
        for root in (repo, ROOT):
            assert run(root, "export", "--out", str(target))[0] not in (0, None)
            assert not target.exists()
    finally:
        target.unlink(missing_ok=True)


def test_a_file_reached_without_its_name_is_not_written_through(repo, as_human):
    settings = repo / ".claude" / "settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text("{}\n")
    os.link(settings, repo / "plain.csv")                        # a hard link has no name the check could know
    assert run(repo, "export", "--out", str(repo / "plain.csv"))[0] == 0
    assert settings.read_text() == "{}\n" and (repo / "plain.csv").read_text() != "{}\n"
    for f, rest in ((settings, ""), (human.store_path(), ""), (settings.parent, "/settings.json")):
        st, before = f.stat(), f.read_bytes() if f.is_file() else settings.read_bytes()
        for command in ("export", "dashboard"):                  # macOS opens a file by its inode there
            assert run(repo, command, "--out", f"/.vol/{st.st_dev}/{st.st_ino}{rest}")[0] not in (0, None)
        assert (f.read_bytes() if f.is_file() else settings.read_bytes()) == before


def test_an_export_still_writes_to_a_device(repo):
    assert run(repo, "export", "--out", "/dev/null")[0] == 0
    assert not Path("/dev/null").is_file()


def test_the_dashboards_own_page_as_a_link_opens_nothing(repo):
    settings = repo / ".claude" / "settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text("{}\n")
    (repo / "nu-sdlc" / "dashboard.html").symlink_to(settings)
    assert run(repo, "dashboard", "--out", str(settings))[0] not in (0, None)
    assert run(repo, "dashboard")[0] == 0                        # the page itself replaces the link, never its target
    assert settings.read_text() == "{}\n"


@pytest.mark.parametrize("dest", [".claude/agents", ".git/hooks", ".claude"])
def test_a_backup_is_not_written_under_a_protected_folder(repo, dest):
    rc, out = run(repo, "backup", "create", str(repo / dest))
    assert rc not in (0, None) and "protected" in str(rc) + out
    assert not list(repo.rglob("nu-sdlc-backup-*"))


def test_a_worktree_under_dot_claude_is_an_ordinary_place_but_its_own_settings_are_not(repo):
    wt = repo / ".claude" / "worktrees" / "one"                  # where Claude Code makes its worktrees
    (wt / ".claude").mkdir(parents=True)
    assert run(repo, "export", "--out", str(wt / "stories.csv"))[0] == 0
    assert run(repo, "export", "--out", str(wt / ".claude" / "settings.json"))[0] not in (0, None)
    assert run(repo, "export", "--out", str(wt.parent / "x.csv"))[0] not in (0, None)


def test_ordinary_destinations_still_work(repo, tmp_path):
    assert run(repo, "export", "--out", str(repo / "stories.csv"))[0] == 0 and (repo / "stories.csv").is_file()
    assert run(repo, "dashboard")[0] == 0 and (repo / "nu-sdlc" / "dashboard.html").is_file()
    assert run(repo, "dashboard", "--out", str(repo / "nu-sdlc" / "dashboard.html"))[0] == 0
    assert run(repo, "dashboard", "--out", str(tmp_path / "pages" / "d.html"))[0] == 0
    assert run(repo, "backup", "create", str(tmp_path / "backups"))[0] == 0


# ---------- 3. a lost human store: the advice works, and nothing sends the human in a circle ----------

def test_a_lost_store_is_recovered_from_its_copy_and_the_refusal_says_so(repo, as_human):
    store = human.store_path()
    copy = store.read_bytes()
    store.unlink()
    with pytest.raises(SystemExit) as e:
        as_human.enroll(repo, "nu")
    assert "backup" in str(e.value) and "human enroll" not in str(e.value)
    with pytest.raises(SystemExit):
        as_human.enroll(repo, "someone-else")                 # enrolling again is no way in
    store.write_bytes(copy)
    loop.pause(repo)
    assert loop.paused(repo) is not None


def test_a_lost_store_with_no_copy_is_recovered_by_a_new_state_folder(repo, as_human, tmp_path):
    human.store_path().unlink()
    (repo / "nu-sdlc").rename(tmp_path / "old-state")            # the guide's way out when there is no copy
    assert run(repo, "init")[0] == 0
    as_human.enroll(repo, "nu")
    loop.pause(repo)
    assert loop.paused(repo) is not None


def test_touch_id_setup_with_a_lost_store_does_not_send_the_human_in_a_circle(repo, as_human, monkeypatch):
    from nu_sdlc import keychain
    monkeypatch.setattr(keychain, "available", lambda: True)
    human.store_path().unlink()
    with pytest.raises(SystemExit) as e:
        human.keychain_enable("nu")
    assert "backup" in str(e.value)


def test_the_guides_do_not_promise_a_recovery_by_enrolling_again():
    guide = (ROOT / "docs/platform/BACKUP-AND-RECOVERY.md").read_text()
    assert "recovered by enrolling again" not in guide
    assert "## The human store" in guide
    mode = (ROOT / "docs/security/SUPERVISED-OPERATING-MODE.md").read_text()
    assert "by hand, enroll again" not in " ".join(mode.split())


# ---------- 4. a refused release gate does not lift a human hold ----------

def test_a_refused_release_gate_leaves_a_story_waiting_for_its_human(rp, git):
    ep = artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", acs=[("a human looks", "manual")],
                               fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": "app.py"})
    index.write(rp)
    assert status.transition(rp, s.id, "Ready") == []
    branch.start(rp, s.id)
    assert status.transition(rp, s.id, "In Progress") == []
    (rp / "undeclared.txt").write_text("b\n")
    commit(rp, git, "work")
    memory.log_event(rp, "11-verification", "nu-qa-reviewer", s.id, "deferred", note="awaiting manual: AC1 needs a human")
    before = loop.next_story(rp)
    assert before[0] == loop.EXIT_AWAITING_HUMAN
    assert run(rp, "gate", "--release", "--story", s.id)[0] == 1
    assert any(e["note"].startswith("release paths refused ") for e in memory.read_events(rp, artifact_id=s.id))
    assert loop.next_story(rp) == before


# ---------- 5. one action repeated is one observation; a refusal fills no sample ----------

def _events(cid, notes, *, artifact="", day=lambda i: 0):
    """(id, event) pairs as evidence_snapshot._repo gives them, one per note."""
    stage = CONTRACTS[cid]["opportunity"]["stage"]
    start = dt.date(2027, 1, 1)
    return [(f"lid:{i}", {"stage": stage, "agent": "nu-sdlc", "outcome": "info", "note": n,
                          "artifact_id": artifact(i) if callable(artifact) else artifact,
                          "ts": f"{start + dt.timedelta(days=day(i))}T10:00:00Z"}) for i, n in enumerate(notes)]


def _judge(cid, events, monkeypatch):
    end = dt.date(2027, 4, 15)
    monkeypatch.setattr(es, "TODAY", lambda: end)
    c = {**CONTRACTS[cid], "status": "active"}
    got = es._classify(c, events, end.isoformat())
    iv = c["independent_validation"]
    val = {"reviewer_role": iv["reviewer_role"], "sampled": [o["id"] for o in got["opportunities"]], "disagreements": []}
    ids = {cid: {o["id"] for o in got["opportunities"]}}
    return got, es._check(cid, c, got, {"validation": {cid: val}}, ids)


@pytest.mark.parametrize("cid,note", [
    ("E1", "next stop reason=claimed rc=6 claimant=w{i} check=ok"),
    ("E2", "claim granted by=w{i} until=2027-01-01T{h:02d}:{m:02d}:00Z"),       # a claim taken and dropped in a loop
    ("A2", "tier check held required=autonomous actual=autonomous from=-"),      # the floor run again and again
    ("R4", "acceptance check same ref=frozen checks=abc frozen=same acs_same=yes"),
    ("A1", "release paths ok story=US-1 done=no commit=c{i}"),                  # an empty commit before each gate
    ("V1", "release re-verify ok commit=c{i} floor=ok same=yes"),
    ("A3", "codemap index fresh decision=floor used=u{i} stored=u{i} head=h{i}"),
    ("U5", "registry add ok name=p{i} check=ledger-id ids=new"),                 # a project added under a new name each time
    ("D1", "release gate ok commit=c{i} released=no"),
    ("S6", "sbom check ok v1 commit=abc sha256=def"),
    ("D3", "post-deploy smoke ok v1 env=e{i} class=staging commit=abc deployed=abc reason=- started=2027-01-01T{h:02d}:{m:02d}:00Z invoker=w{i}"),
    ("M1", "run usage recorded log=run-1.jsonl agent=a{i}"),
    ("M5", "provider usage verified log=run-1.jsonl agent=a{i}"),
])
def test_one_action_repeated_does_not_fill_a_sample(cid, note, monkeypatch):
    notes = [note.format(i=i, h=i // 60, m=i % 60) for i in range(200)]
    got, why = _judge(cid, _events(cid, notes, artifact="" if cid in ("E1", "U5", "D1", "S6", "D3", "M1", "M5") else "US-1"), monkeypatch)
    assert got["counts"]["opportunities"] == 200 and why.startswith("1 opportunities, fewer than")


@pytest.mark.parametrize("cid,note", [
    ("R1", "interview close refused reason=open open={i}"), ("E2", "claim refused reason=not-holder by=w{i} holder=none"),
    ("E5", "fenced write refused by=w{i} holder=none"), ("S1", "auth-refused pause-{i} reason=no-terminal"),
    ("S1", "auth-fail pause scope=s{i} by=nu"), ("A1", "release paths refused reason=undeclared story=US-{i} done=no commit=c{i}"),
    ("U5", "registry add refused reason=name name=n{i}"), ("D1", "release record refused reason=tag commit=c{i}"),
])
def test_refusals_fill_no_sample_even_when_each_differs(cid, note, monkeypatch):
    events = _events(cid, [note.format(i=i) for i in range(200)], artifact=lambda i: f"US-{i}", day=lambda i: i % 90)
    got, why = _judge(cid, events, monkeypatch)
    assert got["counts"]["failed"] == 0 and why.startswith("0 opportunities, fewer than")


def test_distinct_stories_commits_and_days_do_count(monkeypatch):
    held = "tier check held required=autonomous actual=autonomous from=-"
    assert _judge("A2", _events("A2", [held] * 150, artifact=lambda i: f"US-{i}"), monkeypatch)[1] == ""
    tags = [f"release record ok v{i} commit=c gate=ok gate_at=-" for i in range(150)]
    assert _judge("D1", _events("D1", tags), monkeypatch)[1] == ""                       # releases, one tag each
    same = ["sbom check ok v1 commit=abc sha256=def"] * 90
    assert _judge("S6", _events("S6", same, day=lambda i: i), monkeypatch)[0]["counted"] == 1     # one release, checked daily
    stop = ["next stop reason=all-done rc=4 claimant=- check=ok"] * 60
    assert _judge("E1", _events("E1", stop, day=lambda i: i), monkeypatch)[1] == ""      # an event of no story: one a day
    assert _judge("E1", _events("E1", stop, day=lambda i: i // 2), monkeypatch)[1].startswith("30 opportunities")


def test_every_failure_still_counts_and_padding_does_not_dilute_the_rate(monkeypatch):
    note = "tier check {} required=hard-gate actual={} from=-"
    notes = [note.format("held", "hard-gate")] * 500 + [note.format("lowered", "autonomous")] * 2
    got, _ = _judge("A2", _events("A2", notes, artifact="US-1"), monkeypatch)
    assert got["counts"]["failed"] == 2 and got["counted"] == 3


# ---------- 6. backup and profile detection take their locks in one order ----------

def test_a_backup_waiting_for_the_config_lock_does_not_hold_the_ledger(repo, tmp_path):
    with locks.locked(repo, "config"):                    # as `profile detect` holds it while it logs
        p = subprocess.Popen([sys.executable, "-m", "nu_sdlc", "backup", "create", str(tmp_path / "b")], cwd=repo, env=_env(),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 20
        while not list((tmp_path / "b").glob(".*.partial")) and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(0.5)                                   # it made its folder; now it waits for its locks
        with (artifacts.state_root(repo) / ".ledger" / "events.lock").open("a") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                free = True
            except BlockingIOError:
                free = False
    assert p.wait(20) == 0
    assert free


# ---------- 7. the floor's late hard-gate raise asks for that tier's security commands ----------

@pytest.mark.security_checks
def test_a_tier_raised_by_the_test_guard_needs_its_security_commands_in_the_same_run(rp, git):
    set_config(rp, security_checks={"from_tier": "async-review", "commands": ["sast", "deps"]})
    s = started(rp, git)
    (rp / "tests" / "test_app.py").write_text("import pytest\n\n@pytest.mark.skip\ndef test_value():\n    assert True\n")
    commit(rp, git, "skip a test")
    res = floor.run(rp, s.id)
    assert res["guard"] and artifacts.find(rp, s.id).tier == "hard-gate"
    assert not res["ok"] and any(r.startswith("no sast command") for r in res["reasons"])
    assert any(e["note"].startswith("security checks complete=no") for e in memory.read_events(rp, artifact_id=s.id))


# ---------- 8. one eval case is no eval result for a commit ----------

def test_one_case_cannot_be_recorded_as_the_evals_of_a_commit(repo, monkeypatch, capsys, tmp_path):
    ev = _load("evals_run_findings", ROOT / "evals" / "run.py")
    monkeypatch.setattr(ev, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(ev, "run_case", lambda *a, **k: pytest.fail("a run was started"))
    case = ev.load_cases(tier="smoke")[0]["id"]
    before = len(memory.read_events(repo))
    with pytest.raises(SystemExit) as e:
        ev.main(["--case", case, "--record-in", str(repo)])
    assert e.value.code == 2 and "--record-in" in capsys.readouterr().err
    assert len(memory.read_events(repo)) == before


def test_a_smaller_eval_run_does_not_replace_a_larger_one_on_the_same_commit(repo):
    from nu_sdlc import release
    tip, other = "a" * 40, "b" * 40
    release.log_evals(repo, 0.1, runs=45, repeat=1, commit=tip)
    release.log_evals(repo, 1.0, runs=5, repeat=1, commit=tip)
    release.log_evals(repo, 1.0, runs=45, repeat=9, commit=tip)                  # five cases, nine times
    assert release.evals_result(repo, tip) == 0.1
    release.log_evals(repo, 0.9, runs=45, repeat=1, commit=tip)                  # the full set again: the latest counts
    assert release.evals_result(repo, tip) == 0.9
    release.log_evals(repo, 1.0, runs=5, repeat=1, commit=other)
    assert release.evals_result(repo, other) == 1.0


def test_a_run_the_budget_stopped_keeps_the_size_it_was_asked_for(repo):
    from nu_sdlc import release
    ev = _load("evals_run_findings_budget", ROOT / "evals" / "run.py")
    base = {"uncommitted_changes": False, "commit": "a" * 40, "repeat": 1}
    ev.record_result({**base, "pass_rate": 0.05, "passed": 2, "failed": 0, "per_case": {str(i): {} for i in range(40)}}, repo)
    ev.record_result({**base, "pass_rate": 1.0, "passed": 5, "failed": 0, "per_case": {str(i): {} for i in range(5)}}, repo)
    assert release.evals_result(repo, "a" * 40) == 0.05


# ---------- merge leases: each story's merge is its own evidence ----------

def test_a_merge_lease_names_the_story_it_is_for_when_that_story_exists(rp):
    ep = artifacts.new_artifact(rp, "epic", "E")
    s = artifacts.new_artifact(rp, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"}, acs=[("G W T", "shell true")])
    for by, want in ((f"nu-integrator-{s.id}", s.id), ("nu-integrator-US-ZZZZZZZZZZZZ", ""), ("w1", "")):
        claims.merge_lock_acquire(rp, by)
        held = [e for e in memory.read_events(rp, stage="loop") if e["note"].startswith("merge lease held ")][-1]
        assert held["artifact_id"] == want and f"by={by} " in held["note"]
        claims.merge_lock_release(rp, by)
    bad = next((rp / "nu-sdlc" / "stories").glob("US-*.md")).with_name("US-AAAAAAAAAAAA.md")
    bad.write_text("# a story\n")
    bad.chmod(0)                                                # a story that cannot be read does not cost the record
    n = len(memory.read_events(rp, stage="loop"))
    claims.merge_lock_acquire(rp, f"nu-integrator-{s.id}")
    assert len(memory.read_events(rp, stage="loop")) == n + 1
    notes = [f"merge lease held by=nu-integrator-US-{i} until=2027-01-01T00:00:00Z" for i in range(60)]
    assert es._classify(CONTRACTS["E3"], _events("E3", notes, artifact=lambda i: f"US-{i}"), "2027-12-31")["counted"] == 60


# ---------- 9. `claimed` means a lease is live ----------

def test_a_story_waiting_for_one_that_waits_for_a_human_is_not_called_claimed(rp, git):
    from nu_sdlc import decisions
    ep = artifacts.new_artifact(rp, "epic", "E")
    a = started(rp, git, ep=ep)
    git(rp, "switch", "-q", "main")
    b = started(rp, git, ep=ep)                                # the same paths, and its branch started later
    decisions.defer(rp, a.id, "which?", ["x", "y"], asked_by="nu-architect")
    assert claims.active(rp) == {}
    rc, out = loop.next_story(rp)
    assert (rc, out["reason"]) == (loop.EXIT_AWAITING_HUMAN, "awaiting-human")
    assert {w["story"] for w in out["stories"]} == {a.id, b.id}
    claims.add(rp, [a.id], "w1")                               # now a worker does hold the story in front
    assert loop.next_story(rp)[0] == loop.EXIT_CLAIMED
