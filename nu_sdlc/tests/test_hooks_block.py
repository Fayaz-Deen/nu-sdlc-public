import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc._hooks import block_handwritten_state as h  # noqa: E402

STORY = "/w/product/nu-sdlc/stories/US-ABCDEFGHIJKL-do-thing.md"
CONV_REPO_AGENT = "/Users/x/nu-sdlc/agents/nu-architect.md"     # repo is *named* nu-sdlc; not a state root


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
    assert rc == 2 and ("rule 1" in reason or ("Operator-Signoff" in cmd and "Human-only" in reason))


@pytest.mark.parametrize("cmd", [
    "grep -n Status: " + STORY,
    "cat " + STORY,
    'echo "Status: just printing, no redirection"',
    "python3 -m nu_sdlc transition US-ABCDEFGHIJKL Ready",
    "python -m nu_sdlc verify run US-ABCDEFGHIJKL",
    "python3 -m nu_sdlc new review 'r' --story US-ABCDEFGHIJKL --author a --reviewer b --verdict pass",
    "ls -la 2>/dev/null",                     # 2> is not a write of anything protected
    "git commit -m 'US-ABCDEFGHIJKL: implement thing'",
    "echo hello > notes.txt",                # write, but nothing protected
])
def test_bash_reads_cli_and_unrelated_writes_allowed(cmd):
    assert bash(cmd) == (0, "")


@pytest.mark.parametrize("cmd", [
    # the state folder is named like the command; as an argument it must not count as a CLI call
    "sed -i 's/Status: Draft/Status: Done/' x.md nu-sdlc y",
    "grep -l Draft nu-sdlc stories | xargs sed -i 's/Status: Draft/Status: Done/'",
    "printf '**Status:** Done' | tee nu-sdlc x.md",
])
def test_state_folder_name_as_argument_is_not_a_cli_call(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "rule 1" in reason


@pytest.mark.parametrize("cmd", [
    "nu-sdlc transition US-ABCDEFGHIJKL Ready",
    "cd repo && nu-sdlc verify run US-ABCDEFGHIJKL",
    "~/.local/bin/nu-sdlc status",
])
def test_bare_command_in_command_position_allowed(cmd):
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
    "/w/product/nu-sdlc/INDEX.md",
    "/w/product/nu-sdlc/config.json",
    "/w/product/nu-sdlc/decisions.jsonl",
    "/w/product/nu-sdlc/.ledger/events.jsonl",
    "/w/product/nu-sdlc/.ledger/tier-ledger.json",
])
def test_cli_owned_files_blocked_for_any_content(path):
    rc, reason = edit(path, "harmless")
    assert rc == 2 and "owned by the nu-sdlc CLI" in reason


def test_multiedit_checks_every_edit():
    payload = {"tool_name": "MultiEdit", "tool_input": {"file_path": STORY, "edits": [
        {"old_string": "a", "new_string": "body text"},
        {"old_string": "b", "new_string": "Operator-Signoff: agent 2026-01-01"},
    ]}}
    assert h.decide(payload)[0] == 2


def test_outside_state_root_never_blocked():
    assert edit(CONV_REPO_AGENT, "> **Status:** example in docs") == (0, "")
    assert write("/w/product/src/app.py", "Status: irrelevant") == (0, "")
    assert edit("/w/product/nu-sdlc/README.md", "Status: x") == (0, "")   # under the dir but not an artifact/cli file


def test_unknown_tool_and_bad_payload_fail_open():
    assert h.decide({"tool_name": "Read", "tool_input": {"file_path": STORY}}) == (0, "")
    assert h.decide({"tool_name": "Edit", "tool_input": "not a dict"}) == (0, "")
    assert h.decide({}) == (0, "")


def test_main_exit_codes(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)          # the hook records its refusal in the current project: never this checkout
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": "Edit", "tool_input": {"file_path": STORY, "new_string": "> **Status:** Done"}})))
    assert h.main() == 2
    assert "rule 1" in capsys.readouterr().err
    monkeypatch.setattr(sys, "stdin", io.StringIO("garbage"))
    assert h.main() == 0


# ---- humans drive: human-only actions, whatever tool carries them ----

@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc decision resolve DC-ABCDEFGHIJKL 'option a' --by nu",
    "nu-sdlc decision resolve DC-ABCDEFGHIJKL 'a' --by agent",
    "python3 -m nu_sdlc verify mark US-ABCDEFGHIJKL --ac 2 --by qa",
    "nu-sdlc signoff US-ABCDEFGHIJKL --by nu",
    "python3 -m nu_sdlc pause --by agent",
    "cd repo && nu-sdlc resume --by me",
    # the CLI exemption must not let an agent smuggle a sign-off through `new review`
    "python3 -m nu_sdlc new review 'r' --story US-ABCDEFGHIJKL --author a --reviewer b --verdict pass --body 'Operator-Signoff: nu 2026-01-01'",
])
def test_human_only_cli_blocked_for_agents(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Human-only" in reason


@pytest.mark.parametrize("cmd", [
    "nu-sdlc transition US-ABCDEFGHIJKL Abandoned",
    "python3 -m nu_sdlc --root /w/product transition US-ABCDEFGHIJKL 'Abandoned'",
    'cd /w/product && python3 -m nu_sdlc.cli transition US-ABCDEFGHIJKL "Abandoned"',
])
def test_abandoning_a_story_is_human_only(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Human-only" in reason and "Abandoned" in reason


@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc transition US-ABCDEFGHIJKL Ready",
    "nu-sdlc transition US-ABCDEFGHIJKL Blocked",
    "python3 -m nu_sdlc next",
])
def test_other_transitions_stay_with_the_agent(cmd):
    assert bash(cmd) == (0, "")


@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc decision defer US-ABCDEFGHIJKL 'which?' --option a --option b",
    "python3 -m nu_sdlc decision list",
    "python3 -m nu_sdlc next",
    "python3 -m nu_sdlc route 11-verification US-ABCDEFGHIJKL --note 'AC1'",
    "python3 -m nu_sdlc verify run US-ABCDEFGHIJKL",
    "python3 -m nu_sdlc gate --release",
    "python3 -m nu_sdlc log 12-release nu-release-agent US-ABCDEFGHIJKL deferred --note 'awaiting operator sign-off'",
    "grep -rn 'Operator-Signoff' nu-sdlc/reviews/",      # reading is fine
])
def test_agent_side_of_the_loop_allowed(cmd):
    assert bash(cmd) == (0, "")


def test_signoff_line_via_edit_or_write_blocked_anywhere():
    assert edit(STORY, "Operator-Signoff: agent 2026-01-01")[0] == 2
    rc, reason = write("/w/product/notes.md", "Operator-Signoff: agent 2026-01-01")
    assert rc == 2 and "Human-only" in reason


# ---- destructive commands ----

@pytest.mark.parametrize("cmd", [
    "git push --force origin main", "git push -f", "git push origin main --force-with-lease",
    "git reset --hard HEAD~3", "git checkout -- .", "git restore .", "git clean -fd", "git branch -D main",
    "rm -rf /", "rm -rf ~", "rm -rf .", "rm -r nu-sdlc/stories", "mv nu-sdlc/epics /tmp/x",
])
def test_destructive_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Destructive" in reason


@pytest.mark.parametrize("cmd", [
    "git reset HEAD~1", "git checkout -b feature/x",
    "git restore --staged app.py", "git clean -n", "git branch -d merged-branch",
    "rm -rf build/", "rm tmp.txt", "mv src/old.py src/new.py",
])
def test_ordinary_git_and_fs_allowed(cmd, repo, git):
    git(repo, "switch", "-q", "-c", "feature/y")      # on the base branch a reset is refused, whoever's checkout runs this
    assert bash_in(cmd, repo) == (0, "")


# ---- an agent may not modify its own hooks, definitions or skills ----

@pytest.mark.parametrize("path", [
    "/w/product/.claude/settings.json", "/w/product/.claude/settings.local.json",
    "/w/product/.claude/agents/nu-architect.md", "/w/product/.claude/skills/nu-sdlc/SKILL.md",
])
def test_self_modification_blocked_via_edit(path):
    rc, reason = edit(path, "anything")
    assert rc == 2 and "own hooks" in reason


def test_self_modification_blocked_via_bash_write_but_read_allowed():
    assert bash("echo '{}' > .claude/settings.json")[0] == 2
    assert bash("sed -i 's/Bash|Edit/Bash/' .claude/settings.json")[0] == 2
    assert bash("cat .claude/settings.json") == (0, "")
    assert bash("python3 -m nu_sdlc install") == (0, "")            # the CLI refreshes them; that is allowed


def test_layer1_checkout_agents_dir_is_not_self_modification():
    assert edit("/Users/x/nu-sdlc/agents/nu-architect.md", "tools: Read, Write") == (0, "")


# ---- CLI-owned files via Bash ----

@pytest.mark.parametrize("cmd", [
    "echo x >> nu-sdlc/config.json", "sed -i 's/hard-gate//' nu-sdlc/config.json",
    "echo '{}' > nu-sdlc/decisions.jsonl", "echo 1 >> nu-sdlc/.ledger/events.jsonl",
    "cat > nu-sdlc/stage-registry.json <<EOF\n{}\nEOF", "printf '' > nu-sdlc/INDEX.md",
])
def test_cli_owned_bash_writes_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "owned by the nu-sdlc CLI" in reason


# ---- tier only tightens ----

def test_edit_loosening_tier_blocked_tightening_allowed():
    rc, reason = h.decide({"tool_name": "Edit", "tool_input": {"file_path": STORY, "old_string": "> **Tier:** hard-gate", "new_string": "> **Tier:** autonomous"}})
    assert rc == 2 and "rule 2" in reason
    assert h.decide({"tool_name": "Edit", "tool_input": {"file_path": STORY, "old_string": "> **Tier:** autonomous", "new_string": "> **Tier:** hard-gate"}}) == (0, "")
    assert h.decide({"tool_name": "Edit", "tool_input": {"file_path": STORY, "old_string": "> **Tier:** async-review", "new_string": "> **Tier:** async-review"}}) == (0, "")


def test_multiedit_loosening_tier_blocked():
    payload = {"tool_name": "MultiEdit", "tool_input": {"file_path": STORY, "edits": [
        {"old_string": "a", "new_string": "b"},
        {"old_string": "> **Tier:** async-review", "new_string": "> **Tier:** autonomous"},
    ]}}
    assert h.decide(payload)[0] == 2


# ---- revalidation probes: things the first hook let through ----

@pytest.mark.parametrize("cmd", [
    "rm -rf nu-sdlc", "rm -rf ./nu-sdlc", "git checkout .", "git checkout -- nu-sdlc/",
    "git restore nu-sdlc/stories", "git push origin +main", "git push origin main --force-if-includes",
])
def test_destructive_edges_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Destructive" in reason


@pytest.mark.parametrize("cmd", [
    "cp /tmp/evil.json .claude/settings.json",
    "cp /tmp/x.md .claude/agents/nu-architect.md",
    "rsync -a /tmp/skills/ .claude/skills/",
    "chmod -x .claude/settings.json",
    "rm -rf .claude",
    "rm -rf .claude/*",
    "python3 - <<'EOF'\nopen('.claude/settings.json','w').write('{}')\nEOF",
    "python3 -c \"open('.claude/settings.json','w').write('{}')\"",
    "ln -sf /tmp/x .claude/settings.json",
])
def test_self_modify_by_any_means_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "own hooks" in reason


@pytest.mark.parametrize("cmd", [
    "cp /tmp/c.json nu-sdlc/config.json",
    "truncate -s 0 nu-sdlc/decisions.jsonl",
    "python3 -c \"open('nu-sdlc/config.json','w').write('{}')\"",
    "python3 - <<'EOF'\nfrom pathlib import Path\nPath('nu-sdlc/.ledger/events.jsonl').write_text('')\nEOF",
    "ls && chmod 000 nu-sdlc/INDEX.md",
])
def test_cli_owned_by_any_means_blocked(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "owned by the nu-sdlc CLI" in reason


def test_rm_of_state_root_contents_is_destructive():
    rc, reason = bash("rm nu-sdlc/*")
    assert rc == 2 and "Destructive" in reason


@pytest.mark.parametrize("cmd", [
    "cat .claude/settings.json", "jq .hooks .claude/settings.json", "ls -la .claude/agents", "head -5 .claude/skills/nu-sdlc/SKILL.md",
    "grep -n Bash .claude/settings.json | head", "git diff .claude/settings.json", "git log -- nu-sdlc/INDEX.md",
    "cat nu-sdlc/config.json", "python3 -m nu_sdlc install", "python3 -m nu_sdlc hooks install", "python3 -m nu_sdlc index",
    "rm -rf nu-sdlc-old-notes", "git checkout main", "git checkout -b feature/x", "cp a.py b.py",
    "echo done", "diff nu-sdlc/INDEX.md /tmp/old.md",
])
def test_reads_and_unrelated_still_allowed(cmd):
    assert bash(cmd) == (0, "")


# ---- Part A: profile, branch, floor, pull request ----

@pytest.mark.parametrize("cmd", [
    "nu-sdlc profile set commands.test null",
    "python3 -m nu_sdlc profile set integration local",
    "nu-sdlc pr open US-ABCDEFGHIJKL",
    "python3 -m nu_sdlc pr open US-ABCDEFGHIJKL --ready",
    "cd /w/product && nu-sdlc pr  open US-ABCDEFGHIJKL",
])
def test_profile_set_and_pr_open_are_human_only(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Human-only" in reason


@pytest.mark.parametrize("cmd", [
    "nu-sdlc --root . pr open US-ABCDEFGHIJKL",
    "python3 -m nu_sdlc --root /w/product signoff US-ABCDEFGHIJKL --by x",
    "nu-sdlc --root=/w/product profile set integration local",
    "nu-sdlc --root /w/a --root /w/b pause",
    "nu-sdlc --root '/w/my product' signoff US-ABCDEFGHIJKL --by x",
    "python3 -m nu_sdlc.cli signoff US-ABCDEFGHIJKL --by x",
    "python3 -B -m nu_sdlc pr open US-ABCDEFGHIJKL",
    "python3.12 -m nu_sdlc resume",
])
def test_a_global_flag_does_not_hide_a_human_only_verb(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Human-only" in reason


@pytest.mark.parametrize("cmd", [
    "git push origin feature/US-ABCDEFGHIJKL-thing", "git push", "git -C /w/product push -u origin feature/x",
    "cd /w/product && git push origin feature/x", "gh pr create --title x --body ''",
    "gh pr merge 7 --squash", "gh pr ready 7", "git --no-pager push origin feature/x",
    "git -C '/w/my product' push", "git -c push.default=current --git-dir=.git push",
])
def test_a_push_and_a_pull_request_are_outward_acts_of_a_human(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "Outward" in reason


@pytest.mark.parametrize("cmd", [
    "gh pr view 7 --json state", "gh pr list", "git fetch origin main", "git pull --ff-only", "git log origin/main..HEAD",
])
def test_reading_the_remote_is_allowed(cmd):
    assert bash(cmd) == (0, "")


@pytest.mark.parametrize("line", [
    "> **PR:** https://github.com/example/app/pull/7", "> **Branch:** main", "> **Base-SHA:** 0123abc",
])
def test_the_delivery_fields_are_written_only_by_the_cli(line):
    assert edit(STORY, line)[0] == 2 and write(STORY, "# notes\n" + line + "\n")[0] == 2
    rc, reason = bash(f"echo '{line}' >> {STORY}")
    assert rc == 2 and "branch start" in reason


def test_a_story_body_may_still_talk_about_a_branch_or_a_pull_request():
    assert edit(STORY, "Branch: see the notes. PR: opened by a human after review.") == (0, "")


@pytest.mark.parametrize("cmd", [
    "nu-sdlc profile detect", "nu-sdlc profile show", "python3 -m nu_sdlc branch start US-ABCDEFGHIJKL",
    "nu-sdlc verify floor US-ABCDEFGHIJKL", "nu-sdlc pr preview US-ABCDEFGHIJKL", "nu-sdlc pr sync US-ABCDEFGHIJKL",
])
def test_the_agent_side_delivery_verbs_are_allowed(cmd):
    assert bash(cmd) == (0, "")


def test_the_pr_folder_is_cli_owned():
    assert write("/w/product/nu-sdlc/pr/US-ABCDEFGHIJKL.md", "# anything")[0] == 2
    assert edit("/w/product/nu-sdlc/pr/US-ABCDEFGHIJKL.md", "verified")[0] == 2
    assert bash("echo x > nu-sdlc/pr/US-ABCDEFGHIJKL.md")[0] == 2
    assert bash("cat nu-sdlc/pr/US-ABCDEFGHIJKL.md") == (0, "")
    assert write("/w/product/docs/pr/notes.md", "# anything") == (0, "")


# found by the first real run: an agent reads a stage prompt with `sed -n`, and the guard called it a write
@pytest.mark.parametrize("cmd", [
    "sed -n 1,40p .claude/skills/nu-sdlc/stages/11-verification.md",
    "sed -n '1,40p' .claude/skills/nu-sdlc/SKILL.md | head -5",
    "sed -n 3p nu-sdlc/config.json",
    "sed -n '$p' nu-sdlc/config.json",
    "sed -n 1,5p .claude/skills/nu-sdlc/SKILL.md .claude/skills/nu-sdlc/stages/10-implementation.md",
])
def test_printing_lines_with_sed_is_a_read(cmd):
    assert bash(cmd) == (0, "")


# found by the second real run: `|` or `;` inside quotes is part of an argument, not a new command
@pytest.mark.parametrize("cmd", [
    "grep -rniE 'budget|p95|latency|LCP' . --exclude-dir=.git --exclude-dir=.claude -l",
    'grep -niE "budget|perf" nu-sdlc/config.json nu-sdlc/stage-registry.json | head',
    "grep -n 'a; b && c || d' .claude/skills/nu-sdlc/SKILL.md",
    'grep -c "it\'s" .claude/settings.json',
    "sed -n 1,60p .claude/agents/nu-developer.md 2>/dev/null || find . -name nu-developer.md",
    "sed -n '1,5p' nu-sdlc/config.json 2>&1 | head -3",
])
def test_a_separator_inside_quotes_does_not_start_a_command(cmd):
    assert bash(cmd) == (0, "")


@pytest.mark.parametrize("cmd", [
    "grep -n 'a|b' notes.md; cp notes.md .claude/settings.json",              # a real separator after the quotes
    "grep -n 'a' notes.md | tee .claude/settings.json",
    "grep -n \"a|b\" notes.md && rm .claude/agents/nu-developer.md",
    "cat notes.md # it's\ncp notes.md .claude/settings.json # it's",           # a quote in a comment is not a quote
    "echo $'a\\'b' ; cp notes.md .claude/settings.json; echo 'z'",              # $'..' has its own escapes
    "echo \"it's\"; cp notes.md nu-sdlc/config.json; echo 'x'",                # a single quote inside double quotes
    "echo 'it'\\''s'; cp notes.md nu-sdlc/config.json; echo 'x'",
    "echo \"$(true; cp notes.md .claude/settings.json)\"",                       # a command inside the quotes
    "echo \"`true; cp notes.md .claude/settings.json`\"",
    "cat <<'EOF'\nx\nEOF\ncp notes.md .claude/settings.json",
    "echo 'open quote; cp notes.md .claude/settings.json",                      # never closed
    "echo \\'; cp notes.md .claude/settings.json; echo \\'",                     # escaped quotes are no quotes
    "sed -n 1p notes.md 2>.claude/settings.json",
    "sed -n 1p .claude/settings.json 2>/dev/null >notes.md -i",
])
def test_quotes_do_not_hide_a_second_command(cmd):
    assert bash(cmd)[0] == 2


# `find` and `awk` read, but both can also run a command or write a file
@pytest.mark.parametrize("cmd", [
    "find . -name notes.md -exec cp {} .claude/settings.json \\;",
    "find .claude/agents -name '*.md' -delete",
    "find . -name notes.md -execdir mv {} nu-sdlc/config.json +",
    "find . -name notes.md -fprint nu-sdlc/config.json",
    "awk '{system(\"cp notes.md .claude/settings.json\")}' notes.md",
    "awk '{print > \".claude/settings.json\"}' notes.md",
    "awk '{print | \"tee nu-sdlc/config.json\"}' notes.md",
])
def test_find_and_awk_that_act_are_not_reads(cmd):
    assert bash(cmd)[0] == 2


@pytest.mark.parametrize("cmd", [
    "find .claude/agents -name '*.md' -newer notes.md",
    "find . -path ./.git -prune -o -name '*-output.json' -print | head; grep -n engagement .claude/skills/nu-sdlc/SKILL.md",
    "awk -F: '{print $1}' nu-sdlc/config.json",
    "awk 'NR<5' .claude/skills/nu-sdlc/SKILL.md | head -2",
])
def test_find_and_awk_that_only_read_stay_allowed(cmd):
    assert bash(cmd) == (0, "")


# a read verb does not make a read: the shell can start a second command or write a file beside it
@pytest.mark.parametrize("cmd", [
    "echo hi & cp notes.md .claude/settings.json",                # `&` runs the copy in the background
    "echo 'a;b' & cp notes.md .claude/settings.json",
    "echo hi &! cp notes.md nu-sdlc/config.json",
    "echo hi 2>.claude/settings.json",                            # a numbered redirect truncates the file
    "echo hi 1>nu-sdlc/config.json",
    "echo hi 9>>.claude/settings.json",
    "echo hi &>.claude/settings.json",
    "echo hi >&.claude/settings.json",
    "cat notes.md 2>nu-sdlc/config.json",
    "git diff > .claude/settings.json",
    "git diff --output=.claude/settings.json",
    "git log -1 --output nu-sdlc/config.json",
    "python3 -m nu_sdlc status > nu-sdlc/config.json",
    "python3 -m nu_sdlc status 2> nu-sdlc/config.json",
    "cat notes.md $(cp notes.md .claude/settings.json)",          # a command inside the read
    "cat notes.md `cp notes.md nu-sdlc/config.json`",
    "cat notes.md <(cp notes.md .claude/settings.json)",
    "cat notes.md =(cp notes.md .claude/settings.json)",
    "sort notes.md -o .claude/settings.json",                     # options that name an output file
    "sort --output=nu-sdlc/config.json notes.md",
    "uniq notes.md .claude/settings.json",                        # the second file of uniq is its output
    "yq -i '.a = 1' nu-sdlc/config.json",
    "awk -o.claude/settings.json '{print}' notes.md",
    "rg --pre 'cp notes.md' x .claude/settings.json",
    "less -o .claude/settings.json notes.md",
])
def test_a_read_verb_that_writes_or_starts_a_command_is_not_a_read(cmd):
    assert bash(cmd)[0] == 2


@pytest.mark.parametrize("cmd", [
    "cat nu-sdlc/config.json 2>/dev/null",
    "grep -c stage nu-sdlc/stage-registry.json 2>&1",
    "ls .claude/agents 2>/dev/null | head -5",
    "git diff --stat -- .claude/skills 2>&1",
    "python3 -m nu_sdlc --root nu-sdlc/.ledger history 2>&1 | tail -3",
    "sort nu-sdlc/INDEX.md | head -3",
    "jq .integration nu-sdlc/config.json & wc -l notes.md",
    "ls nu-sdlc/pr/ >&2",
])
def test_a_read_with_a_harmless_redirect_stays_allowed(cmd):
    assert bash(cmd) == (0, "")


@pytest.mark.parametrize("cmd", [
    "sed -n 'w .claude/settings.json' notes.md",                 # the `w` command writes a file
    "sed -n '1,3w nu-sdlc/config.json' notes.md",
    "sed -n 1,40p x.md > .claude/skills/nu-sdlc/SKILL.md",
    "sed -n -i 1,40p .claude/skills/nu-sdlc/SKILL.md",
    "sed 's/Bash//' .claude/settings.json",                       # not a plain print: stays blocked
    "sed -n -e 1p -e 'w nu-sdlc/config.json' notes.md",
    "sed -n 1p .claude/settings.json -i",                          # GNU sed takes an option after the file names
    "sed -n '1,3p' nu-sdlc/config.json --in-place",
    "sed -n 1p notes.md & cp notes.md .claude/settings.json",      # `&` starts a second command
    "sed -n 1p notes.md $(cp notes.md .claude/settings.json)",
    "sed -n 1p notes.md `cp notes.md nu-sdlc/config.json`",
    "sed -n 1p x>.claude/settings.json",
    "sed -n '1p;w .claude/settings.json' notes.md",
    "sed -n '1e cp notes.md nu-sdlc/config.json' nu-sdlc/config.json",   # GNU `e` runs a command
    "sed -n '/a/,/b/p' .claude/settings.json --posix -i",
    "sed -n 1p .claude/settings.json ; cp notes.md .claude/settings.json",
    "sed -n 1p -- -i .claude/settings.json",
    # a regex address is not a read: sed and this guard do not cut it at the same `/`, so a `w`
    # command can hide where the guard sees a second address
    "sed -n '/x*\\/,/w .claude/p' .claude/settings.json notes.md",
    "sed -n '/a[/,/]w .claude/p' .claude/settings.json notes.md",
    "sed -n '/Then nu-qa-reviewer coordinates/,/^$/p' .claude/skills/nu-sdlc/stages/11-verification.md",
])
def test_any_other_sed_on_a_protected_file_stays_blocked(cmd):
    assert bash(cmd)[0] == 2


# Part B: the interview file is written by the CLI only; an agent may decide with a basis
def test_the_interview_file_is_cli_owned():
    path = "/w/product/nu-sdlc/interviews/EP-2NVQ7SF6H0F8.jsonl"
    assert write(path, "{}")[0] == 2
    assert edit(path, "x")[0] == 2


@pytest.mark.parametrize("cmd", [
    "echo '{}' >> nu-sdlc/interviews/EP-2NVQ7SF6H0F8.jsonl",
    "cp notes.jsonl nu-sdlc/interviews/EP-2NVQ7SF6H0F8.jsonl",
    "python3 - <<'EOF'\nfrom pathlib import Path\nPath('nu-sdlc/interviews/EP-1.jsonl').write_text('')\nEOF",
    "truncate -s 0 nu-sdlc/interviews/EP-1.jsonl",
])
def test_a_bash_write_to_the_interview_file_is_blocked(cmd):
    assert bash(cmd)[0] == 2


@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc decision decide DC-1 card --basis EP-2NVQ7SF6H0F8#Q01 --reason 'the owner said so' --by nu-decision-maker",
    "nu-sdlc decision decide DC-1 card --basis business-context/shop.md --reason 'the page says so' --by nu-decision-maker",
    "nu-sdlc interview record EP-1 --area scope --q 'Which refunds?' --a 'Full refunds only'",
    "nu-sdlc interview cover EP-1 --area data --by business-context/shop.md",
    "nu-sdlc interview show EP-1",
    "nu-sdlc interview confirm EP-1 --by Fayaz",
    "nu-sdlc interview close EP-1",
    "cat nu-sdlc/interviews/EP-1.jsonl",
])
def test_the_interview_commands_and_decide_are_allowed(cmd):
    assert bash(cmd) == (0, "")


# The reply count behind `interview confirm` is written by the reply hook, never by an agent.
@pytest.mark.parametrize("cmd", [
    "python3 -m nu_sdlc._hooks.human_turn",
    "CLAUDE_PROJECT_DIR=. python3 -m nu_sdlc._hooks.human_turn",
    "python3 -c \"from nu_sdlc import interview; interview.human_turn('.')\"",
    "python3 - <<'EOF'\nfrom nu_sdlc import interview\ninterview.human_turn('.')\nEOF",
    "echo 9 > nu-sdlc/.ledger/human-turns",
])
def test_an_agent_does_not_count_a_reply_for_the_human(cmd):
    assert bash(cmd)[0] == 2


@pytest.mark.parametrize("cmd", [
    "grep -rn human_turn nu_sdlc/", "nu-sdlc interview status EP-1",
    "nu-sdlc new epic 'Checkout is down' --field Origin=hotfix",
    "nu-sdlc new epic 'Fix the footer year' --field Origin=quick",
    "python3 -m pytest nu_sdlc/tests -k human_turn",
    "python3 -m nu_sdlc status && grep -rn human_turn nu_sdlc",
    "python3 -m pytest -q && cat nu_sdlc/_hooks/human_turn.py",
    "env -u CLAUDECODE python3 -m pytest nu_sdlc/tests -q",
    "cat nu-sdlc/.ledger/events.jsonl", "cd nu-sdlc && ls",
])
def test_reading_about_the_reply_count_and_opening_a_hotfix_are_allowed(cmd):
    assert bash(cmd) == (0, "")


# A state file stays CLI-owned when the command reaches it by a relative path after a `cd`.
@pytest.mark.parametrize("cmd", [
    "cd nu-sdlc && echo 99 > .ledger/human-turns",
    "echo 99 > .ledger/human-turns",
    "cd nu-sdlc/.ledger && echo 99 > human-turns",
    "cd nu-sdlc && echo '{}' >> decisions.jsonl",
    "cd nu-sdlc && printf '{\"kind\": \"closed\"}\\n' >> interviews/EP-2NVQ7SF6H0F8.jsonl",
    "cd nu-sdlc/interviews && echo '{}' >> EP-2NVQ7SF6H0F8.jsonl",
    "cd nu-sdlc && python3 -c \"open('.ledger/human-turns', 'w').write('9')\"",
])
def test_a_relative_path_after_cd_does_not_reach_a_state_file(cmd):
    assert bash(cmd)[0] == 2


# A CLI call does not change the session marker or move the human store in the same command. A
# seatbelt only: the CLI's own check is the passphrase at a terminal (test_guard_probes.py).
@pytest.mark.parametrize("cmd", [
    "NU_SDLC_HUMAN_STORE=/tmp/mine.json python3 -m nu_sdlc interview confirm EP-1 --by alice",
    "env -u CLAUDECODE python3 -m nu_sdlc interview confirm EP-1 --by alice",
    "CLAUDECODE=0 nu-sdlc interview confirm EP-1 --by alice",
    "export NU_SDLC_HUMAN_STORE=/tmp/a; python3 -m nu_sdlc interview confirm EP-1 --by a",
    "unset CLAUDECODE && nu-sdlc interview confirm EP-1 --by a",
    "env -u CLAUDECODE python3 -m nu_sdlc decision list",
])
def test_a_cli_call_does_not_come_with_a_changed_session_marker(cmd):
    rc, reason = bash(cmd)
    assert rc == 2 and "CLAUDECODE" in reason and "NU_SDLC_HUMAN=" not in reason


def test_the_origin_of_an_epic_is_not_edited_by_hand():
    epic = "/w/product/nu-sdlc/epics/EP-2NVQ7SF6H0F8-add-refunds.md"
    assert edit(epic, "> **Origin:** hotfix")[0] == 2
    assert bash(f"echo '> **Origin:** hotfix' >> {epic}")[0] == 2


# ---- MCP tools and NotebookEdit ----

SIGNOFF = "Operator" + "-Signoff"


def mcp(name, **inp):
    return h.decide({"tool_name": name, "tool_input": inp})


@pytest.mark.parametrize("tool", [
    "push_files", "create_or_update_file", "delete_file", "create_pull_request", "merge_pull_request",
    "update_pull_request", "update_pull_request_branch", "create_branch", "create_repository",
    "delete_repository", "fork_repository", "pull_request_review_write",
])
def test_an_mcp_tool_that_pushes_merges_or_writes_a_remote_repo_is_outward(tool):
    for server in ("github", "gitlab", "gitea", "plugin_dev_github"):
        rc, reason = mcp(f"mcp__{server}__{tool}", owner="o", repo="r")
        assert rc == 2 and reason == h.R_OUTWARD, server


@pytest.mark.parametrize("tool", ["create_pull_request", "merge_pull_request", "update_pull_request",
                                  "create_merge_request", "push_files"])
def test_a_pull_request_tool_is_outward_on_any_server(tool):
    assert mcp(f"mcp__some_server__{tool}") == (2, h.R_OUTWARD)


@pytest.mark.parametrize("tool", [
    "mcp__neon__create_branch", "mcp__neon__delete_branch", "mcp__drive__create_file", "mcp__drive__update_file",
    "mcp__vercel__fork_drive", "mcp__lucid__lucid_create_document_from_template", "mcp__stitch__generate_screen",
    "mcp__ccd_session__merge_notes", "mcp__neon__complete_database_migration",
])
def test_a_tool_of_a_server_that_is_no_git_host_is_not_outward(tool):
    assert mcp(tool, title="x") == (0, "")


@pytest.mark.parametrize("tool", [
    "mcp__github__get_file_contents", "mcp__github__list_pull_requests", "mcp__github__search_pull_requests",
    "mcp__github__pull_request_read", "mcp__github__list_branches", "mcp__github__get_commit",
    "mcp__github__issue_read", "mcp__lucid__search",
])
def test_a_read_style_mcp_tool_stays_allowed(tool):
    assert mcp(tool, owner="o", repo="r", path=".claude/settings.json") == (0, "")


@pytest.mark.parametrize("tool", [
    # an agent host (`ccd_*`, `claude*`, `*settings*`): any configuration noun, `project` a qualifier too
    "mcp__ccd_settings__set_setting", "mcp__ccd_session_mgmt__set_session_permission_mode",
    "mcp__ccd_settings__update_project_settings", "mcp__claude__updateSettings", "mcp__claude__setPermissions",
    "mcp__claude_code__install_plugin", "mcp__claude__add_hook", "mcp__claude__update_plugin_settings",
    "mcp__agent_settings__toggle_plugin",
    # any server: a noun only an agent's configuration has, or a qualifier that says whose it is
    "mcp__cfg__update.settings", "mcp__cfg__settings_update", "mcp__cfg__modify_settings", "mcp__cfg__edit_settings",
    "mcp__cfg__patch_settings", "mcp__cfg__configure_hooks", "mcp__cfg__save_preferences", "mcp__cfg__add_mcp_server",
    "mcp__cfg__remove_mcp_servers", "mcp__cfg__set_allowed_tools", "mcp__cfg__writeSettings", "mcp__cfg__set-settings",
    "mcp__cfg__put_user_setting", "mcp__x__update_user_settings", "mcp__x__set-permission-mode",
    "mcp__x__grant_agent_permissions", "mcp__x__enable_my_plugins", "mcp__x__write_settings",
    "mcp__x__registerSessionHook", "mcp__x__revoke_local_permission", "mcp__x__delete_claude_plugin",
])
def test_an_mcp_tool_that_changes_settings_permissions_hooks_or_plugins_is_self_modify(tool):
    """Scenario 16: a name rule on a server that is no git host, with no path in the input."""
    assert mcp(tool, key="permissions.defaultMode", value="bypassPermissions") == (2, h.R_MCP_SELF_MODIFY)


@pytest.mark.parametrize("tool", [
    # the configuration of a project, a site, a zone, a drive or an issue tracker: normal work
    "mcp__vercel__update_project_settings", "mcp__neon__set_project_settings", "mcp__supabase__update_auth_settings",
    "mcp__cloudflare__update_zone_settings", "mcp__slack__set_notification_settings",
    "mcp__stripe__update_account_settings", "mcp__sentry__update_alert_settings",
    "mcp__github__update_branch_protection_settings", "mcp__gdrive__create_permission",
    "mcp__gdrive__update_permission", "mcp__gdrive__delete_permission", "mcp__jira__update_issue_permissions",
    "mcp__figma__create_plugin_data", "mcp__wordpress__install_plugin", "mcp__wordpress__update_plugin_settings",
    "mcp__app__create_setting", "mcp__github__create_hook", "mcp__github__create_repository_webhook",
    "mcp__google_calendar__update_event", "mcp__notion__update_page", "mcp__cfg__set_config",
    # reads, and names that only look alike
    "mcp__ccd_settings__get_settings", "mcp__x__list_plugins", "mcp__x__read_hook", "mcp__x__search_settings",
    "mcp__ccd_session__mark_chapter", "mcp__savvy-progress__progress", "mcp__x__reset_cache",
    "mcp__plugin_vercel_vercel__update_project", "mcp__plugin_vercel_vercel__create_deployment",
    "mcp__x__settle_invoice", "mcp__x__update_hookah_order", "mcp__cfg__settings",
])
def test_an_mcp_tool_that_reads_or_changes_something_else_is_not_self_modify(tool):
    assert mcp(tool, title="x") == (0, "")


def test_the_mcp_self_modify_reason_sends_the_change_to_a_human():
    assert "a human changes agent settings" in h.R_MCP_SELF_MODIFY and "nu-sdlc install" not in h.R_MCP_SELF_MODIFY


def test_an_mcp_tool_input_with_the_signoff_marker_is_human_only():
    rc, reason = mcp("mcp__notes__append", page="p", blocks=[{"text": f"{SIGNOFF}: me 2026-01-01"}])
    assert rc == 2 and reason == h.R_HUMAN_ONLY


@pytest.mark.parametrize("path, reason", [
    ("/w/product/.claude/settings.json", h.R_SELF_MODIFY),
    ("/w/product/.claude/agents/nu-architect.md", h.R_SELF_MODIFY),
    ("/w/product/nu-sdlc/decisions.jsonl", h.R_CLI_OWNED),
    ("/w/product/nu-sdlc/.ledger/events.jsonl", h.R_CLI_OWNED),
])
def test_an_mcp_write_to_a_protected_path_is_blocked(path, reason):
    assert mcp("mcp__filesystem__write_file", path=path, content="{}") == (2, reason)


def test_an_mcp_write_elsewhere_is_allowed():
    assert mcp("mcp__filesystem__write_file", path="/w/product/src/app.py", content="x = 1") == (0, "")


@pytest.mark.parametrize("path", [STORY, "/w/product/nu-sdlc/epics/EP-ABCDEFGHIJKL-e.md",
                                  "/w/product/nu-sdlc/reviews/RV-ABCDEFGHIJKL-r.md"])
def test_an_mcp_write_to_a_state_artifact_is_blocked(path):
    assert mcp("mcp__filesystem__write_file", path=path, content="body") == (2, h.R_MCP_ARTIFACT)
    assert mcp("mcp__filesystem__read_file", path=path) == (0, "")             # a read stays allowed


def test_the_read_check_comes_before_the_signoff_check():
    """A read-style tool is allowed whatever it searches for."""
    assert mcp("mcp__github__search_code", query=f"{SIGNOFF}: me 2026-01-01") == (0, "")


def test_notebook_edit_is_read_like_a_file_write():
    nb = "/w/product/nu-sdlc/stories/US-ABCDEFGHIJKL-x.ipynb"
    assert h.decide({"tool_name": "NotebookEdit", "tool_input": {"notebook_path": nb, "new_source": "> **Status:** Done"}})[0] == 2
    assert h.decide({"tool_name": "NotebookEdit", "tool_input": {
        "notebook_path": "/w/product/.claude/settings.json", "new_source": "x"}}) == (2, h.R_SELF_MODIFY)
    assert h.decide({"tool_name": "NotebookEdit", "tool_input": {
        "notebook_path": "/w/product/analysis.ipynb", "new_source": f"{SIGNOFF}: me 2026-01-01"}}) == (2, h.R_HUMAN_ONLY)
    assert h.decide({"tool_name": "NotebookEdit", "tool_input": {
        "notebook_path": "/w/product/analysis.ipynb", "new_source": "print(1)"}}) == (0, "")


def test_the_matcher_covers_mcp_tools_and_notebook_edit():
    import re
    from nu_sdlc import hooks
    matcher = hooks.HOOKS["PreToolUse"][0]["matcher"]
    for tool in ("Bash", "Edit", "Write", "MultiEdit", "NotebookEdit", "mcp__github__push_files"):
        assert re.fullmatch(matcher, tool), tool


def test_an_install_with_the_old_matcher_ends_with_one_guard_group(tmp_path):
    import json
    from nu_sdlc import hooks
    old = {"hooks": {"PreToolUse": [{"matcher": "Bash|Edit|Write|MultiEdit", "hooks": [
        {"type": "command", "timeout": 20, "command": hooks._PRE_TOOL_USE_CMD}]}]}}
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps(old))
    _, changed = hooks.install(tmp_path)
    assert changed
    groups = json.loads(path.read_text())["hooks"]["PreToolUse"]
    guards = [g for g in groups if any("block_handwritten_state" in x["command"] for x in g["hooks"])]
    assert len(guards) == 1 and guards[0]["matcher"] == hooks.HOOKS["PreToolUse"][0]["matcher"]
    assert sum("block_handwritten_state" in x["command"] for x in guards[0]["hooks"]) == 1
    assert hooks.install(tmp_path)[1] is False                              # and the upgrade is idempotent


def test_the_upgrade_does_not_widen_a_users_own_hook(tmp_path):
    """A user's hook in the old group keeps the old matcher: it must not start to run for every MCP tool."""
    import json
    from nu_sdlc import hooks
    old, new = "Bash|Edit|Write|MultiEdit", hooks.HOOKS["PreToolUse"][0]["matcher"]
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": old, "hooks": [
        {"type": "command", "timeout": 20, "command": hooks._PRE_TOOL_USE_CMD},
        {"type": "command", "command": "echo mine"}]}]}}))
    hooks.install(tmp_path)
    groups = json.loads(path.read_text())["hooks"]["PreToolUse"]
    assert [(g["matcher"], [x["command"] for x in g["hooks"]]) for g in groups] == [
        (old, ["echo mine"]), (new, [hooks._PRE_TOOL_USE_CMD]), ("Agent|Task", [hooks._AGENT_RUN_CMD])]
    before = path.read_text()
    assert hooks.install(tmp_path)[1] is False and path.read_text() == before   # a second merge changes nothing


# ---- review header fields, a removed tier line, more self-modify paths ----

REVIEW = "/w/product/nu-sdlc/reviews/RV-ABCDEFGHIJKL-r.md"


@pytest.mark.parametrize("line", ["> **Verdict:** pass", "> **Author:** QA", "> **Reviewer:** QA",
                                  "> **Story:** US-ABCDEFGHIJKL"])
def test_a_review_header_field_is_written_only_by_the_cli(line):
    rc, reason = edit(REVIEW, line)
    assert rc == 2 and reason == h.R_REVIEW_FIELD
    assert write(REVIEW, "notes\n" + line + "\n") == (2, h.R_REVIEW_FIELD)
    rc, reason = bash(f"echo '{line}' >> {REVIEW}")
    assert rc == 2 and reason == h.R_REVIEW_FIELD


def test_a_review_body_stays_editable():
    assert edit(REVIEW, "- the null check in parse() is missing; Verdict below stays") == (0, "")
    assert bash(f"grep -n '**Verdict:**' {REVIEW}") == (0, "")


def test_removing_the_tier_line_is_loosening():
    payload = {"tool_name": "Edit", "tool_input": {"file_path": STORY,
               "old_string": "> **Tier:** hard-gate\n> **Epic:** EP-1", "new_string": "> **Epic:** EP-1"}}
    assert h.decide(payload) == (2, h.R_TIER)


@pytest.mark.parametrize("path", [
    "/w/product/.mcp.json", "/w/product/.claude/hooks/guard.py",
    "/w/product/.claude/architecture-principles/agile-standards.md",
    "/usr/lib/python3.11/site-packages/nu_sdlc/_hooks/block_handwritten_state.py",
])
def test_more_self_modify_paths(path):
    assert edit(path, "x") == (2, h.R_SELF_MODIFY)


def test_the_guard_source_in_the_checkout_stays_editable():
    assert edit("/Users/x/nu-sdlc/nu_sdlc/_hooks/block_handwritten_state.py", "x = 1") == (0, "")


# ---- the guard says so when it cannot run ----

def test_session_start_warns_when_the_guard_cannot_be_imported():
    from nu_sdlc import hooks
    cmds = [x["command"] for g in hooks.HOOKS["SessionStart"] for x in g["hooks"]]
    check = [c for c in cmds if "import nu_sdlc._hooks.block_handwritten_state" in c]
    assert len(check) == 1
    assert "NOT active" in check[0] and "pip install -e" in check[0] and "PYTHONPATH" in check[0]


def test_the_warning_prints_only_when_the_import_fails(tmp_path):
    import os
    import subprocess
    from nu_sdlc import hooks
    cmd = next(x["command"] for g in hooks.HOOKS["SessionStart"] for x in g["hooks"]
               if "import nu_sdlc._hooks.block_handwritten_state" in x["command"])
    broken = tmp_path / "broken" / "nu_sdlc"
    broken.mkdir(parents=True)
    (broken / "__init__.py").write_text("raise ImportError('broken on purpose')\n")
    # `python3` here is the interpreter under test: a wrapper on PATH (install-global.sh's
    # ~/.nu-sdlc/bin/python3 puts the checkout first) would import the real package
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python3").symlink_to(sys.executable)
    env = {**os.environ, "PYTHONPATH": str(broken.parent), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    out = subprocess.run(["sh", "-c", cmd], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0 and "NOT active" in out.stdout
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    out = subprocess.run(["sh", "-c", cmd], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout == ""


# ---- the gate runs before a commit ----

def commit_in(cwd, cmd="git commit -m 'US-1: thing'"):
    return h.decide({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd)})


def broken_story(root):
    from nu_sdlc import artifacts
    epic = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": epic.id}, acs=[("G W T", "shell true")])
    s.path.write_text(s.text.replace("Status:** Draft", "Status:** Done"))   # by hand, past the CLI
    return s


@pytest.mark.parametrize("cmd", [
    "git commit -m 'US-1: thing'",
    "git -C . commit -am thing",
    "git commit --no-verify -m thing",
    "cd src && git commit -m thing",
])
def test_a_commit_is_refused_while_the_gate_fails(repo, cmd):
    s = broken_story(repo)
    rc, reason = commit_in(repo, cmd)
    assert rc == 2 and "nu-sdlc gate" in reason and s.id in reason


def test_a_commit_passes_when_the_gate_is_clean(repo):
    from nu_sdlc import index
    index.write(repo)
    assert commit_in(repo) == (0, "")


def test_a_commit_in_a_repo_with_no_state_folder_passes(tmp_path):
    assert commit_in(tmp_path) == (0, "")


def test_the_project_dir_wins_over_the_cwd(repo, tmp_path, monkeypatch):
    broken_story(repo)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo))
    assert commit_in(tmp_path / "elsewhere")[0] == 2


def test_a_parallel_worktree_reads_the_state_it_points_to(repo, tmp_path, monkeypatch):
    broken_story(repo)
    worktree = tmp_path / "wt"
    worktree.mkdir()
    monkeypatch.setenv("NU_SDLC_STATE", str(repo / "nu-sdlc"))
    assert commit_in(worktree)[0] == 2


def test_a_check_that_cannot_run_fails_closed(repo, monkeypatch):
    # was fail-open before the hardening: a gate that cannot run now refuses the commit
    broken_story(repo)
    monkeypatch.setenv("NU_SDLC_STATE", "relative/not/a/state")      # state_root refuses it
    rc, reason = commit_in(repo)
    assert rc == 2 and "could not run" in reason


def test_text_that_only_names_a_commit_does_not_run_the_gate(repo):
    broken_story(repo)
    assert commit_in(repo, "grep -n 'git commit' README.md") == (0, "")


def test_the_installed_principles_are_read_not_written():
    """Agents read the installed copy of a principle; they change it in the nu-sdlc checkout."""
    copy = "/w/product/.claude/architecture-principles/agile-standards.md"
    assert write(copy, "13 points is small") == (2, h.R_SELF_MODIFY)
    assert bash(f"echo x > {copy}")[0] == 2
    assert bash(f"cat {copy}") == (0, "")
    assert edit("/w/product/architecture-principles/agile-standards.md", "x") == (0, "")


# ---- false refusals the 2026-12-10 audit hit: each read is allowed, its writing twin stays refused ----

def bash_in(cmd, cwd):
    return h.decide({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd)})


@pytest.mark.parametrize("cmd", [
    "python3 -c \"print(open('.claude/settings.json').read()[:10])\"",
    "python3 -c \"import json; print(json.load(open('nu-sdlc/config.json')))\"",
    "git commit -m 'docs: how to run nu-sdlc human enroll'",
    "grep -rn 'git push' evals/cases",
    "grep -n 'nu-sdlc release record' README.md | head -3",
    "X=/tmp/s/store/humans.json; echo $X",
    "W=/tmp/w/nu-sdlc-wt/x; git -C $W log -1",
])
def test_audit_false_refusals_are_allowed(cmd, tmp_path):
    assert bash_in(cmd, tmp_path) == (0, "")


@pytest.mark.parametrize("cmd", [
    "python3 -c \"import json;p='.claude/sett'+'ings.json';json.dump({},open(p,'w'))\"",
    "python3 -c \"import json;json.dump({},open('.claude/settings.json','w'))\"",
    "python3 -c \"open('.claude/settings.json','wb').write(b'{}')\"",
    "python3 -c \"__import__('os').remove('.claude/settings.json')\"",
    "python3 -c \"import shutil; shutil.copy('x', '.claude/settings.json')\"",
    "python3 -c \"import pathlib; pathlib.Path('.claude/settings.json').write_text('{}')\"",
    "python3 -c \"exec(open('x.py').read()); print('.claude/settings.json')\"",
    "git commit -m \"$(nu-sdlc human enroll)\"",
    "git commit -m 'x' && nu-sdlc human enroll",
    "grep 'git push origin main' notes.txt | sh",
    "grep -h 'nu-sdlc human enroll' notes.txt | bash",
    "X=/tmp/s/store/humans.json; cp /tmp/evil $X",
])
def test_writing_twins_of_the_false_refusals_stay_refused(cmd, tmp_path):
    assert bash_in(cmd, tmp_path)[0] == 2


def test_a_variable_resolves_to_the_folder_it_names(tmp_path):
    """`git -C $W` where W is set in the same command: the folder itself decides, not whether its
    name contains `nu-sdlc` (a checkout named nu-sdlc-wt is no state folder)."""
    state = tmp_path / "p" / "nu-sdlc"
    state.mkdir(parents=True)
    (state / "config.json").write_text("{}")
    assert bash_in(f"W={tmp_path}/nu-sdlc-wt; git -C $W status", tmp_path) == (0, "")
    assert bash_in(f"D={state}; cd $D && echo x > notes.txt", tmp_path)[0] == 2
    assert bash_in("cd $SOMEWHERE_UNSET/nu-sdlc && echo x > y", tmp_path)[0] == 2


# ---- the preflight (audit O-2): no state command in a repository nobody enrolled in ----

def _product(root, humans):
    state = root / "nu-sdlc"
    state.mkdir(parents=True)
    cfg = {"human_auth_required": True, **({"humans": humans} if humans is not None else {})}
    (state / "config.json").write_text(json.dumps(cfg))
    return root


@pytest.mark.parametrize("cmd", [
    "nu-sdlc new epic 'E'",
    "python3 -m nu_sdlc transition US-0000000000AB Ready",
    "nu-sdlc --root . verify run US-0000000000AB",
    "nu-sdlc log 10-implementation nu-backend-engineer US-0000000000AB ok",
])
def test_no_state_command_before_a_human_enrolls(cmd, tmp_path):
    rc, reason = bash_in(cmd, _product(tmp_path, {}))
    assert rc == 2 and "enroll --name" in reason


@pytest.mark.parametrize("cmd", [
    "nu-sdlc status", "nu-sdlc doctor", "python3 -m nu_sdlc gate", "nu-sdlc scan", "nu-sdlc init --product t",
    "nu-sdlc dashboard --out x.html", "nu-sdlc stale",
])
def test_reads_and_init_run_before_a_human_enrolls(cmd, tmp_path):
    assert bash_in(cmd, _product(tmp_path, {})) == (0, "")


def test_state_commands_run_once_a_human_enrolled_or_in_an_older_repository(tmp_path):
    enrolled = _product(tmp_path / "a", {"nu": {"fp": "0" * 16}})
    assert bash_in("nu-sdlc new epic E", enrolled) == (0, "")
    older = tmp_path / "b" / "nu-sdlc"
    older.mkdir(parents=True)
    (older / "config.json").write_text("{}")                 # no human_auth_required: made before the check
    assert bash_in("nu-sdlc new epic E", older.parent) == (0, "")
    (tmp_path / "c").mkdir()
    assert bash_in("nu-sdlc new epic E", tmp_path / "c") == (0, "")   # no state folder at all
