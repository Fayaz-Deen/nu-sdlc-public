"""`nu-sdlc export`: epics and stories as CSV or JSON for a tracker; a read."""
import csv
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli  # noqa: E402


def seed(repo):
    epic = artifacts.new_artifact(repo, "epic", "Checkout totals")
    story = artifacts.new_artifact(repo, "story", "=HYPERLINK(\"x\") round the total",
                                   fields={"Epic": epic.id, "Points": "3", "Depends-On": ""},
                                   acs=[("When a total has three decimals, the system shall round half up", "shell true")])
    return epic, story


def test_json_has_one_row_per_epic_and_story_with_its_fields(repo, capsys):
    epic, story = seed(repo)
    assert cli.main(["--root", str(repo), "export", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(r["id"], r["type"]) for r in data] == [(epic.id, "epic"), (story.id, "story")]
    s = data[1]
    assert s["epic"] == epic.id and s["points"] == "3" and s["acs_total"] == "1" and s["acs_passed"] == "0"
    assert s["acceptance_criteria"].startswith("AC1: When a total")


def test_csv_neutralises_spreadsheet_formulas(repo, capsys):
    seed(repo)
    assert cli.main(["--root", str(repo), "export"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows[1]["title"].startswith("'=HYPERLINK")


def test_export_to_a_file_changes_nothing_in_the_state(repo, tmp_path):
    seed(repo)
    state = {p: p.read_bytes() for p in (repo / "nu-sdlc").rglob("*") if p.is_file()}
    out = tmp_path / "x.csv"
    assert cli.main(["--root", str(repo), "export", "--out", str(out)]) == 0
    assert out.read_text().startswith("id,type,title,status")
    assert {p: p.read_bytes() for p in (repo / "nu-sdlc").rglob("*") if p.is_file()} == state
