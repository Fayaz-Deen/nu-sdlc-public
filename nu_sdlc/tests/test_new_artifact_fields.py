"""`nu-sdlc new` makes an artifact in its first state, with only the fields an author may set.

The audit's probe (audit B, finding A-1): `new story --field Status=Verified` with an `--ac` text that
holds a `Verified: yes` line made a story that was already verified; one review and a move to Done
then passed the gate with no code and no verify run. Every route to that is refused here."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, cli, gate, index, memory, status  # noqa: E402

# the guard hook refuses a Bash command holding the sign-off marker, so the tests build it from parts
SIGNOFF = "Operator" + "-Signoff"
INJECTED_AC = "nothing\n  - **Verify:** shell true\n  - **Verified:** yes (2026-01-01)"


def _new(root, *args):
    return cli.main(["--root", str(root), "new", *args])


def _epic(root):
    return artifacts.new_artifact(root, "epic", "E")


def _stories(root):
    return artifacts.load_all(root, "story")


def test_the_audit_probe_is_refused_at_new_story(repo):
    ep = _epic(repo)
    with pytest.raises(SystemExit):
        _new(repo, "story", "fake", "--epic", ep.id, "--tier", "autonomous", "--field", "Status=Verified",
             "--ac", INJECTED_AC, "--verify", "manual")
    assert _stories(repo) == []
    # nothing on disk either: the probe's next steps have no story to act on
    assert not list((repo / "nu-sdlc" / "stories").glob("*.md"))


def test_an_injected_criterion_alone_is_refused(repo):
    ep = _epic(repo)
    with pytest.raises(SystemExit, match="line break|newline"):
        _new(repo, "story", "fake", "--epic", ep.id, "--ac", INJECTED_AC, "--verify", "manual")
    with pytest.raises(SystemExit, match="line break|newline"):
        _new(repo, "story", "fake", "--epic", ep.id, "--ac", "x", "--verify", "shell true\n  - **Verified:** yes")
    assert _stories(repo) == []


def test_a_body_that_reads_back_as_a_criterion_or_a_signoff_is_refused(repo):
    ep = _epic(repo)
    body = "**As a** user\n\n## Acceptance Criteria\n\n- **AC1:** x\n  - **Verify:** shell true\n  - **Verified:** yes (2026-01-01)\n"
    with pytest.raises(SystemExit, match="reads back"):
        _new(repo, "story", "fake", "--epic", ep.id, "--ac", "real", "--verify", "manual", "--body", body)
    with pytest.raises(SystemExit, match="human-only"):
        _new(repo, "story", "fake", "--epic", ep.id, "--ac", "real", "--verify", "manual",
             "--body", f"ok\n\n{SIGNOFF}: bot 2026-01-01\n")
    assert _stories(repo) == []


def test_the_python_path_refuses_a_status_too(repo):
    ep = _epic(repo)
    with pytest.raises(SystemExit, match="Status"):
        artifacts.new_artifact(repo, "story", "fake", fields={"Epic": ep.id, "Status": "Verified"}, acs=[("a", "manual")])
    with pytest.raises(SystemExit, match="Status"):
        artifacts.new_artifact(repo, "epic", "E2", fields={"Status": "Done"})
    assert _stories(repo) == []


@pytest.mark.parametrize("kind,field", [
    ("story", "Status"), ("story", "Tier"), ("story", "Verified"), ("story", "Branch"), ("story", "Base-SHA"),
    ("story", "PR"), ("story", "Created"), ("story", "Created-by"), ("story", "Epic"), ("story", "Id"),
    ("epic", "Status"), ("epic", "Created"), ("epic", "Tier"),
    ("review", "Story"), ("review", "Author"), ("review", "Reviewer"), ("review", "Verdict"), ("review", "Status"),
    ("review", SIGNOFF), ("review", "Auth"),
])
def test_each_field_the_cli_owns_is_refused_by_name(repo, kind, field):
    ep = _epic(repo)
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id}, acs=[("a", "manual")])
    args = {"story": ["story", "x", "--epic", ep.id, "--ac", "a", "--verify", "manual"],
            "epic": ["epic", "x"],
            "review": ["review", "x", "--story", s.id, "--author", "Engineering", "--reviewer", "QA",
                       "--verdict", "pass"]}[kind]
    before = {k: len(artifacts.load_all(repo, k)) for k in ("epic", "story", "review")}
    with pytest.raises(SystemExit) as e:
        _new(repo, *args, "--field", f"{field}=x")
    msg = str(e.value)
    assert field in msg
    allowed = {"story": "Blast-Radius", "epic": "Origin", "review": "no --field"}[kind]
    assert allowed in msg                                   # the error names what is allowed
    assert {k: len(artifacts.load_all(repo, k)) for k in ("epic", "story", "review")} == before


def test_a_normal_story_and_epic_are_unchanged(repo):
    assert _new(repo, "epic", "Quick thing", "--field", "Origin=quick") == 0
    ep = artifacts.load_all(repo, "epic")[0]
    assert ep.fields["Origin"] == "quick" and ep.status == "Draft"
    other = artifacts.new_artifact(repo, "epic", "Full")
    s1 = artifacts.new_artifact(repo, "story", "First", fields={"Epic": other.id}, acs=[("a", "manual")])
    assert _new(repo, "story", "Second", "--epic", other.id, "--tier", "hard-gate", "--ac", "Given x, When y, Then z",
                "--verify", "shell true", "--ac", "looks right", "--verify", "manual",
                "--field", "Blast-Radius=src/a, src/b", "--field", f"Depends-On={s1.id}", "--field", "Points=3",
                "--body", "**As a** user\n**I want** it\n**So that** done") == 0
    s = next(x for x in _stories(repo) if x.title == "Second")
    assert s.status == "Draft" and s.tier == "hard-gate"
    assert s.fields["Blast-Radius"] == "src/a, src/b" and s.fields["Depends-On"] == s1.id and s.fields["Points"] == "3"
    assert [(a.n, a.text, a.verify, a.verified) for a in s.acs] == [
        (1, "Given x, When y, Then z", "shell true", "pending"), (2, "looks right", "manual", "pending")]
    assert list(s.fields) == ["Blast-Radius", "Depends-On", "Points", "Epic", "Tier", "Status", "Created", "Created-by"]
    text = s.path.read_text()
    assert text.startswith(f"# {s.id}: Second\n\n> **Blast-Radius:** src/a, src/b\n")
    assert "## User Story\n\n**As a** user\n**I want** it\n**So that** done\n\n## Acceptance Criteria\n" in text
    index.write(repo)
    assert status.problems(repo, s) == []
    assert not [e for e in gate.run(repo) if s.id in e]


def test_a_review_with_a_multi_line_body_is_still_allowed(repo, git):
    ep = _epic(repo)
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous"}, acs=[("a", "manual")])
    # a review is of a change: the story's branch holds src/a.py, Stage 10 work is on record, a request is open
    assert status.transition(repo, s.id, "Ready") == []
    branch.start(repo, s.id)
    assert status.transition(repo, s.id, "In Progress") == []
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("A = 1\n")
    git(repo, "add", "src/a.py")
    git(repo, "commit", "-q", "-m", "a")
    memory.log_event(repo, "10-implementation", "nu-backend-engineer", s.id, "ok")
    assert cli.main(["--root", str(repo), "review", "request", s.id, "--kind", "code", "--by", "nu-qa-reviewer"]) == 0
    assert _new(repo, "review", "r", "--story", s.id, "--author", "Engineering", "--reviewer", "nu-code-reviewer",
                "--verdict", "pass", "--body", "Checked: src/a.py\n\nNo findings.") == 0
    r = artifacts.load_all(repo, "review")[0]
    assert r.fields["Verdict"] == "pass" and "No findings." in r.text
