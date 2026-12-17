"""Remote CI evidence and server-side enforcement (readiness D4), as `pr sync` reads them with `gh`.

Where each part comes from:

- check runs: `gh api repos/{owner}/{repo}/commits/{head}/check-runs`, read page by page (100 a
  page, at most MAX_RUNS runs; more is `unavailable`, reason `too-many`), which names the GitHub App
  that made each run (`app.slug`, `app.id`), its head commit, status, conclusion, completion time and id.
  `gh pr view --json statusCheckRollup` gives check runs without the app (assumption, from gh's
  query; the owner confirms with the commands in docs/audit-100-readiness/deployment-ci.md), so
  check runs are read from the API only;
- commit statuses (StatusContext): from `statusCheckRollup`. Any token with write access can post
  one, so a status counts only when config `pr_ci_statuses` (human-set, default none) lists its
  context name. A check run counts only when config `pr_ci_apps` (default `github-actions`) lists
  its app. What does not count can still fail CI (fail closed); it can never make CI pass;
- enforcement: `rules/branches/{branch}` (rulesets) and `branches/{branch}/protection` (classic), for
  the pull request's own base branch (`baseRefName`). A required check that names an app
  (`integration_id`, classic `app_id`) is met only by a run of that app; a counted run of another
  app with the same name makes the read `untrusted`, reason `app-mismatch`.

The overall state, recorded by `pr sync` as `ci=<state> commit=<head>[ reason=<r>]: <checks>`:

  passing      every counted check passed, at least one counted
  failed       a check failed (counted or not)
  cancelled / pending / stale   a counted check was cancelled / has not finished / is stale
  missing      no check at all
  untrusted    checks exist, none of them counted
  unavailable  `gh` or the network failed, or the answer could not be read
  auth-failed  HTTP 401 or 403 from the API

Each check: `run:<name>@<app>=<result>,<completed_at|->,<id|->,<trusted|untrusted|stale>` or
`status:<context>@-=<state>,<created_at|->,-,<trusted|untrusted>`. Notes from before this format
(`ci=green|red|pending|none ...: name=result`) still parse, as passing, failed, pending, missing.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.parse import quote

Gh = Callable[..., tuple[int, str, str]]

STATES = ("passing", "failed", "pending", "cancelled", "missing", "unavailable", "stale", "untrusted", "auth-failed")
_OLD_WORDS = {"green": "passing", "red": "failed", "pending": "pending", "none": "missing"}
DEFAULT_APPS = ("github-actions",)
ENFORCEMENT = ("required", "report")
PROTECTION = ("enforced", "partial", "untrusted", "none", "plan-limited", "unreadable", "auth-failed", "unavailable")
MAX_RUNS, PAGE = 1000, 100

_PASS = {"success", "neutral", "skipped"}
_WAIT = {"", "pending", "expected", "queued", "in_progress", "waiting", "requested"}
_NOTE = re.compile(r"^ci=(?P<state>" + "|".join(map(re.escape, (*STATES, *_OLD_WORDS))) + r") "
                   r"commit=(?P<commit>[0-9a-f]{7,64})(?: reason=(?P<reason>[a-z0-9-]{1,40}))?(?:: (?P<checks>.*))?$")
_ITEM = re.compile(r"^(?P<kind>run|status):(?P<name>[^@;]*)@(?P<app>[A-Za-z0-9_.-]{1,60}|-)=(?P<result>[a-z_]{0,30}),"
                   r"(?P<at>[0-9TZ:.-]{1,40}|-),(?P<id>[0-9]{1,20}|-),(?P<trust>trusted|untrusted|stale)$")
_PROTECTION = re.compile(r"^ci-protection state=(?P<state>" + "|".join(map(re.escape, PROTECTION)) + r") "
                         r"branch=(?P<branch>[A-Za-z0-9._/-]{1,100})(?: from=(?P<source>pr|profile))? commit=(?P<commit>[0-9a-f]{7,64}) "
                         r"reason=(?P<reason>[a-z0-9-]{1,40})(?:: (?P<required>.*))?$")
_HTTP = re.compile(r"\(HTTP (\d{3})\)")
_UPGRADE = re.compile(r"upgrade to github pro|make this repository public", re.I)


def _clean(text: Any, limit: int = 80) -> str:
    """Text from the product's CI in a note: one line, none of the note's separators."""
    return " ".join(str(text or "").split()).translate(str.maketrans({";": ",", "=": "-", "@": "-"}))[:limit]


def _token(text: Any, pattern: str) -> str:
    text = str(text or "")
    return text if re.fullmatch(pattern, text) else "-"


def policy(cfg: dict[str, Any]) -> tuple[set[str], set[str], str]:
    """(apps, status contexts, enforcement) from config.json, a human's policy (`profile accept`)."""
    apps = cfg.get("pr_ci_apps", list(DEFAULT_APPS))
    statuses = cfg.get("pr_ci_statuses", [])
    enforcement = cfg.get("pr_ci_enforcement", "report")
    for key, value in (("pr_ci_apps", apps), ("pr_ci_statuses", statuses)):
        if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
            raise SystemExit(f"config.json: {key} is a list of names; a human corrects it")
    if enforcement not in ENFORCEMENT:
        raise SystemExit(f"config.json: pr_ci_enforcement is one of {', '.join(ENFORCEMENT)}; a human corrects it")
    return set(apps), set(statuses), enforcement


def api_error(rc: int, out: str, err: str) -> tuple[str, str] | None:
    """(state, reason) when a `gh` call failed, else None. 401/403 is auth-failed; anything else,
    a missing `gh` or the network included, is unavailable. Never `missing`."""
    if rc == 0:
        return None
    m = _HTTP.search(err or "")
    code = m.group(1) if m else ""
    if code in ("401", "403"):
        return "auth-failed", f"http-{code}"
    return "unavailable", f"http-{code}" if code else "network"


def _id(run: dict) -> int:
    try:
        return int(run.get("id") or 0)
    except (TypeError, ValueError):
        return 0


def _kind(result: str) -> str:
    if result in _PASS:
        return "pass"
    if result in _WAIT:
        return "wait"
    if result in ("cancelled", "stale"):
        return result
    return "fail"


def check_runs(gh: Gh, host: str, owner: str, repo: str, head: str) -> tuple[int, str, str]:
    """Every check run at `head`, read page by page, as one answer for `classify`. Stops after the
    first page when the host counts more than MAX_RUNS (classify names it `too-many`), and at the first
    failed or unreadable page (classify names that)."""
    path = f"repos/{owner}/{repo}/commits/{head}/check-runs?per_page={PAGE}"
    runs: list[Any] = []
    total = 0
    for page in range(1, MAX_RUNS // PAGE + 1):
        rc, out, err = gh("api", "--hostname", host, path if page == 1 else f"{path}&page={page}")
        if rc != 0:
            return rc, out, err
        try:
            doc = json.loads(out)
            got = doc["check_runs"]
            if not isinstance(got, list):
                raise TypeError
            total = int(doc.get("total_count", len(runs) + len(got)))
        except (ValueError, KeyError, TypeError, AttributeError):
            return 0, out, ""
        runs += got
        if total > MAX_RUNS or len(runs) >= total or not got:
            break
    return 0, json.dumps({"total_count": total, "check_runs": runs}), ""


def _runs(answer: tuple[int, str, str], head: str, apps: set[str]) -> tuple[list[dict], tuple[str, str] | None]:
    if (bad := api_error(*answer)):
        return [], bad
    try:
        doc = json.loads(answer[1])
        runs = doc["check_runs"]
        if not isinstance(runs, list):
            return [], ("unavailable", "bad-answer")
        total = int(doc.get("total_count", len(runs)))
        if total > MAX_RUNS:
            return [], ("unavailable", "too-many")
        if total > len(runs):
            return [], ("unavailable", "truncated")
    except (ValueError, KeyError, TypeError, AttributeError):
        return [], ("unavailable", "bad-answer")
    latest: dict[tuple[str, str], dict] = {}
    for r in runs:
        if not isinstance(r, dict):
            return [], ("unavailable", "bad-answer")
        app = _token((r.get("app") or {}).get("slug"), r"[A-Za-z0-9_.-]{1,60}")
        key = (app, str(r.get("name")))
        if key not in latest or _id(r) > _id(latest[key]):
            latest[key] = r                       # a re-run replaces the run it repeats
    out = []
    for (app, _), r in sorted(latest.items(), key=lambda kv: _id(kv[1])):
        status = str(r.get("status") or "").lower()
        result = str(r.get("conclusion") or "").lower() if status == "completed" else status
        trust = ("stale" if r.get("head_sha") != head else "trusted" if app in apps else "untrusted")
        out.append({"kind": "run", "name": _clean(r.get("name")), "app": app,
                    "app_id": _token((r.get("app") or {}).get("id"), r"[0-9]{1,20}"),
                    "result": _token(result, r"[a-z_]{0,30}"),
                    "at": _token(r.get("completed_at"), r"[0-9TZ:.-]{1,40}"),
                    "id": _token(r.get("id"), r"[0-9]{1,20}"), "trust": trust})
    return out, None


def _statuses(rollup: list[Any], contexts: set[str]) -> list[dict]:
    out = []
    for c in rollup or []:
        if not isinstance(c, dict) or "context" not in c:
            continue                              # a CheckRun item: read from the API with its app
        name = _clean(c.get("context"))
        out.append({"kind": "status", "name": name, "app": "-", "app_id": "-",
                    "result": _token(str(c.get("state") or "").lower(), r"[a-z_]{0,30}"),
                    "at": _token(c.get("startedAt") or c.get("createdAt"), r"[0-9TZ:.-]{1,40}"), "id": "-",
                    "trust": "trusted" if name in contexts else "untrusted"})
    return out


def classify(data: dict[str, Any], runs_answer: tuple[int, str, str], head: str,
             apps: set[str], contexts: set[str]) -> tuple[str, str, list[dict]]:
    """(state, reason, checks) of the CI at `head`."""
    runs, bad = _runs(runs_answer, head, apps)
    checks = runs + _statuses(data.get("statusCheckRollup") or [], contexts)
    if bad:
        return bad[0], bad[1], checks
    kinds = [(_kind(c["result"]), c["trust"]) for c in checks]
    counted = [k for k, t in kinds if t == "trusted"]
    if any(k == "fail" for k, t in kinds if t != "stale"):
        return "failed", "", checks
    for word, state in (("cancelled", "cancelled"), ("wait", "pending"), ("stale", "stale")):
        if word in counted:
            return state, "", checks
    if counted:
        return "passing", "", checks
    if any(t == "stale" for _, t in kinds):
        return "stale", "", checks
    return ("untrusted" if checks else "missing"), "", checks


def note(state: str, head: str, reason: str, checks: list[dict]) -> str:
    items = "; ".join(f"{c['kind']}:{c['name']}@{c['app']}={c['result']},{c['at']},{c['id']},{c['trust']}"
                      for c in checks)
    return f"ci={state} commit={head}" + (f" reason={reason}" if reason else "") + (f": {items}" if items else "")


def parse(text: str) -> dict[str, Any] | None:
    """A CI note, either format, as {state, commit, reason, checks: [{kind, name, app, result, trust, ...}]}."""
    m = _NOTE.match(text)
    if not m:
        return None
    checks = []
    for part in (m["checks"] or "").split("; "):
        if not part:
            continue
        if (i := _ITEM.match(part)):
            checks.append(i.groupdict())
        else:                                     # a note from before this format: name=result, no identity
            name, _, result = part.rpartition("=")
            checks.append({"kind": "?", "name": name, "app": "-", "result": result, "at": "-", "id": "-",
                           "trust": "untrusted"})
    return {"state": _OLD_WORDS.get(m["state"], m["state"]), "commit": m["commit"], "reason": m["reason"] or "",
            "checks": checks}


# ---------- server-side enforcement ----------

def _read(gh: Gh, host: str, path: str) -> tuple[str, Any, str]:
    """('ok', json, '') or (state, None, reason): not-protected, plan-limited, auth-failed, unreadable, unavailable."""
    rc, out, err = gh("api", "--hostname", host, path)
    if rc == 0:
        try:
            return "ok", json.loads(out), ""
        except ValueError:
            return "unavailable", None, "bad-answer"
    text = f"{out} {err}"
    m = _HTTP.search(err or "")
    code = m.group(1) if m else ""
    if code == "403" and _UPGRADE.search(text):
        return "plan-limited", None, "http-403-upgrade"
    if code == "404" and "not protected" in text.lower():
        return "not-protected", None, "http-404"
    if code == "401":
        return "auth-failed", None, "http-401"
    if code:
        return "unreadable", None, f"http-{code}"
    return "unavailable", None, "network"


Required = dict[str, set]                    # check name -> app ids that may meet it; None in it: any app


def _app_id(value: Any) -> str | None:
    """The app a required check names, or None when any app may report it (absent, null, classic -1)."""
    return None if value in (None, "", -1, "-1") or isinstance(value, bool) else str(value)


def _add(found: Required, name: Any, app: Any) -> None:
    if name:
        found.setdefault(_clean(name), set()).add(_app_id(app))


def _rule_checks(doc: Any) -> Required:
    found: Required = {}
    for rule in doc if isinstance(doc, list) else []:
        if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
            for c in ((rule.get("parameters") or {}).get("required_status_checks") or []):
                if isinstance(c, dict):
                    _add(found, c.get("context"), c.get("integration_id"))
    return found


def _classic_checks(doc: Any) -> Required:
    rsc = (doc or {}).get("required_status_checks") or {} if isinstance(doc, dict) else {}
    found: Required = {}
    checks = rsc.get("checks")
    if isinstance(checks, list) and checks:
        # `contexts` repeats these names without their app: reading it too would accept any app
        for c in checks:
            if isinstance(c, dict):
                _add(found, c.get("context"), c.get("app_id"))
    else:
        for n in rsc.get("contexts") or []:
            _add(found, n, None)
    return found


def protection(gh: Gh, host: str, owner: str, repo: str, branch: str, relied: set[str],
               apps: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """What the host enforces on `branch`: {state, reason, required}. `enforced` only when a
    configuration was read, lists required checks, and lists every counted check the CI result relies
    on; `partial` when it lists some; `none` only when both sources were read and require nothing.
    `apps` (check name -> app ids of the counted checks, `-` when unknown) is compared with the app a
    required check names: a counted check the host would not accept for it makes the read `untrusted`,
    reason `app-mismatch`. Without `apps`, required checks are matched by name only."""
    b = quote(branch, safe="")
    rules = _read(gh, host, f"repos/{owner}/{repo}/rules/branches/{b}")
    classic = _read(gh, host, f"repos/{owner}/{repo}/branches/{b}/protection")
    sources = [_rule_checks(rules[1]) if rules[0] == "ok" else {},
               _classic_checks(classic[1]) if classic[0] == "ok" else {}]
    required: Required = {}
    for src in sources:
        for name, ids in src.items():
            required.setdefault(name, set()).update(ids)
    if required:
        # each source on its own: GitHub enforces both, so one that accepts any app never hides the app the
        # other one names (a union with None would skip the comparison)
        if apps is not None and any(n in src and None not in src[n] and not (apps.get(n) or {"-"}) <= src[n]
                                    for src in sources for n in relied):
            return {"state": "untrusted", "reason": "app-mismatch", "required": sorted(required)}
        covered = bool(relied) and relied <= set(required)
        return {"state": "enforced" if covered else "partial", "reason": "read" if covered else "not-all-required",
                "required": sorted(required)}
    unread = [r for r in (rules, classic) if r[0] not in ("ok", "not-protected")]
    if not unread:
        return {"state": "none", "reason": "no-required-checks", "required": []}
    for state in ("plan-limited", "auth-failed", "unreadable", "unavailable"):
        hit = next((r for r in unread if r[0] == state), None)
        if hit:
            return {"state": state, "reason": hit[2], "required": []}
    return {"state": "unavailable", "reason": "network", "required": []}


def protection_note(found: dict[str, Any], branch: str, head: str, source: str = "profile") -> str:
    """`source`: where the branch name came from, the pull request (`pr`) or the profile's base_branch."""
    return (f"ci-protection state={found['state']} branch={branch} from={source} commit={head} "
            f"reason={found['reason']}"
            + (": " + "; ".join(found["required"]) if found["required"] else ""))


def parse_protection(text: str) -> dict[str, Any] | None:
    m = _PROTECTION.match(text)
    if not m:
        return None
    # a note from before `from=` was read for the profile's base_branch
    return {**m.groupdict(), "source": m["source"] or "profile",
            "required": [x for x in (m["required"] or "").split("; ") if x]}
