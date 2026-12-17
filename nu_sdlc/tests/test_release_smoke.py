"""Post-deploy evidence (gap D3): after a human deploys a recorded release, `nu-sdlc release smoke` runs the
profile's `release.smoke` against a named environment and logs the result under the reserved name. A failing
smoke turns RELEASED into RELEASE_FAILED; a rollback is verified only by a passing smoke of the release rolled
back to. nu-sdlc itself deploys and reverts nothing."""
import json

import pytest

from nu_sdlc import cli, memory, release, status


def set_smoke(repo, cmd):
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["release"] = {"smoke": cmd}
    p.write_text(json.dumps(cfg, indent=2) + "\n")


@pytest.fixture
def recorded(repo, monkeypatch):
    """Two recorded releases: v1 at an older commit, v2 at the base tip."""
    tip = release.base_tip(repo)[1]
    tags = {"v1": "1" * 40, "v2": tip}
    monkeypatch.setattr(release, "_recorded_tags", lambda root: dict(tags))
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASED)
    return tags


def smokes(repo):
    return [e["note"] for e in memory.read_events(repo, stage="12-release") if e["note"].startswith("post-deploy")]


def test_no_smoke_command_runs_and_records_nothing(repo, recorded):
    with pytest.raises(SystemExit, match="release.smoke"):
        release.smoke(repo, "v2", "staging")
    assert smokes(repo) == []


def test_smoke_needs_a_recorded_release_and_a_plain_env_name(repo, recorded):
    set_smoke(repo, "true")
    with pytest.raises(SystemExit, match="no recorded release"):
        release.smoke(repo, "v9", "staging")
    with pytest.raises(SystemExit, match="--env"):
        release.smoke(repo, "v2", "prod; rm -rf /")
    assert smokes(repo) == []


def test_a_passing_smoke_is_post_deploy_evidence_for_the_tip(repo, recorded):
    set_smoke(repo, 'echo "$NU_SDLC_ENV $NU_SDLC_RELEASE_TAG $NU_SDLC_COMMIT" > smoke.out')
    out = release.smoke(repo, "v2", "staging")
    assert out["result"] == "ok"
    assert (repo / "smoke.out").read_text().split() == ["staging", "v2", recorded["v2"]]
    life = release.lifecycle(repo)
    assert life["lifecycle"] == "RELEASED"
    assert life["post_deploy"]["smoke"]["word"] == "ok" and life["post_deploy"]["smoke"]["env"] == "staging"


def test_a_failing_smoke_turns_released_into_release_failed(repo, recorded):
    set_smoke(repo, "echo health check 503; exit 1")
    assert cli.main(["--root", str(repo), "release", "smoke", "--tag", "v2", "--env", "prod"]) == 1
    life = release.lifecycle(repo)
    assert life["lifecycle"] == "RELEASE_FAILED"
    assert life["post_deploy"]["smoke"]["word"] == "failed"
    set_smoke(repo, "true")                                   # fixed in the environment, checked again
    assert cli.main(["--root", str(repo), "release", "smoke", "--tag", "v2", "--env", "prod"]) == 0
    assert release.lifecycle(repo)["lifecycle"] == "RELEASED"


def test_a_smoke_result_an_agent_writes_is_refused_or_ignored(repo, recorded):
    note = f"post-deploy smoke ok v2 env=prod commit={recorded['v2']}"
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "12-release", "nu-sdlc", "", "info", "--note", note])
    assert cli.main(["--root", str(repo), "log", "12-release", "nu-release-agent", "", "info", "--note", note]) == 0
    assert release.lifecycle(repo)["post_deploy"]["smoke"] is None    # only the CLI's own record counts


def test_a_rollback_is_verified_only_by_a_passing_smoke_of_another_release(repo, recorded, monkeypatch):
    tip = recorded["v2"]
    memory.log_event(repo, "12-release", "nu", "", "info", note=f"release rolled back v2 commit={tip} auth={'0' * 16}")
    monkeypatch.setattr(release, "rolled_back", lambda root, t: t == tip)
    life = release.lifecycle(repo)
    assert life["lifecycle"] == "ROLLED_BACK" and life["post_deploy"]["rollback_verified"] is False
    set_smoke(repo, "true")
    release.smoke(repo, "v1", "prod")
    assert release.lifecycle(repo)["post_deploy"]["rollback_verified"] is True


def test_a_forged_rollback_record_verifies_nothing(repo, recorded):
    tip = recorded["v2"]
    memory.log_event(repo, "12-release", "nu", "", "info", note=f"release rolled back v2 commit={tip} auth={'0' * 16}")
    set_smoke(repo, "true")
    release.smoke(repo, "v1", "prod")
    post = release.lifecycle(repo)["post_deploy"]
    assert "rollback_verified" not in post                      # no authorized rollback of the tip on record


def test_rollback_says_it_reverts_nothing(repo, monkeypatch):
    monkeypatch.setattr(release, "_recorded_tags", lambda root: {"v1": "1" * 40})
    from nu_sdlc import human
    monkeypatch.setattr(human, "authorize", lambda *a, **k: "0" * 16)
    out = release.rollback(repo, "v1", by="nu")
    assert out["reverted"].startswith("nothing")


# ---------- roadmap 6.3: a failing release holds new work, hotfix work goes on ----------

def work(repo, origin=None):
    from nu_sdlc import artifacts, index
    ep = artifacts.new_artifact(repo, "epic", "E", fields={"Origin": origin} if origin else None)
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": ep.id, "Tier": "async-review" if origin else "autonomous"},
                               acs=[("it works", "shell true")])
    index.write(repo)
    return s.id


def test_a_failing_smoke_holds_new_work_and_lets_a_hotfix_through(repo, recorded):
    from nu_sdlc import loop
    normal = work(repo)
    set_smoke(repo, "exit 1")
    release.smoke(repo, "v2", "prod")
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN
    assert any(s["story"] == normal and "post-deploy smoke in prod" in s["why"] for s in out["stories"])
    fix = work(repo, origin="hotfix")
    rc, out = loop.next_story(repo)
    assert rc == loop.EXIT_WORK and out["story"] == fix


def test_a_passing_smoke_lifts_the_hold(repo, recorded):
    from nu_sdlc import loop
    normal = work(repo)
    set_smoke(repo, "exit 1")
    release.smoke(repo, "v2", "prod")
    set_smoke(repo, "true")
    release.smoke(repo, "v2", "prod")
    assert release.post_deploy_failure(repo) is None
    assert loop.next_story(repo)[1]["story"] == normal


def test_a_pass_in_another_environment_does_not_lift_a_production_hold(repo, recorded):
    """Attack: after production fails its smoke, a passing smoke against a test environment (which the agent
    can make pass) must not lift the hotfix-only hold; only that environment's own pass or a rollback can."""
    from nu_sdlc import loop
    normal = work(repo)
    set_smoke(repo, "exit 1")
    release.smoke(repo, "v2", "prod")
    set_smoke(repo, "true")
    release.smoke(repo, "v2", "staging")
    held = release.post_deploy_failure(repo)
    assert held and held["env"] == "prod"
    assert loop.next_story(repo)[1].get("story") != normal
    release.smoke(repo, "v2", "prod")
    assert release.post_deploy_failure(repo) is None


def test_an_authorized_rollback_lifts_the_hold_and_a_forged_one_does_not(repo, recorded, monkeypatch):
    tip = recorded["v2"]
    set_smoke(repo, "exit 1")
    release.smoke(repo, "v2", "prod")
    memory.log_event(repo, "12-release", "nu", "", "info", note=f"release rolled back v2 commit={tip} auth={'0' * 16}")
    assert release.post_deploy_failure(repo)["tag"] == "v2"          # no authorization behind the record
    monkeypatch.setattr(release, "rolled_back", lambda root, t: t == tip)
    assert release.post_deploy_failure(repo) is None


# ---------- D3: environments, version probe, health, staleness ----------

def set_release(repo, **keys):
    """The human-set `release.*` keys, written as `profile set` stores them."""
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["release"] = {**(cfg.get("release") or {}), **keys}
    p.write_text(json.dumps(cfg, indent=2) + "\n")


ENVS = {"qa": "test", "staging": "staging", "prod": "production"}
PROBE = 'echo "$NU_SDLC_COMMIT"'


def latest_note(repo):
    return smokes(repo)[-1]


def by_class(repo):
    return release.lifecycle(repo)["post_deploy"]["by_class"]


def test_a_passing_probed_smoke_verifies_the_deployment_in_its_class(repo, recorded, monkeypatch):
    import hashlib
    from nu_sdlc import deploy
    monkeypatch.setenv("USER", "ana")
    set_release(repo, smoke="echo SECRET-TOKEN-IN-COMMAND >/dev/null", environments=ENVS, version_probe=PROBE,
                health="true")
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "ok" and out["class"] == "production" and out["deployed"] == recorded["v2"]
    assert out["health"] == "ok" and out["invoker"] == "ana" and out["invoker_is_identity"] is False
    note = latest_note(repo)
    m = deploy._NEW.match(note)
    assert m and m["cls"] == "production" and m["deployed"] == recorded["v2"] and m["health"] == "ok"
    assert m["smoke_sha256"] == hashlib.sha256(b"echo SECRET-TOKEN-IN-COMMAND >/dev/null").hexdigest()
    assert "SECRET-TOKEN" not in note                     # the command's sha256, never its text
    assert m["invoker"] == "ana" and m["started"].endswith("Z") and m["tail"] is None
    classes = by_class(repo)
    assert classes["production"] == {"status": "verified", "environments": ["prod"], "deployed_and_verified": True}
    assert classes["staging"]["status"] == "missing" and classes["test"]["status"] == "missing"
    assert release.lifecycle(repo)["lifecycle"] == "RELEASED"


def test_a_failed_smoke_records_the_reason_and_a_bounded_tail(repo, recorded):
    from nu_sdlc import deploy
    set_release(repo, smoke="python3 -c \"print('x' * 5000)\"; printf 'line two\\tend\\n'; exit 3",
                environments=ENVS, version_probe=PROBE)
    out = release.smoke(repo, "v2", "staging")
    assert out["result"] == "failed" and out["reason"] == "smoke-failed"
    m = deploy._NEW.match(latest_note(repo))
    assert m and m["word"] == "failed" and m["reason"] == "smoke-failed"
    assert len(m["tail"]) <= deploy.TAIL_CHARS and "\t" not in m["tail"]
    assert by_class(repo)["staging"]["status"] == "failed"
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_FAILED"


def test_missing_evidence_verifies_nothing(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe=PROBE)
    post = release.lifecycle(repo)["post_deploy"]
    assert post["smoke"] is None
    assert all(v["status"] == "missing" and not v["deployed_and_verified"] for v in post["by_class"].values())
    assert post["environments"]["prod"] == {"class": "production", "status": "missing",
                                            "why": "no post-deploy record", "record": None}


def test_stale_evidence_is_not_verified(repo, recorded):
    import time
    from nu_sdlc import deploy
    set_release(repo, smoke="true", environments=ENVS, version_probe=PROBE)
    release.smoke(repo, "v2", "prod")
    tip = recorded["v2"]
    assert deploy.evidence(repo, tip)["by_class"]["production"]["status"] == "verified"
    later = time.time() + 25 * 3600                       # past the default 24h
    assert deploy.evidence(repo, tip, now=later)["by_class"]["production"]["status"] == "stale"
    set_release(repo, max_age_hours=48)                   # a human's policy widens it
    assert deploy.evidence(repo, tip, now=later)["by_class"]["production"]["status"] == "verified"
    # a release that is no longer the tip: its record is stale for the tip
    assert deploy.evidence(repo, "f" * 40)["by_class"]["production"]["status"] == "stale"


def test_a_smoke_of_an_older_release_is_stale_for_the_tip(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe=PROBE)
    release.smoke(repo, "v1", "prod")
    env = release.lifecycle(repo)["post_deploy"]["environments"]["prod"]
    assert env["status"] == "stale" and "not the base tip" in env["why"]


def test_an_environment_running_another_commit_fails_as_wrong_commit(repo, recorded):
    from nu_sdlc import loop
    normal = work(repo)
    set_release(repo, smoke="true", environments=ENVS, version_probe=f"echo {'a' * 40}")
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "failed" and out["reason"] == "wrong-commit" and out["deployed"] == "a" * 40
    assert f"deployed={'a' * 40}" in latest_note(repo) and "reason=wrong-commit" in latest_note(repo)
    assert by_class(repo)["production"]["status"] == "failed"
    assert release.lifecycle(repo)["lifecycle"] == "RELEASE_FAILED"
    rc, nxt = loop.next_story(repo)
    assert rc == loop.EXIT_AWAITING_HUMAN and any(s["story"] == normal for s in nxt["stories"])


def test_a_probe_that_prints_no_commit_fails_the_record(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe="echo not deployed yet")
    assert release.smoke(repo, "v2", "prod")["reason"] == "probe-failed"


def test_an_artifact_other_than_the_releases_sbom_fails_as_wrong_artifact(repo, recorded, monkeypatch):
    good, bad = "1" * 64, "2" * 64
    sbom = {"tag": "v2", "commit": recorded["v2"], "sha256": good, "format": "cyclonedx", "components": 1}
    monkeypatch.setattr(release, "sbom_results", lambda root: {"v2": sbom})
    set_release(repo, smoke="true", environments=ENVS, version_probe=f'echo "$NU_SDLC_COMMIT sha256:{bad}"')
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "failed" and out["reason"] == "wrong-artifact"
    set_release(repo, version_probe=f'echo "$NU_SDLC_COMMIT"; echo sha256:{good}')
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "ok" and out["artifact"] == f"sha256:{good}"
    assert by_class(repo)["production"]["status"] == "verified"


def test_a_failing_health_check_is_recorded_apart_and_verifies_nothing(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe=PROBE, health="exit 1")
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "ok" and out["health"] == "failed" and "health=failed" in latest_note(repo)
    env = release.lifecycle(repo)["post_deploy"]["environments"]["prod"]
    assert env["status"] == "failed" and env["why"] == "health-failed"


def test_a_forged_post_deploy_record_is_refused_or_ignored(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe=PROBE)
    tip = recorded["v2"]
    note = (f"post-deploy smoke ok v2 env=prod class=production commit={tip} deployed={tip} artifact=- health=ok "
            f"reason=- smoke_sha256={'0' * 64} started=2026-12-11T00:00:00Z invoker=ana")
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "12-release", "nu-sdlc", "", "info", "--note", note])
    assert cli.main(["--root", str(repo), "log", "12-release", "nu-release-agent", "", "info", "--note", note]) == 0
    assert by_class(repo)["production"]["status"] == "missing"          # only the CLI's own record counts


def test_recovery_after_a_wrong_deploy_needs_a_new_passing_matching_smoke(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS, version_probe=f"echo {'a' * 40}")
    release.smoke(repo, "v2", "prod")
    assert release.post_deploy_failure(repo)["env"] == "prod"
    set_release(repo, version_probe=PROBE)                    # the human redeployed the right commit
    assert release.smoke(repo, "v2", "prod")["result"] == "ok"
    assert release.post_deploy_failure(repo) is None
    assert by_class(repo)["production"]["status"] == "verified"
    assert release.lifecycle(repo)["lifecycle"] == "RELEASED"


def test_test_evidence_is_never_reported_as_production(repo, recorded):
    set_release(repo, smoke="true", environments={"qa": "test", "prod": "production"}, version_probe=PROBE)
    release.smoke(repo, "v2", "qa")
    post = release.lifecycle(repo)["post_deploy"]
    assert post["by_class"]["test"]["status"] == "verified"
    assert post["by_class"]["production"] == {"status": "missing", "environments": ["prod"],
                                              "deployed_and_verified": False}
    assert post["environments"]["qa"]["class"] == "test"


def test_an_unknown_environment_is_refused_when_environments_are_set(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS)
    with pytest.raises(SystemExit, match="unknown environment 'production'"):
        release.smoke(repo, "v2", "production")
    assert smokes(repo) == []


def test_without_environments_a_record_is_unclassified_and_never_verifies(repo, recorded):
    set_release(repo, smoke="true", version_probe=PROBE)
    out = release.smoke(repo, "v2", "prod")
    assert out["class"] == "unclassified" and "warning" in out
    post = release.lifecycle(repo)["post_deploy"]
    assert post["environments"]["prod"]["status"] == "unverified"
    assert not any(v["deployed_and_verified"] for v in post["by_class"].values())


def test_without_a_version_probe_a_passing_smoke_is_unverified(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS)
    release.smoke(repo, "v2", "prod")
    env = release.lifecycle(repo)["post_deploy"]["environments"]["prod"]
    assert env["status"] == "unverified" and "version probe" in env["why"]


def test_a_note_from_before_this_format_still_parses_and_never_verifies(repo, recorded):
    set_release(repo, smoke="true", environments=ENVS)
    memory.log_event(repo, "12-release", "nu-sdlc", "", "info",
                     note=f"post-deploy smoke ok v2 env=prod commit={recorded['v2']}")
    assert release.smoke_results(repo)[-1]["cls"] == "unclassified"
    assert release.lifecycle(repo)["post_deploy"]["environments"]["prod"]["status"] == "unverified"


@pytest.mark.parametrize("envs", [["prod"], {"prod": "live"}])
def test_hand_edited_environments_are_refused_in_plain_words(repo, recorded, envs):
    set_release(repo, smoke="true", environments=envs)
    with pytest.raises(SystemExit, match="release.environments|class"):
        release.smoke(repo, "v2", "prod")
    assert smokes(repo) == []


def test_a_hand_edited_max_age_is_refused_in_plain_words(repo, recorded):
    set_release(repo, smoke="true", max_age_hours="a day")
    with pytest.raises(SystemExit, match="max_age_hours"):
        release.lifecycle(repo)


@pytest.mark.usefixtures("as_human")
def test_a_human_sets_environments_and_max_age_with_profile_set(repo):
    from nu_sdlc import profile
    profile.set_key(repo, "release.environments", '{"prod": "production", "qa": "test"}')
    profile.set_key(repo, "release.max_age_hours", "12")
    eff = profile.effective(repo)
    assert eff["release_environments"] == {"prod": "production", "qa": "test"}
    assert eff["release_max_age_hours"] == 12.0
    assert profile.policy_problems(repo) == []
    with pytest.raises(SystemExit):
        profile.set_key(repo, "release.max_age_hours", "0")


@pytest.mark.parametrize("value", ['{"prod": "prod"}', '["prod"]', '{}', 'nope', '{"a b": "test"}'])
def test_release_environments_takes_known_classes_only(value):
    from nu_sdlc import profile
    with pytest.raises(SystemExit):
        profile.environments(value)
    assert profile.environments('{"prod": "production", "qa": "test"}') == {"prod": "production", "qa": "test"}


# ---------- D3: the probe's output is read strictly; an artifact without an SBOM is unverified ----------

@pytest.mark.parametrize("probe", [
    'echo "$NU_SDLC_COMMIT $NU_SDLC_COMMIT"',                              # two commits
    f'echo "$NU_SDLC_COMMIT {"b" * 40}"',                                  # two different commits
    'echo "deployed: $NU_SDLC_COMMIT"',                                    # noise before
    'echo "$NU_SDLC_COMMIT ok"',                                           # noise after
    'echo "v=$NU_SDLC_COMMIT"',                                            # the commit inside a longer token
    'echo "$NU_SDLC_COMMIT" | cut -c1-12',                                 # abbreviated
    'echo "$NU_SDLC_COMMIT" | tr a-f A-F',                                 # upper case
    f'echo "sha256:{"1" * 64} $NU_SDLC_COMMIT"',                           # digest first
    f'echo "$NU_SDLC_COMMIT sha256:{"1" * 64} sha256:{"2" * 64}"',          # two digests
    f'echo "$NU_SDLC_COMMIT sha256:{"1" * 63}"',                           # a short digest
    'printf ""',                                                           # nothing
])
def test_ambiguous_probe_output_fails_as_probe_failed(repo, recorded, probe):
    from nu_sdlc import deploy
    set_release(repo, smoke="true", environments=ENVS, version_probe=probe)
    out = release.smoke(repo, "v2", "prod")
    assert (out["result"], out["reason"], out["deployed"]) == ("failed", "probe-failed", None)
    m = deploy._NEW.match(latest_note(repo))
    assert m and m["reason"] == "probe-failed" and m["deployed"] == "-"
    assert by_class(repo)["production"]["status"] == "failed"


def test_probe_output_parses_one_full_commit_and_an_optional_digest():
    from nu_sdlc import deploy
    c40, c64, d = "a" * 40, "b" * 64, "sha256:" + "c" * 64
    assert deploy._probe(f"{c40}\n") == (c40, None)
    assert deploy._probe(f"  {c64}\n{d}\n") == (c64, d)
    assert deploy._probe(f"{c40} {d}") == (c40, d)
    for bad in (f"{c40}{d}", f"{c40}x", f"{c40} {c40}", f"{c40} {d} {d}", c40[:39], "g" * 40):
        assert deploy._probe(bad) == (None, None), bad


def test_a_release_with_an_sbom_needs_the_artifact_digest_to_verify(repo, recorded, monkeypatch):
    """Attack: with an SBOM on record, a probe that prints only the commit would otherwise verify the
    deployment without ever showing the environment runs the released artifact."""
    from nu_sdlc import deploy
    sbom = {"tag": "v2", "commit": recorded["v2"], "sha256": "2" * 64, "format": "cyclonedx", "components": 1}
    monkeypatch.setattr(release, "sbom_results", lambda root: {"v2": sbom})
    set_release(repo, smoke="true", environments=ENVS, version_probe='echo "$NU_SDLC_COMMIT"')
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "ok" and out["artifact"] == "missing"
    m = deploy._NEW.match(latest_note(repo))
    assert m and m["artifact"] == "missing"
    env = release.lifecycle(repo)["post_deploy"]["environments"]["prod"]
    assert env["status"] == "unverified" and "artifact digest" in env["why"]


def test_a_digest_without_an_sbom_on_record_is_recorded_unverified(repo, recorded, monkeypatch):
    from nu_sdlc import deploy
    monkeypatch.setattr(release, "sbom_results", lambda root: {})
    digest = "sha256:" + "1" * 64
    set_release(repo, smoke="true", environments=ENVS, version_probe=f'echo "$NU_SDLC_COMMIT {digest}"')
    out = release.smoke(repo, "v2", "prod")
    assert out["result"] == "ok" and out["artifact"] == "unverified"
    m = deploy._NEW.match(latest_note(repo))
    assert m and m["artifact"] == "unverified" and digest not in latest_note(repo)
    assert release.lifecycle(repo)["post_deploy"]["environments"]["prod"]["record"]["artifact"] == "unverified"
