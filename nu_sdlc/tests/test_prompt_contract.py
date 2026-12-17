"""The prompts, the policy text and the documents say what the CLI does (Batch 4a): plan and
parallel groups, Blast-Radius, reassess, the session limit, the security-review record, the
integrator in a serial run, the hotfix path, the order of authority."""
import argparse
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
_STAGES = "skills/enterprise-skills/nu-sdlc-workflow/stages"
_SKILL = "skills/enterprise-skills/nu-sdlc-workflow/SKILL.md"


def _flat(rel: str) -> str:
    return " ".join((REPO / rel).read_text().split())


@pytest.mark.parametrize("path,needles", [
    # A: commands and results
    (f"{_STAGES}/run-parallel.md", ["nu-sdlc release-claim <US-id> --claimant <name>", "nu-sdlc plan", "`parallel_groups`",
                                    "`session-limit`", "you do not count them", "`run-<EP-id>`", "`\"stale\": true`"]),
    (_SKILL, ["nu-sdlc plan", "nu-sdlc agents", "`reassess`", "`session-limit`", "you do not count them",
              "release-claim US-... --claimant <name>", "human's passphrase at the terminal itself", "`Abandoned`",
              "`DELIVERY_COMPLETE`", "Never say a story was released or deployed"]),
    ("docs/REFERENCE.md", ["release-claim <US-id> --claimant <name>", "`Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`",
                   "| `fit <EP-id>", "| `plan [--epic EP-…]`", "| `agents [--agent <name>]`", "`not_quick_paths`",
                   "Every human-only command opens the terminal itself", "`reassess`", "`session-limit`", "`CANCELLED`",
                   "logs itself as an `info` event", "a hand-written manual line fails the gate"]),
    (f"{_STAGES}/10-implementation.md", ["on `reassess`", "(`nu-tech-lead`)", "not an extra attempt"]),
    (f"{_STAGES}/11-verification.md", ["`reassess`", "(`nu-code-reviewer`)", "a new `pass` review"]),
    ("agents/nu-developer.md", ["`reassess`", "`nu-tech-lead` to diagnose"]),
    ("agents/nu-qa-reviewer.md", ["`reassess`", "`nu-code-reviewer` to diagnose", "a new `pass` review"]),
    ("agents/nu-tech-lead.md", ["diagnosis on `reassess`"]),
    ("agents/nu-code-reviewer.md", ["diagnosis on `reassess`", "records no review"]),
    # A5: Blast-Radius, written by the architect
    (f"{_STAGES}/09-planning.md", ["nu-sdlc field <US-id> Blast-Radius"]),
    (f"{_STAGES}/quick.md", ["nu-sdlc field <US-id> Blast-Radius", "nu-sdlc plan --epic <EP-id>", "`parallel_groups`"]),
    (f"{_STAGES}/hotfix.md", ["nu-sdlc field <US-id> Blast-Radius"]),
    ("agents/nu-architect.md", ["nu_sdlc field <ticket-id> Blast-Radius"]),
    ("skills/enterprise-skills/nu-skill-architecture/SKILL.md", ["Blast-Radius", "file paths or globs"]),
    # B: the security-review record
    ("AGENTS.md", ["nu-sdlc log <stage> nu-security-architect", "Done needs an independent review"]),
    (f"{_STAGES}/05-architecture.md", ["nu-sdlc log 05-architecture nu-security-architect <EP-id> ok"]),
    (f"{_STAGES}/09-planning.md", ["nu-sdlc log 09-planning nu-security-architect <US-id> ok"]),
    (f"{_STAGES}/quick.md", ["nu-sdlc log quick nu-security-architect <US-id> ok"]),
    (f"{_STAGES}/hotfix.md", ["nu-sdlc log hotfix nu-security-architect <US-id> ok", "rule 3 always applies"]),
    ("agents/nu-architect.md", ["nu_sdlc log 09-planning nu-security-architect <ticket-id> ok"]),
    ("skills/enterprise-skills/nu-skill-architecture/SKILL.md", ["If the tier is async-review or above, or the reach includes"]),
    # C: contradictions between prompts
    (f"{_STAGES}/12-release.md", ["in a serial run too", "invoke `nu-integrator`",
                                  "nu-sdlc route 10-implementation <US-id> --note \"merge conflict: <files>\"",
                                  "No agent reverts a merge"]),
    (f"{_STAGES}/run-parallel.md", ["nu-sdlc route 10-implementation <US-id> --note \"merge conflict: <files>\"",
                                    "`commands.test`", "No agent reverts a merge"]),
    ("agents/nu-integrator.md", ["serial `/nu-sdlc run`", "`commands.test`", "Never revert the merge", "it does not route"]),
    ("agents/nu-release-agent.md", ["in a serial run too", "invokes `nu-integrator`"]),
    (f"{_STAGES}/hotfix.md", ["skips Stages 02 to 09", "at Stage 08", "one question per message",
                              "An open decision on the epic holds every story"]),
    ("agents/nu-incident-commander.md", ["skips Stages 02 to 09", "one question per message"]),
    (f"{_STAGES}/quick.md", ["An open decision on the epic holds every story"]),
    ("agents/nu-prd-creator.md", ["nu_sdlc interview show <EP-id>"]),
    # D: the order of authority
    ("AGENTS.md", ["## Order of authority", "An agent's advice never overrides 1 to 4"]),
    ("agents/nu-decision-maker.md", ["Order of authority"]),
    ("skills/enterprise-skills/nu-skill-decision-basis/SKILL.md", ["Order of authority"]),
])
def test_the_prompt_names_what_the_cli_does(path, needles):
    text = _flat(path)
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


@pytest.mark.parametrize("path,stale", [
    ("agents/nu-prd-creator.md", "`nu-business-analyst`'s clarifying answers"),
    ("agents/nu-integrator.md", "parallel run only"),
    (f"{_STAGES}/run-parallel.md", "iterations +="),
    (_SKILL, "iterations +="),
    (f"{_STAGES}/hotfix.md", "in one message and record"),
    (f"{_STAGES}/quick.md", "Never defer it on the epic"),
    ("README.md", "the seven human-only"),
    ("docs/REFERENCE.md", "the seven human-only"),
    ("CLAUDE.md", "I/O schemas"),
])
def test_the_old_wording_is_gone(path, stale):
    assert stale not in _flat(path), f"{path} still says {stale!r}"


# ---------- brief C4: reviews, security reviews and the fit check (one wording everywhere) ----------

FIX_LOOP = ("QA writes findings as rows of the review's findings table; `nu-developer` fixes only the open rows "
            "and names the commit of each fix; QA checks each row again in the next review.")
SECURITY_WRITER = "`nu-security-architect` has no Bash: it writes its findings file with the Write tool"
SECURITY_RECORD = "--kind security --story <US-id> --reviewer nu-security-architect --findings-file <path>"


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", f"{_STAGES}/10-implementation.md",
                                  "agents/nu-code-reviewer.md", "agents/nu-qa-reviewer.md", "agents/nu-developer.md"])
def test_every_prompt_of_the_fix_loop_says_it_the_same_way(path):
    assert FIX_LOOP in _flat(path), f"{path} must say the fix loop in its one wording"


@pytest.mark.parametrize("path,needles", [
    (f"{_STAGES}/05-architecture.md", [SECURITY_WRITER, "nu-sdlc review request <EP-id> --kind security",
                                       "--kind security --epic <EP-id> --reviewer nu-security-architect --findings-file <path>"]),
    (f"{_STAGES}/09-planning.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/quick.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/hotfix.md", [SECURITY_WRITER, "nu-sdlc review request <US-id> --kind security", SECURITY_RECORD]),
    (f"{_STAGES}/11-verification.md", [SECURITY_WRITER, SECURITY_RECORD, "nu-sdlc review request <US-id> --kind code"]),
    ("AGENTS.md", [SECURITY_WRITER, SECURITY_RECORD]),
    ("agents/nu-security-architect.md", [SECURITY_WRITER, SECURITY_RECORD, "| Finding | Severity | Disposition |"]),
    ("agents/nu-architect.md", [SECURITY_WRITER, "--kind security --story <ticket-id> --reviewer nu-security-architect --findings-file <path>"]),
    ("agents/nu-code-reviewer.md", ["nu_sdlc review request <ticket-id> --kind code", "| Finding | Severity | Disposition |"]),
    ("skills/enterprise-skills/nu-skill-code-review/SKILL.md", ["| Finding | Severity | Disposition |", "`No findings.`"]),
    (f"{_STAGES}/quick.md", ['"Small" stays a judgment: the CLI does not measure the size of a change.',
                             "covers only the paths it listed"]),
])
def test_the_review_prompts_name_the_commands_and_who_runs_them(path, needles):
    text = _flat(path)
    for needle in needles:
        assert needle in text, f"{path} must mention {needle!r}"


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-code-reviewer.md", "agents/nu-qa-reviewer.md"])
def test_the_old_review_command_is_gone(path):
    assert "--author Engineering --reviewer QA" not in _flat(path)


# ---------- brief C4 fixes: items 6 and 8 ----------

ACCEPT = "\"<the finding's text>\" --option \"accept the risk\" --option \"fix it\""


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-code-reviewer.md",
                                  "agents/nu-security-architect.md"])
def test_the_prompts_say_how_a_human_accepts_a_finding(path):
    assert ACCEPT in _flat(path)


def test_the_qa_reviewer_has_the_story_level_security_review_step():
    text = _flat("agents/nu-qa-reviewer.md")
    assert "nu_sdlc review request <ticket-id> --kind security --by nu-qa-reviewer" in text
    assert "--kind security --story <ticket-id> --reviewer nu-security-architect --findings-file <path>" in text


@pytest.mark.parametrize("lane", ["quick", "hotfix"])
def test_a_lane_names_the_threat_model_path_it_writes(lane):
    text = _flat(f"{_STAGES}/{lane}.md")
    assert f"artifacts/{lane}/threat-model.md" in text and "artifacts/09-planning/threat-model.md" not in text
    assert f"artifacts/{lane}/threat-model.md" in _flat("agents/nu-security-architect.md")


# ---------- brief C4 fixes 2: items 7, 8 and 9 ----------

QA_STEP_8 = ("`nu-qa-reviewer` returns `needs a security review`; the main session invokes `nu-security-architect`, which "
             "writes the findings file, then invokes `nu-qa-reviewer` again for step 8 only, and `nu-qa-reviewer` records "
             "the review; steps 2 to 7 are not run again.")


@pytest.mark.parametrize("path", [f"{_STAGES}/11-verification.md", "agents/nu-qa-reviewer.md"])
def test_the_story_level_security_review_step_says_who_records_it_the_same_way(path):
    assert QA_STEP_8 in _flat(path)


@pytest.mark.parametrize("path", ["AGENTS.md", "agents/_contracts/stage-registry.json"])
def test_no_document_says_author_names_the_seat(path):
    text = _flat(path)
    assert "--author" not in text and "author seats come from the ledger" in text.replace("author's seats", "author seats")


@pytest.mark.parametrize("path", [f"{_STAGES}/10-implementation.md", "agents/nu-developer.md"])
def test_no_per_specialist_stage_10_log_line(path):
    assert "10-implementation <specialist>" not in _flat(path)


# ---------- brief C5 part 1: every command a prompt names, with its flags, exists in the CLI ----------

_PROMPTS = sorted({p.relative_to(REPO).as_posix() for pat in (
    "agents/nu-*.md", "skills/enterprise-skills/nu-sdlc-workflow/SKILL.md", f"{_STAGES}/*.md", "AGENTS.md", "README.md",
    "docs/REFERENCE.md", "CLAUDE.md", "agents/_contracts/*.md", "skills/enterprise-skills/nu-skill-*/SKILL.md") for p in REPO.glob(pat)})
_INLINE_CALL = re.compile(r"`(?:python3? -m nu_sdlc|nu-sdlc)(\s[^`]*)?`")
_FENCED_CALL = re.compile(r"(?:python3? -m nu_sdlc|(?<![/\w.-])nu-sdlc)(\s.*)")
_CALL_END = re.compile(r"\s(?:\||;|&&|\|\||>{1,2}|2>|#)\s|\s#|\$\(")
_WORD = re.compile(r"[a-z][a-z-]*(?:\|[a-z][a-z-]*)*")


def _cli_calls(text: str) -> list[str]:
    """What follows `nu-sdlc` (or `python3 -m nu_sdlc`) in each inline code span and each line of a
    plain or shell fenced block (a mermaid picture or a markdown sample is no command; a line that
    ends in `\\` goes on)."""
    calls = [m.group(1) or "" for m in _INLINE_CALL.finditer(text)]
    fence, line = None, ""
    for raw in text.split("\n"):
        if raw.strip().startswith("```"):
            fence = None if fence is not None else raw.strip()[3:].strip()
            continue
        if fence not in ("", "bash", "sh", "shell", "console"):
            continue
        line += raw
        if line.endswith("\\"):
            line = line[:-1] + " "
            continue
        line = re.sub(r"(?:^|\s)#.*", "", line)        # a shell comment is prose
        calls += [m.group(1) for m in _FENCED_CALL.finditer(line.replace("`", " "))]
        line = ""
    return calls


def _cli_problems(text: str) -> list[str]:
    from nu_sdlc import cli
    root = cli.build()
    sub_of = lambda p: next((a for a in p._actions if isinstance(a, argparse._SubParsersAction)), None)  # noqa: E731
    root_opts = {o for a in root._actions for o in a.option_strings}
    problems = []
    for call in _cli_calls(text):
        # a placeholder or a quoted value is an argument, not a flag
        toks = re.sub(r"\"[^\"]*\"|<[^>]*>|\{[^}]*\}", " X ", _CALL_END.split(call)[0]).split()
        while toks[:1] == ["--root"]:
            toks = toks[2:]
        parser, words = root, []
        while toks and (sub := sub_of(parser)) is not None and _WORD.fullmatch(toks[0]):
            names = toks.pop(0).split("|")              # `merge-lock acquire|release`: each one must exist
            if any(n not in sub.choices for n in names):
                problems.append(f"unknown command `nu-sdlc {' '.join(words + names)}`")
                parser = None
                break
            words.append(names[0])
            parser = sub.choices[names[0]]
        if parser is None or not words:
            continue
        opts = root_opts | {o for a in parser._actions for o in a.option_strings}
        for t in toks:
            flag = re.match(r"--?[A-Za-z][\w-]*", t)
            if flag and flag.group(0) not in opts:
                problems.append(f"`nu-sdlc {' '.join(words)}` has no flag {flag.group(0)}")
    return problems


def test_the_flag_check_reads_verbs_subcommands_flags_and_placeholders():
    assert _cli_problems("run `nu-sdlc gate --release --story <US-id> --check`") == []
    assert _cli_problems("`nu-sdlc merge-lock acquire|release --by <name>`") == []
    assert _cli_problems("`nu-sdlc new review t --kind security --story <US-id> --findings-file <path>`") == []
    assert _cli_problems("`nu-sdlc gate --story <US-id> --strict`") == ["`nu-sdlc gate` has no flag --strict"]
    assert _cli_problems("`nu-sdlc verify check <US-id>`") == ["unknown command `nu-sdlc verify check`"]
    assert _cli_problems("`nu-sdlc deploy <US-id>`") == ["unknown command `nu-sdlc deploy`"]
    assert _cli_problems("```bash\nnu-sdlc new story \"t\" --epic <EP-id> \\\n  --tierr x\n```") == [
        "`nu-sdlc new` has no flag --tierr"]
    assert _cli_problems("```mermaid\nA -->|\"nu-sdlc commands\"| B\n```") == []


@pytest.mark.parametrize("path", _PROMPTS)
def test_every_command_a_prompt_names_exists_with_its_flags(path):
    assert _cli_problems((REPO / path).read_text()) == []


# ---------- brief C5 part 1: each fact in one wording wherever a prompt touches it ----------

BRANCH_START = "`nu-sdlc branch start` runs before the story moves to In Progress."
CLEAN_TREE = ("`nu-sdlc verify run` and `nu-sdlc verify floor` check a commit: they refuse a working tree with "
              "uncommitted changes.")
BLAST_RADIUS = ("`Blast-Radius` changes only through `nu-sdlc field`; it lists source files and folders, and test "
                "files and release paths need no entry.")
STAGING = "Stage the story's files by path, never `git add -A`, `git add .` or `git commit -a`."
GATE_ON_BRANCH = "The release gate runs on the story's branch."
INTEGRATOR = ("`nu-integrator` checks with `nu-sdlc gate --release --story <US-id> --check`, merges, then runs "
              "`nu-sdlc verify base`.")
PR_NEEDS_CLEAN = "`nu-sdlc pr preview` and `nu-sdlc pr open` refuse a story whose release check is not clean."
MERGE_ONLY_AS_INTEGRATOR = "An agent merges into the base branch only as the integrator does."
NO_RELEASE_CLAIM = "Never say a story was released or deployed unless `nu-sdlc status` prints `RELEASED`."
FIX_ROUNDS = ("Stage 11 gives 3 fix rounds; before the last one the route answers `reassess`: `nu-code-reviewer` "
              "diagnoses, then `nu-developer` fixes.")
NOT_A_FIX = "A rebased or reworded copy of the reviewed work is not a fix."
REVIEW_ORDER = "`nu-sdlc review request` comes before every `nu-sdlc new review`."
CODE_REVIEW_WHO = "`nu-qa-reviewer` asks for the code review and `nu-code-reviewer` records it."
_IMPLEMENTERS = ["frontend", "backend", "fullstack", "database", "mobile", "devops", "cloud", "data", "dependency"]
FLOOR_FAILS_11 = ("The floor's FAIL reasons that are not routed: `no test command` (a human sets it), `not quick` and "
                  "`overlap with <US-id>` (back to `nu-sdlc next`); `rebase on <base>` goes to "
                  "`nu-sdlc route 10-implementation <US-id>`.")
RELEASE_FAILS_12 = ("Not routed at Stage 12: a floor FAIL for `not quick` or `overlap with <US-id>` (back to "
                    "`nu-sdlc next`), and a stale code or security review (Stage 11's review step runs again on the "
                    "story's current commit, then the gate again); `rebase on <base>` goes to "
                    "`nu-sdlc route 10-implementation <US-id>`.")

RELEASE_EXEMPT = 'Release paths (top-level `*.md` files, `docs/`, top-level `CHANGELOG*` files) and test files need no `blast_radius` entry, whoever changed them: a change to one is never a finding for being outside the declaration, and raises no tier.'
LOOP_IN_STAGE_11 = 'A route does not end Stage 11: the hand-back to `nu-developer` and the check run again belong to this Stage 11 run, and they repeat until the check passes or `nu-sdlc route` answers `exhausted`.'

_FACTS = {
    RELEASE_EXEMPT: ["agents/nu-code-reviewer.md", "skills/enterprise-skills/nu-skill-code-review/SKILL.md"],
    LOOP_IN_STAGE_11: [f"{_STAGES}/11-verification.md"],
    BRANCH_START: [f"{_STAGES}/10-implementation.md", "agents/nu-developer.md", "AGENTS.md"],
    CLEAN_TREE: [f"{_STAGES}/10-implementation.md", f"{_STAGES}/11-verification.md", f"{_STAGES}/12-release.md",
                 "agents/nu-developer.md", "agents/nu-qa-reviewer.md", "agents/nu-release-agent.md", "AGENTS.md"],
    BLAST_RADIUS: [f"{_STAGES}/09-planning.md", f"{_STAGES}/quick.md", f"{_STAGES}/hotfix.md", f"{_STAGES}/12-release.md",
                   "agents/nu-architect.md", "AGENTS.md"],
    FLOOR_FAILS_11: [f"{_STAGES}/11-verification.md", "agents/nu-qa-reviewer.md"],
    RELEASE_FAILS_12: [f"{_STAGES}/12-release.md", "agents/nu-release-agent.md"],
    STAGING: [f"{_STAGES}/10-implementation.md", "agents/nu-developer.md",
              "skills/enterprise-skills/nu-skill-git-safety/SKILL.md"]
             + [f"agents/nu-{a}-engineer.md" for a in _IMPLEMENTERS],
    GATE_ON_BRANCH: [f"{_STAGES}/12-release.md", "agents/nu-release-agent.md", "AGENTS.md"],
    INTEGRATOR: [f"{_STAGES}/12-release.md", f"{_STAGES}/run-parallel.md", "agents/nu-integrator.md",
                 "agents/nu-release-agent.md"],
    PR_NEEDS_CLEAN: [f"{_STAGES}/12-release.md", "agents/nu-release-agent.md"],
    MERGE_ONLY_AS_INTEGRATOR: [f"{_STAGES}/12-release.md", f"{_STAGES}/run-parallel.md", _SKILL, "agents/nu-integrator.md",
                               "agents/nu-release-agent.md", "AGENTS.md"],
    NO_RELEASE_CLAIM: [_SKILL, f"{_STAGES}/12-release.md", "agents/nu-release-agent.md", "agents/nu-integrator.md",
                       "AGENTS.md", "README.md", "docs/REFERENCE.md"],
    FIX_ROUNDS: [f"{_STAGES}/11-verification.md", "agents/nu-qa-reviewer.md", "agents/nu-developer.md"],
    NOT_A_FIX: [f"{_STAGES}/10-implementation.md", f"{_STAGES}/11-verification.md", "agents/nu-developer.md",
                "agents/nu-qa-reviewer.md", "agents/nu-code-reviewer.md"],
    REVIEW_ORDER: [f"{_STAGES}/11-verification.md", f"{_STAGES}/12-release.md", "agents/nu-qa-reviewer.md",
                   "agents/nu-code-reviewer.md", "AGENTS.md"],
    CODE_REVIEW_WHO: [f"{_STAGES}/11-verification.md", f"{_STAGES}/12-release.md", "agents/nu-qa-reviewer.md",
                      "agents/nu-code-reviewer.md"],
    ACCEPT: [f"{_STAGES}/11-verification.md", "agents/nu-code-reviewer.md", "agents/nu-security-architect.md",
             "agents/nu-qa-reviewer.md"],
}


@pytest.mark.parametrize("fact,path", [(f, p) for f, ps in _FACTS.items() for p in ps])
def test_each_fact_has_one_wording_wherever_a_prompt_touches_it(fact, path):
    assert _flat(path).count(fact) == 1, f"{path} must say once, in these words: {fact}"


@pytest.mark.parametrize("path,pasted", [
    (f"{_STAGES}/11-verification.md", BRANCH_START),          # Stage 11 does not start the branch
    ("agents/nu-content-writer.md", STAGING),                 # it has no Bash and commits nothing
])
def test_a_fact_is_not_pasted_where_it_does_not_fit(path, pasted):
    assert pasted not in _flat(path)


def test_the_nine_states_have_the_names_status_prints():
    from nu_sdlc import status
    names = [status.NO_WORK, status.IN_PROGRESS, status.WAITING_FOR_HUMAN, status.BLOCKED, status.FAILED,
             status.DELIVERY_COMPLETE, status.RELEASE_READY, status.RELEASED, status.CANCELLED]
    assert len(set(names)) == 9
    for path in (_SKILL, "docs/REFERENCE.md"):
        text = _flat(path)
        assert all(f"`{n}`" in text for n in names), f"{path} must name the nine states as `nu-sdlc status` prints them"
    # a spelling of a state that `nu-sdlc status` never prints
    wrong = re.compile(r"\b(?:NO-WORK|IN-PROGRESS|WAITING-FOR-HUMAN|DELIVERY-COMPLETE|RELEASE-READY|RELEASE_COMPLETE"
                       r"|DELIVERED|DEPLOYED|SHIPPED|CANCELED|DONE_COMPLETE)\b")
    assert [p for p in _PROMPTS if wrong.search((REPO / p).read_text())] == []


@pytest.mark.parametrize("path", _PROMPTS)
def test_no_prompt_calls_a_story_released_before_the_cli_does(path):
    assert "a released story" not in _flat(path)
