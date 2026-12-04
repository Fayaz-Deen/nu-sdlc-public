"""PreToolUse hook: the line between the system doing the work and the human
driving. Deterministic, tested, fails open.

Claude Code runs this before a Bash, Edit, Write, MultiEdit, NotebookEdit or
MCP tool call (matcher "Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*" in
.claude/settings.json) with the tool-call JSON on stdin. Exit 2 blocks the
call and surfaces stderr to the agent as the reason; exit 0 allows it.
Unknown tool or unreadable payload -> allow. An MCP tool with a read-style
name (get, list, search, read) is allowed. Any other MCP tool is blocked when
a string in its input holds a sign-off line (human-only); when its name opens,
changes or merges a pull request or pushes files, on any server, or, on a git
host's server (its name holds `git`), pushes, merges, forks or writes a file,
branch or repository (outward); and when a path in its input names a
self-modify file, a CLI-owned file or a state artifact. A command sent to
the user's Terminal pane (an MCP tool of a `terminal` server with a
`command` input) is read with the Bash rules. NotebookEdit is read like Write.

This guard is a seatbelt, not the boundary. Text rules cannot be complete (a
script file, a quoted verb, a variable); the CLI is the authority: every
human-only command asks for the human's passphrase at a terminal
(nu_sdlc/human.py), and the gate checks that every human-only effect cites it.

Blocked, in order of precedence:

  human-only     Anything only a human may do, whichever tool carries it:
                 `nu-sdlc decision resolve`, `nu-sdlc verify mark`,
                 `nu-sdlc signoff`, `nu-sdlc pause`, `nu-sdlc resume`,
                 `nu-sdlc profile set`, `nu-sdlc pr open`,
                 `nu-sdlc transition <id> Abandoned`, `nu-sdlc human enroll`,
                 `nu-sdlc human audit`, `nu-sdlc install` with `--assets`,
                 `--mcp`, `--user` or `--progress`, and any
                 text writing an `Operator-Signoff:` line -- including via
                 `nu-sdlc new review --body`. The human runs these in a
                 terminal, not through an agent. (AGENTS.md rules 5, 7.)
  shadow         In a product repo (not the nu-sdlc checkout itself): creating
                 nu_sdlc/, nu_sdlc.py, sitecustomize.py, usercustomize.py or a
                 .pth file at the project root, which would load in place of
                 the CLI and this guard.
  destructive    `git push --force`, `git reset --hard`, `git checkout -- .`,
                 `git restore .`, `git clean -f`, `git branch -D`, `rm -r`
                 of / ~ . or anything under nu-sdlc/, `mv` of anything
                 under nu-sdlc/.
  outward        `git push` in any form, a git alias defined with `-c alias.` or
                 `git config ... alias.`, `gh pr create`, `gh pr merge`,
                 `gh pr ready`, and `gh api` calls that create or merge a pull
                 request or write a git ref. A human pushes the story branch
                 and opens the pull request with `nu-sdlc pr open`; a human
                 merges it. Only branch protection on the host stops a push
                 by another route.
  self-modify    Writes to .claude/settings*.json, .claude/agents/,
                 .claude/skills/, .claude/hooks/, .mcp.json, or an installed
                 nu_sdlc under site-packages -- an agent may not change its own
                 hooks, definitions, skills or MCP servers. Those are edited in
                 the nu-sdlc checkout and re-installed.
  cli-owned      Writes to INDEX.md, config.json, decisions.jsonl,
                 stage-registry.json, .ledger/, pr/ or interviews/ under a state
                 root, by any tool. (config.json holds operator_signoff_for;
                 interviews/ holds what the human said, cited as a basis.)
  rule 1         Under epics/ stories/ reviews/: new content carrying a
                 `Status:` / `Verified:` / `Operator-Signoff:` line (plain or
                 `**bold**`) or an artifact id header. For Bash, only when a
                 write idiom is present; `python3 -m nu_sdlc ...` is exempt.
  delivery       Under epics/ stories/ reviews/: a `> **Branch:**`, `> **Base-SHA:**`
                 or `> **PR:**` header line. `nu-sdlc branch start` and the pull
                 request commands write them; the verify floor and `pr sync`
                 trust them.
  review         Under reviews/: a `> **Story:**`, `**Author:**`, `**Reviewer:**`
                 or `**Verdict:**` header line; `nu-sdlc new review` writes them.
                 For Bash, any write idiom with one of those bold fields.
  tier           An Edit that changes `> **Tier:**` to a looser tier, or
                 removes the line (AGENTS.md rule 2: tier only tightens).
                 Tightening is allowed -- the Architect seat sets Tier by hand.

Everything else is allowed: story bodies, `Verify:` lines, code, docs,
reads of any kind.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath

STATE_DIR = "nu-sdlc"
_ARTIFACT_DIRS = {"epics", "stories", "reviews"}
_CLI_OWNED_DIRS = {".ledger", "pr", "interviews"}
_CLI_OWNED_FILES = {"INDEX.md", "config.json", "decisions.jsonl", "stage-registry.json", "baseline.json"}
_TIER_ORDER = {"autonomous": 0, "async-review": 1, "hard-gate": 2}

_PROTECTED = re.compile(r"(?:\*\*)?(Status|Verified|Operator-Signoff):(?:\*\*)?")
_SIGNOFF = re.compile(r"Operator-Signoff:")
_DELIVERY_FIELD = re.compile(r"\*\*(?:Branch|Base-SHA|PR|Origin):\*\*")   # bold only: a story body may say "PR:"
# a python that runs the reply counter: the hook module itself, or a call in `-c` / a heredoc.
# A test run or a grep that only names it passes.
_REPLY_COUNT = re.compile(
    r"\bpython[\d.]*\s[^;&|\n]*(?:nu_sdlc\._hooks\.human_turn\b|_hooks/human_turn\.py)"
    r"|\bpython[\d.]*\b[\s\S]*\bhuman_turn(?:\.main)?\s*\("
)
# a nu-sdlc CLI call in a command that also sets or clears the session marker or moves the human store
_SESSION_MARKER = re.compile(r"\b(?:NU_SDLC_HUMAN_STORE|CLAUDECODE)\b")
_ANY_CLI_CALL = re.compile(r"python[\d.]*\s+(?:-\w+\s+)*-m\s+nu_sdlc\b|(?<![\w/.-])nu-sdlc\s+[a-z]")   # also after `VAR=x`
# state files by their bare names: after a `cd` into the state folder the path no longer says `nu-sdlc/`
_CLI_OWNED_BARE = re.compile(
    r"(?<![\w-])\.ledger\b|\bhuman-turns\b|\bdecisions\.jsonl\b|\bEP-[0-9A-Z]+\.jsonl\b|nu-sdlc/(?:interviews|pr)\b"
)
_ID_HEADER = re.compile(r"#\s*(EP|US|RV)-[0-9A-Z]{12}:")
_TIER_LINE = re.compile(r"\*\*Tier:\*\*\s*([a-z-]+)")
_WRITE_IDIOM = re.compile(r"(?<![0-9&<])>{1,2}(?!&)|\btee\b|\bsed\s+(?:-\w*i|--in-place)|\bperl\s+-\w*i")
# The bare command only counts in command position: the state folder is also named `nu-sdlc`,
# so `sed -i ... nu-sdlc y` must not pass as a CLI call.
_NU_SDLC_CLI = re.compile(r"python3?\s+-m\s+nu_sdlc\b|(?:^\s*|[;&|]\s*)(?:\S*/)?nu-sdlc\s+[a-z-]")
_ARG = r"(?:'[^']*'|\"[^\"]*\"|\S+)"   # one shell word, quoted or not
_HUMAN_ONLY_CLI = re.compile(   # any python, `nu_sdlc.cli`, and `--root <path>` before the verb
    r"(?:python[\d.]*\s+(?:-\w+\s+)*-m\s+nu_sdlc(?:\.cli)?|\bnu-sdlc)(?:\s+--root(?:=|\s+)" + _ARG + r")*"
    r"\s+(?:decision\s+resolve|verify\s+mark|signoff|pause|resume|profile\s+set|pr\s+open|human\s+(?:enroll|audit)"
    r"|install\b[^;&|\n]*?\s--(?:assets|mcp|user|progress)\b"
    r"|transition\s+" + _ARG + r"\s+[\"']?Abandoned\b)"
)
_OUTWARD = re.compile(          # any git option may stand before `push`
    r"\bgit(?:\s+(?:-[cC]\s+" + _ARG + r"|--?[\w-]+(?:=" + _ARG + r")?))*\s+push\b"
    r"|\bgh\s+pr\s+(?:create|merge|ready)\b"
    # push by another spelling: an alias defined in the command or in the git config
    r"|\bgit\b[^;&|\n]*\s-c\s*[\"']?alias\."
    r"|\bgit\s+config\b[^;&|\n]*\balias\."
    # the REST API: a write (a method other than GET, or a field) to pull requests, merges, refs or
    # contents (a commit made on the host, no push needed)
    r"|\bgh\s+api\b(?=[^;&|\n]*(?:/pulls\b|/merges\b|/git/refs\b|/merge\b|/contents\b))"
    r"(?=[^;&|\n]*\s(?:-X\s*|--method[\s=]+)[\"']?(?!GET\b)[A-Za-z]|[^;&|\n]*\s(?:-[fF]|--(?:raw-)?field|--input)\b)"
    # the GraphQL API: a mutation that opens or merges a pull request, commits, or writes a ref
    r"|\bgh\s+api\s+graphql\b[^;&|\n]*\b(?:createPullRequest|mergePullRequest|enablePullRequestAutoMerge"
    r"|markPullRequestReadyForReview|createRef|updateRef|updateRefs|createCommitOnBranch|mergeBranch)\b"
)
# a command that is `git ... commit` (any git option before the verb, as for push)
_COMMIT = re.compile(r"(?:\w+=\S*\s+)*git(?:\s+(?:-[cC]\s+" + _ARG + r"|--?[\w-]+(?:=" + _ARG + r")?))*\s+commit\b")
_GATE_LINES = 5
_DESTRUCTIVE = re.compile(
    r"\bgit\s+push\b[^\n;&|]*(?:\s-f\b|\s--force\b|\s--force-with-lease\b|\s--force-if-includes\b|\s\+\w)"
    r"|\bgit\s+reset\s+--hard\b"
    r"|\bgit\s+checkout\s+(?:--\s+)?(?:\.(?:\s|$)|[^\s;&|]*nu-sdlc)"
    r"|\bgit\s+restore\s+(?:--\s+)?(?:\.(?:\s|$)|[^\s;&|]*nu-sdlc)"
    r"|\bgit\s+clean\s+-\w*f"
    r"|\bgit\s+branch\s+-D\b"
    r"|\brm\s+(?:-\w*r\w*\s+|-\w*f\w*\s+)+(?:/|~|\$HOME|\.)(?:\s|$)"
    r"|\b(?:rm|mv)\s+[^\n;&|]*?(?<![\w-])nu-sdlc(?![\w-])"
)
# Files an agent may read but never write, by any means. Any command segment that names one of
# these and does not start with a read-only verb is blocked -- an allowlist, so `cp`, `rsync`,
# `truncate`, `chmod`, a python one-liner or a heredoc are all covered without being enumerated.
# also the MCP server list, the hooks folder and the guard's own installed copy; the guard's source
# in a nu-sdlc checkout (nu_sdlc/_hooks/) stays editable: that is how the guard is developed
_SELF_MODIFY_PATH = re.compile(
    r"\.claude(?:/(?:settings(?:\.local)?\.json|agents(?:/|\b)|skills(?:/|\b)|hooks(?:/|\b)|\*)|(?=\s|$))"
    r"|(?<![\w.-])\.mcp\.json\b"
    r"|(?:site|dist)-packages/nu_sdlc\b"
    # git's own config and hooks: an alias, a hooks path or a hook runs outside this guard, the human's commits too
    r"|(?<![\w.-])\.git/(?:config\b|hooks(?:/|\b))"
)
# An MCP tool that opens, changes or merges a pull request, or pushes files, on any server; and on a
# git host's server (its name holds `git`: github, gitlab, gitea) also a push, a merge, a fork or a
# write of a file, branch or repository. A database branch or a drive file is no git push.
_MCP_OUTWARD_ANY = re.compile(r"pull_request|merge_request|push_files")
_MCP_OUTWARD_GIT = re.compile(r"push|merge|fork|(?:create|update|delete)_(?:or_update_)?(?:file|branch|repository)s?$")
_MCP_READ = re.compile(r"^(?:get|list|search|read)_|_read$|^(?:get|list|search|read)$")
_REVIEW_FIELD = re.compile(r"\*\*(?:Verdict|Author|Reviewer|Story):\*\*")
_CLI_OWNED_PATH = re.compile(r"nu-sdlc/(?:INDEX\.md|config\.json|decisions\.jsonl|stage-registry\.json|baseline\.json|\.ledger\b|pr/|interviews/|\*)")
_READ_ONLY_VERBS = {
    "cat", "less", "more", "head", "tail", "grep", "rg", "egrep", "fgrep", "ls", "find", "wc", "diff",
    "stat", "file", "jq", "yq", "md5sum", "sha256sum", "sort", "cut", "awk", "tr", "echo",
    "printf", "test", "[", "true", "cd", "pwd", "which", "type", "python3", "python",
}
_READ_ONLY_GIT = {"diff", "log", "status", "show", "blame", "ls-files"}
# `sed -n` that only prints lines: one line number or a range of them, the `p` command, then plain
# file names. Any other sed stays a write: `-i` and the `w` command write files. Line numbers only:
# with a regex address (`/re/`) sed and this pattern do not end the regex at the same `/` (`\/`, a
# `/` inside brackets), so a `w` command can hide in what looks like a second address. A file name
# is a short list of safe characters and never starts with `-`: GNU sed takes an option after the
# file names, and `&`, `$(` or a backtick would start a second command.
_SED_PRINT = re.compile(r"sed\s+-n\s+(?:'(?:\d+|\$)(?:,(?:\d+|\$))?p'|\d+(?:,\d+)?p)"
                        r"(?:\s+(?!-)[\w./*@%+,:~-]+)+(?:\s+2>(?:/dev/null|&1))?")
# A look-alike of the CLI at a product repo's root: `python3 -m nu_sdlc` (this hook too) would load it,
# since Python puts the working folder first on its path. Relative to the project root.
_SHADOW_NAME = re.compile(r"nu_sdlc(?:/.*)?|nu_sdlc\.py|sitecustomize\.py|usercustomize\.py|[^/]+\.pth")
_SHADOW_BASH = re.compile(
    r"(?<![\w./-])(?:\./)?(?:nu_sdlc/|nu_sdlc\.py\b|(?:site|user)customize\.py\b|[\w.-]+\.pth\b)"
    r"|\b(?:mkdir|cp|mv|ln|rsync|touch)\b[^;&|\n]*\s(?:\./)?nu_sdlc/?(?=\s|$)"
)
_SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||[;|\n]|(?<![>&])&(?![>&]))\s*")
_PY_WRITE = re.compile(r"open\([^)]*['\"](?:w|a|x|r\+|w\+|a\+)['\"]|write_text|write_bytes|shutil\.|os\.(?:remove|unlink|rename|replace|truncate)|Path\([^)]*\)\.(?:unlink|rename|replace)")


_SEPARATOR = re.compile(r"&&|\|\||[;|\n]|(?<![>&])&(?![>&])")   # a lone `&` starts a second command too
# With any of these the shell does not read quotes the plain way: a command inside the quotes
# (`$(`, a backtick), `$'..'` with its own escapes, a heredoc body, a comment that may hold a quote.
_NOT_PLAIN_QUOTING = re.compile(r"\$\(|`|\$'|<<|#")
# What makes a command that starts with a read verb more than a read. In any of them: a redirect
# to a file (`2>file`, `&>file`; `2>&1` and `/dev/null` are no file) and a command the shell runs
# inside it (`$(..)`, a backtick, `<(..)`, zsh `=(..)`). The guard cannot tell which file a
# redirect names, so one redirect in a command that names a protected file is enough.
_SHELL_ACTS = re.compile(r">{1,2}(?!>)(?!&\d)(?!\s*/dev/null(?:\s|$))|\$\(|`|[<=]\(")
# Per verb: the options that run a command or name an output file. `uniq` is no read verb at all:
# its second file is its output.
_VERB_ACTS = {
    "find": re.compile(r"\s-(?:exec|execdir|ok|okdir|delete|fprint\w*|fls)\b"),
    "awk": re.compile(r"system|getline|[|>]|\s-(?:[opd]|-pretty-print|-profile|-dump-variables)"),
    "sort": re.compile(r"\s(?:-\w*o|--output)"),
    "yq": re.compile(r"\s(?:-\w*i|--in-?place)"),
    "rg": re.compile(r"\s--(?:pre|hostname-bin)\b"),
    "less": re.compile(r"\s(?:-\w*[oO]|--(?i:log-file))"),
    "git": re.compile(r"\s--output\b"),
}


def _split_outside_quotes(cmd: str) -> list[str] | None:
    """The command cut at the separators that stand outside quotes, so `grep 'a|b' file` is one
    command. None when the quoting is not plain or a quote never closes: the caller then cuts at
    every separator, which can only block more."""
    if _NOT_PLAIN_QUOTING.search(cmd):
        return None
    parts, start, i, quote = [], 0, 0, ""
    while i < len(cmd):
        c = cmd[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1                      # an escaped character inside double quotes
            elif c == quote:
                quote = ""
        elif c == "\\":
            i += 1                          # an escaped character outside quotes, a quote included
        elif c in "'\"":
            quote = c
        else:
            m = _SEPARATOR.match(cmd, i)
            if m:
                parts.append(cmd[start:i])
                start = i = m.end()
                continue
        i += 1
    if quote:
        return None
    return parts + [cmd[start:]]


def _segments(cmd: str) -> list[str]:
    parts = _split_outside_quotes(cmd)
    if parts is None:
        parts = _SEGMENT_SPLIT.split(cmd)
    return [s for s in parts if s.strip()]


def _read_only_segment(seg: str) -> bool:
    toks = seg.strip().split()
    if not toks:
        return True
    verb = toks[0].rsplit("/", 1)[-1]
    if verb in ("sudo", "env", "time", "nice"):
        toks = toks[1:]
        verb = toks[0].rsplit("/", 1)[-1] if toks else ""
    if verb == "sed":
        return _SED_PRINT.fullmatch(seg.strip()) is not None
    if _WRITE_IDIOM.search(seg) or _SHELL_ACTS.search(seg):   # `echo x > protected` is a write
        return False
    if verb in _VERB_ACTS and _VERB_ACTS[verb].search(seg):
        return False
    if verb == "git":
        return len(toks) > 1 and toks[1] in _READ_ONLY_GIT
    if verb in ("python", "python3"):
        # the nu-sdlc CLI is allowed; any other python touching the path is a write until proven otherwise
        return bool(re.match(r"python3?\s+-m\s+nu_sdlc\b", seg.strip()))
    return verb in _READ_ONLY_VERBS


def _touches_protected_unsafely(cmd: str, path_re: re.Pattern) -> bool:
    for seg in _segments(cmd):
        if path_re.search(seg) and not _read_only_segment(seg):
            return True
    # a heredoc / multi-line python body that names the path
    if path_re.search(cmd) and _PY_WRITE.search(cmd):
        return True
    return False

R_HUMAN_ONLY = ("Human-only action: decision resolve, verify mark, signoff, pause, resume, profile set, pr open, "
                "transition <id> Abandoned, human enroll, human audit, install with --assets, --mcp, --user or "
                "--progress, and any "
                "`Operator-Signoff:` line are done by a human in a terminal, never by an agent "
                "(AGENTS.md rules 5 and 7): the CLI asks for the human's passphrase at a terminal. Defer with "
                "`nu-sdlc decision defer` and continue on other work.")
R_DESTRUCTIVE = ("Destructive command blocked: force-push, hard reset, discarding the working tree, "
                 "branch -D, or rm/mv of the workspace or anything under nu-sdlc/ are human decisions.")
R_OUTWARD = ("Outward action blocked: an agent does not push a branch and does not open, merge or mark ready a "
             "pull request. Write the record with `nu-sdlc pr preview <US-id>` and stop; a human runs "
             "`nu-sdlc pr open <US-id>` in a terminal.")
R_DELIVERY = ("The Branch, Base-SHA and PR header fields are written only by `nu-sdlc branch start` and the "
              "pull request commands, and Origin only by `nu-sdlc new --field` and `nu-sdlc adopt`, never by "
              "hand. The verify floor, `nu-sdlc pr sync` and the interview gate trust them.")
R_SESSION_MARKER = ("A nu-sdlc command does not run with CLAUDECODE or NU_SDLC_HUMAN_STORE set, cleared or changed "
                    "in the same command. Neither makes a process a human: a human-only command asks for the "
                    "human's passphrase at a terminal.")
R_SHADOW = ("A file named nu_sdlc/, nu_sdlc.py, sitecustomize.py, usercustomize.py or *.pth at the project root "
            "would load in place of the nu-sdlc CLI and this guard (Python puts the working folder first on its "
            "path). The nu-sdlc code lives in the nu-sdlc checkout; change it there.")
R_REPLY_COUNT = ("The count of the human's replies is written by the Claude Code reply hook only. An agent does "
                 "not count a reply for the human: show the read-back and wait for the human's own yes.")
R_SELF_MODIFY = ("An agent may not modify its own hooks, agent definitions, skills or MCP servers "
                 "(.claude/settings*.json, .claude/agents/, .claude/skills/, .claude/hooks/, .mcp.json, an "
                 "installed nu_sdlc), nor git's own .git/config and .git/hooks/. Change them in the nu-sdlc "
                 "checkout and run `nu-sdlc install`; git's settings are a human's.")
R_REVIEW_FIELD = ("A review's Story, Author, Reviewer and Verdict header fields are written only by "
                  "`nu-sdlc new review`, never by hand. Its findings stay editable; a new verdict is a new review.")
R_CLI_OWNED = ("This file under nu-sdlc/ is owned by the nu-sdlc CLI (INDEX.md, config.json, "
               "decisions.jsonl, stage-registry.json, baseline.json, .ledger/, pr/, interviews/). Use `python3 -m nu_sdlc index` / "
               "`decision` / `interview` / `log` / `install` / `adopt` instead of editing it directly.")
R_RULE_1 = ("AGENTS.md rule 1: ids, Status:, Verified: and Operator-Signoff: lines are written only by "
            "`python3 -m nu_sdlc` (new / transition / verify / gate), never by hand. Use the CLI.")
R_TIER = "AGENTS.md rule 2: a tier may only tighten (autonomous -> async-review -> hard-gate), never loosen."
R_MCP_ARTIFACT = ("A state artifact under epics/, stories/ or reviews/ is written by the nu-sdlc CLI, or edited with "
                  "Edit or Write where the guard can read the change; never through an MCP tool.")
R_GATE = ("The gate fails, so the commit is refused (AGENTS.md rule 1: the gate runs before every commit). "
          "Run `nu-sdlc gate`, fix what it reports, and commit again. First violations:")


def _gate_problems(cwd: str) -> list[str]:
    """The plain gate's violations for the project root, or [] when the root has no state folder.
    Fails open: any error inside the check allows the commit and never crashes the hook.
    The guard is not a git hook, so `git commit --no-verify` is checked like any other commit."""
    try:
        import os
        from pathlib import Path

        from nu_sdlc import artifacts, gate
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".")
        if not (artifacts.state_root(root) / "config.json").is_file():
            return []
        return gate.run(root)
    except (Exception, SystemExit):
        return []


def _state_root_relation(file_path: str) -> str:
    """'cli-owned' | 'outside' | the artifact folder: 'epics', 'stories' or 'reviews'."""
    parts = PurePath(file_path).parts
    for i in range(len(parts) - 2, -1, -1):  # last occurrence: this repo is itself named nu-sdlc
        if parts[i] != STATE_DIR:
            continue
        rest = parts[i + 1:]
        if not rest:
            return "outside"
        if rest[0] in _CLI_OWNED_DIRS or (len(rest) == 1 and rest[0] in _CLI_OWNED_FILES):
            return "cli-owned"
        if rest[0] in _ARTIFACT_DIRS and len(rest) >= 2:
            return rest[0]
        return "outside"
    return "outside"


def _carries_protected(text: str) -> bool:
    return bool(_PROTECTED.search(text) or _ID_HEADER.search(text))


def _tier_loosened(old: str, new: str) -> bool:
    mo, mn = _TIER_LINE.search(old or ""), _TIER_LINE.search(new or "")
    if mo and not mn:
        return True        # the line is gone: the story falls back to tier_default, which may be looser
    if not (mo and mn):
        return False
    o, n = _TIER_ORDER.get(mo.group(1)), _TIER_ORDER.get(mn.group(1))
    return o is not None and n is not None and n < o


def _product_root(cwd: str) -> str | None:
    """The project root when it is a product repo; None in the nu-sdlc checkout this guard runs from
    (where nu_sdlc/ is the source being developed) or when the root is unknown."""
    import os
    root = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    if not root:
        return None
    root = os.path.realpath(root)
    return None if root == os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..")) else root


def _shadows_cli(file_path: str, cwd: str) -> bool:
    """A Write that creates a look-alike of the CLI at the root of a product repo."""
    import os
    root = _product_root(cwd)
    if root is None or not file_path:
        return False
    rel = os.path.relpath(os.path.realpath(os.path.join(root, file_path)), root).replace("\\", "/")
    return bool(_SHADOW_NAME.fullmatch(rel))


def _decide_bash(cmd: str, cwd: str = "") -> tuple[int, str]:
    if not cmd:
        return 0, ""
    if _HUMAN_ONLY_CLI.search(cmd) or (_SIGNOFF.search(cmd) and (_WRITE_IDIOM.search(cmd) or _NU_SDLC_CLI.search(cmd))):
        return 2, R_HUMAN_ONLY
    if _REPLY_COUNT.search(cmd):
        return 2, R_REPLY_COUNT
    if _SESSION_MARKER.search(cmd) and _ANY_CLI_CALL.search(cmd):
        return 2, R_SESSION_MARKER
    if _DESTRUCTIVE.search(cmd):
        return 2, R_DESTRUCTIVE
    if _OUTWARD.search(cmd):
        return 2, R_OUTWARD
    if _touches_protected_unsafely(cmd, _SELF_MODIFY_PATH):
        return 2, R_SELF_MODIFY
    if _product_root(cwd) and _touches_protected_unsafely(cmd, _SHADOW_BASH):
        return 2, R_SHADOW
    if _touches_protected_unsafely(cmd, _CLI_OWNED_PATH) or _touches_protected_unsafely(cmd, _CLI_OWNED_BARE):
        return 2, R_CLI_OWNED
    if any(_COMMIT.match(seg.strip()) for seg in _segments(cmd)):
        errs = _gate_problems(cwd)
        if errs:
            return 2, "\n  ".join([R_GATE, *errs[:_GATE_LINES]])
    if _NU_SDLC_CLI.search(cmd):
        return 0, ""
    if _WRITE_IDIOM.search(cmd) and _carries_protected(cmd):
        return 2, R_RULE_1
    if _WRITE_IDIOM.search(cmd) and _DELIVERY_FIELD.search(cmd):
        return 2, R_DELIVERY
    if _WRITE_IDIOM.search(cmd) and _REVIEW_FIELD.search(cmd):
        return 2, R_REVIEW_FIELD
    return 0, ""


def _decide_write(tool: str, inp: dict, cwd: str = "") -> tuple[int, str]:
    file_path = inp.get("file_path") or inp.get("notebook_path") or ""
    if _shadows_cli(file_path, cwd):
        return 2, R_SHADOW
    if tool == "Write":
        edits = [("", inp.get("content") or "")]
    elif tool == "NotebookEdit":
        edits = [("", inp.get("new_source") or "")]
    elif tool == "Edit":
        edits = [(inp.get("old_string") or "", inp.get("new_string") or "")]
    else:
        edits = [((e or {}).get("old_string") or "", (e or {}).get("new_string") or "") for e in inp.get("edits") or []]
    new_text = "\n".join(n for _, n in edits)
    if _SIGNOFF.search(new_text):
        return 2, R_HUMAN_ONLY
    if _SELF_MODIFY_PATH.search(file_path.replace("\\", "/")):
        return 2, R_SELF_MODIFY
    relation = _state_root_relation(file_path)
    if relation == "outside":
        return 0, ""
    if relation == "cli-owned":
        return 2, R_CLI_OWNED
    if _carries_protected(new_text):
        return 2, R_RULE_1
    if _DELIVERY_FIELD.search(new_text):
        return 2, R_DELIVERY
    if relation == "reviews" and _REVIEW_FIELD.search(new_text):
        return 2, R_REVIEW_FIELD
    if any(_tier_loosened(o, n) for o, n in edits):
        return 2, R_TIER
    return 0, ""


def _strings(value) -> list[str]:
    """Every string inside an MCP tool's input, however deep."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _decide_mcp(tool: str, inp: dict, cwd: str = "") -> tuple[int, str]:
    server, _, name = tool[len("mcp__"):].rpartition("__")
    server, name = server.lower(), name.lower()
    if _MCP_READ.search(name):
        return 0, ""
    if "terminal" in f"{server}__{name}" and isinstance(inp.get("command"), str):
        # a command typed into the user's Terminal pane runs as if the human typed it: the Bash rules apply
        rc, reason = _decide_bash(inp["command"], str(inp.get("cwd") or cwd))
        if rc:
            return rc, reason
    strings = _strings(inp)
    if any(_SIGNOFF.search(s) for s in strings):
        return 2, R_HUMAN_ONLY
    if _MCP_OUTWARD_ANY.search(name) or ("git" in server and _MCP_OUTWARD_GIT.search(name)):
        return 2, R_OUTWARD
    for s in strings:
        if "\n" in s or not ("/" in s or "\\" in s):
            continue                                  # not a path
        path = s.replace("\\", "/")
        if _SELF_MODIFY_PATH.search(path):
            return 2, R_SELF_MODIFY
        relation = _state_root_relation(path)
        if relation == "cli-owned" or _CLI_OWNED_PATH.search(path):
            return 2, R_CLI_OWNED
        if relation in _ARTIFACT_DIRS:
            return 2, R_MCP_ARTIFACT
    return 0, ""


def decide(payload: dict) -> tuple[int, str]:
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        return 0, ""
    cwd = str(payload.get("cwd") or "")
    if tool == "Bash":
        return _decide_bash(inp.get("command") or "", cwd)
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return _decide_write(tool, inp, cwd)
    if tool.startswith("mcp__"):
        return _decide_mcp(tool, inp, cwd)
    return 0, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError, OSError):
        return 0
    if not isinstance(payload, dict):
        return 0
    rc, reason = decide(payload)
    if rc == 2:
        sys.stderr.write(reason + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
