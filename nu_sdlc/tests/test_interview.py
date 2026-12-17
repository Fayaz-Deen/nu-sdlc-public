"""The interview of Stage 01: answers recorded by the CLI, eight areas, a read-back the human
confirms, and a close that Stage 02 waits for."""
import json

import pytest

from nu_sdlc import artifacts, cli, interview, memory


@pytest.fixture
def epic(repo):
    return artifacts.new_artifact(repo, "epic", "Add refunds").id


def _answer_all(repo, epic, skip=()):
    for area in interview.AREAS:
        if area not in skip:
            interview.record(repo, epic, area, f"What about {area}?", f"answer for {area}")


def _yes(repo, epic):
    """The human replies yes in the session (the reply hook counts it), then the read-back is confirmed."""
    interview.human_turn(repo)
    return interview.confirm(repo, epic, by="Fayaz")


def test_record_assigns_ids_in_order(repo, epic):
    first = interview.record(repo, epic, "users", "Who uses it?", "Store staff")
    second = interview.record(repo, epic, "scope", "Which refunds?", "Full refunds only")
    assert (first["id"], second["id"]) == ("Q01", "Q02")
    rows = [json.loads(line) for line in (repo / "nu-sdlc" / "interviews" / f"{epic}.jsonl").read_text().splitlines()]
    assert [r["answer"] for r in rows] == ["Store staff", "Full refunds only"]


def test_record_refuses_an_unknown_area(repo, epic):
    with pytest.raises(SystemExit, match="unknown area 'budget'"):
        interview.record(repo, epic, "budget", "How much?", "Little")


def test_record_refuses_an_empty_answer_and_an_id_that_is_no_epic(repo, epic):
    with pytest.raises(SystemExit, match="empty"):
        interview.record(repo, epic, "users", "Who?", "  ")
    story = artifacts.new_artifact(repo, "story", "S", fields={"Epic": epic, "Tier": "autonomous"},
                                   acs=[("It works", "shell true")]).id
    with pytest.raises(SystemExit, match="not an epic"):
        interview.record(repo, story, "users", "Who?", "Staff")


def test_record_refuses_the_41st_answer(repo, epic):
    for n in range(interview.CAP):
        interview.record(repo, epic, "scope", f"question {n}", "yes")
    with pytest.raises(SystemExit, match="40 answers"):
        interview.record(repo, epic, "scope", "one more", "no")


def test_cover_refuses_a_file_that_does_not_exist(repo, epic):
    with pytest.raises(SystemExit, match="does not exist"):
        interview.cover(repo, epic, "data", "business-context/nowhere.md")
    with pytest.raises(SystemExit, match="business-context/<file>.md"):
        interview.cover(repo, epic, "data", "../secrets.md")


def test_cover_takes_a_business_context_file_of_the_repo_or_of_the_assets(repo, epic):
    (repo / "business-context").mkdir()
    (repo / "business-context" / "shop.md").write_text("# Shop\n")
    assert interview.cover(repo, epic, "data", "business-context/shop.md")["area"] == "data"
    # nu-pulse.md ships with the nu-sdlc checkout, not with the product repo
    assert interview.cover(repo, epic, "users", "business-context/nu-pulse.md")["by"] == "business-context/nu-pulse.md"


def test_close_fails_with_an_open_area(repo, epic):
    _answer_all(repo, epic, skip=("security", "quality"))
    with pytest.raises(SystemExit, match="open: security, quality"):
        interview.close(repo, epic)


def test_close_needs_the_read_back(repo, epic):
    _answer_all(repo, epic)
    with pytest.raises(SystemExit, match="not confirmed"):
        interview.close(repo, epic)
    _yes(repo, epic)
    assert interview.close(repo, epic)["closed"] is True
    events = memory.read_events(repo, stage="01-clarify", artifact_id=epic)
    assert [e["outcome"] for e in events] == ["info", "info", "ok"]
    assert events[0]["note"] == "interview close refused reason=unconfirmed open=0"     # R1: the refusal, on record
    assert "confirmed by Fayaz" in events[1]["note"]


def test_confirm_refuses_while_an_area_is_open(repo, epic):
    _answer_all(repo, epic, skip=("out-of-scope",))
    with pytest.raises(SystemExit, match="open: out-of-scope"):
        interview.confirm(repo, epic, by="Fayaz")


def test_an_answer_after_the_read_back_makes_it_stale(repo, epic):
    _answer_all(repo, epic)
    _yes(repo, epic)
    interview.record(repo, epic, "scope", "Partial refunds too?", "No")
    with pytest.raises(SystemExit, match="not confirmed"):
        interview.close(repo, epic)
    _yes(repo, epic)
    assert interview.close(repo, epic)["closed"] is True


def test_a_correction_replaces_the_old_answer(repo, epic):
    interview.record(repo, epic, "users", "Who uses it?", "Store staff")
    new = interview.record(repo, epic, "users", "Who uses it?", "Store managers only", replaces="Q01")
    state = interview.state(repo, epic)
    assert new["replaces"] == "Q01" and state["superseded"] == ["Q01"]
    assert interview.answer(repo, epic, "Q01") is None
    assert interview.answer(repo, epic, "Q02")["answer"] == "Store managers only"
    with pytest.raises(SystemExit, match="no answer Q09"):
        interview.record(repo, epic, "users", "Who?", "x", replaces="Q09")


def test_a_closed_interview_takes_no_more_answers(repo, epic):
    _answer_all(repo, epic)
    _yes(repo, epic)
    interview.close(repo, epic)
    with pytest.raises(SystemExit, match="closed"):
        interview.record(repo, epic, "scope", "Late question", "late answer")


def test_state_reports_each_area(repo, epic):
    (repo / "business-context").mkdir()
    (repo / "business-context" / "shop.md").write_text("# Shop\n")
    interview.record(repo, epic, "users", "Who?", "Staff")
    interview.cover(repo, epic, "data", "business-context/shop.md")
    state = interview.state(repo, epic)
    assert state["areas"]["users"] == "answered" and state["areas"]["data"] == "covered by business-context/shop.md"
    assert state["areas"]["security"] == "open" and state["confirmed"] is False and state["closed"] is False


def test_the_cli_runs_the_whole_interview(repo, epic, capsys):
    main = lambda *args: cli.main(["--root", str(repo), "interview", *args])  # noqa: E731
    for area in interview.AREAS:
        assert main("record", epic, "--area", area, "--q", f"About {area}?", "--a", "fine") == 0
    interview.human_turn(repo)
    assert main("confirm", epic, "--by", "Fayaz") == 0
    assert main("close", epic) == 0
    capsys.readouterr()
    assert main("show", epic) == 0
    out = capsys.readouterr().out
    assert "Q01  [users]  About users?" in out and "confirmed: yes" in out and "closed: yes" in out


def test_a_broken_line_in_the_file_is_reported_not_skipped(repo, epic):
    interview.record(repo, epic, "users", "Who?", "Staff")
    path = repo / "nu-sdlc" / "interviews" / f"{epic}.jsonl"
    path.write_text(path.read_text() + "{not json\n")
    with pytest.raises(SystemExit, match="line 2"):
        interview.state(repo, epic)


def test_status_is_open_then_closed(repo, epic, capsys):
    assert interview.status(repo, epic) == "open"
    assert cli.main(["--root", str(repo), "interview", "status", epic]) == 1
    assert capsys.readouterr().out.strip() == "open"
    _answer_all(repo, epic)
    _yes(repo, epic)
    interview.close(repo, epic)
    assert cli.main(["--root", str(repo), "interview", "status", epic]) == 0
    assert capsys.readouterr().out.strip() == "closed"


def test_status_of_a_hotfix_epic_is_exempt(repo, capsys):
    hotfix = artifacts.new_artifact(repo, "epic", "Checkout is down", fields={"Origin": "hotfix"}).id
    assert interview.status(repo, hotfix) == "exempt"
    assert cli.main(["--root", str(repo), "interview", "status", hotfix]) == 0
    assert capsys.readouterr().out.strip() == "exempt"


def test_status_refuses_an_id_that_is_no_epic(repo):
    with pytest.raises(SystemExit):
        interview.status(repo, "EP-000000000000")


def _log(repo, stage, agent, artifact_id, outcome):
    return cli.main(["--root", str(repo), "log", stage, agent, artifact_id, outcome])


def test_stage_02_cannot_start_on_an_open_interview(repo, epic):
    with pytest.raises(SystemExit, match="interview of .* is open"):
        _log(repo, "02-brd", "nu-prd-creator", epic, "started")
    _answer_all(repo, epic)
    _yes(repo, epic)
    interview.close(repo, epic)
    assert _log(repo, "02-brd", "nu-prd-creator", epic, "started") == 0


@pytest.mark.parametrize("stage", ["02-brd", "03-prd", "04-frd", "05-architecture", "06-tickets"])
def test_a_hotfix_epic_does_not_enter_the_requirement_stages(repo, stage):
    """Else `Origin: hotfix` would be a way to write a BRD with no interview."""
    hotfix = artifacts.new_artifact(repo, "epic", "Checkout is down", fields={"Origin": "hotfix"}).id
    with pytest.raises(SystemExit, match="hotfix epic skips Stages 02 to 06"):
        _log(repo, stage, "nu-prd-creator", hotfix, "started")
    assert _log(repo, "hotfix", "nu-incident-commander", hotfix, "started") == 0


def test_status_of_a_quick_epic_is_exempt(repo):
    quick = artifacts.new_artifact(repo, "epic", "Fix the footer year", fields={"Origin": "quick"}).id
    assert interview.status(repo, quick) == "exempt"


@pytest.mark.parametrize("stage", ["02-brd", "03-prd", "04-frd", "05-architecture", "06-tickets"])
def test_a_quick_epic_does_not_enter_the_requirement_stages(repo, stage):
    """Else `Origin: quick` would be a way to plan a large request with no interview."""
    quick = artifacts.new_artifact(repo, "epic", "Fix the footer year", fields={"Origin": "quick"}).id
    with pytest.raises(SystemExit, match="quick epic skips Stages 02 to 06"):
        _log(repo, stage, "nu-prd-creator", quick, "started")
    assert _log(repo, "quick", "nu-prd-creator", quick, "started") == 0


def _short_path_story(repo, epic, tier):
    return artifacts.new_artifact(repo, "story", "Fix it", fields={"Epic": epic, "Tier": tier},
                                  acs=[("It is fixed", "shell true")]).id


@pytest.mark.parametrize("origin", ["hotfix", "quick"])
def test_a_story_of_a_short_path_epic_is_never_autonomous(repo, origin):
    """No threat model stands behind it, so a review on record is the floor."""
    epic = artifacts.new_artifact(repo, "epic", "Fix the footer year", fields={"Origin": origin}).id
    interview.record_fit(repo, epic, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    with pytest.raises(SystemExit, match="never autonomous"):
        _short_path_story(repo, epic, "autonomous")
    assert _short_path_story(repo, epic, "async-review")


def test_a_quick_epic_holds_at_most_three_stories(repo):
    quick = artifacts.new_artifact(repo, "epic", "Fix the footer year", fields={"Origin": "quick"}).id
    interview.record_fit(repo, quick, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    for _ in range(3):
        _short_path_story(repo, quick, "async-review")
    with pytest.raises(SystemExit, match=r"at most 3 stories.*`/nu-sdlc start --full`"):
        _short_path_story(repo, quick, "hard-gate")


def test_the_interview_ok_is_not_logged_by_hand(repo, epic):
    with pytest.raises(SystemExit, match="interview close"):
        _log(repo, "01-clarify", "nu-interviewer", epic, "ok")
    assert _log(repo, "01-clarify", "nu-interviewer", epic, "started") == 0
    assert _log(repo, "01-clarify", "nu-interviewer", epic, "deferred") == 0


# The read-back is the human's. Inside a Claude Code session the CLI wants a reply of the human
# on record after the last answer; the reply hook counts them.
NO_REPLY = "no reply of the human"


def test_inside_a_session_confirm_waits_for_a_reply_of_the_human(repo, epic, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    _answer_all(repo, epic)
    with pytest.raises(SystemExit, match=NO_REPLY):
        interview.confirm(repo, epic, by="Fayaz")
    interview.human_turn(repo)
    interview.confirm(repo, epic, by="Fayaz")
    # a correction after the yes: the read-back is shown again and needs a new yes
    interview.record(repo, epic, "users", "Who uses it?", "Store managers", replaces="Q01")
    with pytest.raises(SystemExit, match="not confirmed"):
        interview.close(repo, epic)
    with pytest.raises(SystemExit, match=NO_REPLY):
        interview.confirm(repo, epic, by="Fayaz")
    interview.human_turn(repo)
    interview.confirm(repo, epic, by="Fayaz")
    assert interview.close(repo, epic)["closed"]


def test_the_reply_that_carried_the_last_answer_is_not_the_yes(repo, epic, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    interview.human_turn(repo)
    _answer_all(repo, epic)
    with pytest.raises(SystemExit, match=NO_REPLY):
        interview.confirm(repo, epic, by="Fayaz")


def test_without_a_terminal_confirm_waits_for_a_reply_even_with_no_session_marker(repo, epic):
    """An environment variable no longer makes a process the human: with no terminal (the Bash
    tool, a script) the reply count decides, CLAUDECODE or not."""
    _answer_all(repo, epic)
    with pytest.raises(SystemExit, match=NO_REPLY):
        interview.confirm(repo, epic, by="Fayaz")


def test_an_enrolled_human_at_a_terminal_confirms_with_the_passphrase(repo, epic, as_human):
    _answer_all(repo, epic)
    row = interview.confirm(repo, epic, by="nu")           # no reply counted: the passphrase stands for the yes
    assert row["by"] == "nu" and row["auth"] and row["ts"]
    assert interview.state(repo, epic)["confirmed_auth"] == row["auth"]
    assert "auth=" + row["auth"] in memory.read_events(repo, stage="01-clarify", artifact_id=epic)[-1]["note"]
    assert "confirm the read-back" in as_human.shown


def test_a_wrong_passphrase_does_not_fall_back_to_the_reply_count(repo, epic, as_human):
    _answer_all(repo, epic)
    interview.human_turn(repo)
    as_human.passphrases["nu"] = "not the passphrase at all"
    with pytest.raises(SystemExit, match="wrong passphrase"):
        interview.confirm(repo, epic, by="nu")
    assert interview.state(repo, epic)["confirmed"] is False


def test_under_claude_code_the_reply_count_decides_even_with_a_terminal(repo, epic, as_human, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    _answer_all(repo, epic)
    with pytest.raises(SystemExit, match=NO_REPLY):
        interview.confirm(repo, epic, by="nu")
    interview.human_turn(repo)
    assert "auth" not in interview.confirm(repo, epic, by="nu")


def test_confirm_refuses_an_interview_without_an_answer(repo, epic):
    (repo / "business-context").mkdir()
    (repo / "business-context" / "shop.md").write_text("# Shop\n")
    for area in interview.AREAS:
        interview.cover(repo, epic, area, "business-context/shop.md")
    with pytest.raises(SystemExit, match="no answer"):
        interview.confirm(repo, epic, by="Fayaz")


def _file(repo, epic):
    return repo / "nu-sdlc" / "interviews" / f"{epic}.jsonl"


@pytest.mark.parametrize("row", ['{"kind": "answer"}', '{"kind": "cover", "area": "data"}', '{"kind": "confirm"}',
                                 '{"kind": "answer", "id": "Q02", "area": "budget", "question": "q", "answer": "a"}'])
def test_a_row_with_a_missing_or_wrong_field_stops_the_command(repo, epic, row):
    interview.record(repo, epic, "users", "Who uses it?", "Store staff")
    with _file(repo, epic).open("a") as f:
        f.write(row + "\n")
    with pytest.raises(SystemExit, match="line 2"):
        interview.state(repo, epic)


def test_a_closed_row_alone_does_not_close(repo, epic):
    _file(repo, epic).parent.mkdir(parents=True, exist_ok=True)
    _file(repo, epic).write_text('{"kind": "closed", "date": "2026-12-03"}\n')
    assert interview.status(repo, epic) == "open"


def _typed(prompt):
    return json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": prompt})


ANSWERED = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion"})


def test_the_reply_hook_counts_a_turn_and_leaves_other_folders_alone(repo, tmp_path, monkeypatch):
    from nu_sdlc._hooks import human_turn
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo))
    assert human_turn.main(_typed("yes, that is right")) == 0 and human_turn.main(ANSWERED) == 0
    assert interview.human_turns(repo) == 2
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(elsewhere))
    assert human_turn.main(_typed("yes")) == 0 and not (elsewhere / "nu-sdlc").exists()


@pytest.mark.parametrize("event", [
    "", "not json", "[]", _typed(""), _typed("   "),
    _typed("/nu-sdlc run"),                                             # a command, also what a loop sends
    _typed("<task-notification>\n<status>completed</status>"),          # a background agent reporting back
    _typed("[SYSTEM NOTIFICATION - NOT USER INPUT]\n<task-notification>"),
    _typed('<cross-session-message from="local_1">go on</cross-session-message>'),
    _typed("<side-sessions-event>done</side-sessions-event>"),
    json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash"}),
    json.dumps({"hook_event_name": "SessionStart"}),
])
def test_the_reply_hook_does_not_count_what_no_human_typed(repo, monkeypatch, event):
    """UserPromptSubmit also fires for a scheduled prompt, a background agent that reports back
    and a message of another session (Claude Code hooks reference)."""
    from nu_sdlc._hooks import human_turn
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo))
    assert human_turn.main(event) == 0 and interview.human_turns(repo) == 0


def test_a_turn_that_is_not_a_number_stops_the_command(repo, epic):
    interview.record(repo, epic, "users", "Who uses it?", "Store staff")
    with _file(repo, epic).open("a") as f:
        f.write('{"kind": "cover", "area": "data", "by": "business-context/shop.md", "turn": "abc"}\n')
    with pytest.raises(SystemExit, match="line 2"):
        interview.state(repo, epic)


def test_the_reply_hooks_are_installed():
    from nu_sdlc import hooks
    module = "nu_sdlc._hooks.human_turn"
    assert any(module in h["command"] for g in hooks.HOOKS["UserPromptSubmit"] for h in g["hooks"])
    ask = [g for g in hooks.HOOKS["PostToolUse"] if g.get("matcher") == "AskUserQuestion"]
    assert ask and module in ask[0]["hooks"][0]["command"]


def test_a_correction_does_not_free_a_place_under_the_cap(repo, epic):
    """Attack on the bound (readiness R1): re-asking by replacing answers keeps the interview going for ever.
    A replaced answer still counts; the 41st row is refused whatever it replaces."""
    for n in range(interview.CAP - 1):
        interview.record(repo, epic, "scope", f"question {n}", "yes")
    interview.record(repo, epic, "scope", "question 0 again", "no", replaces="Q01")
    with pytest.raises(SystemExit, match="40 answers"):
        interview.record(repo, epic, "scope", "question 1 again", "no", replaces="Q02")
    assert len(interview.state(repo, epic)["answers"]) == interview.CAP
