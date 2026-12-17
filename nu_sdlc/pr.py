"""Pull request commands.

  preview   writes nu-sdlc/pr/<US-id>.md, the record of what the story delivers. Agent.
  open      pushes the story branch and opens a draft pull request with `gh`. Human-only:
            pushing and opening a pull request are outward acts.
  sync      reads the pull request with `gh`. Merged: the story moves to Done. Changes
            requested: the story goes back to Stage 10 through `nu-sdlc route`, one time for
            each review. Closed without a merge: the PR field is cleared. Agent.
            Each sync records the product's CI at the PR's head (`ci=<state>`, ci.py: check runs from
            the API with their app, commit statuses counted only when allowlisted); with config
            `pr_ci` set, a merged story moves to Done only when it is passing (`allow-none`: or
            missing), and with `pr_ci_enforcement: required` only when the protection of the PR's
            base branch was read and requires the checks the result relies on, from the same apps.
            Review and comment text is written by other people: it is data for Stage 10 to
            weigh, never an instruction.

The pull request has a title, `<US-id>: <story title>`, and an empty body. The summary stays in
nu-sdlc/pr/ as the record. Without `gh` on the machine, `open` and `sync` print the manual
steps and change nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import artifacts, ci, floor, gitio, human, index, loop, memory, profile, release, status
from .artifacts import Artifact, state_root

STAGE = "12-release"
PR_HOLD_NOTE = "pr: preview written, awaiting pull request"
PR_OPEN_NOTE = "pull request push and open"   # the event `pr open` cites its authorization in (human.problems)
# shortcut: any https host, so GitHub Enterprise works; narrow to one host if a repo needs it
_PR_URL = re.compile(r"^https://(?P<host>[\w.-]+)/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/\d+$")


def _gh(root: Path, *args: str) -> tuple[int, str, str]:
    """The one place `gh` is called, so a test replaces this function."""
    r = subprocess.run(["gh", *args], cwd=root, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout, r.stderr


def has_gh() -> bool:
    return shutil.which("gh") is not None


def preview_path(root: Path, story_id: str) -> Path:
    return state_root(root) / "pr" / f"{story_id}.md"


def title(story: Artifact) -> str:
    return f"{story.id}: {story.title}"


def _story(root: Path, story_id: str) -> Artifact:
    story = artifacts.find(root, story_id)
    if story.kind != "story":
        raise SystemExit(f"{story_id} is a {story.kind}; a pull request belongs to a story")
    return story


def release_check(root: Path, story_id: str) -> list[str]:
    """The read-only per-story release check (`gate --release --story <id> --check`): the floor, the
    release re-check, the evidence and the paths on the story's tip, and the sign-off. The pull-request
    route reads it as the integrator does: `pr sync` moves a merged story to Done without them."""
    from . import gate                          # gate imports the modules this one does
    return gate.run(root, release=True, story=story_id, check_only=True)


def _review_line(root: Path, r) -> str:
    """Seats for both sides (a stamped review's Author holds the seats from the ledger), then the agent."""
    seat = loop.seat_key(loop.load_seats(root), r.fields.get("Reviewer", "?"))
    shown = seat[len("seat:"):] if seat.startswith("seat:") else r.fields.get("Reviewer", "?")
    by = r.fields.get("Reviewer", "?")
    return (f"- {r.id}: author {r.fields.get('Author', '?')}, reviewer {shown}, verdict {r.fields.get('Verdict', '?')}"
            + (f", by {by}" if by != shown else "") + (f", {r.fields['Kind']} review" if r.fields.get("Kind") else ""))


def preview(root: Path, story_id: str) -> dict[str, Any]:
    root = Path(root)
    story = _story(root, story_id)
    prof = profile.effective(root)
    if story.status == "Verified" and (errors := release_check(root, story_id)):
        # the record of what a Verified story delivers is written on a pass only
        return {"story": story_id, "integration": prof["integration"], "errors": errors}
    base_sha = story.fields.get("Base-SHA")
    stat = (gitio.out(root, "diff", "--shortstat", base_sha, "HEAD") or "").strip() if base_sha else ""
    last = floor.last_result(root, story_id)
    reviews = status.reviews_for(root, story_id)

    lines = [
        f"# {title(story)}", "",
        f"- Branch: {story.fields.get('Branch') or '(none)'} into {prof['base_branch'] or '(no base branch)'}",
        f"- Tier: {story.tier or artifacts.load_config(root)['tier_default']}",
        f"- Diff: {stat or 'no change against the start commit'}",
        f"- Integration: {prof['integration']}",
        "", "## Acceptance criteria", "",
    ]
    lines += [f"- AC{ac.n}: {ac.text} ({'verified' if ac.passed else 'not verified'}, {ac.verified})" for ac in story.acs]
    lines += ["", "## Verify floor", "",
              f"{last[0]} on commit {last[1][:7]}" if last else "has not run"]
    lines += ["", "## Reviews", ""]
    lines += [_review_line(root, r) for r in reviews] or ["- none"]

    path = preview_path(root, story_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if prof["integration"] == "pr" and story.status == "Verified":   # only a story ready for release is held
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "deferred", note=PR_HOLD_NOTE)
        nxt = f"a human runs `nu-sdlc pr open {story_id}`; the story is Done when the pull request is merged"
    else:
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "info", note="pr preview written")
        nxt = (f"`nu-sdlc transition {story_id} Done`" if story.status == "Verified" else
               f"{story_id} is {story.status}, not Verified: this is a record only; Stage 11 comes first")
    return {"story": story_id, "preview": str(path), "integration": prof["integration"], "next": nxt}


def open_pr(root: Path, story_id: str, *, ready: bool = False, by: str | None = None) -> dict[str, Any]:
    """A human pushes and opens the pull request, after the passphrase at a terminal; the event
    cites the authorization. Without `gh` it only prints the steps and asks nothing."""
    root = Path(root)
    story = _story(root, story_id)
    prof = profile.effective(root)
    if prof["integration"] != "pr":
        raise SystemExit("integration is `local`: this repo has no pull request step")
    branch = story.fields.get("Branch", "")
    if not branch or not gitio.branch_exists(root, branch):
        raise SystemExit(f"{story_id} has no branch; run `nu-sdlc branch start {story_id}` first")
    base = prof["base_branch"]
    if not base:
        raise SystemExit("no base branch found; a human sets `base_branch` in the profile")
    unchecked = release_check(root, story_id)   # what is pushed is the commit the release gate passed on
    if unchecked:
        raise SystemExit("the release check of this commit is not clean, nothing was pushed:\n  " + "\n  ".join(unchecked))
    if not has_gh():
        return {"story": story_id, "action": "manual", "steps": [
            f"git push -u origin {branch}",
            f"open a {'ready' if ready else 'draft'} pull request from {branch} into {base}, "
            f"title `{title(story)}`, empty body",
            f"after the merge: nu-sdlc transition {story_id} Done",
        ]}
    by = human.default_name(root, by)
    nonce = human.authorize(root, "pr-open", story_id, by,
                            detail=f"push {human.show(branch)} and open a {'ready' if ready else 'draft'} pull request "
                                   f"for {story_id} \"{human.show(story.title)}\" into {human.show(base)}")
    # the effect that cites the authorization comes first: a slow push or `gh` must not leave it outside the
    # window the gate allows. The outcome is a second event, with no citation.
    memory.log_event(root, STAGE, by, story_id, "info", note=f"{PR_OPEN_NOTE} {branch} {human.cite(nonce)}")

    def failed(what: str, err: str) -> SystemExit:
        memory.log_event(root, STAGE, by, story_id, "info", note=f"pull request failed: {what}: {err.strip()[:200]}")
        return SystemExit(f"{what} failed: {err.strip()}")
    rc, _, err = gitio.run(root, "push", "-u", "origin", branch)
    if rc != 0:
        raise failed("git push", err)
    url = story.fields.get("PR", "")
    action = "updated"
    if not url:
        args = ["pr", "create", "--title", title(story), "--body", "", "--base", base, "--head", branch]
        rc, out, err = _gh(root, *args, *([] if ready else ["--draft"]))
        url = (out.strip().splitlines() or [""])[-1].strip() if rc == 0 else ""
        action = "opened"
        if not _PR_URL.match(url):               # no url printed, or the branch already has a pull request
            url, action = _existing(root, branch), "linked"
        if not url:
            raise failed("gh pr create", err.strip() or "it printed no pull request URL")
        artifacts.set_field(story, "PR", url)
    memory.log_event(root, STAGE, by, story_id, "info", note=f"pull request {action}: {url}")
    return {"story": story_id, "action": action, "pr": url, "branch": branch}


def _existing(root: Path, branch: str) -> str:
    """The URL of the pull request `gh` knows for the branch, or '' when there is none."""
    rc, out, _ = _gh(root, "pr", "view", branch, "--json", "url,state")
    try:
        data = json.loads(out) if rc == 0 else {}
        url = str(data.get("url") or "") if data.get("state") == "OPEN" else ""   # never a closed or merged one
    except (ValueError, AttributeError):
        url = ""
    return url if _PR_URL.match(url) else ""


def _review_key(data: dict[str, Any]) -> str:
    """Names the latest review that asks for changes, so one review sends a story back one time."""
    asked = [r for r in data.get("reviews") or [] if r.get("state") == "CHANGES_REQUESTED"]
    last = asked[-1] if asked else {}
    return str(last.get("submittedAt") or last.get("id") or "")


def _comments(data: dict[str, Any]) -> list[str]:
    # shortcut: unresolved-thread state needs GraphQL, upgrade when review threads matter
    def who(item: dict[str, Any]) -> str:
        return (item.get("author") or {}).get("login", "?")
    found = [f"{who(r)} [{r.get('state')}]: {r['body'].strip()}" for r in data.get("reviews") or []
             if r.get("state") in ("CHANGES_REQUESTED", "COMMENTED") and (r.get("body") or "").strip()]
    found += [f"{who(c)}: {c['body'].strip()}" for c in data.get("comments") or [] if (c.get("body") or "").strip()]
    return found


_SAY = {"failed": "red", "pending": "pending", "cancelled": "cancelled", "stale": "stale"}   # message words
_WAITING = {"", "pending", "expected", "queued", "in_progress", "waiting", "requested"}


def _ci_events(root: Path, story_id: str) -> list[dict[str, Any]]:
    return [e for e in memory.read_events(root, stage=STAGE, artifact_id=story_id) if e["agent"] == "nu-sdlc"]


def latest_ci_record(root: Path, story_id: str) -> dict[str, Any] | None:
    """The latest CI record `pr sync` logged for the story (ci.parse: state, commit, reason, checks), or None."""
    for e in reversed(_ci_events(root, story_id)):
        if (rec := ci.parse(e["note"])):
            return rec
    return None


def latest_ci(root: Path, story_id: str) -> tuple[str, str, list[tuple[str, str]]] | None:
    """The latest CI result `pr sync` recorded for the story: (state, commit, [(name, result)]), or None."""
    rec = latest_ci_record(root, story_id)
    return (rec["state"], rec["commit"], [(c["name"], c["result"]) for c in rec["checks"]]) if rec else None


def _where(url: str) -> tuple[str, str, str]:
    m = _PR_URL.match(url)
    return m["host"], m["owner"], m["repo"]


def _record_ci(root: Path, story_id: str, data: dict[str, Any], url: str) -> list[dict[str, Any]]:
    """The CI at the PR's head: statuses from `gh pr view`, check runs with their app from the API.
    Returns the checks read (with each run's app id, which the note does not carry)."""
    head = str(data.get("headRefOid") or "")
    if not re.fullmatch(r"[0-9a-f]{7,64}", head):
        return []
    apps, contexts, _ = ci.policy(artifacts.load_config(root))
    host, owner, repo = _where(url)
    answer = ci.check_runs(lambda *a: _gh(root, *a), host, owner, repo, head)
    state, reason, checks = ci.classify(data, answer, head, apps, contexts)
    note = ci.note(state, head, reason, checks)
    last = next((e for e in reversed(_ci_events(root, story_id)) if ci.parse(e["note"])), None)
    if not last or last["note"] != note:        # a sync that is run again logs only a change
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "info", note=note)
    return checks


def _record_protection(root: Path, story_id: str, url: str, head: str, data: dict[str, Any],
                       checks: list[dict[str, Any]]) -> None:
    """The server-side enforcement on the pull request's own base branch (`baseRefName`; the profile's
    base_branch only when `gh` names none), as the host reports it, read at the merge."""
    if "baseRefName" in data:
        base, source = str(data.get("baseRefName") or ""), "pr"
    else:
        base, source = profile.effective(root)["base_branch"], "profile"
    rec = latest_ci_record(root, story_id)
    if not base or not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", base) or not rec or rec["commit"] != head:
        return
    relied = {c["name"] for c in rec["checks"] if c["trust"] == "trusted"}
    apps: dict[str, set[str]] = {}
    for c in checks:
        if c["trust"] == "trusted":
            apps.setdefault(c["name"], set()).add(c.get("app_id", "-"))
    host, owner, repo = _where(url)
    found = ci.protection(lambda *a: _gh(root, *a), host, owner, repo, base, relied, apps)
    note = ci.protection_note(found, base, head, source)
    last = next((e for e in reversed(_ci_events(root, story_id)) if ci.parse_protection(e["note"])), None)
    if not last or last["note"] != note:        # as with the CI: a sync run again logs only a change
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "info", note=note)


def latest_protection(root: Path, story_id: str, head: str) -> dict[str, Any] | None:
    """The latest enforcement record `pr sync` logged for the story at `head`, or None."""
    for e in reversed(_ci_events(root, story_id)):
        if (rec := ci.parse_protection(e["note"])) and rec["commit"] == head:
            return rec
    return None


def ci_problem(root: Path, story_id: str, head: str) -> str | None:
    """Why the product's CI does not let the merged story be Done, or None. Config `pr_ci`: absent (a repo
    from before it) checks nothing; `allow-none` also passes a repo with no checks; any other value needs
    passing CI. `pr_ci_enforcement: required` also needs the base branch's protection read as enforced."""
    cfg = artifacts.load_config(root)
    mode = cfg.get("pr_ci")
    if mode is None:
        return None
    _, _, enforcement = ci.policy(cfg)
    rec = latest_ci_record(root, story_id)
    if not rec or rec["commit"] != head:
        return f"{story_id}: no CI result is on record for the merged head {head[:7]}; run `nu-sdlc pr sync {story_id}` again"
    if not (rec["state"] == "passing" or (rec["state"] == "missing" and mode == "allow-none")):
        return _ci_words(story_id, head, rec)
    if enforcement == "required":
        found = latest_protection(root, story_id, head)
        if not found or found["state"] != "enforced":
            what = f"{found['state']} ({found['reason']})" if found else "not read"
            return (f"{story_id}: config pr_ci_enforcement is required, and the server-side enforcement of CI on "
                    f"{found['branch'] if found else 'the base branch'} is {what}: nothing read from the host "
                    "requires the checks this result relies on")
    return None


def _ci_words(story_id: str, head: str, rec: dict[str, Any]) -> str:
    """The refusal for a CI record that is not passing, naming the checks behind it."""
    state, checks = rec["state"], rec["checks"]
    if state == "missing":
        return (f"{story_id}: the pull request has no CI checks on {head[:7]}; a human adds CI to the repo, or sets "
                "`\"pr_ci\": \"allow-none\"` in config.json")
    if state in ("unavailable", "auth-failed"):
        return (f"{story_id}: CI on the merged head {head[:7]} could not be read ({state}, {rec['reason']}); "
                f"fix `gh`'s access and run `nu-sdlc pr sync {story_id}` again")
    if state == "untrusted":
        shown = ", ".join(f"{c['name']} ({c['app'] if c['kind'] == 'run' else 'status'})" for c in checks)
        return (f"{story_id}: CI on the merged head {head[:7]} has only checks no policy counts: {shown}; a human "
                "lists the app in config pr_ci_apps or the status context in pr_ci_statuses")
    named = [f"{c['name']} ({c['result']})" for c in checks
             if c["result"].upper() not in ("SUCCESS", "NEUTRAL", "SKIPPED") and c["trust"] != "stale"
             and (c["trust"] == "trusted" or c["result"] not in _WAITING)]
    named = named or [f"{c['name']} ({c['result']}, {c['trust']})" for c in checks]
    return f"{story_id}: CI on the merged head {head[:7]} is {_SAY.get(state, state)}: {', '.join(named)}"


def sync(root: Path, story_id: str) -> dict[str, Any]:
    root = Path(root)
    story = _story(root, story_id)
    url = story.fields.get("PR", "")
    if not url:
        return {"story": story_id, "state": "none", "action": "none",
                "note": f"no pull request recorded; a human runs `nu-sdlc pr open {story_id}`"}
    if not _PR_URL.match(url):                   # the field is text in a file: never hand it to `gh` unchecked
        raise SystemExit(f"{story_id}: the PR field {url!r} is not a pull request URL; a human corrects it")
    if not has_gh():
        return {"story": story_id, "state": "manual", "action": "none", "pr": url, "steps": [
            f"read the pull request at {url}",
            f"after the merge: nu-sdlc transition {story_id} Done",
        ]}
    rc, out, err = _gh(root, "pr", "view", url, "--json",
                       "state,url,reviewDecision,reviews,comments,headRefOid,baseRefName,statusCheckRollup")
    if (bad := ci.api_error(rc, out, err)):
        raise SystemExit(f"gh pr view failed ({bad[0]}, {bad[1]}): {err.strip()}")
    data = json.loads(out)
    checks = _record_ci(root, story_id, data, url)
    state = str(data.get("state") or "").lower()
    result: dict[str, Any] = {"story": story_id, "pr": url, "state": state, "action": "none",
                              "comments": _comments(data)}
    if state == "merged":
        # `pr open` refused a push without a floor pass; the merged branch may be gone, so do not check
        # the floor again, but the head that was merged must be the commit it passed on (or add docs only)
        head, last = str(data.get("headRefOid") or ""), floor.last_result(root, story_id)
        if not head:
            return {**result, "errors": [f"{story_id}: the merged head is not known; a human looks at what was "
                                         "merged (`gh` named no head commit)"]}
        if not (last and release.current(root, last[1], head)):
            return {**result, "errors": [
                f"{story_id}: the merged head {head[:7]} is not the commit the verify floor passed on "
                f"({last[1][:7] if last else 'none'}), nor that commit plus documentation; a human looks at what was "
                "merged (the commit may need a `git fetch` first)"]}
        if artifacts.load_config(root).get("pr_ci") is not None:
            _record_protection(root, story_id, url, head, data, checks)
        if (problem := ci_problem(root, story_id, head)):
            return {**result, "errors": [problem]}
        errors = status.transition(root, story_id, "Done", floor_checked=True)
        if errors:
            return {**result, "errors": errors}
        index.write(root)
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "ok", note=f"merged {url}")
        return {**result, "action": "done"}
    if state == "closed":
        artifacts.set_field(story, "PR", "")
        memory.log_event(root, STAGE, "nu-sdlc", story_id, "info", note=f"pull request closed without a merge: {url}")
        return {**result, "action": "closed",
                "note": f"closed without a merge; a human runs `nu-sdlc pr open {story_id}` for a new pull request"}
    if state == "open" and data.get("reviewDecision") == "CHANGES_REQUESTED" and story.status == "Verified":
        marker = f"pull request review [{_review_key(data)}]"
        sent_back = [e for e in memory.read_events(root, stage="10-implementation", artifact_id=story_id)
                     if e["outcome"] == "fail" and marker in e["note"]]
        if sent_back:
            return {**result, "note": "this review was already sent back to Stage 10; waiting for a new review"}
        errors = status.transition(root, story_id, "In Progress")
        if errors:
            return {**result, "errors": errors}
        # a reviewer asking for changes is an implementation failure: classified, so the strategy is the
        # registry's (retry, and a reassess when it happens twice in a row) and C1 judges a classified route
        route = loop.route_failure(root, "10-implementation", story_id, category="implementation",
                                   note=f"{marker}: {len(result['comments'])} comment(s)")
        index.write(root)
        return {**result, "action": "changes-requested", "route": route}
    return result
