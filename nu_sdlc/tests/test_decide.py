"""`nu-sdlc decision decide`: an agent answers a deferred decision, only with a basis the CLI
can check. A human can overturn it; an agent cannot. Every test has the enrolled test human `nu`
at a fake terminal (conftest `as_human`): an interview answer is a basis only when a human
confirmed the read-back with the passphrase."""
import pytest

from nu_sdlc import artifacts, cli, decisions, floor, interview, loop, memory

pytestmark = pytest.mark.usefixtures("as_human")


@pytest.fixture
def epic(repo):
    return artifacts.new_artifact(repo, "epic", "Add refunds").id


def _story(repo, epic, tier="autonomous"):
    return artifacts.new_artifact(repo, "story", "Refund a full order", fields={"Epic": epic, "Tier": tier},
                                  acs=[("A refund is recorded", "shell true")]).id


@pytest.fixture
def story(repo, epic):
    return _story(repo, epic)


@pytest.fixture
def open_decision(repo, story):
    return decisions.defer(repo, story, "Refund to the card or as credit?", ["card", "credit"])["id"]


def _decide(repo, decision_id, basis, **kw):
    return decisions.decide(repo, decision_id, kw.pop("answer", "card"), basis=basis,
                            reason=kw.pop("reason", "the owner said refunds go back to the card"),
                            by=kw.pop("by", "nu-decision-maker"))


def _close(repo, epic, answered=()):
    """Answer what is still open, have the human confirm, close. An answer is a basis only
    once its interview is closed."""
    for area in interview.AREAS:
        if area not in answered:
            interview.record(repo, epic, area, f"What about {area}?", f"answer for {area}")
    interview.confirm(repo, epic, by="nu")
    interview.close(repo, epic)


def _closed_with_q01(repo, epic):
    interview.record(repo, epic, "scope", "Where does a refund go?", "Back to the card")
    _close(repo, epic, answered=("scope",))


def test_decide_with_an_interview_answer_as_basis(repo, epic, open_decision, story):
    _closed_with_q01(repo, epic)
    row = _decide(repo, open_decision, f"{epic}#Q01")
    assert (row["status"], row["answer"], row["answered_by"]) == ("resolved", "card", "nu-decision-maker")
    assert row["basis"] == f"{epic}#Q01" and row["reason"].startswith("the owner said")
    assert decisions.open_for(repo, story) == []
    note = memory.read_events(repo, stage="decision", artifact_id=story)[-1]["note"]
    assert open_decision in note and f"{epic}#Q01" in note


def test_decide_on_a_decision_of_the_epic_itself(repo, epic):
    question = decisions.defer(repo, epic, "Refund to the card or as credit?", ["card", "credit"])["id"]
    _closed_with_q01(repo, epic)
    assert _decide(repo, question, f"{epic}#Q01")["status"] == "resolved"


@pytest.mark.parametrize("folder", ["business-context", "architecture-principles"])
def test_decide_with_a_context_file_as_basis(repo, open_decision, folder, git):
    (repo / folder).mkdir()
    (repo / folder / "refunds.md").write_text("# Refunds\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the owner's rule")
    assert _decide(repo, open_decision, f"{folder}/refunds.md")["basis"] == f"{folder}/refunds.md"


def test_a_basis_file_must_be_the_reviewed_version_in_the_base_branch(repo, open_decision, git):
    """DECISIONS.md D-3: an agent could write the rule it then cites."""
    ref = "business-context/refunds.md"
    (repo / "business-context").mkdir()
    (repo / ref).write_text("# Refunds\nAlways the card.\n")
    with pytest.raises(SystemExit, match="not tracked"):
        _decide(repo, open_decision, ref)
    git(repo, "checkout", "-q", "-b", "feature/x")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "an agent's rule")
    with pytest.raises(SystemExit, match="not the same as in the base branch main"):
        _decide(repo, open_decision, ref)
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "feature/x")
    (repo / ref).write_text("# Refunds\nAlways credit.\n")
    with pytest.raises(SystemExit, match="not committed"):
        _decide(repo, open_decision, ref)
    git(repo, "checkout", "-q", "--", ref)
    assert _decide(repo, open_decision, ref)["status"] == "resolved"


@pytest.mark.parametrize("basis,message", [
    ("EP-000000000000#Q01", "not the epic of"),
    ("business-context/nowhere.md", "does not exist"),
    ("docs/notes.md", "not a basis"),
    ("because I think so", "not a basis"),
    ("../../etc/passwd", "not a basis"),
])
def test_decide_refuses_a_basis_that_does_not_exist(repo, open_decision, basis, message):
    with pytest.raises(SystemExit, match=message):
        _decide(repo, open_decision, basis)
    assert decisions.load(repo)[0]["status"] == "open"


def test_decide_refuses_an_answer_that_was_never_given_or_was_replaced(repo, epic, open_decision):
    with pytest.raises(SystemExit, match="no answer Q01"):
        _decide(repo, open_decision, f"{epic}#Q01")
    interview.record(repo, epic, "scope", "Where does a refund go?", "Back to the card")
    interview.record(repo, epic, "scope", "Where does a refund go?", "Store credit", replaces="Q01")
    _close(repo, epic, answered=("scope",))
    with pytest.raises(SystemExit, match="no answer Q01"):
        _decide(repo, open_decision, f"{epic}#Q01")
    assert _decide(repo, open_decision, f"{epic}#Q02", answer="credit")["answer"] == "credit"


def test_decide_refuses_an_answer_of_another_epic(repo, epic, open_decision):
    other = artifacts.new_artifact(repo, "epic", "Add gift cards").id
    _closed_with_q01(repo, other)
    with pytest.raises(SystemExit, match="not the epic of"):
        _decide(repo, open_decision, f"{other}#Q01")
    assert decisions.load(repo)[0]["status"] == "open"


def test_decide_refuses_an_answer_the_human_has_not_confirmed(repo, epic, open_decision):
    interview.record(repo, epic, "scope", "Where does a refund go?", "Back to the card")
    with pytest.raises(SystemExit, match="not closed"):
        _decide(repo, open_decision, f"{epic}#Q01")
    _close(repo, epic, answered=("scope",))
    assert _decide(repo, open_decision, f"{epic}#Q01")["status"] == "resolved"


def test_a_triage_answer_of_a_hotfix_epic_is_no_basis(repo):
    """A hotfix epic's triage answers are recorded by an agent and never read back to a human with
    the passphrase: the decision stays open for a human (DECISIONS.md D-2)."""
    hotfix = artifacts.new_artifact(repo, "epic", "Checkout is down", fields={"Origin": "hotfix"}).id
    question = decisions.defer(repo, _story(repo, hotfix, "async-review"), "Roll back or fix forward?", ["roll back", "fix forward"])["id"]
    interview.record(repo, hotfix, "constraints", "Roll back or fix forward?", "Roll back first")
    with pytest.raises(SystemExit, match="without a human's passphrase"):
        _decide(repo, question, f"{hotfix}#Q01", answer="roll back")
    assert decisions.load(repo)[0]["status"] == "open"


def test_an_answer_confirmed_by_the_reply_count_only_is_no_basis(repo, epic, open_decision, monkeypatch):
    """The confirmation an agent's session makes (the reply count) can be forged; only one a human
    made at a terminal with the passphrase makes the answers a basis."""
    interview.record(repo, epic, "scope", "Where does a refund go?", "Back to the card")
    for area in (a for a in interview.AREAS if a != "scope"):
        interview.record(repo, epic, area, f"What about {area}?", f"answer for {area}")
    monkeypatch.setenv("CLAUDECODE", "1")
    interview.human_turn(repo)
    interview.confirm(repo, epic, by="nu")
    interview.close(repo, epic)
    with pytest.raises(SystemExit, match="without a human's passphrase"):
        _decide(repo, open_decision, f"{epic}#Q01")


def test_decide_refuses_an_answer_of_a_quick_epic(repo):
    """A quick epic has no read-back and no close, so no human confirmed its answers. A session
    could record one at any time; it is not a basis."""
    quick = artifacts.new_artifact(repo, "epic", "Fix the footer year", fields={"Origin": "quick"}).id
    interview.record_fit(repo, quick, dict.fromkeys(interview.FIT_LINES, "yes"), "nu-prd-creator")
    question = decisions.defer(repo, _story(repo, quick, "async-review"), "Two digits or four?", ["two", "four"])["id"]
    interview.record(repo, quick, "scope", "Two digits or four?", "Four")
    with pytest.raises(SystemExit, match="quick epic"):
        _decide(repo, question, f"{quick}#Q01", answer="four")


def test_decide_refuses_a_decision_that_is_not_open(repo, epic, open_decision):
    _closed_with_q01(repo, epic)
    _decide(repo, open_decision, f"{epic}#Q01")
    with pytest.raises(SystemExit, match="already resolved"):
        _decide(repo, open_decision, f"{epic}#Q01", answer="credit")
    with pytest.raises(SystemExit, match="no decision DC-NOPE"):
        _decide(repo, "DC-NOPE", f"{epic}#Q01")


def test_decide_refuses_a_decision_raised_by_route(repo, epic, story):
    _closed_with_q01(repo, epic)
    for _ in range(3):
        result = loop.route_failure(repo, "10-implementation", story, note="tests fail")
    assert result["action"] == "exhausted"
    with pytest.raises(SystemExit, match="stays with a human"):
        _decide(repo, result["decision"], f"{epic}#Q01", answer="retry after a human change")


def test_decide_needs_a_reason_and_a_name(repo, epic, open_decision):
    _closed_with_q01(repo, epic)
    with pytest.raises(SystemExit, match="reason"):
        _decide(repo, open_decision, f"{epic}#Q01", reason=" ")
    with pytest.raises(SystemExit, match="--by"):
        _decide(repo, open_decision, f"{epic}#Q01", by="")


def test_an_agent_can_decide_but_cannot_overturn(repo, epic, open_decision, monkeypatch):
    _closed_with_q01(repo, epic)
    monkeypatch.setenv("CLAUDECODE", "1")
    _decide(repo, open_decision, f"{epic}#Q01")
    with pytest.raises(SystemExit, match="human-only"):
        decisions.resolve(repo, open_decision, "credit", by="nu-developer")


def test_a_human_overturns_an_agent_decision(repo, epic, open_decision, story):
    _closed_with_q01(repo, epic)
    _decide(repo, open_decision, f"{epic}#Q01")
    row = decisions.resolve(repo, open_decision, "credit", by="nu")
    assert (row["answer"], row["answered_by"]) == ("credit", "nu") and row["auth"]
    assert "basis" not in row and row["overturned"]["answer"] == "card"
    note = memory.read_events(repo, stage="decision", artifact_id=story)[-1]["note"]
    assert "overturned" in note and "card" in note and "nu-decision-maker" in note
    # a decision a human answered stays answered
    with pytest.raises(SystemExit, match="already resolved"):
        decisions.resolve(repo, open_decision, "card", by="nu")


def _cli_decide(repo, decision_id, basis, by):
    return cli.main(["--root", str(repo), "decision", "decide", decision_id, "card", "--basis", basis,
                     "--reason", "the owner said so", "--by", by])


def test_the_cli_decides_and_the_list_shows_basis_and_reason(repo, epic, open_decision, capsys):
    _closed_with_q01(repo, epic)
    assert _cli_decide(repo, open_decision, f"{epic}#Q01", "nu-decision-maker") == 0
    capsys.readouterr()
    assert cli.main(["--root", str(repo), "decision", "list", "--all"]) == 0
    out = capsys.readouterr().out
    assert f"basis: {epic}#Q01" in out and "reason: the owner said so" in out and "(nu-decision-maker," in out


def test_the_cli_keeps_its_own_ledger_name(repo, epic, open_decision):
    _closed_with_q01(repo, epic)
    with pytest.raises(SystemExit, match="kept for events the CLI writes"):
        _cli_decide(repo, open_decision, f"{epic}#Q01", floor.AGENT)
    assert decisions.load(repo)[0]["status"] == "open"


def _agent_file(root, name, body):
    (root / "agents").mkdir(exist_ok=True)
    (root / "agents" / f"{name}.md").write_text(f"---\nname: {name}\n---\n\n# {name}\n\n{body}\n")


def test_scan_fails_when_a_second_agent_names_decide(tmp_path):
    from nu_sdlc import scan
    _agent_file(tmp_path, "nu-decision-maker", "Runs `python3 -m nu_sdlc decision decide <DC-id> ...`.")
    _agent_file(tmp_path, "nu-developer", "Defers with `nu-sdlc decision defer`.")
    assert scan.check_decide_ownership(tmp_path) == []
    _agent_file(tmp_path, "nu-developer", "Answers with `nu-sdlc decision  decide` when sure.")
    errs = scan.check_decide_ownership(tmp_path)
    assert len(errs) == 1 and "nu-developer.md" in errs[0] and "nu-decision-maker" in errs[0]


def test_a_principle_the_repo_lacks_is_a_basis_from_the_nu_sdlc_checkout(repo, open_decision):
    """The installed copy is not where the basis is checked: with no repo file, the CLI checks the
    nu-sdlc checkout's own committed file."""
    assert not (repo / "architecture-principles").exists()
    ref = "architecture-principles/agile-standards.md"
    assert _decide(repo, open_decision, ref)["basis"] == ref


def test_the_repos_own_principle_wins_over_the_checkout(repo, open_decision):
    """A repo's own file is the one checked, so an uncommitted one is refused even though the
    nu-sdlc checkout holds a committed file of the same name."""
    ref = "architecture-principles/agile-standards.md"
    (repo / "architecture-principles").mkdir()
    (repo / ref).write_text("# Sizing\nAn agent's rule.\n")
    with pytest.raises(SystemExit, match="not tracked"):
        _decide(repo, open_decision, ref)


def test_the_installed_copy_of_a_principle_is_no_basis(repo, open_decision):
    from nu_sdlc import install
    install.install(repo)
    copy = ".claude/architecture-principles/agile-standards.md"
    assert (repo / copy).is_file()
    with pytest.raises(SystemExit, match="not a basis"):
        _decide(repo, open_decision, copy)
    assert decisions.load(repo)[0]["status"] == "open"
