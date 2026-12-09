"""The guard's field and enforcement-file rules, read by block_handwritten_state.py (the PreToolUse
guard). A seatbelt like the rest of the guard: the agent runs as the same operating-system user as
the files' owner, so a route this module does not read can still write them. What a write by
another route leaves is then caught by the gate's records (status.record_problem,
verify.unrecorded_passes), not here.

  fields       An Edit, MultiEdit or Write of a file under epics/, stories/ or reviews/ is judged on
               the file as it would read afterwards: the lines that hold a protected field must be
               the same before and after, however small the edit's own text is (`:** Draft` to
               `:** Done` names no field and changes one). A tier may still tighten.
  enforcement  The files that decide: the nu-sdlc package this guard runs from (and, for an editable
               install, the whole checkout: its agents, skills and stage registry are what
               `nu-sdlc install` copies), and the human store. An agent in a product repo does not
               write them; in the nu-sdlc checkout itself the code stays editable, since that is
               where it is developed.
"""

from __future__ import annotations

import os
import re

from nu_sdlc._hooks import block_handwritten_state as _g   # the patterns and reasons; it imports this module

R_ENFORCEMENT = ("An agent does not change the files that check its work: the nu-sdlc package and checkout this "
                 "guard runs from (the CLI, the guard, the agents, skills and stage registry it installs) and the "
                 "human store. They are changed by a human, in the nu-sdlc checkout, and installed again.")
R_ARTIFACT_SHELL = ("A state artifact under epics/, stories/ or reviews/ is changed by the nu-sdlc CLI, or with Edit "
                    "or Write, where the guard reads the change; a shell command only reads it.")

# a state artifact folder named in a shell command (a read passes: block_handwritten_state._read_only_segment)
ARTIFACT_PATH = re.compile(r"nu-sdlc/(?:epics|stories|reviews)(?:/|\b)")
_STORE_TEXT = r"\.config/nu-sdlc\b|(?<![\w.-])humans\.json\b"


def read_now(file_path: str, cwd: str) -> str | None:
    """The file's text as it is now, or None when it cannot be read (it is not there yet)."""
    path = file_path if os.path.isabs(file_path) else os.path.join(cwd or os.getcwd(), file_path)
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def after_edit(before: str, tool: str, inp: dict) -> str:
    """The text the tool call would leave: Write replaces it, Edit and MultiEdit replace `old_string`
    (the first one, or every one with `replace_all`), in order."""
    if tool == "Write":
        return inp.get("content") or ""
    edits = [inp] if tool == "Edit" else [e or {} for e in inp.get("edits") or []]
    text = before
    for e in edits:
        old, new = e.get("old_string") or "", e.get("new_string") or ""
        if old:
            text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def _lines(text: str, pattern: re.Pattern) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if pattern.search(ln)]


def field_change(before: str, after: str, review: bool) -> str | None:
    """The reason when a protected line of the file differs after the edit, or None."""
    checks = [(_g._PROTECTED, _g.R_RULE_1), (_g._ID_HEADER, _g.R_RULE_1), (_g._DELIVERY_FIELD, _g.R_DELIVERY)]
    if review:
        checks += [(_g._REVIEW_FIELD, _g.R_REVIEW_FIELD), (_g._REVIEW_STAMP, _g.R_REVIEW_FIELD)]
    for pattern, reason in checks:
        if _lines(before, pattern) != _lines(after, pattern):
            return reason
    return _g.R_TIER if _g._tier_loosened(before, after) else None


def _store_dir() -> str:
    env = os.environ.get("NU_SDLC_HUMAN_STORE")
    path = os.path.expanduser(env) if env else os.path.join(os.path.expanduser("~"), ".config", "nu-sdlc", "humans.json")
    return os.path.realpath(os.path.dirname(path))


def _code_root() -> str:
    """The folder that holds what decides: the checkout for an editable install (it holds agents/ and
    skills/ next to the package), else the installed package folder."""
    package = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    parent = os.path.dirname(package)
    return parent if os.path.isdir(os.path.join(parent, "agents")) and os.path.isdir(os.path.join(parent, "skills")) else package


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def is_enforcement_path(file_path: str, cwd: str) -> bool:
    """A write target inside the human store's folder, or (from a product repo) inside the nu-sdlc
    package or checkout this guard runs from. Symbolic links are resolved first."""
    if not file_path:
        return False
    path = os.path.realpath(file_path if os.path.isabs(file_path) else os.path.join(cwd or os.getcwd(), file_path))
    if _inside(path, _store_dir()):
        return True
    return _g._product_root(cwd) is not None and _inside(path, _code_root())


_ENV_WORDS = re.compile(r"^(?:[A-Za-z_]\w*=\S*\s+)+")     # `VAR=value` words before a command


def shell_writes_enforcement(cmd: str, cwd: str) -> bool:
    """A shell command names an enforcement file (the human store; from a product repo the package
    folder by its path or as `nu_sdlc/`) in a segment that is more than a read or a CLI call."""
    parts = [_STORE_TEXT, re.escape(_store_dir())]
    if _g._product_root(cwd) is not None:
        parts += [re.escape(_code_root()), r"(?<![\w-])nu_sdlc/"]
    named = re.compile("|".join(parts))
    for seg in _g._segments(cmd):
        if named.search(seg) and not _g._read_only_segment(_ENV_WORDS.sub("", seg.strip())):
            return True
    return bool(named.search(cmd) and _g._PY_WRITE.search(cmd))
