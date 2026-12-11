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
    assert lv({"state": "implemented", "tests": ["a"], "adversarial": ["b"], "sustained": "ops log"}) == 5


def test_na_without_an_approved_reason_counts_zero():
    m = _matrix([{"id": "x", "state": "na"}, {"id": "y", "state": "implemented", "tests": ["a"]}])
    assert readiness.score(m, {"a": "passed"})["dimensions"][0]["points"] == 3.0   # mean of 0 and 3
    m["dimensions"][0]["criteria"][0].update(na_reason="no UI", na_approved_by="owner")
    assert readiness.score(m, {"a": "passed"})["dimensions"][0]["points"] == 6.0   # left out of the mean


def test_a_failing_blocker_denies_one_hundred_even_at_full_points():
    m = _matrix([{"id": "x", "state": "implemented", "tests": ["a"], "adversarial": ["a"], "sustained": "y"}],
                [{"id": "HB", "text": "t", "tests": ["f"]}])
    m["dimensions"] = m["dimensions"] * 10
    out = readiness.score(m, {"a": "passed", "f": "failed"})
    assert out["total"] == 100 and out["hundred_denied_by"] == ["HB"]


def test_the_shipped_matrix_is_valid_and_names_real_test_files():
    m = json.loads((ROOT / "docs" / "platform" / "readiness.json").read_text())
    assert len(m["dimensions"]) == 10
    for nid in readiness._node_ids(m):
        f = nid.split("::")[0]
        assert f.startswith("nu_sdlc/tests/") and nid.count("::") == 1
