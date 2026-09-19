"""faylo scan: deterministic checks that used to be pure LLM judgment calls.

Run by `python3 -m faylo scan` and folded into `faylo gate` so these block
the same way every other invariant does:

1. tool-grant coverage: every agents/faylo-*.md whose '## Outputs' section
   names a file path must grant a tool (Write, Edit, or Bash) capable of
   writing it. Catches the bug class that left five agents unable to
   produce their own declared outputs.
2. hand-written state lines: a Status:/Verified:/Operator-Signoff: line --
   in either its plain form or the real artifact form
   (`> **Status:** ...`, `- **Verified:** ...`) -- may only appear under a
   product's faylo-sdlc/ state root, written by faylo/*.py. In agent,
   skill, seat, business-context or architecture-principles files it can
   only mislead an agent into copying the pattern. agents/_docs/ and
   agents/_templates/ are exempt: documentation and templates legitimately
   mention or model those fields.
3. secret patterns: common credential shapes anywhere in the repo.

Scope and performance: files come from `git ls-files` (tracked plus
untracked-but-not-ignored) when the root is a git checkout, so build
output, vendored dependencies and anything in .gitignore are never read;
otherwise a filesystem walk with a fixed exclusion list. Files over
MAX_BYTES or containing a NUL in the first 8 KiB are skipped as binary.
This keeps `faylo gate` (which runs before every commit in a product repo)
proportional to the repo's source, not its checkout.

Intentionally small -- the minimum deterministic backstop the agent-only
review in AGENTS.md rule 3 was missing, not a security product.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024

_STATE_LINE = re.compile(
    r"^\s*(?:>\s*|-\s*)?(?:\*\*)?(Status|Verified|Operator-Signoff):(?:\*\*)?",
    re.MULTILINE,
)

_SECRET_PATTERNS = [
    ("openai/anthropic-style key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("github fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("aws access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google api key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack token", re.compile(r"\bxox[abprs]-[0-9A-Za-z-]{10,}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

_WRITE_CAPABLE = {"Write", "Edit", "MultiEdit", "Bash"}
_STATE_LINE_DIRS = ("agents", "skills", "seats", "business-context", "architecture-principles")
_STATE_LINE_EXEMPT = ("_docs", "_templates")
_WALK_EXCLUDE_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", "target",
    ".next", ".nuxt", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage",
}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm: dict[str, str] = {}
    for line in text[3:end].strip("\n").splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm, text[end + 4:]


def check_agent_tool_coverage(root: Path) -> list[str]:
    errs: list[str] = []
    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        return errs
    for path in sorted(agents_dir.glob("faylo-*.md")):
        fm, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        tools = {t.strip() for t in fm.get("tools", "").split(",") if t.strip()}
        m = re.search(r"^##\s*Outputs\s*$(.*?)(?=^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
        if not m:
            continue
        names_a_file = re.search(r"`[^`\s]*\.[A-Za-z0-9]{1,5}`", m.group(1)) is not None
        if names_a_file and not (tools & _WRITE_CAPABLE):
            errs.append(
                f"{path.name}: '## Outputs' names a file path but tools "
                f"({fm.get('tools') or '(none)'}) grant none of Write/Edit/Bash"
            )
    return errs


def check_hand_written_state_lines(root: Path) -> list[str]:
    errs: list[str] = []
    for top in _STATE_LINE_DIRS:
        d = root / top
        if not d.is_dir():
            continue
        for path in sorted(d.rglob("*.md")):
            rel = path.relative_to(root)
            if any(part in _STATE_LINE_EXEMPT for part in rel.parts):
                continue
            if _STATE_LINE.search(path.read_text(encoding="utf-8")):
                errs.append(f"{rel}: hand-written state line outside faylo-sdlc/ (AGENTS.md rule 1)")
    return errs


def _candidate_files(root: Path) -> list[Path]:
    """Tracked + untracked-not-ignored files via git when available; else a
    bounded walk. Sorted for deterministic output."""
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, check=True, timeout=30,
        )
        rels = [x for x in r.stdout.decode("utf-8", "surrogateescape").split("\0") if x]
        return sorted(root / rel for rel in rels)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    out: list[Path] = []
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.is_dir():
                if p.name not in _WALK_EXCLUDE_DIRS:
                    stack.append(p)
            elif p.is_file():
                out.append(p)
    return sorted(out)


def _looks_binary(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return b"\0" in f.read(8192)
    except OSError:
        return True


def check_secrets(root: Path) -> list[str]:
    errs: list[str] = []
    for path in _candidate_files(root):
        try:
            if not path.is_file() or path.stat().st_size > MAX_BYTES or _looks_binary(path):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pat in _SECRET_PATTERNS:
            if pat.search(text):
                errs.append(f"{path.relative_to(root)}: matches secret pattern ({label})")
                break
    return errs


def run(root: Path) -> list[str]:
    root = Path(root)
    return check_agent_tool_coverage(root) + check_hand_written_state_lines(root) + check_secrets(root)
