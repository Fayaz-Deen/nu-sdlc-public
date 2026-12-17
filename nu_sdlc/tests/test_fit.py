"""A quick story needs a recorded fit check: `nu-sdlc fit` writes it, `new story` and the gate read it."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nu_sdlc import artifacts, cli, gate, index, interview, memory  # noqa: E402

ALL_YES = ["--small", "yes", "--no-data-store", "yes", "--no-shared-contract", "yes",
           "--no-signin-payment-infra", "yes"]


def quick_epic(root):
    return artifacts.new_artifact(root, "epic", "Fix the footer year", fields={"Origin": "quick"}).id


def fit(root, epic, *lines, by="nu-prd-creator"):
    return cli.main(["--root", str(root), "fit", epic, *(lines or ALL_YES), "--by", by])


def quick_story(root, epic):
    return artifacts.new_artifact(root, "story", "Footer", fields={"Epic": epic, "Tier": "async-review"},
                                  acs=[("G W T", "shell true")])


def test_a_fit_that_holds_is_recorded_by_the_cli(repo, capsys):
    ep = quick_epic(repo)
    assert fit(repo, ep) == 0
    ev = memory.read_events(repo, stage="quick", artifact_id=ep)[-1]
    assert ev["agent"] == "nu-sdlc" and ev["outcome"] == "info"
    assert "small=yes" in ev["note"] and "by=nu-prd-creator" in ev["note"]
    assert interview.fits(repo, ep) is True


def test_a_fit_with_a_no_says_the_request_takes_the_full_pipeline(repo, capsys):
    ep = quick_epic(repo)
    capsys.readouterr()
    assert fit(repo, ep, "--small", "yes", "--no-data-store", "no", "--no-shared-contract", "yes",
               "--no-signin-payment-infra", "yes") == 0
    assert "full pipeline" in capsys.readouterr().out
    assert interview.fits(repo, ep) is False


def test_a_quick_story_is_refused_without_a_fit_record(repo):
    ep = quick_epic(repo)
    with pytest.raises(SystemExit) as e:
        quick_story(repo, ep)
    assert "nu-sdlc fit" in str(e.value)


def test_a_quick_story_opens_after_a_fit_that_holds_and_the_latest_record_decides(repo):
    ep = quick_epic(repo)
    fit(repo, ep)
    quick_story(repo, ep)
    fit(repo, ep, "--small", "no", "--no-data-store", "yes", "--no-shared-contract", "yes",
        "--no-signin-payment-infra", "yes")
    with pytest.raises(SystemExit):
        quick_story(repo, ep)


def test_the_gate_names_a_quick_story_with_no_fitting_record(repo):
    ep = quick_epic(repo)
    fit(repo, ep)
    s = quick_story(repo, ep)
    index.write(repo)
    assert not [e for e in gate.run(repo) if s.id in e]
    fit(repo, ep, "--small", "yes", "--no-data-store", "yes", "--no-shared-contract", "no",
        "--no-signin-payment-infra", "yes")
    assert any(s.id in e and "fit" in e for e in gate.run(repo))


def test_a_fit_logged_by_hand_does_not_count(repo):
    ep = quick_epic(repo)
    note = "fit fits: small=yes; no-data-store=yes; no-shared-contract=yes; no-signin-payment-infra=yes"
    assert cli.main(["--root", str(repo), "log", "quick", "nu-prd-creator", ep, "info", "--note", note]) == 0
    assert interview.fits(repo, ep) is False
    with pytest.raises(SystemExit):
        fit(repo, ep, by="nu-sdlc")                         # the reserved name is the CLI's own


def test_a_hotfix_story_needs_no_fit_record(repo):
    ep = artifacts.new_artifact(repo, "epic", "Outage", fields={"Origin": "hotfix"}).id
    quick_story(repo, ep)


NO_FIT = ["--small", "yes", "--no-data-store", "no", "--no-shared-contract", "yes", "--no-signin-payment-infra", "yes"]


def test_a_humans_fit_authorization_replayed_on_another_epic_does_not_count(repo, as_human):
    """Attack (readiness R1): after "does not fit", only a human's authorization makes an epic quick again.
    The authorization a human gave for one epic, copied into a record for another, is not that one's."""
    a, b = quick_epic(repo), quick_epic(repo)
    for ep in (a, b):
        assert fit(repo, ep, *NO_FIT) == 0
    assert fit(repo, a, by="nu") == 0                       # the human, at the terminal, for A
    real = memory.read_events(repo, stage="quick", artifact_id=a)[-1]["note"]
    assert interview.fits(repo, a) and "auth=" in real
    memory.log_event(repo, "quick", "nu-sdlc", b, "info", note=real)   # the same record, written for B
    assert interview.fits(repo, b) is False
    with pytest.raises(SystemExit, match="nu-sdlc fit"):
        quick_story(repo, b)
