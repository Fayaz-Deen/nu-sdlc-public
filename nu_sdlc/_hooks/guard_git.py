"""The guard's merge and state-folder rules, read by block_handwritten_state.py (the PreToolUse
guard), which holds the rules' full description and their reasons. A seatbelt like the rest of
the guard: deterministic, tested. An error inside a check refuses the action when the project has a
state folder (fail closed), as the commit check does.

  merge       `git merge`, or `git pull` of a local ref, onto the base branch, unless every branch
              it names is a story's recorded branch whose read-only release check is clean.
  base-move   where the base branch is checked out, `rebase`, `cherry-pick` and a `reset` that
              moves it; anywhere, a call that names the base branch as the one it writes: `rebase
              <upstream> <base>`, `update-ref`, `branch -f/-m/-M/-c/-C/-d`, `checkout -B`,
              `switch -C` and a `fetch` or `pull` refspec `<ref>:<base>` from a local source.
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
_PLACE_UNKNOWN = re.compile(                  # without `-C`: the base-move rule resolves that folder itself
    r"\bgit\b[^;&|\n]*?\s(?:switch|checkout)\b"
    r"|(?:^|[\s;&|(])(?:cd|pushd|popd)(?=\s|$|;)"
    r"|[()`]|\$\(|\beval\b|\b(?:sh|bash|zsh|dash|ksh)\s+-\w*c\b"
    r"|--git-dir|--work-tree|\bGIT_DIR=|\bGIT_WORK_TREE="
)
_MOVE_CONTEXT = re.compile(_PLACE_UNKNOWN.pattern + r"|\s-C(?=\s|$)")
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


R_BASE_MOVE = ("An agent does not move the base branch by another route than the integrator's merge: no "
               "rebase, cherry-pick or reset where it is checked out, and no rebase, update-ref, `branch "
               "-f/-m/-M/-C/-d`, `checkout -B`, `switch -C` or local `fetch <src> <ref>:<base>` that names it as "
               "the branch to write. A human does that in a terminal. A story's branch is rebased or reset in "
               "its own worktree: the command alone there, after one plain `cd <path> &&`, or with `git -C <path>`.")
_ON_BASE_VERBS = ("rebase", "cherry-pick", "reset")
_BASE_MOVE_VERBS = (*_ON_BASE_VERBS, "update-ref", "branch", "fetch", "pull")
_FORCE_CREATE_VERBS = ("checkout", "switch", "worktree")
_SEQUENCER = ("--abort", "--continue", "--quit", "--skip")
_RESET_MODES = ("--soft", "--mixed", "--hard", "--keep", "--merge")
_REBASE_ARG_OPTS = ("--onto", "-s", "--strategy", "-X", "--strategy-option", "-x", "--exec", "--empty", "--whitespace")
_FETCH_ARG_OPTS = ("--depth", "--deepen", "--shallow-since", "--shallow-exclude", "-j", "--jobs", "-o",
                   "--server-option", "--upload-pack", "--refmap", "--negotiation-tip",
                   "--recurse-submodules-default", *_MERGE_ARG_OPTS)
# a `cd <literal path> &&` (or `;`) the command begins with; a path with `$`, a backtick or `\` is no literal
_CD_FIRST = re.compile(r"""\s*cd\s+(?:"([^"$`\\]*)"|'([^']*)'|([^\s;&|<>()$`'"\\]+))\s*(?:&&|;|\n)""")
_BACKGROUND = re.compile(r"(?<![>&])&(?![>&])")


def _is_base(ref: str, base: str) -> bool:
    return ref in (base, f"refs/heads/{base}")


def _words(args: list[str], value_opts: tuple[str, ...] = ()) -> list[str]:
    """The arguments that are neither an option nor the value of one in `value_opts`."""
    words, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in value_opts:
            skip = True
        elif not a.startswith("-"):
            words.append(a)
    return words


def _place(cmd: str, start: Path) -> Path | None:
    """The folder the command's git calls run in: `start`, moved by each `cd <literal path> &&` (or
    `;`) the command begins with. None when that cannot be told: the folder is not there, or the rest
    holds another `cd`, a switch or checkout, a subshell, `eval`, `sh -c`, `--git-dir`, `--work-tree`,
    or (after a `cd`) a `&`, which runs the `cd` in the background."""
    import os
    place, pos = start, 0
    while (m := _CD_FIRST.match(cmd, pos)):
        place = place / os.path.expanduser(next(g for g in m.groups() if g is not None))
        pos = m.end()
    rest = cmd[pos:]
    if not place.is_dir() or _PLACE_UNKNOWN.search(rest) or (pos and _BACKGROUND.search(rest)):
        return None
    return place


def _rebased(args: list[str]) -> str | None:
    """The branch a rebase names as the one it rewrites (`rebase <upstream> <branch>`, `rebase --root
    <branch>`: the last word), or None when it rewrites the current one."""
    words = _words(args, _REBASE_ARG_OPTS)
    return words[-1] if len(words) >= (1 if "--root" in args else 2) else None


def _force_created(args: list[str]) -> str:
    """The branch `checkout -B`, `switch -C|--force-create` or `worktree add -B` creates or resets, or ''."""
    for i, a in enumerate(args):
        if a in ("-B", "-C", "--force-create"):
            return args[i + 1] if i + 1 < len(args) else ""
        if a.startswith("--force-create="):
            return a.split("=", 1)[1]
        if a[:2] in ("-B", "-C"):
            return a[2:]
    return ""


def _branch_writes_base(args: list[str], base: str, on_base: bool) -> bool:
    """`git branch` writes the base branch: a rename or delete that names it (or, with one name, a
    rename of it as the current branch), a copy onto it (the last name), `-f <base>` (the first name)."""
    words = _words(args)
    flags = {c for a in args if a.startswith("-") and not a.startswith("--") for c in a[1:]}
    flags |= {{"--force": "f", "--move": "m", "--copy": "c", "--delete": "d"}.get(a, "") for a in args}
    if flags & set("mMdD"):
        return any(_is_base(w, base) for w in words) or (on_base and len(words) == 1 and bool(flags & set("mM")))
    if flags & set("cC"):
        return bool(words) and _is_base(words[-1], base)
    return "f" in flags and bool(words) and _is_base(words[0], base)


def _repoints_base(verb: str, args: list[str], base: str, here: Path, on_base: bool) -> bool:
    """The call names the base branch as the branch it writes, wherever it runs: `rebase <upstream>
    <base>`, update-ref (any `--stdin`; `HEAD` where the base branch is checked out), `branch`,
    `checkout -B`, `switch -C`, `worktree add -B`, or a `fetch`/`pull` refspec `<ref>:<base>` (the base branch itself
    from a remote host brings in what is there already; a source that is a folder is local)."""
    if verb == "rebase":
        return _is_base(_rebased(args) or "", base)
    if verb == "update-ref":
        words = _words(args, ("-m",))
        return "--stdin" in args or (bool(words) and (_is_base(words[0], base) or (on_base and words[0] == "HEAD")))
    if verb == "branch":
        return _branch_writes_base(args, base, on_base)
    if verb in _FORCE_CREATE_VERBS:
        return _is_base(_force_created(args), base)
    if verb in ("fetch", "pull"):
        words = _words(args, _FETCH_ARG_OPTS)
        from_host = bool(words) and not _local_source(words[0], str(here))
        for w in words[1:]:
            src, colon, dst = w.lstrip("+").partition(":")
            if colon and _is_base(dst, base) and not (from_host and _is_base(src, base)):
                return True
    return False


def _moves_on_base(here: Path, verb: str, args: list[str]) -> bool:
    """The call moves the branch checked out where it runs: a rebase that names no other branch or a
    cherry-pick (not --abort and the like), or a reset with a mode option or a first argument that
    names a commit other than HEAD. A first argument that is neither a commit nor a file counts as
    one (`FETCH_HEAD` before the fetch); `git reset -- <path>` always passes."""
    from nu_sdlc import gitio
    if any(a in _SEQUENCER for a in args):
        return False
    if verb != "reset":
        return verb != "rebase" or _rebased(args) is None
    if any(a in _RESET_MODES for a in args):
        return True
    words = _words(args[:args.index("--")] if "--" in args else args)
    if not words:
        return False
    target = gitio.out(here, "rev-parse", "--verify", "--quiet", f"{words[0]}^{{commit}}")
    if target is None:
        return not (here / words[0]).exists()
    return target != gitio.head(here)


def _base_move_calls(cmd: str) -> list[tuple[str, list[str], str | None]]:
    """(verb, its arguments, the `-C` folder) for each git call the rule reads, also inside the
    string of `sh -c` or `eval`."""
    calls: list[tuple[str, list[str], str | None]] = []
    for seg in _g._segments(cmd):
        seg = seg.strip().lstrip("({").rstrip(")}").strip()
        call = _g._git_call(seg)
        if call and (call[0] in _BASE_MOVE_VERBS or (call[0] in _FORCE_CREATE_VERBS and _force_created(call[1]))):
            calls.append(call)
        elif call is None and (inner := _shell_inner(seg)) is not None:
            calls += _base_move_calls(inner)
    return calls


def _base_move_problem(cmd: str, cwd: str) -> str | None:
    """Why the command moves the base branch by a route other than a checked merge, or None. Each
    git call is judged where it runs (`_place`, then its own `-C`): a rebase, cherry-pick or reset
    counts only where the base branch is checked out, or where the place cannot be told; one in a
    story's worktree is the story's own business. A call that names the base branch as the branch
    it writes counts anywhere (`_repoints_base`). Fails closed."""
    import os
    from pathlib import Path
    calls = _base_move_calls(cmd)
    if not calls:
        return None
    try:
        from nu_sdlc import artifacts, gitio, profile
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".")
        if not (artifacts.state_root(root) / "config.json").is_file():
            return None
        base = profile.effective(root)["base_branch"]
        if not base:
            return None
        start = Path(cwd or root)
        place = _place(cmd, start)
        for verb, args, cdir in calls:
            here = place
            if place is not None and cdir is not None:
                here = None if "$" in cdir or "`" in cdir else place / os.path.expanduser(cdir)
            on = gitio.current_branch(here) if here is not None else None
            on_base = on is None or on == base       # a place that cannot be told counts as the base branch
            where = here if here is not None else start
            if _repoints_base(verb, args, base, where, on_base) or (
                    verb in _ON_BASE_VERBS and on_base and _moves_on_base(where, verb, args)):
                return R_BASE_MOVE
        return None
    except (Exception, SystemExit) as e:
        try:
            has_state = (Path(os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".") / _g.STATE_DIR / "config.json").is_file()
        except Exception:
            has_state = True
        return (f"{R_BASE_MOVE} The check could not run ({type(e).__name__}: {str(e)[:200]})."
                if has_state else None)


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
        if "$" in target or "`" in target:       # a variable no assignment in this command resolves
            if _STATE_DIR_PART.search(target) or _VAR_NAMES_STATE_DIR.search(cmd):
                return True
            continue
        if _in_state_dir(os.path.realpath(os.path.join(base, os.path.expanduser(target)))):
            return True
    return False


# `nu-sdlc` as a whole folder name: a checkout called nu-sdlc-wt or nu-sdlc-eval-dry-x is no state folder
_STATE_DIR_PART = re.compile(rf"(?<![\w.-]){re.escape(_g.STATE_DIR)}(?![\w.-])")
_VAR_NAMES_STATE_DIR = re.compile(rf"\b\w+=['\"]?[^\s;&|'\"]*(?<![\w.-]){re.escape(_g.STATE_DIR)}(?![\w.-])")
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
