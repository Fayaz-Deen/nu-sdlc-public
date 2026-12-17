"""The machine-wide project list (gap U5): names and paths of repositories, each identified by its own
ledger id. It holds no delivery state; a path that now holds another project is reported, not shown."""
import json

import pytest

from nu_sdlc import artifacts, cli, projects


@pytest.fixture(autouse=True)
def registry(tmp_path, monkeypatch):
    p = tmp_path / "registry" / "projects.json"
    monkeypatch.setenv("NU_SDLC_PROJECTS", str(p))
    return p


def make(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--product", name, "--no-install"]) == 0
    return root


def test_two_projects_are_listed_with_their_own_counts(tmp_path, registry):
    a, b = make(tmp_path, "shop-api"), make(tmp_path, "mobile-app")
    ep = artifacts.new_artifact(a, "epic", "E")
    artifacts.new_artifact(a, "story", "S", fields={"Epic": ep.id}, acs=[("x", "shell true")])
    assert cli.main(["--root", str(a), "projects", "add"]) == 0
    assert cli.main(["--root", str(b), "projects", "add", "--name", "mobile"]) == 0
    rows = {r["name"]: r for r in projects.listing()}
    assert rows["shop-api"]["state"] == "ok" and rows["shop-api"]["stories"] == {"Draft": 1}
    assert rows["mobile"]["stories"] == {}
    assert "ledger_id" not in json.dumps(projects.listing())        # the list shows no identity secret
    saved = json.loads(registry.read_text())
    assert set(saved) == {"shop-api", "mobile"} and all("stories" not in v for v in saved.values())


def test_a_repository_is_registered_once_and_a_name_is_never_reused(tmp_path):
    a, b = make(tmp_path, "one"), make(tmp_path, "two")
    projects.add(a)
    with pytest.raises(SystemExit, match="already registered"):
        projects.add(a, "other-name")
    with pytest.raises(SystemExit, match="another project"):
        projects.add(b, "one")


def test_a_path_that_now_holds_another_project_is_replaced_not_shown(tmp_path):
    a = make(tmp_path, "app")
    projects.add(a)
    cfg = a / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "ledger_id": "f" * 32}))
    row = projects.listing()[0]
    assert row["state"] == "replaced" and "stories" not in row


def test_a_removed_or_moved_repository_is_missing(tmp_path):
    a = make(tmp_path, "gone")
    projects.add(a)
    (a / "nu-sdlc" / "config.json").unlink()
    assert projects.listing()[0]["state"] == "missing"
    assert projects.remove("gone") == {"removed": "gone"} and projects.listing() == []


def test_add_refuses_a_directory_without_state_and_a_bad_name(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(SystemExit, match="init"):
        projects.add(tmp_path / "plain")
    with pytest.raises(SystemExit, match="lower-case"):
        projects.add(make(tmp_path, "x"), "Bad Name")
