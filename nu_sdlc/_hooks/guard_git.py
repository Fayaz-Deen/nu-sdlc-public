"""The guard's merge and state-folder rules, read by block_handwritten_state.py (the PreToolUse
guard), which holds the rules' full description and their reasons. A seatbelt like the rest of
the guard: deterministic, tested. An error inside a check refuses the action when the project has a
state folder (fail closed), as the commit check does.

  merge       `git merge`, or `git pull` of a local ref, onto the base branch, unless every branch
              it names is a story's recorded branch whose read-only release check is clean.
  state-dir   a shell command run inside a state folder nu-sdlc/ that does more than read, change
              folder or call the CLI.
"""

from __future__ import annotations

import re

from nu_sdlc._hooks import block_handwritten_state as _g   # the shell-reading helpers; it imports this module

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
    for seg in _g._segments(cmd):
        seg = seg.strip().lstrip("({").rstrip(")}").strip()
        call = _g._git_call(seg)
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
    `--continue` and `--quit` pass. No state folder: nothing to protect, it passes. An error inside the
    check refuses the merge, like the commit check (`_merge_refused`)."""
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
    import os
    from pathlib import Path
    try:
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
            return f"{_g.R_MERGE} No branch was named."
        for ref in refs:
            sid = owners.get(ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref)
            if sid is None:
                return f"{_g.R_MERGE} `{ref}` is no story's recorded branch."
            errs = gate.run(root, release=True, story=sid, check_only=True)
            if errs:
                return f"{_g.R_MERGE} `nu-sdlc gate --release --story {sid} --check` is not clean: {errs[0]}"
        return None
    except (Exception, SystemExit) as e:
        # fail closed: a check that cannot run must not turn a merge onto the base branch into an allowed one
        try:
            has_state = bool(os.environ.get("NU_SDLC_STATE")) or (
                Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".") / _g.STATE_DIR / "config.json").is_file()
        except Exception:
            has_state = True
        return (f"{_g.R_MERGE} The merge check could not run ({type(e).__name__}: {str(e)[:200]}); a human merges "
                "in a terminal, or the check is repaired first.") if has_state else None


def _in_state_dir(path: str) -> bool:
    """`path` is a state folder (a `nu-sdlc` folder that holds config.json) or lies inside one."""
    import os
    p = path
    while True:
        if os.path.basename(p) == _g.STATE_DIR and os.path.isfile(os.path.join(p, "config.json")):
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
    for seg in _g._segments(cmd):
        toks = seg.strip().lstrip("(").split()
        target = toks[1] if len(toks) > 1 and toks[0] in ("cd", "pushd") else None
        if target is None and toks and toks[0] == "env":              # `env -C <dir>`, `env --chdir=<dir>`
            target = next((toks[i + 1] for i, t in enumerate(toks[:-1]) if t == "-C"), None) or next(
                (t.split("=", 1)[1] for t in toks if t.startswith("--chdir=")), None)
        if target is None and (call := _g._git_call(seg)):
            target = call[2]
        if not target:
            continue
        target = target.strip("'\")")
        if "$" in target or "`" in target:
            if _g.STATE_DIR in target or _VAR_NAMES_STATE_DIR.search(cmd):
                return True
            continue
        if _in_state_dir(os.path.realpath(os.path.join(base, os.path.expanduser(target)))):
            return True
    return False


_VAR_NAMES_STATE_DIR = re.compile(rf"\b\w+=['\"]?[^\s;&|'\"]*{re.escape(_g.STATE_DIR)}")
_REDIRECT_OUT = re.compile(r">>?\s*(?!&|/dev/null\b)[^\s&]")


def _state_dir_write(cmd: str, cwd: str) -> bool:
    """The command runs inside a state folder and one of its segments does more than read, change
    folder or call the CLI without a redirect; the string of `sh -c`, `bash -c` or `eval` is read the
    same way."""
    segs = _g._segments(cmd)
    if _enters_state_dir(cmd, cwd) and not all(
            _plain_read(s) or (_g._NU_SDLC_CLI.search(s) and not _REDIRECT_OUT.search(s)) for s in segs):
        return True
    return any((inner := _shell_inner(s.strip().lstrip("({"))) is not None and _state_dir_write(inner, cwd)
               for s in segs)


def _plain_read(seg: str) -> bool:
    """A segment that only reads, or only changes folder."""
    toks = seg.strip().lstrip("(").split()
    if toks and toks[0] in ("cd", "pushd", "popd"):
        return True
    call = _g._git_call(seg)
    if call is not None:
        return call[0] in _g._READ_ONLY_GIT and not _g._VERB_ACTS["git"].search(seg) and not _g._SHELL_ACTS.search(seg)
    return _g._read_only_segment(seg.strip().rstrip(")"))
