"""SBOM and provenance (gap S6): after a human records a release, `nu-sdlc release sbom --tag <v>` runs the
profile's `release.sbom`, keeps its CycloneDX or SPDX JSON under the state folder and logs the file's sha256
with the tag and commit under the reserved name. The gate fails when a recorded SBOM is changed or gone.
The record is as strong as the ledger itself (hard blocker HB3); no signed attestation is made."""
import hashlib
import json

import pytest

from nu_sdlc import cli, gate, memory, profile, release, status
from nu_sdlc._hooks import block_handwritten_state as h

CDX = {"bomFormat": "CycloneDX", "specVersion": "1.5",
       "components": [{"name": "left-pad", "version": "1.3.0"}, {"name": "requests", "version": "2.32.0"}]}
SPDX = {"spdxVersion": "SPDX-2.3", "packages": [{"name": "a"}, {"name": "b"}, {"name": "c"}]}


def set_sbom(repo, cmd):
    p = repo / "nu-sdlc" / "config.json"
    cfg = json.loads(p.read_text())
    cfg["release"] = {**(cfg.get("release") or {}), "sbom": cmd}
    p.write_text(json.dumps(cfg, indent=2) + "\n")


def emit(repo, doc):
    (repo / "bom.json").write_text(json.dumps(doc))
    return "cat bom.json"


@pytest.fixture
def recorded(repo, monkeypatch):
    """Two recorded releases: v1 at an older commit, v2 at the base tip."""
    tip = release.base_tip(repo)[1]
    tags = {"v1": "1" * 40, "v2": tip}
    monkeypatch.setattr(release, "_recorded_tags", lambda root: dict(tags))
    monkeypatch.setattr(status, "completion", lambda root, *a, **k: status.RELEASED)
    return tags


def sboms(repo):
    return [e["note"] for e in memory.read_events(repo, stage="12-release") if e["note"].startswith("sbom ")]


def test_no_sbom_command_runs_and_records_nothing(repo, recorded):
    with pytest.raises(SystemExit, match="release.sbom"):
        release.sbom(repo, "v2")
    assert sboms(repo) == []


def test_sbom_needs_a_recorded_release(repo, recorded):
    set_sbom(repo, emit(repo, CDX))
    with pytest.raises(SystemExit, match="no recorded release"):
        release.sbom(repo, "v9")
    assert sboms(repo) == []


def test_a_cyclonedx_sbom_is_kept_and_bound_to_the_tag_and_commit(repo, recorded):
    set_sbom(repo, emit(repo, CDX))
    out = release.sbom(repo, "v2")
    kept = repo / "nu-sdlc" / "sbom" / "v2.json"
    digest = hashlib.sha256(kept.read_bytes()).hexdigest()
    assert out == {"tag": "v2", "commit": recorded["v2"], "format": "cyclonedx", "components": 2,
                   "sha256": digest, "file": "nu-sdlc/sbom/v2.json"}
    assert json.loads(kept.read_text()) == CDX
    assert sboms(repo) == [f"sbom recorded v2 commit={recorded['v2']} sha256={digest} format=cyclonedx components=2"]
    assert release.lifecycle(repo)["sbom"] == {"tag": "v2", "format": "cyclonedx", "components": 2, "sha256": digest}
    assert release.sbom_problems(repo) == []


def test_an_spdx_sbom_counts_its_packages(repo, recorded):
    set_sbom(repo, emit(repo, SPDX))
    assert release.sbom(repo, "v1")["format"] == "spdx"
    assert release.sbom(repo, "v1")["components"] == 3      # a re-run replaces the file and logs again
    assert release.lifecycle(repo)["sbom"] is None           # v1 is not the tip


def test_the_command_gets_the_tag_and_commit(repo, recorded):
    set_sbom(repo, 'echo "{\\"bomFormat\\": \\"CycloneDX\\", \\"components\\": [], '
                   '\\"tag\\": \\"$NU_SDLC_RELEASE_TAG\\", \\"commit\\": \\"$NU_SDLC_COMMIT\\"}"')
    release.sbom(repo, "v2")
    kept = json.loads((repo / "nu-sdlc" / "sbom" / "v2.json").read_text())
    assert (kept["tag"], kept["commit"]) == ("v2", recorded["v2"])


@pytest.mark.parametrize("cmd", ["echo not json", "echo '{\"name\": \"x\"}'", "echo '[1, 2]'",
                                 "echo '{\"bomFormat\": \"CycloneDX\"}'", "cat bom.json; exit 3"])
def test_output_that_is_not_an_sbom_is_refused_and_nothing_recorded(repo, recorded, cmd):
    (repo / "bom.json").write_text(json.dumps(CDX))
    set_sbom(repo, cmd)
    with pytest.raises(SystemExit, match="nothing was recorded"):
        cli.main(["--root", str(repo), "release", "sbom", "--tag", "v2"])
    assert not [n for n in sboms(repo) if n.startswith("sbom recorded")]
    assert not (repo / "nu-sdlc" / "sbom" / "v2.json").exists()
    # S6 evidence: the release has no provenance, said once under the reserved name
    [fail] = [n for n in sboms(repo) if n.startswith("sbom check")]
    assert fail.startswith(f"sbom check fail v2 commit={recorded['v2']} reason=") and fail.split("reason=")[1] in (
        "exit", "shape")


def test_a_tag_that_is_not_a_plain_name_writes_nothing(repo, recorded, monkeypatch):
    monkeypatch.setattr(release, "_recorded_tags", lambda root: {"../../x": recorded["v2"]})
    set_sbom(repo, emit(repo, CDX))
    with pytest.raises(SystemExit, match="tag"):
        release.sbom(repo, "../../x")
    assert sboms(repo) == []


# ---------- attacks ----------

def test_a_changed_or_missing_sbom_fails_the_gate(repo, recorded):
    set_sbom(repo, emit(repo, CDX))
    release.sbom(repo, "v2")
    kept = repo / "nu-sdlc" / "sbom" / "v2.json"
    kept.write_text(json.dumps({**CDX, "components": []}))
    assert any("v2" in p and "changed" in p for p in release.sbom_problems(repo))
    assert any("sbom" in p for p in gate.run(repo, check_only=True))
    kept.unlink()
    assert any("v2" in p and "missing" in p for p in release.sbom_problems(repo))


def test_an_sbom_record_an_agent_writes_is_refused_or_ignored(repo, recorded):
    (repo / "nu-sdlc" / "sbom").mkdir()
    (repo / "nu-sdlc" / "sbom" / "v2.json").write_text("{}")
    note = f"sbom recorded v2 commit={recorded['v2']} sha256={'0' * 64} format=cyclonedx components=0"
    with pytest.raises(SystemExit):
        cli.main(["--root", str(repo), "log", "12-release", "nu-sdlc", "", "info", "--note", note])
    assert cli.main(["--root", str(repo), "log", "12-release", "nu-release-agent", "", "info", "--note", note]) == 0
    assert release.lifecycle(repo)["sbom"] is None       # only the CLI's own record counts
    assert release.sbom_problems(repo) == []


def test_the_kept_sbom_is_written_by_the_cli_only(repo):
    kept = repo / "nu-sdlc" / "sbom" / "v2.json"
    rc, why = h.decide({"tool_name": "Write", "cwd": str(repo), "tool_input": {"file_path": str(kept), "content": "{}"}})
    assert (rc, why) == (2, h.R_CLI_OWNED)
    rc, _ = h.decide({"tool_name": "Bash", "cwd": str(repo),
                      "tool_input": {"command": "cp /tmp/bom.json nu-sdlc/sbom/v2.json"}})
    assert rc == 2
    rc, _ = h.decide({"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": "cat nu-sdlc/sbom/v2.json"}})
    assert rc == 0


# ---------- the profile ----------

def test_release_sbom_is_a_key_detect_never_guesses(repo):
    assert "release.sbom" in profile.KEYS
    (repo / "package.json").write_text('{"scripts": {"test": "jest"}}')
    rows = {r["key"]: r for r in profile.detect(repo)}
    assert rows["release.sbom"]["value"] == ""
    assert profile.effective(repo)["release_sbom"] is None


@pytest.mark.parametrize("files,recipe", [
    ({"package.json": "{}", "package-lock.json": "{}"}, "npm sbom --sbom-format cyclonedx"),
    ({"pyproject.toml": "[project]\nname='x'\n"}, "cyclonedx-py environment"),
    ({"go.mod": "module x\n"}, "cyclonedx-gomod mod -json"),
    ({"Cargo.toml": "[package]\n"}, "syft dir:. -o cyclonedx-json"),
])
def test_show_suggests_an_sbom_recipe_for_the_stack(repo, files, recipe):
    for name, text in files.items():
        (repo / name).write_text(text)
    row = {r["key"]: r for r in profile.show(repo)}["release.sbom"]
    assert row["value"] == "" and recipe in row["source"]


# ---------- S6 evidence: a verdict per recorded release, under the reserved name ----------

def _s6(note):
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("es", root / "scripts/evidence_snapshot.py")
    es = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(es)
    c = json.loads((root / "docs/audit-100-readiness/level5-contracts.proposed.json").read_text())["contracts"]["S6"]
    ev = {"stage": "12-release", "agent": "nu-sdlc", "note": note}
    if not es._matches(c["opportunity"], ev):
        return None
    return "failed" if es._matches(c["failure"], ev) or not es._matches(c["observation"], ev) else "observed"


def checks(repo):
    return [e["note"] for e in memory.read_events(repo, stage="12-release")
            if e["agent"] == "nu-sdlc" and e["note"].startswith("sbom check")]


def test_s6_the_release_gate_writes_one_verdict_per_recorded_release_on_a_change_only(repo, recorded):
    set_sbom(repo, emit(repo, CDX))
    digest = release.sbom(repo, "v2")["sha256"]
    assert release.record_sbom_checks(repo) == 2
    assert checks(repo) == [f"sbom check fail v1 commit={'1' * 40} reason=missing",
                            f"sbom check ok v2 commit={recorded['v2']} sha256={digest[:12]}"]
    assert [_s6(n) for n in checks(repo)] == ["failed", "observed"]
    assert release.record_sbom_checks(repo) == 0                  # unchanged: nothing new
    (repo / "nu-sdlc" / "sbom" / "v2.json").write_text(json.dumps(SPDX))
    release.record_sbom_checks(repo)
    assert checks(repo)[-1] == f"sbom check fail v2 commit={recorded['v2']} reason=changed"
    (repo / "nu-sdlc" / "sbom" / "v2.json").unlink()
    release.record_sbom_checks(repo)
    assert checks(repo)[-1].endswith(" reason=file-missing") and _s6(checks(repo)[-1]) == "failed"


def test_s6_the_cli_release_gate_records_the_verdicts(repo, recorded):
    cli.main(["--root", str(repo), "gate", "--release"])
    assert {n.split(" commit=")[0] for n in checks(repo)} == {"sbom check fail v1", "sbom check fail v2"}


def test_s6_a_verdict_that_cannot_be_written_never_changes_the_refusal(repo, recorded, monkeypatch):
    set_sbom(repo, "exit 3")
    monkeypatch.setattr(memory, "log_event", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    with pytest.raises(SystemExit, match="exited 3"):
        release.sbom(repo, "v2")


@pytest.mark.parametrize("note", [f"sbom check ok v2 commit={'2' * 40} sha256={'0' * 12}", "sbom checked by hand"])
@pytest.mark.parametrize("agent", ["nu-release-agent", "nu-sdlc-release"])
def test_s6_log_refuses_a_copy_of_a_verdict_under_any_name(repo, note, agent):
    with pytest.raises(SystemExit, match="evidence the CLI writes itself"):
        cli.main(["--root", str(repo), "log", "12-release", agent, "", "info", "--note", note])
