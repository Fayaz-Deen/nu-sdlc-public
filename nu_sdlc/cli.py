"""nu-sdlc command line. `python3 -m nu_sdlc <command>`; see `--help` on each."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path

from . import (adopt, approvals, artifacts, backup, branch, claims, codemap, dashboard, decisions, export, floor, gate, hooks, human, index, install, interview, loop,
               memory, models, paths, pr, profile, projects, release, reviews, scan, service_client, stale, stages, status, tier,
               supervisor, usage, verify)


SUPPORTED_PYTHON = (3, 10)        # pyproject.toml requires-python; CI runs 3.10 and 3.13


def _p(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True))


def cmd_init(a) -> int:
    """`_init`, then its U1 verdict (adopt.log_register_verdict): ok, or failed with the reason and the
    step it stopped at. A run that never wrote config.json has no ledger to take the verdict."""
    step = ["state"]
    try:
        rc = _init(a, step)
    except (Exception, SystemExit):
        adopt.log_register_verdict(Path(a.root), "init", step[0], raised=True)
        raise
    adopt.log_register_verdict(Path(a.root), "init", step[0], raised=False)
    return rc


def _init(a, step: list[str]) -> int:
    root = Path(a.root)
    sr = artifacts.state_root(root)
    for d in ("epics", "stories", "reviews", ".ledger"):
        (sr / d).mkdir(parents=True, exist_ok=True)
    cfgp = sr / "config.json"
    made = not cfgp.exists()
    if made:
        cfgp.write_text(json.dumps({
            "product": a.product or root.resolve().name,
            "require_ac_verification": True,
            "tier_default": "async-review",
            "verify_timeout_sec": 600,
            "operator_signoff_for": ["hard-gate"],
            "max_stories_per_run": loop.DEFAULT_MAX_STORIES_PER_RUN,
            "security_review_required": True,
            "security_review_kind": "review",     # the record that counts is a security review file, not a ledger line
            "human_auth_required": True,     # no exemption for old records: every human-only effect cites a passphrase
            "stage_contracts": True,         # stages.py: plan gate, evidence notes, ticket check
            "transition_records": True,      # status.py: a status is what `transition` recorded, Done is re-judged
            "human_before_work": True,       # cli.cmd_next: no work until a human is enrolled (audit X7)
            "reviewer_runs": True,           # reviews.record: the reviewer is an agent run the Agent tool hook recorded
            "ledger_id": secrets.token_hex(16),   # memory._genesis: this project's chain starts from its own link
            # floor.missing_security_checks: commands a story of this tier or above cannot be verified without
            "security_checks": {"from_tier": "async-review", "commands": ["sast", "deps"]},
            "pr_ci": "required",             # pr.py: with pull requests, Done needs the product's CI green on the merged head
        }, indent=2) + "\n")
    step[0] = "profile"
    try:
        index.write(root)
        found = [r["key"] for r in profile.detect(root) if r["source"].startswith("detected")]
    finally:
        # profile.policy_problems: from here the gate holds the file to the policy on record. After `detect`,
        # so the keys it filled are on record too: a clone with another git remote detects other values
        if made:
            memory.log_event(root, "profile", floor.AGENT, "", "info",
                             note=profile.baseline_note(json.loads(cfgp.read_text(encoding="utf-8"))))
    print(f"profile: {len(found)} key(s) detected ({', '.join(found) or 'none'}); see `nu-sdlc profile show`")
    if (said := human.offer_enrollment(root)):      # before the install: an install from --assets needs the human
        print(said)
    print(f"initialised {sr}")
    step[0] = "install"
    if not a.no_install:
        _p(install.install(root, a.assets, with_hooks=not a.no_hooks, with_agents_md=a.agents_md))
    elif not a.no_hooks:
        path, changed = hooks.install(root)
        print(f"{'installed' if changed else 'hooks already present in'} {path}")
    return 0


def _print_profile(rows) -> None:
    for r in rows:
        print(f"  {r['key']:<20} {r['value'] or '-':<40} {r['source']}")


def cmd_profile(a) -> int:
    root = Path(a.root)
    if a.sub == "set":
        _p(profile.set_key(root, a.key, a.value, by=a.by))
        return 0
    if a.sub == "accept":
        _p(profile.accept(root, by=a.by))
        return 0
    _print_profile(profile.detect(root) if a.sub == "detect" else profile.show(root))
    return 0


def cmd_branch(a) -> int:
    _p(branch.start(Path(a.root), a.id))
    return 0


def cmd_pr(a) -> int:
    root = Path(a.root)
    if a.sub == "preview":
        out = pr.preview(root, a.id)
    elif a.sub == "open":
        out = pr.open_pr(root, a.id, ready=a.ready, by=a.by)
    else:
        out = pr.sync(root, a.id)
    _p(out)
    return 1 if out.get("errors") else 0


def _blast_radius_value(value: str) -> str:
    """The entries normalised; refused: a path that leaves the repo, and an entry that covers the
    whole repository or has no literal first segment (`*`, `.`, `**`, `*/x`, `*.py`)."""
    entries = [x.strip() for x in value.replace(";", ",").split(",") if x.strip()]
    try:
        wide = [x for x in entries if paths.too_wide(x)]
        normal = [paths.normalise(x) for x in entries]
    except ValueError as e:
        raise SystemExit(f"Blast-Radius: {e}")
    if wide:
        raise SystemExit(f"Blast-Radius {', '.join(wide)!r} covers the whole repository or starts with a wildcard; "
                         "name the folders or files the story changes (`src/auth/`, `src/*.py`, `README.md`)")
    return ", ".join(normal)


def cmd_new(a) -> int:
    fields = {}
    for kv in a.field or []:
        k, _, v = kv.partition("=")
        if (problem := artifacts.extra_field_problem(a.kind, k)):
            raise SystemExit(problem)
        fields[k] = _blast_radius_value(v) if k == "Blast-Radius" else v
    if a.kind == "review":                       # requested, stamped and judged by the CLI (reviews.py)
        art = reviews.record(Path(a.root), a.title, kind=a.review_kind, story=a.story, epic=a.epic,
                             reviewer=a.reviewer or "", author=a.author, verdict=a.verdict, body=a.body or "",
                             findings_file=a.findings_file)
        index.write(Path(a.root))
        _p({"id": art.id, "path": str(art.path), "verdict": art.fields["Verdict"]})
        return 0
    if a.review_kind != "code" or a.findings_file:
        raise SystemExit("--kind and --findings-file belong to `nu-sdlc new review`")
    if a.epic:
        fields["Epic"] = a.epic
    if a.tier:
        fields["Tier"] = a.tier
    if a.story:
        fields["Story"] = a.story
    if a.author:
        fields["Author"] = a.author
    if a.reviewer:
        fields["Reviewer"] = a.reviewer
    if a.verdict:
        fields["Verdict"] = a.verdict
    acs = None
    if a.kind == "story":
        verifies = a.verify or []
        acs = [(t, verifies[i] if i < len(verifies) else None) for i, t in enumerate(a.ac or [])]
    art = artifacts.new_artifact(Path(a.root), a.kind, a.title, fields=fields, acs=acs, body=a.body or "")
    if a.kind == "story":
        gate.record_created(Path(a.root), art)
    index.write(Path(a.root))
    _p({"id": art.id, "path": str(art.path)})
    return 0


def cmd_review(a) -> int:
    if a.sub == "restamp":
        _p(reviews.restamp(Path(a.root), a.id, by=a.by))
        return 0
    _p(reviews.request(Path(a.root), a.id, a.kind, a.by))
    return 0


def cmd_index(a) -> int:
    if a.check:
        errs = index.check(Path(a.root))
        for e in errs:
            print(f"  [FAIL] {e}")
        return 1 if errs else 0
    print(f"wrote {index.write(Path(a.root))}")
    return 0


def cmd_status(a) -> int:
    with memory.one_read():                      # a read-only command: the ledger is parsed once
        return _status(Path(a.root))


def _status(root: Path) -> int:
    stories = artifacts.load_all(root, "story")
    by = {}
    for s in stories:
        by[s.status] = by.get(s.status, 0) + 1
    open_dec = [d for d in decisions.load(root) if d["status"] == "open"]
    print(f"epics={len(artifacts.load_all(root, 'epic'))} stories={len(stories)} "
          f"{' '.join(f'{k}={v}' for k, v in sorted(by.items()))} reviews={len(artifacts.load_all(root, 'review'))} "
          f"open_decisions={len(open_dec)}")
    # computed from evidence on record, never stored; RELEASED only from a human's release record
    shared: dict = {}                            # one measurement of the paths for the repo and every epic
    print(f"state: {status.completion(root, paths_cache=shared)}")
    if stories:
        for line in status.trust_lines(root):
            print(line)
    if sys.version_info < SUPPORTED_PYTHON:
        print(f"warning: this python is {sys.version.split()[0]}; nu-sdlc supports {'.'.join(map(str, SUPPORTED_PYTHON))} "
              "and later, and the hooks run `python3` from PATH: put a supported python3 first on PATH (INSTALL.md)")
    if (unmerged := status.unmerged_done(root, stories)):
        print(f"info: merge not on record for {len(unmerged)} Done story(ies) (Done before merge evidence was "
              f"checked, or merged outside the pipeline; not a gate failure): {', '.join(unmerged)}")
    if stories and not artifacts.load_config(root).get("transition_records"):
        print("info: `transition_records` is off (a repository from before it): a status or a Verified line edited "
              "in a file is not detected, and a Done story keeps the rules it was Done under")
    if not human.enrolled(root):
        strict = artifacts.load_config(root).get("human_auth_required")
        print("info: no human is enrolled; a human runs `nu-sdlc human enroll --name <name>` in a terminal. Until "
              + ("then every human-only record fails the gate" if strict else
                 "then human-only records are not checked"))
    if (old := human.legacy(root)):
        print(f"info: {len(old)} human-only record(s) from before the first enrollment cite no authorization "
              f"(not a gate failure): {', '.join(old[:5])}{' ...' if len(old) > 5 else ''}")
    # a status the file holds but `transition` never recorded (audit G7): marked here, not only at the gate
    moves = status.recorded_moves(root) if artifacts.load_config(root).get("transition_records") else None
    forged = {s.id: p for s in stories if moves is not None and (p := status.record_problem(s, moves.get(s.id, [])))}
    if forged:
        print(f"warning: {len(forged)} story(ies) show a status the ledger does not hold (marked `?` below); "
              "`nu-sdlc gate` fails until each is put right:")
        for p in forged.values():
            print(f"  {p}")
    for e in artifacts.load_all(root, "epic"):
        print(f"  {e.id}  {status.completion(root, e.id, paths_cache=shared):<18} {e.title}")
    by_story = status.reviews_by_story(root)
    for s in stories:
        v = sum(1 for ac in s.acs if ac.passed)
        found = len(reviews.open_findings(root, s, by_story.get(s.id, []), shared)) if s.status not in artifacts.CLOSED else 0
        shown = s.status + ("?" if s.id in forged else "")
        print(f"  {s.id}  {shown:<12} {s.tier or '-':<13} ACs {v}/{len(s.acs)}"
              + (f"  open findings {found}" if found else "") + f"  {s.title}")
    for r in loop.stale_runs(root):
        print(f"  stale run: {r['story']}  {r['stage']} by {r['agent']} started {r['age_minutes']} min ago, nothing after")
    return 0


def cmd_transition(a) -> int:
    errs = status.transition(Path(a.root), a.id, a.status, by=a.by)
    for e in errs:
        print(f"  [FAIL] {e}")
    if not errs:
        index.write(Path(a.root))
        print(f"{a.id} -> {a.status}")
    return 1 if errs else 0


def cmd_verify(a) -> int:
    root = Path(a.root)
    if a.sub == "mark":
        verify.mark_manual(root, a.id, a.ac, a.by)
        index.write(root)
        print(f"{a.id} AC{a.ac} marked by {human.default_name(root, a.by)}")
        return 0
    if a.sub == "base":
        rep = verify.run_base(root)
        print(f"  test: {'pass' if rep['ok'] else 'fail'}  {rep['cmd']}")
        for line in rep["tail"]:
            print(f"      {line}")
        print(f"verify base: {'PASS' if rep['ok'] else 'FAIL'} ({rep['branch']} at {(rep['commit'] or '')[:7]})")
        return 0 if rep["ok"] else 1
    if a.sub == "floor":
        rep = floor.run(root, a.id, clean=True if getattr(a, "clean", False) else None)
        for c in rep["checks"]:
            print(f"  {c['check']}: {c['state']}" + (f"  {c['cmd']}" if c.get("cmd") else ""))
            for line in c.get("tail", []):
                print(f"      {line}")
        for s in rep["secrets"]:
            print(f"  secret: {s}")
        for g in rep["guard"]:
            print(f"  test guard: {g} (tier raised to hard-gate)")
        for r in rep["reasons"]:
            if r.startswith("not quick"):
                print(f"  {r} (a decision is deferred to a human)")
            elif r not in rep["secrets"] and not any(r == f"{c['check']} failed" for c in rep["checks"]):
                print(f"  fail: {r}")   # the rows above show failed checks and secrets; this shows the rest
        if rep["base"] is None:
            print("  no start commit: run `nu-sdlc branch start` first")
        ev = rep["evidence"]
        print(f"  evidence: {ev['sha256'][:16]} ({'clean worktree' if ev['isolated'] else 'this checkout'})")
        if ev["ignored_present"]:
            print(f"  ignored files present ({len(ev['ignored_present'])}; they are in no commit and can change a result; "
                  f"`--clean` runs without them): {', '.join(ev['ignored_present'][:5])}")
        print(f"floor: {'PASS' if rep['ok'] else 'FAIL'} ({a.id} at {rep['commit'][:7]})")
        return 0 if rep["ok"] else 1
    story = artifacts.find(root, a.id)
    rep = verify.run_story(root, story)
    index.write(root)
    for r in rep["results"]:
        label = 'PASS' if r['pass'] else ('PENDING - needs `nu-sdlc verify mark`' if r['kind'] == 'manual' else 'FAIL')
        print(f"  AC{r['ac']}: {label} ({r['kind']})" + (f"  {r.get('cmd')}" if r.get("cmd") else ""))
        for line in r.get("tail", []) if not r["pass"] else []:
            print(f"      {line}")
    print(f"verify: {'PASS' if rep['all_pass'] else 'FAIL'} ({story.id})")
    return 0 if rep["all_pass"] else 1


def cmd_release(a) -> int:
    if a.sub == "state":
        with memory.one_read():                  # a read: the ledger is parsed once
            _p(release.lifecycle(Path(a.root)))
    elif a.sub == "rollback":
        _p(release.rollback(Path(a.root), a.tag, by=a.by))
    elif a.sub == "smoke":
        out = release.smoke(Path(a.root), a.tag, a.env)
        _p(out)
        return 0 if out["result"] == "ok" else 1
    elif a.sub == "sbom":
        _p(release.sbom(Path(a.root), a.tag))
    else:
        _p(release.record(Path(a.root), a.tag, by=a.by))
    return 0


def cmd_interview(a) -> int:
    root = Path(a.root)
    if a.sub == "record":
        _p(interview.record(root, a.epic, a.area, a.q, a.a, replaces=a.replaces))
    elif a.sub == "cover":
        _p(interview.cover(root, a.epic, a.area, a.by))
    elif a.sub == "confirm":
        _p(interview.confirm(root, a.epic, by=a.by))
    elif a.sub == "depth":
        st = interview.set_depth(root, a.epic, a.depth)
        _p({"epic": st["epic"], "depth": st["depth"], "areas": st["areas"]})
    elif a.sub == "close":
        st = interview.close(root, a.epic)
        _p({"epic": st["epic"], "closed": st["closed"], "areas": st["areas"]})
    elif a.sub == "status":
        word = interview.status(root, a.epic)
        print(word)
        return 1 if word == "open" else 0
    else:
        st = interview.state(root, a.epic)
        print(f"interview of {st['epic']}")
        for r in st["answers"]:
            gone = "  (replaced)" if r["id"] in st["superseded"] else ""
            print(f"  {r['id']}  [{r['area']}]  {r['question']}{gone}")
            print(f"       => {r['answer']}")
        print(f"areas (depth {st['depth']}):")
        for area, how in st["areas"].items():
            print(f"  {area}: {how}")
        print("confirmed: " + (f"yes ({st['confirmed_by']})" if st["confirmed"] else "no"))
        print("closed: " + ("yes" if st["closed"] else "no"))
    return 0


def cmd_fit(a) -> int:
    answers = {k: getattr(a, k.replace("-", "_")) for k in interview.FIT_LINES}
    out = interview.record_fit(Path(a.root), a.epic, answers, a.by, note=a.note or "")
    _p(out)
    if not out["fits"]:
        print(f"not quick: {a.epic} fails a line of the fit check; the request takes the full pipeline "
              "(`/nu-sdlc start --full \"<request>\"`)")
    return 0


def cmd_decision(a) -> int:
    root = Path(a.root)
    if a.sub == "defer":
        _p(decisions.defer(root, a.story, a.question, a.option or [], asked_by=a.by))
    elif a.sub == "list":
        rows = [d for d in decisions.load(root) if a.all or d["status"] == "open"]
        if not rows:
            print("no open decisions")
        for d in rows:
            print(f"  {d['id']}  [{d['status']}]  {d['story']}  {d['question']}")
            if d.get("paths"):
                print(f"      paths: {', '.join(d['paths'])}")
            for o in d["options"]:
                print(f"      - {o}")
            if d["answer"]:
                print(f"      => {d['answer']} ({d['answered_by']}, {d['answered']})")
            if d.get("basis"):
                print(f"         basis: {d['basis']}  reason: {d.get('reason', '')}")
    elif a.sub == "decide":
        _refuse_reserved_agent(a.by)
        _p(decisions.decide(root, a.id, a.answer, basis=a.basis, reason=a.reason, by=a.by))
    elif a.sub == "resolve":
        _p(decisions.resolve(root, a.id, a.answer, by=a.by))
    return 0


def cmd_tier_gate(a) -> int:
    errs = tier.check(Path(a.root))
    for e in errs:
        print(f"  [FAIL] {e}")
    print(f"tier-gate: {'PASS' if not errs else 'FAIL'}")
    return 1 if errs else 0


def cmd_gate(a) -> int:
    if a.check and not (a.release and a.story):
        raise SystemExit("--check reads the recorded release result of one story: `gate --release --story <US-id> --check`")
    errs, others = gate.check(Path(a.root), release=a.release, story=a.story, check_only=a.check)
    if not a.story and not a.check:
        gate.record_result(Path(a.root), release=a.release, errs=errs)     # IG1: evidence, on a change only
        gate.record_policy(Path(a.root))                                     # S7: evidence, on a change only
        if a.release:
            release.record_sbom_checks(Path(a.root))     # S6: a verdict per recorded release, on a change only
    for e in errs:
        print(f"  [FAIL] {e}")
    if others:
        print("other stories (they do not fail this one):")
        for e in others:
            print(f"  [OTHER] {e}")
    # a crash's partial line breaks nothing while the next event links to it, but it is never silent (R8)
    for n in memory.chain_report(Path(a.root))["partial"]:
        print(f"  [WARN] ledger line {n} is not an event (a torn write); the readers skip it")
    label = ("gate" + (" --release" if a.release else "") + (f" --story {a.story}" if a.story else "")
             + (" --check" if a.check else ""))
    print(f"{label}: {'PASS' if not errs else 'FAIL'} ({len(errs)} violation(s))")
    return 1 if errs else 0


def cmd_adopt(a) -> int:
    out = adopt.adopt(Path(a.root), a.product)
    _p({**out, "profile": profile.detect(Path(a.root))})
    return 0


def cmd_codemap(a) -> int:
    root = Path(a.root)
    if a.sub == "build":
        data = codemap.write(root)
        _p({"path": str(codemap.path(root)), "head": data["head"], "files": data["files"],
            "importing_files": len(data["imports"]), "files_with_tests": len(data["tests"])})
    else:
        _p(codemap.impact(root, a.paths))
    return 0


TIER_REFUSED_NOTE = "tier lowering refused "    # A2, IG2: `nu-sdlc tier` refused a looser tier


def cmd_tier(a) -> int:
    try:
        s = artifacts.set_tier(Path(a.root), a.id, a.tier)
    except artifacts.TierLoosened as e:
        # IG2: the refusal is recorded under the reserved name before the exit; a failed write still exits
        by = re.sub(r"[\s=]", "_", a.by or "nu-architect")
        memory.refuse(Path(a.root), a.stage or "05-architecture", a.id,
                      f"{TIER_REFUSED_NOTE}from={e.current} to={a.tier} by={by}", str(e.code))
    tier.record(Path(a.root), a.id, a.tier)
    index.write(Path(a.root))
    # info: setting a tier is a fact inside a stage, not the end of it; `ok` made a restart skip the rest
    memory.log_event(Path(a.root), a.stage or "05-architecture", a.by or "nu-architect", a.id, "info", note=f"tier={a.tier}")
    print(f"{s.id} tier -> {a.tier}")
    return 0


def cmd_depends(a) -> int:
    deps = [x.strip() for x in a.on.replace(";", ",").split(",") if x.strip()]
    s = artifacts.set_depends_on(Path(a.root), a.id, deps)
    index.write(Path(a.root))
    print(f"{s.id} depends on {', '.join(deps) or '(nothing)'}")
    return 0


def cmd_field(a) -> int:
    """Set a header field an agent owns: `Blast-Radius` (the paths or globs the story may change, read by
    `plan`) or `Traces` (the requirement ids or document sections it delivers, read by the Stage 06 ticket
    check); every other field has its own command or is a human's."""
    root = Path(a.root)
    s = artifacts.find(root, a.id)
    if s.kind != "story":
        raise SystemExit(f"{a.id} is a {s.kind}")
    value = ", ".join(x.strip() for x in a.value.replace(";", ",").split(",") if x.strip())
    if a.key == "Traces":
        if not re.fullmatch(r"[\w./#,\- ]+", value):
            raise SystemExit("Traces needs one line of comma-separated requirement ids or document sections "
                             "(letters, digits and . / # , - _ and spaces only)")
        artifacts.set_field(s, a.key, value)
        index.write(root)
        memory.log_event(root, "loop", floor.AGENT, s.id, "info", note=f"{a.key} set to {value}")
        print(f"{s.id} {a.key}: {value}")
        return 0
    if not re.fullmatch(r"[\w./*,\- ]+", value):
        raise SystemExit(f"{a.key} needs one line of comma-separated paths or globs, made of letters, digits "
                         "and . / * , - _ and spaces only (no backslash, no `>`, no control character)")
    value = _blast_radius_value(value)
    if branch.recorded_start(root, s.id):
        widened = artifacts.Artifact(s.kind, s.id, s.title, s.path, {**s.fields, a.key: value}, s.text, s.acs)
        out, _ = release.undeclared(root, widened)
        if out:
            raise SystemExit(f"{a.key} {value!r} does not cover what {s.id} changed: {', '.join(out[:10])}; "
                             "name those paths too, or the change goes back to the developer")
    artifacts.set_field(s, a.key, value)
    index.write(root)
    # a visible act on record; `loop`, not a numbered stage: a short-path story never enters Stage 09
    memory.log_event(root, "loop", floor.AGENT, s.id, "info", note=f"{a.key} set to {value}")
    print(f"{s.id} {a.key}: {value}")
    return 0


def _refuse_reserved_agent(name: str) -> None:
    if name == floor.AGENT:
        raise SystemExit(f"the agent name {floor.AGENT!r} is kept for events the CLI writes itself")


def _cli_evidence_notes() -> tuple[str, ...]:
    """The note prefixes of the level-5 evidence the CLI writes under the reserved name at its own decision
    points (R4, V2, V3, V5, A1, A2, A3, A4, S4, S7, V4, C1, M4, U1, U2, U4). `log` refuses them under any name, so a copy cannot
    stand beside them."""
    return (verify.ACCEPTANCE_NOTE, floor.GUARD_NOTE, floor.TIER_CHECK_NOTE, floor.SECURITY_NOTE, floor.ARCH_NOTE,
            reviews.REFUSED_NOTE, reviews.INDEPENDENT_NOTE, reviews.BOUND_NOTE, TIER_REFUSED_NOTE, gate.POLICY_NOTE,
            release.PATHS_NOTE, floor.CHECK_STATES_NOTE.rstrip(), loop.ROUTE_VERDICT_NOTE.rstrip(),
            models.SUGGEST_NOTE.rstrip(), adopt.REGISTER_VERDICT_NOTE.rstrip(), codemap.INDEX_NOTE.rstrip(),
            profile.DETECT_VERDICT_NOTE.rstrip(), floor.DETECT_JUDGED_NOTE.rstrip())


def cli_evidence_prefixes() -> tuple[str, ...]:
    """Notes the CLI writes as level-5 evidence at a decision point (docs/audit-100-readiness/
    level5-contracts.proposed.json). `log` refuses them under any agent name and stage, without a trailing
    space, so a look-alike is refused too: a contract counts only the reserved name, and a copy under
    another name must not read as one either."""
    from . import service                       # here: the service module is large and imports cli lazily
    return (human.CHECK_NOTE, human.REFUSED_NOTE, service.RAN_NOTE, service.REFUSED_NOTE, release.SBOM_CHECK_NOTE,
            claims.GRANT_NOTE, claims.REFUSED_NOTE, claims.CONFLICT_NOTE, claims.RELEASED_NOTE,
            release.RECORD_OK_NOTE, release.RECORD_REFUSED_NOTE,
            release.ROLLBACK_VERIFIED_NOTE, release.ROLLBACK_UNVERIFIED_NOTE,
            stages.GRAPH_OK_NOTE, stages.GRAPH_REFUSED_NOTE, stages.GRAPH_REPASS_NOTE,
            claims.FENCE_OK_NOTE, claims.FENCE_REFUSED_NOTE, claims.FENCE_LEAK_NOTE,
            claims.MERGE_HELD_NOTE, claims.MERGE_OVERLAP_NOTE, claims.MERGE_RELEASED_NOTE,
            usage.RUN_USAGE_NOTE, usage.PROVIDER_NOTE, usage.BUDGET_NOTE, loop.NEXT_WORK_NOTE, loop.NEXT_STOP_NOTE, memory.CRASH_NOTE,
            loop.CONFLICT_ROUTE_NOTE,
            release.EVALS_OK_NOTE, release.EVALS_FAIL_NOTE, release.EVALS_UNCHECKED_NOTE, release.EVALS_REFUSED_NOTE,
            release.EVALS_LEGACY_NOTE,
            stages.TRACE_OK_NOTE, stages.TRACE_BROKEN_NOTE, stages.TRACE_REFUSED_NOTE, artifacts.ISOLATION_NOTE.rstrip(),
            projects.NOTE.rstrip(), supervisor.STEP_NOTE, supervisor.REFUSED_NOTE.rstrip(), supervisor.LIMIT_NOTE)


def cmd_log(a) -> int:
    _refuse_reserved_agent(a.agent)
    if (a.note or "").startswith(cli_evidence_prefixes()):
        raise SystemExit("this note reads as evidence the CLI writes itself at a decision point (an authorization "
                         "check or refusal, a chain verdict, a state-service decision, an SBOM check, a claim, a "
                         "release record, a graph verdict, a fenced write, a merge lease record, a run's usage verdict, a provider usage check, a budget stop, a `next` decision, a resumed crash, a merge conflict route, an eval result, a document's trace verdict, a cross-project state check, a project registry decision, a supervisor step or usage-limit verdict); nothing was logged")
    if human.human_record(a.stage, a.outcome, a.note or "", a.artifact_id):
        raise SystemExit("this note reads as a human-only record; the command that does it writes it "
                         "(a human runs it at a terminal) - log a plain note instead")
    if (a.note or "").startswith("policy baseline"):
        raise SystemExit("a policy baseline is written by `nu-sdlc init` only, when it makes config.json; nothing was logged")
    if (a.note or "").startswith("profile detect"):
        raise SystemExit("a detect record is written by `nu-sdlc profile detect` only, when it fills a key; nothing was logged")
    from . import tier as _tier
    if _tier._TIER_NOTE.match(a.note or ""):
        raise SystemExit("a tier record is written by `nu-sdlc tier`, `new story` and the verify floor only (the gate "
                         "reads it as the story's tier floor); nothing was logged")
    if (a.note or "").startswith(_cli_evidence_notes()):
        raise SystemExit("this note reads as a record the CLI writes at its own check (an acceptance check, the "
                         "test guard, a tier check, the security checks, an architecture rules check, a review or tier "
                         "refusal, a release review check, a release path check, a check-state record, a route verdict, "
                         "an init or adopt register verdict, a policy check, a model suggestion verdict, a codebase index "
                         "freshness verdict, a profile detect verdict or its judgement); the command "
                         "that checks writes it - nothing was logged")
    # IG5: the interview's and the usage commands' own records cannot be hand-logged under any name
    if a.stage == usage.STAGE:
        raise SystemExit("the usage stage is written by `nu-sdlc usage record` (an agent's report) and "
                         "`usage record-run` (the supervisor's) only; nothing was logged")
    if (problem := interview.note_problem(a.note or "")):
        raise SystemExit(problem)
    if (problem := loop.log_stage_problem(Path(a.root), a.stage)
            or loop.release_log_problem(Path(a.root), a.stage, a.artifact_id, a.outcome)):
        raise SystemExit(problem)
    if (problem := interview.log_problem(Path(a.root), a.stage, a.artifact_id, a.outcome)):
        raise SystemExit(problem)
    if (problem := _stage_contract_problem(Path(a.root), a)):
        stages.log_trace_refused(Path(a.root), a.stage, a.artifact_id, a.outcome, a.note or "")   # R2, bounded
        raise SystemExit(problem)
    if a.claimant:
        if not a.artifact_id:
            raise SystemExit("--claimant needs the story the event is about")
        if (problem := claims.heartbeat(Path(a.root), a.artifact_id, a.claimant)):
            claims.fence_refused(Path(a.root), a.artifact_id, a.claimant, problem)     # E5: the late write, on record
    stages.log_trace_verdict(Path(a.root), a.stage, a.artifact_id, a.outcome, a.note or "")   # R2: before the advance
    event = memory.log_event(Path(a.root), a.stage, a.agent, a.artifact_id, a.outcome, note=a.note or "")
    if a.claimant:
        claims.fence_allowed(Path(a.root), a.artifact_id, a.claimant)
    if a.artifact_id and a.outcome in ("started", "deferred", "info"):     # the run is alive: renew its claim
        claims.renew(Path(a.root), a.artifact_id)
    if (d := stages.after_observe(Path(a.root), a.stage, a.artifact_id, a.note or "")):
        event = {**event, "decision": d["id"]}
    _p(event)
    return 0


def _stage_contract_problem(root: Path, a) -> str | None:
    """The registry's stage contracts as `log` checks them (stages.py)."""
    if a.outcome == "skipped":
        return stages.skip_problem(root, a.stage, a.artifact_id, a.note or "")
    return (stages.observe_problem(a.stage, a.outcome, a.note or "")
            or stages.evidence_problem(root, a.stage, a.outcome, a.note or "")
            or stages.trace_problem(root, a.stage, a.artifact_id, a.outcome)
            or stages.plan_gate_problem(root, a.stage, a.artifact_id, a.outcome)
            or stages.tickets_problem(root, a.stage, a.artifact_id, a.outcome))


def cmd_history(a) -> int:
    if a.summary:
        _p(memory.summary(Path(a.root)))
        return 0
    events = memory.read_events(Path(a.root), stage=a.stage, agent=a.agent, artifact_id=a.artifact_id, limit=a.limit)
    for e in events:
        print(f"  {e['ts']}  {e['stage']:<16} {e['agent']:<28} {e['outcome']:<9} {e['artifact_id']}  {e['note']}".rstrip())
    if not events:
        print("no events")
    return 0


def cmd_hooks(a) -> int:
    path, changed = hooks.install(Path(a.root))
    print(f"{'installed' if changed else 'already present in'} {path}")
    return 0


def cmd_install(a) -> int:
    if a.user and a.mcp:
        raise SystemExit("--mcp writes a product repo's .mcp.json; run `nu-sdlc install --mcp` in that repo, without --user")
    if a.user and a.progress:
        raise SystemExit("--progress writes a product repo's .claude/settings.json; run `nu-sdlc install --progress` in that repo, without --user")
    if a.user and a.flow:
        raise SystemExit("--flow writes a product repo's .claude/settings.json; run `nu-sdlc install --flow` in that repo, without --user")
    if a.user:
        _p(install.install_user(a.assets, with_hooks=a.hooks, root=Path(a.root), by=a.by))
        return 0
    if a.remove_agents_md:
        _p({"agents_md": install.remove_agents_md(Path(a.root))})
        return 0
    _p(install.install(Path(a.root), a.assets, with_hooks=not a.no_hooks, with_mcp=a.mcp, with_progress=a.progress,
                       with_flow=a.flow, by=a.by, with_agents_md=a.agents_md))
    return 0


def cmd_human(a) -> int:
    root = Path(a.root)
    if a.sub == "enroll":
        _p(human.enroll(root, a.name, by=a.by))
        return 0
    if a.sub == "keychain":
        _p(human.keychain_enable(a.name) if a.kc == "enable" else human.keychain_disable(a.name))
        return 0
    failures, checked = human.audit(root, a.name)
    for f in failures:
        print(f"  [FAIL] {f}")
    print(f"human audit: {'PASS' if not failures else 'FAIL'} ({checked} authorization(s) checked, "
          f"{len(failures)} failure(s))")
    return 1 if failures else 0


def cmd_readiness(a) -> int:
    """`readiness approve`: the human approves the readiness matrix's governance digest, or with
    `--anchor` a level-5 evidence anchor line, through `human.authorize` (approvals.py)."""
    import importlib.util
    root = Path(a.root)
    if a.anchor:
        line = json.loads(Path(a.anchor).read_text(encoding="utf-8"))
        if not isinstance(line, dict) or not isinstance(line.get("snapshot_sha256"), str):
            raise SystemExit(f"{a.anchor} is not an evidence anchor line (a JSON object with snapshot_sha256)")
        line.pop("auth", None)
        detail = (f"level-5 evidence anchor for snapshot {line['snapshot_sha256']}\n"
                  f"validated criteria: {', '.join(sorted(line.get('validation') or {})) or 'none'}")
        _p(approvals.approve(root, "evidence", approvals.anchor_sha(line), a.by, detail=detail, anchor=line))
        return 0
    script, mp = root / "scripts" / "readiness_v2.py", root / "docs" / "platform" / "readiness.json"
    if not (script.is_file() and mp.is_file()):
        raise SystemExit(f"no readiness matrix under {root.resolve()}; `readiness approve` runs in the nu-sdlc checkout")
    spec = importlib.util.spec_from_file_location("readiness_v2", script)
    v2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v2)
    matrix = json.loads(mp.read_text(encoding="utf-8"))
    digest, q = v2.governance_digest(matrix, root), matrix.get("qualification", {})
    detail = (f"readiness matrix v{matrix.get('version')}, qualification {q.get('version')} ({q.get('status')})\n"
              f"governance digest {digest}")
    _p(approvals.approve(root, "governance", digest, a.by, detail=detail))
    return 0


def no_human_yet(root: Path) -> dict | None:
    """The stop `next` returns while no human is enrolled in a repository that asks for one first: an
    agent gets no work before the owner enrolls, so it cannot be the first to enroll (audit X7). A speed
    bump, not a boundary: a same-user process can still enroll first by other routes (README, "Trust boundary")."""
    if not artifacts.load_config(root).get("human_before_work") or human.enrolled(root):
        return None
    return {"action": "stop", "reason": "no human is enrolled in this repository; the owner enrolls in their own "
            "terminal (README, supervised mode), then runs `nu-sdlc doctor`, before any agent works"}


def cmd_attention(a) -> int:
    """What waits for a human, and the notifier / waiter (attention.py). Communication only: nothing here
    approves anything; the human-only commands stay the only route to an authorization."""
    from . import attention
    root = Path(a.root)
    if a.sub == "list":
        rows = attention.pending(root)
        if a.json:
            _p(rows)
        elif not rows:
            print("nothing waits for a human")
        for r in rows:
            print(f"  {r['id']}  {r['kind']:<16} {r['subject']:<16} {r['title']}")
            print(f"      run: {r['command']}")
        return 0
    if a.sub == "notify":
        rows = attention.pending(root)
        pick = [r for r in rows if not a.id or r["id"] in a.id]
        missing = sorted(set(a.id or ()) - {r["id"] for r in rows})
        if missing:
            raise SystemExit(f"not pending: {', '.join(missing)}")
        project = attention.project_name(root)
        res = []
        for r in pick:
            res.append({"id": r["id"], **attention.notify(r, project, via=a.channel)})
            if a.dialog:
                attention.open_dialog(r, project)
        _p(res or {"result": "nothing-pending"})
        return 0 if all(x.get("ok") for x in res) else attention.EXIT_NOT_NOTIFIED
    if a.sub == "wait":
        return attention.wait(root, a.id or None, timeout=a.timeout, remind=a.remind, poll=a.poll,
                              dialog=a.dialog, via=a.channel, out=lambda s: print(s, flush=True))
    if a.sub == "request":
        _p(attention.request(root, a.command, why=a.why, subject=a.subject, scope=a.scope or ""))
        return 0
    if a.sub == "withdraw":
        _p(attention.withdraw(root, a.id))
        return 0
    if a.sub == "execute":
        return attention.execute(root, a.token)
    if a.sub == "centre":
        if not sys.stdin.isatty():
            raise SystemExit("the approval centre needs your terminal; run it there (an agent has none)")
        return attention.centre(root)
    return 2


def cmd_next(a) -> int:
    claimant = a.claimant or None if a.parallel is not None else None     # only `--parallel` claims
    if (waiting := no_human_yet(Path(a.root))) is not None:
        loop.log_next_decision(Path(a.root), loop.EXIT_AWAITING_HUMAN, waiting, claimant, reason="no-human")
        _p(waiting)
        return loop.EXIT_AWAITING_HUMAN
    if a.parallel is None:
        rc, out = loop.next_story(Path(a.root))
    else:
        if not a.claimant:
            raise SystemExit("next --parallel needs --claimant <name>")
        rc, out = loop.next_stories(Path(a.root), a.parallel, a.claimant)
    loop.log_next_decision(Path(a.root), rc, out, claimant)           # E1: the decision, on record
    _p(out)
    return rc


def cmd_plan(a) -> int:
    _p(loop.plan(Path(a.root), a.epic))
    return 0


def cmd_graph(a) -> int:
    """Validate a proposed execution graph against policy; with --previous, say what a replan keeps."""
    from . import graph
    root = Path(a.root)
    plan = graph.load(Path(a.file))
    if a.record:
        if not a.epic:
            raise SystemExit("--record needs --epic <EP-id>: the plan is recorded on its epic")
        out = stages.record_plan(root, a.epic, plan, artifacts.load_config(root)["sensitive_paths"], loop.load_seats(root))
        _p(out)
        return 0 if out["ok"] else 1
    out = graph.validate(plan, sensitive_paths=artifacts.load_config(root)["sensitive_paths"],
                         seats=loop.load_seats(root))
    if a.previous:
        out["replan"] = graph.replan(graph.load(Path(a.previous)), plan)
    if a.epic:
        artifacts.find(root, a.epic)                       # an unknown id is refused before anything is written
        # R3: the verdict on record, a refusal too (without --epic the check is a dry run and writes nothing)
        stages.log_graph_verdict(root, a.epic, out, stages.graph_tasks(plan),
                                 artifacts.load_config(root)["sensitive_paths"], loop.load_seats(root))
    _p(out)
    return 0 if out["ok"] else 1


def cmd_agents(a) -> int:
    rows = loop.agents(Path(a.root))
    if a.agent is None:
        _p(rows)
        return 0
    row = next((r for r in rows if r["name"] == a.agent), None)
    if row is None:
        raise SystemExit(f"no agent {a.agent!r}; the agents are: {', '.join(r['name'] for r in rows) or 'none'}")
    _p(row)
    return 0


def cmd_release_claim(a) -> int:
    # without --claimant the lease is freed whoever holds it: a human clearing a crashed worker's claim
    _p({"story": a.story, "released": claims.release(Path(a.root), a.story, a.claimant or None)})
    return 0


def cmd_projects(a) -> int:
    if a.sub == "add":
        _p(projects.add(Path(a.root), a.name))
    elif a.sub == "remove":
        _p(projects.remove(a.name))
    else:
        _p(projects.listing())
    return 0


def cmd_supervisor(a) -> int:
    _p(supervisor.record(Path(a.root), Path(a.file)))
    return 0


def cmd_usage(a) -> int:
    if a.sub == "record":
        _refuse_reserved_agent(a.agent)
        if a.source == "provider":
            raise SystemExit("--source provider is written only by `usage record-run` from a supervisor session log; "
                             "a reported number is --source agent or estimate. Nothing was recorded")
        _p(usage.record(Path(a.root), a.story, a.agent, model=a.model, provider=a.provider,
                        tokens_in=a.tokens_in, tokens_out=a.tokens_out, tokens_cached=a.tokens_cached,
                        usd=a.usd, duration_sec=a.duration_sec, source=a.source))
    elif a.sub == "record-run":
        _refuse_reserved_agent(a.agent)
        _p(usage.record_run(Path(a.root), Path(a.log), a.story, a.agent))
    elif a.sub == "suggest-models":
        card = usage.scorecard(Path(a.root))
        out = models.suggest(artifacts.load_config(Path(a.root)), card)
        models.log_suggestion(Path(a.root), out, card)      # M4: the verdict, best effort; it never changes `out`
        _p(out)
    elif a.sub == "scorecard":
        _p(usage.scorecard(Path(a.root)))
    else:
        _p(usage.summary(Path(a.root)))
    return 0


def cmd_merge_lock_acquire(a) -> int:
    _p(claims.merge_lock_acquire(Path(a.root), a.by))
    return 0


def cmd_merge_lock_release(a) -> int:
    _p({"released": claims.merge_lock_release(Path(a.root), a.by), "by": a.by})
    return 0


def cmd_routing(a) -> int:
    _p(loop.routing(Path(a.root), a.stage))
    return 0


def cmd_route(a) -> int:
    _p(loop.route_failure(Path(a.root), a.stage, a.story, note=a.note or "", category=a.category, key=a.key))
    index.write(Path(a.root))
    return 0


def cmd_pause(a) -> int:
    _p(loop.pause(Path(a.root), a.by, note=a.note or ""))
    return 0


def cmd_resume(a) -> int:
    _p(loop.resume(Path(a.root), a.by))
    return 0


def cmd_signoff(a) -> int:
    r = loop.signoff(Path(a.root), a.story, a.by)
    index.write(Path(a.root))
    _p({"id": r.id, "path": str(r.path), "signoffs": r.signoffs()})
    return 0


def _hook_python() -> tuple[str | None, bool]:
    """The `python3` the hooks run (first on PATH): its version, and whether it imports the guard."""
    import subprocess
    try:
        done = subprocess.run(["python3", "-c", "import sys, nu_sdlc._hooks.block_handwritten_state; "
                               "print('%d.%d.%d' % sys.version_info[:3])"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None, False
    return (done.stdout.strip() or None), done.returncode == 0


def cmd_feedback(a) -> int:
    root = Path(a.root)
    if a.sub == "add":
        artifacts.find(root, a.id)                       # refuses an id that names nothing
        if not a.text.strip():
            raise SystemExit("feedback text is empty")
        by = human.default_name(root, a.by) or "unnamed"
        memory.log_event(root, loop.FEEDBACK_STAGE, f"feedback:{by}", a.id, "info", note=a.text.strip())
        print(f"feedback on {a.id} recorded (by {by}; not checked as a human's)")
        return 0
    for e in memory.read_events(root, stage=loop.FEEDBACK_STAGE, artifact_id=a.id):
        print(f"{e['ts']}  {e['artifact_id']}  {e['agent'].split(':', 1)[-1]}: {e['note']}")
    return 0


def cmd_backup(a) -> int:
    """create: a timestamped copy of the state folder with a manifest; verify: re-check one (both reads
    of the state; a restore is a human's manual procedure, docs/platform/BACKUP-AND-RECOVERY.md)."""
    if a.sub == "create":
        m = backup.create(Path(a.root), Path(a.dest))
        led = m["ledger"]
        print(f"backup: {m['path']}")
        print(f"  {len(m['files'])} file(s); ledger {led['lines']} line(s), chain head {led['head']}")
        print("  record the head somewhere else (a ticket, a note) to check this backup later with --expect-head")
        for rel in m["skipped"]:
            print(f"  [WARN] not copied (not a regular file): {rel}")
        for e in led["problems"]:
            print(f"  [WARN] the live ledger's chain is already broken: {e}")
        return 0
    r = backup.verify(Path(a.archive), Path(a.root), a.expect_head)
    if a.json:
        _p(r)
    else:
        for e in r["problems"]:
            print(f"  [FAIL] {e}")
        if "ledger" in r:
            print(f"  ledger: {r['ledger']['lines']} line(s), chain head {r['ledger']['head']}")
        if (cur := r.get("current")):
            print(f"  against this repository: {cur['relation']} -- {cur['meaning']}")
            print(f"  this machine's audit checkpoint: {cur['checkpoint']}")
        print(f"backup verify: {'PASS' if r['ok'] else 'FAIL'} ({len(r['problems'])} problem(s))")
    return 0 if r["ok"] else 1


def cmd_stale(a) -> int:
    found = stale.findings(Path(a.root), a.epic)
    for f in found:
        print(f"{f['epic']}: the {f['of']} document {f['document']} changed {f['changed']}, after {f['after']} "
              f"was ok ({f['stage_ok']})" + (f"; open stories: {', '.join(f['stories'])}" if f["stories"] else ""))
    if found:
        print("rescope: skills/enterprise-skills/nu-sdlc-workflow/stages/rescope.md")
    else:
        print("stale: none")
    return 1 if found else 0


def cmd_export(a) -> int:
    text = export.render(Path(a.root), a.format)
    if a.out:
        out = artifacts.refuse_protected_output(Path(a.out))
        artifacts.write_output(out, text)
        print(f"export: {out}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_dashboard(a) -> int:
    root = Path(a.root)
    out = page = root / "nu-sdlc" / "dashboard.html"
    if a.out and (page.is_symlink() or Path(a.out).resolve() != page.resolve()):
        out = artifacts.refuse_protected_output(Path(a.out))
    if a.watch is not None and a.watch < 5:
        print("--watch takes 5 seconds or more", file=sys.stderr)
        return 2
    print(f"dashboard: {dashboard.write(root, out, a.watch).resolve()}")
    if a.watch:
        try:
            dashboard.watch(root, out, a.watch)
        except KeyboardInterrupt:
            pass
    return 0


def cmd_doctor(a) -> int:
    """Is this machine and repository set up for supervised operation? A read; changes nothing."""
    root = Path(a.root)
    rows: list[tuple[str, str]] = []                 # (ok | warn | fail, what)
    version, imports = _hook_python()
    ok_py = version is not None and tuple(int(x) for x in version.split(".")[:2]) >= SUPPORTED_PYTHON
    rows.append(("ok" if ok_py and imports else "fail",
                 f"hooks' python3: {version or 'not found'}" + ("" if imports else ", cannot import nu_sdlc (the guard is off)")
                 + ("" if ok_py else f"; needs {'.'.join(map(str, SUPPORTED_PYTHON))}+ first on PATH (INSTALL.md)")))
    settings = root / hooks.SETTINGS_REL
    try:
        groups = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {}).get("PreToolUse", [])
        cmds = {h.get("command") for g in groups for h in g.get("hooks", [])}
    except (OSError, ValueError, AttributeError):
        cmds = set()
    has_guard = hooks._PRE_TOOL_USE_CMD in cmds
    old_guard = not has_guard and bool(cmds & set(hooks._OLD_PRE_TOOL_USE_CMDS))
    rows.append(("ok" if has_guard else "fail", f"guard hook in {hooks.SETTINGS_REL}: "
                 + ("installed" if has_guard else "an earlier version; run `nu-sdlc hooks install`" if old_guard
                    else "missing; run `nu-sdlc hooks install`")))
    try:
        store_names = sorted(n for n, v in human._store().items() if human._record(v))
        rows.append(("ok", f"human store {human.store_path()}: readable, {len(store_names)} human(s)"))
    except SystemExit as e:
        rows.append(("fail", f"human store unreadable: {e}"))
    names = sorted(human.enrolled(root)) if (artifacts.state_root(root) / "config.json").is_file() else []
    if not names:
        rows.append(("fail", "no human enrolled in this repository: until one is, an agent can enroll itself and hold "
                             "a passphrase of its own. A human runs `nu-sdlc human enroll --name <name>` in a terminal, "
                             "before any agent session"))
    else:
        missing = human.not_checkable_here(root)
        rows.append(("fail" if missing else "ok", f"enrolled: {', '.join(names)}"
                     + (f"; no matching check value on this machine for {', '.join(missing)}" if missing else "")))
        last = human.last_keyed_check(root)
        rows.append(("ok" if last else "warn", f"last passphrase check of this ledger on this machine: {last}" if last else
                     "no passphrase check of this ledger on this machine yet: the enrolled human runs `nu-sdlc human "
                     "audit` and confirms the name is theirs"))
        rows += _enrollment_rows(root)
    for level, what in rows:
        print(f"  [{level}] {what}")
    ready = all(level in ("ok", "note") for level, _ in rows)
    print(f"doctor: {'READY for supervised operation' if ready else 'NOT READY'}. READY means these setup checks "
          "pass; it cannot show that a person, not an agent, enrolled each name above: confirm each is yours. A "
          "same-user agent can still write state, enroll itself in a repository nobody enrolled in, and edit this "
          "tool: this checks the setup, it is no boundary (README, \"Trust boundary\")")
    return 0 if ready else 1


def _enrollment_rows(root: Path) -> list[tuple[str, str]]:
    """Each enrollment with its time and authorizer, and whether an agent was at work before the first:
    the facts a human needs to judge whether a name is theirs (audit S-3). `note` rows do not block READY."""
    events = memory.read_events(root)
    enrolls = [(i, e["ts"], m) for i, e in enumerate(events) if e["agent"] == human.AGENT
               and e["stage"] == human.STAGE and (m := human._ENROLL_NOTE.match(e["note"]))]
    def who(n: int, m) -> str:
        return f" by {m['by']}" if m["by"] else (" (first, needs no one)" if n == 0 else " (no authorizing human)")
    rows = [("note", "enrolled " + "; ".join(f"{m['name']} at {ts}" + who(n, m)
                                              for n, (_, ts, m) in enumerate(enrolls)))] if enrolls else []
    if bad := human._unauthorized_enrollments(events):
        rows.append(("fail", "; ".join(bad)))
    if enrolls:
        index, first, m = enrolls[0]
        before = [e for e in events[:index] if e["agent"] not in (human.AGENT, "nu-sdlc")]   # ledger order, not clock
        if before:
            rows.append(("note", f"agent activity is on record before the first enrollment ({before[0]['agent']} at "
                                 f"{before[0]['ts']}, enrollment at {first}): if you did not enroll {m['name']} "
                                 "yourself, an agent may have; do not trust this repository's human-only records"))
    return rows


def cmd_scan(a) -> int:
    errs = scan.run(Path(a.root))
    for e in errs:
        print(f"  [FAIL] {e}")
    print(f"scan: {'PASS' if not errs else 'FAIL'} ({len(errs)} violation(s))")
    return 1 if errs else 0


_BY = "the enrolled human (default: the only one); the passphrase is asked at the terminal"


def build() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="nu-sdlc", description=__doc__)
    ap.add_argument("--root", default=".", help="product repo root (default: .)")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("init", help="create nu-sdlc/ in a product repo and install agents, skills, registry and hooks")
    p.add_argument("--product"); p.add_argument("--assets", help="path to the nu-sdlc checkout (default: the one nu_sdlc was imported from)")
    p.add_argument("--no-hooks", action="store_true", help="skip .claude/settings.json hooks")
    p.add_argument("--no-install", action="store_true", help="skip installing agents/skills/registry")
    p.add_argument("--agents-md", action="store_true", help="also add the managed nu-sdlc block to AGENTS.md for Codex, Hermes, Cursor and other agents (commit it before review/floor)")
    p.set_defaults(f=cmd_init)

    p = sp.add_parser("new", help="create an epic, story or review (ids are allocated here, never by hand)")
    p.add_argument("kind", choices=["epic", "story", "review"]); p.add_argument("title")
    p.add_argument("--epic"); p.add_argument("--tier", choices=list(artifacts.TIERS))
    p.add_argument("--ac", action="append", help="acceptance criterion (repeat; pairs positionally with --verify)")
    p.add_argument("--verify", action="append", help="'shell <cmd>' or 'manual' for the AC at the same position")
    p.add_argument("--story"); p.add_argument("--author"); p.add_argument("--reviewer"); p.add_argument("--verdict")
    p.add_argument("--field", action="append", help="extra header field key=value"); p.add_argument("--body")
    p.add_argument("--kind", dest="review_kind", choices=list(reviews.KINDS), default="code",
                   help="review: code (default) or security; needs an open `nu-sdlc review request` of that kind")
    p.add_argument("--findings-file", help="review: the findings (a table or `No findings.`, and a `Checked:` line) "
                                           "from a file inside the repo or the workspace root; a security review needs it")
    p.set_defaults(f=cmd_new)

    p = sp.add_parser("review", help="request: ask for a code or security review of a story (or an epic's design) at its "
                                     "current commit; restamp is [human]")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("request"); x.add_argument("id")
    x.add_argument("--kind", required=True, choices=list(reviews.KINDS)); x.add_argument("--by", required=True)
    x = q.add_parser("restamp", help="[human] record a recorded review file as it is now, or withdraw one whose file is gone")
    x.add_argument("id"); x.add_argument("--by", help=_BY)
    p.set_defaults(f=cmd_review)

    p = sp.add_parser("index", help="regenerate INDEX.md from the files"); p.add_argument("--check", action="store_true"); p.set_defaults(f=cmd_index)
    p = sp.add_parser("status", help="one-screen summary and the completion state"); p.set_defaults(f=cmd_status)
    p = sp.add_parser("transition", help="change a story's status, enforcing invariants; to Abandoned is [human]")
    p.add_argument("id"); p.add_argument("status", choices=list(artifacts.STATUSES))
    p.add_argument("--by", help=_BY); p.set_defaults(f=cmd_transition)

    p = sp.add_parser("verify", help="execute Verify: lines / mark a manual AC")
    v = p.add_subparsers(dest="sub", required=True)
    r = v.add_parser("run"); r.add_argument("id")
    m = v.add_parser("mark"); m.add_argument("id"); m.add_argument("--ac", type=int, required=True); m.add_argument("--by", help=_BY)
    fl = v.add_parser("floor", help="tests, lint, format, typecheck, secrets and the test guard on the story's current commit")
    fl.add_argument("id")
    fl.add_argument("--clean", action="store_true",
                    help="run the checks in a fresh worktree of the commit: no untracked or ignored file of this checkout")
    v.add_parser("base", help="the repo's test command on the base branch after a merge, logged with the commit")
    p.set_defaults(f=cmd_verify)

    p = sp.add_parser("release", help="record is [human]: a release of the gated base commit, with its tag")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("record", help="[human] record the tag of a release of the base tip; needs RELEASE_READY")
    x.add_argument("--tag", required=True); x.add_argument("--by", help=_BY)
    x = q.add_parser("rollback", help="[human] record that a recorded release was rolled back")
    x.add_argument("--tag", required=True); x.add_argument("--by", help=_BY)
    x = q.add_parser("smoke", help="run the profile's release.smoke against an environment after a human deployed "
                     "a recorded release; logs the result (exit 1 when it fails)")
    x.add_argument("--tag", required=True); x.add_argument("--env", required=True)
    x = q.add_parser("sbom", help="run the profile's release.sbom for a recorded release; keeps the CycloneDX or "
                     "SPDX JSON it prints and logs its sha256 with the tag and commit")
    x.add_argument("--tag", required=True)
    q.add_parser("state", help="the release lifecycle of the base tip (a read): RELEASE_NOT_READY, RELEASE_READY, "
                               "RELEASE_IN_PROGRESS, RELEASED, RELEASE_FAILED or ROLLED_BACK")
    p.set_defaults(f=cmd_release)

    p = sp.add_parser("profile", help="the repo profile: detect / show; set and accept are [human]")
    q = p.add_subparsers(dest="sub", required=True)
    q.add_parser("detect"); q.add_parser("show")
    x = q.add_parser("set"); x.add_argument("key", choices=list(profile.KEYS)); x.add_argument("value")
    x.add_argument("--by", help=_BY)
    x = q.add_parser("accept", help="[human] accept config.json as it is now, after a hand edit (the gate holds it to the policy on record)")
    x.add_argument("--by", help=_BY)
    p.set_defaults(f=cmd_profile)

    p = sp.add_parser("branch", help="start: put the working tree on the story's branch")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("start"); x.add_argument("id")
    p.set_defaults(f=cmd_branch)

    p = sp.add_parser("pr", help="pull request: preview / sync; open is [human]")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("preview"); x.add_argument("id")
    x = q.add_parser("open"); x.add_argument("id"); x.add_argument("--ready", action="store_true", help="open it ready for review, not as a draft")
    x.add_argument("--by", help=_BY)
    x = q.add_parser("sync"); x.add_argument("id")
    p.set_defaults(f=cmd_pr)

    p = sp.add_parser("interview", help="the Stage 01 interview: record / cover / show / status / confirm / close")
    d = p.add_subparsers(dest="sub", required=True)
    x = d.add_parser("record", help="one answer of the human; prints its id")
    x.add_argument("epic"); x.add_argument("--area", required=True); x.add_argument("--q", required=True)
    x.add_argument("--a", required=True); x.add_argument("--replaces", help="the id of the answer this one corrects")
    x = d.add_parser("cover", help="an area a business-context file already answers")
    x.add_argument("epic"); x.add_argument("--area", required=True); x.add_argument("--by", required=True)
    x = d.add_parser("show", help="the answers and each area, for the read-back (a read)"); x.add_argument("epic")
    x = d.add_parser("status", help="prints closed, open or exempt (a read); exit 1 when open"); x.add_argument("epic")
    x = d.add_parser("confirm", help="the human read the answers back and said yes")
    x.add_argument("epic"); x.add_argument("--by", required=True)
    x = d.add_parser("depth", help="how deep the interview goes: minimal (a fit record holds), targeted, detailed "
                                   "(the default: all eight areas) or integration (data, security and constraints "
                                   "answered by the human)")
    x.add_argument("epic"); x.add_argument("depth", choices=list(interview.DEPTHS))
    x = d.add_parser("close", help="fails unless every area the depth needs is answered or covered and the read-back is confirmed")
    x.add_argument("epic")
    p.set_defaults(f=cmd_interview)

    p = sp.add_parser("fit", help="record the quick lane's fit check for an epic (stages/quick.md); a quick story needs one that holds")
    p.add_argument("epic")
    for line, what in zip(interview.FIT_LINES, (
            "line 1: at most 3 stories, each one page, screen, endpoint, function or module, or plain text/style/config",
            "line 2: no new data store, no schema change",
            "line 3: no new or changed shared contract, no public endpoint",
            "line 4: no sign-in or payment flow change, no infrastructure")):
        p.add_argument(f"--{line}", required=True, choices=["yes", "no"], help=f"{what}: does it hold?")
    p.add_argument("--by", required=True); p.add_argument("--note", default="")
    p.set_defaults(f=cmd_fit)

    p = sp.add_parser("decision", help="defer / list / resolve human decisions")
    d = p.add_subparsers(dest="sub", required=True)
    x = d.add_parser("defer"); x.add_argument("story"); x.add_argument("question"); x.add_argument("--option", action="append"); x.add_argument("--by", default="agent")
    x = d.add_parser("list"); x.add_argument("--all", action="store_true")
    x = d.add_parser("decide", help="an agent's answer, only with a basis: <EP-id>#Q<nn>, business-context/<file>.md or architecture-principles/<file>.md")
    x.add_argument("id"); x.add_argument("answer"); x.add_argument("--basis", required=True)
    x.add_argument("--reason", required=True); x.add_argument("--by", required=True)
    x = d.add_parser("resolve", help="[human] answer a decision; asks for the passphrase at the terminal")
    x.add_argument("id"); x.add_argument("answer"); x.add_argument("--by", help=_BY)
    p.set_defaults(f=cmd_decision)

    p = sp.add_parser("attention", help="what waits for a human; desktop notification and a waiter that resumes "
                                        "only on a verified human authorization (it approves nothing)")
    d = p.add_subparsers(dest="sub", required=True)
    x = d.add_parser("list", help="every request for a human the state shows now"); x.add_argument("--json", action="store_true")
    for name, hlp in (("notify", "notify the human now (all pending, or the ids given)"),
                      ("wait", "notify, remind with backoff, and exit 0 only when each request is answered and verified; "
                               "3 timeout, 4 declined, 5 never notified, 6 answered without a verified authorization")):
        x = d.add_parser(name, help=hlp)
        x.add_argument("id", nargs="*", help="HA-... ids from `attention list` (default: everything pending)")
        x.add_argument("--dialog", action="store_true", help="also a modal dialog (macOS): Decline / Later, never approve")
        x.add_argument("--channel", choices=["auto", "macos", "linux", "stderr", "command", "off"], default=None)
        if name == "wait":
            x.add_argument("--timeout", type=float, default=86400, help="seconds (default 24 h); the request stays pending")
            x.add_argument("--remind", type=float, default=300, help="first reminder after this many seconds; doubles to 1 h")
            x.add_argument("--poll", type=float, default=5)
    x = d.add_parser("request", help="ask the human for a human-only command the state does not show (e.g. one the guard refused)")
    x.add_argument("command", help="the human-only command, e.g. \"profile set commands.sast 'semgrep --error'\"")
    x.add_argument("--why", required=True); x.add_argument("--subject", help="the story or epic it is for")
    x.add_argument("--scope", help="the authorization scope to expect, when known (e.g. commands.sast)")
    x = d.add_parser("withdraw", help="withdraw an agent's request (it grants nothing)"); x.add_argument("id")
    x = d.add_parser("execute", help="run the command one Approve & Execute click issued (single-use token, re-checked; "
                                     "the command still asks for Touch ID or the passphrase)")
    x.add_argument("token")
    d.add_parser("centre", help="the approval centre in your terminal: approve & execute, remind later or decline "
                                "each pending request (the fallback without a GUI)")
    p.set_defaults(f=cmd_attention)

    p = sp.add_parser("tier-gate", help="tier monotonicity check"); p.set_defaults(f=cmd_tier_gate)
    p = sp.add_parser("gate", help="all invariants (incl. scan); --release adds the re-check and sign-off (repo-wide, or --story <id>)")
    p.add_argument("--release", action="store_true")
    p.add_argument("--story", help="judge one story: its violations and the repo-wide checks; others are listed apart")
    p.add_argument("--check", action="store_true",
                   help="with --release --story: read whether the release gate passed on the story's current commit; runs and writes nothing")
    p.set_defaults(f=cmd_gate)

    p = sp.add_parser("adopt", help="Stage 00: inventory an existing codebase into baseline.json, open the adoption epic, create in-flight stories")
    p.add_argument("--product"); p.set_defaults(f=cmd_adopt)
    p = sp.add_parser("codemap", help="the codebase index: imports, dependents and tests per file (codemap.py)")
    q = p.add_subparsers(dest="sub", required=True)
    q.add_parser("build", help="build nu-sdlc/codemap.json for the current HEAD")
    x = q.add_parser("impact", help="a Blast-Radius suggestion: the paths, their dependents and the tests of both")
    x.add_argument("paths", nargs="+")
    p.set_defaults(f=cmd_codemap)
    p = sp.add_parser("tier", help="set a story's tier (Architect/QA seat); refuses to loosen")
    p.add_argument("id"); p.add_argument("tier", choices=list(artifacts.TIERS)); p.add_argument("--stage"); p.add_argument("--by")
    p.set_defaults(f=cmd_tier)
    p = sp.add_parser("depends", help="set a story's Depends-On list (Stage 08)")
    p.add_argument("id"); p.add_argument("--on", required=True, help="comma-separated story ids; empty string clears")
    p.set_defaults(f=cmd_depends)
    p = sp.add_parser("field", help="set a story's Blast-Radius (the paths or globs it may change, read by `plan`) "
                                     "or Traces (the requirements it delivers, read by the Stage 06 ticket check)")
    p.add_argument("id"); p.add_argument("key", choices=["Blast-Radius", "Traces"]); p.add_argument("value")
    p.set_defaults(f=cmd_field)

    p = sp.add_parser("log", help="append a deterministic event to the ledger (stage/agent audit trail)")
    p.add_argument("stage"); p.add_argument("agent"); p.add_argument("artifact_id", nargs="?", default="")
    p.add_argument("outcome", choices=list(memory.OUTCOMES)); p.add_argument("--note", default="")
    p.add_argument("--claimant", default="", help="parallel run: the worker's claimant name; renews its lease, "
                                                   "and refuses the write when the lease expired or another holds it")
    p.set_defaults(f=cmd_log)

    p = sp.add_parser("history", help="query the event ledger, or --summary for cycle-time/rework-rate")
    p.add_argument("--stage"); p.add_argument("--agent"); p.add_argument("--artifact-id", dest="artifact_id")
    p.add_argument("--limit", type=int); p.add_argument("--summary", action="store_true")
    p.set_defaults(f=cmd_history)

    p = sp.add_parser("doctor", help="is this machine and repo set up for supervised operation: the hooks' python, "
                                     "the guard hook, the human store, an enrolled human, a passphrase check (a read)")
    p.set_defaults(f=cmd_doctor)
    p = sp.add_parser("dashboard", help="write the delivery state as one self-contained HTML page (a read; "
                                        "records, not proof)")
    p.add_argument("--out", default=None, help="the page's path (default: nu-sdlc/dashboard.html)")
    p.add_argument("--watch", type=int, metavar="SECONDS", default=None,
                   help="render again every SECONDS until Ctrl-C; the page reloads itself on the same beat")
    p.set_defaults(f=cmd_dashboard)
    p = sp.add_parser("export", help="epics and stories as CSV or JSON for a tracker to import (a read)")
    p.add_argument("--format", choices=("csv", "json"), default="csv")
    p.add_argument("--out", default=None, help="a file to write (default: standard output)")
    p.set_defaults(f=cmd_export)
    p = sp.add_parser("backup", help="create: a timestamped, hashed copy of the state folder and ledger; verify: "
                                     "re-check a backup (both reads of the state; restore is a human's procedure)")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("create", help="copy nu-sdlc/ into a new nu-sdlc-backup-<time>/ under DEST, with MANIFEST.json")
    x.add_argument("dest", help="a folder outside the state folder (better: outside the repository and machine)")
    x = q.add_parser("verify", help="every file against the manifest, the copied ledger's hash chain, and how it "
                                    "stands to this repository's live ledger; exit 1 on a problem")
    x.add_argument("archive", help="a nu-sdlc-backup-<time>/ folder")
    x.add_argument("--expect-head", help="the chain head recorded elsewhere when the backup was taken")
    x.add_argument("--json", action="store_true")
    p.set_defaults(f=cmd_backup)
    p = sp.add_parser("stale", help="planning documents changed after a later stage used them (a read; exit 1 when any)")
    p.add_argument("epic", nargs="?", default=None)
    p.set_defaults(f=cmd_stale)
    p = sp.add_parser("feedback", help="a person's comment on an epic, story or review, for the agents that work on it next")
    fsub = p.add_subparsers(dest="sub", required=True)
    q = fsub.add_parser("add", help="record a comment")
    q.add_argument("id"); q.add_argument("text"); q.add_argument("--by", default=None)
    q = fsub.add_parser("list", help="the comments, oldest first")
    q.add_argument("id", nargs="?", default=None)
    p.set_defaults(f=cmd_feedback)

    p = sp.add_parser("scan", help="deterministic agent-contract / secret / hand-written-state checks")
    p.set_defaults(f=cmd_scan)

    p = sp.add_parser("hooks", help="install / refresh the Claude Code hooks in .claude/settings.json")
    h = p.add_subparsers(dest="sub", required=True)
    h.add_parser("install")
    p.set_defaults(f=cmd_hooks)

    p = sp.add_parser("install", help="(re)install agents, skills, stage registry and hooks into this product repo; --user installs agents+skills into ~/.claude for every repo")
    p.add_argument("--assets"); p.add_argument("--no-hooks", action="store_true")
    p.add_argument("--user", action="store_true", help="install into ~/.claude (all repos) instead of this repo")
    p.add_argument("--hooks", action="store_true", help="with --user: also install the hooks user-wide (they then guard every repo)")
    p.add_argument("--mcp", action="store_true", help="also merge the MCP servers of mcp/*.json (Stitch) into .mcp.json; off by default, they send prompts to an outside service")
    p.add_argument("--progress", action="store_true", help="also enable the third-party savvy-progress plugin in .claude/settings.json, pinned to a reviewed commit; off by default")
    p.add_argument("--flow", action="store_true", help="also enable the third-party savvy-flow plugin (tiered implementation workers, never reviewers) in .claude/settings.json, pinned to the same reviewed commit; off by default")
    p.add_argument("--by", help=f"with --assets, --mcp, --user, --progress or --flow, which are [human]: {_BY}")
    p.add_argument("--agents-md", action="store_true", help="also add or refresh the managed nu-sdlc block in AGENTS.md, which Codex, Hermes, Cursor and other agents read (commit it before review/floor)")
    p.add_argument("--remove-agents-md", action="store_true", help="remove the managed nu-sdlc block from AGENTS.md, keeping the rest of the file; changes nothing else")
    p.set_defaults(f=cmd_install)

    p = sp.add_parser("human", help="[human] enroll a human for the human-only actions, or audit the authorizations")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("enroll", help="once per human and repo, at a terminal; a later one needs an enrolled human (--by)")
    x.add_argument("--name", required=True); x.add_argument("--by", help=_BY)
    x = q.add_parser("audit", help="recompute the check value of every authorization (needs the passphrase); exit 1 on a failure")
    x.add_argument("--name", help="one human (default: every enrolled human)")
    x = q.add_parser("keychain", help="macOS: keep the passphrase in the login keychain, read behind Touch ID")
    k = x.add_subparsers(dest="kc", required=True)
    k.add_parser("enable", help="type the passphrase once; later actions ask for Touch ID").add_argument("--name", required=True)
    k.add_parser("disable", help="remove the keychain item; the passphrase is typed again").add_argument("--name", required=True)
    p.set_defaults(f=cmd_human)

    p = sp.add_parser("readiness", help="[human] approve the readiness matrix (governance digest) or a level-5 evidence anchor")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("approve", help="authorize with the passphrase or Touch ID; only the latest governance approval counts")
    x.add_argument("--by", help=_BY)
    x.add_argument("--anchor", metavar="FILE", help="a level-5 evidence anchor line (JSON) to approve and append")
    p.set_defaults(f=cmd_readiness)

    p = sp.add_parser("next", help="next story to work, or why to stop (exit 0 work, 3 awaiting human or session limit, 4 all done, 5 paused, 6 all claimed)")
    p.add_argument("--parallel", type=int, default=None, metavar="N", help="return up to N stories and claim each with a lease")
    p.add_argument("--claimant", default="", help="who claims the stories (required with --parallel)")
    p.set_defaults(f=cmd_next)
    p = sp.add_parser("plan", help="what can run now, what waits and why, what may run together, what waits for a human (a read, JSON)")
    p.add_argument("--epic", help="only the stories of this epic"); p.set_defaults(f=cmd_plan)
    p = sp.add_parser("graph", help="validate a proposed execution graph (JSON file) against policy; exit 1 when refused")
    p.add_argument("file"); p.add_argument("--previous", help="the plan it replaces: which tasks keep their evidence")
    p.add_argument("--epic", help="log the validated plan's hash on this epic")
    p.add_argument("--record", action="store_true",
                   help="also check the plan's `stages` against the registry's stage contracts and record it as the "
                        "epic's accepted plan (Stage 09's gate)")
    p.set_defaults(f=cmd_graph)
    p = sp.add_parser("agents", help="each agent's frontmatter joined with the stage registry and the seats (a read, JSON)")
    p.add_argument("--agent", help="one agent's row"); p.set_defaults(f=cmd_agents)
    p = sp.add_parser("release-claim", help="free a story claimed by `next --parallel`"); p.add_argument("story")
    p.add_argument("--claimant", default="", help="the claimant that holds the story; another holder's claim is refused")
    p.set_defaults(f=cmd_release_claim)
    p = sp.add_parser("merge-lock", help="the lease that serialises local merges in a parallel run")
    ml = p.add_subparsers(dest="merge_lock_cmd", required=True)
    q = ml.add_parser("acquire", help="take or renew the merge lock"); q.add_argument("--by", required=True); q.set_defaults(f=cmd_merge_lock_acquire)
    q = ml.add_parser("release", help="free the merge lock"); q.add_argument("--by", required=True); q.set_defaults(f=cmd_merge_lock_release)
    p = sp.add_parser("projects", help="the machine-wide list of repositories nu-sdlc manages (names and paths; "
                                       "each keeps its own state)")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("add", help="register the repository at --root"); x.add_argument("--name")
    x = q.add_parser("remove", help="take a project off the list (its state is untouched)"); x.add_argument("name")
    q.add_parser("list", help="every project: there, replaced (another project at its path) or missing, with story counts")
    p.set_defaults(f=cmd_projects)
    p = sp.add_parser("supervisor", help="the supervisor's own decisions as ledger verdicts (scripts/run.sh)")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("record", help="judge one decision file the supervisor wrote in its own folder and record the "
                                    "verdict under the reserved name; the file is removed")
    x.add_argument("file")
    p.set_defaults(f=cmd_supervisor)
    p = sp.add_parser("usage", help="model tokens and cost per run, as reported, and the budget (usage.py)")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("record", help="record one agent run's model usage; an absent number is unknown, not zero")
    x.add_argument("story", help="the story the run worked on, or '' for none"); x.add_argument("agent")
    x.add_argument("--model", required=True); x.add_argument("--provider")
    x.add_argument("--tokens-in"); x.add_argument("--tokens-out"); x.add_argument("--tokens-cached")
    x.add_argument("--usd", help="the run's cost in US dollars, when the provider reports one")
    x.add_argument("--duration-sec")
    x.add_argument("--source", default="agent", help="agent | estimate: where the numbers came from (provider is record-run's alone)")
    x = q.add_parser("record-run", help="the supervisor's record of one session: the usage in the session's own "
                                        "json/stream-json result line, source provider; no result line records nothing")
    x.add_argument("log", help="the session's saved output"); x.add_argument("--story", default="")
    x.add_argument("--agent", default="nu-sdlc-supervisor")
    q.add_parser("show", help="totals by agent, model and story, the spend, the limits and the cost per Done story")
    q.add_parser("suggest-models", help="advisory: a model per class (light, standard, strong) from the scorecard, "
                                        "and the `profile set` commands a human runs to apply it; writes nothing")
    q.add_parser("scorecard", help="rework rate (failed share of ok/fail stage outcomes) per agent and per model, with cost")
    p.set_defaults(f=cmd_usage)
    p = sp.add_parser("routing", help="who owns a stage, the specialists it may invoke, where a failure goes (a read)")
    p.add_argument("stage"); p.set_defaults(f=cmd_routing)
    p = sp.add_parser("route", help="a stage failed for a story: retry (with which agent) or Blocked + deferred decision")
    p.add_argument("stage"); p.add_argument("story"); p.add_argument("--note", default="")
    p.add_argument("--category", help="the kind of failure; the recovery strategy follows it (loop.FAILURE_STRATEGY)")
    p.add_argument("--key", help="an idempotency key: the same key routed twice for a stage and story counts once")
    p.set_defaults(f=cmd_route)
    p = sp.add_parser("pause", help="[human] stop `nu-sdlc next` until resume"); p.add_argument("--by", help=_BY); p.add_argument("--note", default=""); p.set_defaults(f=cmd_pause)
    p = sp.add_parser("resume", help="[human] lift a pause"); p.add_argument("--by", help=_BY); p.set_defaults(f=cmd_resume)
    p = sp.add_parser("signoff", help="[human] record Operator-Signoff for a hard-gate story"); p.add_argument("story"); p.add_argument("--by", help=_BY); p.set_defaults(f=cmd_signoff)
    service_client.add_parser(sp)

    return ap


def main(argv: list[str] | None = None) -> int:
    a = build().parse_args(argv)
    if (rc := service_client.route(a)) is not None:     # a service-owned repo: the write is the service's
        return rc
    _log_isolation(Path(a.root))
    return a.f(a)


def _log_isolation(root: Path) -> None:
    """U3: when NU_SDLC_STATE names a state folder other than this checkout's own, one reserved-name record of
    the meeting (artifacts.isolation_verdict): `kept` in the shared state, `refused` or `crossed` in this
    repository's own state, never the foreign one. Bounded and best effort (memory.log_refusal); then a refused
    or crossed state refuses the command whatever the record did."""
    if (v := artifacts.isolation_verdict(root)) is None:
        return
    note, outcome, where = v
    if where is not None:
        prev = os.environ.get("NU_SDLC_STATE")
        try:
            if where == Path(root).resolve() / artifacts.STATE_DIR:
                os.environ.pop("NU_SDLC_STATE", None)
            else:
                os.environ["NU_SDLC_STATE"] = str(where)
            memory.log_refusal(root, artifacts.ISOLATION_STAGE, "", note, outcome=outcome)
        finally:
            if prev is None:
                os.environ.pop("NU_SDLC_STATE", None)
            else:
                os.environ["NU_SDLC_STATE"] = prev
    if not note.startswith(artifacts.ISOLATION_KEPT):
        artifacts.state_root(root)              # raises: the state folder is another project's


if __name__ == "__main__":
    sys.exit(main())
