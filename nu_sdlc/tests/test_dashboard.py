"""`nu-sdlc dashboard`: one self-contained page from the records on disk. It reads only, escapes every
piece of text and loads nothing."""
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, dashboard, decisions, memory  # noqa: E402


def page(root) -> str:
    return dashboard.render(dashboard.collect(root))


def test_an_empty_repository_renders_with_nothing_waiting(repo):
    html = page(repo)
    assert html.startswith("<!DOCTYPE html>") and "Nothing waits for a human." in html
    assert "No epic yet." in html and "No human is enrolled" in html


def test_the_page_loads_nothing_and_escapes_every_text(repo):
    epic = artifacts.new_artifact(repo, "epic", "<script>alert(1)</script>")
    artifacts.new_artifact(repo, "story", 'A "quoted" & <b>bold</b> story', fields={"Epic": epic.id}, acs=[("a", "shell true")])
    html = page(repo)
    assert "default-src 'none'" in html and "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html and "&lt;b&gt;bold&lt;/b&gt;" in html
    assert "http://" not in html and "https://" not in html and "src=" not in html


def test_epic_stages_story_board_and_open_decisions_show(repo):
    epic = artifacts.new_artifact(repo, "epic", "Checkout totals")
    story = artifacts.new_artifact(repo, "story", "Round the total", fields={"Epic": epic.id}, acs=[("a", "shell true")])
    memory.log_event(repo, "02-brd", "nu-prd-creator", epic.id, "ok", note="doc=brd.md")
    memory.log_event(repo, "03-prd", "nu-prd-creator", epic.id, "started")
    memory.log_event(repo, "10-implementation", "nu-developer", story.id, "fail")
    decisions.defer(repo, story.id, "Which rounding rule?", ["half up", "bankers"], asked_by="nu-developer")
    m = dashboard.collect(repo)
    assert m["epics"][0]["stages"] == {"02-brd": "ok", "03-prd": "started"}
    assert m["stories"][0]["stages"] == {"10-implementation": "fail"} and m["stories"][0]["status"] == "Draft"
    assert [a["text"] for a in m["attention"]] == ["Which rounding rule?"]
    html = dashboard.render(m)
    assert "Needs a human (1)" in html and "half up / bankers" in html and "Round the total" in html


def test_the_command_writes_the_page_and_only_the_page(repo, capsys):
    before = sorted(p.relative_to(repo) for p in repo.rglob("*") if ".git" not in p.parts)
    assert cli.main(["--root", str(repo), "dashboard"]) == 0
    out = repo / "nu-sdlc" / "dashboard.html"
    assert out.exists() and str(out.resolve()) in capsys.readouterr().out
    after = sorted(p.relative_to(repo) for p in repo.rglob("*") if ".git" not in p.parts)
    assert set(after) - set(before) == {Path("nu-sdlc/dashboard.html")}


def test_watch_needs_a_sane_interval_and_sets_the_reload(repo, tmp_path):
    assert cli.main(["--root", str(repo), "dashboard", "--watch", "1"]) == 2
    out = dashboard.write(repo, tmp_path / "d.html", refresh=30)
    assert '<meta http-equiv="refresh" content="30">' in out.read_text()


def test_model_usage_shows_only_what_was_recorded_and_unknown_cost(repo):
    from nu_sdlc import usage
    epic = artifacts.new_artifact(repo, "epic", "E")
    s = artifacts.new_artifact(repo, "story", "S", fields={"Epic": epic.id}, acs=[("a", "shell true")])
    usage.record(repo, s.id, "nu-developer", model="model-x", usd=1.25, tokens_in=7)
    usage.record(repo, s.id, "nu-developer", model="model-x")
    html = page(repo)
    assert "Model usage (as reported)" in html and "spend 1.25 USD" in html
    assert "runs with no cost on record 1" in html and "model-x" in html and "cost per Done story unknown" in html


# ---------- attacks (readiness O1) ----------

HOSTILE = ['<script>alert(1)</script>', '"><img src=x onerror=alert(1)>', "'><svg onload=alert(1)>",
           '</style><script>alert(2)</script>', '<meta http-equiv="refresh" content="0;url=https://evil.example">',
           '<a href="javascript:alert(3)">x</a>', '<iframe srcdoc="<script>alert(4)</script>"></iframe>',
           '<base href="https://evil.example/">', '<link rel="stylesheet" href="https://evil.example/x.css">']


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs = set(), []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs += [(tag, k, v or "") for k, v in attrs]


def _parsed(text):
    p = _Tags()
    p.feed(text)
    return p


def test_hostile_text_in_every_channel_stays_text(repo):
    """Every place an agent can put text (titles, fields, decisions, ledger agent, stage and note, a usage
    model) carries markup that would load, run or redirect. The page holds only its own tags."""
    clean = _parsed(page(repo))
    epic = artifacts.new_artifact(repo, "epic", HOSTILE[0])
    story = artifacts.new_artifact(repo, "story", HOSTILE[1], fields={"Epic": epic.id, "Blast-Radius": HOSTILE[2]},
                                   acs=[(HOSTILE[3], "shell true")])
    decisions.defer(repo, story.id, HOSTILE[4], [HOSTILE[5], HOSTILE[6]], asked_by=HOSTILE[7])
    for i, text in enumerate(HOSTILE):
        memory.log_event(repo, "10-implementation" if i % 2 else text, text, story.id, "info", note=text)
    memory.log_event(repo, "10-implementation", "nu-developer", story.id, "fail", note=HOSTILE[8])
    html = page(repo)
    got = _parsed(html)
    assert got.tags <= clean.tags | {"span", "br"}, got.tags - clean.tags
    assert [a for a in got.attrs if a[1].startswith("on") or a[1] in ("src", "href", "srcdoc", "action")] == []
    assert [a for a in got.attrs if a[0] == "meta" and a[1] == "http-equiv"] == [
        ("meta", "http-equiv", "Content-Security-Policy")]
    assert html.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 2      # it was shown, as text
