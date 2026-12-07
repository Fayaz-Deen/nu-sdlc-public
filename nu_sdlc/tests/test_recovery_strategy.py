"""Strategy-based recovery: the failure's category picks who acts next; the same category twice
changes strategy; requirements and authorization failures go to a human at once; limits still hold."""
import pytest

from nu_sdlc import artifacts, cli, decisions, loop, memory
from nu_sdlc.tests.test_recovery import epic, root, story, write_registry  # noqa: F401  (fixture)


def test_category_routes_to_the_matching_specialist(root):  # noqa: F811
    s = story(root, epic(root))
    out = loop.route_failure(root, "11-verification", s.id, note="db not reachable", category="environment")
    assert out["action"] == "retry" and out["agent"] == "nu-environment-engineer" and out["category"] == "environment"
    assert "category=environment" in memory.read_events(root, artifact_id=s.id)[-1]["note"]


def test_same_category_twice_changes_strategy(root):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 4}})
    s = story(root, epic(root))
    first = loop.route_failure(root, "10-implementation", s.id, category="test-defect")
    second = loop.route_failure(root, "10-implementation", s.id, category="test-defect")
    assert first["agent"] == "nu-qa-automation-engineer" and first["action"] == "retry"
    assert second["action"] == "reassess" and "twice" in second["reason"]


def test_a_different_category_does_not_count_as_a_repeat(root):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 4}})
    s = story(root, epic(root))
    loop.route_failure(root, "10-implementation", s.id, category="test-defect")
    out = loop.route_failure(root, "10-implementation", s.id, category="implementation")
    assert out["action"] == "retry" and out["agent"] == "nu-developer"


def test_retry_limits_still_hold_with_categories(root):  # noqa: F811
    write_registry(root, {"10-implementation": {"on_fail": "nu-developer", "max_retries": 2}})
    s = story(root, epic(root))
    acts = [loop.route_failure(root, "10-implementation", s.id, category=c)["action"]
            for c in ("implementation", "environment", "implementation")]
    assert acts[-1] == "exhausted" and artifacts.find(root, s.id).status == "Blocked"


@pytest.mark.parametrize("category,reason", [("requirements", "requirements question"),
                                             ("authorization", "authorization failure")])
def test_requirements_and_authorization_go_to_a_human_at_once(root, category, reason):  # noqa: F811
    s = story(root, epic(root))
    out = loop.route_failure(root, "10-implementation", s.id, category=category)
    assert out["action"] == "exhausted" and out["attempt"] == 1
    d = next(d for d in decisions.load(root) if d["id"] == out["decision"])
    assert reason in d["question"]


def test_security_failure_raises_the_tier_and_never_lowers_it(root):  # noqa: F811
    s = story(root, epic(root), tier="autonomous")
    out = loop.route_failure(root, "11-verification", s.id, category="security")
    assert out["agent"] == "nu-appsec-engineer"
    assert artifacts.find(root, s.id).tier == "async-review"
    h = story(root, epic(root), tier="hard-gate")
    loop.route_failure(root, "11-verification", h.id, category="security")
    assert artifacts.find(root, h.id).tier == "hard-gate"


def test_unknown_category_is_refused_before_anything_is_written(root):  # noqa: F811
    s = story(root, epic(root))
    n = len(memory.read_events(root))
    with pytest.raises(SystemExit, match="not one of"):
        loop.route_failure(root, "10-implementation", s.id, category="whatever")
    assert len(memory.read_events(root)) == n


def test_cli_route_category(root, capsys):  # noqa: F811
    s = story(root, epic(root))
    assert cli.main(["--root", str(root), "route", "11-verification", s.id, "--category", "insufficient-evidence"]) == 0
    assert '"nu-qa-reviewer"' in capsys.readouterr().out


def test_without_a_category_routing_is_unchanged(root):  # noqa: F811
    s = story(root, epic(root))
    out = loop.route_failure(root, "10-implementation", s.id)
    assert "category" not in out and out["agent"] == "nu-developer"


# ---- performance intelligence: from the ledger only, advisory ----

def test_performance_counts_first_pass_and_categories(root):  # noqa: F811
    s = story(root, epic(root))
    memory.log_event(root, "10-implementation", "nu-backend-engineer", s.id, "fail", note="category=implementation x")
    memory.log_event(root, "10-implementation", "nu-backend-engineer", s.id, "ok")
    memory.log_event(root, "11-verification", "nu-code-reviewer", s.id, "ok")
    perf = memory.summary(root)["performance"]
    be = perf["by_agent"]["nu-backend-engineer"]
    assert be["ok"] == 1 and be["fail"] == 1 and be["first_pass_rate"] == 0.0 and be["success_rate"] == 0.5
    assert perf["by_agent"]["nu-code-reviewer"]["first_pass_rate"] == 1.0
    assert perf["failures_by_category"] == {"implementation": 1}
    assert "token or API cost" in perf["not_recorded"]
    assert "nu-sdlc" not in perf["by_agent"]
