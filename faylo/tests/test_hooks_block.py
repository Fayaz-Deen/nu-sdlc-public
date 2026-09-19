import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from faylo._hooks import block_handwritten_state as h  # noqa: E402

STORY = "/w/product/faylo-sdlc/stories/US-ABCDEFGHIJKL-do-thing.md"
CONV_REPO_AGENT = "/Users/x/faylo-sdlc/agents/faylo-architect.md"     # repo is *named* faylo-sdlc; not a state root


def bash(cmd):
    return h.decide({"tool_name": "Bash", "tool_input": {"command": cmd}})


def edit(path, new):
    return h.decide({"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": "x", "new_string": new}})


def write(path, content):
    return h.decide({"tool_name": "Write", "tool_input": {"file_path": path, "content": content}})


# ---- Bash ----

@pytest.mark.parametrize("cmd", [
    'echo "> **Status:** Done" >> ' + STORY,
    "printf 'Verified: yes' > out.md",
    "sed -i 's/Status: Draft/Status: Done/' " + STORY,
    "echo 'Operator-Signoff: me 2026-01-01' | tee -a review.md",
    "perl -pi -e 's/Status:.*/Status: Done/' " + STORY,
    'cat > US.md <<EOF\n# US-ABCDEFGHIJKL: hand made\n> **Status:** Draft\nEOF',
])
def test_bash_write_of_protected_line_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "rule 1" in reason


@pytest.mark.parametrize("cmd", [
    "grep -n Status: " + STORY,
    "cat " + STORY,
    'echo "Status: just printing, no redirection"',
    "python3 -m faylo transition US-ABCDEFGHIJKL Ready",
    "python -m faylo verify run US-ABCDEFGHIJKL",
    "python3 -m faylo new review 'r' --story US-ABCDEFGHIJKL --author a --reviewer b --verdict pass",
    "ls -la 2>/dev/null",                     # 2> is not a write of anything protected
    "git commit -m 'US-ABCDEFGHIJKL: implement thing'",
    "echo hello > notes.txt",                # write, but nothing protected
])
def test_bash_reads_cli_and_unrelated_writes_allowed(cmd):
    assert bash(cmd) == (0, "")


# ---- Edit / Write / MultiEdit ----

def test_edit_status_in_story_blocked():
    rc, reason = edit(STORY, "> **Status:** Done")
    assert rc == 2 and "rule 1" in reason


def test_edit_verified_in_story_blocked():
    assert edit(STORY, "  - **Verified:** yes (2026-01-01)")[0] == 2


def test_edit_body_and_verify_line_in_story_allowed():
    assert edit(STORY, "**As a** user\n**I want** thing") == (0, "")
    assert edit(STORY, "  - **Verify:** shell npm test") == (0, "")   # author-written by design


def test_edit_tier_in_story_allowed():
    assert edit(STORY, "> **Tier:** hard-gate") == (0, "")            # AGENTS.md rule 2: architect sets it


def test_write_whole_artifact_blocked_by_id_header():
    rc, _ = write(STORY, "# US-ABCDEFGHIJKL: hand made\n\n> **Tier:** autonomous\n")
    assert rc == 2


@pytest.mark.parametrize("path", [
    "/w/product/faylo-sdlc/INDEX.md",
    "/w/product/faylo-sdlc/config.json",
    "/w/product/faylo-sdlc/decisions.jsonl",
    "/w/product/faylo-sdlc/.ledger/events.jsonl",
    "/w/product/faylo-sdlc/.ledger/tier-ledger.json",
])
def test_cli_owned_files_blocked_for_any_content(path):
    rc, reason = edit(path, "harmless")
    assert rc == 2 and "owned by the faylo CLI" in reason


def test_multiedit_checks_every_edit():
    payload = {"tool_name": "MultiEdit", "tool_input": {"file_path": STORY, "edits": [
        {"old_string": "a", "new_string": "body text"},
        {"old_string": "b", "new_string": "Operator-Signoff: agent 2026-01-01"},
    ]}}
    assert h.decide(payload)[0] == 2


def test_outside_state_root_never_blocked():
    assert edit(CONV_REPO_AGENT, "> **Status:** example in docs") == (0, "")
    assert write("/w/product/src/app.py", "Status: irrelevant") == (0, "")
    assert edit("/w/product/faylo-sdlc/README.md", "Status: x") == (0, "")   # under the dir but not an artifact/cli file


def test_unknown_tool_and_bad_payload_fail_open():
    assert h.decide({"tool_name": "Read", "tool_input": {"file_path": STORY}}) == (0, "")
    assert h.decide({"tool_name": "Edit", "tool_input": "not a dict"}) == (0, "")
    assert h.decide({}) == (0, "")


def test_main_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": "Edit", "tool_input": {"file_path": STORY, "new_string": "> **Status:** Done"}})))
    assert h.main() == 2
    assert "rule 1" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO("garbage"))
    assert h.main() == 0
