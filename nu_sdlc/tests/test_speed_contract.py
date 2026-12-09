"""Speed guards: the checks that run on every commit and every loop turn stay linear in the number
of artifacts, and every agent declares the model it runs on."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, decisions, gate, loop, memory, scan  # noqa: E402
from conftest import code_review, older_repository, security_review  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
N = 20


@pytest.fixture
def root(tmp_path: Path) -> Path:
    assert cli.main(["--root", str(tmp_path), "init", "--product", "t", "--no-install"]) == 0
    return tmp_path


def _stories(root: Path, n: int, status: str) -> list[artifacts.Artifact]:
    older_repository(root)                       # the files are written directly, as an older repository holds them
    epic = artifacts.new_artifact(root, "epic", "E")
    out = []
    for i in range(n):
        s = artifacts.new_artifact(root, "story", f"s{i}", fields={"Epic": epic.id, "Tier": "autonomous"},
                                   acs=[("a", "shell true")])
        artifacts.set_verified(s, 1, "yes (2026-01-01)")
        artifacts.new_artifact(root, "review", f"r{i}",
                               fields={"Story": s.id, "Author": "Engineering", "Reviewer": "QA", "Verdict": "pass"})
        artifacts.set_field(s, "Status", status)
        out.append(s)
    return out


def _count(monkeypatch, module, name: str) -> list[int]:
    calls = [0]
    real = getattr(module, name)

    def counted(*a, **k):
        calls[0] += 1
        return real(*a, **k)

    monkeypatch.setattr(module, name, counted)
    return calls


def test_gate_parses_each_file_a_bounded_number_of_times(root, monkeypatch):
    _stories(root, N, "Done")
    files = 2 * N + 1
    parses = _count(monkeypatch, artifacts, "parse")
    gate.run(root)
    assert parses[0] <= 4 * files, f"{parses[0]} parses for {files} files: gate is re-reading reviews per story"


def test_the_done_checks_read_the_ledger_a_bounded_number_of_times(root, monkeypatch):
    """With `transition_records` every Done story is judged again on each gate run: one shared cache,
    not one read of the ledger per story (the guard runs the gate before every commit)."""
    from nu_sdlc import release
    from conftest import run_git
    run_git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("a\n")
    run_git(root, "add", "a.txt")
    run_git(root, "commit", "-q", "-m", "init")
    head = run_git(root, "rev-parse", "HEAD")
    epic = artifacts.new_artifact(root, "epic", "E")
    stories = [artifacts.new_artifact(root, "story", f"s{i}", fields={"Epic": epic.id, "Tier": "autonomous"},
                                      acs=[("a", "shell true")]) for i in range(N)]
    for s in stories:                            # the records a Done story shows, as the CLI writes them
        memory.log_event(root, "10-implementation", "nu-sdlc", s.id, "info", note=f"branch main from main@{head}")
        memory.log_event(root, "11-verification", "nu-sdlc", s.id, "info", note=f"floor ok commit={head}")
    reads = _count(monkeypatch, memory, "read_events")
    cache: dict = {}
    assert all(release.completed_problems(root, s, cache) == [] for s in stories)
    assert reads[0] <= 6, f"{reads[0]} reads of the ledger for {N} Done stories"


def test_gate_still_reports_a_done_story_without_an_independent_review(root):
    s = _stories(root, 2, "Done")[0]
    for r in artifacts.load_all(root, "review"):
        if r.fields["Story"] == s.id:
            artifacts.set_field(r, "Reviewer", "Engineering")   # the Author's seat
    errs = gate.run(root)
    assert any(s.id in e and "no review where Reviewer differs" in e for e in errs)


def test_next_reads_decisions_once_and_reviews_once(root, monkeypatch):
    stories = _stories(root, N, "Verified")
    for s in stories:
        decisions.defer(root, s.id, "q?", ["a", "b"])
    loads = _count(monkeypatch, decisions, "load")
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and len(out["stories"]) == N
    assert loads[0] <= 2, f"{loads[0]} reads of decisions.jsonl for {N} stories"


def test_next_holds_a_verified_hard_gate_story_for_signoff(root):
    s = _stories(root, 1, "Verified")[0]
    artifacts.set_field(s, "Tier", "hard-gate")
    security_review(root, s.id)                                                   # AGENTS.md rule 3 record
    code_review(root, s.id)                                                       # a review the CLI stamped
    rc, out = loop.next_story(root)
    assert rc == loop.EXIT_AWAITING_HUMAN and "signoff" in out["stories"][0]["why"]


def test_every_agent_declares_a_known_model():
    for p in (REPO / "agents").glob("nu-*.md"):
        m = re.search(r"^model:\s*(\S+)\s*$", p.read_text(), re.M)
        assert m and m.group(1) in scan.MODELS, p.name


def test_scan_fails_on_a_missing_or_unknown_model(tmp_path):
    d = tmp_path / "agents"
    d.mkdir()
    (d / "nu-a.md").write_text("---\nname: nu-a\ndescription: d\ntools: Read\n---\n# nu-a\n")
    (d / "nu-b.md").write_text("---\nname: nu-b\ndescription: d\ntools: Read\nmodel: gpt\n---\n# nu-b\n")
    (d / "nu-c.md").write_text("---\nname: nu-c\ndescription: d\ntools: Read\nmodel: sonnet\n---\n# nu-c\n")
    errs = scan.check_agent_models(tmp_path)
    assert len(errs) == 2 and "nu-a.md" in errs[0] and "nu-b.md" in errs[1]
