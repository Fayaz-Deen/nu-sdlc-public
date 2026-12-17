"""Level-5 contract D2 (rollback verified|unverified): the first `release smoke` of another recorded release after
an authorized rollback writes one verdict on it under the reserved name; verified only when that smoke passed,
health did not fail, the environment is classified and the version probe showed the release rolled back to."""
import json

import pytest

from nu_sdlc import cli, deploy, human, memory, release, status

PROBE = 'echo "$NU_SDLC_COMMIT"'
NONCE = "a" * 16
NONCE2 = "c" * 16                               # a second authorization: nonces are unique per rollback


@pytest.fixture
def recorded(repo, monkeypatch):
    tip = release.base_tip(repo)[1]
    tags = {"v1": "1" * 40, "v2": tip, "v3": "3" * 40}
    monkeypatch.setattr(release, "_recorded_tags", lambda root: dict(tags))
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASED)
    # an authorization is valid only for NONCE (the human's `release rollback`); any other nonce is forged
    monkeypatch.setattr(human, "cited_problem", lambda root, n, *a, **k: None if n in (NONCE, NONCE2) else "forged")
    return tags


def set_release(repo, **keys):
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["release"] = {**(cfg.get("release") or {}), **keys}
    p.write_text(json.dumps(cfg, indent=2) + "\n")


def roll_back(repo, tag, commit, nonce=NONCE):
    memory.log_event(repo, "12-release", "nu", "", "info", note=f"release rolled back {tag} commit={commit} auth={nonce}")


def verdicts(repo):
    return [(e["agent"], e["outcome"], e["note"]) for e in memory.read_events(repo, stage="12-release")
            if e["note"].startswith("rollback ")]


def test_a_passing_probed_smoke_of_the_release_rolled_back_to_verifies_the_rollback(repo, recorded):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    out = release.smoke(repo, "v1", "prod")
    assert out["rollbacks_judged"] == 1
    assert verdicts(repo) == [("nu-sdlc", "info", f"rollback verified v2 commit={recorded['v2']} rollback={NONCE} "
                               f"to=v1 to_commit={'1' * 40} env=prod class=production reason=-")]
    release.smoke(repo, "v1", "prod")                         # one verdict per rollback, never a second
    assert len(verdicts(repo)) == 1


@pytest.mark.parametrize("keys,reason", [
    ({"smoke": "false", "version_probe": PROBE, "environments": {"prod": "production"}}, "smoke-failed"),
    ({"smoke": "true", "version_probe": "echo " + "9" * 40, "environments": {"prod": "production"}}, "wrong-commit"),
    ({"smoke": "true", "health": "false", "version_probe": PROBE, "environments": {"prod": "production"}},
     "health-failed"),
    ({"smoke": "true", "environments": {"prod": "production"}}, "no-probe"),
    ({"smoke": "true", "version_probe": PROBE}, "unclassified"),
])
def test_anything_short_of_proof_is_an_unverified_failure(repo, recorded, keys, reason):
    set_release(repo, **keys)
    roll_back(repo, "v2", recorded["v2"])
    release.smoke(repo, "v1", "prod")
    [(agent, outcome, note)] = verdicts(repo)
    assert agent == "nu-sdlc" and outcome == "fail"
    assert note.startswith(f"rollback unverified v2 commit={recorded['v2']} rollback={NONCE} to=v1 ")
    assert note.endswith(f" reason={reason}")


def test_only_the_first_smoke_of_another_release_judges(repo, recorded):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    release.smoke(repo, "v2", "prod")                         # a smoke of the rolled-back release judges nothing
    assert verdicts(repo) == []
    set_release(repo, smoke="false")
    release.smoke(repo, "v3", "prod")                         # the first smoke of another release: it failed
    set_release(repo, smoke="true")
    release.smoke(repo, "v1", "prod")                         # a later pass does not turn it into verified
    assert [v[1] for v in verdicts(repo)] == ["fail"]


def test_a_rollback_whose_first_later_smoke_went_unjudged_is_never_judged_late(repo, recorded, monkeypatch):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    monkeypatch.setattr(release, "judge_rollbacks", lambda *a, **k: 0)   # e.g. before this code existed
    release.smoke(repo, "v1", "prod")
    monkeypatch.undo()
    monkeypatch.setattr(human, "cited_problem", lambda root, n, *a, **k: None if n in (NONCE, NONCE2) else "forged")
    monkeypatch.setattr(release, "_recorded_tags", lambda root: dict(recorded))
    release.smoke(repo, "v3", "prod")
    assert verdicts(repo) == []


def test_each_authorized_rollback_gets_its_own_verdict_and_a_forged_one_none(repo, recorded):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    roll_back(repo, "v3", "3" * 40, nonce="b" * 16)        # an agent's forgery: its authorization does not check
    roll_back(repo, "v3", "3" * 40, nonce=NONCE2)
    release.smoke(repo, "v1", "prod")
    got = [(v[2].split()[2], v[2].split()[4]) for v in verdicts(repo)]
    assert got == [("v2", f"rollback={NONCE}"), ("v3", f"rollback={NONCE2}")]


def test_a_failing_verdict_write_never_changes_the_smoke_answer(repo, recorded, monkeypatch):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    real = memory.log_event

    def boom(root, stage, agent, aid, outcome, note="", **k):
        if note.startswith("rollback "):
            raise OSError("disk full")
        return real(root, stage, agent, aid, outcome, note=note, **k)
    monkeypatch.setattr(memory, "log_event", boom)
    out = release.smoke(repo, "v1", "prod")
    assert out["result"] == "ok" and "rollbacks_judged" not in out and verdicts(repo) == []


@pytest.mark.parametrize("note", [
    f"rollback verified v2 commit={'2' * 40} rollback={NONCE} to=v1 to_commit={'1' * 40} env=prod class=production reason=-",
    "rollback unverified v2", "rollback verifiedx",
])
def test_log_refuses_a_forged_verdict_under_any_name(repo, note):
    import argparse
    for agent in ("nu", "nu-dev"):
        a = argparse.Namespace(stage="12-release", agent=agent, artifact_id="", outcome="info", note=note, root=str(repo))
        with pytest.raises(SystemExit, match="evidence the CLI writes"):
            cli.cmd_log(a)
    assert verdicts(repo) == []


def test_a_verdict_under_another_name_is_not_counted_as_judged(repo, recorded):
    set_release(repo, smoke="true", version_probe=PROBE, environments={"prod": "production"})
    roll_back(repo, "v2", recorded["v2"])
    memory.log_event(repo, "12-release", "nu-dev", "", "info",   # written around the CLI: must not pre-empt the verdict
                     note=f"rollback unverified v2 commit={recorded['v2']} rollback={NONCE} to=v3 to_commit=x")
    release.smoke(repo, "v1", "prod")
    assert [v[:2] for v in verdicts(repo)] == [("nu-dev", "info"), ("nu-sdlc", "info")]
