"""The week's card comes with the first scoring after the week is over, whichever run that is."""

import hashlib
import sys
from datetime import UTC, datetime

import pytest

from test_t144_weekly_scorecard import FRIDAY, _files
from test_t144_weekly_scorecard import weekly_archive as weekly_archive
from zucai.scoreboard import command, weekly

CARD = f"{weekly.DIRECTORY}/{FRIDAY}.md"


@pytest.fixture
def clock(monkeypatch):
    """Stop the clock of both modules at a given UTC instant."""

    def at(value):
        class Stopped(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromisoformat(value).replace(tzinfo=UTC).astimezone(tz)

        for module in (command, weekly):
            monkeypatch.setattr(module, "datetime", Stopped)

    return at


@pytest.fixture
def scoreboard(weekly_archive, monkeypatch, tmp_path):
    """Run the command as the workflow does and return the card it hands to the digest."""
    archive, _ = weekly_archive
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    def call(*options):
        output.write_text("")
        monkeypatch.setattr(sys, "argv", ["scoreboard", *options, "--archive", str(archive)])
        command.main()
        return output.read_text().removeprefix("weekly_scorecard=").strip()

    return call


def made(archive, *days):
    """Store an earlier card, with no more in it than the next one reads."""
    root = archive / weekly.DIRECTORY
    root.mkdir(parents=True, exist_ok=True)
    empty = {"comparisons": {"formal_odds": {"difference": None}}}
    for day in days:
        text = b"card"
        card = dict(
            schema_version=1,
            revision=1,
            period_end_beijing=day,
            period={"markets": dict.fromkeys(weekly.POOLS, empty)},
            markdown_sha256=hashlib.sha256(text).hexdigest(),
        )
        weekly._write_pair(root, day, text, card)


@pytest.mark.parametrize(
    "now,cards,expected",
    [
        ("2026-11-06T07:59:59", ["2026-10-30"], None),
        ("2026-11-06T08:00:00", ["2026-10-30"], FRIDAY),
        ("2026-11-06T08:00:00", ["2026-10-30", FRIDAY], None),
        # A slot of Thursday that GitHub starts at 01:15 on Friday in Beijing.
        ("2026-11-05T17:15:00", ["2026-10-30"], None),
        # No run on Friday: any later one makes up for it, until the next week is over.
        ("2026-11-06T18:00:00", ["2026-10-30"], FRIDAY),
        ("2026-11-09T04:00:00", [], FRIDAY),
        ("2026-11-13T07:59:59", ["2026-10-30"], FRIDAY),
        ("2026-11-13T08:00:00", [FRIDAY], "2026-11-13"),
    ],
)
def test_the_newest_finished_week_without_a_card_is_due(tmp_path, now, cards, expected):
    made(tmp_path, *cards)
    found = weekly.due(tmp_path, now + "+00:00")
    assert (found and found.isoformat()) == expected


def test_the_first_scoring_after_the_week_makes_its_card_once(weekly_archive, scoreboard, clock):
    archive, _ = weekly_archive
    made(archive, "2026-10-30")
    before = _files(archive / weekly.DIRECTORY)
    clock("2026-11-06T05:10:00")
    assert scoreboard("run") == ""
    assert _files(archive / weekly.DIRECTORY) == before
    clock("2026-11-06T10:30:00")
    assert scoreboard("run", "--dispatch-options", '{"slot":"late"}') == CARD
    stored = _files(archive / weekly.DIRECTORY)
    assert {path.name for path in stored.keys() - before.keys()} == {
        f"{FRIDAY}.md",
        f"{FRIDAY}.json",
    }
    # Neither the next run nor the step for the scheduled slot makes another one.
    clock("2026-11-06T14:00:00")
    assert scoreboard("run") == scoreboard("weekly", "--scheduled") == ""
    assert _files(archive / weekly.DIRECTORY) == stored


def test_the_scheduled_slot_waits_for_the_end_of_the_week(weekly_archive, scoreboard, clock):
    archive, _ = weekly_archive
    made(archive, "2026-10-30")
    clock("2026-11-05T18:24:00")  # 02:24 on Friday in Beijing.
    assert scoreboard("weekly", "--scheduled") == ""
    clock("2026-11-06T09:50:00")
    assert scoreboard("weekly", "--scheduled") == CARD


@pytest.mark.parametrize(
    "options", [("run", "--dispatch-options", "{}"), ("weekly", "--scheduled")]
)
def test_a_missed_friday_is_made_up_once_on_monday(weekly_archive, scoreboard, clock, options):
    archive, _ = weekly_archive
    clock("2026-11-09T02:40:00")
    assert scoreboard(*options) == CARD
    stored = _files(archive / weekly.DIRECTORY)
    assert {path.name for path in stored} == {f"{FRIDAY}.md", f"{FRIDAY}.json"}
    assert scoreboard("run") == scoreboard("weekly", "--scheduled") == ""
    assert _files(archive / weekly.DIRECTORY) == stored


@pytest.mark.parametrize(
    "options", [("--as-of", "2026-11-06T10:00:00+00:00"), ("--replay-days", "3")]
)
def test_looking_back_makes_no_card(weekly_archive, scoreboard, clock, monkeypatch, options):
    monkeypatch.setattr(command, "run", lambda *args, **kwargs: None)
    clock("2026-11-06T10:30:00")
    assert scoreboard("run", *options) == ""
    assert not (weekly_archive[0] / weekly.DIRECTORY).exists()


def test_a_card_that_fails_leaves_the_scores_and_comes_with_the_next_run(
    weekly_archive, scoreboard, clock, monkeypatch, caplog
):
    archive, _ = weekly_archive
    clock("2026-11-06T10:30:00")
    load = weekly._load

    def broken(*args):
        raise OSError("offline disk failure\nsecond line")

    monkeypatch.setattr(weekly, "_load", broken)
    assert scoreboard("run") == ""
    (error,) = [r for r in caplog.records if "每周成绩单没出成" in r.getMessage()]
    assert "offline disk failure" in error.getMessage()
    assert not error.exc_info and len(error.getMessage().splitlines()) == 1
    assert '"as_of_utc": "2026-11-06T10:30:00' in (archive / "scoreboard/summary.json").read_text()
    assert not _files(archive / weekly.DIRECTORY)
    monkeypatch.setattr(weekly, "_load", load)
    assert scoreboard("run") == CARD
