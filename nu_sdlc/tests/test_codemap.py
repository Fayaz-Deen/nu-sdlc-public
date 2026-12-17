"""The codebase index (roadmap 5.3): imports, dependents and tests per file, kept for the current
HEAD, and a Blast-Radius suggestion from it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import adopt, cli, codemap  # noqa: E402
from nu_sdlc._hooks import block_handwritten_state as h  # noqa: E402

TREE = {
    "pkg/__init__.py": "",
    "pkg/core.py": "import os\nVALUE = 1\n",
    "pkg/api.py": "from .core import VALUE\nimport json as j\n",
    "main.py": "import pkg.api\n",
    "tests/test_core.py": "from pkg import core\n",
    "web/b.ts": "export const b = 1\n",
    "web/a.ts": "import { b } from './b'\nimport React from 'react'\n",
    "web/b.test.ts": "const { b } = require('./b')\n",
}


def tree(repo, git, files=TREE):
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tree")
    return repo


def test_imports_dependents_and_tests_are_read_from_python_and_typescript(repo, git):
    data = codemap.build(tree(repo, git))
    assert data["imports"]["pkg/api.py"] == ["pkg/core.py"]           # relative import; json and os are no repo files
    assert data["imports"]["main.py"] == ["pkg/api.py"]
    assert data["imports"]["tests/test_core.py"] == ["pkg/__init__.py", "pkg/core.py"]
    assert data["imports"]["web/a.ts"] == ["web/b.ts"] and data["imports"]["web/b.test.ts"] == ["web/b.ts"]
    assert data["dependents"]["pkg/core.py"] == ["pkg/api.py", "tests/test_core.py"]
    assert data["tests"] == {"pkg/__init__.py": ["tests/test_core.py"], "pkg/core.py": ["tests/test_core.py"],
                             "web/b.ts": ["web/b.test.ts"]}
    assert "web/a.ts" not in data["dependents"]                       # nothing imports it


def test_impact_suggests_the_paths_their_dependents_and_tests(repo, git):
    tree(repo, git)
    out = codemap.impact(repo, ["pkg/core.py"])
    assert out["dependents"] == ["pkg/api.py"] and out["tests"] == ["tests/test_core.py"]
    assert out["suggested"] == ["pkg/api.py", "pkg/core.py", "tests/test_core.py"]   # direct dependents only: not main.py
    assert codemap.impact(repo, ["web/b.ts"])["suggested"] == ["web/a.ts", "web/b.test.ts", "web/b.ts"]


def test_a_read_after_a_new_commit_builds_the_index_again(repo, git):
    tree(repo, git)
    first = codemap.load(repo)
    assert codemap.path(repo).is_file() and codemap.load(repo) == first        # same HEAD: the stored copy
    tree(repo, git, {"pkg/cli.py": "from pkg.core import VALUE\n"})
    assert "pkg/cli.py" in codemap.impact(repo, ["pkg/core.py"])["dependents"]
    assert json.loads(codemap.path(repo).read_text())["head"] != first["head"]


def test_adopt_builds_the_index(repo, git):
    tree(repo, git)
    out = adopt.adopt(repo)
    assert out["codemap"]["importing_files"] == 5 and codemap.path(repo).is_file()


def test_the_cli_builds_and_suggests(repo, git, capsys):
    tree(repo, git)
    assert cli.main(["--root", str(repo), "codemap", "build"]) == 0
    assert json.loads(capsys.readouterr().out)["files_with_tests"] == 3
    assert cli.main(["--root", str(repo), "codemap", "impact", "web/b.ts"]) == 0
    assert json.loads(capsys.readouterr().out)["tests"] == ["web/b.test.ts"]


def test_only_the_cli_writes_the_index():
    assert h.decide({"tool_name": "Edit", "tool_input": {"file_path": "/w/p/nu-sdlc/codemap.json", "new_string": "x"}})[0] == 2
    assert h.decide({"tool_name": "Bash", "tool_input": {"command": "echo x > nu-sdlc/codemap.json"}})[0] == 2
