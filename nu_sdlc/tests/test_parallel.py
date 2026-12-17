"""Phase 4, parallel run: claims with a lease, locked ledger writes, the merge lock."""

import multiprocessing
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, branch, claims, index, loop, memory, status  # noqa: E402
from test_loop import epic, root, story  # noqa: E402,F401  (fixtures and the story helper)

# fork: the children inherit sys.path and the imported modules, whatever the platform default is
_MP = multiprocessing.get_context("fork")


def _ids(out):
    return [w["story"] for w in out["stories"]]


# ---------- next_stories ----------

def _br(path):
    return {"Blast-Radius": path}


def test_next_stories_returns_up_to_n_in_id_order_and_claims_them(root, epic):
    a, b, _c = (story(root, epic, t, fields=_br(f"src/{t}")) for t in "ABC")
    rc, out = loop.next_stories(root, 2, "w1")
    assert rc == loop.EXIT_WORK and _ids(out) == [a.id, b.id] and out["claimant"] == "w1"
    assert out["stories"][0]["resume_at"] == "08-dependencies"
    held = claims.active(root)
    assert set(held) == {a.id, b.id} and held[a.id]["claimant"] == "w1"


def test_next_parallel_hands_out_stories_with_disjoint_blast_radius_together(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src/a"))
    b = story(root, epic, "B", fields=_br("src/b"))
    # Act
    rc, out = loop.next_stories(root, 2, "w1")
    # Assert
    assert rc == loop.EXIT_WORK and _ids(out) == [a.id, b.id]


def test_next_parallel_holds_a_story_that_overlaps_another_claimants_story(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    b = story(root, epic, "B", fields=_br("src/b.py"))
    assert _ids(loop.next_stories(root, 2, "w1")[1]) == [a.id]
    # Act
    rc, held = loop.next_stories(root, 2, "w2")
    not_claimed = b.id not in claims.active(root)
    status.transition(root, a.id, "Blocked")                        # w1 is done with A (in a run: merged, Done)
    claims.release(root, a.id, "w1")
    after = _ids(loop.next_stories(root, 2, "w2")[1])
    # Assert
    assert rc == loop.EXIT_CLAIMED and held["reason"] == "claimed" and not_claimed
    assert [w["story"] for w in held["waiting"]] == [b.id]
    assert after == [b.id]


def test_the_stop_result_names_the_claimed_story_and_its_claimant(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    b = story(root, epic, "B", fields=_br("src/b.py"))
    loop.next_stories(root, 1, "w1")
    # Act
    out = loop.next_stories(root, 1, "w2")[1]
    # Assert
    w = out["waiting"][0]
    assert w["story"] == b.id and w["waits_for"] == a.id and w["holder"] == "w1"
    assert a.id in w["why"] and "w1" in w["why"] and "overlap" in w["why"]


def test_disjoint_stories_go_to_two_claimants(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src/a"))
    b = story(root, epic, "B", fields=_br("src/b"))
    # Act
    first = _ids(loop.next_stories(root, 1, "w1")[1])
    second = _ids(loop.next_stories(root, 1, "w2")[1])
    # Assert
    assert first == [a.id] and second == [b.id]


@pytest.mark.parametrize("held_radius,next_radius", [("src/a", None), (None, "src/b")])
def test_unknown_paths_wait_while_another_claimant_holds_a_story(root, epic, held_radius, next_radius):
    # Arrange
    a = story(root, epic, "A", fields=_br(held_radius) if held_radius else None)
    b = story(root, epic, "B", fields=_br(next_radius) if next_radius else None)
    assert _ids(loop.next_stories(root, 1, "w1")[1]) == [a.id]
    # Act
    rc, out = loop.next_stories(root, 1, "w2")
    status.transition(root, a.id, "Blocked")                        # w1 is done with A (in a run: merged, Done)
    claims.release(root, a.id, "w1")
    after = _ids(loop.next_stories(root, 1, "w2")[1])
    # Assert
    assert rc == loop.EXIT_CLAIMED and "Blast-Radius" in out["waiting"][0]["why"]
    assert after == [b.id]


def test_an_expired_lease_holds_no_paths(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    b = story(root, epic, "B", fields=_br("src/b.py"))
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)     # default lease is 2 hours
    status.transition(root, a.id, "Blocked")                        # A is not workable itself
    # Act
    out = loop.next_stories(root, 1, "w2")[1]
    # Assert
    assert _ids(out) == [b.id]


def test_plan_names_the_wait_for_another_claimants_paths(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    b = story(root, epic, "B", fields=_br("src/b.py"))
    loop.next_stories(root, 1, "w1")
    # Act
    p = loop.plan(root)
    # Assert
    row = next(r for r in p["stories"] if r["id"] == b.id)
    assert [w["kind"] for w in row["waits_for"]] == ["claimed-paths"] and row["waits_for"][0]["waits_for"] == a.id
    assert b.id not in p["ready"]


def test_plain_next_respects_other_claimants_leases_and_paths(root, epic):
    """Audit 2026-12-11 (P1): a serial `next` next to a parallel worker handed out the worker's story a
    second time. A live lease now holds it, and a story on the same paths waits too (exit 6)."""
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    story(root, epic, "B", fields=_br("src/b.py"))
    loop.next_stories(root, 1, "w1")
    # Act
    rc, out = loop.next_story(root)
    # Assert
    assert rc == loop.EXIT_CLAIMED and a.id in out["claimed"]
    claims.release(root, a.id, "w1")                   # the worker is done with it: free again
    assert loop.next_story(root)[1]["story"] == a.id


def test_next_parallel_hands_out_a_story_without_blast_radius_alone(root, epic):
    # Arrange
    a = story(root, epic, "A")
    b = story(root, epic, "B", fields=_br("src/b"))
    c = story(root, epic, "C", fields=_br("src/c"))
    # Act
    first = _ids(loop.next_stories(root, 3, "w1")[1])
    rc = loop.next_stories(root, 3, "w2")[0]                        # A's paths are unknown: B and C wait
    status.transition(root, a.id, "Blocked")
    claims.release(root, a.id, "w1")
    second = _ids(loop.next_stories(root, 3, "w2")[1])
    # Assert
    assert first == [a.id] and rc == loop.EXIT_CLAIMED and second == [b.id, c.id]


def test_next_parallel_skips_a_later_story_that_overlaps_the_first(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src/a"))
    story(root, epic, "B", fields=_br("src/a/x.py"))
    c = story(root, epic, "C", fields=_br("src/c"))
    # Act
    out = loop.next_stories(root, 3, "w1")[1]
    # Assert
    assert _ids(out) == [a.id, c.id]


def test_next_parallel_returns_a_claimants_own_stories_even_when_they_overlap(root, epic):
    # Arrange
    a = story(root, epic, "A", fields=_br("src"))
    b = story(root, epic, "B", fields=_br("src"))
    claims.add(root, [a.id, b.id], "w1")
    # Act
    out = loop.next_stories(root, 2, "w1")[1]
    # Assert
    assert _ids(out) == [a.id, b.id]


def test_plain_next_ignores_blast_radius(root, epic):
    # Arrange
    a = story(root, epic, "A")
    story(root, epic, "B", fields=_br("src/b"))
    # Act
    rc, out = loop.next_story(root)
    # Assert
    assert rc == loop.EXIT_WORK and out["story"] == a.id


def test_claimed_story_is_not_handed_out_again_until_released(root, epic):
    a, b = story(root, epic, "A", fields=_br("src/a")), story(root, epic, "B", fields=_br("src/b"))
    assert _ids(loop.next_stories(root, 1, "w1")[1]) == [a.id]
    assert _ids(loop.next_stories(root, 5, "w2")[1]) == [b.id]
    rc, out = loop.next_stories(root, 5, "w3")
    assert rc == loop.EXIT_CLAIMED and out["reason"] == "claimed" and set(out["claimed"]) == {a.id, b.id}
    assert claims.release(root, a.id, "w1") is True and claims.release(root, a.id, "w1") is False
    assert _ids(loop.next_stories(root, 5, "w3")[1]) == [a.id]


def test_dependent_pair_is_never_returned_together(root, epic, git):
    a = story(root, epic, "A", fields=_br("src/a"))
    b = story(root, epic, "B", fields={"Depends-On": a.id})
    c = story(root, epic, "C", fields={"Depends-On": b.id})
    d = story(root, epic, "D", fields=_br("src/d"))
    assert _ids(loop.next_stories(root, 4, "w1")[1]) == [a.id, d.id]
    claims.release(root, a.id, "w1")
    claims.release(root, d.id, "w1")
    git(root, "init", "-q", "-b", "main")                          # A starts its branch, as Stage 10 does,
    git(root, "commit", "-q", "--allow-empty", "-m", "init")       # so its changed paths can be measured
    assert status.transition(root, a.id, "Ready") == []
    branch.start(root, a.id)
    assert status.transition(root, a.id, "In Progress") == []
    # A is unfinished: B and C still wait, whoever asks
    assert set(_ids(loop.next_stories(root, 4, "w2")[1])) == {a.id, d.id}
    assert c.id not in claims.active(root) and b.id not in claims.active(root)


def test_expired_lease_frees_the_story(root, epic):
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)      # default lease is 2 hours
    assert claims.active(root) == {}
    assert _ids(loop.next_stories(root, 1, "w2")[1]) == [a.id]
    assert claims.active(root)[a.id]["claimant"] == "w2"


def test_a_worker_that_lost_its_lease_is_fenced_off(root, epic):
    from nu_sdlc import cli
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)      # w1's lease expired
    assert _ids(loop.next_stories(root, 1, "w2")[1]) == [a.id]       # w2 took the story over
    before = len(memory.read_events(root))
    with pytest.raises(SystemExit, match="claimed by w2, not w1"):
        cli.main(["--root", str(root), "log", "10-implementation", "nu-developer", a.id, "info", "--claimant", "w1"])
    # the worker's event is not written; only the CLI's own records of the refusal (E2: the lease, E5: the write)
    assert [e["note"] for e in memory.read_events(root)[before:]] == ["claim refused reason=fenced by=w1 holder=w2",
                                                                      "fenced write refused by=w1 holder=w2"]
    claims.release(root, a.id, "w2")
    with pytest.raises(SystemExit, match="holds no live claim"):
        cli.main(["--root", str(root), "log", "10-implementation", "nu-developer", a.id, "info", "--claimant", "w2"])


def test_a_log_with_the_claimant_renews_its_lease(root, epic):
    from nu_sdlc import cli
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1", now=time.time() - 3600)           # one hour left of two
    old = claims.active(root)[a.id]["expires"]
    assert cli.main(["--root", str(root), "log", "10-implementation", "nu-developer", a.id, "info",
                     "--claimant", "w1"]) == 0
    assert claims.active(root)[a.id]["expires"] > old


def test_lease_length_comes_from_config(root, epic):
    a = story(root, epic, "A")
    cfg = artifacts.state_root(root) / "config.json"
    cfg.write_text(cfg.read_text().rstrip().rstrip("}") + ', "claim_ttl_minutes": 1}')
    claims.add(root, [a.id], "w1", now=time.time() - 90)
    assert claims.active(root) == {}


# ---------- heartbeat and reclaim (audit 2.4) ----------

def _log(root, stage, sid, outcome):
    from nu_sdlc import cli
    return cli.main(["--root", str(root), "log", stage, "nu-developer", sid, outcome])


def test_a_started_event_renews_the_lease_for_its_claimant(root, epic, capsys):
    a = story(root, epic, "A")
    old = claims.add(root, [a.id], "w1", now=time.time() - 3600)[a.id]   # an hour into a 2-hour lease
    assert _log(root, "08-dependencies", a.id, "started") == 0
    lease = claims.active(root)[a.id]
    assert lease["claimant"] == "w1" and lease["claimed"] == old["claimed"] and lease["expires"] > old["expires"]


def test_a_terminal_event_does_not_renew_the_lease(root, epic, capsys):
    a = story(root, epic, "A")
    old = claims.add(root, [a.id], "w1", now=time.time() - 3600)[a.id]
    assert _log(root, "08-dependencies", a.id, "fail") == 0
    assert claims.active(root)[a.id]["expires"] == old["expires"]


def test_a_heartbeat_for_an_unclaimed_story_changes_nothing(root, epic):
    a = story(root, epic, "A")
    assert claims.renew(root, a.id) is None
    assert not (artifacts.state_root(root) / ".ledger" / "claims.json").exists()


def test_a_heartbeat_does_not_revive_an_expired_lease(root, epic):
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)
    assert claims.renew(root, a.id) is None and claims.active(root) == {}


def test_a_live_lease_is_not_stolen(root, epic):
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1")
    rc, out = loop.next_stories(root, 1, "w2")
    assert rc == loop.EXIT_CLAIMED and claims.active(root)[a.id]["claimant"] == "w1"
    assert not [e for e in memory.read_events(root) if "reclaimed" in e["note"]]


def test_a_dead_runs_story_is_reclaimed_at_stage_10_and_the_ledger_says_so(root, epic):
    a = story(root, epic, "A")
    assert _ids(loop.next_stories(root, 1, "w1")[1]) == [a.id]
    status.transition(root, a.id, "Ready"); status.transition(root, a.id, "In Progress")
    memory.log_event(root, "10-implementation", "nu-developer", a.id, "started")   # then w1 is killed
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)                      # its lease runs out
    rc, out = loop.next_stories(root, 1, "w2")
    assert rc == loop.EXIT_WORK and out["stories"][0]["resume_at"] == "10-implementation"
    assert claims.active(root)[a.id]["claimant"] == "w2"
    [ev] = [e for e in memory.read_events(root, artifact_id=a.id) if "reclaimed" in e["note"]]
    assert ev["agent"] == "nu-sdlc" and ev["stage"] == "loop" and ev["outcome"] == "info"
    assert "from w1" in ev["note"] and "by w2" in ev["note"]


def test_a_claimant_taking_back_its_own_expired_lease_logs_no_reclaim(root, epic):
    a = story(root, epic, "A")
    claims.add(root, [a.id], "w1", now=time.time() - 3 * 3600)
    assert _ids(loop.next_stories(root, 1, "w1")[1]) == [a.id]
    assert not [e for e in memory.read_events(root) if "reclaimed" in e["note"]]


def test_next_story_skips_a_claimed_story_until_its_lease_ends_and_n_must_be_positive(root, epic, monkeypatch):
    a = story(root, epic, "A")
    loop.next_stories(root, 1, "w1")
    assert loop.next_story(root)[0] == loop.EXIT_CLAIMED
    real = claims.active
    later = time.time() + 24 * 3600                    # the lease has expired: a crashed worker holds nothing
    monkeypatch.setattr(claims, "active", lambda r, now=None: real(r, now=later))
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_WORK and out["story"] == a.id
    with pytest.raises(SystemExit):
        loop.next_stories(root, 0, "w1")


def test_next_stories_stops_like_next_story_when_nothing_is_left(root, epic):
    assert loop.next_stories(root, 2, "w1")[0] == loop.EXIT_ALL_DONE
    a = story(root, epic, "A")
    status.transition(root, a.id, "Blocked")
    rc, out = loop.next_stories(root, 2, "w1")
    assert rc == loop.EXIT_AWAITING_HUMAN and out["stories"][0]["story"] == a.id


def _take(root, claimant, q):
    q.put(_ids(loop.next_stories(root, 2, claimant)[1]))


def test_concurrent_next_calls_never_return_the_same_story(root, epic):
    made = {story(root, epic, f"S{i}", fields=_br(f"src/s{i}")).id for i in range(8)}
    q = _MP.Queue()
    procs = [_MP.Process(target=_take, args=(root, f"w{i}", q)) for i in range(4)]
    for p in procs:
        p.start()
    got = [i for _ in procs for i in q.get(timeout=30)]
    for p in procs:
        p.join(30)
    assert len(got) == 8 and set(got) == made


# ---------- locked writes ----------

def _log_many(root, who, n):
    for i in range(n):
        memory.log_event(root, "10-implementation", who, "", "info", note=f"{who}-{i}")


def test_concurrent_log_event_calls_lose_no_line(root):
    before = len(memory.read_events(root))
    procs = [_MP.Process(target=_log_many, args=(root, f"w{i}", 50)) for i in range(6)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    notes = [e["note"] for e in memory.read_events(root)][before:]
    assert len(notes) == 300 and len(set(notes)) == 300


def test_index_write_still_matches_the_census(root, epic):
    story(root, epic, "A")
    index.write(root)
    assert index.check(root) == []


# ---------- merge lock ----------

def test_merge_lock_lease_survives_between_calls_and_refuses_a_second_holder(root):
    assert claims.merge_lock_acquire(root, "w1")["by"] == "w1"
    with pytest.raises(SystemExit, match="w1"):
        claims.merge_lock_acquire(root, "w2")
    assert claims.merge_lock_acquire(root, "w1")["by"] == "w1"      # same holder renews
    with pytest.raises(SystemExit, match="w1"):
        claims.merge_lock_release(root, "w2")
    assert claims.merge_lock_release(root, "w1") is True
    assert claims.merge_lock_release(root, "w1") is False
    assert claims.merge_lock_acquire(root, "w2")["by"] == "w2"


def test_expired_merge_lock_can_be_taken(root):
    claims.merge_lock_acquire(root, "w1", now=time.time() - claims.MERGE_LOCK_TTL_MINUTES * 60 - 1)
    assert claims.merge_lock_acquire(root, "w2")["by"] == "w2"


def test_merge_lock_context_manager_waits_then_gives_up(root):
    with claims.merge_lock(root, "w1"):
        with pytest.raises(SystemExit, match="w1"):
            with claims.merge_lock(root, "w2", wait_sec=0.2):
                pass
    with claims.merge_lock(root, "w2", wait_sec=0.2):
        pass


# ---------- one state folder, many worktrees ----------

def test_a_worktree_uses_the_state_of_the_main_checkout_and_leaves_its_branch_alone(repo, git, tmp_path_factory, monkeypatch):
    """A parallel coordinator runs the CLI inside its own worktree. With NU_SDLC_STATE set, the
    stories, the ledger and the config are those of the main checkout, and git acts on the worktree."""
    from nu_sdlc import artifacts, branch, index
    epic = artifacts.new_artifact(repo, "epic", "E")
    story = artifacts.new_artifact(repo, "story", "Do thing", fields={"Epic": epic.id, "Tier": "autonomous"},
                                   acs=[("G W T", "shell true")])
    index.write(repo)
    with (repo / ".git" / "info" / "exclude").open("a") as fh:
        fh.write("nu-sdlc/\n.claude/\n")
    tree = tmp_path_factory.mktemp("wt") / "tree"
    git(repo, "worktree", "add", "--detach", str(tree))
    monkeypatch.setenv("NU_SDLC_STATE", str(repo / "nu-sdlc"))

    out = branch.start(tree, story.id)

    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"          # the main checkout did not move
    assert git(tree, "rev-parse", "--abbrev-ref", "HEAD") == out["branch"]
    assert not (tree / "nu-sdlc").exists()                                    # no second state folder
    monkeypatch.delenv("NU_SDLC_STATE")
    assert artifacts.find(repo, story.id).fields["Branch"] == out["branch"]   # written to the one state folder


def test_without_the_variable_the_state_folder_is_under_the_root(tmp_path, monkeypatch):
    from nu_sdlc import artifacts
    monkeypatch.delenv("NU_SDLC_STATE", raising=False)
    assert artifacts.state_root(tmp_path) == tmp_path / "nu-sdlc"


def test_cli_parallel_claims_then_frees_and_merge_lock_refuses_a_second_holder(tmp_path, capsys):
    import json as _json
    from nu_sdlc import cli
    root = tmp_path
    assert cli.main(["--root", str(root), "init", "--no-hooks"]) == 0
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(["--root", str(root), "next", "--parallel", "2"])          # no claimant
    rc = cli.main(["--root", str(root), "next", "--parallel", "2", "--claimant", "s1"])
    assert rc == 4                                                              # nothing to work: all done
    capsys.readouterr()
    assert cli.main(["--root", str(root), "release-claim", "US-0001"]) == 0
    assert _json.loads(capsys.readouterr().out)["released"] is False
    assert cli.main(["--root", str(root), "merge-lock", "acquire", "--by", "a"]) == 0
    with pytest.raises(SystemExit, match="held by a"):
        cli.main(["--root", str(root), "merge-lock", "acquire", "--by", "b"])
    assert cli.main(["--root", str(root), "merge-lock", "release", "--by", "a"]) == 0
    assert cli.main(["--root", str(root), "merge-lock", "acquire", "--by", "b"]) == 0


def test_routing_answers_for_a_workflow_key():
    from nu_sdlc import loop
    from pathlib import Path as _P
    repo = _P(__file__).resolve().parents[2]
    r = loop.routing(repo, "hotfix")
    assert r["agent"] == "nu-incident-commander" and r["on_fail"] == "nu-incident-commander"


def test_the_state_variable_must_name_an_existing_absolute_folder(tmp_path, monkeypatch):
    from nu_sdlc import artifacts
    for bad in ("relative/nu-sdlc", str(tmp_path / "missing")):
        monkeypatch.setenv("NU_SDLC_STATE", bad)
        with pytest.raises(SystemExit, match="NU_SDLC_STATE"):
            artifacts.state_root(tmp_path)


def test_a_claimant_gets_its_own_stories_again_and_a_blank_name_is_refused(root, epic):
    s = story(root, epic, "A")
    assert loop.next_stories(root, 2, "a")[1]["stories"][0]["story"] == s.id
    assert loop.next_stories(root, 2, "b")[0] == loop.EXIT_CLAIMED
    assert loop.next_stories(root, 2, "a")[1]["stories"][0]["story"] == s.id     # a restart resumes its own claim
    with pytest.raises(SystemExit):
        loop.next_stories(root, 2, "  ")
    with pytest.raises(SystemExit):
        claims.merge_lock_acquire(root, " ")


# ---------- attacks (readiness E3): racing writers ----------

def _overlap(x, y):
    return x == y or x.startswith(y + "/") or y.startswith(x + "/")


def test_racing_claimants_never_hold_two_stories_that_share_a_path(root, epic):
    radii = ["src", "src/a.py", "src/b", "lib/x.py", "lib", "docs/a.md", "docs", "web/app.ts"]
    made = {story(root, epic, f"S{i}", fields=_br(r)).id: r for i, r in enumerate(radii)}
    q = _MP.Queue()
    procs = [_MP.Process(target=_take, args=(root, f"w{i}", q)) for i in range(4)]
    for p in procs:
        p.start()
    for _ in procs:
        q.get(timeout=30)
    for p in procs:
        p.join(30)
    held = sorted(claims.active(root))
    assert 1 <= len(held) <= 4
    clashes = [(a, b) for i, a in enumerate(held) for b in held[i + 1:] if _overlap(made[a], made[b])]
    assert clashes == []


def _grab_merge_lock(root, who, at, q):
    while time.time() < at:
        time.sleep(0.001)
    try:
        q.put(claims.merge_lock_acquire(root, who)["by"])
    except SystemExit:
        q.put(None)


def test_racing_merge_lock_takers_leave_exactly_one_holder(root):
    at = time.time() + 0.5
    q = _MP.Queue()
    procs = [_MP.Process(target=_grab_merge_lock, args=(root, f"w{i}", at, q)) for i in range(6)]
    for p in procs:
        p.start()
    got = [q.get(timeout=30) for _ in procs]
    for p in procs:
        p.join(30)
    winners = [g for g in got if g]
    assert len(winners) == 1
    assert claims._read(claims._merge_path(root))["by"] == winners[0]


# ---------- E2 evidence: each claim decision, in the ledger, under the reserved name ----------

def _e2(note):
    import importlib.util
    import json
    root_dir = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("es", root_dir / "scripts/evidence_snapshot.py")
    es = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(es)
    c = json.loads((root_dir / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["E2"]
    ev = {"stage": "loop", "agent": "nu-sdlc", "note": note}
    if not es._matches(c["opportunity"], ev):
        return None
    return "failed" if es._matches(c["failure"], ev) or not es._matches(c["observation"], ev) else "observed"


def _claim_notes(root, sid=None):
    return [e["note"] for e in memory.read_events(root, stage="loop", artifact_id=sid)
            if e["agent"] == "nu-sdlc" and e["note"].startswith("claim ")]


def test_e2_a_new_lease_is_recorded_once_and_a_restart_renewal_is_not(root, epic):
    a = story(root, epic, "A", fields=_br("src/a"))
    _, out = loop.next_stories(root, 1, "w1")
    loop.next_stories(root, 1, "w1")                         # the claimant's own story again: a renewal
    [g] = _claim_notes(root, a.id)
    assert g == f"claim granted by=w1 until={out['stories'][0]['claim_expires']}" and _e2(g) == "observed"


def test_e2_a_fenced_write_and_a_foreign_release_are_recorded_refusals(root, epic):
    a = story(root, epic, "A", fields=_br("src/a"))
    loop.next_stories(root, 1, "w1")
    assert "claimed by w1" in claims.heartbeat(root, a.id, "w2")
    with pytest.raises(SystemExit, match="only the claimant"):
        claims.release(root, a.id, "w3")
    notes = _claim_notes(root, a.id)
    assert "claim refused reason=fenced by=w2 holder=w1" in notes
    assert "claim refused reason=not-holder by=w3 holder=w1" in notes
    assert {_e2(n) for n in notes} == {"observed"}


def test_e2_refusals_are_bounded_whatever_the_claimant_name(root, epic):
    a = story(root, epic, "A", fields=_br("src/a"))
    loop.next_stories(root, 1, "w1")
    for i in range(20):
        claims.heartbeat(root, a.id, f"intruder-{i}")
    assert len([n for n in _claim_notes(root, a.id) if n.startswith("claim refused reason=fenced")]) == 1


def test_e2_a_double_claim_past_a_broken_claims_lock_is_a_recorded_failure(root, epic, monkeypatch):
    a = story(root, epic, "A", fields=_br("src/a"))
    loop.next_stories(root, 1, "w1")
    monkeypatch.setattr(claims, "active", lambda root, now=None: {})     # the claims file no longer shows w1's lease
    _, out = loop.next_stories(root, 1, "w2")
    assert _ids(out) == [a.id]
    notes = _claim_notes(root, a.id)
    assert notes[-1].startswith("claim conflict by=w2 holder=w1 until=") and _e2(notes[-1]) == "failed"


def test_e2_a_release_then_a_new_grant_is_no_conflict(root, epic):
    a = story(root, epic, "A", fields=_br("src/a"))
    loop.next_stories(root, 1, "w1")
    assert claims.release(root, a.id, None) is True
    loop.next_stories(root, 1, "w2")
    notes = _claim_notes(root, a.id)
    assert notes[1] == "claim released by=human holder=w1" and notes[-1].startswith("claim granted by=w2 ")
    assert not [n for n in notes if n.startswith("claim conflict")]


def test_e2_a_refusal_that_cannot_be_recorded_still_fences(root, epic, monkeypatch):
    a = story(root, epic, "A", fields=_br("src/a"))
    loop.next_stories(root, 1, "w1")
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    assert "claimed by w1" in claims.heartbeat(root, a.id, "w2")


@pytest.mark.parametrize("note", ["claim granted by=w1 until=2099-01-01T00:00:00Z", "claim refused reason=fenced",
                                  "claim conflict by=a holder=b until=x", "claim released by=human holder=w1"])
def test_e2_log_refuses_a_copy_under_any_name(root, note):
    from nu_sdlc import cli
    with pytest.raises(SystemExit, match="evidence the CLI writes itself"):
        cli.main(["--root", str(root), "log", "loop", "nu-orchestrator", "", "info", "--note", note])
