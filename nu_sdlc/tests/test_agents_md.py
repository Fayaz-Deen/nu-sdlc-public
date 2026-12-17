"""The managed nu-sdlc block in a product repo's AGENTS.md (install.write_agents_md / remove_agents_md).

Codex, Hermes, Cursor and most coding agents read AGENTS.md, not .claude/. The block tells them to use
the CLI; it never touches the project's own text, is idempotent, and removes cleanly.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nu_sdlc import cli, install  # noqa: E402

OWN = "# House rules\n\nUse tabs. Never push on Fridays.\n"


def test_a_repo_without_agents_md_gets_one_with_only_the_block(tmp_path):
    assert install.write_agents_md(tmp_path) == "created"
    text = (tmp_path / "AGENTS.md").read_text()
    assert text.startswith(install.AGENTS_BEGIN) and text.rstrip().endswith(install.AGENTS_END)
    assert "nu-sdlc next" in text and "never answers an authentication dialog" in text


def test_the_projects_own_agents_md_text_is_kept_byte_for_byte(tmp_path):
    (tmp_path / "AGENTS.md").write_text(OWN)
    assert install.write_agents_md(tmp_path) == "updated"
    text = (tmp_path / "AGENTS.md").read_text()
    assert text.startswith(OWN) and install.AGENTS_BEGIN in text


def test_running_it_again_changes_nothing(tmp_path):
    (tmp_path / "AGENTS.md").write_text(OWN)
    install.write_agents_md(tmp_path)
    before = (tmp_path / "AGENTS.md").read_bytes()
    assert install.write_agents_md(tmp_path) == "unchanged"
    assert (tmp_path / "AGENTS.md").read_bytes() == before


def test_a_stale_block_is_replaced_in_place_and_text_after_it_is_kept(tmp_path):
    tail = "\n## Later section\nkeep me\n"
    (tmp_path / "AGENTS.md").write_text(OWN + install.AGENTS_BEGIN + "\nold text\n" + install.AGENTS_END + tail)
    assert install.write_agents_md(tmp_path) == "updated"
    text = (tmp_path / "AGENTS.md").read_text()
    assert "old text" not in text and text.startswith(OWN) and text.endswith(tail)
    assert text.count(install.AGENTS_BEGIN) == 1


def test_removal_keeps_the_projects_text_and_deletes_only_a_file_it_created(tmp_path):
    (tmp_path / "AGENTS.md").write_text(OWN)
    install.write_agents_md(tmp_path)
    assert install.remove_agents_md(tmp_path) == "removed"
    assert (tmp_path / "AGENTS.md").read_text() == OWN
    other = tmp_path / "other"
    other.mkdir()
    install.write_agents_md(other)
    assert install.remove_agents_md(other) == "deleted" and not (other / "AGENTS.md").exists()
    assert install.remove_agents_md(other) == "absent"


def test_init_writes_the_block_only_with_agents_md(tmp_path):
    """Opt-in: a plain init writes nothing outside nu-sdlc/ and .claude/ (test_install's clean-tree rule)."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    assert cli.main(["--root", str(a), "init", "--product", "a", "--no-hooks", "--agents-md"]) == 0
    assert install.AGENTS_BEGIN in (a / "AGENTS.md").read_text()
    assert cli.main(["--root", str(b), "init", "--product", "b", "--no-hooks"]) == 0
    assert not (b / "AGENTS.md").exists()


def test_install_remove_agents_md_changes_nothing_else(tmp_path):
    assert cli.main(["--root", str(tmp_path), "init", "--product", "p", "--no-hooks", "--agents-md"]) == 0
    before = sorted(str(p) for p in tmp_path.rglob("*") if "AGENTS.md" not in p.name)
    assert cli.main(["--root", str(tmp_path), "install", "--remove-agents-md"]) == 0
    assert not (tmp_path / "AGENTS.md").exists()
    assert sorted(str(p) for p in tmp_path.rglob("*") if "AGENTS.md" not in p.name) == before
