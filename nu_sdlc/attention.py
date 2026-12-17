"""Human attention: what is waiting for a human right now, a notifier that tells them, and a waiter
that resumes a workflow only after the human's authorization is on record and checks out.

This is a communication mechanism, never an authorization mechanism:

- Nothing here writes, simulates or accepts an approval. The only route to an authorization stays
  `human.authorize` (Touch ID or the enrolled passphrase at a terminal), behind the human-only
  commands. The popup (the approval centre) offers Approve & Execute, Remind Me Later and Decline.
  Approve & Execute issues a single-use token bound to the request, its project and the exact command
  (`issue`), and opens a terminal that runs `attention execute <token>`: it consumes the token
  atomically (a double click or a replay is refused), refuses a stale or changed request, then runs
  the human-only command, which asks for Touch ID or the passphrase. The click itself authorizes
  nothing. Decline records the rejection under the reserved name (`decline`), never an authorization;
  the request stays pending in the repository's state, so the dependent work stays blocked.
- What is pending is derived from the repository's state each time (`pending`): the reasons `next`
  and `plan` already give (`loop._rows`), open decisions, the release decision when the repository is
  RELEASE_READY, a repository nobody enrolled in. A forged entry could only cause a needless
  notification; hiding a real one needs a state change the gate already checks.
- `verify` decides whether a request was really answered: the request is no longer pending, AND a
  human authorization of the expected action (and scope, when known) was written AFTER the wait
  started (an older approval is never reused), by a human enrolled in this repository, cited by its
  effect record (`human.cited_problem`), with no human-record problem anywhere in the ledger
  (`human.problems`, the gate's check), an intact hash chain, and inside the keyed checkpoint the
  human's own authorization saved (`human.keyed_checked`): an authorization a script appended later is
  outside it. It does not recompute the keyed check value itself (only `nu-sdlc human audit`, with the
  human's passphrase, can; every answer says `mac_checked: false`). Known limit: a same-OS-user process
  that also rewrites the human store's checkpoint can still pass every keyless check
  (docs/security/APPROVAL-INTEGRITY.md, V1); run `nu-sdlc human audit` before relying on an approval.

Exit codes of `wait`: 0 every request answered and verified; 3 timed out, still pending;
4 the human declined in the dialog, still pending; 5 timed out and no notification was ever
delivered; 6 a request stopped being pending without a verified human authorization (the workflow
must not resume; investigate).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from . import artifacts, decisions, human, memory

STAGE = "attention"
AGENT = human.AGENT                      # reserved: `nu-sdlc log` refuses it, so requests cannot be forged by log
EXIT_OK, EXIT_TIMEOUT, EXIT_DECLINED, EXIT_NOT_NOTIFIED, EXIT_UNVERIFIED = 0, 3, 4, 5, 6
CHANNEL_ENV = "NU_SDLC_ATTENTION"           # auto (default) | macos | linux | stderr | off | command
COMMAND_ENV = "NU_SDLC_ATTENTION_CMD"       # with `command`: an executable that gets the request as JSON on stdin
HOW = ("run it in your own terminal, in the repository; it asks for Touch ID or your passphrase. "
       "Read the prompt before you approve: it names the action. Never type your passphrase into a "
       "dialog or a chat")
_REQ = re.compile(r"^request id=(?P<id>HA-[0-9a-f]{10}) action=(?P<action>[a-z-]+) scope=(?P<scope>\S*) "
                  r"command=(?P<command>.+?) why=(?P<why>.*)$")
_WITHDRAW = re.compile(r"^withdraw id=(?P<id>HA-[0-9a-f]{10})$")

# per kind: title, why a human, what happens if they do it / not, the authorization it ends in
KINDS: dict[str, dict[str, str]] = {
    "decision": {"title": "A decision needs your answer",
                 "why": "an agent may not answer a question that needs business or risk judgment",
                 "risk": "the story stays on hold until you answer; your answer steers what is built",
                 "auth": "decision-resolve"},
    "signoff": {"title": "A hard-gate story needs your sign-off",
                "why": "the story's risk tier (hard-gate) requires a human's sign-off before release",
                "risk": "signing releases a change that touches a sensitive area (auth, payments, personal "
                        "data or a shared contract); read the reviews first",
                "auth": "signoff"},
    "manual-criterion": {"title": "A manual acceptance check needs you",
                         "why": "the criterion is checked by a person, not by a command",
                         "risk": "marking it pass lets the story be verified; check it for real first",
                         "auth": "verify-mark"},
    "pull-request": {"title": "A pull request waits for a human",
                     "why": "a human reviews and merges it, or opens it when the profile's integration is `pr`",
                     "risk": "merging ships the change to the base branch", "auth": ""},
    "paused": {"title": "Agent work is paused",
               "why": "a human paused the run; only a human resumes it",
               "risk": "resuming lets agents pick up work again", "auth": "resume"},
    "blocked": {"title": "A story is Blocked",
                "why": "an agent could not continue; a human decides how to unblock it",
                "risk": "the story and the work that depends on it wait", "auth": ""},
    "dependency": {"title": "A story depends on work that cannot finish",
                   "why": "it depends on an abandoned, blocked or unknown story; a human re-scopes it",
                   "risk": "the story waits until its dependencies are fixed", "auth": ""},
    "invalid-status": {"title": "A story file was edited by hand",
                       "why": "its status is not one the CLI writes; a human fixes the file",
                       "risk": "the gate fails until it is fixed", "auth": ""},
    "budget": {"title": "A story reached its budget",
               "why": "raising a budget is a profile change, which is human-only",
               "risk": "raising it lets agents spend more on the story", "auth": "profile-set"},
    "session-limit": {"title": "The run reached its story limit",
                      "why": "the profile caps stories per run; a human starts the next run or raises the cap",
                      "risk": "more stories are handed out", "auth": ""},
    "post-deploy": {"title": "A release fails its post-deploy check",
                    "why": "rolling a release back is human-only; agents may only work on a hotfix",
                    "risk": "production runs a release whose smoke check fails until it is fixed or rolled back",
                    "auth": "release-rollback"},
    "release": {"title": "The work is ready to release",
                "why": "recording a release (what goes to production) is human-only",
                "risk": "recording a release marks this commit as released to production",
                "auth": "release-record"},
    "merge": {"title": "Done work is not merged yet",
              "why": "a human merges the verified commit into the base branch",
              "risk": "the release gate waits for the merge", "auth": ""},
    "enroll": {"title": "Nobody is enrolled in this repository",
               "why": "agents get no work until a human enrolls (the first enrollment must be a human's)",
               "risk": "enrolling makes you the approver of this repository", "auth": ""},
    # the first enrollment has no authorization to cite (nobody is enrolled to give one): it is checked
    # by the gate's enrollment and fingerprint checks (`human.problems`), as every other enrollment
    "request": {"title": "An agent needs a human-only action",
                "why": "", "risk": "", "auth": ""},
}
_COMMANDS = {
    "decision": "nu-sdlc decision list   then   nu-sdlc decision resolve <DC-id> \"<answer>\"",
    "manual-criterion": "nu-sdlc verify mark {subject} --ac <n>",
    "signoff": "nu-sdlc signoff {subject} --by <you>",
    "paused": "nu-sdlc resume",
    "pull-request": "review and merge the pull request of {subject} (or `nu-sdlc pr open {subject}`)",
    "blocked": "nu-sdlc decision list; then nu-sdlc transition {subject} <status>",
    "dependency": "nu-sdlc depends {subject} ...   (or re-scope the story)",
    "invalid-status": "nu-sdlc gate   (then fix nu-sdlc/stories/{subject}.md)",
    "budget": "nu-sdlc profile set budget.usd_per_story <USD>",
    "session-limit": "nu-sdlc next   (a new run), or nu-sdlc profile set max_stories_per_run <n>",
    "post-deploy": "nu-sdlc release rollback <tag>   (or let agents ship a hotfix)",
    "release": "nu-sdlc release record <tag>",
    "merge": "merge the verified commit of {subject} into the base branch",
    "enroll": "nu-sdlc human enroll --name <you>",
}


def _id(kind: str, subject: str, detail: str = "") -> str:
    return "HA-" + hashlib.sha256(f"{kind}|{subject}|{detail}".encode("utf-8")).hexdigest()[:10]


def project_name(root: Path) -> str:
    try:
        product = artifacts.load_config(root).get("product")
    except SystemExit:
        product = None
    return f"{product or Path(root).resolve().name} ({Path(root).resolve()})"


def _item(kind: str, subject: str, detail: str, *, scope: str = "", command: str = "", why: str = "",
          risk: str = "", auth: str | None = None, key: str = "") -> dict[str, Any]:
    k = KINDS[kind]
    return {"id": _id(kind, subject, key), "kind": kind, "subject": subject, "title": k["title"],
            "detail": detail, "why": why or k["why"], "risk": risk or k["risk"],
            "command": command or _COMMANDS.get(kind, "").format(subject=subject), "how": HOW,
            "auth": k["auth"] if auth is None else auth, "scope": scope}


def requests(root: Path) -> list[dict[str, Any]]:
    """Ad-hoc requests an agent raised (`attention request`), oldest first, without the withdrawn ones
    and the ones a later human authorization of the same action (and scope, when given) answers. An
    answer that does not check out is caught by `verify`, which the waiter runs on every request that
    stops being pending."""
    out: dict[str, dict[str, Any]] = {}
    at: dict[str, int] = {}
    events = memory.read_events(root)
    for i, e in enumerate(events):
        if e["stage"] != STAGE or e["agent"] != AGENT:
            continue
        if (m := _REQ.match(e["note"])):
            out[m["id"]] = {**_item("request", e.get("artifact_id") or "repo", m["why"], scope=m["scope"],
                                    command=m["command"], why=m["why"], auth=m["action"],
                                    risk=f"the agent's work that needs `{m['command']}` waits"),
                            "id": m["id"], "since": e["ts"]}
            at[m["id"]] = i
        elif (m := _WITHDRAW.match(e["note"])):
            out.pop(m["id"], None)
    for i, _, m in _auths(events):
        for rid, r in list(out.items()):
            if i > at[rid] and m["action"] == r["auth"] and (not r["scope"] or m["scope"] == r["scope"]):
                out.pop(rid)
    return list(out.values())


def pending(root: Path) -> list[dict[str, Any]]:
    """Every request for a human that the repository's state shows right now, deduplicated. A read."""
    from . import cli, loop, release, status        # these import widely; keep the module light
    root = Path(root)
    items: list[dict[str, Any]] = []
    if (stop := cli.no_human_yet(root)) is not None:
        items.append(_item("enroll", "repo", stop["reason"]))
    f = loop._facts(root)
    reviews = status.reviews_by_story(root)
    cfg = f["cfg"]
    for s, reasons in loop._rows(root, f, f["live"], every_reason=True):
        unsigned = (s.status == "Verified" and (s.tier or cfg["tier_default"]) in cfg["operator_signoff_for"]
                    and not any(r.signoffs() for r in reviews.get(s.id, [])))
        if unsigned:
            items.append(_item("signoff", s.id, f"{s.id} is Verified and hard-gate", scope=s.id))
        if s.fields.get("PR"):
            items.append(_item("pull-request", s.id, f"pull request {s.fields.get('PR')}"))
        for r in reasons:
            if not r["human"] or r["kind"] == "decision":
                continue                                   # decisions are listed one per decision below
            kind = r["kind"] if r["kind"] in KINDS else "blocked"
            scope = s.id if kind == "signoff" else ""
            if kind == "manual-criterion":
                for n in re.findall(r"\d+", r["detail"].split("pending")[0]):
                    items.append(_item(kind, s.id, r["detail"], scope=f"{s.id}#AC{n}",
                                       command=f"nu-sdlc verify mark {s.id} --ac {n}", key=n))
                continue
            items.append(_item(kind, s.id if kind not in ("paused", "session-limit", "post-deploy") else "repo",
                               r["detail"], scope=scope))
    for d in decisions.load(root):
        if d["status"] == "open":
            items.append({**_item("decision", d["story"], d["question"], scope=d["id"], key=d["id"],
                                  command=f"nu-sdlc decision resolve {d['id']} \"<answer>\"   "
                                          f"(options: {' | '.join(d['options']) or 'free text'})"),
                          "options": list(d["options"])})
    stories = [s for s in artifacts.load_all(root, "story")]
    for sid in status.unmerged_done(root, [s for s in stories if s.status == "Done"]):
        items.append(_item("merge", sid, f"{sid} is Done; its verified commit is not on the base branch"))
    if stories and status.completion(root) == status.RELEASE_READY:
        _, tip = release.base_tip(root)
        items.append(_item("release", "repo", f"the base branch tip {str(tip)[:12]} passed the release gate",
                           key=str(tip)))
    items.extend(requests(root))
    seen, out = set(), []
    for it in items:
        if it["id"] not in seen:
            seen.add(it["id"])
            out.append(it)
    return out


def request(root: Path, command: str, *, why: str, subject: str | None = None, scope: str = "") -> dict[str, Any]:
    """An agent asks the human for a human-only command that the state does not already show (for one
    the guard refused, say). The command must be one of `human.HUMAN_ONLY`; the request is recorded
    under the reserved name, so `nu-sdlc log` cannot write or withdraw one."""
    words = " ".join(str(command).split())
    if words.startswith("nu-sdlc "):
        words = words[len("nu-sdlc "):]
    hit = next((h for h in sorted(human.HUMAN_ONLY, key=len, reverse=True) if words == h or words.startswith(h + " ")), None)
    if hit is None:
        raise SystemExit(f"`{command}` is not a human-only command; an agent runs it itself "
                         f"(human-only: {', '.join(human.HUMAN_ONLY)})")
    base = hit.split(" --")[0]
    action = next((a for a, w in human.ACTIONS.items() if w == base or w.startswith(base + " ")), base.replace(" ", "-"))
    action = {"human enroll": "enroll", "human audit": "audit", "human keychain": "keychain",
              "install": "install"}.get(base, action)
    clean = " ".join(why.split())[:300] or "an agent needs it to continue"
    if subject:
        artifacts.find(root, subject)                   # an unknown id is refused before anything is written
    rid = _id("request", subject or "repo", words)
    if any(r["id"] == rid for r in requests(root)):
        return {"id": rid, "already": True}
    memory.log_event(root, STAGE, AGENT, subject, "info",
                     note=f"request id={rid} action={action} scope={scope.replace(' ', '_')} "
                          f"command=nu-sdlc {words} why={clean}")
    return {"id": rid, "action": action, "command": f"nu-sdlc {words}", "why": clean}


def withdraw(root: Path, rid: str) -> dict[str, Any]:
    """Withdraw an ad-hoc request (the agent no longer needs it). It grants nothing: the human-only
    command it asked for is still not done."""
    if not any(r["id"] == rid for r in requests(root)):
        raise SystemExit(f"no open request {rid}; `nu-sdlc attention list` shows them")
    memory.log_event(root, STAGE, AGENT, None, "info", note=f"withdraw id={rid}")
    return {"id": rid, "withdrawn": True}


# ---------- verification: was it really answered by a human? ----------

def _auths(events: list[dict]) -> list[tuple[int, dict, re.Match]]:
    return [(i, e, m) for i, e in enumerate(events)
            if e["stage"] == human.STAGE and e["agent"] == human.AGENT and (m := human._AUTH_NOTE.match(e["note"]))]


def verify(root: Path, item: dict[str, Any], since: int) -> dict[str, Any]:
    """Was `item` answered by a human after event number `since`? `verified` only when it is no longer
    pending and, for a request that ends in an authorization, a new authorization of that action (and
    scope) by an enrolled human is on record, cited by its effect, and the ledger has no human-record
    or chain problem. Never true for an authorization written before the wait began."""
    root = Path(root)
    out: dict[str, Any] = {"id": item["id"], "verified": False, "checkpoint": False, "mac_checked": False}
    if any(p["id"] == item["id"] for p in pending(root)):
        out["reason"] = "still pending"
        return out
    chain = memory.chain_report(root)["problems"]
    probs = human.problems(root)
    if chain or probs:
        out["reason"] = "the ledger has problems: " + "; ".join((chain + probs)[:3])
        return out
    action = item.get("auth") or ""
    if not action:
        out.update(verified=True, how="no longer pending (this request ends in no authorization record)")
        return out
    events = memory.read_events(root)
    enrolled = human.enrolled(root)
    effects = {nonce: (where, a, scope) for where, a, scope, nonce, _ in human._effects(root, events) if nonce}
    for i, e, m in reversed(_auths(events)):
        if i < since or m["action"] != action:
            continue
        if item.get("scope") and m["scope"] != item["scope"]:
            continue
        if enrolled and m["by"] not in enrolled:
            out["reason"] = f"authorization {m['nonce']} is by {m['by']}, who is not enrolled here"
            return out
        if action not in ("enroll", "audit", "keychain", "install") and m["nonce"] not in effects:
            out["reason"] = f"authorization {m['nonce']} is cited by no effect record"
            continue
        if action not in ("enroll", "audit", "keychain", "install") and (
                why := human.cited_problem(root, m["nonce"], action, m["scope"])):
            out["reason"] = why
            return out
        if not human.keyed_checked(root, m["nonce"]):
            out["reason"] = (f"authorization {m['nonce']} lies outside the keyed checkpoint the human's last "
                             "authorization saved (a record appended afterwards, e.g. by a script): run `nu-sdlc human audit`")
            return out
        out.update(verified=True, how=f"{action} {m['scope']} authorized by {m['by']} at {e['ts']}",
                   nonce=m["nonce"], by=m["by"], checkpoint=True)
        return out
    if item["kind"] == "decision":
        d = next((d for d in decisions.load(root) if d["id"] == item.get("scope")), None)
        if d and d.get("basis"):
            out["reason"] = f"answered by an agent ({d.get('answered_by')}) with a basis, not by a human"
            return out
    out["reason"] = (f"no longer pending, but no {action} authorization written after the wait began "
                     "(an older approval does not count)")
    return out


# ---------- notification ----------

def _osa_quote(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def message(item: dict[str, Any], project: str) -> str:
    return (f"Project: {project}\nTask: {item['subject']} ({item['kind']})\n{item['detail']}\n\n"
            f"Why you: {item['why']}.\nAction: {item['command']}\nConsequence: {item['risk']}.\n"
            f"How: {item['how']}.\nRequest {item['id']}. This window only tells you; it approves nothing.")


def channel(env: "Mapping[str, str] | None" = None) -> str:
    env = os.environ if env is None else env
    want = (env.get(CHANNEL_ENV) or "auto").strip().lower()
    if want != "auto":
        return want
    if env.get(COMMAND_ENV):
        return "command"
    if sys.platform == "darwin" and shutil.which("osascript"):
        return "macos"
    if shutil.which("notify-send") and (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        return "linux"
    return "stderr"


def notify(item: dict[str, Any], project: str, *, via: str | None = None, reminder: int = 0,
           run: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    """Show one notification. Returns {"channel", "ok", "error"}; never raises: a failed notification
    leaves the request pending, and the caller reports it."""
    via = via or channel()
    title = f"nu-sdlc: {item['title']}" + (f" (reminder {reminder})" if reminder else "")
    body = f"{project.split(' (')[0]} - {item['subject']}: {item['command']}"
    res: dict[str, Any] = {"channel": via, "ok": False, "error": ""}
    try:
        if via == "off":
            res["error"] = f"notifications are off ({CHANNEL_ENV}=off)"
        elif via == "macos":
            script = (f"display notification {_osa_quote(body[:240])} with title {_osa_quote(title)} "
                      f"subtitle {_osa_quote(item['why'][:120])} sound name \"Glass\"")
            p = run(["osascript", "-e", script], capture_output=True, text=True, timeout=15)
            res.update(ok=p.returncode == 0, error=(p.stderr or "").strip()[:200])
        elif via == "linux":
            p = run(["notify-send", "-u", "critical", "-a", "nu-sdlc", title, message(item, project)],
                    capture_output=True, text=True, timeout=15)
            res.update(ok=p.returncode == 0, error=(p.stderr or "").strip()[:200])
        elif via == "command":
            cmd = os.environ.get(COMMAND_ENV, "")
            if not cmd:
                res["error"] = f"{CHANNEL_ENV}=command needs {COMMAND_ENV}"
            else:
                p = run([cmd], input=json.dumps({**item, "project": project, "title": title,
                                                 "message": message(item, project)}),
                        capture_output=True, text=True, timeout=30)
                res.update(ok=p.returncode == 0, error=(p.stderr or f"exit {p.returncode}").strip()[:200]
                           if p.returncode else "")
        else:
            sys.stderr.write(f"\a\n=== {title} ===\n{message(item, project)}\n")
            sys.stderr.flush()
            res.update(channel="stderr", ok=True)
    except (OSError, subprocess.SubprocessError) as e:
        res["error"] = f"{type(e).__name__}: {e}"[:200]
    return res


APPROVE = "Approve & Execute"
LATER = "Remind Me Later"
DECLINE = "Decline"
OPEN = "Open in Terminal"
TOKEN_TTL = 900                          # a token unused this many seconds after its click is stale
_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TOKEN = re.compile(r"^[0-9a-f]{32}$")
_DECLINED = re.compile(r"^declined id=(?P<id>HA-[0-9a-f]{10}) fp=(?P<fp>[0-9a-f]{16}) by=(?P<by>\S+)$")


def approval_argv(item: dict[str, Any], answer: str | None = None) -> list[str] | None:
    """The exact human-only command (after `nu-sdlc`) that answers `item`, as an argument list, or None
    when it needs more than one value a dialog can ask for (a budget, a rollback tag): those open a
    terminal that shows the command instead. `answer` is the decision's answer, the enrolling name or
    the release tag. Every value stays one argument: nothing reaches a shell unquoted."""
    import shlex
    kind, subject, scope = item["kind"], item["subject"], item.get("scope") or ""
    if kind == "decision" and answer:
        return ["decision", "resolve", scope, answer]
    if kind == "signoff":
        return ["signoff", subject]
    if kind == "manual-criterion" and (m := re.search(r"#AC(\d+)$", scope)):
        return ["verify", "mark", subject, "--ac", m.group(1)]
    if kind == "paused":
        return ["resume"]
    if kind == "enroll" and answer and human._NAME.fullmatch(answer):
        return ["human", "enroll", "--name", answer]
    if kind == "release" and answer and _TAG.fullmatch(answer):
        return ["release", "record", "--tag", answer]
    if kind == "request":
        try:
            words = shlex.split(item["command"])
        except ValueError:
            return None
        if words[:1] == ["nu-sdlc"]:
            words = words[1:]
        text = " ".join(words)
        if not any(text == h or text.startswith(h + " ") for h in human.HUMAN_ONLY):
            return None                       # only ever a human-only command: a request was checked when made
        return words
    return None


def runnable(item: dict[str, Any]) -> bool:
    """Whether Approve & Execute can run this request's command (with a value asked for, if any)."""
    return approval_argv(item, "x") is not None


def _needs_value(item: dict[str, Any]) -> bool:
    return item["kind"] in ("decision", "enroll", "release")


def options(item: dict[str, Any]) -> list[tuple[str, str]]:
    """A decision's options, each with its consequence; [] for a free-text decision or another kind."""
    if item["kind"] != "decision":
        return []
    return [(o, f"{item['subject']} continues with \"{o}\"; the answer is recorded as yours "
                "and steers what is built") for o in item.get("options") or []]


def _ask_value(item: dict[str, Any], *, run: Callable[..., Any] = subprocess.run) -> str | None:
    """Ask, in a second native window, for the value the command needs: one of the decision's options
    (each shown with its consequence), a free answer, the name to enroll, the release tag. None when
    the human cancels."""
    opts = options(item)
    if opts:
        rows = [f"{o}  \u2192  {why}" for o, why in opts]
        script = (f"choose from list {{{', '.join(_osa_quote(r) for r in rows)}}} with title "
                  f"{_osa_quote('nu-sdlc: ' + item['title'])} with prompt "
                  f"{_osa_quote(item['detail'][:300] + chr(10) + 'Pick the answer to approve:')} "
                  f"OK button name \"Approve & Execute\"")
    else:
        prompt = {"decision": item["detail"][:300], "enroll": "Your name for this repository (letters, digits, . _ -)",
                  "release": "The release tag (e.g. v1.4.0)"}[item["kind"]]
        default = os.environ.get("USER", "") if item["kind"] == "enroll" else ""
        script = (f"text returned of (display dialog {_osa_quote(prompt)} default answer {_osa_quote(default)} "
                  f"with title {_osa_quote('nu-sdlc: ' + item['title'])} buttons {{\"Cancel\", \"Approve & Execute\"}} "
                  f"default button \"Approve & Execute\")")
    try:
        p = run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    value = (p.stdout or "").strip()
    if p.returncode != 0 or not value or value == "false":
        return None
    return value.split("  \u2192  ")[0] if opts else value


# ---------- approval tokens: one click, one request, one execution ----------

def _dir() -> Path:
    d = log_path().parent / "approve"
    d.mkdir(parents=True, exist_ok=True)
    d.chmod(0o700)
    return d


def fingerprint(root: Path, item: dict[str, Any], argv: list[str] | None) -> str:
    """What the human was shown and what will run, bound together: the request, its project, the exact
    command. Any change between the popup and the execution changes it."""
    keep = {k: item.get(k) for k in ("id", "kind", "subject", "scope", "command", "auth", "detail", "options")}
    return hashlib.sha256(json.dumps({**keep, "root": str(Path(root).resolve()), "argv": argv},
                                     sort_keys=True).encode("utf-8")).hexdigest()


def _inflight(rid: str) -> Path:
    return _dir() / f"{rid}.inflight"


def in_flight(rid: str, now: float | None = None) -> bool:
    """An execution of this request was started and has not finished (nor gone stale)."""
    p = _inflight(rid)
    try:
        age = (time.time() if now is None else now) - p.stat().st_mtime
    except OSError:
        return False
    return age < TOKEN_TTL


def issue(root: Path, item: dict[str, Any], answer: str | None = None) -> dict[str, Any]:
    """A single-use token for executing `item`'s command, after the human's click. Refuses a second one
    while the first runs (a double click), and a request that is no longer pending or whose command needs
    a value it was not given. The token file is private (0600, in a 0700 folder) and names everything
    the execution must still find unchanged."""
    root = Path(root).resolve()
    argv = approval_argv(item, answer)
    if argv is None:
        raise SystemExit(f"{item['id']}: there is no command to run without more input; `{item['command']}`")
    if not any(p["id"] == item["id"] for p in pending(root)):
        raise SystemExit(f"{item['id']} is no longer pending (answered, withdrawn or changed)")
    lock = _inflight(item["id"])
    if in_flight(item["id"]):
        raise SystemExit(f"{item['id']}: an approval of it is already in progress (a second click is ignored)")
    lock.unlink(missing_ok=True)                   # a stale one
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise SystemExit(f"{item['id']}: an approval of it is already in progress (a second click is ignored)") from None
    token = os.urandom(16).hex()
    os.write(fd, token.encode())
    os.close(fd)
    rec = {"token": token, "id": item["id"], "root": str(root), "argv": argv, "item": item,
           "fingerprint": fingerprint(root, item, argv), "issued": time.time(),
           "since": len(memory.read_events(root))}
    p = _dir() / f"{token}.json"
    fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(rec, fh)
    _log({"event": "token-issued", "id": item["id"], "token": token[:8], "argv": argv})
    return rec


def _result(token: str, row: dict[str, Any]) -> None:
    p = _dir() / f"{token}.result.json"
    fd = os.open(p, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"ts": human.now(), **row}, fh)


def results(tokens: list[str]) -> dict[str, dict[str, Any]]:
    out = {}
    for t in tokens:
        try:
            out[t] = json.loads((_dir() / f"{t}.result.json").read_text())
        except (OSError, ValueError):
            pass
    return out


def execute(root: Path, token: str, *, out=print, run_cli: Callable[[list[str]], int] | None = None,
            now: Callable[[], float] = time.time) -> int:
    """Run the command a click approved, in the human's terminal, once. Before anything runs: the token
    is consumed (a second use, a replay, is refused), it is fresh, it belongs to this project, the request
    is still pending, and request and command are byte for byte what the popup showed (the fingerprint).
    The command itself asks for Touch ID or the passphrase; the result is then verified like the waiter
    does and shown here. 0 approved and verified; 1 not approved; 2 refused before anything ran."""
    root = Path(root).resolve()
    if not _TOKEN.fullmatch(token or ""):
        out("refused: not an approval token")
        return 2
    src, used = _dir() / f"{token}.json", _dir() / f"{token}.used.json"
    try:
        os.rename(src, used)                     # atomic: only one execution can ever take it
    except OSError:
        out("refused: this approval was already used or does not exist (a second click or a replay)")
        return 2
    rec = json.loads(used.read_text())
    rid = rec["id"]

    def done(code: int, row: dict[str, Any]) -> int:
        _result(token, {"id": rid, "code": code, **row})
        _inflight(rid).unlink(missing_ok=True)
        _log({"event": "executed", "id": rid, "token": token[:8], "code": code, **row})
        return code

    if now() - rec["issued"] > TOKEN_TTL:
        out(f"refused: this approval is stale (issued over {TOKEN_TTL // 60} min ago); click again in a new popup")
        return done(2, {"refused": "stale"})
    if rec["root"] != str(root):
        out(f"refused: this approval belongs to {rec['root']}, not {root}")
        return done(2, {"refused": "other project"})
    item = next((p for p in pending(root) if p["id"] == rid), None)
    if item is None:
        out(f"refused: {rid} is no longer pending; nothing to approve")
        return done(2, {"refused": "not pending"})
    value = rec["argv"][-1] if _needs_value(item) else None
    if fingerprint(root, item, rec["argv"]) != rec["fingerprint"] or approval_argv(item, value) != rec["argv"]:
        out("refused: the request or its command changed since the popup showed it; a new popup will show it again")
        return done(2, {"refused": "changed"})
    cmd = "nu-sdlc " + " ".join(rec["argv"])
    out(f"\n=== nu-sdlc approval centre: {item['title']} ===\nProject:     {project_name(root)}\n"
        f"Task:        {item['subject']} ({item['kind']})\n{item['detail']}\nOperation:   {cmd}\n"
        f"Consequence: {item['risk']}.\nRequest:     {rid}\n\nThe click did not approve anything. Next, the command "
        "asks for Touch ID or your passphrase: read its prompt, and cancel if it is not what you expect.\n")
    run_cli = run_cli or (lambda argv: __import__("nu_sdlc.cli", fromlist=["main"]).main(argv))
    try:
        rc = run_cli(["--root", str(root), *rec["argv"]])
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
        if not isinstance(e.code, int) and e.code:
            out(str(e.code))
    except KeyboardInterrupt:
        rc = 130
    v = verify(root, item, rec["since"])
    if v["verified"]:
        out(f"\n\u2705 Approved and verified: {v['how']}. The waiting workflow resumes.")
        return done(0, {"verified": True, "how": v["how"], "nonce": v.get("nonce")})
    out(f"\n\u274c Not approved ({'cancelled' if rc in (1, 130) else f'exit {rc}'}): {v.get('reason')}. "
        "The request stays pending; the workflow stays paused.")
    return done(1, {"verified": False, "rc": rc, "reason": v.get("reason")})


def decline(root: Path, item: dict[str, Any], *, by: str = "popup") -> dict[str, Any]:
    """Record the human's rejection of a request, bound to what they were shown: a ledger record under the
    reserved name (`nu-sdlc log` cannot write one), never a human authorization. The state it waits on is
    unchanged, so the dependent work stays blocked; later waiters stop reminding about it."""
    root = Path(root)
    if not any(p["id"] == item["id"] for p in pending(root)):
        raise SystemExit(f"{item['id']} is no longer pending")
    fp = fingerprint(root, item, None)[:16]
    memory.log_event(root, STAGE, AGENT, item["subject"] if item["subject"] != "repo" else None, "deferred",
                     note=f"declined id={item['id']} fp={fp} by={by}")
    _inflight(item["id"]).unlink(missing_ok=True)
    _log({"event": "declined", "id": item["id"], "fp": fp, "by": by})
    return {"id": item["id"], "declined": True, "fp": fp}


def declined(root: Path) -> dict[str, str]:
    """{request id: fingerprint prefix} of the rejections on record. A rejection holds while the request
    is unchanged: a changed request (another fingerprint) is a new question and notifies again."""
    out: dict[str, str] = {}
    for e in memory.read_events(root, stage=STAGE, agent=AGENT):
        if (m := _DECLINED.match(e["note"])):
            out[m["id"]] = m["fp"]
    return out


def terminal_argv(script: Path) -> list[str] | None:
    """How to open a terminal window that runs `script`: macOS Terminal, else the first Linux terminal."""
    if sys.platform == "darwin":
        return ["open", "-a", "Terminal", str(script)]
    for exe, pre in (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--"]), ("konsole", ["-e"]),
                     ("xterm", ["-e"])):
        if shutil.which(exe):
            return [exe, *pre, "sh", str(script)]
    return None


def launch_approval(item: dict[str, Any], root: Path, *, answer: str | None = None,
                    run: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    """After Approve & Execute: issue a single-use token bound to this request and open a terminal window
    that runs `nu-sdlc attention execute <token>`, which re-checks everything and then runs the exact
    command (asking for Touch ID or the passphrase). A request with no runnable command opens a window
    that shows it. The click approves nothing."""
    import shlex
    root = Path(root).resolve()
    pkg = str(Path(__file__).resolve().parents[1])
    if approval_argv(item, answer) is not None:
        try:
            rec = issue(root, item, answer)
        except SystemExit as e:
            return {"opened": False, "error": str(e), "argv": None}
        body = (f"env PYTHONPATH={shlex.quote(pkg)} {shlex.quote(sys.executable)} -m nu_sdlc --root "
                f"{shlex.quote(str(root))} attention execute {rec['token']}\n"
                "printf '\\nPress Return to close this window. '; read _\n")
        token, argv = rec["token"], rec["argv"]
    else:
        body = (f"echo {shlex.quote('nu-sdlc request ' + item['id'] + ': ' + item['title'])}\n"
                f"echo {shlex.quote('Run this yourself, here: ' + item['command'])}\n")
        token, argv = None, None
    try:
        import tempfile
        fd, name = tempfile.mkstemp(prefix=item["id"] + "-", suffix=".command", dir=_dir())
        with os.fdopen(fd, "w") as fh:
            fh.write(f"#!/bin/sh\ncd {shlex.quote(str(root))} || exit 1\nrm -f \"$0\"\n{body}")
        os.chmod(name, 0o700)
        cmd = terminal_argv(Path(name))
        if cmd is None:
            return {"opened": False, "error": "no terminal to open; run `nu-sdlc attention centre`",
                    "argv": argv, "token": token}
        p = run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return {"opened": False, "error": f"{type(e).__name__}: {e}"[:200], "argv": argv, "token": token}
    return {"opened": p.returncode == 0, "error": (p.stderr or "").strip()[:200], "argv": argv, "token": token}


def open_dialog(item: dict[str, Any], project: str, *, give_up: int = 600) -> subprocess.Popen | None:
    """The approval popup, in its own process so the waiter keeps polling: Approve & Execute (or Open in
    Terminal where the command needs more than a popup can ask), Remind Me Later, Decline. macOS: a native
    dialog; Linux: zenity when present. None where there is no GUI (the terminal centre remains)."""
    third = APPROVE if runnable(item) else OPEN
    text = message(item, project)
    if opts := options(item):
        text += "\n\nOptions:\n" + "\n".join(f"\u2022 {o}: {why}" for o, why in opts)
    if sys.platform == "darwin" and shutil.which("osascript") and channel() == "macos":
        script = (f"display dialog {_osa_quote(text[:1900])} with title "
                  f"{_osa_quote('nu-sdlc approval centre: ' + item['title'])} buttons {{\"{DECLINE}\", \"{LATER}\", "
                  f"{_osa_quote(third)}}} default button \"{LATER}\" cancel button \"{LATER}\" with icon caution "
                  f"giving up after {int(give_up)}")
        argv = ["osascript", "-e", script]
    elif sys.platform.startswith("linux") and shutil.which("zenity") and channel() == "linux":
        argv = ["zenity", "--question", "--title", f"nu-sdlc approval centre: {item['title']}", "--text", text[:1900],
                "--ok-label", third, "--cancel-label", LATER, "--extra-button", DECLINE, "--no-wrap"]
    else:
        return None
    try:
        return subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None


def dialog_answer(proc: subprocess.Popen | None) -> str | None:
    """"approve", "open", "decline", "later", or None while it is open (or there is none). Closing the
    window, a timeout or anything unreadable is "later": nothing runs and nothing is declined."""
    if proc is None or proc.poll() is None:
        return None
    out = (proc.stdout.read() if proc.stdout else "") or ""
    if proc.args and proc.args[0] == "zenity":
        if proc.returncode == 0:
            return "approve" if APPROVE in " ".join(proc.args) else "open"
        return "decline" if DECLINE in out else "later"
    for button, answer in ((DECLINE, "decline"), (APPROVE, "approve"), (OPEN, "open")):
        if f"button returned:{button}" in out:
            return answer
    return "later"


def log_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "nu-sdlc" / "attention.jsonl"


def _log(row: dict[str, Any]) -> None:
    """The notification history, outside every repository (it is not evidence of anything)."""
    try:
        p = log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": human.now(), **row}, sort_keys=True) + "\n")
    except OSError:
        pass


def announce(title: str, text: str, *, run: Callable[..., Any] = subprocess.run) -> None:
    """Show an outcome (approved, not approved, declined) as a notification; best effort."""
    try:
        if sys.platform == "darwin" and shutil.which("osascript") and channel() == "macos":
            run(["osascript", "-e", f"display notification {_osa_quote(text[:240])} with title {_osa_quote(title)} "
                                    "sound name \"Glass\""], capture_output=True, timeout=15)
        elif shutil.which("notify-send") and channel() == "linux":
            run(["notify-send", "-a", "nu-sdlc", title, text], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------- the waiter ----------

def wait(root: Path, ids: list[str] | None = None, *, timeout: float = 86400, remind: float = 300,
         max_remind: float = 3600, poll: float = 5, dialog: bool = False, via: str | None = None,
         out=print, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
         notifier: Callable[..., dict] | None = None, dialogs: Callable[..., Any] | None = None,
         approver: Callable[..., dict] | None = None, asker: Callable[..., str | None] | None = None,
         decliner: Callable[..., dict] | None = None, announcer: Callable[..., None] | None = None) -> int:
    """Notify the human of each request, remind them with backoff, and return only when every request
    is answered and verified (EXIT_OK), or on a fail-safe stop: timeout (EXIT_TIMEOUT, or
    EXIT_NOT_NOTIFIED when no notification was ever delivered), a decline (EXIT_DECLINED, recorded) or a
    request answered without a verified human authorization (EXIT_UNVERIFIED). Requests stay pending on
    every stop but the first. Requests the human declined (and that have not changed since) are left out
    unless named in `ids`."""
    root = Path(root)
    notifier = notifier or notify
    dialogs = dialogs or open_dialog
    approver = approver or launch_approval
    asker = asker or _ask_value
    decliner = decliner or decline
    announcer = announcer or announce
    project = project_name(root)
    now_pending = {p["id"]: p for p in pending(root)}
    if ids:
        unknown = [i for i in ids if i not in now_pending]
        if unknown:
            raise SystemExit(f"not pending: {', '.join(unknown)}; `nu-sdlc attention list` shows what waits")
        targets = {i: now_pending[i] for i in ids}
    else:
        rejected = declined(root)
        targets = {i: p for i, p in now_pending.items()
                   if rejected.get(i) != fingerprint(root, p, None)[:16]}
    if not targets:
        out(json.dumps({"result": "nothing-pending"}))
        return EXIT_OK
    since = len(memory.read_events(root))           # an authorization must come after this point
    start = clock()
    delivered = {i: False for i in targets}
    procs: dict[str, Any] = {}
    tokens: dict[str, str] = {}                     # request id -> the token of its running execution
    reminders, gap, next_at = 0, remind, start
    done: dict[str, dict[str, Any]] = {}

    def send() -> None:
        for i, it in targets.items():
            if i in done:
                continue
            r = notifier(it, project, via=via, reminder=reminders)
            delivered[i] |= bool(r.get("ok"))
            _log({"event": "notify", "id": i, "kind": it["kind"], "subject": it["subject"], "project": project, **r})
            if r.get("ok"):
                out(json.dumps({"event": "notified", "id": i, "channel": r["channel"], "reminder": reminders}))
            else:
                out(json.dumps({"event": "notify-failed", "id": i, "channel": r["channel"], "error": r["error"],
                                "pending": True}))
            if dialog and i not in procs and i not in tokens:
                procs[i] = dialogs(it, project)

    while True:
        if clock() >= next_at:
            send()
            reminders += 1
            next_at = clock() + gap
            gap = min(gap * 2, max_remind)
        for i, it in targets.items():
            if i in done:
                continue
            answer = dialog_answer(procs.get(i))
            if answer is not None:
                procs.pop(i, None)
            if answer == "decline":
                rec = decliner(root, it)
                announcer("nu-sdlc: declined", f"{it['title']} ({it['subject']}): declined and recorded; nothing was "
                                               "approved and the dependent work stays paused.")
                out(json.dumps({"result": "declined", "id": i, "pending": True, "recorded": rec,
                                "note": "declining approves nothing; the request stays pending and the work blocked"}))
                return EXIT_DECLINED
            if answer in ("approve", "open"):
                if i in tokens and in_flight(i):
                    out(json.dumps({"event": "duplicate-click", "id": i, "note": "an approval is already in progress"}))
                else:
                    value = asker(it) if answer == "approve" and _needs_value(it) else None
                    if answer == "approve" and _needs_value(it) and value is None:
                        res: dict[str, Any] = {"opened": False, "error": "cancelled in the popup"}
                    else:
                        cur = next((p for p in pending(root) if p["id"] == i), None)
                        if cur is None or fingerprint(root, cur, None) != fingerprint(root, it, None):
                            res = {"opened": False, "error": "the request changed or was answered since the popup "
                                                             "showed it; a new popup follows"}
                            if cur is not None:
                                targets[i] = cur
                        else:
                            res = approver(it, root, answer=value)
                    if res.get("token"):
                        tokens[i] = res["token"]
                    _log({"event": "approve-clicked" if answer == "approve" else "open-clicked", "id": i,
                          **{k: v for k, v in res.items() if k != "token"}})
                    out(json.dumps({"event": "terminal-opened" if res.get("opened") else "terminal-not-opened",
                                    "id": i, **{k: v for k, v in res.items() if k != "token"},
                                    "note": "the click approves nothing: the command in that window asks for "
                                            "Touch ID or the passphrase, and this waiter verifies the record"}))
                    if not res.get("opened"):
                        procs[i] = dialogs(it, project) if dialog else None
            if i in tokens and (r := results([tokens[i]]).get(tokens[i])) and r.get("code") != 0:
                tokens.pop(i)                       # that execution ended without an approval: click again
                announcer("nu-sdlc: not approved", f"{it['title']} ({it['subject']}): "
                                                   f"{r.get('reason') or r.get('refused') or 'cancelled'}; still pending.")
                out(json.dumps({"event": "not-approved", "id": i, **r, "pending": True}))
                if dialog:
                    procs[i] = dialogs(it, project)
            if any(p["id"] == i for p in pending(root)):
                continue
            v = verify(root, it, since)
            _log({"event": "answered", **v})
            if not v["verified"]:
                announcer("nu-sdlc: NOT verified", f"{it['title']}: {v.get('reason')}. Do not resume.")
                out(json.dumps({"result": "unverified", **v,
                                "note": "the request is no longer pending, but no verified human authorization "
                                        "answers it: do not resume; run `nu-sdlc gate` and `nu-sdlc human audit`"}))
                return EXIT_UNVERIFIED
            done[i] = v
            announcer("nu-sdlc: approved and verified", f"{it['title']} ({it['subject']}): {v['how']}. The workflow resumes.")
            out(json.dumps({"event": "verified", **v}))
        if len(done) == len(targets):
            out(json.dumps({"result": "verified", "requests": list(done.values())}))
            return EXIT_OK
        if clock() - start >= timeout:
            left = [i for i in targets if i not in done]
            code = EXIT_TIMEOUT if all(delivered[i] for i in left) else EXIT_NOT_NOTIFIED
            out(json.dumps({"result": "timeout" if code == EXIT_TIMEOUT else "not-notified", "pending": left,
                            "note": "still pending; nothing was approved"}))
            return code
        sleep(poll)


# ---------- the terminal centre: the fallback without a GUI ----------

def centre(root: Path, *, inp: Callable[[str], str] = input, out=print, executor=None) -> int:
    """The approval centre in a terminal: every pending request with Approve & Execute, Remind Me Later
    and Decline, the same tokens and checks as the popup. Needs a terminal (the human's)."""
    root = Path(root)
    executor = executor or (lambda tok: execute(root, tok, out=out))
    while True:
        items = pending(root)
        if not items:
            out("nothing waits for a human")
            return 0
        out(f"\nnu-sdlc approval centre - {project_name(root)}")
        for n, it in enumerate(items, 1):
            out(f"  {n}. [{it['kind']}] {it['subject']}: {it['title']}  ({it['id']})")
        pick = inp("Number to open, or q to quit: ").strip().lower()
        if pick in ("q", ""):
            return 0
        if not pick.isdigit() or not 1 <= int(pick) <= len(items):
            continue
        it = items[int(pick) - 1]
        out("\n" + message(it, project_name(root)))
        opts = options(it)
        for n, (o, why) in enumerate(opts, 1):
            out(f"  option {n}: {o} -> {why}")
        act = inp(f"[a] {APPROVE}   [l] {LATER}   [d] {DECLINE}: ").strip().lower()
        if act == "d":
            out(json.dumps(decline(root, it, by="centre")))
        elif act == "a":
            value = None
            if opts:
                k = inp("Option number to approve: ").strip()
                value = opts[int(k) - 1][0] if k.isdigit() and 1 <= int(k) <= len(opts) else None
            elif _needs_value(it):
                value = inp({"decision": "Your answer: ", "enroll": "Your name: ", "release": "Release tag: "}[it["kind"]]).strip()
            if approval_argv(it, value) is None:
                out(f"nothing to run without more input; run it yourself: {it['command']}")
                continue
            try:
                rec = issue(root, it, value)
            except SystemExit as e:
                out(str(e))
                continue
            executor(rec["token"])
