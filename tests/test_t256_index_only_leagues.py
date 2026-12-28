"""T256: 英冠, 法乙 and 巴甲 get fixture links and technical details, never imported matches."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from zucai.cloud_identity_probe import identity_codes
from zucai.db import get_engine, init_db, session_scope
from zucai.league_registry import provider_entries
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.sources.api_football import ApiFootball
from zucai.sources.base import RawStore
from zucai.stats_context import refresh_context
from zucai.stats_schedule import (
    empty_cursor,
    index_units,
    injury_units,
    match_units,
    plan,
    unsupported,
)
from zucai.stats_storage import link_archive

NOW = datetime(2026, 12, 28, 6, tzinfo=UTC)
CODES = {"40", "62", "71"}


def approved(name):
    return dict(
        name=name,
        canonical=name,
        status="approved",
        binding_scope=dict(leagues=["英冠", "法乙", "巴甲"], category="club/men/senior/first"),
        evidence=[dict(kind="offline_test")],
        approved_by="offline-test",
        approved_utc="2026-12-28T00:00:00Z",
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
    )


def season_page(league_id, kickoff):
    row = dict(
        fixture=dict(
            id=9001,
            date=kickoff,
            timestamp=int(datetime.fromisoformat(kickoff).timestamp()),
            status=dict(short="FT"),
        ),
        league=dict(id=league_id, season=2026, round="Regular Season - 5"),
        teams=dict(home=dict(id=11, name="Home"), away=dict(id=12, name="Away")),
    )
    return dict(
        get="fixtures",
        parameters=dict(league=str(league_id), season="2026"),
        errors=[],
        results=1,
        paging=dict(current=1, total=1),
        response=[row],
    )


def stored_match(tmp_path, league, kickoff):
    """One finished match from another source, and names approved for its two provider IDs."""
    aliases = tmp_path / "config/team_aliases/api_football.json"
    aliases.parent.mkdir(parents=True)
    aliases.write_text(json.dumps({league: {"11": approved("主队"), "12": approved("客队")}}))
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队", aliases=[]), Team(id=2, name="客队", aliases=[])])
        session.flush()
        session.add(
            Match(
                match_id="fd:own-1",
                source="fd",
                league=league,
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=kickoff,
                status="finished",
            )
        )
        session.flush()
        session.add(Result(match_id="fd:own-1", home_goals=2, away_goals=1))
    return database, engine, aliases


def save_season_page(tmp_path, league_id, kickoff):
    return RawStore(tmp_path / "raw").save(
        "api-football",
        "fixtures",
        json.dumps(season_page(league_id, kickoff)).encode(),
        "json",
        captured_at=NOW,
        url=f"https://v3.football.api-sports.io/fixtures?league={league_id}&season=2026",
        status_code=200,
    )


LEAGUES = [
    (40, "英冠", "2026-12-12T15:00:00+00:00"),
    (62, "法乙", "2026-12-14T19:45:00+00:00"),
    # A calendar-year season: February still belongs to 2026.
    (71, "巴甲", "2026-02-04T22:00:00+00:00"),
]


@pytest.mark.parametrize("league_id,league,kickoff", LEAGUES)
def test_season_page_links_the_stored_match_and_queues_every_detail(
    tmp_path, monkeypatch, league_id, league, kickoff
):
    database, engine, _ = stored_match(tmp_path, league, kickoff)
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", tmp_path / "config")
    save_season_page(tmp_path, league_id, kickoff)

    assert refresh_context(database, tmp_path / "raw", lambda path: "fixture://" + path.name) == (
        1,
        0,
    )
    with session_scope(engine) as session:
        row = session.scalars(select(ApifFixtureIndex)).one()
        assert (row.match_id, row.league, row.provider_league_id, row.season) == (
            "fd:own-1",
            league,
            league_id,
            2026,
        )
        assert session.scalars(select(Match.match_id)).all() == ["fd:own-1"]
    engine.dispose()
    selection = plan(None, None, None, NOW)
    queued = [
        (item["league_id"], item["fixture_id"], item["endpoint"])
        for item, _ in match_units(
            database, selection, NOW, daily=True, phase="tail", batch_order=True
        )
    ]
    details = ("statistics", "events", "lineups", "players")
    assert queued == [(league_id, "9001", key) for key in details]


@pytest.mark.parametrize("league_id,league,kickoff", LEAGUES)
def test_backfill_run_links_its_season_page_too(tmp_path, league_id, league, kickoff):
    """The one-off backfill takes link_archive, which is given no league table."""
    database, engine, aliases = stored_match(tmp_path, league, kickoff)
    engine.dispose()
    page = save_season_page(tmp_path, league_id, kickoff)
    assert link_archive(
        database,
        page,
        league_id=league_id,
        season=2026,
        aliases_path=aliases,
        raw_location="release:test/page.zip#page.json",
    ) == dict(linked=1, unchanged=0, rejected=0)


def test_scores_and_schedules_never_come_from_this_provider(tmp_path):
    for purpose in ("daily", "backfill"):
        assert not CODES & provider_entries("apif", purpose=purpose).keys()
    for identity in (False, True):
        client = ApiFootball(quota_path=tmp_path / "quota.json", identity_only=identity)
        assert not CODES & client.leagues.keys()
        client.session.close()
    for code in sorted(CODES):
        with pytest.raises(ValueError, match="identity 仅支持"):
            identity_codes(code)


def test_first_backfill_is_twelve_season_pages_and_nine_injury_seasons():
    selection = plan("40,62,71", "2023-2026", "index,injuries", NOW)
    assert [(row["league_id"], row["season"]) for row in index_units(selection)] == [
        (league_id, season) for league_id in (40, 62, 71) for season in range(2023, 2027)
    ]
    asked = [
        (row["league_id"], row["season"])
        for row in injury_units(selection)
        if unsupported(row, empty_cursor()) is None
    ]
    assert asked == [
        (40, 2023),
        (40, 2024),
        (40, 2025),
        (40, 2026),
        (62, 2023),
        (62, 2025),
        (71, 2024),
        (71, 2025),
        (71, 2026),
    ]
