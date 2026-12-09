"""The guard reads an Edit, MultiEdit or Write of a state file as the file it leaves: a protected
line that differs afterwards is refused, however small the edit's own text is. The audit of
2026-12-09 changed a status with an edit of the value alone (`:** Draft` to `:** Done`)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as h  # noqa: E402


@pytest.fixture
def story(repo):
    ep = artifacts.new_artifact(repo, "epic", "E")
    return artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "async-review",
                                                                "Blast-Radius": "src/a.py"},
                                  acs=[("it works", "shell true")], body="**As a** user\n**I want** it\n**So that** it works")


def edit(repo, path, old, new, **more):
    return h.decide({"tool_name": "Edit", "cwd": str(repo),
                     "tool_input": {"file_path": str(path), "old_string": old, "new_string": new, **more}})


@pytest.mark.parametrize("old,new,reason", [
    (":** Draft", ":** Done", h.R_RULE_1),                      # the status, by its value alone
    ("pending", "yes (2026-12-09)", h.R_RULE_1),                # a criterion's Verified line
    ("src/a.py", "src/", h.R_DELIVERY),                         # the Blast-Radius
    ("async-review", "autonomous", h.R_TIER),                   # a looser tier
])
def test_an_edit_of_the_value_alone_is_refused(repo, story, old, new, reason):
    assert edit(repo, story.path, old, new) == (2, reason)


@pytest.mark.parametrize("old,new", [
    ("**I want** it", "**I want** it now"),                     # the body
    ("shell true", "shell python3 -m pytest -q"),               # a Verify line is the author's
    ("async-review", "hard-gate"),                              # a tier may tighten by hand
    ("it works", "it works every time"),                        # a criterion's text
])
def test_an_edit_that_leaves_the_protected_lines_alone_passes(repo, story, old, new):
    assert edit(repo, story.path, old, new) == (0, "")


def test_replace_all_is_read_as_replace_all(repo, story):
    story.path.write_text(story.path.read_text() + "\nnote: Draft\n")
    assert edit(repo, story.path, "Draft", "Done", replace_all=True)[0] == 2


def test_a_multi_edit_is_read_as_the_file_it_leaves(repo, story):
    rc, why = h.decide({"tool_name": "MultiEdit", "cwd": str(repo), "tool_input": {
        "file_path": str(story.path),
        "edits": [{"old_string": "**I want** it", "new_string": "**I want** more"},
                  {"old_string": ":** Draft", "new_string": ":** Verified"}]}})
    assert (rc, why) == (2, h.R_RULE_1)


def test_a_write_that_drops_the_header_lines_is_refused(repo, story):
    rc, _ = h.decide({"tool_name": "Write", "cwd": str(repo),
                      "tool_input": {"file_path": str(story.path), "content": "a body and nothing else\n"}})
    assert rc == 2


def test_a_relative_path_is_read_from_the_working_folder(repo, story):
    rel = str(story.path.relative_to(repo))
    assert edit(repo, rel, ":** Draft", ":** Done")[0] == 2


def test_a_review_verdict_is_not_changed_by_its_value_alone(repo, story):
    r = repo / "nu-sdlc" / "reviews" / "RV-0000000000AA-code.md"
    r.write_text(f"# RV-0000000000AA: code\n\n> **Story:** {story.id}\n> **Author:** nu-backend-engineer\n"
                 "> **Reviewer:** nu-code-reviewer\n> **Verdict:** fail\n\n## Findings\n\nbroken\n")
    assert edit(repo, r, ":** fail", ":** pass") == (2, h.R_REVIEW_FIELD)
    assert edit(repo, r, "broken", "broken in two places") == (0, "")


def test_a_file_that_is_not_there_is_judged_by_the_text_rules_as_before(repo):
    missing = repo / "nu-sdlc" / "stories" / "US-0000000000ZZ-x.md"
    assert edit(repo, missing, "a", "b") == (0, "")
    assert edit(repo, missing, "> **Status:** Draft", "> **Status:** Done")[0] == 2
