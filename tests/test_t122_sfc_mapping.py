"""Offline SFC competition and pending club-name evidence."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Team
from zucai.sources.c500 import C500Sfc, SfcFixture, SfcSnapshot
from zucai.sources.sfc import _snapshot_rows, collect_current_sfc

KICKOFF = datetime(2026, 11, 25, 10, tzinfo=UTC)


@pytest.fixture
def session(tmp_path):
    engine = get_engine(tmp_path / "football.db")
    init_db(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _match(session, match_id, league, home, away, kickoff=KICKOFF):
    teams = []
    for name in (home, away):
        team = session.query(Team).filter_by(name=name).one_or_none()
        if team is None:
            team = Team(name=name, aliases=[])
            session.add(team)
        teams.append(team)
    session.flush()
    match = Match(
        match_id=match_id,
        source=match_id.split(":", 1)[0],
        league=league,
        home_team_id=teams[0].id,
        away_team_id=teams[1].id,
        status="scheduled",
        kickoff_utc=kickoff,
    )
    session.add(match)
    session.flush()
    return match


def _fixture(league, home, away, home_id="752", away_id="7805"):
    return SfcFixture(
        seq=1,
        fixture_id="1473936",
        home=home,
        away=away,
        league=league,
        kickoff_utc=KICKOFF,
        ended=False,
        home_id=home_id,
        away_id=away_id,
    )


def _snapshot(session, fixture, bridge=None, *, own_fixtures=False):
    issue = SfcSnapshot("26170", None, [fixture], "deadline_anchored")
    return _snapshot_rows(
        session,
        issue,
        {fixture.fixture_id: bridge} if bridge else {},
        mapped_only=True,
        own_fixtures=own_fixtures,
    )[0]


@pytest.mark.parametrize(
    "stored_league, reverse, clock_delta, bridge_league, away_id, expected",
    [
        ("亚冠精英", False, 0, "亚冠", "7805", "jc:2043004"),
        ("亚冠乙", False, 0, "亚冠", "7805", None),
        ("亚冠", False, 0, "亚冠", "7805", None),
        ("亚冠精英", True, 0, "亚冠", "7805", None),
        ("亚冠精英", False, 2, "亚冠", "7805", None),
        ("亚冠精英", False, 0, "亚冠乙", "7805", None),
        ("亚冠精英", False, 0, "亚冠", "9999", None),
    ],
)
def test_approved_competition_bridge_preserves_other_identity_checks(
    session, stored_league, reverse, clock_delta, bridge_league, away_id, expected
):
    home, away = "大阪钢巴", "曼谷港务"
    fixture = _fixture("亚冠杯", home, away)
    _match(
        session,
        "jc:2043004",
        stored_league,
        *(reversed((home, away)) if reverse else (home, away)),
        KICKOFF + timedelta(minutes=clock_delta),
    )
    bridge = dict(
        fixture_id=fixture.fixture_id,
        jc_id="jc:2043004",
        home=home,
        away=away,
        home_id=fixture.home_id,
        away_id=away_id,
        league=bridge_league,
        kickoff_utc=KICKOFF.isoformat(),
    )
    row = _snapshot(session, fixture, bridge)
    assert row["match_id"] == expected
    assert row["league"] == "亚冠杯"
    if expected is None:
        assert row["reason"] == "conflicting_identity"
    else:
        assert row["matched_identity"]["league"] == "亚冠精英"
        assert row["mapping_evidence"]["league"] == "亚冠"


def test_native_competition_spelling_preserves_the_database_clock_rule(session):
    fixture = _fixture("亚冠精英", "大阪钢巴", "曼谷港务")
    match = _match(
        session,
        "jc:2043004",
        fixture.league,
        fixture.home,
        fixture.away,
        KICKOFF + timedelta(minutes=2),
    )
    bridge = dict(
        fixture_id=fixture.fixture_id,
        jc_id=match.match_id,
        home=fixture.home,
        away=fixture.away,
        home_id=fixture.home_id,
        away_id=fixture.away_id,
        league=fixture.league,
        kickoff_utc=KICKOFF.isoformat(),
    )
    row = _snapshot(session, fixture, bridge)
    assert row["match_id"] == match.match_id
    assert row["kickoff_utc"] == (KICKOFF + timedelta(minutes=2)).isoformat()
    assert row["source_kickoff_utc"] == KICKOFF.isoformat()


def test_italian_cup_exact_search_and_own_fixture_use_the_stored_competition(session):
    cup = _fixture("意杯", "尤文图斯", "萨索洛")
    _match(session, "jc:2043200", "意大利杯", cup.home, cup.away)
    _match(session, "apif:101", "意甲", cup.home, cup.away)
    row = _snapshot(session, cup, own_fixtures=True)
    assert row["match_id"] == "jc:2043200"

    moved = replace(cup, kickoff_utc=KICKOFF + timedelta(days=5))
    row = _snapshot(session, moved, own_fixtures=True)
    assert row["mapping_evidence"]["basis"] == "sfc_own_fixture"
    assert row["matched_identity"]["league"] == "意大利杯"
    assert row["league"] == "意杯"


@pytest.mark.parametrize(
    "league, home, home_id, clock_delta, expected",
    [
        ("意杯", "尤文", "1330", 0, "jc:2043200"),
        ("意杯", "尤文", "1331", 0, None),
        ("意杯", "尤文队", "1330", 0, None),
        ("意杯", "尤文", "1330", 2, None),
        ("友谊赛", "尤文", "1330", 0, None),
    ],
)
def test_approved_club_name_requires_exact_id_and_label_across_competitions(
    session, league, home, home_id, clock_delta, expected
):
    row = _fixture(league, home, "萨索洛", home_id=home_id)
    _match(
        session,
        "jc:2043200",
        "意大利杯" if league == "意杯" else league,
        "尤文图斯",
        row.away,
        KICKOFF + timedelta(minutes=clock_delta),
    )
    result = _snapshot(session, row)
    assert result["match_id"] == expected
    if expected:
        assert result["mapping_evidence"] == {
            "basis": "approved_club_short_names",
            "names": {"home": {"provider_id": "1330", "label": "尤文", "canonical": "尤文图斯"}},
        }
        assert "pending_short_names" not in result["mapping_evidence"]


def test_unregistered_label_leaves_the_existing_exact_match_behavior(session):
    fixture = _fixture("未登记杯", "波鸿", "奥格斯堡")
    _match(session, "apif:1648354", "德国杯", fixture.home, fixture.away)
    row = _snapshot(session, fixture, own_fixtures=True)
    assert row["match_id"] is None
    assert row["candidate_ids"] == []
    assert row["mapping_evidence"]["unregistered_league"] == "未登记杯"
    assert "pending_short_names" not in row["mapping_evidence"]

    _match(session, "jc:100", fixture.league, fixture.home, fixture.away)
    row = _snapshot(session, fixture, own_fixtures=True)
    assert row["match_id"] == "jc:100"
    assert row["mapping_evidence"] == {"basis": "exact_team_names"}


def test_pending_short_name_lists_only_a_unique_possible_fixture(session):
    fixture = _fixture("德国杯", "波鸿", "奥格斯", home_id="695", away_id="99923")
    _match(session, "apif:1648354", "德国杯", "波鸿", "奥格斯堡")
    _match(session, "apif:other-side", "德国杯", "赫塔", "波鸿")
    _match(session, "apif:other-league", "德甲", "波鸿", "沙尔克")
    row = _snapshot(session, fixture, own_fixtures=True)
    assert row["match_id"] is None and row["candidate_ids"] == []
    assert row["mapping_evidence"]["pending_short_names"] == [
        dict(side="away", provider_team_id="99923", listed_name="奥格斯")
    ]
    assert row["mapping_evidence"]["possible_fixture"] == dict(
        match_id="apif:1648354", home="波鸿", away="奥格斯堡"
    )
    assert session.get(Match, "c500:1473936") is None
    assert session.query(Team).filter_by(name="奥格斯").one_or_none() is None

    _match(session, "apif:other-game", "德国杯", "波鸿", "柏林联合")
    ambiguous = _snapshot(session, fixture, own_fixtures=True)
    no_same_time = _snapshot(session, replace(fixture, kickoff_utc=KICKOFF + timedelta(days=1)))
    assert ambiguous["match_id"] is None and no_same_time["match_id"] is None
    for row in (ambiguous, no_same_time):
        assert "pending_short_names" in row["mapping_evidence"]
        assert "possible_fixture" not in row["mapping_evidence"]


def test_absent_provider_id_remains_an_unknown_team(session):
    fixture = _fixture("德国杯", "波鸿", "无名队", away_id=None)
    _match(session, "apif:1648354", "德国杯", "波鸿", "奥格斯堡")
    row = _snapshot(session, fixture, own_fixtures=True)
    assert row["match_id"] is None
    assert row["mapping_evidence"] == dict(
        basis="exact_team_names", own_fixture_team_gaps={"away": "team_missing"}
    )


def test_known_competition_without_stored_history_is_not_an_unregistered_label(session):
    fixture = _fixture("法乙", "波鸿", "奥格斯堡")
    _match(session, "apif:1648354", "德国杯", fixture.home, fixture.away)
    row = _snapshot(session, fixture, own_fixtures=True)
    assert row["match_id"] is None
    assert row["mapping_evidence"] == dict(
        basis="exact_team_names",
        own_fixture_team_gaps={"home": "league_history_missing", "away": "league_history_missing"},
    )


def test_collection_lists_pending_names_only_from_captures_in_that_batch(tmp_path, monkeypatch):
    path = tmp_path / "football.db"
    engine = get_engine(path)
    init_db(engine)
    raw = (Path(__file__).parents[1] / "data/fixtures/t07/26156.html").read_bytes()
    issue = C500Sfc().parse(raw)[0]
    kickoff = issue.fixtures[0].kickoff_utc
    first = replace(
        issue.fixtures[0],
        league="德国杯",
        home="波鸿",
        away="奥格斯",
        home_id="695",
        away_id="99923",
    )
    others = [replace(row, home_id=None, away_id=None) for row in issue.fixtures[1:]]

    def capture(_, **kwargs):
        if kwargs and kwargs["issue"] != issue.issue_no:
            raise ValueError("期号不一致")
        return (
            issue,
            raw,
            dict(url="https://trade.500.com/sfc/", fetched_at_utc=observed.isoformat()),
        )

    with session_scope(engine) as session:
        _match(session, "apif:1648354", "德国杯", "波鸿", "奥格斯堡", kickoff)
    engine.dispose()
    observed = issue.sale_end_utc - timedelta(minutes=10)
    issue = replace(issue, fixtures=[first, *others])
    monkeypatch.setattr("zucai.sources.sfc.fetch_official_notices", lambda: [])
    monkeypatch.setattr("zucai.sources.sfc._capture_500", capture)
    monkeypatch.setattr("zucai.sources.sfc._collect_500_bridge", lambda *a, **k: ((), observed, []))
    result = collect_current_sfc(path)
    assert result["status"] == "complete"
    assert result["pending_short_names"] == [
        dict(
            issue_no=issue.issue_no,
            seq=1,
            league="德国杯",
            side="away",
            provider_team_id="99923",
            listed_name="奥格斯",
            observed_utc=observed.isoformat(),
            possible_fixture=dict(match_id="apif:1648354", home="波鸿", away="奥格斯堡"),
        )
    ]

    observed += timedelta(minutes=1)
    issue = replace(issue, fixtures=[replace(first, away="奥格斯堡"), *others])
    result = collect_current_sfc(path)
    assert result["status"] == "complete" and result["mapped"] == 1
    assert "pending_short_names" not in result
