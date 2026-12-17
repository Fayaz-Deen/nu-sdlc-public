"""Human attention (attention.py): requests for a human are derived from state, notified, waited on,
and answered only by a verified human authorization written after the wait began. Nothing here can
approve, and every stop short of a verified answer leaves the request pending."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, attention, cli, decisions, human, index, loop, memory  # noqa: E402


@pytest.fixture(autouse=True)
def _own_state(monkeypatch, tmp_path_factory):
    """The notification history goes to a temporary folder, never the user's ~/.local/state."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("state")))
    monkeypatch.setenv(attention.CHANNEL_ENV, "off")      # no real popup from a test, whatever the default


def story(root, tier="autonomous"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": tier},
                               acs=[("G W T", "shell true")])
    memory.log_event(root, "09-planning", "nu-security-architect", s.id, "ok")
    index.write(root)
    return s


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def run_wait(root, *, act=None, act_at=0.0, timeout=100.0, remind=10.0, notifier=None, dialogs=None,
             ids=None):
    """wait() on a fake clock; `act` runs once when the clock passes `act_at` (the human, say)."""
    clock, lines, sent = Clock(), [], []
    state = {"acted": False}

    def sleep(s):
        clock.sleep(s)
        if act and not state["acted"] and clock.t >= act_at:
            state["acted"] = True
            act()

    def fake_notify(item, project, via=None, reminder=0):
        sent.append((item["id"], reminder))
        return {"channel": "test", "ok": True, "error": ""}

    code = attention.wait(root, ids, timeout=timeout, remind=remind, max_remind=40, poll=1, out=lines.append,
                          sleep=sleep, clock=clock, notifier=notifier or fake_notify,
                          dialogs=dialogs or (lambda *a, **k: None))
    return code, [json.loads(x) for x in lines], sent


def test_a_deferred_decision_is_listed_with_project_task_reason_command_and_consequence(repo):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Which retention period?", ["30d", "90d"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    assert item["subject"] == s.id and item["scope"] == d["id"] and item["auth"] == "decision-resolve"
    assert f"nu-sdlc decision resolve {d['id']}" in item["command"]
    assert item["why"] and item["risk"] and "Touch ID" in item["how"]
    msg = attention.message(item, attention.project_name(repo))
    for part in ("Project:", s.id, "Why you:", "Action:", "Consequence:", "approves nothing"):
        assert part in msg
    assert attention.pending(repo)[0]["id"] == item["id"]          # the id is stable while it waits


def verified_hard_gate(root, capsys):
    """A hard-gate story taken to Verified through the CLI, as tests/test_core.py does."""
    r = str(root)
    assert cli.main(["--root", r, "new", "epic", "E"]) == 0
    ep = json.loads(capsys.readouterr().out)["id"]
    assert cli.main(["--root", r, "new", "story", "S", "--epic", ep, "--tier", "hard-gate",
                     "--ac", "works", "--verify", "shell true"]) == 0
    us = json.loads(capsys.readouterr().out)["id"]
    assert cli.main(["--root", r, "verify", "run", us]) == 0
    (root / "nu-sdlc" / "threat.md").write_text("No findings.\n\nChecked: the story\n")
    assert cli.main(["--root", r, "review", "request", us, "--kind", "security", "--by", "nu-architect"]) == 0
    assert cli.main(["--root", r, "new", "review", "Threat model", "--kind", "security", "--story", us, "--reviewer",
                     "nu-security-architect", "--findings-file", str(root / "nu-sdlc" / "threat.md")]) == 0
    for t in ("Ready", "In Progress", "Verified"):
        assert cli.main(["--root", r, "transition", us, t]) == 0
    capsys.readouterr()
    return us


def test_a_verified_hard_gate_story_waits_for_a_real_signoff_and_resumes_after_it(tmp_path, capsys, as_human):
    root = tmp_path / "p"
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    as_human.enroll(root)
    capsys.readouterr()
    us = verified_hard_gate(root, capsys)
    [item] = [p for p in attention.pending(root) if p["kind"] == "signoff"]
    assert (item["subject"], item["auth"], item["scope"]) == (us, "signoff", us)
    assert "hard-gate" in item["why"] and f"nu-sdlc signoff {us}" in item["command"]
    code, lines, _ = run_wait(root, ids=[item["id"]], act=lambda: cli.main(["--root", str(root), "signoff", us]),
                              act_at=5)
    assert code == attention.EXIT_OK, lines
    assert lines[-1]["requests"][0]["how"].startswith(f"signoff {us} authorized by nu")


def test_wait_resumes_only_after_the_human_answers_and_the_authorization_checks_out(repo, as_human):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    code, lines, sent = run_wait(repo, act=lambda: decisions.resolve(repo, d["id"], "90d", by="nu"), act_at=25)
    assert code == attention.EXIT_OK
    assert lines[-1]["result"] == "verified"
    [v] = lines[-1]["requests"]
    assert v["verified"] and v["by"] == "nu" and v["checkpoint"] is True and v["mac_checked"] is False
    assert len(sent) >= 2                    # notified at once, reminded before the answer came


def test_a_forged_answer_without_a_human_authorization_does_not_resume_the_workflow(repo, as_human):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])

    def forge():                             # an agent edits the decision file to "resolved"
        p = artifacts.state_root(repo) / "decisions.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines()]
        for r in rows:
            if r["id"] == d["id"]:
                r.update(status="resolved", answer="90d", answered_by="nu", answered="2026-01-01")
        p.write_text("".join(json.dumps(r) + "\n" for r in rows))

    code, lines, _ = run_wait(repo, act=forge, act_at=3)
    assert code == attention.EXIT_UNVERIFIED
    assert lines[-1]["result"] == "unverified" and not lines[-1]["verified"]


def test_an_approval_from_before_the_wait_is_not_reused(repo, as_human):
    s = story(repo)
    old = decisions.defer(repo, s.id, "First?", ["a", "b"])
    decisions.resolve(repo, old["id"], "a", by="nu")               # a real, older approval
    new = decisions.defer(repo, s.id, "Second?", ["a", "b"])
    [item] = [p for p in attention.pending(repo) if p["scope"] == new["id"]]
    since = len(memory.read_events(repo))
    # the decision disappears from the open list by a hand edit, while the only authorization is the old one
    p = artifacts.state_root(repo) / "decisions.jsonl"
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    for r in rows:
        if r["id"] == new["id"]:
            r.update(status="resolved", answer="a", answered_by="nu", answered="2026-01-01",
                     auth=next(x for x in rows if x["id"] == old["id"]).get("auth"))
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    v = attention.verify(repo, item, since)
    assert not v["verified"]


def test_an_authorization_appended_outside_the_keyed_checkpoint_does_not_resume(repo, as_human):
    """V1 shape: a script appends an auth+effect pair in the human's name with the right prefix. Every
    keyless gate check passes; the keyed checkpoint the human's last real authorization saved does not
    cover it, so the waiter refuses to resume."""
    s = story(repo)
    decisions.defer(repo, s.id, "Warm-up?", ["a"])
    decisions.resolve(repo, decisions.load(repo)[0]["id"], "a", by="nu")     # a real one: the checkpoint
    d = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    [item] = [p for p in attention.pending(repo) if p["scope"] == d["id"]]
    since = len(memory.read_events(repo))
    ledger = artifacts.state_root(repo) / ".ledger" / "events.jsonl"
    import hashlib
    prefix = hashlib.sha256(ledger.read_bytes()).hexdigest()
    nonce = "0123456789abcdef"
    memory.log_event(repo, human.STAGE, human.AGENT, d["id"], "info",
                     note=f"auth decision-resolve scope={d['id']} by=nu nonce={nonce} prefix={prefix} mac={'0' * 64}")
    p = artifacts.state_root(repo) / "decisions.jsonl"
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    for r in rows:
        if r["id"] == d["id"]:
            r.update(status="resolved", answer="90d", answered_by="nu", answered=human.now(), auth=nonce,
                     answered_at=human.now())
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    v = attention.verify(repo, item, since)
    assert not v["verified"], v


def test_timeout_keeps_the_request_pending_and_reminders_back_off(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    code, lines, sent = run_wait(repo, timeout=100, remind=10)
    assert code == attention.EXIT_TIMEOUT
    assert lines[-1]["result"] == "timeout" and lines[-1]["pending"]
    assert [r for _, r in sent] == [0, 1, 2, 3]          # at 0, then 10, 30 (+20), 70 (+40, the cap)
    assert any(p["kind"] == "decision" for p in attention.pending(repo))


def test_a_failed_notification_is_reported_and_the_request_stays_pending(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    fail = lambda item, project, via=None, reminder=0: {"channel": "macos", "ok": False, "error": "no GUI"}
    code, lines, _ = run_wait(repo, timeout=30, notifier=fail)
    assert code == attention.EXIT_NOT_NOTIFIED
    assert any(x.get("event") == "notify-failed" and x["error"] == "no GUI" and x["pending"] for x in lines)
    assert any(p["kind"] == "decision" for p in attention.pending(repo))


def test_declining_records_a_rejection_never_an_approval_and_keeps_the_work_blocked(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    humans_before = len(memory.read_events(repo, stage=human.STAGE))

    class Declined:
        stdout = None

        def poll(self):
            return 0

    real = attention.dialog_answer
    try:
        attention.dialog_answer = lambda proc: "decline" if proc is not None else None
        clock, lines = Clock(), []
        code = attention.wait(repo, timeout=60, poll=1, dialog=True, out=lines.append, sleep=clock.sleep,
                              clock=clock, notifier=lambda *a, **k: {"channel": "t", "ok": True, "error": ""},
                              dialogs=lambda *a, **k: Declined(), announcer=lambda *a, **k: None)
    finally:
        attention.dialog_answer = real
    assert code == attention.EXIT_DECLINED
    assert len(memory.read_events(repo, stage=human.STAGE)) == humans_before      # no authorization written
    [rec] = memory.read_events(repo, stage=attention.STAGE, agent="nu-sdlc")
    assert rec["note"].startswith("declined id=HA-") and rec["outcome"] == "deferred"
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]     # still pending: work stays blocked
    assert attention.declined(repo)[item["id"]] == attention.fingerprint(repo, item, None)[:16]
    lines2 = []
    assert attention.wait(repo, timeout=1, out=lines2.append) == attention.EXIT_OK   # a later waiter leaves it alone
    assert json.loads(lines2[0])["result"] == "nothing-pending"
    assert human.problems(repo) == []


def test_notifying_and_waiting_never_write_a_human_record(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    n = len(memory.read_events(repo, stage=human.STAGE))
    run_wait(repo, timeout=20)
    assert len(memory.read_events(repo, stage=human.STAGE)) == n
    assert human.problems(repo) == []


def test_an_agent_request_must_name_a_human_only_command(repo):
    with pytest.raises(SystemExit, match="not a human-only command"):
        attention.request(repo, "nu-sdlc gate", why="x")
    r = attention.request(repo, "nu-sdlc profile set commands.sast 'semgrep --error'", why="the floor needs a sast command",
                          scope="commands.sast")
    assert r["action"] == "profile-set"
    [item] = [p for p in attention.pending(repo) if p["kind"] == "request"]
    assert item["id"] == r["id"] and item["command"].startswith("nu-sdlc profile set commands.sast")
    assert attention.request(repo, "profile set commands.sast 'semgrep --error'", why="again")["already"]
    attention.withdraw(repo, r["id"])
    assert not [p for p in attention.pending(repo) if p["kind"] == "request"]


def test_an_agent_request_is_answered_only_by_a_later_human_authorization_of_that_action(repo, as_human):
    r = attention.request(repo, "nu-sdlc pause", why="stop the run while I check something")
    [item] = [p for p in attention.pending(repo) if p["kind"] == "request"]
    assert item["auth"] == "pause"
    since = len(memory.read_events(repo))
    code, lines, _ = run_wait(repo, ids=[r["id"]], act=lambda: loop.pause(repo, by="nu"), act_at=4)
    assert code == attention.EXIT_OK, lines
    assert not [p for p in attention.pending(repo) if p["kind"] == "request"]
    assert attention.verify(repo, item, since)["verified"]


def test_the_first_enrollment_is_a_request_checked_by_the_gate_not_by_an_authorization(tmp_path, as_human, monkeypatch):
    repo = tmp_path / "fresh"
    repo.mkdir()
    assert cli.main(["--root", str(repo), "init", "--product", "t", "--no-install", "--no-hooks"]) == 0
    monkeypatch.setattr(cli, "no_human_yet", lambda root: None if human.enrolled(root) else {"reason": "enroll first"})
    [item] = [p for p in attention.pending(repo) if p["kind"] == "enroll"]
    assert item["auth"] == "" and "human enroll" in item["command"]
    code, lines, _ = run_wait(repo, ids=[item["id"]], act=lambda: as_human.enroll(repo), act_at=3)
    assert code == attention.EXIT_OK, lines


def test_requests_are_recorded_under_the_reserved_name_so_log_cannot_forge_one(repo):
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "--stage", attention.STAGE, "--agent", "nu-sdlc", "--outcome", "info",
                  "--note", "request id=HA-0123456789 action=signoff scope= command=nu-sdlc signoff x why=y"])
    memory.log_event(repo, attention.STAGE, "nu-backend-engineer", None, "info",
                     note="request id=HA-0123456789 action=signoff scope= command=nu-sdlc signoff x why=y")
    assert attention.requests(repo) == []               # only the reserved name's records count


def test_wait_refuses_an_id_that_is_not_pending(repo):
    with pytest.raises(SystemExit, match="not pending"):
        attention.wait(repo, ["HA-0000000000"], timeout=1, out=lambda s: None)


def test_nothing_pending_returns_at_once(repo):
    lines = []
    assert attention.wait(repo, timeout=1, out=lines.append) == attention.EXIT_OK
    assert json.loads(lines[0])["result"] == "nothing-pending"


def test_the_channel_follows_the_environment():
    assert attention.channel({"NU_SDLC_ATTENTION": "off"}) == "off"
    assert attention.channel({"NU_SDLC_ATTENTION_CMD": "/bin/true"}) == "command"
    assert attention.channel({"NU_SDLC_ATTENTION": "stderr"}) == "stderr"


def test_the_command_channel_gets_the_whole_request_and_a_failure_is_returned_not_raised(tmp_path, repo, monkeypatch):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    [item] = attention.pending(repo)
    seen = tmp_path / "seen.json"
    ok = tmp_path / "ok.sh"
    ok.write_text(f"#!/bin/sh\ncat > {seen}\n")
    ok.chmod(0o755)
    monkeypatch.setenv(attention.COMMAND_ENV, str(ok))
    r = attention.notify(item, "p", via="command")
    assert r["ok"] and json.loads(seen.read_text())["id"] == item["id"]
    bad = tmp_path / "bad.sh"
    bad.write_text("#!/bin/sh\necho boom >&2\nexit 7\n")
    bad.chmod(0o755)
    monkeypatch.setenv(attention.COMMAND_ENV, str(bad))
    r = attention.notify(item, "p", via="command")
    assert not r["ok"] and "boom" in r["error"]
    monkeypatch.setenv(attention.COMMAND_ENV, str(tmp_path / "missing"))
    assert not attention.notify(item, "p", via="command")["ok"]


def test_the_cli_lists_and_waits(repo, capsys):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a"])
    assert cli.main(["--root", str(repo), "attention", "list"]) == 0
    assert "decision" in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "attention", "wait", "--channel", "off", "--timeout", "0",
                     "--poll", "0"]) == attention.EXIT_NOT_NOTIFIED


def test_the_approve_button_runs_exactly_the_human_only_command_of_each_request():
    it = lambda kind, **k: {"kind": kind, "subject": k.get("subject", "US-1"), "scope": k.get("scope", ""),
                            "command": k.get("command", ""), "title": "t", "id": "HA-0000000000", "detail": ""}
    assert attention.approval_argv(it("decision", scope="DC-1"), "90d") == ["decision", "resolve", "DC-1", "90d"]
    assert attention.approval_argv(it("decision", scope="DC-1")) is None          # no answer, no command
    assert attention.approval_argv(it("signoff")) == ["signoff", "US-1"]
    assert attention.approval_argv(it("manual-criterion", scope="US-1#AC2")) == ["verify", "mark", "US-1", "--ac", "2"]
    assert attention.approval_argv(it("paused")) == ["resume"]
    assert attention.approval_argv(it("enroll"), "Fayaz") == ["human", "enroll", "--name", "Fayaz"]
    assert attention.approval_argv(it("enroll"), "a b; rm") is None              # not a valid name
    assert attention.approval_argv(it("release"), "v1.2.0") == ["release", "record", "--tag", "v1.2.0"]
    assert attention.approval_argv(it("release"), "v1;reboot") is None
    assert attention.approval_argv(it("budget")) is None                         # opens a terminal that shows it
    assert attention.approval_argv(it("request", command="nu-sdlc profile set commands.sast 'semgrep --error'")) == \
        ["profile", "set", "commands.sast", "semgrep --error"]
    assert attention.approval_argv(it("request", command="nu-sdlc gate")) is None   # never a command an agent runs


def test_the_terminal_runs_a_single_use_token_never_the_values_in_a_shell(repo, monkeypatch):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Q?", ["90d'; touch /tmp/pwned; echo '", "30d"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    seen = {}

    def fake_open(argv, **k):
        seen["text"] = Path(argv[-1]).read_text()
        seen["mode"] = Path(argv[-1]).stat().st_mode & 0o777
        seen["dir"] = Path(argv[-1]).parent.stat().st_mode & 0o777
        return type("P", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr(attention, "terminal_argv", lambda script: ["open", "-a", "Terminal", str(script)])
    res = attention.launch_approval(item, repo, answer="90d'; touch /tmp/pwned; echo '", run=fake_open)
    assert res["opened"] and seen["mode"] == 0o700 and seen["dir"] == 0o700
    assert "touch" not in seen["text"]                       # the value never reaches the shell script
    assert f"attention execute {res['token']}" in seen["text"]
    tok = json.loads((attention._dir() / f"{res['token']}.json").read_text())
    assert tok["argv"] == ["decision", "resolve", d["id"], "90d'; touch /tmp/pwned; echo '"]
    assert (attention._dir() / f"{res['token']}.json").stat().st_mode & 0o777 == 0o600


def run_cli(argv):
    return cli.main(argv)


def test_execute_runs_the_command_once_and_verifies_the_humans_authorization(repo, as_human):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    rec = attention.issue(repo, item, "90d")
    out = []
    assert attention.execute(repo, rec["token"], out=out.append, run_cli=run_cli) == 0
    assert "Approved and verified" in "\n".join(out)
    assert next(x for x in decisions.load(repo) if x["id"] == d["id"])["answer"] == "90d"
    assert attention.results([rec["token"]])[rec["token"]]["code"] == 0
    assert not attention.in_flight(item["id"])
    out2 = []                                                  # the same token again: a replay
    assert attention.execute(repo, rec["token"], out=out2.append, run_cli=run_cli) == 2
    assert "already used" in out2[0]


def test_a_double_click_gets_no_second_token(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a", "b"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    attention.issue(repo, item, "a")
    with pytest.raises(SystemExit, match="already in progress"):
        attention.issue(repo, item, "b")


def test_cancelling_the_authentication_leaves_the_request_pending_and_a_new_click_allowed(repo, as_human):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a", "b"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    rec = attention.issue(repo, item, "a")

    def cancelled(argv):
        raise SystemExit("authorization cancelled")

    out = []
    assert attention.execute(repo, rec["token"], out=out.append, run_cli=cancelled) == 1
    assert "Not approved" in out[-1]
    assert any(p["id"] == item["id"] for p in attention.pending(repo))
    assert not attention.in_flight(item["id"])
    attention.issue(repo, item, "a")                         # the human may click again


def test_a_stale_changed_other_project_or_answered_request_is_refused_before_anything_runs(repo, tmp_path, as_human):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Q?", ["a", "b"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    ran = []
    runner = lambda argv: ran.append(argv) or 0
    rec = attention.issue(repo, item, "a")                                       # stale
    assert attention.execute(repo, rec["token"], out=lambda s: None, run_cli=runner,
                             now=lambda: rec["issued"] + attention.TOKEN_TTL + 1) == 2
    rec = attention.issue(repo, item, "a")                                       # another project
    other = tmp_path / "other"
    other.mkdir()
    assert attention.execute(other, rec["token"], out=lambda s: None, run_cli=runner) == 2
    rec = attention.issue(repo, item, "a")                                       # the request changed
    p = artifacts.state_root(repo) / "decisions.jsonl"
    p.write_text(p.read_text().replace('"Q?"', '"Q changed?"'))
    assert attention.execute(repo, rec["token"], out=lambda s: None, run_cli=runner) == 2
    p.write_text(p.read_text().replace('"Q changed?"', '"Q?"'))
    rec = attention.issue(repo, item, "a")                                       # answered meanwhile
    decisions.resolve(repo, d["id"], "b", by="nu")
    assert attention.execute(repo, rec["token"], out=lambda s: None, run_cli=runner) == 2
    assert ran == []                                                             # nothing ever ran
    with pytest.raises(SystemExit, match="no longer pending"):
        attention.issue(repo, item, "a")
    assert attention.execute(repo, "not-a-token", out=lambda s: None, run_cli=runner) == 2


def test_each_decision_option_is_shown_with_its_consequence(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Which retention?", ["30d, then delete", "90d"])
    [item] = [p for p in attention.pending(repo) if p["kind"] == "decision"]
    opts = attention.options(item)
    assert [o for o, _ in opts] == ["30d, then delete", "90d"] and all(s.id in why for _, why in opts)


def test_the_terminal_centre_approves_executes_and_declines_with_the_same_checks(repo, as_human):
    s = story(repo)
    d1 = decisions.defer(repo, s.id, "First?", ["x", "y"])
    decisions.defer(repo, s.id, "Second?", ["p", "q"])
    answers = iter(["1", "a", "2", "1", "d", "q"])
    out = []
    ran = []

    def executor(tok):
        ran.append(tok)
        return attention.execute(repo, tok, out=out.append, run_cli=run_cli)

    assert attention.centre(repo, inp=lambda prompt: next(answers), out=out.append, executor=executor) == 0
    assert len(ran) == 1
    assert next(x for x in decisions.load(repo) if x["id"] == d1["id"])["answer"] == "y"
    assert len(attention.declined(repo)) == 1


def test_clicking_approve_opens_the_command_but_only_the_humans_authorization_resumes(repo, as_human):
    s = story(repo)
    d = decisions.defer(repo, s.id, "Which retention?", ["30d", "90d"])
    opened = []

    class Clicked:
        stdout = None

        def poll(self):
            return 0

    real = attention.dialog_answer
    try:
        attention.dialog_answer = lambda proc: "approve" if proc is not None else None
        clock, lines, state = Clock(), [], {"n": 0}

        def sleep(sec):
            clock.sleep(sec)
            state["n"] += 1
            if state["n"] == 5:                       # the human authenticates in the window the click opened
                decisions.resolve(repo, d["id"], opened[0][1], by="nu")

        code = attention.wait(repo, timeout=60, poll=1, dialog=True, out=lines.append, sleep=sleep, clock=clock,
                              notifier=lambda *a, **k: {"channel": "t", "ok": True, "error": ""},
                              dialogs=lambda *a, **k: Clicked(), asker=lambda item: "90d", announcer=lambda *a, **k: None,
                              approver=lambda item, root, answer=None: (opened.append((item["id"], answer)),
                                                                        {"opened": True, "error": "", "argv": []})[1])
    finally:
        attention.dialog_answer = real
    assert opened and opened[0][1] == "90d"
    events = [json.loads(x) for x in lines]
    assert any(e.get("event") == "terminal-opened" for e in events)
    assert code == attention.EXIT_OK and events[-1]["result"] == "verified"


def test_a_click_on_approve_without_the_authorization_never_resumes(repo):
    s = story(repo)
    decisions.defer(repo, s.id, "Q?", ["a", "b"])

    class Clicked:
        stdout = None

        def poll(self):
            return 0

    real = attention.dialog_answer
    try:
        attention.dialog_answer = lambda proc: "approve" if proc is not None else None
        clock, lines = Clock(), []
        code = attention.wait(repo, timeout=30, poll=1, dialog=True, out=lines.append, sleep=clock.sleep, clock=clock,
                              notifier=lambda *a, **k: {"channel": "t", "ok": True, "error": ""},
                              dialogs=lambda *a, **k: Clicked(), asker=lambda item: "a", announcer=lambda *a, **k: None,
                              approver=lambda item, root, answer=None: {"opened": True, "error": "", "argv": []})
    finally:
        attention.dialog_answer = real
    assert code == attention.EXIT_TIMEOUT                 # the human never authenticated: nothing approved
    assert any(p["kind"] == "decision" for p in attention.pending(repo))


def test_attention_commands_are_not_human_only_so_an_agent_may_run_them():
    for words in ("attention list", "attention wait", "attention notify", "attention request", "attention withdraw"):
        assert not any(words.startswith(h) for h in human.HUMAN_ONLY)
