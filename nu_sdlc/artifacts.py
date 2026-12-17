"""Artifact files: epics, stories, reviews. Markdown with a header block of `> **Field:** value` lines.

A story's acceptance criteria are a list under `## Acceptance Criteria`:

    - **AC1:** Given ..., When ..., Then ...
      - **Verify:** shell npm test
      - **Verified:** pending

`Verify:` is written by the author. `Verified:` is written only by `nu-sdlc verify`.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .ids import new_id

STATE_DIR = "nu-sdlc"
KIND_DIRS = {"epic": "epics", "story": "stories", "review": "reviews"}
_PREFIX = {"epic": "EP", "story": "US", "review": "RV"}
TIERS = ("autonomous", "async-review", "hard-gate")
STATUSES = ("Draft", "Ready", "In Progress", "Verified", "Done", "Blocked", "Abandoned")
CLOSED = ("Done", "Abandoned")             # nothing waits on a closed story; Abandoned is set by a human only
SHORT_PATH_ORIGINS = ("hotfix", "quick")   # epics that skip the interview and the planning stages
QUICK_STORY_CAP = 3

_H1 = re.compile(r"^#\s+(?P<id>[A-Z]{2}-[0-9A-Z]{12}):\s*(?P<title>.+?)\s*$", re.M)
# [ \t], not \s: an empty value must not read the next line as its value
_FIELD = re.compile(r"^>[ \t]*\*\*(?P<k>[A-Za-z][A-Za-z0-9-]*):\*\*[ \t]*(?P<v>.*?)[ \t]*$", re.M)
_AC = re.compile(
    r"^- \*\*AC(?P<n>\d+):\*\*\s*(?P<text>.+?)\n"
    r"(?:  - \*\*Verify:\*\*\s*(?P<verify>.*?)\n)?"
    r"(?:  - \*\*Verified:\*\*\s*(?P<verified>.*?)\n)?",
    re.M,
)
_SIGNOFF = re.compile(r"^Operator-Signoff:\s*(?P<who>\S.*?)\s+(?P<date>\d{4}-\d{2}-\d{2})\s*$", re.M)


# The header fields `nu-sdlc new` takes from `--field`, per kind. Every other field is the CLI's:
# Status, Tier, Verified, Branch, PR, ids, the review fields and the sign-off.
FIELD_EXTRAS = {"epic": ("Origin",), "story": ("Blast-Radius", "Depends-On", "Points", "Traces"), "review": ()}
# the fields `new` fills from its own options: --epic, --tier, --story, --author, --reviewer, --verdict
FIELD_OPTIONS = {"epic": (), "story": ("Epic", "Tier"), "review": ("Story", "Author", "Reviewer", "Verdict")}
_CLI_OWNED_NOTE = "Status, Tier, Verified, Branch, PR, ids, the review fields and the sign-off are set by the CLI"


def extra_field_problem(kind: str, key: str) -> str | None:
    """Why `new <kind> --field <key>=...` is refused, or None."""
    extras = FIELD_EXTRAS.get(kind, ())
    if key in extras:
        return None
    takes = f"--field {', '.join(extras)}" if extras else "no --field"
    return f"--field {key} is not allowed: a {kind} takes {takes} ({_CLI_OWNED_NOTE})"


def today() -> str:
    return _dt.date.today().isoformat()


def state_root(root: Path) -> Path:
    """The state folder: `<root>/nu-sdlc`. A parallel coordinator works in its own git worktree and
    sets NU_SDLC_STATE to the state folder of the main checkout, so every worktree shares one
    state folder while git commands act on the worktree."""
    override = os.environ.get("NU_SDLC_STATE")
    if not override:
        return Path(root) / STATE_DIR
    p = Path(override)
    if not p.is_absolute() or not p.is_dir():   # a typo would make an empty state and report "all done"
        raise SystemExit(f"NU_SDLC_STATE must be the absolute path of an existing state folder; found {override!r}")
    if (why := _foreign_state(str(Path(root).resolve()), str(p.resolve()))):
        raise SystemExit(f"NU_SDLC_STATE={override!r} is refused: {why}. It may only name the state folder of "
                         "this repository's main checkout (one git repository, its worktrees included)")
    return p


_PROTECTED_NAMES = re.compile(r"\.mcp\.json|\.claude\.json|humans\.json|(?:nu_sdlc|sitecustomize|usercustomize)\.py|.*\.pth")


def refuse_protected_output(out: Path) -> Path:
    """`out` resolved, or SystemExit when a command's own output would land on a path the guard protects:
    the agent's configuration, git's folder, a state folder, the human store, the code that decides (or a
    look-alike Python would load in its place). The guard reads a nu-sdlc command as the CLI at work and lets
    it through, so the CLI holds its output options to these paths itself, whatever --root, HOME or the
    spelling of a name on a case-blind file system say. Any folder named nu_sdlc is refused: Python would
    import it."""
    from ._hooks import guard_fields
    p = Path(out).expanduser().resolve()
    parts = [part.casefold() for part in p.parts]
    for i in range(len(parts) - 3, 0, -1):                    # `.claude/worktrees/<name>/` is a checkout, not configuration
        if parts[i - 1:i + 1] == [".claude", "worktrees"]:
            parts = parts[i + 2:]
            break
    code = Path(guard_fields._code_root())
    folders = [Path(guard_fields._store_dir()), *(code / d for d in (
        "agents", "skills", "seats", "scripts", "evals", "architecture-principles", "business-context", "mcp"))]
    if not Path.cwd().resolve().is_relative_to(code):         # at work in another repository: no part of the checkout
        folders.append(code)
    above = [d for d in (p, *p.parents) if d.exists()]
    if ({".claude", ".git", "nu_sdlc"} & set(parts) or ".vol" in parts      # macOS: a file by its inode, nameless
            or (".config", "nu-sdlc") in zip(parts, parts[1:])
            or _PROTECTED_NAMES.fullmatch(p.name.casefold())
            or any((d / ".ledger").is_dir() for d in above)
            or any(f.exists() and d.samefile(f) for f in folders for d in above)):
        raise SystemExit(f"{p} is a protected path (the agent's configuration, git's folder, a nu-sdlc state folder, "
                         "the human store or nu-sdlc's own code); nothing was written. Choose another destination")
    return p


def write_output(out: Path, text: str) -> None:
    """A new file in the place of `out`, never a write into what is there: a hard link would carry it to
    another file. A reader never sees half of it. A device or a pipe is written as it is."""
    if out.exists() and not out.is_file():
        out.write_text(text, encoding="utf-8")
        return
    tmp = out.with_name(out.name + ".tmp")
    tmp.unlink(missing_ok=True)                               # a link left there would be written through
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out)


_STATE_CHECKS: dict[tuple[str, str], str] = {}


def _git_rev_parse(path: str, what: str) -> str | None:
    import subprocess
    try:
        r = subprocess.run(["git", "-C", path, "rev-parse", what], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    d = Path(r.stdout.strip())
    return str((d if d.is_absolute() else Path(path) / d).resolve())


def _git_common_dir(path: str) -> str | None:
    """The repository's shared git folder, or None; for a folder that is not a worktree's top level, None:
    a `nu-sdlc` folder nested deeper in the tree is not a state folder."""
    if _git_rev_parse(path, "--show-toplevel") != str(Path(path).resolve()):
        return None
    return _git_rev_parse(path, "--git-common-dir")


def _foreign_state(root: str, override: str) -> str:
    """Why the override cannot be this repository's state folder, or "". The override, symbolic links
    resolved, is a folder named `nu-sdlc` holding config.json, and its parent shares one git
    repository with `root` (a worktree shares its main checkout's), and its ledger id is not another
    than the one `root` commits in its own nu-sdlc/config.json (U3). Cached per process, with the
    cross-project verdict `isolation_verdict` reads."""
    key = (root, override)
    if key not in _STATE_CHECKS:
        o = Path(override)
        verdict = None
        if o.name != STATE_DIR or not (o / "config.json").is_file():
            why = f"it resolves to {override}, not a `{STATE_DIR}` folder holding config.json"
        elif o == Path(root) / STATE_DIR:
            why = ""
        else:
            mine, theirs = _git_rev_parse(root, "--git-common-dir"), _git_common_dir(str(o.parent))
            own, other = _ledger_id_of(Path(root) / STATE_DIR), _ledger_id_of(o)
            ids = "unknown" if not (own and other) else "same" if own == other else "other"
            if not (mine and mine == theirs):
                why = "it belongs to another git repository" if mine and theirs else "its git repository cannot be told"
                verdict = (ISOLATION_REFUSED + f" via=state-override check=git ids={ids}", "info")
            elif ids == "other":
                why = ("its ledger id is not the one this checkout commits in its own nu-sdlc/config.json: "
                       "another project's state in the same git repository")
                verdict = (ISOLATION_CROSSED + f" via=state-override check=ledger-id ids={ids}", "fail")
            else:
                why = ""
                verdict = (ISOLATION_KEPT + f" via=state-override check=git ids={ids}", "info")
        _STATE_CHECKS[key] = why
        _STATE_VERDICTS[key] = verdict
    return _STATE_CHECKS[key]


# U3: the reserved-name record of each time a command meets a state folder outside its own checkout
# (NU_SDLC_STATE naming another folder), written by cli._log_isolation, never into the foreign state
ISOLATION_STAGE = "isolation"
ISOLATION_NOTE = "cross-project "
ISOLATION_KEPT = ISOLATION_NOTE + "kept"          # the same project's shared state: the act goes on
ISOLATION_REFUSED = ISOLATION_NOTE + "refused"    # another git repository's state: refused by the git check
ISOLATION_CROSSED = ISOLATION_NOTE + "crossed"    # the git check let another project's state through; the
#                                                   ledger-id check refused it: a miss of the git check
_STATE_VERDICTS: dict[tuple[str, str], tuple[str, str] | None] = {}


def _ledger_id_of(state: Path) -> str | None:
    try:
        lid = json.loads((state / "config.json").read_text(encoding="utf-8")).get("ledger_id")
    except (OSError, ValueError, AttributeError):
        return None
    return lid if isinstance(lid, str) and lid else None


def isolation_verdict(root: Path) -> tuple[str, str, Path | None] | None:
    """(note, outcome, where to record it) when NU_SDLC_STATE names a state folder other than `root`'s own,
    or None (no override, the root's own folder, or an override that is not a state folder at all: a typo,
    not another project). Where: the shared state when the act goes on (`kept`); otherwise this repository's
    own state - its main checkout's when that shares `root`'s git repository and carries `root`'s ledger id,
    else `root`'s own nu-sdlc/ - never the foreign folder; None when it has none."""
    override = os.environ.get("NU_SDLC_STATE")
    if not override or not Path(override).is_absolute() or not Path(override).is_dir():
        return None
    r, o = str(Path(root).resolve()), str(Path(override).resolve())
    _foreign_state(r, o)
    if (v := _STATE_VERDICTS.get((r, o))) is None:
        return None
    note, outcome = v
    if note.startswith(ISOLATION_KEPT):
        return note, outcome, Path(o)
    own = Path(r) / STATE_DIR
    common = _git_rev_parse(r, "--git-common-dir")
    main = Path(common).parent / STATE_DIR if common else None
    if (main is not None and main != Path(o) and (main / "config.json").is_file()
            and _git_common_dir(str(main.parent)) == common
            and (_ledger_id_of(own) is None or _ledger_id_of(main) in (None, _ledger_id_of(own)))):
        return note, outcome, main
    return note, outcome, own if (own / "config.json").is_file() and own != Path(o) else None


def load_config(root: Path) -> dict:
    cfg = {
        "require_ac_verification": True,
        "tier_default": "async-review",
        "verify_timeout_sec": 600,
        "operator_signoff_for": ["hard-gate"],
        # fnmatch patterns the verify floor matches on each changed path and on each of its folders,
        # case-insensitive. A repo extends them by setting the whole list in its config.json.
        "sensitive_paths": ["*auth*", "*session*", "*token*", "*password*", "*payment*", "*billing*",
                            "*crypto*", "*secret*", "*pii*", "*personal*data*", "*.pem", "*.key"],
        "not_quick_paths": ["*migration*", "*schema*", "*.tf", "dockerfile*", "docker-compose*", "k8s", "helm",
                            ".github/workflows/*", "openapi*", "*.proto", "*.graphql"],
        # documentation and the changelog, repo-relative files, folders or globs (paths.covers, not the
        # segment match above): a commit that touches only these after the verified commit leaves the
        # evidence current, and they need no Blast-Radius
        "release_paths": ["*.md", "docs/", "CHANGELOG*"],
        "stale_started_minutes": 120,      # a stage `started` this long ago with nothing after it: the run died
        # AGENTS.md rule 3 as a check (status.problems); off unless the config sets it. `nu-sdlc init`
        # writes true once the stage prompts and the eval setups log the record
        "security_review_required": False,
        # human.problems: every human-only effect cites an authorization, with no exemption for records
        # from before the first enrollment; off unless the config sets it. `nu-sdlc init` writes true
        "human_auth_required": False,
        # stages.py: the plan gate at Stage 09/10, evidence notes and the ticket check; off unless the
        # config sets it. `nu-sdlc init` writes true
        "stage_contracts": False,
        # status.py: every move is recorded by `transition`, the gate holds a story's status to the
        # record, a Done story is judged by today's rules and shows its branch, floor pass and merge;
        # verify.py: a shell criterion's Verified line needs a recorded `verify run`. Off unless the
        # config sets it. `nu-sdlc init` writes true
        "transition_records": False,
        # cli.cmd_next: no work is handed out until a human is enrolled, so the first enrollment is the
        # owner's, not an agent's (audit X7). Off unless the config sets it. `nu-sdlc init` writes true
        "human_before_work": False,
        # reviews.record: a code or security review's reviewer needs a run of that agent on the subject,
        # recorded by the Agent tool hook after the latest request (audit G4). Off unless the config
        # sets it. `nu-sdlc init` writes true
        "reviewer_runs": False,
        # floor.missing_security_checks: none required unless the config names them. `nu-sdlc init` writes
        # sast and deps from async-review up, so an older repository keeps its floor as it was
        "security_checks": {"from_tier": "hard-gate", "commands": []},
    }
    p = state_root(root) / "config.json"
    if p.exists():
        cfg.update(json.loads(p.read_text()))
    if cfg["tier_default"] not in TIERS:
        raise SystemExit(f"config error: tier_default {cfg['tier_default']!r} not in {TIERS}")
    m = cfg.get("max_stories_per_run", 20)
    if not isinstance(m, int) or isinstance(m, bool) or m < 0:
        raise SystemExit(f"config error: max_stories_per_run {m!r} must be a whole number, 0 for no limit")
    st = cfg["stale_started_minutes"]
    if not isinstance(st, int) or isinstance(st, bool) or st < 1:
        raise SystemExit(f"config error: stale_started_minutes {st!r} must be a positive whole number of minutes")
    if not isinstance(cfg.get("operator_signoff_for", []), list):
        raise SystemExit("config error: operator_signoff_for must be a list of tiers")
    return cfg


@dataclass
class AC:
    n: int
    text: str
    verify: str | None
    verified: str  # 'pending' | 'yes (date)' | 'no (date)' | 'manual: <who> <date>'

    @property
    def passed(self) -> bool:
        return self.verified.startswith("yes") or self.verified.startswith("manual:")


@dataclass
class Artifact:
    kind: str
    id: str
    title: str
    path: Path
    fields: dict[str, str]
    text: str
    acs: list[AC] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.fields.get("Status", "Draft")

    @property
    def tier(self) -> str | None:
        return self.fields.get("Tier") or None

    def signoffs(self) -> list[str]:
        return [f"{m.group('who')} {m.group('date')}" for m in _SIGNOFF.finditer(self.text)]


def parse(path: Path) -> Artifact | None:
    return _parse_text(path.read_text(encoding="utf-8"), path)


def _parse_text(text: str, path: Path) -> Artifact | None:
    m = _H1.search(text)
    if not m:
        return None
    aid = m.group("id")
    kind = {v: k for k, v in _PREFIX.items()}.get(aid[:2])
    if kind is None:
        return None
    head = text.split("\n## ", 1)[0]
    fields = {fm.group("k"): fm.group("v") for fm in _FIELD.finditer(head)}
    acs = []
    if kind == "story":
        for am in _AC.finditer(text):
            acs.append(AC(int(am.group("n")), am.group("text").strip(), (am.group("verify") or "").strip() or None,
                          (am.group("verified") or "pending").strip()))
    return Artifact(kind, aid, m.group("title"), path, fields, text, acs)


def load_all(root: Path, kind: str) -> list[Artifact]:
    """The artifacts of one kind. A file that cannot be parsed is left out here; `unparsable`
    names it, and the gate and `next` report it."""
    d = state_root(root) / KIND_DIRS[kind]
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("*.md")):
        try:
            a = parse(p)
        except UnicodeDecodeError:
            continue
        if a and a.kind == kind:
            out.append(a)
    return out


def unparsable(root: Path, kind: str) -> list[Path]:
    """Files in the folder of `kind` that `load_all` leaves out: not UTF-8, no `# <id>: <title>`
    heading, or the id of another kind."""
    d = state_root(root) / KIND_DIRS[kind]
    out = []
    for p in sorted(d.glob("*.md")) if d.exists() else []:
        try:
            m = _H1.search(p.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            m = None
        if m is None or m.group("id")[:2] != _PREFIX[kind]:
            out.append(p)
    return out


def find(root: Path, aid: str) -> Artifact:
    for kind in KIND_DIRS:
        for a in load_all(root, kind):
            if a.id == aid:
                return a
    raise SystemExit(f"no artifact with id {aid}")


def _slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:50].rstrip("-") or "untitled"


def _write(path: Path, text: str) -> None:
    """Atomic, like the JSON state files: a crash mid-write leaves the old file whole."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _update(a: Artifact, change) -> None:
    """Apply `change` (fresh text -> new text) to the file as it is now, under one lock for all
    artifact files, then bring the in-memory copy in line. Two processes that each change one line
    of the same story both keep their change; a caller's stale copy never writes back old lines."""
    from . import locks    # locks imports this module
    with locks.locked(a.path.parents[2], "artifacts"):    # <root>/<state dir>/<kind>/<file>: NU_SDLC_STATE wins
        try:
            fresh = a.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise SystemExit(f"{a.path}: the file is gone; nothing was written")
        text = change(fresh)
        parsed = _parse_text(text, a.path)
        if parsed is None or parsed.id != a.id:
            raise SystemExit(f"{a.path}: the file no longer reads as {a.id}; nothing was written")
        _write(a.path, text)
    a.text = text
    a.fields.clear()
    a.fields.update(parsed.fields)
    a.acs[:] = parsed.acs


def _with_field(text: str, path: Path, key: str, value: str) -> str:
    pat = re.compile(rf"^>\s*\*\*{re.escape(key)}:\*\*.*$", re.M)
    line = f"> **{key}:** {value}"
    if pat.search(text):
        return pat.sub(lambda _m: line, text, count=1)   # a function: the value is never a template
    # insert after the last header field
    last = None
    for fm in _FIELD.finditer(text.split("\n## ", 1)[0]):
        last = fm
    if last is None:
        raise SystemExit(f"{path}: no header block to add {key} to")
    return text[: last.end()] + "\n" + line + text[last.end():]


def set_field(a: Artifact, key: str, value: str) -> None:
    """Set or add a header field, preserving order, on the file as it is now."""
    _update(a, lambda text: _with_field(text, a.path, key, value))


class TierLoosened(SystemExit):
    """`set_tier` refused a looser tier; `current` is the tier the file held (cli.cmd_tier records the refusal)."""

    def __init__(self, message: str, current: str):
        super().__init__(message)
        self.current = current


def set_tier(root: Path, story_id: str, tier: str) -> Artifact:
    """The Architect/QA seat's one hand-set field, as a CLI call: refuses to loosen
    immediately (tier-gate would also catch it later, at the gate)."""
    if tier not in TIERS:
        raise SystemExit(f"Tier {tier!r} not in {TIERS}")
    s = find(root, story_id)
    if s.kind != "story":
        raise SystemExit(f"{story_id} is a {s.kind}; only stories carry a tier")
    default = load_config(root)["tier_default"]

    def tighten(text: str) -> str:              # judged on the file as it is under the lock
        fresh = _parse_text(text, s.path)
        cur = (fresh.tier if fresh else None) or default
        if cur in TIERS and TIERS.index(tier) < TIERS.index(cur):
            raise TierLoosened(f"{story_id}: tier may only tighten ({cur} -> {tier} loosens)", cur)
        return _with_field(text, s.path, "Tier", tier)
    _update(s, tighten)
    return s


def depends_on(a: Artifact) -> list[str]:
    raw = a.fields.get("Depends-On", "")
    return [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]


def set_depends_on(root: Path, story_id: str, deps: list[str]) -> Artifact:
    s = find(root, story_id)
    if s.kind != "story":
        raise SystemExit(f"{story_id} is a {s.kind}")
    by_id = {x.id: x for x in load_all(root, "story")}
    for d in deps:
        if d == story_id:
            raise SystemExit(f"{story_id} cannot depend on itself")
        if d not in by_id:
            raise SystemExit(f"{d} is not a story")
    # would this close a cycle? walk from each dep back through Depends-On
    seen, stack = set(), list(deps)
    while stack:
        cur = stack.pop()
        if cur == story_id:
            raise SystemExit(f"{story_id}: dependency cycle via {', '.join(deps)}")
        if cur in seen or cur not in by_id:
            continue
        seen.add(cur)
        stack.extend(depends_on(by_id[cur]))
    set_field(s, "Depends-On", ", ".join(deps))
    return s


def set_verified(a: Artifact, n: int, value: str) -> None:
    """Rewrite one AC's Verified line. The only writer of Verified: in the system."""
    pat = re.compile(rf"(^- \*\*AC{n}:\*\*.*\n(?:  - \*\*Verify:\*\*.*\n)?)(  - \*\*Verified:\*\*.*\n)?", re.M)

    def stamp(text: str) -> str:
        m = pat.search(text)
        if not m:
            raise SystemExit(f"{a.path}: no AC{n}")
        return text[: m.start()] + m.group(1) + f"  - **Verified:** {value}\n" + text[m.end():]
    _update(a, stamp)


def _require_seats(root: Path, *names: str) -> None:
    """Author and Reviewer each name a seat or an agent of a seat (AGENT-CONTRACT-SPEC.md, Seats)."""
    from .loop import load_seats, seat_key
    seats = load_seats(root)
    if not seats:
        raise SystemExit("no seat table in the stage registry; run `nu-sdlc install`, then create the review again")
    for name in names:
        if seat_key(seats, name).startswith("name:"):
            raise SystemExit(f"{name!r} is not a seat or an agent of a seat; --author and --reviewer name one of: "
                             f"{', '.join(seats)} (or an agent that sits in one)")


def _readback_problem(parsed: Artifact | None, aid: str, title: str, fields: dict[str, str],
                      acs: list[tuple[str, str]] | None, signoff: bool) -> str | None:
    """What reads back from the rendered file differently from what `new` was given, or None."""
    if parsed is None or parsed.id != aid or parsed.title != title:
        return "the title"
    if parsed.fields != fields:
        return "the header fields"
    if acs is not None and [(a.n, a.text, a.verify, a.verified) for a in parsed.acs] != [
            (i, text, verify, "pending") for i, (text, verify) in enumerate(acs, 1)]:
        return "the acceptance criteria"
    if bool(parsed.signoffs()) != signoff:
        return "a sign-off line"
    return None


def new_artifact(root: Path, kind: str, title: str, *, fields: dict[str, str] | None = None,
                 acs: list[tuple[str, str | None]] | None = None, body: str = "", date: str | None = None,
                 now_ms: int | None = None, owned: dict[str, str] | None = None,
                 signoff_auth: str | None = None) -> Artifact:
    """A new artifact in its first state. `fields` are the ones an author gives (FIELD_OPTIONS and
    FIELD_EXTRAS); `owned` are fields the CLI itself sets (adopt's Origin and Branch). A sign-off
    line is written only by `loop.signoff`, which passes the nonce of the human's authorization."""
    if kind not in KIND_DIRS:
        raise SystemExit(f"unknown kind {kind}; one of {sorted(KIND_DIRS)}")
    given = {k: str(v).strip() for k, v in (fields or {}).items()}
    title = str(title).strip()
    acs = None if acs is None else [(str(t).strip(), str(v or "").strip() or "manual") for t, v in acs]
    # one line each: a line break would start a line of its own, a Verified: or sign-off line among them
    for what in (title, *given, *given.values(), *(x for ac in acs or [] for x in ac)):
        if "".join(what.splitlines()) != what:
            raise SystemExit(f"a newline is not allowed in a title, a field, a criterion or a Verify line: {what!r}")
    allowed = FIELD_OPTIONS[kind] + FIELD_EXTRAS[kind]
    for k in given:
        if k not in allowed:
            raise SystemExit(f"{k} is not a field `nu-sdlc new` sets on a {kind}; it takes "
                             f"{', '.join(allowed) or 'none'} ({_CLI_OWNED_NOTE})")
    fields = {**given, **(owned or {})}
    cfg = load_config(root)
    aid = new_id(kind, now_ms=now_ms)
    date = date or today()
    if kind == "story":
        fields["Status"] = "Draft"
        fields.setdefault("Tier", cfg["tier_default"])
        if fields["Tier"] not in TIERS:
            raise SystemExit(f"Tier {fields['Tier']!r} not in {TIERS}")
        if "Epic" not in fields:
            raise SystemExit("a story needs --epic <EP-id>")
        origin = find(root, fields["Epic"]).fields.get("Origin")  # the epic must exist
        if origin in SHORT_PATH_ORIGINS and fields["Tier"] == "autonomous":
            raise SystemExit(f"a story of a {origin} epic is never autonomous: no threat model stands behind it. "
                             "Use --tier async-review or --tier hard-gate")
        if origin == "quick":
            from .interview import fits
            if not fits(root, fields["Epic"]):
                raise SystemExit(f"a story of a quick epic needs a fit check on record that holds on all four lines: "
                                 f"`nu-sdlc fit {fields['Epic']} --small yes --no-data-store yes --no-shared-contract yes "
                                 "--no-signin-payment-infra yes --by <agent>`; a request that fails a line goes "
                                 "through `/nu-sdlc start --full`")
        if origin == "quick" and sum(s.fields.get("Epic") == fields["Epic"] for s in load_all(root, "story")) >= QUICK_STORY_CAP:
            raise SystemExit(f"a quick epic holds at most {QUICK_STORY_CAP} stories; a request that needs more "
                             "goes through `/nu-sdlc start --full`")
        if not acs:
            raise SystemExit("a story needs at least one acceptance criterion (--ac)")
    elif kind == "epic":
        fields["Status"] = "Draft"
    elif kind == "review":
        # a stamped review of an epic's design (reviews.record) names its Epic instead of a Story
        subject = "Epic" if "Kind" in fields and "Epic" in fields else "Story"
        for k in (subject, "Author", "Reviewer", "Verdict"):
            if k not in fields:
                raise SystemExit(f"a review needs --{k.lower()}")
        find(root, fields[subject])
    fields["Created"] = date
    fields.setdefault("Created-by", "nu-sdlc new")

    lines = [f"# {aid}: {title}", ""]
    lines += [f"> **{k}:** {v}" for k, v in fields.items()]
    lines.append("")
    if kind == "story":
        lines += ["## User Story", "", body or "**As a** ...\n**I want** ...\n**So that** ...", "",
                  "## Acceptance Criteria", ""]
        for i, (text, verify) in enumerate(acs, 1):
            lines.append(f"- **AC{i}:** {text}")
            lines.append(f"  - **Verify:** {verify or 'manual'}")
            lines.append("  - **Verified:** pending")
        lines.append("")
    elif kind == "epic":
        lines += ["## Goal", "", body or "...", ""]
    else:
        lines += ["## Findings", "", body or "...", ""]
    text = "\n".join(lines)
    d = state_root(root) / KIND_DIRS[kind]
    p = d / f"{aid}-{_slug(title)}.md"
    if _SIGNOFF.search(text) and not signoff_auth:   # the whole rendered file, not the body only
        raise SystemExit("a sign-off line is human-only: `nu-sdlc signoff` writes it after the human typed the "
                         "passphrase at a terminal; `nu-sdlc new` never does")
    what = _readback_problem(_parse_text(text, p), aid, title, fields, acs if kind == "story" else None,
                             signoff=bool(signoff_auth))
    if what:
        raise SystemExit(f"refused: {what} of this {kind} reads back differently from what was given. A new {kind} "
                         "starts as Draft with every criterion pending; Status, Verify, Verified and sign-off lines and "
                         "header fields come only from the options of `nu-sdlc new` and the CLI")
    if kind == "review" and not signoff_auth and "Kind" not in fields:   # reviews.record judges a stamped one
        _require_seats(root, fields["Author"], fields["Reviewer"])
    d.mkdir(parents=True, exist_ok=True)
    _write(p, text)
    return parse(p)
