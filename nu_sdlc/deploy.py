"""Post-deploy evidence (readiness D3): what `nu-sdlc release smoke` runs and records after a human
deployed a recorded release, and how `release state` reads it per environment class.

nu-sdlc deploys and reverts nothing. After a human deploys, `release smoke --tag <v> --env <name>`:

- refuses a name the human-set `release.environments` (name -> local-sim | test | staging |
  production) does not list. With no map, every name is accepted as `unclassified`, which is
  never verified evidence and never production;
- runs `release.smoke` (its exit status is the result), `release.health` when set (recorded apart
  as `health=`), and `release.version_probe` when set: it prints the deployed commit, and optionally
  `sha256:<hex>`, the sha256 of the release's SBOM as the deployment carries it (format below). A commit other than
  the release's fails the record as `wrong-commit`; a digest other than the SBOM on record for the
  tag fails it as `wrong-artifact`;
- logs one event under the reserved name (which `nu-sdlc log` refuses), parsed by a strict regex:

    post-deploy smoke <ok|failed> <tag> env=<name> class=<class> commit=<sha> deployed=<sha|->
      artifact=<sha256:hex|unverified|missing|-> health=<ok|failed|-> reason=<word|-> smoke_sha256=<hex>
      started=<utc> invoker=<name|->[ tail=<at most 240 chars, failures only>]

  `smoke_sha256` is the sha256 of the smoke command's text, not the text. `invoker` is the `USER`
  environment variable: a label, not an identity (any process sets it). The event's `ts` is when
  the checks finished.

A deployment is verified in an environment when its latest record is for the base tip, younger than
`release.max_age_hours` (default 24), passed, its health did not fail, the environment is classified
as it was when the check ran, and the version probe saw the release's commit. Notes from before
this format still parse (class `unclassified`, nothing probed), so they never verify.

The probe's output is read strictly: exactly one full commit (40 or 64 lower-case hex), then at most
one `sha256:<64 hex>`, separated by white space, and nothing else. Anything else (an abbreviated or
second commit, a second digest, any other text) is `probe-failed`: it is never searched for a match.
`artifact=` is the digest only when the SBOM on record for the tag was there to compare it with; a
digest with no SBOM on record is recorded as `artifact=unverified`.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from . import memory, profile, release

UNCLASSIFIED = "unclassified"
DEFAULT_MAX_AGE_HOURS = 24.0
TIMEOUT_SEC = 900
TAIL_CHARS = 240
_TS = "%Y-%m-%dT%H:%M:%SZ"
_ENV = re.compile(r"[A-Za-z0-9_.-]{1,40}")
_INVOKER = re.compile(r"[A-Za-z0-9_.-]{1,32}")
_CLASSES = "|".join(map(re.escape, (*profile.ENV_CLASSES, UNCLASSIFIED)))
_OLD = re.compile(r"^post-deploy smoke (?P<word>ok|failed) (?P<tag>\S+) env=(?P<env>[A-Za-z0-9_.-]+) "
                  r"commit=(?P<commit>[0-9a-f]{40,64})$")
_NEW = re.compile(
    r"^post-deploy smoke (?P<word>ok|failed) (?P<tag>\S+) env=(?P<env>[A-Za-z0-9_.-]{1,40}) "
    rf"class=(?P<cls>{_CLASSES}) commit=(?P<commit>[0-9a-f]{{40,64}}) deployed=(?P<deployed>[0-9a-f]{{7,64}}|-) "
    r"artifact=(?P<artifact>sha256:[0-9a-f]{64}|unverified|missing|-) health=(?P<health>ok|failed|-) "
    r"reason=(?P<reason>smoke-failed|timeout|wrong-commit|wrong-artifact|probe-failed|-) "
    r"smoke_sha256=(?P<smoke_sha256>[0-9a-f]{64}) started=(?P<started>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) "
    r"invoker=(?P<invoker>[A-Za-z0-9_.-]{1,32}|-)(?: tail=(?P<tail>[^\n]{1,240}))?$")


def _run(cmd: str, root: Path, environ: dict[str, str]) -> tuple[bool, str, list[str], bool]:
    """(passed, stdout, the last lines of its output, timed out)."""
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, env=environ,
                              timeout=TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        return False, "", [f"timeout after {TIMEOUT_SEC}s"], True
    return proc.returncode == 0, proc.stdout, (proc.stdout + proc.stderr).strip().splitlines()[-5:], False


def _tail(lines: list[str]) -> str:
    """One bounded line of printable text: it is the note's last field, so it cannot change how the
    fields before it parse."""
    text = " | ".join(" ".join("".join(c if c.isprintable() else " " for c in ln).split()) for ln in lines if ln.strip())
    return text[:TAIL_CHARS].rstrip()


_PROBE = re.compile(r"\s*(?P<commit>[0-9a-f]{40}|[0-9a-f]{64})(?:\s+(?P<digest>sha256:[0-9a-f]{64}))?\s*")


def _probe(out: str) -> tuple[str | None, str | None]:
    """(deployed commit, artifact digest) the version probe printed, or (None, None) when its output is
    not exactly `<commit>[ sha256:<hex>]`: ambiguous output is never searched for a match."""
    m = _PROBE.fullmatch(out)
    return (m["commit"], m["digest"]) if m else (None, None)


def _envs(prof: dict[str, Any]) -> dict[str, str] | None:
    """`release.environments` checked again as read: config.json can be edited by hand."""
    envs = prof.get("release_environments")
    return None if envs is None else profile.environments(json.dumps(envs))


def _max_age(prof: dict[str, Any]) -> float:
    value = prof.get("release_max_age_hours")
    if value is None:
        return DEFAULT_MAX_AGE_HOURS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        raise SystemExit("config.json: release.max_age_hours is a number of hours above 0; a human corrects it")
    return float(value)


def _classify(env: str, envs: dict[str, str] | None) -> str:
    if envs is None:
        return UNCLASSIFIED
    if env not in envs:
        raise SystemExit(f"unknown environment {env!r}: release.environments names "
                         f"{', '.join(sorted(envs))}; nothing was run or recorded")
    return envs[env]


def smoke(root: Path, tag: str, env: str) -> dict[str, Any]:
    if not _ENV.fullmatch(env or ""):
        raise SystemExit("--env is a name of letters, digits, '.', '_' or '-' (at most 40)")
    prof = profile.effective(root)
    cmd = prof.get("release_smoke")
    if not cmd:
        raise SystemExit("no post-deploy check: a human sets `nu-sdlc profile set release.smoke <command>`; "
                         "nothing was run or recorded")
    cls = _classify(env, _envs(prof))
    commit = release._recorded_tags(root).get(tag or "")
    if commit is None:
        raise SystemExit(f"no recorded release {tag!r}; a smoke check is evidence for a release a human recorded")
    environ = {**os.environ, "NU_SDLC_ENV": env, "NU_SDLC_ENV_CLASS": cls, "NU_SDLC_RELEASE_TAG": tag,
               "NU_SDLC_COMMIT": commit}
    started = time.strftime(_TS, time.gmtime())
    ok, _, tail, timed_out = _run(cmd, root, environ)
    reason = "-" if ok else ("timeout" if timed_out else "smoke-failed")
    health = "-"
    if prof.get("release_health"):
        h_ok, _, h_tail, _ = _run(prof["release_health"], root, environ)
        health = "ok" if h_ok else "failed"
        tail += [] if h_ok else ["health: " + " ".join(h_tail)]
    deployed, artifact = "-", "-"
    if prof.get("release_version_probe"):
        p_ok, out, p_tail, _ = _run(prof["release_version_probe"], root, environ)
        seen, digest = _probe(out) if p_ok else (None, None)
        sbom = release.sbom_results(root).get(tag)
        if not seen:
            ok, reason = False, "probe-failed"
            tail += ["version probe: " + (" ".join(p_tail) or "printed no commit")
                     + (" (expected exactly one full commit and at most one sha256:<hex>)" if p_ok else "")]
        else:
            # a digest is evidence only against the SBOM on record; without one it stays unverified
            # with an SBOM on record the digest is required: none printed is `missing`, never verified
            deployed, artifact = seen, ((digest if sbom else "unverified") if digest else ("missing" if sbom else "-"))
            if seen != commit:
                ok, reason = False, "wrong-commit"
                tail += [f"the environment runs {seen[:12]}, the release is {commit[:12]}"]
            elif digest and sbom and digest != f"sha256:{sbom['sha256']}":
                ok, reason = False, "wrong-artifact"
                tail += [f"the environment carries {digest[:19]}, the release's SBOM is sha256:{sbom['sha256'][:12]}"]
    invoker = os.environ.get("USER", "")
    invoker = invoker if _INVOKER.fullmatch(invoker) else "-"
    word = "ok" if ok else "failed"
    shown_tail = "" if ok else _tail(tail)
    smoke_sha = hashlib.sha256(cmd.encode("utf-8")).hexdigest()
    note = (f"{release.SMOKE_NOTE} {word} {tag} env={env} class={cls} commit={commit} deployed={deployed} "
            f"artifact={artifact} health={health} reason={reason} smoke_sha256={smoke_sha} started={started} "
            f"invoker={invoker}" + (f" tail={shown_tail}" if shown_tail else ""))
    memory.log_event(root, release.STAGE, release.AGENT, "", "info" if ok else "fail", note=note)
    # D2: the first smoke of another release after an authorized rollback judges that rollback
    judged = release.judge_rollbacks(root, tag=tag, commit=commit, env=env, cls=cls, ok=ok, reason=reason,
                                     health=health, deployed=deployed)
    out = {"tag": tag, "env": env, "class": cls, "commit": commit, "deployed": None if deployed == "-" else deployed,
           "artifact": None if artifact == "-" else artifact, "health": None if health == "-" else health,
           "result": word, "reason": None if reason == "-" else reason, "smoke_sha256": smoke_sha,
           "started": started, "invoker": None if invoker == "-" else invoker,
           "invoker_is_identity": False, "tail": [] if ok else tail}
    if judged:
        out["rollbacks_judged"] = judged
    if cls == UNCLASSIFIED:
        out["warning"] = ("no release.environments: this record is unclassified and never verifies a deployment; "
                          "a human sets `nu-sdlc profile set release.environments '{\"<name>\": \"<class>\"}'`")
    if not ok:
        out["next"] = ("the deployed release fails its post-deploy check: `nu-sdlc next` now hands out hotfix "
                       "stories only. A human rolls back (then `nu-sdlc release rollback` and `release smoke` on "
                       "the release rolled back to) or opens a hotfix (`/nu-sdlc hotfix`); a passing "
                       "`release smoke` lifts the hold")
    return out


def results(root: Path) -> list[dict[str, Any]]:
    """Every post-deploy smoke the CLI logged, oldest first, in either format (other names are ignored)."""
    out = []
    for i, e in enumerate(memory.read_events(root, stage=release.STAGE)):
        if e.get("agent") != release.AGENT:
            continue
        note = e.get("note") or ""
        if m := _NEW.match(note):
            out.append({**m.groupdict(), "ts": e.get("ts", ""), "i": i})
        elif m := _OLD.match(note):
            out.append({**m.groupdict(), "cls": UNCLASSIFIED, "deployed": "-", "artifact": "-", "health": "-",
                        "reason": "-", "invoker": "-", "ts": e.get("ts", ""), "i": i})
    return out


def _age_hours(ts: str, now: float) -> float:
    try:
        return (now - calendar.timegm(time.strptime(ts, _TS))) / 3600
    except ValueError:
        return float("inf")


def _status(rec: dict | None, cls_now: str, tip: str | None, max_age: float, now: float) -> tuple[str, str]:
    """(verified | unverified | failed | stale | missing, why) of one environment's latest record."""
    if rec is None:
        return "missing", "no post-deploy record"
    if rec["commit"] != tip:
        return "stale", f"the record is for {rec['tag']} ({rec['commit'][:7]}), not the base tip"
    if _age_hours(rec["ts"], now) > max_age:
        return "stale", f"older than {max_age:g}h (release.max_age_hours)"
    if rec["word"] == "failed":
        return "failed", rec["reason"] if rec["reason"] != "-" else "smoke-failed"
    if rec["health"] == "failed":
        return "failed", "health-failed"
    if cls_now == UNCLASSIFIED or rec["cls"] != cls_now:
        return "unverified", "the environment is not classified as it was when the check ran"
    if rec["deployed"] == "-":
        return "unverified", "no version probe: nothing shows the environment runs the release"
    if rec.get("artifact") == "missing":
        return "unverified", "the release has an SBOM on record, and the probe showed no artifact digest to match it"
    return "verified", "fresh, passing, and the environment runs the release's commit"


_RANK = ("verified", "missing", "unverified", "stale", "failed")      # a class shows its worst environment


def evidence(root: Path, tip: str | None, now: float | None = None) -> dict[str, Any]:
    """Per environment and per class, the latest post-deploy record and whether it verifies the
    deployment of `tip`. A class shows only its own environments: a test record is never production."""
    prof = profile.effective(root)
    envs = _envs(prof) or {}
    max_age = _max_age(prof)
    now = time.time() if now is None else now
    latest: dict[str, dict] = {}
    for rec in results(root):
        latest[rec["env"]] = rec
    by_env = {}
    for env in sorted(set(envs) | set(latest)):
        cls_now = envs.get(env, UNCLASSIFIED)
        rec = latest.get(env)
        word, why = _status(rec, cls_now, tip, max_age, now)
        by_env[env] = {"class": cls_now, "status": word, "why": why,
                       "record": ({k: rec[k] for k in ("word", "tag", "commit", "cls", "deployed", "artifact", "health",
                                                       "reason", "ts", "invoker")} if rec else None)}
    by_class = {}
    for cls in profile.ENV_CLASSES:
        mine = {n: v["status"] for n, v in by_env.items() if v["class"] == cls}
        worst = max(mine.values(), key=_RANK.index) if mine else "missing"
        by_class[cls] = {"status": worst, "environments": sorted(mine),
                         "deployed_and_verified": worst == "verified"}
    return {"environments": by_env, "by_class": by_class, "max_age_hours": max_age}
