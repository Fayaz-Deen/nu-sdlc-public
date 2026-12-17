"""The proposed level-5 contracts: complete, grounded in the code, evaluable, and never level 5 while proposed."""
import ast
import datetime as dt
import hashlib
import importlib.util
import json
import math
import re
import subprocess
from pathlib import Path

import pytest

from nu_sdlc import ci, cli, memory

ROOT = Path(__file__).resolve().parents[2]
PROPOSED = ROOT / "docs/audit-100-readiness/level5-contracts.proposed.json"
SELECTORS = ("opportunity", "observation", "failure")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


es = _load("evidence_snapshot")
report = _load("evidence_report")
DOC = json.loads(PROPOSED.read_text())
CONTRACTS = DOC["contracts"]
MEASURABLE = {cid: c for cid, c in CONTRACTS.items() if c["measurable"]}
MATRIX = json.loads((ROOT / "docs/platform/readiness.json").read_text())

# The rules the file states (DOC["rules"]): failure-rate bound p, minimum days, misclassification share q.
CLASS = {"critical": (0.02, 60, 0.10), "security": (0.02, 60, 0.10), "process": (0.05, 30, 0.20),
         "operations": (0.10, 90, 0.30)}
START, END = dt.date(2026, 10, 1), "2027-01-09"          # 100 days


@pytest.fixture(autouse=True)
def _today_is_end(monkeypatch):
    """The evaluator's today is the synthetic window's end: fresh, and never in the future."""
    monkeypatch.setattr(es, "TODAY", lambda: dt.date.fromisoformat(END))


# ---------- the file ----------

def test_every_criterion_has_exactly_one_proposed_contract():
    ids = [c["id"] for d in MATRIX["dimensions"] for c in d["criteria"]]
    assert sorted(CONTRACTS) == sorted(ids) and len(ids) == 48
    assert DOC["status"] == "proposed" and all(c["status"] == "proposed" for c in CONTRACTS.values())


@pytest.mark.parametrize("cid", sorted(CONTRACTS))
def test_each_contract_follows_the_stated_rules(cid):
    c = CONTRACTS[cid]
    p, days, q = CLASS[c["class"]]
    assert c["source"] == "ledger" and c["max_failure_rate"] == 0.0
    assert c["min_opportunities"] == math.ceil(3 / p - 1e-9)                       # rule of three
    assert c["min_period_days"] == (max(days, 90) if c["release"] else days)
    assert c["independent_validation"]["sample_size"] == math.ceil(math.log(0.05) / math.log(1 - q))
    assert c["independent_validation"]["reviewer_role"] in ("qa-lead", "security-reviewer", "sre")
    assert str(c["declared"]) <= str(c["window_start"]) and c["exclusions"]["items"] == []
    assert {k for k in es.REQUIRED if k not in c} == (set() if c["measurable"] else set(SELECTORS))
    if not c["measurable"]:
        assert c["gap"] and c["events_today"]          # no selector is invented; the gap is named


# ---------- selectors are grounded in the code ----------

def _cited_words(c):
    """Every word of every string literal (f-string parts included, docstrings and comments not) in the cited files."""
    words = set()
    for ref in c["code"]:
        path, name = ref.split(":")
        text = (ROOT / path).read_text()
        assert re.search(rf"^\s*(def {name}\(|{name}\s*(:[^=]*)?=)", text, re.M), f"{ref} names nothing"
        tree = ast.parse(text)
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                words.update(re.split(r"[\s=:{}()\[\],;]+", n.value))
    return words


@pytest.mark.parametrize("cid", sorted(MEASURABLE))
def test_every_selector_names_a_stage_agent_and_note_the_cited_code_writes(cid):
    c = MEASURABLE[cid]
    words = _cited_words(c)
    for key in SELECTORS:
        for field, value in c[key].items():
            for v in value if isinstance(value, list) else [value]:
                if field == "outcome":
                    assert v in memory.OUTCOMES
                    continue
                for token in filter(None, re.split(r"[\s=]+", v)):
                    assert token in words, f"{cid} {key}.{field}: {token!r} is not in {c['code']}"


def test_every_ci_state_is_either_observed_or_failed_for_d4():
    c = CONTRACTS["D4"]
    for state in ci.STATES:
        ev = {"stage": "12-release", "agent": "nu-sdlc", "note": ci.note(state, "a" * 40, "", [])}
        assert es._matches(c["opportunity"], ev)
        assert es._matches(c["observation"], ev) != es._matches(c["failure"], ev), state
    assert not es._matches(c["opportunity"], {"stage": "12-release", "agent": "nu-sdlc",
                                               "note": ci.protection_note({"state": "x", "reason": "y", "required": []},
                                                                          "main", "a" * 40)})


def test_every_measurable_contract_counts_only_events_under_the_reserved_name():
    for cid, c in MEASURABLE.items():
        assert c["opportunity"]["agent"] == "nu-sdlc", cid
    with pytest.raises(SystemExit):
        cli._refuse_reserved_agent("nu-sdlc")        # `nu-sdlc log` cannot write them by hand


def test_a_prefix_list_means_one_of():
    assert es._matches({"note_prefix": ["a ", "b "]}, {"note": "b x"})
    assert not es._matches({"note_prefix": ["a ", "b "]}, {"note": "c x"})
    assert es._matches({"note_prefix": "a "}, {"note": "a x"})


def test_a_token_selector_reaches_a_field_in_the_middle_of_a_note():
    """IG8: `<field>_token` matches one whole word of the field, never a substring or a pattern."""
    ev = {"note": "guard refused tool=Bash reason=fallback"}
    assert es._matches({"note_token": "reason=fallback"}, ev)
    assert es._matches({"note_token": ["reason=R_RULE_1", "reason=fallback"]}, ev)
    for near in ("reason=fall", "reason=fallback-2", "eason=fallback", ".*", "reason=fallback "):
        assert not es._matches({"note_token": near}, ev), near
    assert not es._matches({"note_token": "reason=fallback"}, {"note": "xreason=fallback"})
    assert not es._matches({"note_token": "reason=fallback"}, {})
    assert es._matches({"note_prefix": "guard refused", "note_token": "tool=Bash"}, ev)


def test_a_tokens_selector_needs_every_word_ig3():
    """IG3: a re-verify that failed on the very commit the floor passed is one event and one selector."""
    sel = {"note_prefix": "release re-verify failed", "note_tokens": ["floor=ok", "same=yes"]}
    escape = {"note": f"release re-verify failed AC 1 commit={'a' * 40} floor=ok same=yes"}
    assert es._matches(sel, escape)
    for other in ("floor=ok same=no", "floor=fail same=yes", "floor=none same=no", ""):
        assert not es._matches(sel, {"note": f"release re-verify failed AC 1 commit={'a' * 40} {other}"}), other


# ---------- the contracts evaluate on a ledger written in the code's formats ----------

def _events():
    """What the measurable contracts count, in the notes the cited code writes, plus noise none may count."""
    sha = "b" * 40
    states = ["passing", "failed", "pending", "cancelled", "missing", "stale", "untrusted"]
    out = []
    for i in range(160):
        day = START + dt.timedelta(days=i * 100 // 160)
        ts = f"{day}T10:00:00Z"
        out.append(("12-release", "nu-sdlc", f"US-{i:04d}", "info", f"release re-verify ok commit={sha}", ts))
        out.append(("11-verification", "nu-sdlc", f"US-{i:04d}", "info", f"floor ok commit={sha}", ts))
        # R4, A2, S4 (verify.py, floor.py) and V3, V5 (reviews.py), in the notes the code writes
        out.append(("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                    f"acceptance check same ref=frozen checks={'d' * 16} frozen=same", ts))
        out.append(("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                    "tier check held required=async-review actual=async-review from=sensitive", ts))
        out.append(("11-verification", "nu-sdlc", f"US-{i:04d}", "info", "security checks complete=yes "
                    "tier=async-review secrets=ran required=sast,deps sast=pass deps=pass", ts))
        for word in ("independent", "bound"):
            out.append(("12-release", "nu-sdlc", f"US-{i:04d}", "info",
                        f"release review {word}=yes review=RV-{i:012d} reviewer=nu-code-reviewer commit={sha}", ts))
        if i < 64:
            out.append(("12-release", "nu-sdlc", f"US-{i:04d}", "info", ci.note(states[i % 7], sha, "", []), ts))
        if i < 32:
            out.append(("12-release", "nu-sdlc", "", "info",
                        f"post-deploy smoke ok v1.{i} env=staging class=staging commit={sha} deployed={sha[:12]} "
                        f"artifact=- health=ok reason=- smoke_sha256={'c' * 64} started={ts} invoker=-", ts))
    out.append(("12-release", "nu-sdlc", "", "info", f"release gate ok commit={sha}", f"{START}T11:00:00Z"))
    out.append(("12-release", "nu-sdlc", "US-0001", "info",
                f"ci-protection state=enforced branch=main commit={sha} reason=-", f"{START}T11:00:00Z"))
    for i in range(160):                          # the trust contracts' own records (test_trust_evidence.py)
        day = START + dt.timedelta(days=i * 100 // 160)
        ts = f"{day}T12:00:00Z"
        for row in TRUST_EVENTS + PLAN_EXEC_EVENTS:
            out.append((*row(i), ts))
        for cid, (n, rows) in {**COST_EVENTS, **PATHS_EVENTS, **ARCH_EVENTS, **EVALS_EVENTS, **R5_EVENTS, **E3_EVENTS, **R2_EVENTS, **M4_EVENTS, **M5_EVENTS, **U3_EVENTS, **U1_EVENTS, **A3_EVENTS, **U5_EVENTS, **E4_EVENTS, **C4_EVENTS, **U2_EVENTS, **U4_EVENTS}.items():   # the contract windows
            if i < n:
                out.extend((*row(i), ts) for row in rows)
    return out


# What each trust contract counts, one observed event per opportunity, in the notes the code writes
TRUST_EVENTS = [
    lambda i: ("human", "nu-sdlc", "", "info", f"auth-check ok action=pause by=nu checked={i} failures=0"),
    lambda i: ("service", "nu-sdlc", "", "info", f"service ran op=stage.log role=agent uid=50{i % 3} rc=0 deployment=ok"),
    lambda i: ("12-release", "nu-sdlc", "", "info", f"sbom check ok v{i} commit={'b' * 40} sha256={'c' * 12}"),
    lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info", "claim granted by=w1 until=2099-01-01T00:00:00Z"),
    lambda i: ("12-release", "nu-sdlc", "", "info", f"release record ok v{i} commit={'b' * 40} gate=ok gate_at=-"),
]
# What each cost/operations contract counts (M1 ...), as (opportunities, rows per opportunity); every row after
# the first is noise in the same stage that the contract must not count
COST_EVENTS = {
    "M1": (32, [lambda i: ("usage", "nu-sdlc", f"US-{i:04d}", "info", f"run usage recorded log=run-{i}.jsonl agent=nu-dev"),
                lambda i: ("usage", "nu-sdlc", f"US-{i:04d}", "info",
                           f"usage model=m in=1 out=1 usd=0.1 source=provider agent=nu-dev"),
                lambda i: ("usage", "nu-sdlc", f"US-{i:04d}", "info", f"run limit reset=-1 log=run-{i}.jsonl")]),
    "M2": (32, [lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info",
                           f"budget stop counted=all scope=story spent={i}.5 limit={i}.0 unknown=0"),
                lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info", "handed out")]),
    # C2: a torn line the next write resumed after; the same note under another name is a forgery, not counted
    "C2": (32, [lambda i: ("ledger", "nu-sdlc", "", "info",
                           f"resumed after crash chain=ok torn=partial line={i + 2} bytes={i + 7}"),
                lambda i: ("ledger", "nu-developer", "", "info",
                           f"resumed after crash chain=ok torn=partial line={i + 2} bytes={i + 7}")]),
    # D2: the verdict `release smoke` writes on a rollback; the human's rollback record is noise it must not count
    "D2": (32, [lambda i: ("12-release", "nu-sdlc", "", "info",
                           f"rollback verified v2.{i} commit={'b' * 40} rollback={i:016x} to=v1.{i} "
                           f"to_commit={'a' * 40} env=prod class=production reason=-"),
                lambda i: ("12-release", "nu", "", "info", f"release rolled back v2.{i} commit={'b' * 40} auth={i:016x}")]),
    # C1 (test_level5_c1.py): one route verdict per routed failure, a retry or an exhaustion; the same note under
    # another name, the route's own `fail` and its `exhausted after` record are noise C1 must not count
    "C1": (32, [lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info",
                           f"route verdict ok stage=10-implementation attempt={1 + i % 2} max=1 category=tool "
                           f"strategy=repair-environment action={('retry', 'exhausted')[i % 2]} "
                           f"blocked={('n/a', 'yes')[i % 2]}"),
                lambda i: ("loop", "nu-developer", f"US-{i:04d}", "info",
                           "route verdict ok stage=10-implementation attempt=1 max=1 category=tool "
                           "strategy=repair-environment action=retry blocked=n/a"),
                lambda i: ("10-implementation", "nu-developer", f"US-{i:04d}", "fail", "category=tool it broke"),
                lambda i: ("10-implementation", "nu-sdlc", f"US-{i:04d}", "deferred", f"exhausted after 2; decision D-{i}")]),
    # C3: a merge conflict routed back to Stage 10 (or Blocked for a human); the route's own `fail` and the
    # same verdict under another name are noise it must not count
    "C3": (32, [lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info",
                           f"conflict routed story=US-{i:04d} stage=10-implementation from=Verified "
                           f"to={'Blocked' if i % 4 == 3 else 'In_Progress'} back={'blocked' if i % 4 == 3 else 'yes'}"),
                lambda i: ("10-implementation", "nu-developer", f"US-{i:04d}", "fail", "merge conflict: calc.py"),
                lambda i: ("loop", "nu-integrator", f"US-{i:04d}", "info",
                           f"conflict routed story=US-{i:04d} stage=10-implementation from=Verified to=In_Progress back=yes")]),
}
COST_COUNTS = {cid: n for cid, (n, _) in COST_EVENTS.items()}
TRUST_COUNTS = {"S1": 160, "S5": 160, "S6": 160, "E2": 160, "D1": 161}   # D1 also counts the `release gate ok` above
# the planning and execution contracts (test_level5_plan_exec.py), one observed event each per opportunity
PLAN_EXEC_EVENTS = [
    lambda i: ("01-clarify", "nu-sdlc", f"EP-{i:04d}", "ok", "interview closed: 8 answer(s), depth detailed"),
    lambda i: ("loop", "nu-sdlc", f"EP-{i:04d}", "info", f"graph validated sha256={'e' * 64} tasks=4 min_tier=autonomous"),
    lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info", "fenced write allowed by=w1"),
    # E1 (test_level5_next.py): a `next` decision a day, work or a stop, alternately
    lambda i: (("loop", "nu-sdlc", f"US-{i:04d}", "info", f"next work rc=0 stories=1 first=US-{i:04d} claimant=- check=ok")
               if i % 2 else ("loop", "nu-sdlc", "", "info", "next stop reason=all-done rc=4 claimant=w1 check=ok")),
]
PLAN_EXEC_COUNTS = {"R1": 160, "R3": 160, "E5": 160, "E1": 160}
# A1 (test_level5_a1.py): one path verdict per story per decision, every form observed - `done=no` at a
# decision (a refusal there is the check working), `done=yes` at the re-check, `reason=unmeasured` observed;
# the second row is noise in the same stage, under another name, that A1 must not count
_A1_NOTES = ["ok story={s} done=no commit={c}", "refused reason=undeclared story={s} done=no commit={c}",
             "ok story={s} done=yes commit={c}", "refused reason=unmeasured story={s} done=yes commit=-"]
PATHS_EVENTS = {
    "A1": (128, [lambda i: ("12-release", "nu-sdlc", f"US-{i:04d}", "info",                # half are refusals, not counted
                           "release paths " + _A1_NOTES[i % 4].format(s=f"US-{i:04d}", c="b" * 40)),
                lambda i: ("12-release", "nu-developer", f"US-{i:04d}", "info",       # a copy under another name
                           f"release paths ok story=US-{i:04d} done=yes commit={'b' * 40}")]),
    # V4 (test_level5_v4.py): every floor run's check states; a clean run, a flake whose raise held, a test that
    # failed twice. The rows after the first are noise: the same note under another name, and a run with no test
    "V4": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info", "check states " + (
                    "test=pass lint=off flaky=- tier=autonomous held=-", "test=flaky lint=pass flaky=test "
                    "tier=async-review held=yes", "test=fail lint=pass flaky=- tier=autonomous held=-")[i % 3]),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",
                           "check states test=flaky flaky=test tier=autonomous held=no"),
                lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           "check states test=missing lint=off flaky=- tier=autonomous held=-")]),
}
PATHS_COUNTS = {cid: n for cid, (n, _) in PATHS_EVENTS.items()}
# A4 (test_level5_a4.py): one architecture-rules record per floor run with `architecture_rules` set, a pass
# with no hit and a fail with hits (or an unread diff) both held; the rows after the first are noise A4 must
# not count: the same note under another name, and the run's `floor` line
ARCH_EVENTS = {
    "A4": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           ("architecture rules held ran=yes rules=2 checked=3 matched=2 hits=0 floor=ok",
                            "architecture rules held ran=yes rules=2 checked=3 matched=2 hits=1 floor=fail",
                            "architecture rules held ran=no rules=2 checked=0 matched=0 hits=0 floor=fail")[i % 3]),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",       # a copy under another name
                           "architecture rules escaped ran=yes rules=2 checked=3 matched=2 hits=1 floor=ok"),
                lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info", f"floor ok commit={'b' * 40}")]),
}
ARCH_COUNTS = {cid: n for cid, (n, _) in ARCH_EVENTS.items()}
# A3 (test_level5_a3.py): one codebase-index freshness verdict per floor run whose architecture check read the
# index, fresh and rebuilt both observed (stale is the failure, test_level5_a3.py); the rows after the first are noise A3 must not count: the same
# note under another name, and the run's `floor` line
A3_EVENTS = {
    "A3": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           ("codemap index fresh decision=floor used=aaaaaaaaaaaa stored=aaaaaaaaaaaa head=aaaaaaaaaaaa",
                            "codemap index rebuilt decision=floor used=aaaaaaaaaaaa stored=none head=aaaaaaaaaaaa")[i % 2]),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",       # a copy under another name
                           "codemap index fresh decision=floor used=aaaaaaaaaaaa stored=aaaaaaaaaaaa head=aaaaaaaaaaaa"),
                lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info", f"floor ok commit={'b' * 40}")]),
}
A3_COUNTS = {cid: n for cid, (n, _) in A3_EVENTS.items()}
# O4 (test_level5_o4.py): one eval run judged against the threshold in force; the rows after the first are
# noise O4 must not count - a run with no key set, a refused record, and a copy under another name
EVALS_EVENTS = {
    "O4": (64, [lambda i: ("12-release", "nu-sdlc", "", "info",
                           f"evals ok pass_rate=0.9{i % 10}0 threshold=0.900 runs=6 repeat=3 commit={i:040x}"),
                lambda i: ("12-release", "nu-sdlc", "", "info",
                           f"evals unchecked pass_rate=0.500 threshold=- runs=6 repeat=3 commit={'b' * 40}"),
                lambda i: ("12-release", "nu-sdlc", "", "info", "evals refused reason=uncommitted commit=-"),
                lambda i: ("12-release", "nu-developer", "", "info",
                           f"evals fail pass_rate=0.100 threshold=0.900 runs=6 repeat=3 commit={'b' * 40}")]),
}
EVALS_COUNTS = {cid: n for cid, (n, _) in EVALS_EVENTS.items()}
# R5 (test_level5_r5.py): R4's `acceptance check` with its `acs_same=` word, every observed form; each first row
# is also one more R4 opportunity. The rows after the first are noise R5 must not count: the same note under
# another name, and a note written before `acs_same=` existed under another name
R5_EVENTS = {
    "R5": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info", (
                    f"acceptance check same ref=frozen checks={'d' * 16} frozen=same acs_same=yes",
                    f"acceptance check same ref=run checks={'d' * 16} frozen=changed acs_same=added",
                    f"acceptance check changed ref=run checks={'d' * 16} frozen=changed decision=DC-{i:04d} "
                    "acs_same=no")[i % 3]),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",
                           f"acceptance check unfrozen ref=none checks={'d' * 16} frozen=none acs_same=none"),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",
                           f"acceptance check same ref=frozen checks={'d' * 16} frozen=same")]),
}
R5_COUNTS = {cid: n for cid, (n, _) in R5_EVENTS.items()}
# E3 (test_level5_e3.py): one `merge lease held` per merge lease taken, under the story it merges; the rows after the first are noise E3
# must not count - the release that ends the lease, and the same note (and an overlap) under another name
E3_EVENTS = {
    "E3": (64, [lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info", f"merge lease held by=nu-integrator-US-{i:04d} "
                           f"until=2099-01-01T00:00:00Z"),
                lambda i: ("loop", "nu-sdlc", "", "info", f"merge lease released by=nu-integrator-US-{i:04d}"),
                lambda i: ("loop", "nu-integrator", "", "info", "merge lease held by=w1 until=2099-01-01T00:00:00Z"),
                lambda i: ("loop", "nu-integrator", "", "info",
                           "merge lease overlap by=w2 holder=w1 until=2099-01-01T00:00:00Z")]),
}
E3_COUNTS = {cid: n for cid, (n, _) in E3_EVENTS.items()}
# R2: one trace verdict per advanced requirement document; a refusal, a copy under another name and a verdict
# at another stage are noise
R2_EVENTS = {
    "R2": (62, [lambda i: (("02-brd", "03-prd", "04-frd")[i % 3], "nu-sdlc", f"EP-{i:04d}", "info",
                           f"trace ok stage={('02-brd', '03-prd', '04-frd')[i % 3]} doc=docs/req.md "
                           "traces_to=01-clarify reason=- contracts=on"),
                lambda i: ("03-prd", "nu-sdlc", f"EP-{i:04d}", "info",
                           "trace refused stage=03-prd doc=docs/prd.md traces_to=02-brd reason=no-prior contracts=on"),
                lambda i: ("03-prd", "nu-prd-creator", f"EP-{i:04d}", "info",
                           "trace broken stage=03-prd doc=- traces_to=02-brd reason=no-doc contracts=off"),
                lambda i: ("05-architecture", "nu-sdlc", f"EP-{i:04d}", "info",
                           "trace broken stage=05-architecture doc=- traces_to=- reason=no-doc contracts=off")]),
}
R2_COUNTS = {cid: n for cid, (n, _) in R2_EVENTS.items()}
# M4 (test_level5_m4.py): one verdict per distinct measured record `usage suggest-models` answered; the rows
# after the first are noise M4 must not count - a `none` with no model measured, and a copy under another name
M4_EVENTS = {
    "M4": (64, [lambda i: ("usage", "nu-sdlc", "models", "info",
                           f"models suggest ok light=small standard=mid strong=big measured=3 digest={i:016x}"),
                lambda i: ("usage", "nu-sdlc", "models", "info", f"models suggest none measured=0 digest={i:016x}"),
                lambda i: ("usage", "nu-developer", "models", "info",
                           f"models suggest ok light=a standard=a strong=a measured=1 digest={i:016x}")]),
}
M4_COUNTS = {cid: n for cid, (n, _) in M4_EVENTS.items()}
# M5 (test_level5_m5.py): one verdict per provider usage record `usage record-run` wrote; the rows after the
# first are noise M5 must not count - the usage record itself and a copy under another name (M1's verdict is
# M1's evidence, test_level5_m5.py shows M5 never counts it)
M5_EVENTS = {
    "M5": (33, [lambda i: ("usage", "nu-sdlc", f"US-{i:04d}", "info",
                           f"provider usage verified log=run-{i}.jsonl agent=nu-dev"),
                lambda i: ("usage", "nu-sdlc", f"US-{i:04d}", "info",
                           f"usage model=m in=1 out=2 usd=0.1 source=provider agent=nu-dev"),
                lambda i: ("usage", "nu-developer", f"US-{i:04d}", "info",
                           f"provider usage verified log=run-{i}.jsonl agent=nu-dev")]),
}
M5_COUNTS = {cid: n for cid, (n, _) in M5_EVENTS.items()}
# U3 (test_level5_u3.py): one state-override check per command meeting a state folder outside its checkout, the
# shared state kept or another repository's refused; the rows after the first are noise U3 must not count - the
# same note under another name, and the same note in another stage
U3_EVENTS = {
    "U3": (96, [lambda i: ("isolation", "nu-sdlc", "", "info",
                           ("cross-project kept via=state-override check=git ids=same",
                            "cross-project refused via=state-override check=git ids=other",
                            "cross-project kept via=state-override check=git ids=unknown")[i % 3]),
                lambda i: ("isolation", "nu-developer", "", "fail",
                           "cross-project crossed via=state-override check=ledger-id ids=other"),
                lambda i: ("loop", "nu-sdlc", "", "fail",
                           "cross-project crossed via=state-override check=ledger-id ids=other")]),
}
U3_COUNTS = {cid: n for cid, (n, _) in U3_EVENTS.items()}
# U1 (test_level5_u1.py): one register verdict per init or adopt run; the rows after the first are noise U1 must
# not count - the same verdict under another name, and adopt's own `adopt: baseline written`
U1_EVENTS = {
    "U1": (64, [lambda i: ("register", "nu-sdlc", "", "info",
                           ("register verdict ok cmd=init step=install",
                            f"register verdict ok cmd=adopt stack={i % 3} tests=yes docs=1 ci=1 git=yes step=adopt")[i % 2]),
                lambda i: ("register", "nu-developer", "", "info", "register verdict ok cmd=init step=install"),
                lambda i: ("00-adopt", "nu-sdlc", f"EP-{i:04d}", "started", "adopt: baseline written")]),
}
U1_COUNTS = {cid: n for cid, (n, _) in U1_EVENTS.items()}
# U5 (test_level5_u5.py): one registry decision per `projects add|remove|list` meeting; the rows after the first are
# noise U5 must not count - the same note under another name, and the same note in another stage
U5_EVENTS = {
    "U5": (84, [lambda i: ("registry", "nu-sdlc", "", "info",
                           (f"registry add ok name=p{i} check=ledger-id ids=new",
                            f"registry add refused reason=replaced name=p{i}",
                            f"registry remove ok name=p{i} path=ok",
                            f"registry replaced name=p{i} shown=no via=list")[i % 4]),
                lambda i: ("registry", "nu-developer", "", "fail", f"registry replaced name=p{i} shown=yes via=list"),
                lambda i: ("loop", "nu-sdlc", "", "fail", f"registry replaced name=p{i} shown=yes via=list")]),
}
U5_COUNTS = {cid: n for cid, (n, _) in U5_EVENTS.items()}
# E4: one supervisor iteration judged against `next`'s exit code; a copy under another name and a refusal are noise
E4_EVENTS = {
    "E4": (32, [lambda i: ("loop", "nu-sdlc", "", "info",
                           ("supervisor step held next=0 did=launch ledger=agree",
                            "supervisor step held next=6 did=wait ledger=none")[i % 2]),
                lambda i: ("loop", "nu-sdlc", f"US-{i:04d}", "info", "handed out"),
                lambda i: ("loop", "nu-developer", "", "info", "supervisor step held next=0 did=launch ledger=none"),
                lambda i: ("loop", "nu-sdlc", "", "info", "supervisor record refused why=outside")]),
}
E4_COUNTS = {cid: n for cid, (n, _) in E4_EVENTS.items()}
# C4: one usage-limit or fast-death decision; IG6's `run limit`, a copy under another name and a refusal are noise
C4_EVENTS = {
    "C4": (32, [lambda i: ("loop", "nu-sdlc", "", "info",
                           (f"supervisor limit fallback model=default reset={1_900_000_000 + i} deaths=0 log=run-{i}.jsonl",
                            f"supervisor limit sleep model=claude-opus-5-5 reset=-1 deaths=1 log=run-{i}.jsonl",
                            f"supervisor limit gave-up model=default reset=- deaths=5 log=run-{i}.jsonl")[i % 3]),
                lambda i: ("usage", "nu-sdlc", "", "info", f"run limit reset=-1 log=run-{i}.jsonl"),
                lambda i: ("loop", "nu-developer", "", "info", "supervisor limit sleep model=m reset=-1 deaths=0 log=x"),
                lambda i: ("loop", "nu-sdlc", "", "info", "supervisor record refused why=malformed")]),
}
C4_COUNTS = {cid: n for cid, (n, _) in C4_EVENTS.items()}
# U2/U4 (test_level5_u2.py, test_level5_u4.py): one `detect judged` per detection, at the first floor run after
# it. U4's rows judge an extended ecosystem (`ext_held=`), so U2 counts them too (shared evidence); U2's own rows
# judge only Make/npm/Python/Go/Cargo. The rows after the first are noise neither may count - the same note under
# another name, the detection's own `detect verdict`, and a judgement with nothing to judge (`none`)
U4_EVENTS = {
    "U4": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           (f"detect judged held of={i:012x} ecosystem=gradle ok=test,lint notfound=- changed=- empty=- "
                            "ext=gradle ext_held=yes",
                            f"detect judged held of={i:012x} ecosystem=maven ecosystem=make ok=test notfound=- "
                            "changed=lint empty=- ext=maven ext_held=yes")[i % 2]),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",
                           f"detect judged wrong of={i:012x} ecosystem=dotnet ok=- notfound=test changed=- empty=- "
                           "ext=dotnet ext_held=no"),
                lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           f"detect judged none of={i + 1:012x} ecosystem=swiftpm ok=- notfound=- changed=test,build "
                           "empty=- ext=- ext_held=-")]),
}
U4_COUNTS = {cid: n for cid, (n, _) in U4_EVENTS.items()}
U2_EVENTS = {
    "U2": (64, [lambda i: ("11-verification", "nu-sdlc", f"US-{i:04d}", "info",
                           f"detect judged held of={i + 2:012x} ecosystem=python ok=test,lint notfound=- changed=- "
                           "empty=- ext=- ext_held=-"),
                lambda i: ("11-verification", "nu-developer", f"US-{i:04d}", "info",
                           f"detect judged wrong of={i + 2:012x} ecosystem=go ok=- notfound=lint changed=- empty=- "
                           "ext=- ext_held=-"),
                lambda i: ("profile", "nu-sdlc", "", "info",
                           f"detect verdict ecosystem=python filled=test:python:{i:08x} empty=-")]),
}
U2_COUNTS = {"U2": U2_EVENTS["U2"][0] + U4_COUNTS["U4"]}      # U4's judgements are U2's too


def _ledger(root: Path, lid: str, events):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                    "-q", "--allow-empty", "-m", "root"], check=True)
    (root / "nu-sdlc" / ".ledger").mkdir(parents=True)
    (root / "nu-sdlc" / "config.json").write_text(json.dumps({"ledger_id": lid}))
    prev = hashlib.sha256(f"nu-sdlc ledger {lid}".encode()).hexdigest()
    with (root / "nu-sdlc" / ".ledger" / "events.jsonl").open("ab") as f:
        for stage, agent, aid, outcome, note, ts in events:
            line = json.dumps({"agent": agent, "artifact_id": aid, "note": note, "outcome": outcome,
                               "stage": stage, "ts": ts, "prev": prev}).encode()
            f.write(line + b"\n")
            prev = hashlib.sha256(line).hexdigest()


@pytest.fixture
def world(tmp_path, monkeypatch, approver):
    monkeypatch.setattr(es, "ROOT", approver)          # where the test human approves anchors
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(tmp_path / "projects.json"))
    monkeypatch.setenv("NU_SDLC_EVIDENCE_ANCHORS", str(tmp_path / "anchors.jsonl"))
    monkeypatch.delenv("NU_SDLC_STATE", raising=False)
    _ledger(tmp_path / "repo", "lid-l5", _events())
    (tmp_path / "projects.json").write_text(json.dumps({"repo": {"path": str(tmp_path / "repo"), "ledger_id": "lid-l5"}}))
    return tmp_path


def _matrix(contracts):
    return {"version": "t", "hard_blockers": [], "dimensions": [{"name": "D", "criteria": [
        {"id": cid, "state": "implemented", "tests": ["a"], "adversarial": ["b"], "evidence_contract": c}
        for cid, c in contracts.items()]}]}


def _windowed(c, status):
    return {**c, "status": status, "declared": "2026-09-30", "window_start": START.isoformat()}


def _approve_anchor(line):
    """`nu-sdlc readiness approve --anchor` as the test human: the line counts only with its authorization."""
    from nu_sdlc import approvals
    approvals.approve(es.ROOT, "evidence", approvals.anchor_sha(line), "nu", anchor=line)


def _anchor(tmp_path, snap):
    val = {cid: {"reviewer_role": MEASURABLE[cid]["independent_validation"]["reviewer_role"],
                 "sampled": [o["id"] for o in g["opportunities"] if "uncounted" not in o]
                 [:MEASURABLE[cid]["independent_validation"]["sample_size"]],
                 "disagreements": []} for cid, g in snap["criteria"].items()}
    _approve_anchor({"snapshot_sha256": snap["sha256"], "by": "test human", "validation": val,
                     "ledger_heads": {r["ledger_id"]: r["ledger_head"] for r in snap["repos"]}})


def test_the_measurable_contracts_evaluate_and_meet_their_thresholds_when_activated(world):
    active = {cid: _windowed(c, "active") for cid, c in MEASURABLE.items()}
    snap = es.build(active, END)
    counts = {cid: g["counts"] for cid, g in snap["criteria"].items()}
    want = {"V1": 160, "D3": 32, "D4": 64, "R4": 160 + R5_COUNTS["R5"], "A2": 160, "S4": 160, "V3": 160, "V5": 160, **TRUST_COUNTS, **PLAN_EXEC_COUNTS, **COST_COUNTS,
            **PATHS_COUNTS, **ARCH_COUNTS, **EVALS_COUNTS, **R5_COUNTS, **E3_COUNTS, **R2_COUNTS, **M4_COUNTS, **M5_COUNTS, **U3_COUNTS, **U1_COUNTS, **A3_COUNTS, **U5_COUNTS, **E4_COUNTS, **C4_COUNTS, **U2_COUNTS, **U4_COUNTS}
    assert counts == {cid: {"opportunities": n, "observed": n, "failed": 0, "excluded": 0} for cid, n in want.items()}
    ids = {cid: {o["id"] for o in g["opportunities"]} for cid, g in snap["criteria"].items()}
    for a in ids:                    # no shared evidence, but where both contracts declare it (R4 and R5: one event)
        assert {b for b in ids if b != a and ids[a] & ids[b]} == set(MEASURABLE[a]["shares_evidence_with"]), a
    _anchor(world, snap)
    assert es.verify(_matrix(active), snap) == {cid: "" for cid in want}


def test_one_failure_refuses_level_5_under_the_rule_of_three(world):
    path = world / "repo" / "nu-sdlc" / ".ledger" / "events.jsonl"
    last = path.read_bytes().splitlines()[-1]
    ev = {"agent": "nu-sdlc", "artifact_id": "US-9999", "note": f"release re-verify failed AC 1 commit={'b' * 40}",
          "outcome": "fail", "stage": "12-release", "ts": "2026-12-01T10:00:00Z", "prev": hashlib.sha256(last).hexdigest()}
    with path.open("ab") as f:
        f.write(json.dumps(ev).encode() + b"\n")
    active = {"V1": _windowed(MEASURABLE["V1"], "active")}
    snap = es.build(active, END)
    _anchor(world, snap)
    assert "exceed the rate 0.0" in es.verify(_matrix(active), snap)["V1"]


def test_proposed_contracts_never_yield_level_5_even_with_an_anchored_snapshot_that_meets_them(world):
    proposed = {cid: _windowed(c, "proposed") for cid, c in MEASURABLE.items()}
    snap = es.build(proposed, END)
    _anchor(world, snap)
    out = es.verify(_matrix(proposed), snap)
    assert all(why == "insufficient evidence: contract is proposed, not active" for why in out.values())
    shipped = es.verify(_matrix(CONTRACTS), es.build(CONTRACTS, END))     # the file as written, all 48
    assert len(shipped) == 48 and all(why.startswith("insufficient evidence") for why in shipped.values())


def test_an_unmeasurable_contract_activated_by_mistake_is_refused(world):
    c = _windowed(CONTRACTS["S7"], "active")
    snap = es.build({"S7": c}, END)                 # no selectors: it matches every event, and is refused anyway
    _approve_anchor({
        "snapshot_sha256": snap["sha256"], "ledger_heads": {r["ledger_id"]: r["ledger_head"] for r in snap["repos"]},
        "validation": {"S7": {"reviewer_role": "qa-lead", "disagreements": [],
                              "sampled": [o["id"] for o in snap["criteria"]["S7"]["opportunities"][:29]]}}})
    assert es.verify(_matrix({"S7": c}), snap)["S7"] == \
        "insufficient evidence: contract lacks observation, opportunity, failure"


# ---------- review-checklist items that a test can hold (docs/audit-100-readiness/review-checklists.md) ----------

def test_no_contract_is_active_in_the_matrix_yet():
    """A tripwire: activating a contract edits this test too, so it is a reviewed change, never a side effect."""
    assert es.contracts(MATRIX) == {}


def test_only_the_ledger_is_an_evidence_source_and_the_anchor_lives_outside_the_repo(monkeypatch):
    monkeypatch.delenv("NU_SDLC_EVIDENCE_ANCHORS", raising=False)
    assert es.ALLOWED_SOURCES == ("ledger",)
    assert not es.anchors_path().resolve().is_relative_to(ROOT)


def test_every_critical_criterion_and_hard_blocker_names_tests():
    crit = {c["id"]: c for d in MATRIX["dimensions"] for c in d["criteria"]}
    for scope in MATRIX["qualification"]["scopes"].values():
        for cid in scope.get("critical", {}):
            assert crit[cid]["tests"] and crit[cid]["adversarial"], cid
    assert all(b["tests"] for b in MATRIX["hard_blockers"])


# ---------- the report ----------

def test_the_report_is_deterministic_and_never_awards_level_5(world, tmp_path, capsys):
    active = tmp_path / "active.json"
    active.write_text(json.dumps({"contracts": {cid: _windowed(c, "active") for cid, c in CONTRACTS.items()}}))
    report.main(["--contracts", str(active), "--end", END])
    first = capsys.readouterr().out
    report.main(["--contracts", str(active), "--end", END])
    assert capsys.readouterr().out == first
    rows = {line.split(" | ")[0].strip("| "): line for line in first.splitlines() if re.match(r"\| [A-Z]\d ", line)}
    assert len(rows) == 48
    assert "| 160 | 0 | 100 / 60 | 150 | 160 | thresholds met (contract active)" in rows["V1"]
    assert "not measurable" in rows["S7"]
    assert not any(re.search(r"\|\s*level 5", line, re.I) for line in rows.values())
    report.main(["--end", "2026-12-31"])                           # the proposed file: its window has not begun
    rows = [line for line in capsys.readouterr().out.splitlines() if line.startswith("| V1 ")]
    assert rows and "insufficient evidence: window 0 of 60 days; 0 of 150 opportunities" in rows[0]
