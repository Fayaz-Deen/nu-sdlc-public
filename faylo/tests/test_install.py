import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from faylo import cli, install  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def test_assets_root_is_this_checkout():
    assert install.assets_root() == REPO


def test_init_installs_agents_skills_registry_hooks(tmp_path, capsys):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    report = json.loads(capsys.readouterr().out.split("initialised", 1)[1].split("\n", 1)[1])
    agents = sorted(p.name for p in (tmp_path / ".claude" / "agents").glob("faylo-*.md"))
    assert agents == sorted(p.name for p in (REPO / "agents").glob("faylo-*.md"))
    assert (tmp_path / ".claude" / "skills" / "faylo-sdlc" / "SKILL.md").is_file()
    assert (tmp_path / ".claude" / "skills" / "faylo-sdlc" / "stages" / "11-verification.md").is_file()
    assert (tmp_path / ".claude" / "skills" / "faylo-skill-ears" / "SKILL.md").is_file()
    assert (tmp_path / "faylo-sdlc" / "stage-registry.json").is_file()
    assert (tmp_path / ".claude" / "settings.json").is_file()
    assert report["agents"] == len(agents) and report["registry"] is True and report["hooks"]["changed"] is True


def test_install_is_idempotent_and_refreshes_only_changed(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t"]) == 0
    r = install.install(tmp_path)
    assert r["agents"] == 0 and r["skills"] == 0 and r["registry"] is False and r["hooks"]["changed"] is False
    (tmp_path / ".claude" / "agents" / "faylo-architect.md").write_text("drifted")
    r = install.install(tmp_path)
    assert r["agents"] == 1
    assert (tmp_path / ".claude" / "agents" / "faylo-architect.md").read_text() == (REPO / "agents" / "faylo-architect.md").read_text()


def test_install_rejects_bad_assets_path(tmp_path):
    empty = tmp_path / "empty"; empty.mkdir()
    with pytest.raises(SystemExit):
        install.install(tmp_path, assets=empty)


def test_install_without_sources_warns_but_still_installs_hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "assets_root", lambda: None)   # a wheel install, no sources beside the package
    r = install.install(tmp_path)
    assert r["agents"] == 0 and "not installed" in r["warning"]
    assert r["hooks"]["changed"] is True and (tmp_path / ".claude" / "settings.json").is_file()
    assert not (tmp_path / ".claude" / "agents").exists()


def test_install_into_the_checkout_itself_only_touches_hooks():
    r = install.install(REPO, with_hooks=False)
    assert r["agents"] == 0 and r["skills"] == 0 and "checkout itself" in r["warning"]
    assert not (REPO / ".claude" / "agents").exists()
