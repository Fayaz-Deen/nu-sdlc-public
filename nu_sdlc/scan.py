"""nu-sdlc scan: deterministic checks that used to be pure LLM judgment calls.

Run by `python3 -m nu_sdlc scan` and folded into `nu-sdlc gate` so these block
the same way every other invariant does:

1. tool-grant coverage and allowlists: every agents/nu-*.md whose '## Outputs' section
   names a file path must grant a tool (Write, Edit, or Bash) capable of
   writing it. Catches the bug class that left five agents unable to
   produce their own declared outputs.
2. hand-written state lines: a Status:/Verified:/Operator-Signoff: line --
   in either its plain form or the real artifact form
   (`> **Status:** ...`, `- **Verified:** ...`) -- may only appear under a
   product's nu-sdlc/ state root, written by nu_sdlc/*.py. In agent,
   skill, seat, business-context or architecture-principles files it can
   only mislead an agent into copying the pattern. agents/_docs/ and
   agents/_templates/ are exempt: documentation and templates legitimately
   mention or model those fields.
3. secret patterns: common credential shapes anywhere in the repo.
4. the agent standard: every agents/nu-*.md has '## Steps' and
   '## When blocked', lists at least one skill, and names only its own
   outputs/<agent>-output.json under '## Outputs'.
5. the skill standard: every nu-skill-*/SKILL.md has the five body
   sections and is at most SKILL_MAX_LINES lines.
6. eval coverage: every coordinator agent and the workflow skill is named
   in the `covers` list of at least one case under evals/cases/.
7. seats: the seat table of AGENT-CONTRACT-SPEC.md and `seats` in the stage
   registry agree.

Scope and performance: files come from `git ls-files` (tracked plus
untracked-but-not-ignored) when the root is a git checkout, so build
output, vendored dependencies and anything in .gitignore are never read;
otherwise a filesystem walk with a fixed exclusion list. Files over
MAX_BYTES or containing a NUL in the first 8 KiB are skipped as binary.
This keeps `nu-sdlc gate` (which runs before every commit in a product repo)
proportional to the repo's source, not its checkout.

Intentionally small -- the minimum deterministic backstop the agent-only
review in AGENTS.md rule 3 was missing, not a security product.
"""

from __future__ import annotations

import json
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


def _parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """The subset of YAML Claude Code agent/skill frontmatter uses: `key: scalar`
    and `key:` followed by `  - item` lines. A comma-separated scalar for a
    list-valued key (tools, skills) is normalised to a list."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm: dict[str, object] = {}
    key: str | None = None
    for line in text[3:end].strip("\n").splitlines():
        if line.startswith("  - ") and key is not None:
            fm.setdefault(key, [])
            if isinstance(fm[key], list):
                fm[key].append(line[4:].strip())
            continue
        if ":" in line and not line.startswith(" "):
            key, _, v = line.partition(":")
            key = key.strip()
            fm[key] = v.strip() if v.strip() else []
    for k in ("tools", "skills", "disallowedTools"):
        v = fm.get(k)
        if isinstance(v, str):
            fm[k] = [x.strip() for x in v.split(",") if x.strip()]
    return fm, text[end + 4:]


def _agents_dir(root: Path) -> Path:
    """agents/ in the nu-sdlc checkout; in a product repo the installed copies in .claude/agents/."""
    d = root / "agents"
    return d if d.is_dir() else root / ".claude" / "agents"


def _skill_exists(root: Path, name: str) -> bool:
    """A skill in the checkout's skills/, or installed under .claude/skills/ in a product repo."""
    return any((d / name / "SKILL.md").is_file()
               for d in (root / "skills" / "enterprise-skills", root / ".claude" / "skills"))


def _tool_names(fm: dict[str, object]) -> set[str]:
    return {str(t).split("(", 1)[0].strip() for t in (fm.get("tools") or [])}


def _agent_specifiers(fm: dict[str, object]) -> list[str]:
    for t in fm.get("tools") or []:
        m = re.match(r"Agent\((.*)\)\s*$", str(t))
        if m:
            return [x.strip() for x in m.group(1).split(",") if x.strip()]
    return []


def check_agent_tool_coverage(root: Path) -> list[str]:
    errs: list[str] = []
    agents_dir = _agents_dir(root)
    if not agents_dir.is_dir():
        return errs
    for path in sorted(agents_dir.glob("nu-*.md")):
        fm, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        tools = _tool_names(fm)
        m = re.search(r"^##\s*Outputs\s*$(.*?)(?=^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
        if not m:
            continue
        names_a_file = re.search(r"`[^`\s]*\.[A-Za-z0-9]{1,5}`", m.group(1)) is not None
        if names_a_file and not (tools & _WRITE_CAPABLE):
            errs.append(
                f"{path.name}: '## Outputs' names a file path but tools "
                f"({', '.join(sorted(tools)) or '(none)'}) grant none of Write/Edit/Bash"
            )
    return errs


def check_agent_allowlists(root: Path) -> list[str]:
    """Claude Code treats a missing `tools:` as 'inherit everything' -- including
    Agent, so an agent with no allowlist could spawn any subagent and bypass
    specialist_routing. Every agent must declare tools, and every name inside
    an Agent(...) specifier must be a real agent file. One exception: the opt-in plugin's worker
    agents (hooks.FLOW_WORKERS, exactly those names) on the Stage 10 coordinator (hooks.FLOW_COORDINATOR)
    only; on any other agent, or any other plugin-style name, they are flagged."""
    from .hooks import FLOW_COORDINATOR, FLOW_WORKERS
    errs: list[str] = []
    agents_dir = _agents_dir(root)
    if not agents_dir.is_dir():
        return errs
    known = {p.stem for p in agents_dir.glob("nu-*.md")}
    for path in sorted(agents_dir.glob("nu-*.md")):
        fm, _ = _parse_frontmatter(path.read_text(encoding="utf-8"))
        if not fm.get("tools"):
            errs.append(f"{path.name}: no `tools:` allowlist -- would inherit every tool, including Agent")
            continue
        for name in _agent_specifiers(fm):
            if name in FLOW_WORKERS and path.stem == FLOW_COORDINATOR:
                continue
            if name not in known:
                errs.append(f"{path.name}: Agent(...) names {name!r}, which is not an agent file")
        for s in fm.get("skills") or []:
            if not _skill_exists(root, str(s)):
                errs.append(f"{path.name}: skills: names {s!r}, which has no SKILL.md")
    return errs


MODELS = ("inherit", "opus", "sonnet", "haiku")


def check_agent_models(root: Path) -> list[str]:
    """Every agent names the model it runs on. Omitted, each of the 42 agents would run on the
    session's model, which is the slowest and costliest choice for mechanical roles."""
    errs: list[str] = []
    agents_dir = _agents_dir(root)
    if not agents_dir.is_dir():
        return errs
    for path in sorted(agents_dir.glob("nu-*.md")):
        fm, _ = _parse_frontmatter(path.read_text(encoding="utf-8"))
        if fm.get("model") not in MODELS:
            errs.append(f"{path.name}: `model:` is {fm.get('model')!r}; must be one of {', '.join(MODELS)}")
    return errs


_CONDUCT_SPEC = Path("agents") / "_contracts" / "AGENT-CONTRACT-SPEC.md"


def canonical_conduct_block(root: Path) -> list[str] | None:
    p = root / _CONDUCT_SPEC
    if not p.is_file():
        return None
    m = re.search(r"## Conduct block.*?```\n(.*?)```", p.read_text(encoding="utf-8"), re.S)
    return [ln for ln in m.group(1).splitlines() if ln.strip()] if m else None


def check_agent_conduct_block(root: Path) -> list[str]:
    """Every agent's ## Rules ends with the canonical conduct block, verbatim (REQ-8)."""
    errs: list[str] = []
    canon = canonical_conduct_block(root)
    agents_dir = _agents_dir(root)
    if canon is None or not agents_dir.is_dir():
        return errs
    for path in sorted(agents_dir.glob("nu-*.md")):
        _, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        m = re.search(r"^##\s*Rules\s*$(.*)\Z", body, re.MULTILINE | re.DOTALL)
        if not m:
            errs.append(f"{path.name}: no '## Rules' section")
            continue
        bullets = [ln for ln in m.group(1).splitlines() if ln.startswith("- ")]
        if bullets[-len(canon):] != canon:
            errs.append(f"{path.name}: '## Rules' does not end with the canonical conduct block (AGENT-CONTRACT-SPEC.md)")
    return errs


SKILL_MAX_LINES = 120
_SKILL_SECTIONS = ("## Applies to", "## Method", "## Checklist", "## Output", "## Do not")
_AGENT_SECTIONS = ("## Steps", "## When blocked")
_OUTPUT_FILE = re.compile(r"outputs/(nu-[a-z-]+)-output\.json")


def _agent_files(root: Path) -> list[Path]:
    d = _agents_dir(root)
    return sorted(d.glob("nu-*.md")) if d.is_dir() else []


def check_skill_shape(root: Path) -> list[str]:
    """A knowledge skill teaches a method: the five sections, within the line limit. A skill is
    loaded in full into every agent that lists it, so the limit is a cost bound."""
    errs: list[str] = []
    for path in sorted((root / "skills" / "enterprise-skills").glob("nu-skill-*/SKILL.md")):
        lines = [ln.rstrip() for ln in path.read_text(encoding="utf-8").splitlines()]
        rel = path.relative_to(root)
        missing = [s for s in _SKILL_SECTIONS if s not in lines]
        if missing:
            errs.append(f"{rel}: missing section(s): {', '.join(missing)}")
        if len(lines) > SKILL_MAX_LINES:
            errs.append(f"{rel}: {len(lines)} lines; a knowledge skill is at most {SKILL_MAX_LINES}")
    return errs


def check_agent_sections(root: Path) -> list[str]:
    """Every agent says how it works and what it does when it cannot finish."""
    errs: list[str] = []
    for path in _agent_files(root):
        _, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        lines = [ln.rstrip() for ln in body.splitlines()]
        for section in _AGENT_SECTIONS:
            if section not in lines:
                errs.append(f"{path.name}: no '{section}' section (AGENT-CONTRACT-SPEC.md)")
    return errs


def check_agent_skills(root: Path) -> list[str]:
    errs: list[str] = []
    for path in _agent_files(root):
        fm, _ = _parse_frontmatter(path.read_text(encoding="utf-8"))
        if not fm.get("skills"):
            errs.append(f"{path.name}: lists no skill -- every agent preloads at least one nu-skill-*")
    return errs


def check_agent_output_ownership(root: Path) -> list[str]:
    """One owner per output file: an agent's '## Outputs' may name only its own
    outputs/<agent>-output.json. A specialist returns its part in its reply."""
    errs: list[str] = []
    for path in _agent_files(root):
        _, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        m = re.search(r"^##\s*Outputs\s*$(.*?)(?=^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
        if not m:
            continue
        for owner in sorted(set(_OUTPUT_FILE.findall(m.group(1)))):
            if owner != path.stem:
                errs.append(f"{path.name}: '## Outputs' names {owner}'s output file -- an agent writes only its own")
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
                errs.append(f"{rel}: hand-written state line outside nu-sdlc/ (AGENTS.md rule 1)")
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


def secret_label(text: str) -> str | None:
    """The label of the first secret pattern found in `text`, or None."""
    return next((label for label, pat in _SECRET_PATTERNS if pat.search(text)), None)


def secrets_in(root: Path, paths: list[Path]) -> list[str]:
    """Secret patterns in the given files. The verify floor calls this with a story's diff."""
    errs: list[str] = []
    for path in paths:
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


def check_secrets(root: Path) -> list[str]:
    return secrets_in(root, _candidate_files(root))


_REGISTRY = Path("agents") / "_contracts" / "stage-registry.json"


def check_seat_table(root: Path) -> list[str]:
    """The seat table of AGENT-CONTRACT-SPEC.md and the `seats` of the stage registry say the same:
    the CLI judges review independence from the registry, people read the spec."""
    spec, reg = root / _CONDUCT_SPEC, root / _REGISTRY
    if not (spec.is_file() and reg.is_file()):
        return []
    m = re.search(r"^### Seats\s*$(.*?)(?=^#)", spec.read_text(encoding="utf-8"), re.M | re.S)
    table = {}
    for row in re.findall(r"^\|\s*([A-Za-z]+)\s*\|(.*)\|\s*$", m.group(1) if m else "", re.M):
        if row[0] != "Seat":
            table[row[0]] = set(re.findall(r"`(nu-[a-z-]+)`", row[1]))
    try:
        seats = {k: set(v) for k, v in (json.loads(reg.read_text(encoding="utf-8")).get("seats") or {}).items()}
    except (json.JSONDecodeError, AttributeError, TypeError):
        return [f"{_REGISTRY}: not a JSON object with a `seats` table"]
    return [f"seat {name}: AGENT-CONTRACT-SPEC.md lists {sorted(table.get(name, set()))}, "
            f"stage-registry.json lists {sorted(seats.get(name, set()))}"
            for name in sorted(set(table) | set(seats)) if table.get(name) != seats.get(name)]


_AGENT_REF = re.compile(r"\bnu-[a-z0-9]+(?:-[a-z0-9]+)*")
_MANDATORY = ("always", "full-pipeline", "conditional", "once", "on-demand")   # stages.MANDATORY
_MAX_RETRIES_CAP = 5


def check_registry(root: Path) -> list[str]:
    """The stage registry is the one source of routing: every name in it is an agent file, every stage
    has a contract and a trigger, retries are bounded, each agent sits in exactly one seat, and the
    lists refer only to stages that exist. A check of the nu-sdlc checkout."""
    reg_path = root / _REGISTRY
    if not reg_path.is_file():
        return []
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        stages = [row["stage"] for row in reg["stages"]]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        return [f"{_REGISTRY}: not a registry ({e})"]
    errs: list[str] = []
    where = str(_REGISTRY)
    if len(set(stages)) != len(stages):
        errs.append(f"{where}: a stage id is used twice")
    phased = [s for ph in reg.get("phases") or [] for s in ph.get("stages") or []]
    if sorted(phased) != sorted(stages):
        errs.append(f"{where}: the phases list {sorted(phased)}, the stages are {sorted(stages)}")
    workflows = reg.get("workflows") or {}
    triggers = reg.get("triggers") or {}
    for row in reg["stages"]:
        c = row.get("contract")
        if not isinstance(c, dict) or c.get("mandatory") not in _MANDATORY:
            errs.append(f"{where}: stage {row['stage']} has no contract with `mandatory` one of {', '.join(_MANDATORY)}")
        elif c["mandatory"] == "conditional" and not c.get("applies_when"):
            errs.append(f"{where}: stage {row['stage']} is conditional and names no `applies_when`")
        t = triggers.get(row["stage"])
        if not isinstance(t, dict) or not (t.get("on_fail") or t.get("on_new_work_item")):
            errs.append(f"{where}: stage {row['stage']} has no trigger (on_fail, or on_new_work_item for on-demand)")
    for key, t in triggers.items():
        if key not in stages and key not in workflows:
            errs.append(f"{where}: trigger {key!r} names no stage or workflow")
            continue
        n = t.get("max_retries", 1)
        if "on_fail" in t and (not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= _MAX_RETRIES_CAP):
            errs.append(f"{where}: trigger {key}: max_retries {n!r} is not a whole number from 0 to {_MAX_RETRIES_CAP}")
        elif t.get("reassess") and (not isinstance(n, int) or n < 2):
            errs.append(f"{where}: trigger {key}: a reassess agent needs max_retries 2 or more")
        m = t.get("escalate_model")
        if m is not None and not (isinstance(m, str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,39}", m)):
            errs.append(f"{where}: trigger {key}: escalate_model {m!r} is not a model name such as opus")
    for key in reg.get("specialist_routing") or {}:
        if key not in stages:
            errs.append(f"{where}: specialist_routing {key!r} is not a stage")
    for key, w in workflows.items():
        if not w.get("agent"):
            errs.append(f"{where}: workflow {key} names no agent")
        for s in [*(w.get("skips") or []), *(w.get("optional") or [])]:
            if s not in stages:
                errs.append(f"{where}: workflow {key} skips {s!r}, which is not a stage")
    names = set(_AGENT_REF.findall(json.dumps({k: reg.get(k) for k in
                                                ("stages", "specialist_routing", "triggers", "workflows", "advisory", "seats")})))
    names = {n for n in names if not n.startswith(("nu-sdlc", "nu-skill-"))}   # the CLI and skills, not agents
    agents_dir = root / "agents"
    files = {p.stem for p in agents_dir.glob("nu-*.md")} if agents_dir.is_dir() else set()
    if files:
        errs += [f"{where}: names {n}, which has no agents/{n}.md" for n in sorted(names - files)]
        seat_count: dict[str, int] = {}
        for members in (reg.get("seats") or {}).values():
            for m in members:
                seat_count[m] = seat_count.get(m, 0) + 1
        errs += [f"{where}: {n} sits in {seat_count.get(n, 0)} seats; every agent sits in exactly one"
                 for n in sorted(files) if seat_count.get(n, 0) != 1]
    return errs


_DECIDER = "nu-decision-maker"
_DECIDE_CALL = re.compile(r"\bdecision\s+decide\b")


def check_decide_ownership(root: Path) -> list[str]:
    """`nu-sdlc decision decide` answers a deferred decision without a human. The CLI cannot tell
    which agent runs it, so the limit is here: only nu-decision-maker's file may name it."""
    return [f"{path.name}: names `decision decide` -- only {_DECIDER} answers a deferred decision; "
            "every other agent defers and leaves the answer to it"
            for path in _agent_files(root)
            if path.stem != _DECIDER and _DECIDE_CALL.search(path.read_text(encoding="utf-8"))]


_WORKFLOW_SKILL = "nu-sdlc-workflow"


def check_eval_coverage(root: Path) -> list[str]:
    """The workflow skill and every agent that invokes other agents is named in `covers` of at
    least one eval case. A unit test cannot see how a coordinator behaves; an eval can. A check
    of the nu-sdlc checkout: a product repo has installed agents and no eval cases."""
    files = _agent_files(root) if (root / "agents").is_dir() else []
    names = [p.stem for p in files
             if _agent_specifiers(_parse_frontmatter(p.read_text(encoding="utf-8"))[0])]
    if (root / "skills" / "enterprise-skills" / _WORKFLOW_SKILL / "SKILL.md").is_file():
        names.append(_WORKFLOW_SKILL)
    if not names:
        return []
    errs: list[str] = []
    covered: set[str] = set()
    for path in sorted((root / "evals" / "cases").glob("*.json")):
        try:
            covered.update(json.loads(path.read_text(encoding="utf-8")).get("covers") or [])
        except (json.JSONDecodeError, AttributeError):
            errs.append(f"{path.relative_to(root)}: not a JSON object")
    return errs + [f"{name}: no eval case names it in `covers` (evals/cases/*.json)"
                   for name in names if name not in covered]


def run(root: Path) -> list[str]:
    root = Path(root)
    return (check_agent_tool_coverage(root) + check_agent_allowlists(root) + check_agent_models(root)
            + check_agent_conduct_block(root) + check_agent_sections(root) + check_agent_skills(root)
            + check_agent_output_ownership(root) + check_decide_ownership(root) + check_seat_table(root) + check_registry(root)
            + check_skill_shape(root)
            + check_hand_written_state_lines(root) + check_secrets(root) + check_eval_coverage(root))
