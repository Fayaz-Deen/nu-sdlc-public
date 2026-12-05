"""A review's findings section: one table (`| Finding | Severity | Disposition |`) or the line
`No findings.`, and one `Checked:` line. Parsed here, judged in reviews.py."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

KINDS = ("code", "security")
SEVERITIES = ("critical", "high", "medium", "low")
BLOCKING = {"code": SEVERITIES, "security": ("critical", "high")}
_DISPOSITIONS = {"code": ("open", "fixed", "accepted"), "security": ("open", "fixed", "mitigated", "accepted")}
NO_FINDINGS = "No findings."
DESIGN = "design"
NONE = "none"
MAX_FINDINGS_BYTES = 256 * 1024
MAX_ROWS = 200                     # more is no review a person reads, and slow to judge on every call
_HEADER = ["finding", "severity", "disposition"]
_SEPARATOR = re.compile(r"^:?-{3,}:?$")
_DISPOSITION = re.compile(r"^(?P<word>open|fixed|mitigated|accepted)(?: (?P<ref>\S+))?$")
_REF = {"fixed": re.compile(r"[0-9a-f]{7,64}"), "mitigated": re.compile(r"[A-Za-z0-9_./:\[\]-]{1,200}"),
        "accepted": re.compile(r"DC-[0-9A-Z]{12}")}


@dataclass(frozen=True)
class Row:
    finding: str
    severity: str
    word: str
    ref: str | None

    @property
    def key(self) -> str:
        """Findings are matched across reviews by their text, case and spacing aside."""
        return " ".join(self.finding.lower().split())


def workspace_root() -> Path:
    return Path(os.environ.get("NU_SDLC_WORKSPACE_ROOT") or Path.home() / "workspace")


def findings_sha256(text: str) -> str:
    """The hash of a findings section, its line endings and trailing spaces and tabs left out."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
    return hashlib.sha256("\n".join(ln.rstrip(" \t") for ln in lines).encode("utf-8")).hexdigest()


def section(text: str) -> str:
    """The text of a review file's `## Findings` section (line endings and trailing spaces aside)."""
    text = "\n".join(ln.rstrip(" \t") for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    _, sep, rest = text.partition("\n## Findings\n")
    return rest.split("\n## ", 1)[0].strip() if sep else ""


# ---------- the findings section ----------

def _cells(line: str) -> list[str]:
    s = line.strip()
    inner = s[1:-1] if len(s) > 1 and s.endswith("|") else s[1:]
    return [c.strip() for c in inner.split("|")]


def _row(n: int, cells: list[str], kind: str) -> tuple[Row | None, str | None]:
    if len(cells) != 3:
        return None, f"finding row {n} has {len(cells)} cells, not 3 (a `|` or a line break inside a finding is not allowed)"
    finding, severity, disposition = cells
    allowed = ", ".join(f"`{w}`" if w == "open" else f"`{w} <{'commit' if w == 'fixed' else 'test' if w == 'mitigated' else 'decision id'}>`"
                        for w in _DISPOSITIONS[kind])
    m = _DISPOSITION.match(disposition)
    if not finding:
        return None, f"finding row {n} has no finding"
    if severity.lower() not in SEVERITIES:
        return None, f"finding row {n}: Severity {severity!r} is not one of {', '.join(SEVERITIES)}"
    if (not m or m["word"] not in _DISPOSITIONS[kind] or bool(m["ref"]) != (m["word"] != "open")
            or (m["ref"] and not _REF[m["word"]].fullmatch(m["ref"]))):
        return None, f"finding row {n}: Disposition {disposition!r} is not one of {allowed}"
    return Row(finding, severity.lower(), m["word"], m["ref"]), None


def _table(lines: list[str], kind: str) -> tuple[list[Row], list[str]]:
    cells = [_cells(ln) for ln in lines]
    if (len(cells) < 2 or [c.lower() for c in cells[0]] != _HEADER or len(cells[1]) != 3
            or not all(_SEPARATOR.match(c) for c in cells[1])):
        return [], ["the findings table starts with the header `| Finding | Severity | Disposition |` and a "
                    "`|---|---|---|` line"]
    if len(cells) == 2:
        return [], [f"the findings table has no row; with nothing found write `{NO_FINDINGS}` instead"]
    rows: list[Row] = []
    problems: list[str] = []
    for n, c in enumerate(cells[2:], 1):
        row, why = _row(n, c, kind)
        if why:
            problems.append(why)
        elif row.key in {r.key for r in rows}:
            problems.append(f"finding row {n}: {row.finding!r} is listed twice")
        else:
            rows.append(row)
    return rows, problems


def parse(text: str, kind: str) -> tuple[list[Row], list[str], list[str]]:
    """(rows, the `Checked:` entries, why the section cannot be read). The section holds one table
    (`| Finding | Severity | Disposition |`) or the line `No findings.`, never both, and one
    `Checked:` line. A finding is one line: a line break or a `|` in it breaks the row."""
    lines = text.splitlines()
    problems: list[str] = []
    if any(ln.lstrip().startswith("#") for ln in lines):
        problems.append("a heading inside the findings: the section holds the table or `No findings.`, notes, "
                        "and one `Checked:` line")
    at = [i for i, ln in enumerate(lines) if ln.strip().startswith("|")]
    rows: list[Row] = []
    if at and at != list(range(at[0], at[0] + len(at))):
        problems.append("the findings table is one block of `|` lines; a finding is one line, with no line break")
    if len(at) - 2 > MAX_ROWS:
        problems.append(f"a findings table holds at most {MAX_ROWS} rows; this one has {len(at) - 2}")
    elif at:
        rows, more = _table([lines[i] for i in at], kind)
        problems += more
    said_none = any(ln.strip() == NO_FINDINGS for ln in lines)
    if said_none and at:
        problems.append(f"`{NO_FINDINGS}` and a findings table together: write one of them")
    elif not said_none and not at:
        problems.append(f"the Findings section holds no findings table (`| Finding | Severity | Disposition |`) "
                        f"and no `{NO_FINDINGS}` line")
    checked_lines = [ln.strip()[len("Checked:"):] for ln in lines if ln.strip().startswith("Checked:")]
    checked = [x.strip() for x in (checked_lines[0] if checked_lines else "").split(",") if x.strip()]
    if len(checked_lines) != 1 or not checked:
        problems.append("one `Checked:` line names the files the review read (`Checked: src/a.py, src/b.py`)")
    return rows, checked, problems


def read_findings_file(root: Path, given: str) -> str:
    """The text of `--findings-file`: a regular file inside the repository or the workspace root,
    reached without `..` or a symlink. Who wrote it cannot be known from the file."""
    p = Path(given)
    if ".." in p.parts:
        raise SystemExit(f"--findings-file {given}: a path with `..` is refused")
    p = p if p.is_absolute() else Path(root) / p
    if p.is_symlink():
        raise SystemExit(f"--findings-file {given} is a symlink; give the file itself")
    try:
        real = p.resolve(strict=True)
    except (OSError, RuntimeError):
        raise SystemExit(f"--findings-file {given}: no such file")
    allowed = [Path(root).resolve(), workspace_root().resolve()]
    if not any(real == a or a in real.parents for a in allowed):
        raise SystemExit(f"--findings-file {given} lies outside the repository and the workspace root "
                         "($NU_SDLC_WORKSPACE_ROOT); the findings file is written there")
    if not real.is_file() or real.stat().st_size > MAX_FINDINGS_BYTES:
        raise SystemExit(f"--findings-file {given} is not a regular file of at most {MAX_FINDINGS_BYTES} bytes")
    try:
        return real.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SystemExit(f"--findings-file {given} is not UTF-8 text")
