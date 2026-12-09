"""nu-sdlc command line. `python3 -m nu_sdlc <command>`; see `--help` on each."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import (adopt, artifacts, branch, claims, decisions, floor, gate, hooks, human, index, install, interview, loop,
               memory, paths, pr, profile, release, reviews, scan, stages, status, tier, verify)


def _p(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True))


def cmd_init(a) -> int:
    root = Path(a.root)
    sr = artifacts.state_root(root)
    for d in ("epics", "stories", "reviews", ".ledger"):
        (sr / d).mkdir(parents=True, exist_ok=True)
    cfgp = sr / "config.json"
    if not cfgp.exists():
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
        }, indent=2) + "\n")
    index.write(root)
    found = [r["key"] for r in profile.detect(root) if r["source"].startswith("detected")]
    print(f"profile: {len(found)} key(s) detected ({', '.join(found) or 'none'}); see `nu-sdlc profile show`")
    if (said := human.offer_enrollment(root)):      # before the install: an install from --assets needs the human
        print(said)
    print(f"initialised {sr}")
    if not a.no_install:
        _p(install.install(root, a.assets, with_hooks=not a.no_hooks))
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
    root = Path(a.root)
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
    for e in artifacts.load_all(root, "epic"):
        print(f"  {e.id}  {status.completion(root, e.id, paths_cache=shared):<18} {e.title}")
    by_story = status.reviews_by_story(root)
    for s in stories:
        v = sum(1 for ac in s.acs if ac.passed)
        found = len(reviews.open_findings(root, s, by_story.get(s.id, []), shared)) if s.status not in artifacts.CLOSED else 0
        print(f"  {s.id}  {s.status:<12} {s.tier or '-':<13} ACs {v}/{len(s.acs)}"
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
        _p(release.lifecycle(Path(a.root)))
    elif a.sub == "rollback":
        _p(release.rollback(Path(a.root), a.tag, by=a.by))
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
    for e in errs:
        print(f"  [FAIL] {e}")
    if others:
        print("other stories (they do not fail this one):")
        for e in others:
            print(f"  [OTHER] {e}")
    label = ("gate" + (" --release" if a.release else "") + (f" --story {a.story}" if a.story else "")
             + (" --check" if a.check else ""))
    print(f"{label}: {'PASS' if not errs else 'FAIL'} ({len(errs)} violation(s))")
    return 1 if errs else 0


def cmd_adopt(a) -> int:
    out = adopt.adopt(Path(a.root), a.product)
    _p({**out, "profile": profile.detect(Path(a.root))})
    return 0


def cmd_tier(a) -> int:
    s = artifacts.set_tier(Path(a.root), a.id, a.tier)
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


def cmd_log(a) -> int:
    _refuse_reserved_agent(a.agent)
    if human.human_record(a.stage, a.outcome, a.note or "", a.artifact_id):
        raise SystemExit("this note reads as a human-only record; the command that does it writes it "
                         "(a human runs it at a terminal) - log a plain note instead")
    if (problem := loop.log_stage_problem(Path(a.root), a.stage)
            or loop.release_log_problem(Path(a.root), a.stage, a.artifact_id, a.outcome)):
        raise SystemExit(problem)
    if (problem := interview.log_problem(Path(a.root), a.stage, a.artifact_id, a.outcome)):
        raise SystemExit(problem)
    if (problem := _stage_contract_problem(Path(a.root), a)):
        raise SystemExit(problem)
    event = memory.log_event(Path(a.root), a.stage, a.agent, a.artifact_id, a.outcome, note=a.note or "")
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
    if a.user:
        _p(install.install_user(a.assets, with_hooks=a.hooks, root=Path(a.root), by=a.by))
        return 0
    _p(install.install(Path(a.root), a.assets, with_hooks=not a.no_hooks, with_mcp=a.mcp, with_progress=a.progress,
                       by=a.by))
    return 0


def cmd_human(a) -> int:
    root = Path(a.root)
    if a.sub == "enroll":
        _p(human.enroll(root, a.name, by=a.by))
        return 0
    failures, checked = human.audit(root, a.name)
    for f in failures:
        print(f"  [FAIL] {f}")
    print(f"human audit: {'PASS' if not failures else 'FAIL'} ({checked} authorization(s) checked, "
          f"{len(failures)} failure(s))")
    return 1 if failures else 0


def cmd_next(a) -> int:
    if a.parallel is None:
        rc, out = loop.next_story(Path(a.root))
    else:
        if not a.claimant:
            raise SystemExit("next --parallel needs --claimant <name>")
        rc, out = loop.next_stories(Path(a.root), a.parallel, a.claimant)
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
    if a.epic and out["ok"]:
        artifacts.find(root, a.epic)                       # an unknown id is refused before anything is written
        memory.log_event(root, "loop", floor.AGENT, a.epic, "info",
                         note=f"graph validated sha256={out['sha256']} tasks={len(plan['tasks'])} min_tier={out['min_tier']}")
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
    q.add_parser("state", help="the release lifecycle of the base tip (a read): RELEASE_NOT_READY, RELEASE_READY, "
                               "RELEASE_IN_PROGRESS, RELEASED, RELEASE_FAILED or ROLLED_BACK")
    p.set_defaults(f=cmd_release)

    p = sp.add_parser("profile", help="the repo profile: detect / show; set is [human]")
    q = p.add_subparsers(dest="sub", required=True)
    q.add_parser("detect"); q.add_parser("show")
    x = q.add_parser("set"); x.add_argument("key", choices=list(profile.KEYS)); x.add_argument("value")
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

    p = sp.add_parser("tier-gate", help="tier monotonicity check"); p.set_defaults(f=cmd_tier_gate)
    p = sp.add_parser("gate", help="all invariants (incl. scan); --release adds the re-check and sign-off (repo-wide, or --story <id>)")
    p.add_argument("--release", action="store_true")
    p.add_argument("--story", help="judge one story: its violations and the repo-wide checks; others are listed apart")
    p.add_argument("--check", action="store_true",
                   help="with --release --story: read whether the release gate passed on the story's current commit; runs and writes nothing")
    p.set_defaults(f=cmd_gate)

    p = sp.add_parser("adopt", help="Stage 00: inventory an existing codebase into baseline.json, open the adoption epic, create in-flight stories")
    p.add_argument("--product"); p.set_defaults(f=cmd_adopt)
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
    p.set_defaults(f=cmd_log)

    p = sp.add_parser("history", help="query the event ledger, or --summary for cycle-time/rework-rate")
    p.add_argument("--stage"); p.add_argument("--agent"); p.add_argument("--artifact-id", dest="artifact_id")
    p.add_argument("--limit", type=int); p.add_argument("--summary", action="store_true")
    p.set_defaults(f=cmd_history)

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
    p.add_argument("--by", help=f"with --assets, --mcp, --user or --progress, which are [human]: {_BY}")
    p.set_defaults(f=cmd_install)

    p = sp.add_parser("human", help="[human] enroll a human for the human-only actions, or audit the authorizations")
    q = p.add_subparsers(dest="sub", required=True)
    x = q.add_parser("enroll", help="once per human and repo, at a terminal; a later one needs an enrolled human (--by)")
    x.add_argument("--name", required=True); x.add_argument("--by", help=_BY)
    x = q.add_parser("audit", help="recompute the check value of every authorization (needs the passphrase); exit 1 on a failure")
    x.add_argument("--name", help="one human (default: every enrolled human)")
    p.set_defaults(f=cmd_human)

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

    return ap


def main(argv: list[str] | None = None) -> int:
    a = build().parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
