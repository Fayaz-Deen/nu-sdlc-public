"""faylo scan: deterministic checks that used to be pure LLM judgment calls.

Run by `python3 -m faylo scan` and folded into `faylo gate` so these block
the same way every other invariant does:

1. tool-grant coverage: every agents/faylo-*.md whose '## Outputs' section
   names a file path must grant a tool (Write, Edit, or Bash) capable of
   writing it. Catches the exact bug class that made faylo-architect.md,
   faylo-security-architect.md, and faylo-tech-lead.md unable to produce
   their own declared outputs.
2. hand-written state lines: Status:/Verified:/Operator-Signoff: lines may
   only appear under a product's faylo-sdlc/ state root (written by
   faylo/*.py itself) -- never in agents/, skills/, seats/, or
   business-context/, where a hand-typed example could be mistaken for
   real state.
3. secret patterns: a short deny-list of common credential shapes
   (sk-, ghp_, AKIA, private key headers) anywhere in the repo except
   .git/.

This is intentionally small -- the minimum deterministic backstop the
agent-only review in AGENTS.md rule 3 was missing, not a security product.
"""

from __future__ import annotations

import re
from pathlib import Path

_STATE_LINE = re.compile(r"^\s*(Status|Verified|Operator-Signoff):", re.MULTILINE)

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

_WRITE_CAPABLE = {"Write", "Edit", "Bash"}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm_block = text[3:end].strip("\n")
    body = text[end + 4:]
    fm: dict[str, str] = {}
    for line in fm_block.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm, body


def check_agent_tool_coverage(root: Path) -> list[str]:
    errs: list[str] = []
    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        return errs
    for path in sorted(agents_dir.glob("faylo-*.md")):
        text = path.read_text()
        fm, body = _parse_frontmatter(text)
        tools = {t.strip() for t in fm.get("tools", "").split(",") if t.strip()}
        has_writer = bool(tools & _WRITE_CAPABLE)
        m = re.search(r"^##\s*Outputs\s*$(.*?)(^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
        if not m:
            continue
        outputs_block = m.group(1)
        names_a_file = bool(re.search(r"`[^`]*\.[a-zA-Z0-9]{1,5}`", outputs_block))
        if names_a_file and not has_writer:
            errs.append(
                f"{path.name}: '## Outputs' names a file path but tools ({fm.get('tools', '(none)')}) "
                "grant none of Write/Edit/Bash"
            )
    return errs


def check_hand_written_state_lines(root: Path) -> list[str]:
    errs: list[str] = []
    for pattern in ("agents", "skills", "seats", "business-context", "architecture-principles"):
        d = root / pattern
        if not d.is_dir():
            continue
        for path in d.rglob("*.md"):
            text = path.read_text()
            if _STATE_LINE.search(text):
                errs.append(f"{path.relative_to(root)}: hand-written state line outside faylo-sdlc/")
    return errs


_IGNORED_DIR_PARTS = {".git", "__pycache__", "node_modules", ".venv", "venv"}
_IGNORED_SUFFIXES = {".pyc", ".pyo", ".so", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip"}


def check_secrets(root: Path) -> list[str]:
    errs: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if _IGNORED_DIR_PARTS & set(path.parts):
            continue
        if path.suffix in _IGNORED_SUFFIXES:
            continue
        try:
            text = path.read_text(errors="ignore")
        except (UnicodeDecodeError, OSError):
            continue
        for pat in _SECRET_PATTERNS:
            if pat.search(text):
                errs.append(f"{path.relative_to(root)}: matches secret pattern {pat.pattern!r}")
                break
    return errs


def run(root: Path) -> list[str]:
    errs: list[str] = []
    errs += check_agent_tool_coverage(root)
    errs += check_hand_written_state_lines(root)
    errs += check_secrets(root)
    return errs
