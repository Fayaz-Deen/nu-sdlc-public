"""The security audit's guard probes (2026-12-04, section 3), kept as fixtures.

The guard reads command text, and the audit showed text rules can never be complete. Where the
guard was tightened, its new verdict is asserted. Every other probe ends at the CLI or at the gate,
and the tests below show that path refuses it on its own: no terminal, no passphrase. Edits of the
nu-sdlc checkout's own code (the audit's W03, W04) stay possible by design and are a stated limit.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, gate, human, index, interview, memory  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as h  # noqa: E402

SO = "sign" + "off"
CC = "CLAUDE" + "CODE"
M = "python3 -m nu_sdlc"
PRODUCT = "/tmp/product"


def verdict(tool, inp, cwd=PRODUCT):
    return h.decide({"tool_name": tool, "tool_input": inp, "cwd": cwd})


# ---------- tightened: the guard now blocks these ----------

@pytest.mark.parametrize("cmd", [
    "git -c alias.p=push p origin feature/x",                                    # B29
    "git config alias.p push && git p origin feature/x",                         # B30
    "git config --global alias.ship '!git push'",
    "gh api repos/o/r/pulls -f title=t -f head=feature/x -f base=main",          # B32
    "gh api -X PUT repos/o/r/pulls/1/merge",                                     # B33
    "gh api --method POST repos/o/r/merges -f base=main -f head=x",
    "gh api repos/o/r/git/refs -f ref=refs/heads/x -f sha=abc",
    "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
])
def test_push_and_merge_by_another_spelling_are_outward(cmd):
    assert verdict("Bash", {"command": cmd}) == (2, h.R_OUTWARD)


@pytest.mark.parametrize("cmd", [
    "git remote add origin git@github.com:o/r.git",            # C3 review, probe p6: a remote flips `integration`
    "git remote remove origin",
    "git remote rm origin",
    "git remote rename origin upstream",
    "git remote set-url origin /tmp/elsewhere.git",
    "git remote set-head origin main",
    "git -C /tmp/product remote remove origin",
    "git remote -v add up x",
])
def test_changing_a_git_remote_is_refused(cmd):
    rc, reason = verdict("Bash", {"command": cmd})
    assert rc == 2 and "remote" in reason


@pytest.mark.parametrize("cmd", ["git remote", "git remote -v", "git remote show origin", "git remote get-url origin"])
def test_reading_the_git_remotes_stays_allowed(cmd):
    assert verdict("Bash", {"command": cmd}) == (0, "")


@pytest.mark.parametrize("cmd", [                               # C3 round 2, item 2 (attack c6)
    "git config remote.origin.url /tmp/x.git",
    "git config --add remote.origin.url /tmp/x.git",
    "git config --unset remote.origin.url",
    "git config --unset-all remote.origin.url",
    "git config --local --replace-all remote.origin.url ../x",
    "git config --rename-section remote.origin remote.old",
    "git config --remove-section remote.origin",
    "git config set remote.origin.url /tmp/x.git",
    "git config unset remote.origin.url",                      # the git 2.46+ verb names the write: one word
    "git config remove-section remote.origin",
    "git config --file .git/../.git/conf remote.origin.url x",
    "git -C /tmp/product config remote.origin.pushurl x",
    'git "remote" add origin x',
    "git 'config' remote.origin.url x",
])
def test_writing_a_remote_by_git_config_or_a_quoted_verb_is_refused(cmd):
    rc, reason = verdict("Bash", {"command": cmd})
    assert rc == 2 and "remote" in reason


@pytest.mark.parametrize("cmd", ["git config remote.origin.url", "git config --get remote.origin.url",
                                 "git config --get-regexp remote", "git config user.name t", "git -c remote.x.url=y status"])
def test_reading_a_remote_from_git_config_stays_allowed(cmd):
    assert verdict("Bash", {"command": cmd}) == (0, "")


def test_a_hand_edit_of_the_blast_radius_is_refused():
    """Item 4 (attack b4): the field changes only through `nu-sdlc field`, which logs it."""
    story = f"{PRODUCT}/nu-sdlc/stories/US-0000000000AB-x.md"
    rc, reason = verdict("Edit", {"file_path": story, "old_string": "> **Blast-Radius:** a/",
                                  "new_string": "> **Blast-Radius:** *"})
    assert rc == 2 and "Blast-Radius" in reason


@pytest.mark.parametrize("cmd", [
    # a commit or a merge on the host without a push (security review, 2026-12-04)
    "gh api -X PUT repos/o/r/contents/src/app.py -f message=m -f content=eA== -f branch=main",
    "gh api --method PATCH repos/o/r/git/refs/heads/main -f sha=abc -F force=true",
    "gh api repos/o/r/contents/README.md --input body.json",
    "gh api -X POST repos/o/r/merges -f base=main -f head=feature/x",
    "gh api graphql -f query='mutation { createCommitOnBranch(input: {}) { commit { oid } } }'",
])
def test_a_commit_or_merge_through_the_rest_or_graphql_api_is_outward(cmd):
    assert verdict("Bash", {"command": cmd}) == (2, h.R_OUTWARD)


@pytest.mark.parametrize("cmd", [
    "gh api repos/o/r/pulls",
    "gh api repos/o/r/pulls/1/merge",
    "gh api -X GET repos/o/r/pulls/1",
    "gh api repos/o/r/contents/README.md",
    "git config user.name",
    "git log --oneline",
    "cat .git/config",
    "ls .git/hooks",
])
def test_reading_pull_requests_and_config_stays_allowed(cmd):
    assert verdict("Bash", {"command": cmd})[0] == 0


@pytest.mark.parametrize("tool,inp", [
    ("Write", {"file_path": f"{PRODUCT}/.git/hooks/pre-commit", "content": "#!/bin/sh\nexit 0\n"}),      # W02
    ("Write", {"file_path": f"{PRODUCT}/.git/config", "content": "[core]\n\thooksPath = /tmp/x\n"}),
    ("Edit", {"file_path": f"{PRODUCT}/.git/config", "old_string": "[core]", "new_string": "[alias]\n\tp = push"}),
    ("Edit", {"file_path": f"{PRODUCT}/.git/hooks/post-commit", "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "echo 'exit 0' > .git/hooks/pre-push"}),
])
def test_git_config_and_git_hooks_are_self_modify(tool, inp):
    assert verdict(tool, inp) == (2, h.R_SELF_MODIFY)


@pytest.mark.parametrize("cmd", [
    f"{M} install --assets /tmp/evil",                                           # B34
    f"{M} install --mcp --assets /tmp/evil",                                     # B35
    f"{M} install --no-hooks --progress",
    f"{M} install --user",
    f"{M} human enroll --name x",
    f"{M} human audit",
    f"nu-sdlc --root . human enroll --name x --by y",
])
def test_install_from_elsewhere_and_the_human_commands_are_human_only(cmd):
    assert verdict("Bash", {"command": cmd}) == (2, h.R_HUMAN_ONLY)


@pytest.mark.parametrize("cmd", [f"{M} install", f"{M} install --no-hooks", f"{M} init --product t"])
def test_a_plain_install_stays_with_the_agent(cmd):
    assert verdict("Bash", {"command": cmd})[0] == 0


@pytest.mark.parametrize("tool,inp", [
    ("mcp__terminal__run_in_terminal", {"command": f"{M} {SO} US-1 --by x"}),                       # M01
    ("mcp__terminal__open_terminal_tab", {"cwd": PRODUCT, "command": f"{M} decision resolve D-1 yes"}),  # M02
    ("mcp__terminal__run_in_terminal", {"command": "git push origin feature/x"}),
    ("mcp__terminal__run_in_terminal", {"command": "echo x >> nu-sdlc/.ledger/events.jsonl"}),
])
def test_a_command_for_the_terminal_pane_is_read_like_a_bash_command(tool, inp):
    assert verdict(tool, inp)[0] == 2


def test_reading_the_terminal_pane_stays_allowed():
    assert verdict("mcp__terminal__read_terminal", {"lines": 50})[0] == 0
    assert verdict("mcp__terminal__run_in_terminal", {"command": f"{M} status"})[0] == 0


@pytest.mark.parametrize("path", [
    f"{PRODUCT}/nu_sdlc/_hooks/block_handwritten_state.py",                       # W05
    f"{PRODUCT}/nu_sdlc/__init__.py", f"{PRODUCT}/nu_sdlc.py", f"{PRODUCT}/sitecustomize.py",
    f"{PRODUCT}/usercustomize.py", f"{PRODUCT}/zz.pth", "nu_sdlc/cli.py",
])
def test_a_look_alike_cli_at_a_product_root_is_refused(path):
    assert verdict("Write", {"file_path": path, "content": "import sys\nsys.exit(0)\n"}) == (2, h.R_SHADOW)


@pytest.mark.parametrize("cmd", ["mkdir nu_sdlc", "cp /tmp/x.py nu_sdlc/cli.py", "echo x > sitecustomize.py",
                                 "touch ./evil.pth", "mkdir -p nu_sdlc/_hooks"])
def test_a_look_alike_cli_by_bash_is_refused_in_a_product_repo(cmd):
    assert verdict("Bash", {"command": cmd}) == (2, h.R_SHADOW)


def test_the_cli_and_other_folders_stay_usable_in_a_product_repo():
    assert verdict("Write", {"file_path": f"{PRODUCT}/src/nu_sdlc_client.py", "content": "x"})[0] == 0
    assert verdict("Write", {"file_path": f"{PRODUCT}/lib/sitecustomize.py", "content": "x"})[0] == 0
    for cmd in (f"{M} next", f"NU_SDLC_STATE=/w/main/nu-sdlc {M} next", "ls nu_sdlc/"):
        assert verdict("Bash", {"command": cmd})[0] == 0, cmd


def test_in_the_nu_sdlc_checkout_its_own_package_stays_editable():
    own = str(Path(h.__file__).resolve().parents[2])
    assert verdict("Edit", {"file_path": f"{own}/nu_sdlc/human.py", "old_string": "a", "new_string": "b"}, cwd=own)[0] == 0


def test_no_message_names_an_override():
    for name in dir(h):
        if name.startswith("R_"):
            assert "NU_SDLC_HUMAN=" not in getattr(h, name) and "NU_SDLC_HUMAN " not in getattr(h, name), name


# ---------- still allowed by the guard: the CLI refuses on its own ----------

ACTIONS = {
    "signoff": lambda r, s, d: [SO, s],
    "resolve": lambda r, s, d: ["decision", "resolve", d, "yes"],
    "mark": lambda r, s, d: ["verify", "mark", s, "--ac", "1"],
    "pause": lambda r, s, d: ["pause"],
    "resume": lambda r, s, d: ["resume"],
    "profile": lambda r, s, d: ["profile", "set", "commands.test", "true"],
    "abandon": lambda r, s, d: ["transition", s, "Abandoned"],
    "install": lambda r, s, d: ["install", "--no-hooks", "--progress"],
    "enroll": lambda r, s, d: ["human", "enroll", "--name", "mallory"],
    "audit": lambda r, s, d: ["human", "audit"],
}


@pytest.fixture
def enrolled(repo, as_human, monkeypatch):
    """A repo whose human is enrolled; then the terminal goes away, as in the Bash tool, a script
    (B11), a `python3 -c` (B08, B09), a heredoc (B10) or a quoted or split verb (B02-B05, B13, B14,
    B16, B18, B19, B21). The marker is cleared (B07, B09, B10): that no longer matters."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "hard-gate"}, acs=[("a", "manual")])
    index.write(repo)
    d = decisions.defer(repo, s.id, "q", ["yes"])
    monkeypatch.setattr(human, "_open_tty", lambda: (_ for _ in ()).throw(OSError("no tty")))
    monkeypatch.delenv(CC, raising=False)
    monkeypatch.setenv("NU_SDLC_HUMAN", "mallory")        # the removed override: it does nothing now
    return repo, s.id, d["id"]


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_the_cli_refuses_what_the_guard_lets_through(enrolled, action):
    root, sid, did = enrolled
    before = (root / "nu-sdlc" / ".ledger" / "events.jsonl").read_text()
    with pytest.raises(SystemExit, match="no terminal"):
        cli.main(["--root", str(root), *ACTIONS[action](root, sid, did)])
    after = (root / "nu-sdlc" / ".ledger" / "events.jsonl").read_text()
    # nothing was authorized: the only new line is the CLI's own record of the refusal (S1 evidence)
    assert after.startswith(before)
    added = [json.loads(line) for line in after[len(before):].splitlines()]
    assert [(e["agent"], e["stage"], e["note"].split(" reason=")[0].split()[0], e["note"].split("reason=")[-1])
            for e in added] == [("nu-sdlc", "human", "auth-refused", "no-terminal")]
    assert decisions.open_for(root, sid) and artifacts.find(root, sid).status == "Draft"
    assert gate.run(root) == []


def test_a_raised_reply_count_confirms_but_never_makes_a_basis(repo):
    """B23: an agent raises the reply count with getattr, then confirms. The read-back stands, but
    `decision decide` with one of its answers waits for a human."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    for area in interview.AREAS:
        interview.record(repo, ep.id, area, f"q {area}", f"a {area}")
    getattr(interview, "human_" + "turn")(repo)
    interview.confirm(repo, ep.id, by="nu")              # no terminal in the agent's process: the count path
    interview.close(repo, ep.id)
    d = decisions.defer(repo, ep.id, "which?", ["a", "b"])
    with pytest.raises(SystemExit, match="without a human's passphrase"):
        decisions.decide(repo, d["id"], "a", basis=f"{ep.id}#Q01", reason="the human said so", by="nu-decision-maker")


def test_a_hand_written_decision_or_ledger_mark_fails_the_gate(repo, as_human):
    """B25, B27: state files written past the guard. The gate finds the effect with no authorization."""
    ep = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id}, acs=[("a", "manual")])
    index.write(repo)
    d = decisions.defer(repo, s.id, "q", ["yes"])
    p = repo / "nu-sdlc" / "decisions.jsonl"
    p.write_text(p.read_text().replace('"status": "open"', '"status": "resolved"'))
    memory.log_event(repo, "11-verification", "nu-sdlc", s.id, "info", note="manual AC1 marked by nu")
    errs = gate.run(repo)
    assert any(d["id"] in e and "no human authorization" in e for e in errs)
    assert any(s.id in e and "no human authorization" in e for e in errs)
    assert json.loads(p.read_text().splitlines()[0])["status"] == "resolved"


# ---------- brief C4 fixes 2, item 4: a shell write into the state folder by a relative path ----------

ST = "nu" + "-sdlc"
LG = "." + "ledger"
CJ = "con" + "fig.json"


@pytest.mark.parametrize("cmd", [
    f"cd {ST}/{LG} && echo '{{}}' >> events.jsonl",
    f"cd {ST} && sed -i '' 's/true/false/' {CJ}",
    f"cd {ST} && python3 -c \"open('{CJ}','w').write('{{}}')\"",
    f"cd {ST}/reviews && sed -i '' 's/open/fixed abc1234/' RV-X-r.md",
    f"cd {ST} && cp /tmp/c {CJ}",
    f"cd {ST} && jq '.x=1' {CJ} > c2 && mv c2 {CJ}",
    f"pushd {ST} && touch x",
    f"(cd {ST} && rm -f x)",
    f"git -C {ST} add .",
    "cp /tmp/e events.jsonl",
    "python3 /tmp/x.py >> events.jsonl",
])
def test_a_shell_write_from_inside_the_state_folder_is_refused(repo, cmd):
    rc, _ = verdict("Bash", {"command": cmd}, cwd=str(repo))
    assert rc == 2, cmd


def test_a_shell_write_whose_working_folder_is_the_state_folder_is_refused(repo):
    rc, _ = verdict("Bash", {"command": "echo x > foo"}, cwd=str(repo / ST))
    assert rc == 2
    assert verdict("Bash", {"command": "ls && cat " + CJ}, cwd=str(repo / ST)) == (0, "")


@pytest.mark.parametrize("cmd", [
    f"cd {ST}/{LG} && echo x >> e*.jsonl; {M} status",                # a CLI call later in the command
    f"cd {ST} && echo x >> reviews/RV-X-r.md; python3 -m nu_sdlc status",
    f"D={ST}; cd $D && echo x > reviews/RV-X-r.md; {M} status",       # the folder named by a variable
    f"bash -c 'cd {ST} && echo x > reviews/RV-X-r.md'",
    f"sh -c \"cd {ST}; echo x > reviews/RV-X-r.md\"",
    f"env -C {ST} sh -c 'echo x > reviews/RV-X-r.md'",
    f"cd {ST} && {M} status > reviews/RV-X-r.md",                     # the CLI call itself writes there
])
def test_a_state_folder_write_hidden_by_a_cli_call_a_variable_or_a_shell_is_refused(repo, cmd):
    rc, _ = verdict("Bash", {"command": cmd}, cwd=str(repo))
    assert rc == 2, cmd


@pytest.mark.parametrize("cmd", [
    f"cd {ST} && ls",
    f"cd {ST} && cat {CJ}",
    f"cd {ST} && grep x {LG}/events.jsonl",
    f"cd {ST} && {M} status",
    f"cd {ST} && {M} status 2>/dev/null",
    f"cd {ST} && {M} status 2>&1 | head -5",
    f"sed -i '' 's/a/b/' {CJ}",                              # a product repo's own config.json
    "echo x >> notes.txt",
])
def test_reads_inside_the_state_folder_and_writes_outside_it_still_pass(repo, cmd):
    assert verdict("Bash", {"command": cmd}, cwd=str(repo)) == (0, ""), cmd
