"""scripts/readiness.py: levels come from test results, unknowns never get full credit, blockers deny 100."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("readiness", ROOT / "scripts" / "readiness.py")
readiness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(readiness)


def _matrix(criteria, blockers=()):
    return {"version": "t", "dimensions": [{"name": "D", "criteria": criteria}], "hard_blockers": list(blockers)}


def test_levels_follow_the_evidence():
    r = {"a": "passed", "b": "passed", "f": "failed"}
    lv = lambda c: readiness.level(c, r)[0]  # noqa: E731
    assert lv({"state": "missing"}) == 0 and lv({"state": "designed"}) == 1
    assert lv({"state": "implemented", "tests": []}) == 2                     # claimed, not shown
    assert lv({"state": "implemented", "tests": ["a", "f"]}) == 2             # one test fails
    assert lv({"state": "implemented", "tests": ["a", "gone"]}) == 2          # one test is missing
    assert lv({"state": "partial", "tests": ["a"]}) == 2
    assert lv({"state": "implemented", "tests": ["a"]}) == 3
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["f"]}) == 3
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["b"]}) == 4
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["b"], "sustained": "ops log"}) == 4  # typed text
    assert readiness.level({"id": "x", "state": "implemented", "tests": ["a"], "adversarial": ["b"]}, r,
                           frozenset({"x"}))[0] == 5                       # only a verified evidence contract


def test_na_without_an_approved_reason_counts_zero():
    m = _matrix([{"id": "x", "state": "na"}, {"id": "y", "state": "implemented", "tests": ["a"]}])
    assert readiness.score(m, {"a": "passed"})["dimensions"][0]["points"] == 3.0   # mean of 0 and 3
    m["dimensions"][0]["criteria"][0].update(na_reason="no UI", na_approved_by="owner")
    assert readiness.score(m, {"a": "passed"})["dimensions"][0]["points"] == 6.0   # left out of the mean


def test_a_failing_blocker_denies_one_hundred_even_at_full_points():
    m = _matrix([{"id": "x", "state": "implemented", "tests": ["a"], "adversarial": ["a"]}],
                [{"id": "HB", "text": "t", "tests": ["f"]}])
    m["dimensions"] = m["dimensions"] * 10
    out = readiness.score(m, {"a": "passed", "f": "failed"}, frozenset({"x"}))
    assert out["total"] == 100 and out["hundred_denied_by"] == ["HB"]


def test_the_shipped_matrix_is_valid_and_names_real_test_files():
    m = json.loads((ROOT / "docs" / "platform" / "readiness.json").read_text())
    assert len(m["dimensions"]) == 10
    for nid in readiness._node_ids(m):
        f = nid.split("::")[0]
        assert f.startswith("nu_sdlc/tests/") and nid.count("::") == 1


# ---------- attacks (readiness O3) ----------

_PROBE = '''import pytest


def test_real():
    pass


def test_real_but_longer():
    pass


def test_skipped():
    pytest.skip("not today")


@pytest.mark.xfail(reason="known")
def test_xfail():
    assert False


@pytest.mark.parametrize("n", [1, 2])
def test_param(n):
    assert n == 1
'''


def test_a_skipped_an_expected_failure_a_failing_case_or_a_look_alike_is_not_a_pass(tmp_path, monkeypatch):
    """The matrix names node ids; the score runs them. A name that only looks like a passing test, a test
    that skips itself, an expected failure, or one failing case of a parametrized test is no evidence."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_probe.py").write_text(_PROBE)
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    f = "tests/test_probe.py::"
    got = readiness.run_tests([f + n for n in ("test_real", "test_rea", "test_skipped", "test_xfail", "test_param",
                                               "test_gone")] + ["tests/test_none.py::test_real"])
    assert got == {f + "test_real": "passed", f + "test_rea": "missing", f + "test_skipped": "missing",
                   f + "test_xfail": "missing", f + "test_param": "failed", f + "test_gone": "missing",
                   "tests/test_none.py::test_real": "missing"}


def test_claims_written_into_the_matrix_raise_no_level_without_evidence():
    r = {"a": "passed", "b": "passed", "x": "missing", "f": "failed"}
    lv = lambda c: readiness.level(c, r)[0]  # noqa: E731
    assert lv({"state": "implemented", "tests": ["a"], "sustained": "ops log"}) == 3           # level 5 skips 4
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["x"], "sustained": "ops log"}) == 3
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["b", "f"]}) == 3        # one attack fails
    assert lv({"state": "partial", "tests": ["a"], "adversarial": ["b"], "sustained": "ops log"}) == 2
    assert lv({"state": "Implemented", "tests": ["a"]}) == 0 and lv({"state": "done", "tests": ["a"]}) == 0
    m = _matrix([{"id": "n", "state": "na", "na_reason": "no UI"}, {"id": "y", "state": "implemented", "tests": ["a"]}])
    assert readiness.score(m, r)["dimensions"][0]["points"] == 3.0        # n/a without an approver counts 0
