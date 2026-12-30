"""A long history repeats its facts: each one is kept once, and no number changes."""

import json

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _coach, _event, _fixture, _stat
from test_t142_history import db_session as db_session
from zucai.models import MatchStat
from zucai.predict.goal_pricing import absence_history, history, t164_players
from zucai.stats_audit import AUDIT_FIELDS

AT = KICKOFF + pd.Timedelta(days=60)
PROFILES = (
    {},
    dict(extended_technical=True),
    dict(extended_technical=True, metric_profile=history.FULL_METRIC_PROFILE),
)


@pytest.fixture
def corpus(db_session):
    games = [
        _fixture(db_session, f"apif:{n}", kickoff=KICKOFF + pd.Timedelta(days=4 * n))
        for n in range(1, 8)
    ]
    for side in ("home", "away"):
        _stat(db_session, games[0], "shots", side, 3, 9)
        _stat(db_session, games[0], "corners", side, 3, 9)
        _coach(db_session, games[1], side, 3, 77)
        _event(db_session, games[2], side, side, 3, "Card", "Red Card", 60)
        _stat(db_session, games[3], "offsides", side, 3, None)
    for row in db_session.new:
        if isinstance(row, MatchStat):
            row.raw_sha256 = "a" * 64  # one page, many rows
    db_session.flush()
    return history.HistoryCorpus(db_session)


def _one(values):
    return len({id(value) for value in values}) == 1


def test_a_page_keeps_one_object_of_each_text_clock_and_value(corpus):
    rows = corpus._statistics["apif:1"]
    assert len(rows) == 4
    for field in ("captured", "provider", "fixture_id", "conservative", "three_hours"):
        assert _one(getattr(row, field) for row in rows), field
    shots = [row for row in rows if row.key.endswith("shots")]
    assert [row.value for row in shots] == [("shots", 9.0)] * 2 and _one(r.value for r in shots)
    full = corpus._full_statistics["apif:1"]
    assert _one(row.snapshot for row in full if row.side == "home")
    assert {row.side for row in full} == {row.snapshot[3] for row in full} == {"home", "away"}


def test_a_result_row_points_at_the_texts_and_clock_of_its_fixture(corpus):
    rows = corpus.view(AT)
    assert len(rows) == 7
    for row in rows:
        fixture = corpus._fixtures[row["match_id"]]
        for field in ("match_id", "source", "league", "kickoff_utc"):
            assert row[field] is fixture[field], field


@pytest.mark.parametrize("options", PROFILES)
def test_games_without_a_page_share_one_blank_and_read_like_the_long_way(corpus, options):
    rows = {row["match_id"]: row for row in corpus.view(AT, with_schedule=False, **options)}
    for row in rows.values():
        long_way = dict(member_ids=row["member_ids"])
        corpus._add_technical(long_way, AT, history.CONSERVATIVE, **options)
        assert {key: row[key] for key in long_way} == long_way
    assert rows["apif:1"]["home_stats"] == {"shots": 9.0, "corners": 9.0}
    assert [rows[f"apif:{n}"]["home_coach_id"] for n in (1, 2, 3)] == [None, 77, None]
    assert rows["apif:3"]["home_events"]["red_minutes"] == (60,)
    if options == PROFILES[-1]:
        assert rows["apif:4"]["team_blank_counts"]["offsides"]["missing"] == 2
    for key in ("home_stats", "away_stats", "home_events", "away_events"):
        assert rows["apif:5"][key] == {}
        assert rows["apif:5"][key] is rows["apif:6"][key] is rows["apif:7"][key], key


class _Lists:
    """Two games have a real list; the others have none, for two different reasons."""

    def cells(self, row, cutoff, *, mode):
        assert mode == "training"
        game = int(row["match_id"].removeprefix("apif:"))
        if game > 2:
            return absence_history._unknown("no_page" if game % 2 else "index_missing")
        return {
            f"{side}_absence": absence_history._cell(count=game, source="backfilled")
            for side in history._SIDES
        }


def test_games_without_a_list_share_their_cells_inside_one_reading_only(corpus):
    corpus._absences = _Lists()
    first, second = ({row["match_id"]: row for row in corpus.view(AT)} for _ in range(2))
    for row in first.values():
        expected = corpus._absences.cells(row, AT, mode="training")
        assert {key: row[key] for key in expected} == expected
    for key in ("home_absence", "away_absence"):
        assert first["apif:3"][key] is first["apif:5"][key] is first["apif:7"][key]
        assert first["apif:4"][key] is first["apif:6"][key]
    # A caller that writes into its own rows cannot reach the next reading.
    first["apif:3"]["home_absence"]["listed"] = True
    first["apif:5"]["home_stats"]["shots"] = 1.0
    assert not second["apif:3"]["home_absence"]["listed"]
    assert second["apif:5"]["home_stats"] == {}


def test_captures_of_an_unchanged_page_share_their_members(tmp_path):
    base = dict.fromkeys(AUDIT_FIELDS, "") | dict(
        provider_fixture_id="100",
        outcome="ingested",
        raw_sha256="a" * 64,
        raw_location="fixture://page",
    )
    lineup = json.dumps(dict(valid_keys=["home:team", "home:start:4242", "home:start:777"]))
    events = json.dumps(dict(record_keys=["home:60", "away:75"], rejected=0))
    rows = [
        base | dict(captured_utc=f"2024-09-10T1{hour}:00:00Z", endpoint=endpoint, detail=detail)
        for hour in range(2)
        for endpoint, detail in (("lineups", lineup), ("events", events))
    ]
    audit = tmp_path / history.AUDIT_FILE
    audit.parent.mkdir(parents=True)
    pd.DataFrame(rows, columns=AUDIT_FIELDS).to_csv(audit, index=False)

    captures = t164_players._read_lineup_captures(audit, {}, {})["100", "home"]
    assert [row.starters for row in captures] == [(777, 4242)] * 2
    assert _one(row.starters[1] for row in captures)
    assert _one(row.sha256 for row in captures) and _one(row.location for row in captures)
    pages = history._read_event_pages(tmp_path)["100"]
    assert [keys for _, keys in pages] == [{"home:60", "away:75"}] * 2
    assert _one(keys for _, keys in pages)
