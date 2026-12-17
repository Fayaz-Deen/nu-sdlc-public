"""Reviews in five states kept apart: requested, performed, validated, accepted or rejected, stale.

requested  `nu-sdlc review request <id> --kind code|security --by <agent>` logs one ledger event
           under the reserved name: the kind, a request id, the subject's tip and a hash of its
           measured paths (release paths left out). Refused when the tip is unknown or the paths
           cannot be measured, and on a checkout with uncommitted changes.
performed  `nu-sdlc new review ... --kind <k>` needs an open request of that kind on the current tip
           and paths (one request, one review). The CLI stamps fields only it writes: `Kind`,
           `Commit`, `Paths-SHA1`, `Request`, `Findings-SHA256`, and for a security review
           `Scope-Paths` (the sensitive measured paths, or `design` for an epic). The author's seats
           are written from the ledger, never from what the caller types. It then logs the SHA-256
           of the whole file as written (`log_file`), as every CLI write to a review file does.
validated  `state()`, computed on every call and never stored: the subject exists; the request is a
           CLI event of that kind for that subject, commit and paths, used by no earlier review; the
           file is the one the ledger recorded (missing, changed, or never recorded: invalid); the
           findings hold a findings table or `No findings.` and one `Checked:` line (a code review's
           names a path the story changed); `Commit` is behind the story's tip; the author's seats
           are those of the agents that logged Stage 10 work for the story (none on record, or a
           name no seat holds: refused, unknown is unsafe); the reviewer is an agent of another seat
           (a security reviewer sits in Security).
accepted   the verdict, set by the CLI from the findings table: a code review fails on any open
           finding, a security review on an open critical or high one. A disposition closes a row
           only when it holds: `fixed <commit>`, a commit of the story's own (after its fork point,
           behind the review's commit) that changes a path outside `release_paths`, whose patch id
           (`git patch-id --stable`) none of the commits the request of the review that last had the
           row `open` recorded has: a new change, so a rebased or amended copy of reviewed work is no
           fix. It proves a new change to code, not that it fixes the finding; QA checking each row
           again is the safeguard. `accepted <DC-id>`: a decision of the story or its epic whose
           question holds the finding's text, answered by a human with one of its own options that
           starts with the word `accept`. `mitigated <test>` (a story's security review only): a test
           file the story's own commits added or changed, not empty at the tip. An epic's design
           review takes `open` or `accepted` only. A findings table holds at most 200 rows. The next review answers every row the
           previous one left open; a row it leaves out stays open, and a carried row keeps its
           severity (a lower one is refused). The caller's `--verdict` may only make it stricter.
stale      for the move to Done and `gate --release --story` only (a story already Done never
           starts to fail): a code review is stale once a path outside `release_paths` changed
           between its `Commit` and the tip, or the measured paths differ from `Paths-SHA1`; a
           security review is stale once the sensitive measured paths are not all in `Scope-Paths`,
           or a sensitive path changed after its `Commit`. A story whose branch is gone after its
           merge is judged on the commit the verify floor last passed on.

What this proves: the records are consistent with the ledger and git. What it does not: who ran a
command. Every name in the ledger is written by whoever called the CLI, so seat independence is
"consistent with the ledger", not proof of who reviewed, and who asked for a review is a typed name.
The file hash (normalised: line endings, trailing spaces and blank lines aside) stops an edit made
outside the CLI from passing, and the guard refuses an agent's edit of a recorded review; a process
that writes the ledger file directly, through the library or a shell spelling the guard does not
read, can forge the hash event, as it can every reserved-name record. Only a human repairs a record
(the review restamp command, review_records.py). A findings file (`--findings-file`) must lie inside the repository or the workspace root,
with no `..` and no symlink; who wrote it cannot be known. Outside a git repository there is no
commit: `Commit` and `Paths-SHA1` are `none` and the checks that need git are skipped, as for verify
evidence. One call shares one cache (`cache`): the ledger is read once, each review parsed once, each
git question asked once, whatever the number of stories.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path

from . import decisions, gitio, memory, release
from .artifacts import _SIGNOFF, CLOSED, Artifact, find, load_all, load_config, new_artifact
from .findings import (BLOCKING, DESIGN, KINDS, NO_FINDINGS, NONE, SEVERITIES, Row, findings_sha256,  # noqa: F401
                       parse, read_findings_file, section, workspace_root)
from .review_facts import (AGENT, _all_reviews, _ancestor, _cfg, _file_sha, _files, _found, _git, _mine,
                           _in_git, _once, _seat_table, _seats, _usable, authors, own_commits,
                           patch_ids, reaches, requests,
                           stage10_agents, subject_tip)  # noqa: F401  (stage10_agents: callers import it from here)
from .review_records import integrity_problems, log_file, restamp, withdrawn  # noqa: F401  (callers use reviews.*)

SECURITY_SEAT = "Security"
ACCEPT_OPTIONS = ("accept the risk", "accept")      # the decision options that accept a finding (11-verification.md)
_STAGE = {"code": "11-verification", "security": "09-planning"}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_RANK = {s: i for i, s in enumerate(reversed(SEVERITIES))}        # low 0 ... critical 3
_CHANGED = ("the review file was changed after it was recorded, or was never recorded by the CLI; record a new review "
            "(a human repairs a recorded one with `nu-sdlc review restamp <RV-id>`)")


# ---------- one call, one cache ----------

def _parsed(r: Artifact, kind: str, cache: dict) -> tuple[list[Row], list[str], list[str]]:
    memo = cache.setdefault("parsed", {})
    key = (r.id, kind, hash(r.text))
    if key not in memo:
        memo[key] = parse(section(r.text), kind)
    return memo[key]


# ---------- the subject: its tip, its paths, its authors ----------

def snapshot(root: Path, subj: Artifact, cache: dict | None = None) -> dict:
    """{commit, paths, sha1} now; SystemExit when the tip is unknown or the paths cannot be measured."""
    cache = {} if cache is None else cache
    if not _in_git(root, cache):
        return {"commit": NONE, "paths": None, "sha1": NONE}
    tip = subject_tip(root, subj, cache)
    if tip is None:
        raise SystemExit(f"{subj.id}: its tip is unknown (its branch is gone): nothing can be reviewed; its branch is "
                         "put back where `nu-sdlc branch start` left it")
    if subj.kind == "epic":
        return {"commit": tip, "paths": set(), "sha1": DESIGN}
    found, why, _ = gitio.measure(root, subj, cache)
    if found is None:
        raise SystemExit(f"{subj.id}: the paths it changed cannot be measured ({why}): nothing can be reviewed")
    return {"commit": tip, "paths": found, "sha1": paths_sha1(root, found)}


def paths_sha1(root: Path, found: set[str]) -> str:
    """The hash of the sorted measured paths, release paths left out (Stage 12's documentation)."""
    usable, _ = release.release_paths(root)
    code = sorted(p for p in found if not release.is_release_path(p, usable))
    return hashlib.sha1("\n".join(code).encode("utf-8")).hexdigest()


def _subject(root: Path, aid: str, kind: str) -> Artifact:
    if kind not in KINDS:
        raise SystemExit(f"--kind is one of {', '.join(KINDS)}")
    subj = find(root, aid)
    if kind == "code" and subj.kind != "story":
        raise SystemExit(f"a code review is of a story; {aid} is an {subj.kind}")
    if subj.kind not in ("story", "epic"):
        raise SystemExit(f"a security review is of a story or of an epic's design; {aid} is a {subj.kind}")
    if subj.kind == "story" and subj.status in CLOSED:
        raise SystemExit(f"{aid} is {subj.status}: a closed story is not reviewed again")
    return subj


def _refuse_dirty(root: Path) -> None:
    if _in_git(root) and (left := gitio.dirty(root)):
        raise SystemExit("a review is of a commit; commit or remove these uncommitted changes first: " + ", ".join(left[:10]))


def _reviewer_problem(root: Path, reviewer: str, kind: str, by_seat: dict[str, list[str]], sid: str,
                      cache: dict | None = None) -> str | None:
    seat_key = _seats()[1]
    k = seat_key(_seat_table(root, {} if cache is None else cache), reviewer)
    if k.startswith("name:"):
        return f"the reviewer {reviewer!r} is not an agent of any seat in the registry; name the agent (nu-code-reviewer)"
    seat = k[len("seat:"):]
    if reviewer.strip().lower() == seat.lower():
        return f"the reviewer is an agent of a seat (an agent name such as nu-code-reviewer), not the seat name {seat}"
    if kind == "security" and seat != SECURITY_SEAT:
        return f"a security review's reviewer is an agent of the {SECURITY_SEAT} seat; {reviewer} sits in {seat}"
    if seat in by_seat:
        return (f"the reviewer {reviewer} sits in {seat}, a seat that did Stage 10 work on {sid} "
                f"({', '.join(by_seat[seat])}); a reviewer of another seat records it")
    return None


def _run_problem(root: Path, reviewer: str, subj: Artifact, kind: str, rid: str, cache: dict) -> str | None:
    """Config `reviewer_runs`: the Agent tool hook recorded a run of `reviewer` on the subject after the
    request `rid`. Ledger order, not time: two events in one second keep their order. Stage 10 work by
    the reviewer stays refused by the seat rule."""
    from ._hooks.agent_run import NOTE, STAGE
    if not _cfg(root, cache).get("reviewer_runs"):
        return None
    mine = [e for e in _mine(root, cache) if e["artifact_id"] == subj.id]
    at = next((i for i, e in enumerate(mine) if f" id={rid} " in e["note"] and e["note"].startswith("review requested")), None)
    after = mine[at + 1:] if at is not None else []
    if any(e["stage"] == STAGE and (m := NOTE.match(e["note"])) and m["agent"] == reviewer for e in after):
        return None
    return (f"no recorded run of {reviewer} on {subj.id} after the review request {rid}: start {reviewer} with the "
            f"Agent tool, naming {subj.id} in its prompt, and let it record the {kind} review itself")


# ---------- validated, accepted or rejected ----------

class _Ctx:
    """What one call reads once for a subject: git, its tip, its own commits, its authors, the
    requests; every git question goes through the call's cache."""

    def __init__(self, root: Path, subj: Artifact, cache: dict):
        self.root, self.subj, self.cache = root, subj, cache
        self.git = _in_git(root, cache)
        self.tip = subject_tip(root, subj, cache) if self.git else None
        self.requests = requests(root, subj.id, cache)
        self.by_seat, self.author_problem = authors(root, subj, cache)
        self.epic = subj.fields.get("Epic") if subj.kind == "story" else subj.id

    @property
    def own(self) -> dict | None:
        """{fork, commits} of the story's own commits up to its tip (review_facts.own_commits), or None."""
        if not self.git or self.subj.kind != "story" or not self.tip:
            return None
        return own_commits(self.root, self.subj, self.tip, self.cache)

    @property
    def found(self) -> set[str] | None:
        """The paths the story's own commits changed; the measured paths when those cannot be read."""
        if not self.git or self.subj.kind != "story":
            return None
        if (own := self.own) is not None:
            return {p for c in own["commits"].values() for p in c["paths"]}
        return _found(self.root, self.subj, self.cache)

    def behind(self, a: str, b: str) -> bool:
        """`a` is `b` or an ancestor of it: from the story's own commits when both are there, else git."""
        if a == b:
            return True
        own = self.own
        if own and b in own["commits"] and (a in own["commits"] or a == own["fork"]):
            return reaches(own["commits"], b, a)
        return _ancestor(self.root, self.cache, a, b)

    def decision(self, did: str) -> dict | None:
        rows = _once(self.cache, "decisions", lambda: {d["id"]: d for d in decisions.load(self.root)})
        return rows.get(did)


def _acceptance_problem(ctx: _Ctx, row: Row) -> str | None:
    d = ctx.decision(row.ref)
    if d is None or d.get("story") not in (ctx.subj.id, ctx.epic):
        return f"{row.ref} is no decision of {ctx.subj.id} or its epic"
    if d.get("status") != "resolved" or d.get("basis"):
        return f"{row.ref} is not resolved by a human"
    if row.key not in " ".join(str(d.get("question") or "").lower().split()):
        return f"{row.ref} does not ask about this finding (its question holds the finding's text)"
    answer = str(d.get("answer") or "").strip()
    chosen = next((o for o in (str(x).strip() for x in d.get("options") or []) if o.casefold() == answer.casefold()), None)
    if chosen is None:
        return f"{row.ref} was answered {answer!r}, which is none of its options"
    if " ".join(chosen.casefold().split()) not in ACCEPT_OPTIONS:
        return f"{row.ref} was answered {answer!r}; only the option `accept the risk` (or `accept`) accepts a finding"
    return None


def _mitigation_problem(ctx: _Ctx, ref: str) -> str | None:
    """`mitigated <test>`: a test file the story's own commits added or changed and that is not empty
    at the tip. An epic's design review takes `open` or `accepted` only: nothing is built yet."""
    from . import paths as entries
    from .floor import is_test_file
    if ctx.subj.kind != "story":
        return "an epic's design review takes open or accepted only: nothing is built yet"
    try:
        path = entries.normalise(ref.split("::", 1)[0])
    except ValueError:
        return f"{ref} names no test file"
    if not is_test_file(path):
        return f"{ref} names no test file"
    if not ctx.git:
        held = (Path(ctx.root) / path).is_file() and (Path(ctx.root) / path).stat().st_size > 0
        return None if held else f"the test file {path} is not there, or empty"
    own = ctx.own
    if own is None or not any(path in c["paths"] for c in own["commits"].values()):
        return f"{path} is no test file the story's own commits added or changed"
    rc, size = _git(ctx.root, ctx.cache, "cat-file", "-s", f"{ctx.tip}:{path}")
    return None if rc == 0 and size.strip().isdigit() and int(size) > 0 else f"the test file {path} is empty or gone at the tip"


def _fix_problem(ctx: _Ctx, sha: str, commit: str | None, seen: tuple[str, str] | None) -> str | None:
    """Why `fixed <sha>` does not close the row, or None. `seen`: (commit, review id) of the review
    that last had the row `open`. The fix is one of the story's own commits, changes a path outside
    `release_paths`, and is a new change: its patch id is none of those the request of that review
    recorded (so a rebased or amended copy of what was reviewed is no fix). A review recorded before
    requests held patch ids falls back to ancestry: the fix is a descendant of its commit."""
    if not ctx.git or not commit or commit == NONE:
        return "no commit can be checked here"
    own = ctx.own
    if own is None:
        return "the story's own commits cannot be found (no fork point)"
    hits = [c for c in own["commits"] if c.startswith(sha)]
    if len(hits) != 1:
        return f"{sha[:7]} is not one of the story's own commits (after its fork point, on its branch)"
    full = hits[0]
    usable = _usable(ctx.root, ctx.cache)
    if not any(not release.is_release_path(p, usable) for p in own["commits"][full]["paths"]):
        return f"{sha[:7]} changes no code (empty, or documentation only)"
    if not ctx.behind(full, commit):
        return f"{sha[:7]} is not behind the review's commit {commit[:7]}"
    if seen is None:
        return None
    at, rid = seen
    failing = _all_reviews(ctx.root, ctx.cache).get(rid)
    req = ctx.requests.get(failing.fields.get("Request", "")) if failing else None
    before = req.get("patches") if req else None
    if before is None:
        if at != full and ctx.behind(at, full):
            return None
        return f"{sha[:7]} is not later than {at[:7]}, the review that had it open"
    pid = (patch_ids(ctx.root, ctx.subj, ctx.tip, ctx.cache) or {}).get(full)
    if pid is None:
        return f"{sha[:7]}: its change cannot be read (no patch id)"
    if pid in set(before.split(",")):
        return (f"{sha[:7]} is the same change as one {rid} saw (a rebase or an amend of it), not a new commit "
                "that fixes the finding")
    return None


def _still_open(ctx: _Ctx, row: Row, commit: str | None, seen: tuple[str, str] | None) -> str | None:
    """Why the row's disposition does not close it, or None."""
    if row.word == "open":
        return "open"
    if row.word == "mitigated":
        return _mitigation_problem(ctx, row.ref or "")
    if row.word == "accepted":
        return _acceptance_problem(ctx, row)
    return _fix_problem(ctx, row.ref or "", commit, seen)


def _checked_problem(ctx: _Ctx, kind: str, checked: list[str], found: set[str] | None) -> str | None:
    """A code review of a story names every path the story changed, release paths aside
    (`review_full_coverage`, default on; off: at least one): `*`, a folder or a path it did not change
    does not count."""
    if kind != "code" or not ctx.git:
        return None
    if found is None:
        # on record it named a measured path (checked by `new review`); with the branch gone after a
        # merge nothing can be measured again, and the file record still holds the text
        return None
    from . import paths as entries
    named = set()
    for e in checked:
        try:
            named.add(entries.normalise(e))
        except ValueError:
            continue
    usable = _usable(ctx.root, ctx.cache)
    pool = {p for p in found if not release.is_release_path(p, usable)} or set(found)
    if not pool:
        return "the story changed no path: there is nothing to review"
    if not named & pool:
        return ("the `Checked:` line names no measured path the story changed; name at least one of: "
                + ", ".join(sorted(pool)[:10]))
    if _cfg(ctx.root, ctx.cache).get("review_full_coverage", True) and (missed := sorted(pool - named)):
        # coverage: every path the story changed (release paths aside) is named, so a review that read
        # one file cannot pass for a change of ten
        return (f"the `Checked:` line leaves {len(missed)} changed path(s) unreviewed; name each: "
                + ", ".join(missed[:10]) + (" ..." if len(missed) > 10 else ""))
    return None


def _validity(ctx: _Ctx, r: Artifact, kind: str, used: set[str], probe: bool = False) -> list[str]:
    """Why `r` does not validate (empty: it does). Never stored."""
    out: list[str] = []
    f = r.fields
    subject = f.get("Story") or f.get("Epic")
    if f.get("Kind") != kind or subject != ctx.subj.id:
        out.append(f"it is not a {kind} review of {ctx.subj.id}")
    out += _record_problems(ctx, r, kind, used, probe)
    if f.get("Findings-SHA256") != findings_sha256(section(r.text)):
        out.append("its findings changed after it was recorded (Findings-SHA256 differs); record a new review")
    _, checked, bad = _parsed(r, kind, ctx.cache)
    out += bad
    if kind == "code" and (why := _checked_problem(ctx, kind, checked, ctx.found)):
        out.append(why)
    if kind == "code" and ctx.author_problem:
        out.append(ctx.author_problem)
    if (why := _reviewer_problem(ctx.root, f.get("Reviewer", ""), kind, ctx.by_seat, ctx.subj.id, ctx.cache)):
        out.append(why)
    commit = f.get("Commit", "")
    if ctx.git and ctx.subj.kind == "story":
        if ctx.tip is None:
            out.append("the story's tip is unknown (its branch is gone)")
        elif not re.fullmatch(r"[0-9a-f]{40,64}", commit) or not ctx.behind(commit, ctx.tip):
            out.append(f"its Commit {commit[:7] or '-'} is not behind the story's tip {ctx.tip[:7]}")
    elif not ctx.git and commit != NONE:
        out.append(f"its Commit {commit[:7]} names a commit outside a git repository")
    return out


def _record_problems(ctx: _Ctx, r: Artifact, kind: str, used: set[str], probe: bool = False) -> list[str]:
    """What makes `r` invalid as a record: no CLI request of its kind, commit and paths (or one an
    earlier review used), no file record by the CLI, or a file that differs from the record."""
    out: list[str] = []
    f = r.fields
    req = ctx.requests.get(f.get("Request", ""))
    if req is None or req["kind"] != kind or req["commit"] != f.get("Commit") or req["paths"] != f.get("Paths-SHA1"):
        out.append(f"its Request {f.get('Request', '-')!r} is no CLI request of a {kind} review on its Commit and paths")
    elif f["Request"] in used:
        out.append(f"its request {f['Request']} already has an earlier review")
    used.add(f.get("Request", ""))
    recorded = _files(ctx.root, ctx.cache).get(r.id)
    if not probe and (recorded is None or recorded["withdrawn"] or recorded["sha"] != _file_sha(r, ctx.cache)):
        out.append(_CHANGED)
    return out


def chain(root: Path, subj: Artifact, kind: str, revs: list[Artifact], cache: dict | None = None,
          probe: str | None = None) -> list[tuple[Artifact, dict]]:
    """Each stamped review of `subj` and `kind` in `revs` (id order) with its state: `problems` (why
    it does not validate), `open` (the findings still open after it, carried ones included, each at
    the higher of its old and new severity), `why_open`, `verdict` (the stricter of the stored one and
    the table's). `probe`: the id of a review not written yet (`record` asks how it will read)."""
    cache = {} if cache is None else cache
    memo = cache.setdefault("chains", {})
    key = (subj.id, kind, tuple((r.id, hash(r.text)) for r in revs), probe)
    if key in memo:
        return memo[key]
    ctx = _Ctx(root, subj, cache)
    carried: dict[str, tuple[Row, tuple[str, str] | None, str]] = {}
    used: set[str] = set()
    out = []
    for r in revs:
        if r.fields.get("Kind") != kind or (r.fields.get("Story") or r.fields.get("Epic")) != subj.id:
            continue
        record = _record_problems(ctx, r, kind, set(used), probe=r.id == probe)
        problems = _validity(ctx, r, kind, used, probe=r.id == probe)
        rows, _, _ = _parsed(r, kind, cache)
        commit = r.fields.get("Commit")
        listed = {row.key for row in rows}
        now = {k: (row, seen, "left out of this review") for k, (row, seen, _) in carried.items() if k not in listed}
        for row in rows:
            prev = carried.get(row.key)
            sev = max(row.severity, prev[0].severity, key=_RANK.get) if prev else row.severity
            eff = Row(row.finding, sev, row.word, row.ref)
            seen = prev[1] if prev else None
            why = _still_open(ctx, eff, commit, seen)
            if why:
                now[row.key] = (eff, (commit, r.id) if row.word == "open" else seen, why)
        blocking = [row for row, _, _ in now.values() if row.severity in BLOCKING[kind]]
        verdict = "fail" if blocking or r.fields.get("Verdict", "").strip().lower() != "pass" else "pass"
        out.append((r, {"problems": problems, "record": record, "verdict": verdict,
                        "open": [row for row, _, _ in now.values()],
                        "why_open": {row.finding: why for row, _, why in now.values()}}))
        carried = now
    memo[key] = out
    return out


def _subject_of(root: Path, r: Artifact) -> Artifact | None:
    return _subject_of_id(root, r.fields.get("Story") or r.fields.get("Epic") or "")


def _subject_of_id(root: Path, aid: str) -> Artifact | None:
    try:
        return find(root, aid)
    except SystemExit:
        return None


def state(root: Path, r: Artifact, cache: dict | None = None) -> dict:
    """The validation of one review, in the chain of its subject's reviews of its kind."""
    subj = _subject_of(root, r)
    kind = r.fields.get("Kind", "")
    if subj is None or kind not in KINDS:
        return {"problems": [f"{r.id}: its subject or its Kind is unknown"], "verdict": "fail", "open": [], "why_open": {}}
    revs = [x for x in load_all(root, "review") if (x.fields.get("Story") or x.fields.get("Epic")) == subj.id]
    if all(x.id != r.id for x in revs):
        revs = sorted([*revs, r], key=lambda x: x.id)
    for x, st in chain(root, subj, kind, revs, cache):
        if x.id == r.id:
            return st
    return {"problems": [f"{r.id}: not in the chain of {subj.id}"], "verdict": "fail", "open": [], "why_open": {}}


# ---------- what status and the gate ask ----------

def code_reviews(revs: list[Artifact]) -> list[Artifact]:
    """A story's code reviews in id order: stamped `Kind: code` and older ones with no Kind; a
    sign-off review is a release decision, not a review."""
    return [r for r in revs if not r.signoffs() and r.fields.get("Kind", "code") == "code"]


def latest_code(root: Path, story: Artifact, revs: list[Artifact],
                cache: dict | None = None) -> tuple[Artifact, dict] | None:
    """The latest code review with its state, or None (none, or the latest is from before stamping)."""
    cache = {} if cache is None else cache
    codes = code_reviews(_live(root, revs, cache))
    if not codes or "Kind" not in codes[-1].fields:
        return None
    return chain(root, story, "code", codes, cache)[-1]


def open_findings(root: Path, story: Artifact, revs: list[Artifact] | None = None,
                  cache: dict | None = None) -> list[Row]:
    revs = _revs(root, story.id) if revs is None else revs
    got = latest_code(root, story, revs, cache)
    return got[1]["open"] if got else []


def _revs(root: Path, aid: str) -> list[Artifact]:
    return [r for r in load_all(root, "review") if (r.fields.get("Story") or r.fields.get("Epic")) == aid]


def _security_by(story: Artifact | None) -> str:
    """Who asks for a security review: the architect while the story is planned, QA once code exists."""
    return "nu-qa-reviewer" if story is not None and story.status in ("In Progress", "Verified") else "nu-architect"


def _request_hint(sid: str, kind: str = "code", story: Artifact | None = None) -> str:
    who, by = ("nu-code-reviewer", "nu-qa-reviewer") if kind == "code" else ("nu-security-architect", _security_by(story))
    return (f"`nu-sdlc review request {sid} --kind {kind} --by {by}`, then `nu-sdlc new review \"<title>\" --kind {kind} "
            f"--story {sid} --reviewer {who} " + ("--body <findings>`" if kind == "code" else "--findings-file <path>`"))


def _live(root: Path, revs: list[Artifact], cache: dict) -> list[Artifact]:
    """The reviews that count: a review a human withdrew (its file gone) is no review at all."""
    gone = withdrawn(root, cache)
    return [r for r in revs if r.id not in gone]


def _unrecorded_after(revs: list[Artifact]) -> list[Artifact]:
    """Code reviews without the fields the CLI stamps that come after a stamped one: no CLI wrote them."""
    codes = code_reviews(revs)
    first = next((i for i, r in enumerate(codes) if "Kind" in r.fields), None)
    return [] if first is None else [r for r in codes[first:] if "Kind" not in r.fields]


def verified_problems(root: Path, story: Artifact, revs: list[Artifact], cache: dict | None = None) -> list[str]:
    """The move to Verified (and the gate on a Verified story): no recorded review file was changed
    or removed, the latest code review is a valid record (a CLI request, a file record, the file as
    recorded) and has no open finding."""
    cache = {} if cache is None else cache
    revs = _live(root, revs, cache)
    out = integrity_problems(root, story.id, cache)
    out += [f"{story.id}: {r.id} is no valid record: a review without the fields the CLI stamps came after a "
            f"recorded one - {_request_hint(story.id)}" for r in _unrecorded_after(revs)]
    got = latest_code(root, story, revs, cache)
    if got and got[1]["record"]:
        out.append(f"{story.id}: the latest code review {got[0].id} is no valid record ({'; '.join(got[1]['record'])}) "
                   f"- {_request_hint(story.id)}")
    if not got or not got[1]["open"]:
        return out
    r, st = got
    shown = "; ".join(f"{row.finding} ({st['why_open'][row.finding]})" for row in st["open"][:5])
    return out + [f"{story.id}: the latest code review {r.id} has {len(st['open'])} open finding(s): {shown} - "
                  "nu-developer fixes them and names the commit, then QA records a new review that answers each row"]


def done_problems(root: Path, story: Artifact, revs: list[Artifact], cache: dict | None = None) -> list[str]:
    """The move to Done: no recorded review file changed or removed; the latest code review is
    stamped, validates and passes."""
    cache = {} if cache is None else cache
    out = integrity_problems(root, story.id, cache)
    codes = code_reviews(_live(root, revs, cache))
    if not codes:
        return out + [f"{story.id}: no code review where Reviewer differs from Author in seat (a sign-off review "
                      f"does not count) - {_request_hint(story.id)}"]
    if "Kind" not in codes[-1].fields:
        if codes[-1].fields.get("Verdict", "").strip().lower() == "fail":
            return out + [f"{story.id}: the latest code review {codes[-1].id} has Verdict fail - after the fix: "
                          f"{_request_hint(story.id)}"]
        return out + [f"{story.id}: its latest code review {codes[-1].id} is from before reviews were stamped; a story "
                      f"that is not Done yet needs one new review: {_request_hint(story.id)}"]
    r, st = chain(root, story, "code", codes, cache)[-1]
    if st["problems"]:
        return out + [f"{story.id}: its latest code review {r.id} does not validate: {'; '.join(st['problems'])} - "
                      f"{_request_hint(story.id)}"]
    if st["verdict"] != "pass":
        return out + [f"{story.id}: the latest code review {r.id} has Verdict fail"
                      + (f" with {len(st['open'])} open finding(s)" if st["open"] else "")]
    return out


def _stale_code(root: Path, story: Artifact, revs: list[Artifact], cache: dict) -> list[str]:
    got = latest_code(root, story, revs, cache)
    if not got or got[1]["problems"] or got[1]["verdict"] != "pass":
        return []                                      # done_problems names it
    r, _ = got
    tip = subject_tip(root, story, cache)
    commit = r.fields.get("Commit", "")
    if not release.current(root, commit, tip):
        return [f"{story.id}: the code review {r.id} is stale: code changed between its commit {commit[:7]} and the "
                f"story's tip {(tip or 'none')[:7]} - request and record a new review: {_request_hint(story.id)}"]
    found = _found(root, story, cache)
    # paths that cannot be measured (its branch gone after the merge) are release.coverage_problems'
    if found is not None and paths_sha1(root, found) != r.fields.get("Paths-SHA1"):
        return [f"{story.id}: the code review {r.id} is stale: the paths the story changed are not the paths it "
                f"reviewed - request and record a new review: {_request_hint(story.id)}"]
    return []


def _security_at_done(root: Path, story: Artifact, revs: list[Artifact], cache: dict) -> list[str]:
    """With `security_review_required` and `security_review_kind: review`: a hard-gate story, or one
    whose measured paths include a sensitive path, needs a story-level security review that holds,
    whose Scope-Paths hold every sensitive measured path now, and after whose Commit no sensitive
    path (scoped or measured) changed."""
    cfg = _cfg(root, cache)
    if not cfg.get("security_review_required") or cfg.get("security_review_kind") != "review":
        return []
    found = _found(root, story, cache)
    if found is None:
        return []                                      # release.coverage_problems names it
    from .floor import matching
    sensitive = matching(sorted(found), cfg["sensitive_paths"])
    if (story.tier or cfg["tier_default"]) != "hard-gate" and not sensitive:
        return []
    why = f"it changed sensitive paths ({', '.join(sensitive)})" if sensitive else "its tier is hard-gate"
    hint = _request_hint(story.id, "security", story)
    sec = [r for r in revs if r.fields.get("Kind") == "security" and r.fields.get("Story") == story.id]
    if not sec:
        return [f"{story.id}: {why}: Done needs a story-level security review - {hint}"]
    r, st = chain(root, story, "security", sec, cache)[-1]
    if st["problems"] or st["verdict"] != "pass":
        return [f"{story.id}: {why}: its story-level security review {r.id} does not hold "
                f"({'; '.join(st['problems']) or 'Verdict fail'}) - {hint}"]
    scope = {x.strip() for x in r.fields.get("Scope-Paths", "").split(",")} - {NONE, ""}
    if (missing := [p for p in sensitive if p not in scope]):
        return [f"{story.id}: its security review {r.id} is stale: the sensitive paths {', '.join(missing)} are not in "
                f"its Scope-Paths - {hint}"]
    tip = subject_tip(root, story, cache)
    rc, diff = _git(root, cache, "diff", "-z", "--name-only", "--no-renames", r.fields.get("Commit", ""), tip or "")
    touched = sorted(p for p in diff.split("\0") if p and (p in scope or p in sensitive)) if rc == 0 else ["(unreadable)"]
    if touched:
        return [f"{story.id}: its security review {r.id} is stale: sensitive paths changed after its commit "
                f"{r.fields.get('Commit', '')[:7]}: {', '.join(touched)} - {hint}"]
    return []


def release_problems(root: Path, story: Artifact, cache: dict | None = None) -> list[str]:
    """For the move to Done and `gate --release --story` (never the plain gate): the latest passing
    code review is not stale, and a security review is on record that covers the sensitive paths."""
    cache = {} if cache is None else cache
    if not _in_git(root, cache):
        return []
    revs = _live(root, sorted((r for r in _all_reviews(root, cache).values()
                               if (r.fields.get("Story") or r.fields.get("Epic")) == story.id), key=lambda r: r.id), cache)
    return _stale_code(root, story, revs, cache) + _security_at_done(root, story, revs, cache)


SECURITY_TIERS = ("async-review", "hard-gate")


def security_problems(root: Path, story: Artifact, by_subject: dict[str, list[Artifact]], ledger: set[str],
                      settled: bool, cache: dict | None = None) -> list[str]:
    """Ready and after (AGENTS.md rule 3), only with `security_review_required`: a repository that
    switched it off is asked for nothing. The record that counts for an async-review or hard-gate
    story: a security review of the story, or of its epic's design, that validates and is not
    `fail`; the old ledger line counts too in a repository whose config has no
    `security_review_kind: "review"`, and for a story already Done (`settled`). An open critical or
    high finding in the latest story or epic security review, or a recorded security review file
    changed or gone, blocks a story that is not Done."""
    cache = {} if cache is None else cache
    cfg = _cfg(root, cache)
    if not cfg.get("security_review_required"):
        return []
    sid, epic = story.id, story.fields.get("Epic", "")
    found: list[tuple[Artifact, dict]] = []
    stored_pass = False
    out: list[str] = []
    for aid in (sid, epic):
        sec = [r for r in _live(root, by_subject.get(aid, []), cache) if r.fields.get("Kind") == "security"]
        if not settled and aid:
            out += [p for p in integrity_problems(root, aid, cache) if _is_security(root, p, cache)]
        if not sec:
            continue
        stored_pass |= sec[-1].fields.get("Verdict") == "pass"
        subj = story if aid == sid else _subject_of(root, sec[-1])
        if subj is not None and not settled:
            found.append(chain(root, subj, "security", sec, cache)[-1])
    out += [f"{sid}: the security review {r.id} has an unresolved critical or high finding: "
            + "; ".join(row.finding for row in st["open"] if row.severity in BLOCKING["security"])
            + " - fix it and record a new security review, or a human accepts it with a decision"
            for r, st in found if st["verdict"] == "fail"]
    tier = story.tier or cfg["tier_default"]
    if tier not in SECURITY_TIERS:
        return out
    by_file = cfg.get("security_review_kind") == "review"
    old_ok = bool({sid, epic} & ledger) and (settled or not by_file)
    new_ok = stored_pass if settled else any(not st["problems"] and st["verdict"] == "pass" for _, st in found)
    if not (old_ok or new_ok):
        how = (f"the security review is a review file: {_request_hint(sid, 'security', story)} (or --epic {epic} for "
               "the design at Stage 05)" if by_file else
               f"run `nu-security-architect` for the story, then `nu-sdlc log 09-planning nu-security-architect {sid} ok` "
               "(or its epic at 05-architecture, quick or hotfix)")
        out.append(f"{sid}: tier {tier} needs a security review on record before Ready (AGENTS.md rule 3) - {how}")
    return out


def _is_security(root: Path, problem: str, cache: dict) -> bool:
    """A changed or missing review file counts here when it was a security review (or is gone)."""
    m = re.search(r"RV-[0-9A-Z]{12}", problem)
    r = _all_reviews(root, cache).get(m.group(0)) if m else None
    return r is None or r.fields.get("Kind") == "security" or not r.fields.get("Kind")


# ---------- evidence for the level-5 contracts (V3, V5) ----------

REFUSED_NOTE = "review refused "                        # IG2: `record` refused a review
INDEPENDENT_NOTE = "release review independent="          # V3: `log_release_review`
BOUND_NOTE = "release review bound="                      # V5: `log_release_review`


def _word(text: str) -> str:
    """One word for a note field: a typed name can hold spaces or `=`."""
    return re.sub(r"[\s=]", "_", text or "") or "-"


def log_release_review(root: Path, story: Artifact, cache: dict | None = None) -> None:
    """Evidence at the release gate for a Done story, judged again on today's ledger (as V1 re-runs the
    checks): the latest code review it went Done on. Two events under the reserved name, stage 12-release:

    `release review independent=yes|no review=<RV-id> commit=<tip>` (V3): `no` when the reviewer's seat
    did Stage 10 work on the story, the author's seats are unknown, the reviewer is no agent of another
    seat, or the review is no valid record (no CLI request, a request an earlier review used, a file
    that is not the one recorded). `bound=yes|no|off` (V5): a run of the reviewer, recorded by the Agent
    tool hook after the review's request; `off` when config `reviewer_runs` is not set, so nothing binds
    the name. A Done story with no stamped code review (one from before reviews were stamped) is left out:
    there is no request or run to judge."""
    cache = {} if cache is None else cache
    revs = _live(root, sorted((r for r in _all_reviews(root, cache).values() if r.fields.get("Story") == story.id),
                              key=lambda r: r.id), cache)
    codes = code_reviews(revs)
    if not codes or "Kind" not in codes[-1].fields:
        return
    r, st = chain(root, story, "code", codes, cache)[-1]
    ctx = _Ctx(root, story, cache)
    reviewer = r.fields.get("Reviewer", "")
    problems = list(st["record"]) + ([ctx.author_problem] if ctx.author_problem else [])
    if (why := _reviewer_problem(root, reviewer, "code", ctx.by_seat, story.id, cache)):
        problems.append(why)
    tip = (subject_tip(root, story, cache) if ctx.git else None) or NONE
    if not _cfg(root, cache).get("reviewer_runs"):
        bound = "off"
    else:
        bound = "no" if _run_problem(root, reviewer, story, "code", r.fields.get("Request", ""), cache) else "yes"
    tail = f" review={r.id} reviewer={_word(reviewer)} commit={tip}"
    memory.log_event(root, release.STAGE, AGENT, story.id, "fail" if problems else "info",
                     note=f"{INDEPENDENT_NOTE}{'no' if problems else 'yes'}{tail}")
    memory.log_event(root, release.STAGE, AGENT, story.id, "fail" if bound == "no" else "info",
                     note=f"{BOUND_NOTE}{bound}{tail}")


# ---------- the commands ----------

def request(root: Path, aid: str, kind: str, by: str) -> dict:
    """`nu-sdlc review request`: one event under the reserved name."""
    if by == AGENT:
        raise SystemExit(f"the agent name {AGENT!r} is kept for events the CLI writes itself")
    if not _NAME.fullmatch(by or ""):
        raise SystemExit("--by names the agent that asks for the review: one word of letters, digits, `.`, `_` or `-`")
    subj = _subject(root, aid, kind)
    _refuse_dirty(root)
    cache: dict = {}
    snap = snapshot(root, subj, cache)
    rid = secrets.token_hex(8)
    stage = _request_stage(root, subj, kind)
    pids = (patch_ids(root, subj, snap["commit"], cache) if subj.kind == "story" and snap["commit"] != NONE else None) or {}
    patches = ",".join(sorted(set(pids.values()))) or NONE
    memory.log_event(root, stage, AGENT, aid, "info",
                     note=f"review requested kind={kind} id={rid} by={by} commit={snap['commit']} paths={snap['sha1']} "
                          f"patches={patches}")
    return {"request": rid, "kind": kind, "subject": aid, "commit": snap["commit"], "paths": snap["sha1"]}


def _request_stage(root: Path, subj: Artifact, kind: str) -> str:
    """Where the ledger shows the request: Stage 11 for a code review; for a security review the
    stage that asks for it, the lane's own key for a quick or hotfix epic (they skip 05 and 09)."""
    if kind == "code":
        return _STAGE["code"]
    epic = subj if subj.kind == "epic" else _subject_of_id(root, subj.fields.get("Epic", ""))
    origin = epic.fields.get("Origin") if epic is not None else None
    if origin in ("quick", "hotfix"):
        return origin
    return "05-architecture" if subj.kind == "epic" else _STAGE["security"]


def _open_request(root: Path, subj: Artifact, kind: str, snap: dict) -> str:
    used = {r.fields.get("Request") for r in _revs(root, subj.id)}
    mine = [(rid, q) for rid, q in requests(root, subj.id).items() if q["kind"] == kind]
    if not mine or mine[-1][0] in used:
        raise SystemExit(f"no open {kind} review request for {subj.id}: {_request_hint(subj.id, kind, subj)}"
                         if subj.kind == "story" else
                         f"no open {kind} review request for {subj.id}: `nu-sdlc review request {subj.id} --kind {kind} --by <agent>` first")
    rid, q = mine[-1]
    if (q["commit"], q["paths"]) != (snap["commit"], snap["sha1"]):
        raise SystemExit(f"{subj.id} moved after the review request {rid} (its commit or its paths changed): request "
                         "again and review what is there now")
    return rid


def _scope(root: Path, subj: Artifact, snap: dict) -> str:
    if subj.kind == "epic":
        return DESIGN
    from .floor import matching
    found = sorted(snap["paths"] or [])
    return ", ".join(matching(found, load_config(root)["sensitive_paths"])) or NONE


def _lowered(root: Path, subj: Artifact, kind: str, rows: list[Row], cache: dict) -> list[str]:
    """Rows that carry an open finding of the latest review at a lower severity."""
    prior = chain(root, subj, kind, _revs(root, subj.id), cache)
    carried = {row.key: row for row in prior[-1][1]["open"]} if prior else {}
    return [f"{row.finding!r} was {carried[row.key].severity}" for row in rows
            if row.key in carried and _RANK[row.severity] < _RANK[carried[row.key].severity]]


def record(root: Path, title: str, *, kind: str = "code", story: str | None = None, epic: str | None = None,
           reviewer: str = "", author: str | None = None, verdict: str | None = None, body: str = "",
           findings_file: str | None = None) -> Artifact:
    """`nu-sdlc new review`: the review of an open request, stamped by the CLI, with the verdict the
    findings set, and the file's hash on record. Refused with a reason when anything does not hold;
    nothing is written then."""
    for what in (title, reviewer, author or "", verdict or "", story or "", epic or ""):
        if "".join(what.splitlines()) != what:   # a line break would start a header or sign-off line of its own
            raise SystemExit(f"a newline is not allowed in a title, a field, a criterion or a Verify line: {what!r}")
    if bool(story) == bool(epic):
        raise SystemExit("a review names its subject: --story <US-id>, or --epic <EP-id> for a security review of the design")
    if epic and kind != "security":
        raise SystemExit("an epic has a security review of its design only: --kind security")
    if verdict not in (None, "pass", "fail"):
        raise SystemExit("--verdict is pass or fail; the CLI sets fail itself when a finding is open")
    if kind == "security" and not findings_file:
        raise SystemExit("a security review is recorded from the findings file nu-security-architect wrote: "
                         "--findings-file <path>")
    if findings_file and body:
        raise SystemExit("--body or --findings-file, not both")
    subj = _subject(root, story or epic or "", kind)
    if subj.kind != ("story" if story else "epic"):
        raise SystemExit(f"{subj.id} is an {subj.kind}; --story names a story and --epic an epic")
    text = (read_findings_file(root, findings_file) if findings_file else body or "").strip()
    if _SIGNOFF.search(text):                # the refusal that matters most comes first
        raise SystemExit("a sign-off line is human-only: `nu-sdlc signoff` writes it after the human typed the "
                         "passphrase at a terminal; `nu-sdlc new` never does")
    rows, checked, bad = parse(text, kind)
    if subj.kind == "epic" and any(row.word in ("fixed", "mitigated") for row in rows):
        bad.append("an epic's design review takes open or accepted only: nothing is built yet")
    if bad:
        raise SystemExit("refused: " + "; ".join(bad))
    _refuse_dirty(root)
    cache: dict = {}
    snap = snapshot(root, subj, cache)
    rid = _open_request(root, subj, kind, snap)
    ctx = _Ctx(root, subj, cache)
    problems = [ctx.author_problem] if kind == "code" and ctx.author_problem else []
    run_state = "unchecked"                  # not asked when the seat check already refused
    if (why := _reviewer_problem(root, reviewer, kind, ctx.by_seat, subj.id, cache)):
        problems.append(why)
    elif (why := _run_problem(root, reviewer, subj, kind, rid, cache)):
        problems.append(why)
        run_state = "refused"
    else:
        run_state = "ok" if _cfg(root, cache).get("reviewer_runs") else "off"
    seat_refused = len(problems) - (run_state == "refused")       # the author's seats unknown, or the reviewer's
    if author is not None:
        seat_key = _seats()[1]
        if seat_key(_seat_table(root, cache), author)[len("seat:"):] not in ctx.by_seat:
            problems.append(f"--author {author} is not a seat the ledger shows did the Stage 10 work "
                            f"({', '.join(sorted(ctx.by_seat)) or 'none'}): the author's seat comes from the ledger; "
                            "leave --author out")
    if (why := _checked_problem(ctx, kind, checked, snap["paths"])):
        problems.append(why)
    if (lower := _lowered(root, subj, kind, rows, cache)):
        problems.append("a carried finding keeps its severity (write it at that severity or higher): " + "; ".join(lower))
    if problems:
        # IG2 (V3, V5): the refusal goes on record before the exit, as `review refused ...`
        memory.refuse(root, _request_stage(root, subj, kind), subj.id,
                      f"{REFUSED_NOTE}kind={kind} reviewer={_word(reviewer)} independence={'refused' if seat_refused else 'ok'} "
                      f"run={run_state} other={len(problems) - seat_refused - (run_state == 'refused')}",
                      "refused: " + "; ".join(problems))
    seats = ", ".join(sorted(ctx.by_seat)) or NONE
    fields = {"Author": seats, "Reviewer": reviewer, "Verdict": "fail" if verdict == "fail" else "pass"}
    if story:
        fields = {"Story": story, **fields}
    owned = {**({"Epic": epic} if epic else {}), "Kind": kind, "Commit": snap["commit"], "Paths-SHA1": snap["sha1"],
             "Request": rid, "Findings-SHA256": findings_sha256(text)}
    if kind == "security":
        owned["Scope-Paths"] = _scope(root, subj, snap)
    # the verdict as the chain will read it, this review last; the stored one is never laxer
    probe = Artifact("review", "RV-ZZZZZZZZZZZZ", title, Path(""), {**fields, **owned}, f"# x\n\n## Findings\n\n{text}\n")
    _, st = chain(root, subj, kind, [*_revs(root, subj.id), probe], cache, probe=probe.id)[-1]
    fields["Verdict"] = st["verdict"]
    r = new_artifact(root, "review", title, fields=fields, body=text, owned=owned)
    log_file(root, r, _request_stage(root, subj, kind))
    return r
