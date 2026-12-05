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
                 `--mcp`, `--user` or `--progress`, `nu-sdlc release record`, and any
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
  remote         `git remote` with add, remove, rm, rename, set-url or
                 set-head, and a `git config` write to a `remote.*` key (a
                 value, --add, --unset, --unset-all, --replace-all,
                 --rename-section, --remove-section, `config set|unset`);
                 the verb is read the shell's way, so `git "remote" add`
                 counts. The remote decides `integration` and where a push
                 goes. A seatbelt: a script or an edit of git's config by
                 another route is not read here; the CLI keeps a story that
                 started under `pr`, or has a pull request on record, on
                 `pr sync` whatever the remote says now.
  merge          `git merge`, or `git pull` of a local ref (`pull . <ref>`,
                 `pull <path> <ref>`), while the checkout is on the base
                 branch, unless every branch it names is a story's recorded
                 branch whose read-only release check (`gate --release
                 --story <id> --check`) is clean. Judged as if on the base
                 branch when the same command also switches or checks out a
                 branch, runs `cd`, a subshell, `sh -c`, `eval`, `-C`,
                 `--git-dir` or `--work-tree`, or when the place it runs
                 cannot be told. The base branch itself (or `origin/<base>`)
                 passes in every form: that moves a story's branch. `--abort`,
                 `--continue`, `--quit` and a plain merge on a story's branch
                 pass. A seatbelt, not the boundary: `cherry-pick`, `rebase`,
                 `reset`, `branch -f`, `update-ref`, `fetch . a:b`, a plain
                 commit on the base branch or a script still move it unread.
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
                 or `**Verdict:**` header line, or a field the CLI stamps (`Kind`,
                 `Commit`, `Paths-SHA1`, `Request`, `Findings-SHA256`, `Scope-Paths`,
                 `Epic`); `nu-sdlc new review` writes them. For Bash, any write idiom
                 with one of the first four bold fields, or with a stamped one when the
                 command names `reviews`.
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
# bold only: a story body may say "PR:". Blast-Radius changes through `nu-sdlc field`, which logs it
_DELIVERY_FIELD = re.compile(r"\*\*(?:Branch|Base-SHA|PR|Origin|Blast-Radius):\*\*")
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
    r"|release\s+record|review\s+restamp"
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
# a change of a git remote: the remote decides `integration` (pr or local) and where a push goes
_REMOTE_CHANGE = re.compile(
    r"\bgit(?:\s+(?:-[cC]\s+" + _ARG + r"|--?[\w-]+(?:=" + _ARG + r")?))*\s+remote(?:\s+-\S+)*"
    r"\s+(?:add|remove|rm|rename|set-url|set-head)\b"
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
# the fields the CLI stamps on a review (reviews.py): refused in a review file, and in a Bash write
# that names a reviews/ folder (a `**Commit:**` line in a changelog is no review field)
_REVIEW_STAMP = re.compile(r"\*\*(?:Kind|Commit|Paths-SHA1|Request|Findings-SHA256|Scope-Paths|Epic):\*\*")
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
                "--progress, release record, review restamp, and any "
                "`Operator-Signoff:` line are done by a human in a terminal, never by an agent "
                "(AGENTS.md rules 5 and 7): the CLI asks for the human's passphrase at a terminal. Defer with "
                "`nu-sdlc decision defer` and continue on other work.")
R_DESTRUCTIVE = ("Destructive command blocked: force-push, hard reset, discarding the working tree, "
                 "branch -D, or rm/mv of the workspace or anything under nu-sdlc/ are human decisions.")
R_OUTWARD = ("Outward action blocked: an agent does not push a branch and does not open, merge or mark ready a "
             "pull request. Write the record with `nu-sdlc pr preview <US-id>` and stop; a human runs "
             "`nu-sdlc pr open <US-id>` in a terminal.")
R_REMOTE = ("An agent does not add, remove, rename or repoint a git remote: the remote decides whether "
            "stories merge through pull requests (`integration`) and where a push goes. A human changes it.")
R_DELIVERY = ("The Branch, Base-SHA and PR header fields are written only by `nu-sdlc branch start` and the "
              "pull request commands, Origin only by `nu-sdlc new --field` and `nu-sdlc adopt`, and Blast-Radius "
              "only by `nu-sdlc new --field` and `nu-sdlc field` (which logs the change), never by hand. The "
              "verify floor, `nu-sdlc pr sync`, the interview gate and the release gate trust them.")
R_MERGE = ("An agent merges into the base branch only as the integrator does: a story's recorded branch whose "
           "release gate passed on its tip (`nu-sdlc gate --release --story <US-id> --check`). Any other merge "
           "onto the base branch is a human's.")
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
R_REVIEW_FIELD = ("A review's Story, Epic, Author, Reviewer, Verdict, Kind, Commit, Paths-SHA1, Request, "
                  "Findings-SHA256 and Scope-Paths header fields are written only by `nu-sdlc new review`, never by "
                  "hand; a new verdict is a new review.")
R_REVIEW_RECORDED = ("Refused: a recorded review is not edited; record a new review (`nu-sdlc review request`, then "
                     "`nu-sdlc new review`). The CLI logged the file's hash when it wrote it, and an edit blocks the "
                     "story until a human runs `nu-sdlc review restamp <RV-id>`.")
R_STATE_DIR = ("A shell command inside the state folder nu-sdlc/ (a `cd`, `pushd` or `git -C` into it, or run from "
               "it) only reads; and the ledger file events.jsonl is written only by the CLI. Use `python3 -m nu_sdlc` "
               "for every change of state.")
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


_GIT_ARG_OPTS = ("-c", "-C", "--git-dir", "--work-tree", "--namespace")
_WRAPPERS = ("sudo", "env", "time", "nice", "command", "exec")


def _git_call(seg: str) -> tuple[str, list[str], str | None] | None:
    """(verb, its arguments, the `-C` folder) when the segment runs git, words read the shell's way
    (so `git "remote" add` is `remote`); else None."""
    import shlex
    try:
        toks = shlex.split(seg)
    except ValueError:
        toks = seg.split()
    i = 0
    while i < len(toks) and (toks[i] in _WRAPPERS or re.match(r"^[A-Za-z_]\w*=", toks[i])):
        i += 1
    if i >= len(toks) or toks[i].rsplit("/", 1)[-1] != "git":
        return None
    i, cdir = i + 1, None
    while i < len(toks) and toks[i].startswith("-"):
        if toks[i] in _GIT_ARG_OPTS:
            cdir = toks[i + 1] if toks[i] == "-C" and i + 1 < len(toks) else cdir
            i += 2
        else:
            i += 1
    return (toks[i], toks[i + 1:], cdir) if i < len(toks) else None


_CONFIG_WRITES = ("--add", "--unset", "--unset-all", "--replace-all", "--rename-section", "--remove-section")
_CONFIG_WRITE_VERBS = ("set", "unset", "rename-section", "remove-section")      # `git config set ...`, git 2.46+
_CONFIG_ARG_OPTS = ("-f", "--file", "--blob", "--type", "--default", "--comment", "-t")


def _changes_remote(verb: str, args: list[str]) -> bool:
    """`git remote add|remove|rm|rename|set-url|set-head`, or a `git config` write to a `remote.*` key."""
    if verb == "remote":
        return next((a for a in args if not a.startswith("-")), "") in ("add", "remove", "rm", "rename",
                                                                         "set-url", "set-head")
    if verb != "config":
        return False
    write, words, skip = False, [], False
    for a in args:
        if skip:
            skip = False
        elif a in _CONFIG_WRITES:
            write = True
        elif a in _CONFIG_ARG_OPTS:
            skip = True
        elif not a.startswith("-"):
            words.append(a)
    if words and words[0] in _CONFIG_WRITE_VERBS:
        write, words = True, words[1:]
    return bool(words) and words[0].lower().startswith("remote.") and (write or len(words) >= 2)


def _remote_change(cmd: str) -> bool:
    return any((call := _git_call(seg)) and _changes_remote(call[0], call[1]) for seg in _segments(cmd))


_MERGE_ARG_OPTS = ("-m", "-F", "-s", "-X", "--strategy", "--strategy-option", "--file", "--message", "--into-name",
                   "--cleanup")


# a `git merge` or `git pull` anywhere in the text, with what follows it up to a quote or a separator:
# what the word-by-word reading below cannot reach (inside `$(..)`, backticks, `eval`) is read from here
_MERGE_TEXT = re.compile(r"\bgit(?:\s+(?:-[cC]\s+\S+|--?[\w-]+(?:=\S+)?))*\s+(merge|pull)(?=[\s;&|)'\"`]|$)"
                         r"([^;&|\n)'\"`]*)")
# words that move the checkout, or run git elsewhere, in the same command: the merge is then judged
# as if the checkout were on the base branch (where it may well be by the time it runs)
_MOVE_CONTEXT = re.compile(
    r"\bgit\b[^;&|\n]*?\s(?:switch|checkout)\b"
    r"|(?:^|[\s;&|(])(?:cd|pushd|popd)(?=\s|$|;)"
    r"|[()`]|\$\(|\beval\b|\b(?:sh|bash|zsh|dash|ksh)\s+-\w*c\b"
    r"|\s-C(?=\s|$)|--git-dir|--work-tree|\bGIT_DIR=|\bGIT_WORK_TREE="
)
_SHELLS = ("sh", "bash", "zsh", "dash", "ksh")


def _shell_inner(seg: str) -> str | None:
    """The command string of `sh -c '...'` (any shell named in `_SHELLS`) or of `eval ...`."""
    import shlex
    try:
        toks = shlex.split(seg)
    except ValueError:
        return None
    if toks and toks[0] == "eval":
        return " ".join(toks[1:])
    if toks and toks[0].rsplit("/", 1)[-1] in _SHELLS:
        for i, t in enumerate(toks[1:-1], 1):
            if t.startswith("-") and "c" in t[1:]:
                return toks[i + 1]
    return None


def _merge_calls(cmd: str) -> list[tuple[str, list[str], str | None]]:
    """(merge or pull, its arguments, the `-C` folder) for each one in the command."""
    import shlex
    calls: list[tuple[str, list[str], str | None]] = []
    for seg in _segments(cmd):
        seg = seg.strip().lstrip("({").rstrip(")}").strip()
        call = _git_call(seg)
        if call and call[0] in ("merge", "pull"):
            calls.append(call)
        elif call is None and (inner := _shell_inner(seg)) is not None:
            calls += _merge_calls(inner)
    found = _MERGE_TEXT.findall(cmd)
    if len(found) > len(calls):               # one the word-by-word reading missed: read them all from the text
        calls = []
        for verb, tail in found:
            try:
                calls.append((verb, shlex.split(tail), None))
            except ValueError:
                calls.append((verb, tail.split(), None))
    return calls


def _refs(args: list[str]) -> list[str]:
    refs, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in _MERGE_ARG_OPTS:
            skip = True
        elif not a.startswith("-"):
            refs.append(a)
    return refs


def _local_source(source: str, cwd: str) -> bool:
    """`git pull <source>` names this repository or a folder, not a remote on a host."""
    from pathlib import Path
    if source in (".", "..") or source.startswith(("/", "./", "../", "~", "file://")):
        return True
    try:
        return (Path(cwd or ".") / source).is_dir()
    except OSError:
        return False


def _merge_problem(cmd: str, cwd: str) -> str | None:
    """Why an agent's `git merge`, or `git pull` of a local ref, onto the base branch is refused, or
    None. Only a story's recorded branch whose read-only release check is clean may be merged there.
    A command that also moves the checkout or runs git elsewhere (a switch, a checkout, `cd`, a
    subshell, `-C`, `--git-dir`, `--work-tree`) is judged as if on the base branch. The base branch
    itself (or `origin/<base>`) passes in every form: that moves a story's branch. `--abort`,
    `--continue` and `--quit` pass. Fails open like the commit check: no state folder, or an error
    inside the check."""
    calls = _merge_calls(cmd)
    as_base = bool(calls) and bool(_MOVE_CONTEXT.search(cmd))
    for verb, args, cdir in calls:
        if verb == "merge" and any(a in ("--abort", "--continue", "--quit") for a in args):
            continue
        refs = _refs(args)
        if verb == "pull":
            if not refs or not _local_source(refs[0], cwd):
                continue                      # the upstream, or a remote on a host: what is there already
            refs = refs[1:]
        why = _merge_refused(cwd, cdir, refs, as_base or cdir is not None)
        if why:
            return why
    return None


def _merge_refused(cwd: str, cdir: str | None, refs: list[str], as_base: bool) -> str | None:
    try:
        import os
        from pathlib import Path

        from nu_sdlc import artifacts, branch, gate, gitio, profile
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".")
        if not (artifacts.state_root(root) / "config.json").is_file():
            return None
        base = profile.effective(root)["base_branch"]
        if not base:
            return None
        if refs and all(r in (base, f"origin/{base}", f"refs/heads/{base}", f"refs/remotes/origin/{base}") for r in refs):
            return None                       # taking in the base branch moves a story's branch, not the base
        if not as_base:
            on = gitio.current_branch(Path(cwd or root))
            if on is not None and on != base:
                return None                   # a merge on another branch; a place that cannot be told counts as the base
        owners = {name: sid for sid, (name, _) in branch.recorded_starts(root).items()}
        if not refs:
            return f"{R_MERGE} No branch was named."
        for ref in refs:
            sid = owners.get(ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref)
            if sid is None:
                return f"{R_MERGE} `{ref}` is no story's recorded branch."
            errs = gate.run(root, release=True, story=sid, check_only=True)
            if errs:
                return f"{R_MERGE} `nu-sdlc gate --release --story {sid} --check` is not clean: {errs[0]}"
        return None
    except (Exception, SystemExit):
        return None


_RV_NAME = re.compile(r"^(RV-[0-9A-Z]{12})")
_LEDGER_FILE = re.compile(r"(?<![\w.-])events\.jsonl\b")


def _in_state_dir(path: str) -> bool:
    """`path` is a state folder (a `nu-sdlc` folder that holds config.json) or lies inside one."""
    import os
    p = path
    while True:
        if os.path.basename(p) == STATE_DIR and os.path.isfile(os.path.join(p, "config.json")):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def _enters_state_dir(cmd: str, cwd: str) -> bool:
    """The command runs inside a state folder: its working folder is one, or a `cd`, `pushd`, `git -C`
    or a subshell's `cd` goes into one. A folder named by a variable counts when its text names one."""
    import os
    base = cwd or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    if _in_state_dir(os.path.realpath(base)):
        return True
    for seg in _segments(cmd):
        toks = seg.strip().lstrip("(").split()
        target = toks[1] if len(toks) > 1 and toks[0] in ("cd", "pushd") else None
        if target is None and toks and toks[0] == "env":              # `env -C <dir>`, `env --chdir=<dir>`
            target = next((toks[i + 1] for i, t in enumerate(toks[:-1]) if t == "-C"), None) or next(
                (t.split("=", 1)[1] for t in toks if t.startswith("--chdir=")), None)
        if target is None and (call := _git_call(seg)):
            target = call[2]
        if not target:
            continue
        target = target.strip("'\")")
        if "$" in target or "`" in target:
            if STATE_DIR in target or _VAR_NAMES_STATE_DIR.search(cmd):
                return True
            continue
        if _in_state_dir(os.path.realpath(os.path.join(base, os.path.expanduser(target)))):
            return True
    return False


_VAR_NAMES_STATE_DIR = re.compile(rf"\b\w+=['\"]?[^\s;&|'\"]*{re.escape(STATE_DIR)}")
_REDIRECT_OUT = re.compile(r">>?\s*(?!&|/dev/null\b)[^\s&]")


def _state_dir_write(cmd: str, cwd: str) -> bool:
    """The command runs inside a state folder and one of its segments does more than read, change
    folder or call the CLI without a redirect; the string of `sh -c`, `bash -c` or `eval` is read the
    same way."""
    segs = _segments(cmd)
    if _enters_state_dir(cmd, cwd) and not all(
            _plain_read(s) or (_NU_SDLC_CLI.search(s) and not _REDIRECT_OUT.search(s)) for s in segs):
        return True
    return any((inner := _shell_inner(s.strip().lstrip("({"))) is not None and _state_dir_write(inner, cwd)
               for s in segs)


def _plain_read(seg: str) -> bool:
    """A segment that only reads, or only changes folder."""
    toks = seg.strip().lstrip("(").split()
    if toks and toks[0] in ("cd", "pushd", "popd"):
        return True
    call = _git_call(seg)
    if call is not None:
        return call[0] in _READ_ONLY_GIT and not _VERB_ACTS["git"].search(seg) and not _SHELL_ACTS.search(seg)
    return _read_only_segment(seg.strip().rstrip(")"))


def _recorded_review(file_path: str, cwd: str) -> bool:
    """The file is a review the CLI recorded: its id has a file record under the reserved name in its
    state folder's ledger."""
    import os
    path = file_path if os.path.isabs(file_path) else os.path.join(cwd or os.getcwd(), file_path)
    parts = PurePath(path).parts
    m = _RV_NAME.match(parts[-1]) if parts else None
    for i in range(len(parts) - 2, -1, -1):
        if m and parts[i] == STATE_DIR:
            try:
                with open(os.path.join(*parts[:i + 1], ".ledger", "events.jsonl"), encoding="utf-8") as fh:
                    needle = f"review file {m.group(1)} sha256="
                    return any(needle in ln and '"agent": "nu-sdlc"' in ln for ln in fh)
            except OSError:
                return False
    return False


def _gate_problems(cwd: str) -> list[str]:
    """The plain gate's violations for the project root, or [] when the root has no state folder.
    On a branch a story owns (its recorded `branch start`) while that story is In Progress or
    Verified, the gate judges that story and the repo-wide checks; on any other branch, or one
    whose story is Done, Abandoned, Blocked, Draft or Ready, the whole repo. Fails open: any error
    inside the check allows the commit and never crashes the hook.
    The guard is not a git hook, so `git commit --no-verify` is checked like any other commit."""
    try:
        import os
        from pathlib import Path

        from nu_sdlc import artifacts, branch, gate, gitio
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".")
        if not (artifacts.state_root(root) / "config.json").is_file():
            return []
        owner = branch.owner(root, gitio.current_branch(Path(cwd or root)))
        running = owner is not None and artifacts.find(root, owner).status in ("In Progress", "Verified")
        return gate.run(root, story=owner if running else None)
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
    if _REMOTE_CHANGE.search(cmd) or _remote_change(cmd):
        return 2, R_REMOTE
    if (why := _merge_problem(cmd, cwd)):
        return 2, why
    if _touches_protected_unsafely(cmd, _SELF_MODIFY_PATH):
        return 2, R_SELF_MODIFY
    if _product_root(cwd) and _touches_protected_unsafely(cmd, _SHADOW_BASH):
        return 2, R_SHADOW
    if _touches_protected_unsafely(cmd, _CLI_OWNED_PATH) or _touches_protected_unsafely(cmd, _CLI_OWNED_BARE):
        return 2, R_CLI_OWNED
    if _touches_protected_unsafely(cmd, _LEDGER_FILE) or _state_dir_write(cmd, cwd):
        return 2, R_STATE_DIR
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
    if _WRITE_IDIOM.search(cmd) and (_REVIEW_FIELD.search(cmd) or (_REVIEW_STAMP.search(cmd) and "reviews" in cmd)):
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
    if relation == "reviews" and tool != "NotebookEdit" and _recorded_review(file_path, cwd):
        return 2, R_REVIEW_RECORDED
    if _carries_protected(new_text):
        return 2, R_RULE_1
    if _DELIVERY_FIELD.search(new_text):
        return 2, R_DELIVERY
    if relation == "reviews" and (_REVIEW_FIELD.search(new_text) or _REVIEW_STAMP.search(new_text)):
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
