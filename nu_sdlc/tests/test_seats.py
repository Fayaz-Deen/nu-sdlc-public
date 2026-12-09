"""Seats, not free text: `new review --author/--reviewer` names a seat or an agent of a seat, and a
review is independent only when the two sit in different seats."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, gate, index, loop, scan, status  # noqa: E402
from conftest import older_repository  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def epic_and_story(root):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id}, acs=[("G W T", "shell true")])
    return s


def new_review(root, s, author, reviewer, verdict="pass"):
    return artifacts.new_artifact(root, "review", "r", fields={"Story": s.id, "Author": author,
                                                              "Reviewer": reviewer, "Verdict": verdict})


@pytest.mark.parametrize("author, reviewer", [("Engineering", "QA"), ("engineering", "qa"),
                                              ("nu-backend-engineer", "nu-code-reviewer"), ("Engineering", "nu-security-architect")])
def test_a_seat_or_an_agent_of_a_seat_is_accepted_and_stored_as_given(repo, author, reviewer):
    r = new_review(repo, epic_and_story(repo), author, reviewer)
    assert (r.fields["Author"], r.fields["Reviewer"]) == (author, reviewer)


@pytest.mark.parametrize("author, reviewer", [("eng", "QA"), ("Engineering", "alice"), ("a", "b")])
def test_new_review_refuses_a_name_that_is_no_seat(repo, author, reviewer):
    s = epic_and_story(repo)
    with pytest.raises(SystemExit) as e:
        new_review(repo, s, author, reviewer)
    assert "seat" in str(e.value) and "Engineering" in str(e.value)


def test_two_agents_of_one_seat_are_not_independent(repo):
    older_repository(repo)
    s = epic_and_story(repo)
    new_review(repo, s, "nu-backend-engineer", "nu-frontend-engineer")
    new_review(repo, s, "QA", "nu-code-reviewer")
    artifacts.set_field(s, "Status", "Done")        # an older Done story: the seat rule it was Done under holds
    index.write(repo)
    assert any("Reviewer differs from Author in seat" in p for p in status.problems(repo, s, "Done"))
    errs = gate.run(repo)
    assert sum("same seat" in e for e in errs) == 2, errs
    new_review(repo, s, "Engineering", "QA")
    assert status._review_problems(s, status.reviews_for(repo, s.id), loop.load_seats(repo)) == []


def test_an_old_review_with_free_text_names_still_counts_as_today(repo):
    s = epic_and_story(repo)
    r = new_review(repo, s, "Engineering", "QA")
    r.path.write_text(r.text.replace("Author:** Engineering", "Author:** alice").replace("Reviewer:** QA", "Reviewer:** bob"))
    index.write(repo)
    assert not [e for e in gate.run(repo) if r.id in e]
    assert status._review_problems(s, status.reviews_for(repo, s.id), loop.load_seats(repo)) == []


def test_an_unknown_name_is_its_own_seat(repo):
    seats = loop.load_seats(repo)
    assert loop.seat_key(seats, "alice") != loop.seat_key(seats, "bob")
    assert loop.seat_key(seats, "alice") == loop.seat_key(seats, "alice")
    assert loop.seat_key(seats, "QA") == loop.seat_key(seats, "nu-code-reviewer") == loop.seat_key(seats, "qa")


def test_the_human_signoff_review_still_works(repo, as_human):
    s = epic_and_story(repo)
    r = loop.signoff(repo, s.id, "nu")
    assert r.signoffs() and r.fields["Reviewer"] == "nu"
    index.write(repo)
    assert not [e for e in gate.run(repo) if r.id in e]


def test_an_installed_registry_without_seats_falls_back_to_the_bundled_one(repo):
    (repo / "nu-sdlc" / "stage-registry.json").write_text(json.dumps({"stages": []}))
    assert loop.load_seats(repo)["QA"]
    new_review(repo, epic_and_story(repo), "Engineering", "QA")


def test_the_spec_table_and_the_registry_agree():
    assert scan.check_seat_table(REPO) == []


def test_a_drift_between_the_spec_and_the_registry_is_found(tmp_path):
    contracts = tmp_path / "agents" / "_contracts"
    contracts.mkdir(parents=True)
    shutil.copy(REPO / "agents" / "_contracts" / "AGENT-CONTRACT-SPEC.md", contracts)
    reg = json.loads((REPO / "agents" / "_contracts" / "stage-registry.json").read_text())
    reg["seats"]["QA"] = [a for a in reg["seats"]["QA"] if a != "nu-code-reviewer"]
    (contracts / "stage-registry.json").write_text(json.dumps(reg))
    errs = scan.check_seat_table(tmp_path)
    assert len(errs) == 1 and "QA" in errs[0]
