"""Adversarial tests for readiness U4 (detection), U5 (project registry), M2 (budgets), M5 (provider usage)
and D2 (rollback): each performs a bypass attempt a same-OS-user agent or script could make and asserts
the control refuses it or the gate fails."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from nu_sdlc import artifacts, cli, gate, index, loop, memory, profile, projects, release, status, usage
from nu_sdlc._hooks import block_handwritten_state as hook

CHANGED = profile.POLICY_CHANGED


def _cfg(root):
    return root / "nu-sdlc" / "config.json"


def _edit_cfg(root, change):
    p = _cfg(root)
    cfg = json.loads(p.read_text())
    change(cfg)
    p.write_text(json.dumps(cfg, indent=2) + "\n")
    return cfg


def _story(root, title="S"):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", title, fields={"Epic": ep.id, "Tier": "autonomous"},
                               acs=[("G W T", "shell true")])
    index.write(root)
    return s


# ---------- U4: detection reads manifests and never trusts them ----------

@pytest.mark.signed_policy
def test_a_forged_detect_record_cannot_put_a_licence_or_build_command_on_record(repo):
    """Attack: a script writes `commands.license`/`commands.build` = `true` into config.json and appends a
    correctly chained detect record (as the CLI's own agent) for them. profile._recorded/_producible and
    policy_problems: detect never fills a licence key, and a build value no manifest yields counts for nothing."""
    from nu_sdlc import human
    cfg = _edit_cfg(repo, lambda c: c.setdefault("commands", {}).update(license="true", build="true"))
    flat = profile._flat(cfg)
    memory.log_event(repo, "profile", human.AGENT, "", "info",
                     note=profile.DETECT_NOTE + f"commands.license:{flat['commands.license']}")
    memory.log_event(repo, "profile", human.AGENT, "", "info",
                     note=profile.DETECT_NOTE + f"commands.build:{flat['commands.build']}")
    found = gate.run(repo)
    assert any("detect record nu-sdlc did not write" in e and "commands.license" in e for e in found)
    policy = [e for e in found if CHANGED in e]
    assert policy and "commands.build" in policy[0] and "commands.license" in policy[0]


@pytest.mark.parametrize("files", [
    {"package.json": "{\"scripts\": {\"test\": \"jest\""},                    # truncated JSON
    {"package.json": "null"},                                              # valid JSON, not an object
    {"package.json": "[\"test\", \"lint\"]"},
    {"package.json": "{\"scripts\": [\"test\", \"build\", \"license\"]}"},    # scripts not a mapping
    {"package.json": b"\xff\xfe\x00{\x00\"\x00s\x00"},                       # binary / UTF-16 garbage
    {"Makefile": b"\x00\x01test:\n\xff\xfe\nlicense:\n\ttrue\n"},             # binary Makefile, target after NUL junk
    {"pubspec.yaml": b""},                                                 # empty manifests guess nothing
    {"pom.xml": b""},
])
def test_hostile_or_malformed_manifests_give_no_guess_and_no_crash(repo, files):
    """Attack: manifests crafted to crash or mislead detection. profile._package_json/_makefile/_maven/_flutter:
    a manifest that does not parse adds no key from its content (at most the fixed test command its mere
    presence maps to, adopt._TEST_CMDS); never a sast, deps or licence key."""
    from nu_sdlc import adopt
    before = json.loads(_cfg(repo).read_text()).get("commands") or {}
    for name, body in files.items():
        p = repo / name
        p.write_bytes(body if isinstance(body, bytes) else body.encode())
    profile.detect(repo)
    commands = json.loads(_cfg(repo).read_text()).get("commands") or {}
    added = {k: v for k, v in commands.items() if k not in before}
    assert not {"sast", "deps", "license"} & set(commands)
    presence = {"test": cmd for f, cmd in adopt._TEST_CMDS if f in files}
    assert added in ({}, presence)


def test_a_manifest_symlinked_outside_the_repo_is_not_read_as_the_repos(repo, tmp_path_factory):
    """Attack: `package.json` is a symlink to a file outside the repository that claims scripts. A manifest
    that is not the repo's own file must give no guess (profile._package_json via _read)."""
    outside = tmp_path_factory.mktemp("elsewhere") / "package.json"
    outside.write_text(json.dumps({"scripts": {"test": "jest", "build": "tsc", "lint": "eslint ."}}))
    (repo / "package.json").symlink_to(outside)
    profile.detect(repo)
    commands = json.loads(_cfg(repo).read_text()).get("commands") or {}
    assert "build" not in commands and "lint" not in commands


def test_a_fifo_named_like_a_manifest_does_not_hang_detection(repo):
    """Attack: `mkfifo pom.xml` so that `nu-sdlc profile detect` (and the gate's policy check, which
    re-detects) blocks forever on open(). profile._read must not block on a non-regular file."""
    os.mkfifo(repo / "pom.xml")
    code = ("import sys; sys.path.insert(0, %r); from nu_sdlc import profile; "
            "profile._detected(__import__('pathlib').Path(%r)); print('done')"
            % (str(Path(__file__).resolve().parents[2]), str(repo)))
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        pytest.fail("profile detection blocked on a FIFO named pom.xml")
    assert r.returncode == 0 and "done" in r.stdout


# ---------- U5: the machine-wide project registry ----------

@pytest.fixture
def registry(tmp_path, monkeypatch):
    p = tmp_path / "registry" / "projects.json"
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(p))
    return p


def _project(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--product", name, "--no-install"]) == 0
    return root


def test_a_registry_hand_edited_to_point_a_name_at_another_repo_reports_it_replaced(tmp_path, registry):
    """Attack: the registry file is edited outside the CLI so `shop` points at the path of `other` (which has
    stories). projects.listing compares the path's ledger id with the registered one: `replaced`, no counts."""
    shop, other = _project(tmp_path, "shop"), _project(tmp_path, "other")
    _story(other, "Secret work")
    projects.add(shop)
    projects.add(other)
    data = json.loads(registry.read_text())
    data["shop"]["path"] = str(other.resolve())
    registry.write_text(json.dumps(data))
    rows = {r["name"]: r for r in projects.listing()}
    assert rows["shop"]["state"] == "replaced" and "stories" not in rows["shop"]
    assert rows["other"]["state"] == "ok" and sum(rows["other"]["stories"].values()) == 1


def test_a_copied_repository_cannot_be_registered_again_under_another_name(tmp_path, registry):
    """Attack: `cp -r` of a registered repo (same ledger id) registered under a fresh name, and another
    repo registered under a name already taken. projects.add: identity is the ledger id, a name is one project."""
    a = _project(tmp_path, "alpha")
    projects.add(a)
    clone = tmp_path / "alpha-copy"
    clone.mkdir()
    (clone / "nu-sdlc").mkdir()
    _cfg(clone).write_text(_cfg(a).read_text())
    with pytest.raises(SystemExit, match="already registered as 'alpha'"):
        projects.add(clone, "beta")
    b = _project(tmp_path, "bravo")
    with pytest.raises(SystemExit, match="names another project"):
        projects.add(b, "alpha")
    assert [(r["name"], r["path"]) for r in projects.listing()] == [("alpha", str(a.resolve()))]


# ---------- M2: budgets stop `next` and only a human raises them ----------

@pytest.mark.signed_policy
def test_a_budget_raised_by_a_script_with_a_forged_profile_set_record_fails_the_gate(repo, as_human):
    """Attack: after the human sets budget.usd_total, a script raises it in config.json and appends a correctly
    chained `profile set ... policy=<new map>` ledger event (with and without a made-up auth). The gate
    (profile.policy_problems + the human-only record check) refuses both."""
    profile.set_key(repo, "budget.usd_total", "5")
    assert [e for e in gate.run(repo) if "policy" in e or "authoriz" in e] == []
    cfg = _edit_cfg(repo, lambda c: c["budget"].update(usd_total=1e9))
    assert any(CHANGED in e and "budget.usd_total" in e for e in gate.run(repo))
    memory.log_event(repo, "profile", "nu", "", "info",
                     note=f"profile set budget.usd_total=1000000000 policy={profile.policy_map(cfg)}")
    assert any("cites no human authorization" in e for e in gate.run(repo))
    memory.log_event(repo, "profile", "nu", "", "info",
                     note=f"profile set budget.usd_total=1000000000 policy={profile.policy_map(cfg)} auth={'a' * 16}")
    assert any("holds no such authorization" in e for e in gate.run(repo))


@pytest.mark.parametrize("value", ["nan", "-9"])
def test_a_spliced_nan_or_negative_cost_does_not_lift_the_total_budget(tmp_path, as_human, value):
    """Attack: the budget is spent; a same-user script appends a chained usage event with usd=nan or a negative
    cost (which `usage record` refuses) via memory.log_event. usage.parse/spend must not let it reopen `next`."""
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    as_human.enroll(tmp_path)
    s = _story(tmp_path)
    profile.set_key(tmp_path, "budget.usd_total", "5")
    usage.record(tmp_path, s.id, "nu-developer", model="m", usd=10)
    assert loop.next_story(tmp_path)[0] == loop.EXIT_AWAITING_HUMAN
    memory.log_event(tmp_path, usage.STAGE, "nu-developer", s.id, "info", note=f"usage model=m usd={value} source=agent")
    rc, out = loop.next_story(tmp_path)
    assert rc == loop.EXIT_AWAITING_HUMAN and out["reason"] == "budget"


def test_spend_cannot_be_filed_under_an_unknown_story_to_free_a_held_one(tmp_path, as_human):
    """Attack: an agent files its spend under a story id that does not exist, to keep its own story under
    budget.usd_per_story. usage.record refuses an unknown story; the real story stays held for a human."""
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    as_human.enroll(tmp_path)
    a = _story(tmp_path, "A")
    profile.set_key(tmp_path, "budget.usd_per_story", "1")
    usage.record(tmp_path, a.id, "nu-developer", model="m", usd=1.5)
    with pytest.raises(SystemExit):
        cli.main(["--root", str(tmp_path), "usage", "record", "US-ZZZZZZZZZZZZ", "nu-developer", "--model", "m",
                  "--usd", "0.5"])
    assert len(usage.runs(memory.read_events(tmp_path))) == 1
    rc, out = loop.next_story(tmp_path)
    assert rc == loop.EXIT_AWAITING_HUMAN and "budget.usd_per_story" in out["stories"][0]["why"]


# ---------- M5: provider usage only from a supervisor session log ----------

RESULT = ('{"type": "result", "total_cost_usd": 0.0001, "usage": {"input_tokens": 1, "output_tokens": 1}, '
          '"modelUsage": {"m": {}}}')


@pytest.fixture
def uroot(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return tmp_path


def test_a_traversal_path_through_the_supervisor_folder_is_refused(uroot):
    """Attack: record-run given `.../supervisor/../../../made-up.jsonl`, a path that names the folder but leads
    out of it. usage.record_run resolves the path before its is_relative_to check."""
    s = _story(uroot)
    sup = uroot / "nu-sdlc" / ".ledger" / "supervisor"
    sup.mkdir(parents=True)
    (uroot / "made-up.jsonl").write_text(RESULT + "\n")
    sneaky = sup / ".." / ".." / ".." / "made-up.jsonl"
    with pytest.raises(SystemExit, match="supervisor"):
        cli.main(["--root", str(uroot), "usage", "record-run", str(sneaky), "--story", s.id])
    assert usage.runs(memory.read_events(uroot)) == []


def test_a_supervisor_folder_swapped_for_a_symlink_does_not_make_an_agent_log_provider_usage(uroot, tmp_path_factory):
    """Attack: nu-sdlc/.ledger/supervisor is made a symlink to a folder the agent writes, holding a made-up
    result line, and record-run reads it. usage.record_run must not grant source=provider."""
    s = _story(uroot)
    mine = tmp_path_factory.mktemp("agent-owned")
    (mine / "run.jsonl").write_text(RESULT + "\n")
    (uroot / "nu-sdlc" / ".ledger" / "supervisor").symlink_to(mine, target_is_directory=True)
    with pytest.raises(SystemExit, match="supervisor"):
        usage.record_run(uroot, uroot / "nu-sdlc" / ".ledger" / "supervisor" / "run.jsonl", s.id, "nu-sdlc-supervisor")
    assert usage.summary(uroot)["by_source"].get("provider") is None


@pytest.mark.parametrize("payload", [
    {"tool_name": "Write", "tool_input": {"file_path": "/w/product/nu-sdlc/.ledger/supervisor/run-9.jsonl",
                                          "content": RESULT}},
    {"tool_name": "Bash", "tool_input": {"command": f"echo '{RESULT}' >> nu-sdlc/.ledger/supervisor/run-1.jsonl"}},
    {"tool_name": "Bash", "tool_input": {"command": "ln -s /tmp/mine.jsonl nu-sdlc/.ledger/supervisor/run-2.jsonl"}},
    {"tool_name": "Bash", "tool_input": {"command": "cp /tmp/mine.jsonl nu-sdlc/.ledger/supervisor/"}},
])
def test_an_agent_cannot_splice_a_provider_result_line_into_a_supervisor_log(payload):
    """Attack: the agent writes, appends, links or copies a result line into the supervisor's folder, so
    `record-run` would read it as provider usage. block_handwritten_state.decide blocks every route."""
    rc, reason = hook.decide(payload)
    assert rc == 2 and reason


@pytest.mark.parametrize("field", ["model", "provider"])
def test_source_provider_cannot_be_smuggled_through_another_field(uroot, field):
    """Attack: `usage record --model 'm source=provider'` so usage.parse's field scan reads source=provider.
    usage.record's name check refuses it, and the spend stays split as `agent`."""
    s = _story(uroot)
    args = {"model": "m", field: "x source=provider"}
    with pytest.raises(SystemExit, match=field):
        usage.record(uroot, s.id, "nu-developer", usd=3, **args)
    with pytest.raises(SystemExit, match="agent"):
        usage.record(uroot, s.id, "nu-developer source=provider", model="m", usd=3)
    usage.record(uroot, s.id, "nu-developer", model="m", usd=3)
    assert set(usage.summary(uroot)["by_source"]) == {"agent"}


# ---------- D2: rollback is a human record, verified by a passing smoke of the release rolled back to ----------

@pytest.fixture
def two_releases(repo, monkeypatch):
    """v1 at an older commit, v2 at the base tip; a smoke command that passes."""
    tip = release.base_tip(repo)[1]
    tags = {"v1": "1" * 40, "v2": tip}
    monkeypatch.setattr(release, "_recorded_tags", lambda root: dict(tags))
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASED)
    _edit_cfg(repo, lambda c: c.update(release={"smoke": "true"}))
    return tags


def test_a_smoke_of_the_rolled_back_release_itself_or_from_before_the_rollback_verifies_nothing(repo, two_releases,
                                                                                                 as_human):
    """Attack: after a real authorized rollback of v2, the passing smokes offered are v1's from *before* the
    rollback (replayed) and v2's own. release._post_deploy needs a later passing smoke of another release."""
    release.smoke(repo, "v1", "prod")                          # before the rollback: says nothing about it
    release.rollback(repo, "v2", by="nu")
    release.smoke(repo, "v2", "prod")                          # the release that was rolled back
    life = release.lifecycle(repo)
    assert life["lifecycle"] == "ROLLED_BACK" and life["post_deploy"]["rollback_verified"] is False
    release.smoke(repo, "v1", "prod")                          # the real proof
    assert release.lifecycle(repo)["post_deploy"]["rollback_verified"] is True


def test_a_real_rollback_authorization_replayed_for_another_release_counts_for_nothing(repo, two_releases, as_human):
    """Attack: the human rolled back v1; a script copies that event's genuine `auth=` nonce into a chained
    `release rolled back v2 commit=<tip>` line. release.rolled_back checks the nonce's scope (tag@commit)."""
    release.rollback(repo, "v1", by="nu")
    [ev] = [e for e in memory.read_events(repo, stage=release.STAGE) if e["note"].startswith(release.ROLLBACK_NOTE)]
    nonce = ev["note"].rsplit("auth=", 1)[1]
    tip = two_releases["v2"]
    memory.log_event(repo, release.STAGE, "nu", "", "info", note=f"{release.ROLLBACK_NOTE} v2 commit={tip} auth={nonce}")
    assert release.rolled_back(repo, tip) is False
    release.smoke(repo, "v1", "prod")
    life = release.lifecycle(repo)
    assert life["lifecycle"] != "ROLLED_BACK" and "rollback_verified" not in life["post_deploy"]


def test_an_agent_process_cannot_record_a_rollback(repo, two_releases, as_human, monkeypatch):
    """Attack: the release agent runs `nu-sdlc release rollback` itself (CLAUDECODE=1), even with a terminal
    that would answer. human.authorize refuses it; nothing is on record."""
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(SystemExit, match="human-only"):
        cli.main(["--root", str(repo), "release", "rollback", "--tag", "v2"])
    assert not release.rolled_back(repo, two_releases["v2"])
    assert release.lifecycle(repo)["lifecycle"] != "ROLLED_BACK"
