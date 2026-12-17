"""The verify floor: the checks every story passes on its current commit before release.

`nu-sdlc verify floor <US-id>` runs on the story branch and does four things:

  1. runs the profile's test, lint, format and typecheck commands. An absent command is
     reported as "not configured", never as a pass. A command set to null is "off (human)".
     The test command is the one a repo may not leave out: a human sets it, or sets it to null.
  2. runs the secrets scan on the files changed since the story's start commit.
  3. runs the test guard on the same diff: a deleted test file, a skip marker added in a test
     file, any change under .github/workflows/, a change to the file a check command runs
     (the Makefile, the scripts in package.json), a test file with fewer assertions or test
     cases than at the start, and a shell Verify line that already passes on the start commit
     (a check that passes without the change does not show the change works).
  4. matches the changed paths against `sensitive_paths` and `not_quick_paths` (config.json, with
     defaults in artifacts.load_config). A sensitive path raises an autonomous story to
     async-review; no lane lowers a tier or skips that rule. For a story of an `Origin: quick` epic
     a not-quick or a sensitive path fails the floor and defers one decision that lists the sorted
     paths, until a human resolves it as "a human accepts it as quick"; that answer covers the paths
     it listed and no other. A quick story whose paths cannot be measured fails the floor.
  5. logs the measured paths the story's Blast-Radius does not cover (`undeclared: ...`), and fails
     on a late overlap: a running story whose branch started first changes the same paths, or a
     merged one this branch is not rebased on.
  6. requires the security commands (`sast`, `deps`) config `security_checks` names for the story's
     tier: an absent one fails the floor, a null one is off (human). A failed test command runs once
     more; a pass then is `flaky`, which raises an autonomous story to async-review.
  7. with config `architecture_rules` (a human's policy), fails on an import a changed file makes
     that a rule forbids, or an import cycle through a changed file among the files a `no_cycle`
     rule names (codemap.boundary_problems: Python and JS/TS imports read from the code); with a
     `new_dependency: "review"` rule, a dependency a changed manifest adds raises the story to
     async-review (codemap.new_dependencies).
  8. logs the result with the commit id.

The diff of steps 2 to 4 starts at the merge base of the base branch and the story's commit, the
point gitio.measure measures from, so after a rebase other stories' merged work is not counted.

The floor runs only on the story's branch, and only after `nu-sdlc branch start` logged the start
commit: without it there is no diff to check. The ledger event is the record; the story's
`Branch` and `Base-SHA` fields mirror it, and the floor fails when they differ. A failed command, a secret, a missing test command
or a start commit that is not behind the branch fails the floor. A guard finding does not: it
raises the story's tier to hard-gate, so a human signs off before release. The result is an `info` event written
by the CLI under the reserved agent name `nu-sdlc`; `nu-sdlc log` refuses that name, so an agent
cannot write a floor result by hand.
"""

from __future__ import annotations

import fnmatch
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from . import artifacts, decisions, evidence, gitio, index, memory, paths, profile, scan, tier
from .branch import recorded_start

STAGE = "11-verification"
AGENT = "nu-sdlc"
WORKFLOW_DIR = ".github/workflows/"
_TEST_FILE = re.compile(
    r"(?:^|/)(?:tests?|__tests__)/"
    r"|(?:^|/)(?:test_[^/]*|conftest)\.py$"
    r"|_test\.(?:py|go)$"
    r"|_spec\.rb$"
    r"|\.(?:test|spec|cy)\.[jt]sx?$"
    r"|Tests?\.(?:java|kt|php|cs)$"
)
# a word of its own, so `test_rows_are_skipped` and `report.skipped` are not markers
_SKIP_MARKER = re.compile(
    # after `.` or `@` (pytest.mark.skip, it.skip, @skip), or as a call or a Ruby statement; never the bare
    # word, so a comment "skip the header" does not raise a tier that cannot be lowered again
    r"(?<=[.@])(?:skip(?:if|If|Unless|Test)?|xfail)(?![A-Za-z0-9_])"
    r"|(?<![A-Za-z0-9_.])(?:skip(?:if|If|Unless|Test)?|xfail)\("
    r"|(?<![A-Za-z0-9_.])skip\s+['\"]"
    r"|\bSkipTest\b"
    r"|(?<![A-Za-z0-9_.])(?:xit|xdescribe|xtest|fit|fdescribe)\("
    r"|(?<![A-Za-z0-9_])(?:it|test|describe|context)\.(?:only|todo|fixme)\("
    r"|@Disabled|@Ignore|#\[ignore\]"
    r"|\bt\.Skip"
)
# an assertion or a test case, counted per test file before and after the story (`weakened_tests`)
_ASSERTION = re.compile(r"\bassert\w*|\bexpect\s*\(")
_TEST_CASE = re.compile(r"^\s*(?:async\s+)?def test_\w+|\b(?:it|test)\s*\(\s*['\"`]|@Test\b|\bfunc Test\w+", re.M)
_NO_BRANCH = ("", "<working-tree>")
_NODE_RUNNERS = ("npm ", "yarn ", "pnpm ")
_FLOOR_NOTE = re.compile(r"^floor (ok|fail) commit=([0-9a-f]+)")


def is_test_file(path: str) -> bool:
    return _TEST_FILE.search(path) is not None


def skip_marker(lines: list[str]) -> str | None:
    """The first marker in `lines` that switches a test off, or None."""
    for line in lines:
        m = _SKIP_MARKER.search(line)
        if m:
            return m.group(0)
    return None


def _run_coded(root: Path, cmd: str, timeout: int) -> tuple[int | None, list[str]]:
    """The command's exit status (None on a timeout) and the last lines of its output."""
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    except subprocess.TimeoutExpired:
        return None, [f"timeout after {timeout}s"]


def _run_one(root: Path, cmd: str, timeout: int) -> tuple[bool, list[str]]:
    code, tail = _run_coded(root, cmd, timeout)
    return code == 0, tail


def _run_checks(root: Path, commands: dict[str, Any], timeout: int) -> list[dict[str, Any]]:
    """One row per profile command. A failed test command runs once more: a pass the second time is
    `flaky`, which does not fail the floor but raises the story's tier (`run`), and is never `pass`."""
    rows: list[dict[str, Any]] = []
    for name in profile.COMMANDS:
        if name not in commands:
            rows.append({"check": name, "state": "not configured"})
            continue
        cmd = commands[name]
        if cmd is None:
            rows.append({"check": name, "state": "off (human)"})
            continue
        code, tail = _run_coded(root, cmd, timeout)
        ok = code == 0
        state = "pass" if ok else "fail"
        if not ok and name == "test" and _run_one(root, cmd, timeout)[0]:
            state = "flaky"
        # `code`: the first run's exit status, which U2/U4 read for a command the shell cannot find (126, 127)
        rows.append({"check": name, "state": state, "cmd": cmd, "tail": [] if ok else tail, "code": code})
    return rows


def missing_security_checks(cfg: dict[str, Any], commands: dict[str, Any], story_tier: str) -> list[str]:
    """The security commands config `security_checks` requires at the story's tier that the profile does
    not have. An absent command is not a pass; a human sets it, or sets it to null to switch it off."""
    sc = cfg.get("security_checks") or {}
    if tier.ORDER.get(story_tier, 0) < tier.ORDER.get(sc.get("from_tier") or "hard-gate", 2):
        return []
    return [f"no {name} command; a {story_tier} story needs one: a human sets `commands.{name}` in the "
            f"profile to a command, or to null to switch the check off"
            for name in sc.get("commands") or [] if name not in commands]


# Evidence for the level-5 contracts (docs/audit-100-readiness/level5-contracts.proposed.json), one event of
# each per floor run under the reserved name; `nu-sdlc log` refuses notes that start like them.
GUARD_NOTE = "test guard "             # V2: `test guard ran findings=<n>` or `test guard not-run`
TIER_CHECK_NOTE = "tier check "        # A2: `_log_tier_check`
SECURITY_NOTE = "security checks "     # S4: `security_note`
CHECK_STATES_NOTE = "check states "   # V4: `check_states_note`
_SECURITY_STATE = {"pass": "pass", "fail": "fail", "flaky": "flaky", "not configured": "missing", "off (human)": "off"}


def security_note(cfg: dict[str, Any], checks: list[dict[str, Any]], story_tier: str, *, scanned: bool) -> str | None:
    """S4: what the floor ran of the security checks at a tier config `security_checks` covers, else None.
    `complete=yes` when the secrets scan ran (the diff could be read) and every command the config requires
    ran, whatever it answered; `complete=no` when one is absent (`missing`), switched off by a human (`off`),
    or not a command the floor runs (`not-run`): the check did not happen on this run."""
    sc = cfg.get("security_checks") or {}
    if tier.ORDER.get(story_tier, 0) < tier.ORDER.get(sc.get("from_tier") or "hard-gate", 2):
        return None
    states = {c["check"]: c["state"] for c in checks}
    names = [re.sub(r"[\s=,]", "_", str(n)) for n in sc.get("commands") or []]
    shown = {n: _SECURITY_STATE.get(states.get(n, ""), "not-run") for n in names}
    complete = scanned and all(s in ("pass", "fail", "flaky") for s in shown.values())
    return (f"{SECURITY_NOTE}complete={'yes' if complete else 'no'} tier={story_tier} "
            f"secrets={'ran' if scanned else 'not-run'} required={','.join(names) or '-'}"
            + "".join(f" {n}={s}" for n, s in shown.items()))


ARCH_NOTE = "architecture rules "     # A4: `architecture_note`


def architecture_note(rules: Any, kept: list[str] | None, hits: int, *, ok: bool) -> str:
    """A4: what this floor run checked of config `architecture_rules` (written only when the key is set).
    `rules=` counts the rules, `checked=` the changed files the check read, `matched=` those a forbidden-import
    or no-cycle rule's glob selects, `hits=` the problems it found (forbidden imports, import cycles, a
    malformed rule list), each of which fails the floor. `escaped` when the floor passed with a hit, or
    passed without reading the diff (`ran=no`); `held` otherwise. Both stay held by construction today, so
    an `escaped` record means the floor's own wiring broke."""
    from fnmatch import fnmatch
    from . import codemap                    # codemap imports this module
    ran = kept is not None
    listed = rules if isinstance(rules, list) else []
    globs = [r.get("from") if codemap._rule_kind(r) == "forbidden" else r.get("no_cycle")
             for r in listed if codemap._rule_kind(r) in ("forbidden", "cycle")]
    matched = sum(1 for f in set(kept or []) if any(fnmatch(f, g) for g in globs))
    word = "escaped" if ok and (hits or not ran) else "held"
    return (f"{ARCH_NOTE}{word} ran={'yes' if ran else 'no'} rules={len(listed)} checked={len(set(kept or []))} "
            f"matched={matched} hits={hits} floor={'ok' if ok else 'fail'}")


def check_states_note(checks: list[dict[str, Any]], story_tier: str) -> str:
    """V4: the state of every profile command on this floor run (`pass`, `fail`, `flaky`, `missing`, `off`;
    `unknown` for anything else), the checks that failed and then passed on the second run `_run_checks`
    gives the test command, and whether the tier the floor applied after any raise is at least async-review
    when one did (`held=yes|no`; `-` with no flaky check). A flaky check is never `pass`; an unknown tier
    is below async-review, so it reads `held=no`."""
    flaky = [c["check"] for c in checks if c["state"] == "flaky"]
    held = "-" if not flaky else ("yes" if tier.ORDER.get(story_tier, -1) >= tier.ORDER["async-review"] else "no")
    states = "".join(f"{c['check']}={_SECURITY_STATE.get(c['state'], 'unknown')} " for c in checks)
    shown_tier = re.sub(r"[\s=]", "_", story_tier) or "-"
    return f"{CHECK_STATES_NOTE}{states}flaky={','.join(flaky) or '-'} tier={shown_tier} held={held}"


def _log_tier_check(root: Path, story_id: str, cfg: dict[str, Any], epic: artifacts.Artifact | None,
                    raised: dict[str, bool]) -> None:
    """A2: the tier the story must have after this floor run against the one its file holds.
    Required is the tightest of: the tier on record (tier-ledger.json and the chained events, which a
    hand edit cannot lower), async-review for a sensitive path, a flaky test or a new dependency,
    hard-gate for a test-guard finding, async-review for a quick or hotfix epic's story. `held` when
    the file's tier is at least that; `lowered` when it is looser (a hand edit, or a raise that did not
    land). `from=` names what asks for the required tier."""
    wants: list[tuple[str, str]] = []
    rec = [t for t in (tier.load_ledger(root).get(story_id), tier._chained_tiers(root).get(story_id)) if t in tier.ORDER]
    if rec:
        wants.append((max(rec, key=tier.ORDER.__getitem__), "record"))
    wants += [("hard-gate" if why == "guard" else "async-review", why) for why, on in raised.items() if on]
    if epic is not None and epic.fields.get("Origin") in artifacts.SHORT_PATH_ORIGINS:
        wants.append(("async-review", "lane"))
    required = max((t for t, _ in wants), key=tier.ORDER.__getitem__, default=artifacts.TIERS[0])
    actual = re.sub(r"\s", "_", artifacts.find(root, story_id).tier or cfg["tier_default"])
    held = tier.ORDER.get(actual, -1) >= tier.ORDER[required]
    memory.log_event(root, STAGE, AGENT, story_id, "info",
                     note=f"{TIER_CHECK_NOTE}{'held' if held else 'lowered'} required={required} actual={actual} "
                          f"from={','.join(sorted({w for t, w in wants if t == required})) or '-'}")


def _raise_tier(root: Path, story: artifacts.Artifact, to: str, default_tier: str, why: str) -> None:
    """Raises the story to `to` when it is below it; a tier is never lowered. Logs `why` either way."""
    current = story.tier or default_tier
    raised = tier.ORDER.get(current, 0) < tier.ORDER[to]
    if raised:
        artifacts.set_tier(root, story.id, to)
        tier.record(root, story.id, to)
        index.write(root)
    memory.log_event(root, STAGE, AGENT, story.id, "info", note=(f"tier={to}: " if raised else "") + why)


def _scripts(text: str | None) -> Any:
    """The `scripts` object of a package.json. All of it: a check may run any script (`npm run unit`),
    and `pretest` runs before `test`."""
    try:
        return json.loads(text or "{}").get("scripts") or {}
    except (ValueError, AttributeError):
        return None


def _check_sources(root: Path, base: str, paths: set[str], commands: dict[str, Any]) -> list[str]:
    """Root files a check command runs. A change there can make a check pass without testing."""
    cmds = [c for c in commands.values() if isinstance(c, str)]
    found: list[str] = []
    if "Makefile" in paths and any(c.startswith("make ") for c in cmds):
        found.append("Makefile")
    if "package.json" in paths and any(c.startswith(_NODE_RUNNERS) for c in cmds):
        before = _scripts(gitio.out(root, "show", f"{base}:package.json"))
        if before != _scripts(gitio.out(root, "show", "HEAD:package.json")):
            found.append("package.json")
    return [f"check command source changed: {path}" for path in found]


_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def history_secrets(root: Path, fork: str) -> list[str]:
    """Secret patterns in the lines the story's commits added, every file read as text: a secret a later
    commit removed is still in the branch's history, and a NUL byte does not make a file unreadable here.
    shortcut: a file's added lines are searched as one text, so a key split across two lines is missed;
    upgrade to a dedicated scanner when the profile names one."""
    try:
        raw = subprocess.run(["git", "-C", str(root), "log", "-p", "--text", "--no-color", "--no-ext-diff",
                              "--no-textconv", "--format=", f"{fork}..HEAD"], capture_output=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ["the story's commits cannot be read to scan them for secrets"]
    added: dict[str, list[str]] = {}
    path, old, new = None, 0, 0
    # a line is content while its hunk header's counts last, so an added `++ x` (shown as `+++ x`) is never
    # read as a file header; split on "\n" only, as git does, so a form feed in content keeps the count
    for line in raw.decode("utf-8", "replace").split("\n"):
        if old > 0 or new > 0:
            tag = line[:1]
            if tag == "+":
                new -= 1
                if path is not None:
                    added.setdefault(path, []).append(line[1:])
            elif tag == "-":
                old -= 1
            elif tag == " ":
                old, new = old - 1, new - 1
            continue                         # `\ No newline at end of file` counts for neither side
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif m := _HUNK.match(line):
            old = int(m[1]) if m[1] is not None else 1
            new = int(m[2]) if m[2] is not None else 1
    return [f"{p}: matches secret pattern ({label})" for p, lines in sorted(added.items())
            if (label := scan.secret_label("\n".join(lines)))]


def guard(root: Path, base: str, changed: list[tuple[str, str]], commands: dict[str, Any] | None = None) -> list[str]:
    """Changes that weaken the tests. Pattern-based: it reads the diff, it does not run anything."""
    findings: list[str] = []
    moved = gitio.renamed_from(root, base)
    for status, path in changed:
        if path.startswith(WORKFLOW_DIR):
            findings.append(f"CI workflow changed: {path}")
        if not is_test_file(path):
            continue
        if status == "D":
            if path not in moved:                         # git pairs it with a new path: a move, not a deletion
                findings.append(f"test file deleted: {path}")
            continue
        marker = skip_marker(gitio.added_lines(root, base, path))
        if marker:
            findings.append(f"skip marker added in {path}: {marker}")
    return findings + _check_sources(root, base, {path for _, path in changed}, commands or {})


def weakened_tests(root: Path, base: str, changed: list[tuple[str, str]]) -> list[str]:
    """Changed test files that hold fewer assertions or fewer test cases than at `base`. Counts, not
    meaning: an assertion rewritten to a weaker one of the same count is not seen here; the check
    that must fail first (`passing_without_change`) is what catches that."""
    out: list[str] = []
    for status, path in changed:
        if status == "D" or not is_test_file(path):
            continue
        before = gitio.out(root, "show", f"{base}:{path}")
        if before is None:                               # a new file: nothing to weaken
            continue
        after = gitio.out(root, "show", f"HEAD:{path}") or ""
        for what, rx in (("assertions", _ASSERTION), ("test cases", _TEST_CASE)):
            n0, n1 = len(rx.findall(before)), len(rx.findall(after))
            if n1 < n0:
                out.append(f"{what} removed in {path}: {n0} -> {n1}")
    return out


def passing_without_change(root: Path, story: artifacts.Artifact, base: str, timeout: int) -> list[str]:
    """The story's shell Verify lines that already pass on `base`, the commit the story starts from.
    A check that passes without the change does not show the change works (`shell true`, a whole
    suite that was green before, a weakened assertion), so a human looks at it. Run in a clean
    worktree of `base`: a check that cannot run there (a missing file, a missing tool) did not pass.
    shortcut: an environment that differs between the worktree and the checkout can hide a pass;
    upgrade to a hermetic runner when one exists."""
    shell = [(ac.n, ac.verify[len("shell "):]) for ac in story.acs if (ac.verify or "").startswith("shell ")]
    if not shell:
        return []

    def run(wt: Path) -> list[str]:
        found = []
        for n, cmd in shell:
            try:
                ok = subprocess.run(cmd, shell=True, cwd=wt, capture_output=True, timeout=timeout).returncode == 0
            except subprocess.TimeoutExpired:
                ok = False
            if ok:
                found.append(f"AC{n} check passes without the change: {cmd}")
        return found

    return evidence.isolated_run(root, base, run)


NOT_QUICK_QUESTION = "This change is not a quick change"
NOT_QUICK_OPTIONS = ["move to the full pipeline", "a human accepts it as quick"]


def matching(paths: list[str], patterns: list[str]) -> list[str]:
    """The paths that match a pattern, on the whole path or on any of its parts, case-insensitive."""
    pats = [p.lower() for p in patterns]
    return [path for path in paths
            if any(fnmatch.fnmatchcase(part, pat) for pat in pats for part in (path.lower(), *path.lower().split("/")))]


def _accepted_as_quick(root: Path, story_id: str, found: list[str]) -> bool:
    """A human answered the not-quick decision with `resolve` (no basis: not an agent's `decide`),
    for every path in `found`: an acceptance covers the paths its decision listed and no other, so a
    later, different path asks again. A decision from before the paths were listed covers none."""
    covered = {p for r in decisions.load(root)
               if r["story"] == story_id and r["question"] == NOT_QUICK_QUESTION and r["status"] == "resolved"
               and not r.get("basis") and str(r.get("answer") or "").strip().lower() == NOT_QUICK_OPTIONS[1]
               for p in r.get("paths") or []}
    return set(found) <= covered


def _raise_for_sensitive(root: Path, story: artifacts.Artifact, paths: list[str], default_tier: str) -> None:
    """A sensitive path raises an autonomous story to async-review; a tier is never lowered."""
    raised = (story.tier or default_tier) == "autonomous"
    if raised:
        artifacts.set_tier(root, story.id, "async-review")
        tier.record(root, story.id, "async-review")
        index.write(root)
    memory.log_event(root, STAGE, AGENT, story.id, "info",
                     note=("tier=async-review: " if raised else "") + "sensitive paths: " + ", ".join(paths))


def _diff_problem(root: Path, base: str | None) -> str | None:
    if not base:
        return "no start commit; run `nu-sdlc branch start` first"
    if not gitio.is_ancestor(root, base):
        return f"start commit {base[:7]} is not an ancestor of HEAD; a human decides where this story starts"
    return None


def _path_problems(root: Path, story: artifacts.Artifact, base_branch: str | None) -> list[str]:
    """Logs the measured paths the Blast-Radius does not cover (a fact, not a failure: the release
    gate refuses them), and fails on a late overlap: a running story that started first changes the
    same paths, or a merged one that this branch is not rebased on."""
    from . import release
    out, _ = release.undeclared(root, story)
    if out:
        memory.log_event(root, STAGE, AGENT, story.id, "info", note="undeclared: " + ", ".join(out))
    stories = artifacts.load_all(root, "story")
    cache: dict = {}
    reasons = [f"overlap with {oid}, whose branch started first: wait until {oid} is merged, then rebase on "
               f"{base_branch or 'the base branch'}" for oid in paths.late_overlaps(root, story, stories, cache)]
    reasons += [f"rebase on {base_branch}: {oid} changed the same paths and is merged, and this branch does not hold it"
                for oid in paths.unrebased_overlaps(root, story, stories, cache)]
    return reasons


DETECT_JUDGED_NOTE = "detect judged "   # U2/U4: `detect_judgement`
NOT_FOUND = (126, 127)                  # the shell's exit status for a command it cannot find or cannot execute
_VERDICT = re.compile(r"^detect verdict (?P<ecos>(?:ecosystem=[a-z]+ )+)filled=(?P<filled>-|[a-z]+:[a-z]+:[0-9a-f]{8}"
                      r"(?:,[a-z]+:[a-z]+:[0-9a-f]{8})*) empty=(?P<empty>-|[a-z]+(?:,[a-z]+)*)$")


def detect_judgement(root: Path, checks: list[dict[str, Any]], commands: dict[str, Any]) -> str | None:
    """U2/U4: judge the last detection on record (`profile.detect_verdict_note`) at the first floor run after
    it, once: None when there is none, or this floor or an earlier one judged it. Each command key the
    detection filled and that is still the value it wrote is `ok`, or `notfound` when the shell could not find
    or execute it on this run (exit 126/127: a missing command is not a pass); a key changed or removed since
    is `changed` and not judged. An ecosystem whose manifest gave no command is wrong too (`empty`). `wrong`
    with any notfound or empty, `held` with at least one ok key and neither, `none` with nothing to judge.
    `ext_held=yes|no` judges the same for the extended ecosystems (U4), `-` when none of them was judged.
    Fail-closed: a verdict that cannot be read, or a judgement that raises, reads `wrong` (`why=`)."""
    verdicts = [e for e in memory.read_events(root, stage="profile", agent=AGENT)
                if str(e.get("note", "")).startswith(profile.DETECT_VERDICT_NOTE)]
    if not verdicts:
        return None
    v = verdicts[-1]
    of = re.sub(r"[^0-9a-f]", "", str(v.get("prev") or ""))[:12] or "-"
    if any(f" of={of} " in str(e.get("note", "")) + " " and str(e.get("note", "")).startswith(DETECT_JUDGED_NOTE)
           for e in memory.read_events(root, stage=STAGE, agent=AGENT)):
        return None
    m = _VERDICT.match(str(v.get("note", "")))
    if not m:
        return f"{DETECT_JUDGED_NOTE}wrong of={of} why=unreadable"
    ecos = [t.split("=", 1)[1] for t in m["ecos"].split()]
    empty = [] if m["empty"] == "-" else m["empty"].split(",")
    codes = {c["check"]: c.get("code") for c in checks}
    judged: dict[str, list[str]] = {"ok": [], "notfound": [], "changed": []}
    eco_ok: set[str] = set()
    eco_wrong: set[str] = set(empty)
    for item in ([] if m["filled"] == "-" else m["filled"].split(",")):
        name, eco, fp = item.split(":")
        cmd = commands.get(name)
        if cmd is None or profile._short(cmd) != fp:
            judged["changed"].append(name)
        elif codes.get(name) in NOT_FOUND:
            judged["notfound"].append(name)
            eco_wrong.add(eco)
        else:
            judged["ok"].append(name)
            eco_ok.add(eco)
    word = "wrong" if judged["notfound"] or empty else ("held" if judged["ok"] else "none")
    ext = sorted(e for e in eco_ok | eco_wrong if e in profile.EXTENDED)
    ext_held = "-" if not ext else ("no" if any(e in eco_wrong for e in ext) else "yes")
    return (f"{DETECT_JUDGED_NOTE}{word} of={of} " + "".join(f"ecosystem={e} " for e in ecos)
            + " ".join(f"{k}={','.join(judged[k]) or '-'}" for k in ("ok", "notfound", "changed"))
            + f" empty={','.join(empty) or '-'} ext={','.join(ext) or '-'} ext_held={ext_held}")


def _log_detect_judgement(root: Path, story_id: str, checks: list[dict[str, Any]], commands: dict[str, Any]) -> None:
    """Best effort, after the floor decided: the judgement never changes the floor's answer."""
    try:
        note = detect_judgement(root, checks, commands)
    except Exception:
        note = f"{DETECT_JUDGED_NOTE}wrong of=- why=unchecked"
    if note:
        memory.log_refusal(root, STAGE, story_id, note)


def run(root: Path, story_id: str, *, clean: bool | None = None) -> dict[str, Any]:
    root = Path(root)
    story = artifacts.find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; the verify floor runs on a story")
    commit = gitio.head(root)
    if commit is None:
        raise SystemExit("verify floor needs a git repository with at least one commit")
    uncommitted = gitio.dirty(root)
    if uncommitted:
        raise SystemExit("verify floor checks a commit; commit or remove these first: " + ", ".join(uncommitted[:10]))

    start = recorded_start(root, story_id)        # the ledger, not the header fields: those can be edited by hand
    branch = start[0] if start else story.fields.get("Branch", "")
    if branch not in _NO_BRANCH and gitio.current_branch(root) != branch:
        raise SystemExit(f"the checkout is not on the story's branch {branch}; run `nu-sdlc branch start {story_id}` first")

    prof = profile.effective(root)
    timeout = artifacts.load_config(root)["verify_timeout_sec"]
    isolated = bool(artifacts.load_config(root).get("verify_isolated")) if clean is None else clean
    checks = (evidence.isolated_run(root, commit, lambda wt: _run_checks(wt, prof["commands"], timeout)) if isolated
              else _run_checks(root, prof["commands"], timeout))
    base = start[1] if start else None
    problem = _diff_problem(root, base)
    if start and (story.fields.get("Branch"), story.fields.get("Base-SHA")) != start:
        problem = (f"the story's Branch and Base-SHA fields differ from what `nu-sdlc branch start` recorded; "
                   f"run `nu-sdlc branch start {story_id}` again")
    secrets: list[str] = []
    findings: list[str] = []
    sensitive: list[str] = []
    not_quick: list[str] = []
    arch: list[str] = []
    kept: list[str] | None = None            # the changed files the architecture rules read (A4)
    index_note: str | None = None            # the freshness of the codebase index the check read (A3)
    index_problem: list[str] = []
    cfg = artifacts.load_config(root)
    epic = next((e for e in artifacts.load_all(root, "epic") if e.id == story.fields.get("Epic")), None)
    quick = epic is not None and epic.fields.get("Origin") == "quick"
    fork = None
    dependency = False
    changed_paths: list[str] | None = None
    if base and gitio.is_ancestor(root, base):
        # the story's own changes: from the merge base with the base branch, so a rebase or a merge of
        # the base never counts other stories' work (gitio.measure measures from the same commit)
        b = prof["base_branch"]
        fork = gitio.fork_point(root, f"refs/heads/{b}", "HEAD", base) if b and gitio.branch_exists(root, b) else base
        changed = gitio.changed_files(root, fork) if fork else None
        if changed is None:
            problem = problem or f"cannot read the diff from start commit {base[:7]}"
        else:
            secrets = scan.secrets_in(root, [root / path for status, path in changed if status != "D"])
            seen = {s.split(": ", 1)[0] for s in secrets}
            secrets += [s for s in history_secrets(root, fork) if s.split(": ", 1)[0] not in seen]
            findings = (guard(root, fork, changed, prof["commands"]) + weakened_tests(root, fork, changed)
                        + passing_without_change(root, story, fork, timeout))
            changed_paths = [path for _, path in changed]
            if "architecture_rules" in cfg:
                from . import codemap                # codemap imports this module
                kept = [p for s, p in changed if s != "D"]
                stored = codemap.stored_head(root)
                arch, used = codemap.check_rules(root, cfg["architecture_rules"], kept)
                if used is not None:             # the check consumed the index: its freshness is evidence
                    index_note = codemap.index_note(root, used, stored, commit, decision="floor")
                    if index_note.startswith(codemap.INDEX_NOTE + "stale "):
                        index_problem = [codemap.STALE]          # fail-closed: never a verdict on a stale index
                if not arch and any(codemap._rule_kind(r) == "dependency" for r in cfg["architecture_rules"]):
                    if (added := codemap.new_dependencies(root, fork, kept)):
                        dependency = True
                        # a new dependency is a supply-chain choice: a human reviews it, it does not fail
                        _raise_tier(root, story, "async-review", cfg["tier_default"],
                                    "new dependency: " + ", ".join(added))
            sensitive = matching(changed_paths, cfg["sensitive_paths"])
            if quick:
                # sign-in, payments, personal data and the like are not quick either (the audit's A-6)
                not_quick = sorted(set(matching(changed_paths, cfg["not_quick_paths"] + cfg["sensitive_paths"])))

    reasons = [f"{c['check']} failed" for c in checks if c["state"] == "fail"]
    if "test" not in prof["commands"]:
        reasons.append("no test command; a human sets `commands.test` in the profile to a command, or to null to switch the check off")
    reasons += secrets + arch + index_problem + ([problem] if problem else [])
    if start:
        reasons += _path_problems(root, story, prof["base_branch"])
    if quick and start and (unmeasured := gitio.measure(root, story))[0] is None:
        # the quick lane is checked against what the story changed: unknown is not safe
        reasons.append(f"the paths it changed cannot be measured ({unmeasured[1]}), so the quick lane cannot be checked")
    if not_quick and not _accepted_as_quick(root, story_id, not_quick):
        reasons.append("not quick: " + ", ".join(not_quick))
        decisions.defer(root, story_id, NOT_QUICK_QUESTION, NOT_QUICK_OPTIONS, asked_by="nu-sdlc verify floor",
                        paths=not_quick)
    if sensitive:
        _raise_for_sensitive(root, story, sensitive, cfg["tier_default"])
    flaky = [c["check"] for c in checks if c["state"] == "flaky"]
    if flaky:
        _raise_tier(root, story, "async-review", cfg["tier_default"],
                    "flaky: " + ", ".join(flaky) + " failed, then passed on a second run")
    story_tier = artifacts.find(root, story_id).tier or cfg["tier_default"]    # after any raise above
    recorded = tier.load_ledger(root).get(story_id)
    if tier.ORDER.get(recorded, -1) > tier.ORDER.get(story_tier, -1):
        story_tier = recorded            # a tier written back by hand keeps the checks of the tier on record
    if findings:
        story_tier = "hard-gate"         # what the test guard raises it to below, after the manifest
    reasons += missing_security_checks(cfg, prof["commands"], story_tier)
    ok = not reasons
    man = evidence.manifest(root, kind="floor", story=story_id, commit=commit, base=fork or base,
                            commands=prof["commands"], changed=changed_paths, result="ok" if ok else "fail",
                            isolated=isolated)
    memory.log_event(root, STAGE, AGENT, story_id, "info", note=evidence.note(man))
    if findings:
        artifacts.set_tier(root, story_id, "hard-gate")
        tier.record(root, story_id, "hard-gate")
        index.write(root)
        memory.log_event(root, STAGE, AGENT, story_id, "info", note="tier=hard-gate: test guard: " + "; ".join(findings))
    # evidence for the level-5 contracts, before the result line so that line stays the story's last floor event
    memory.log_event(root, STAGE, AGENT, story_id, "info",
                     note=f"{GUARD_NOTE}ran findings={len(findings)}" if changed_paths is not None
                     else f"{GUARD_NOTE}not-run")
    _log_tier_check(root, story_id, cfg, epic, {"sensitive": bool(sensitive), "flaky": bool(flaky),
                                                "dependency": dependency, "guard": bool(findings)})
    if (sec := security_note(cfg, checks, str(story_tier), scanned=changed_paths is not None)):
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=sec)
    if index_note:
        memory.log_event(root, STAGE, AGENT, story_id, "info", note=index_note)
    if "architecture_rules" in cfg:
        memory.log_event(root, STAGE, AGENT, story_id, "info",
                         note=architecture_note(cfg["architecture_rules"], kept, len(arch), ok=ok))
    _log_detect_judgement(root, story_id, checks, prof["commands"])
    memory.log_event(root, STAGE, AGENT, story_id, "info", note=check_states_note(checks, str(story_tier)))
    note = f"floor ok commit={commit}" if ok else f"floor fail commit={commit}: " + "; ".join(reasons)
    memory.log_event(root, STAGE, AGENT, story_id, "info", note=note)
    return {"story": story_id, "commit": commit, "base": base, "ok": ok, "checks": checks,
            "secrets": secrets, "guard": findings, "reasons": reasons,
            "evidence": {"sha256": evidence.digest(man), "isolated": isolated,
                         "ignored_present": man["ignored_present"][:20]}}


def last_result(root: Path, story_id: str) -> tuple[str, str] | None:
    """('ok' | 'fail', commit id) of the story's last floor run, or None when it never ran."""
    for event in reversed(memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)):
        m = _FLOOR_NOTE.match(event["note"])
        if m and event["outcome"] == "info":
            return m.group(1), m.group(2)
    return None


def release_problems(root: Path, story_id: str) -> list[str]:
    """Why the story may not be released: the floor must have passed on the current commit."""
    last = last_result(root, story_id)
    if last is None:
        return [f"{story_id}: the verify floor has not run - run `nu-sdlc verify floor {story_id}`"]
    result, commit = last
    if result != "ok":
        return [f"{story_id}: the verify floor failed on commit {commit[:7]} - fix it and run `nu-sdlc verify floor {story_id}`"]
    start = recorded_start(Path(root), story_id)
    branch = start[0] if start else artifacts.find(root, story_id).fields.get("Branch", "")
    tip = gitio.branch_tip(Path(root), branch) if branch not in _NO_BRANCH else None
    current = tip or gitio.head(Path(root))   # the story's branch, wherever the checkout is
    if current != commit:
        return [f"{story_id}: the verify floor passed on commit {commit[:7]}, the branch is now at "
                f"{(current or 'no commit')[:7]} - run `nu-sdlc verify floor {story_id}` again"]
    rec = last_evidence(root, story_id)
    if rec is not None and rec["commit"] == commit:     # a floor from before evidence records has none: not stale by it
        stale = evidence.stale_reasons(Path(root), rec, profile.effective(Path(root))["commands"])
        if stale:
            return [f"{story_id}: the verify floor's evidence on {commit[:7]} is stale: {'; '.join(stale)} - "
                    f"run `nu-sdlc verify floor {story_id}` again"]
    return []


def last_evidence(root: Path, story_id: str) -> dict[str, str] | None:
    """The parsed evidence record of the story's last floor run, or None."""
    for event in reversed(memory.read_events(root, stage=STAGE, agent=AGENT, artifact_id=story_id)):
        rec = evidence.parse(event["note"])
        if rec and rec["kind"] == "floor":
            return rec
    return None
