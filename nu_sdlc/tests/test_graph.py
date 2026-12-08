"""The execution graph: the CLI refuses a proposed plan that skips policy, and keeps valid evidence
across a replan."""
import copy
import json

import pytest

from nu_sdlc import cli, graph, memory

SENSITIVE = ["*auth*", "*payment*", "*migration*"]


def plan_ui():
    """A simple UI correction: implement, test, review."""
    return {
        "objective": "fix the button label on the checkout page",
        "acceptance": ["the button reads Pay now"],
        "risk": ["ui"],
        "tasks": [
            {"id": "T1", "objective": "change label", "capability": "implement", "agent": "nu-frontend-engineer",
             "paths": ["web/checkout/Button.tsx"], "risk_tier": "autonomous", "evidence": ["unit test"]},
            {"id": "T2", "objective": "test", "capability": "test", "agent": "nu-qa-automation-engineer",
             "depends_on": ["T1"], "risk_tier": "autonomous"},
            {"id": "T3", "objective": "review", "capability": "code-review", "agent": "nu-code-reviewer",
             "depends_on": ["T2"], "risk_tier": "autonomous"},
            {"id": "TA", "objective": "accessibility check", "capability": "accessibility",
             "agent": "nu-accessibility-engineer", "depends_on": ["T1"], "risk_tier": "autonomous"},
        ],
    }


def plan_auth():
    p = plan_ui()
    p["risk"] = ["auth"]
    for t in p["tasks"]:
        t["risk_tier"] = "hard-gate"
    p["tasks"][0].update(agent="nu-backend-engineer", paths=["src/auth/session.py"])
    p["tasks"].append({"id": "T4", "objective": "security review", "capability": "security-review",
                       "agent": "nu-appsec-engineer", "depends_on": ["T1"], "risk_tier": "hard-gate"})
    p["tasks"].insert(0, {"id": "T0", "objective": "threat model", "capability": "threat-model",
                          "agent": "nu-security-architect", "risk_tier": "hard-gate"})
    p["tasks"][1]["depends_on"] = ["T0"]
    p["tasks"] = [t for t in p["tasks"] if t["id"] != "TA"]      # no UI in this request
    p["tasks"].append({"id": "T9", "objective": "release sign-off", "capability": "signoff", "agent": "human",
                       "depends_on": ["T3", "T4"], "risk_tier": "hard-gate"})
    return p


def check(p, seats=None):
    return graph.validate(p, sensitive_paths=SENSITIVE, seats=seats or {})


def test_a_simple_ui_plan_passes_with_layers():
    out = check(plan_ui())
    assert out["ok"], out["errors"]
    assert out["layers"] == [["T1"], ["T2", "TA"], ["T3"]] and out["min_tier"] == "autonomous"


def test_an_auth_plan_with_threat_model_and_security_review_passes():
    out = check(plan_auth())
    assert out["ok"], out["errors"]
    assert out["min_tier"] == "hard-gate"


def test_risk_understatement_is_refused():
    p = plan_auth()
    p["tasks"][1]["risk_tier"] = "autonomous"
    assert any("understates" in e for e in check(p)["errors"])


def test_sensitive_path_raises_the_minimum_even_when_the_request_says_ui():
    p = plan_ui()
    p["tasks"][0]["paths"] = ["src/payments/charge.py"]
    assert any("T1" in e and "understates" in e for e in check(p)["errors"])


def test_missing_risk_is_unknown_and_not_low():
    p = plan_ui()
    del p["risk"]
    out = check(p)
    assert out["min_tier"] == "async-review" and any("understates" in e for e in out["errors"])


def test_unknown_category_counts_as_sensitive_floor():
    p = plan_ui()
    p["risk"] = ["quantum-stuff"]
    assert check(p)["min_tier"] == "async-review"


def test_agent_outside_its_capability_is_refused():
    p = plan_ui()
    p["tasks"][0]["agent"] = "nu-code-reviewer"
    assert any("cannot take implement" in e for e in check(p)["errors"])


def test_an_agent_may_not_take_a_human_only_task():
    p = plan_ui()
    p["tasks"].append({"id": "T9", "objective": "sign off", "capability": "signoff", "agent": "nu-release-agent",
                       "depends_on": ["T3"], "risk_tier": "autonomous"})
    assert any("cannot take signoff" in e for e in check(p)["errors"])


def test_a_human_task_is_only_a_decision_or_a_signoff():
    p = plan_ui()
    p["tasks"][0]["agent"] = "human"
    assert check(p)["ok"] is False


def test_missing_code_review_is_refused():
    p = plan_ui()
    p["tasks"] = p["tasks"][:2]
    assert any("no code review" in e for e in check(p)["errors"])


def test_missing_security_review_on_a_sensitive_request_is_refused():
    p = plan_auth()
    p["tasks"] = [t for t in p["tasks"] if t["id"] != "T4"]
    assert any("no security review" in e for e in check(p)["errors"])


def test_missing_test_is_refused():
    p = plan_ui()
    p["tasks"][2]["depends_on"] = ["T1"]
    p["tasks"] = [t for t in p["tasks"] if t["id"] != "T2"]
    assert any("no test task" in e for e in check(p)["errors"])


def test_database_request_needs_the_database_engineer():
    p = plan_ui()
    p["risk"] = ["database"]
    for t in p["tasks"]:
        t["risk_tier"] = "async-review"
    assert any("nu-database-engineer" in e for e in check(p)["errors"])


def test_cycle_and_unknown_dependency_are_refused():
    p = plan_ui()
    p["tasks"][0]["depends_on"] = ["T3"]
    p["tasks"][1]["depends_on"].append("T99")
    errs = check(p)["errors"]
    assert any("cycle" in e for e in errs) and any("T99" in e for e in errs)


def test_self_review_by_the_same_agent_is_refused():
    # the capability table already keeps reviewers out of implementation; both rules report it
    p = plan_ui()
    p["tasks"][0]["agent"] = "nu-code-reviewer"
    errs = check(p)["errors"]
    assert any("own work" in e for e in errs) and any("cannot take implement" in e for e in errs)


def test_same_seat_review_is_refused():
    seats = {"QA": ["nu-code-reviewer", "nu-qa-automation-engineer"], "Engineering": ["nu-frontend-engineer"]}
    p = plan_ui()
    p["tasks"][0]["agent"] = "nu-frontend-engineer"
    assert check(p, seats)["ok"]
    seats["QA"].append("nu-frontend-engineer")
    seats["Engineering"] = []
    assert any("same seat" in e for e in check(p, seats)["errors"])


def test_parallel_tasks_on_overlapping_paths_are_refused():
    p = plan_ui()
    p["tasks"].append({"id": "T1b", "objective": "other", "capability": "implement", "agent": "nu-backend-engineer",
                       "paths": ["web/checkout/"], "risk_tier": "autonomous", "evidence": ["t"]})
    p["tasks"][1]["depends_on"] = ["T1", "T1b"]
    assert any("overlapping paths" in e for e in check(p)["errors"])
    p["tasks"][-1]["depends_on"] = ["T1"]                       # ordered: allowed
    assert check(p)["ok"], check(p)["errors"]


def test_editing_task_without_paths_cannot_run_beside_another():
    p = plan_ui()
    p["tasks"][0]["paths"] = []
    p["tasks"][0]["risk_tier"] = "async-review"
    p["tasks"].append({"id": "T1b", "objective": "other", "capability": "implement", "agent": "nu-backend-engineer",
                       "paths": ["api/x.py"], "risk_tier": "autonomous", "evidence": ["t"]})
    p["tasks"][1]["depends_on"] = ["T1", "T1b"]
    assert any("no paths declared" in e for e in check(p)["errors"])


def test_path_traversal_in_a_plan_is_refused():
    p = plan_ui()
    p["tasks"][0]["paths"] = ["../outside.py"]
    assert any("refused" in e for e in check(p)["errors"])


@pytest.mark.parametrize("bad", [{}, {"tasks": []}, {"tasks": "x"}, [], {"tasks": [{"id": "T1"}]}])
def test_malformed_plans_are_refused(bad):
    assert check(bad)["ok"] is False


def test_replan_keeps_unchanged_tasks_and_redoes_the_rest():
    old = plan_ui()
    new = copy.deepcopy(old)
    new["tasks"][1]["objective"] = "test, including the new edge case"
    r = graph.replan(old, new)
    assert r == {"keep": ["T1", "TA"], "redo": ["T2", "T3"], "dropped": []}


def test_cli_validates_and_logs_on_the_epic(repo, tmp_path):
    from nu_sdlc import artifacts
    epic = artifacts.new_artifact(repo, "epic", "E")
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan_ui()))
    assert cli.main(["--root", str(repo), "graph", str(f), "--epic", epic.id]) == 0
    assert any(e["note"].startswith("graph validated") for e in memory.read_events(repo, artifact_id=epic.id))
    bad = plan_ui()
    bad["tasks"][0]["agent"] = "nu-code-reviewer"
    f.write_text(json.dumps(bad))
    assert cli.main(["--root", str(repo), "graph", str(f)]) == 1
