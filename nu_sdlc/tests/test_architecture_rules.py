"""Architecture rules (gap A4): config `architecture_rules`, a human's policy, forbids imports between parts of
the code base. The verify floor fails a story whose changed files make a forbidden import; an older one in a
file the story did not touch does not block it. The rules are read from the code (codemap), not from an agent."""
import json

import pytest

from nu_sdlc import artifacts, branch, codemap, floor, status
from conftest import run_git

RULES = [{"name": "ui does not reach the database", "from": "src/ui/*", "not_to": "src/db/*"}]


@pytest.fixture
def rp(repo):
    (repo / "src" / "ui").mkdir(parents=True)
    (repo / "src" / "db").mkdir(parents=True)
    (repo / "src" / "db" / "store.py").write_text("ROWS = []\n")
    (repo / "src" / "ui" / "legacy.py").write_text("from src.db import store\n")     # an older violation
    (repo / "src" / "ui" / "view.py").write_text("X = 1\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "layout")
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "true"},
                               "architecture_rules": RULES}))
    return repo


def story_changing(root, path, text):
    ep = artifacts.new_artifact(root, "epic", "E")
    s = artifacts.new_artifact(root, "story", "S", fields={"Epic": ep.id, "Tier": "autonomous", "Blast-Radius": path},
                               acs=[("it works", "shell true")])
    assert status.transition(root, s.id, "Ready") == []
    branch.start(root, s.id)
    (root / path).write_text(text)
    run_git(root, "add", path)
    run_git(root, "commit", "-q", "-m", "work")
    return s.id


def test_a_forbidden_import_in_a_changed_file_fails_the_floor(rp):
    sid = story_changing(rp, "src/ui/view.py", "from src.db import store\nX = store.ROWS\n")
    report = floor.run(rp, sid)
    assert not report["ok"]
    assert "architecture rule 'ui does not reach the database': src/ui/view.py imports src/db/store.py" in report["reasons"]


def test_an_allowed_change_passes_and_an_older_violation_does_not_block_it(rp):
    sid = story_changing(rp, "src/ui/view.py", "X = 2\n")
    report = floor.run(rp, sid)
    assert report["ok"], report["reasons"]


@pytest.mark.parametrize("rules", ["ui must not import db", [{"from": "src/ui/*"}], [{"name": "x", "from": "", "not_to": "a"}],
                                   [{"name": "x", "new_dependency": "yes"}], [{"name": "", "no_cycle": "src/*"}]])
def test_a_malformed_rule_list_is_a_problem_never_a_pass(rp, rules):
    assert codemap.boundary_problems(rp, rules, ["src/ui/view.py"]) == [codemap.MALFORMED]


def test_no_rules_means_no_architecture_check(repo):
    cfg = repo / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "commands": {"test": "true"}}))
    sid = story_changing(repo, "app.py", "VALUE = 2\n")
    assert floor.run(repo, sid)["ok"]


# ---------- cycles and new dependencies ----------

def set_rules(root, rules):
    cfg = root / "nu-sdlc" / "config.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "architecture_rules": rules}))


CYCLE = [{"name": "the domain has no cycles", "no_cycle": "src/db/*"}]


def test_an_import_cycle_through_a_changed_file_fails_the_floor(rp):
    (rp / "src" / "db" / "rows.py").write_text("from src.db import store\n")
    run_git(rp, "add", "-A")
    run_git(rp, "commit", "-q", "-m", "rows")
    set_rules(rp, CYCLE)
    sid = story_changing(rp, "src/db/store.py", "from src.db import rows\nROWS = []\n")
    report = floor.run(rp, sid)
    assert not report["ok"]
    assert ("architecture rule 'the domain has no cycles': import cycle "
            "src/db/store.py -> src/db/rows.py -> src/db/store.py") in report["reasons"]


def test_a_cycle_outside_the_rule_or_away_from_the_change_does_not_block(rp):
    set_rules(rp, CYCLE)
    sid = story_changing(rp, "src/db/store.py", "ROWS = [1]\n")      # no cycle at all
    assert floor.run(rp, sid)["ok"]


def test_a_new_dependency_raises_the_story_to_async_review(rp):
    (rp / "package.json").write_text(json.dumps({"dependencies": {"react": "18"}}))
    run_git(rp, "add", "-A")
    run_git(rp, "commit", "-q", "-m", "manifest")
    set_rules(rp, [{"name": "dependencies are reviewed", "new_dependency": "review"}])
    sid = story_changing(rp, "package.json", json.dumps({"dependencies": {"react": "19", "left-pad": "1"}}))
    report = floor.run(rp, sid)
    assert report["ok"]                                                   # reviewed, not refused
    assert artifacts.find(rp, sid).tier == "async-review"
    from nu_sdlc import memory
    assert any("new dependency: package.json: left-pad" in e["note"] for e in memory.read_events(rp, artifact_id=sid))


def test_a_version_bump_is_not_a_new_dependency(rp):
    (rp / "package.json").write_text(json.dumps({"dependencies": {"react": "18"}}))
    run_git(rp, "add", "-A")
    run_git(rp, "commit", "-q", "-m", "manifest")
    set_rules(rp, [{"name": "dependencies are reviewed", "new_dependency": "review"}])
    sid = story_changing(rp, "package.json", json.dumps({"dependencies": {"react": "19"}}))
    assert floor.run(rp, sid)["ok"] and artifacts.find(rp, sid).tier == "autonomous"


@pytest.mark.parametrize("path,text,names", [
    ("requirements.txt", "# pinned\nrequests==2.31\nDjango>=4 ; python_version>'3'\n-r base.txt\n", {"requests", "django"}),
    ("pyproject.toml", "[project]\ndependencies = [\n  \"httpx>=0.27\",\n  'rich'\n]\n", {"httpx", "rich"}),
    ("go.mod", "module x\n\nrequire (\n\tgithub.com/pkg/errors v0.9.1\n)\nrequire golang.org/x/net v0.1.0\n",
     {"github.com/pkg/errors", "golang.org/x/net"}),
    ("Cargo.toml", "[package]\nname = \"x\"\n[dependencies]\nserde = \"1\"\n[dev-dependencies]\ntokio = \"1\"\n",
     {"serde", "tokio"}),
    ("README.md", "requests==1\n", set()),
])
def test_manifests_are_read_for_dependency_names(path, text, names):
    assert codemap._manifest_names(path, text) == names
