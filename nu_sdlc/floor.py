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
  7. logs the result with the commit id.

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


def _run_one(root: Path, cmd: str, timeout: int) -> tuple[bool, list[str]]:
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=timeout)
        return proc.returncode == 0, (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    except subprocess.TimeoutExpired:
        return False, [f"timeout after {timeout}s"]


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
        ok, tail = _run_one(root, cmd, timeout)
        state = "pass" if ok else "fail"
        if not ok and name == "test" and _run_one(root, cmd, timeout)[0]:
            state = "flaky"
        rows.append({"check": name, "state": state, "cmd": cmd, "tail": [] if ok else tail})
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
    cfg = artifacts.load_config(root)
    epic = next((e for e in artifacts.load_all(root, "epic") if e.id == story.fields.get("Epic")), None)
    quick = epic is not None and epic.fields.get("Origin") == "quick"
    fork = None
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
            findings = (guard(root, fork, changed, prof["commands"]) + weakened_tests(root, fork, changed)
                        + passing_without_change(root, story, fork, timeout))
            changed_paths = [path for _, path in changed]
            sensitive = matching(changed_paths, cfg["sensitive_paths"])
            if quick:
                # sign-in, payments, personal data and the like are not quick either (the audit's A-6)
                not_quick = sorted(set(matching(changed_paths, cfg["not_quick_paths"] + cfg["sensitive_paths"])))

    reasons = [f"{c['check']} failed" for c in checks if c["state"] == "fail"]
    if "test" not in prof["commands"]:
        reasons.append("no test command; a human sets `commands.test` in the profile to a command, or to null to switch the check off")
    reasons += secrets + ([problem] if problem else [])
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
