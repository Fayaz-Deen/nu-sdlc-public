"""Level-5 instrumentation for U4: the U2 judgement (`detect judged ...`, at the first floor run after a detection)
restricted to the ecosystems beyond Make, npm, Python, Go and Cargo - Maven, Gradle, Android, .NET, Terraform,
Flutter, Dart, SwiftPM, pnpm, yarn and bun (`profile.EXTENDED`): `ext_held=no` when a command filled from one of
them was not found by the floor's shell (exit 126/127) or one of them gave no command, `-` when none was judged.
"""
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import floor, memory, profile  # noqa: E402
from test_level5_instrumentation import CONTRACTS, cli_events, counted, log  # noqa: E402
from test_level5_u2 import JUDGED, bare, detected  # noqa: E402,F401
from test_reviews import set_config, started  # noqa: E402


def test_u4_is_measurable_and_still_only_proposed():
    c = CONTRACTS["U4"]
    assert c["measurable"] is True and c["status"] == "proposed" and c["source"] == "ledger"
    assert (c["declared"], c["window_start"]) == ("2026-12-11", "2027-01-01")
    assert c["opportunity"]["note_token"] == ["ext_held=yes", "ext_held=no"]
    assert c["failure"] == {"note_prefix": "detect judged ", "note_token": "ext_held=no"}
    assert c["shares_evidence_with"] == ["U2"]


@pytest.mark.parametrize("files,eco", [
    ({"pom.xml": "<project/>"}, "maven"),
    ({"build.gradle": "plugins { id 'java' }"}, "gradle"),
    ({"build.gradle.kts": "", "app/build.gradle": "apply plugin: 'com.android.application'"}, "android"),
    ({"App.csproj": "<Project/>"}, "dotnet"),
    ({"main.tf": "terraform {}"}, "terraform"),
    ({"pubspec.yaml": "name: a\nflutter:\n  uses-material-design: true\n"}, "flutter"),
    ({"pubspec.yaml": "name: a\n"}, "dart"),
    ({"Package.swift": "// swift-tools-version:5.9"}, "swiftpm"),
    ({"package.json": '{"scripts": {"test": "x"}}', "pnpm-lock.yaml": ""}, "pnpm"),
    ({"package.json": '{"scripts": {"test": "x"}}', "yarn.lock": ""}, "yarn"),
    ({"package.json": '{"scripts": {"test": "x"}}', "bun.lockb": ""}, "bun"),
])
def test_every_extended_ecosystem_is_named_with_a_command(tmp_path, files, eco):
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    found = profile.ecosystems(tmp_path)
    assert eco in profile.EXTENDED and found.get(eco), found
    assert set(found) & set(profile.EXTENDED) == {eco}


def _fake_tool(tmp_path_factory, monkeypatch, name):
    """A `name` on PATH that passes: the floor runs it, nu-sdlc never installs it."""
    bindir = tmp_path_factory.mktemp("bin")
    tool = bindir / name
    tool.write_text("#!/bin/sh\nexit 0\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")


def test_an_extended_detection_whose_command_runs_holds(bare, git, tmp_path_factory, monkeypatch):
    _fake_tool(tmp_path_factory, monkeypatch, "pnpm")
    [v] = detected(bare, git, {"package.json": '{"scripts": {"test": "x", "lint": "y"}}', "pnpm-lock.yaml": ""})
    assert v["note"].startswith("detect verdict ecosystem=pnpm filled=lint:pnpm:")
    s = started(bare, git)
    assert floor.run(bare, s.id)["ok"]
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"] == (f"detect judged held of={v['prev'][:12]} ecosystem=pnpm ok=lint,test notfound=- changed=- "
                         "empty=- ext=pnpm ext_held=yes")
    assert counted("U4", j) == counted("U2", j) == "observed"


def test_an_extended_command_the_shell_cannot_run_is_the_failure(bare, git):
    (bare / "gradlew").write_text("#!/bin/sh\nexit 0\n")           # not executable: 126
    detected(bare, git, {"build.gradle": "plugins { id 'java' }\n", "Makefile": "lint:\n\ttrue\n"})
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert " ecosystem=gradle ecosystem=make ok=lint notfound=test " in j["note"]
    assert j["note"].endswith(" ext=gradle ext_held=no")
    assert counted("U4", j) == counted("U2", j) == "failed"


def test_an_extended_ecosystem_with_no_command_is_the_failure(bare, git):
    [v] = detected(bare, git, {"Makefile": "test:\n\ttrue\n"}, symlinks=[("Package.swift", "gone.swift")])
    assert v["note"].endswith(" empty=swiftpm")
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"].endswith(" empty=swiftpm ext=swiftpm ext_held=no") and counted("U4", j) == "failed"


def test_a_core_only_detection_is_no_u4_opportunity(bare, git):
    detected(bare, git, {"Makefile": "test:\n\ttrue\n"})
    s = started(bare, git)
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"].endswith(" ext=- ext_held=-") and counted("U4", j) is None and counted("U2", j) == "observed"


def test_an_unjudgeable_run_fails_closed_for_u2_only(bare, git, monkeypatch):
    detected(bare, git, {"Package.swift": "// swift"})
    s = started(bare, git)
    monkeypatch.setattr(floor.profile, "_short", lambda *a: (_ for _ in ()).throw(ValueError("x")))
    floor.run(bare, s.id)
    [j] = cli_events(bare, JUDGED, s.id)
    assert j["note"] == "detect judged wrong of=- why=unchecked"
    assert counted("U2", j) == "failed" and counted("U4", j) is None


@pytest.mark.parametrize("agent", ["nu-developer", "release-bot"])
def test_log_refuses_an_extended_judgement_under_any_name(repo, agent):
    with pytest.raises(SystemExit, match="detect verdict or its judgement"):
        log(repo, "detect judged held of=000000000000 ecosystem=gradle ok=test notfound=- changed=- empty=- "
                  "ext=gradle ext_held=yes", agent=agent)


def test_a_copy_under_another_name_does_not_count(bare, git):
    set_config(bare, commands={"test": "true"})
    s = started(bare, git)
    note = ("detect judged held of=000000000000 ecosystem=gradle ok=test notfound=- changed=- empty=- "
            "ext=gradle ext_held=yes")
    memory.log_event(bare, "11-verification", "nu-developer", s.id, "info", note=note)
    [copy] = [e for e in memory.read_events(bare, artifact_id=s.id) if e["note"] == note]
    assert counted("U4", copy) is None and counted("U2", copy) is None
    assert counted("U4", {**copy, "agent": "nu-sdlc"}) == "observed"     # the same note, reserved name: counted
