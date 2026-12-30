"""A booked coach leaves eleven players on the pitch; an unnumbered player does not."""

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchEvent, MatchLineup, Result, Team
from zucai.predict.goal_pricing import history

TEAMS = (11, 12)
KICKOFF = pd.Timestamp("2026-08-04T10:00Z")
CUTOFF = KICKOFF + pd.Timedelta(days=1)
PAGE = dict(
    provider="apif",
    provider_fixture_id="1",
    match_id="apif:1",
    period_basis="90",
    extra_time_included=False,
    eligible_90=True,
    available_utc=KICKOFF + pd.Timedelta(hours=3),
    availability_basis="captured",
    captured_utc=KICKOFF + pd.Timedelta(hours=3),
    raw_sha256="0" * 64,
    raw_location="offline:fixture",
    parser_version="synthetic-t264",
    version=1,
)


def _row(kind, key, side, value, **fields):
    team = TEAMS[side == "away"]
    return kind(
        **PAGE, record_key=key, side=side, team_id=team, raw_value=value, value=value, **fields
    )


def _card(key, side, name, *, number=None, detail="Red Card", elapsed=45):
    value = {"player": {"id": number, "name": name}}
    fields = dict(endpoint="events", event_type="Card", detail=detail, elapsed=elapsed)
    return _row(MatchEvent, key, side, value, player_id=number, **fields)


def _events(*cards, home_coach="B. Svensson", away_coach="A. Ferreira"):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Team(id=number, name=f"球队{number}") for number in TEAMS)
        session.flush()
        session.add(
            Match(
                match_id="apif:1",
                source="apif",
                league="离线赛事",
                home_team_id=TEAMS[0],
                away_team_id=TEAMS[1],
                kickoff_utc=KICKOFF,
                status="finished",
            )
        )
        session.flush()
        score = dict(home_goals=1, away_goals=1, available_source="captured")
        session.add(Result(match_id="apif:1", available_utc=PAGE["available_utc"], **score))
        for side, name in (("home", home_coach), ("away", away_coach)):
            coach = {"coach": {"id": 7, "name": name}}
            fields = dict(endpoint="lineups", role="team", captured_before_kickoff=False)
            session.add(_row(MatchLineup, f"{side}:team", side, coach, **fields))
        session.add_all(cards)
        session.flush()
        [row] = history.HistoryCorpus(session).view(CUTOFF)
    engine.dispose()
    return row["home_events"], row["away_events"]


@pytest.mark.parametrize("name", ["B. Svensson", "Bo Svensson", "bo svénsson"])
@pytest.mark.parametrize("detail", ["Red Card", "Second Yellow card", "Yellow Red Card"])
def test_a_booked_coach_leaves_eleven_players(name, detail):
    home, away = _events(_card("a", "home", name, detail=detail))
    assert home == dict(penalties=0, own_goals=0, red_minutes=(), red_fraction=0.0)
    assert away["red_fraction"] == 0.0


@pytest.mark.parametrize(
    "card",
    [
        _card("a", "home", "Wyldson"),
        _card("a", "home", None),
        _card("a", "home", "A. Ferreira"),
        _card("a", "home", "B. Svensson", number=9),
    ],
    ids=["another name", "no name", "the other side's coach", "a player with a number"],
)
def test_every_other_red_card_still_leaves_ten(card):
    home, _ = _events(card)
    assert home["red_minutes"] == (45,) and home["red_fraction"] == 0.5


@pytest.mark.parametrize("name", ["B. Svensson", None])
def test_a_coach_without_a_name_clears_nobody(name):
    home, _ = _events(_card("a", "home", name), home_coach=None)
    assert home["red_fraction"] == 0.5


def test_the_rest_of_the_page_still_counts():
    cards = _card("a", "home", "Bo Svensson", elapsed=30), _card("b", "home", "J. Lee", number=5)
    home, _ = _events(*cards)
    assert home["red_minutes"] == (45,) and home["red_fraction"] == 0.5


def test_a_coach_card_corrected_to_a_player_card_costs_a_player():
    original = _card("a", "home", "B. Svensson")
    corrected = _card("a", "home", "J. Lee", number=9)
    corrected.version = 2
    corrected.raw_sha256 = "1" * 64
    corrected.captured_utc = corrected.available_utc = PAGE["captured_utc"] + pd.Timedelta(hours=1)
    home, _ = _events(original, corrected)
    assert home["red_minutes"] == (45,) and home["red_fraction"] == 0.5


def test_only_red_cards_are_looked_up(monkeypatch):
    found, read = [], history._coach_cards
    monkeypatch.setattr(history, "_coach_cards", lambda session: found.append(read(session)) or ())
    _events(
        _card("a", "home", "B. Svensson", detail="Yellow Card"), _card("b", "home", "B. Svensson")
    )
    assert [card[2] for card in found[0]] == ["b"]


def test_a_database_without_these_tables_has_no_booked_coach():
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        assert history._coach_cards(session) == frozenset()
    engine.dispose()
