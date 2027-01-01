"""The lottery sells World Cup qualifiers of every confederation as 世预赛."""

from dataclasses import replace

import pytest
from sqlalchemy import select

from test_t54_jc_aliases import CAPTURED, KICKOFF, schedule
from test_t54_jc_aliases import database as database
from zucai.db import session_scope
from zucai.models import Match, Team
from zucai.national_match_links import compatible_national_league, national_jc_candidate
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX
from zucai.predict.goal_pricing.national_targets import route_national_target, valid_national_route
from zucai.sources.sporttery import save_schedule

PLAYED = "世预赛亚洲区"
TEAMS = {"样本甲国": "990101", "样本乙国": "990102"}


def test_a_qualifier_is_stored_beside_the_rest_and_finds_its_own_match(database):
    home, away = TEAMS
    with session_scope(database) as session:
        teams = [
            Team(name=name, aliases=[RENAMED_NATIONAL_PREFIX + key, f"apif:{PLAYED}:team:{key}"])
            for name, key in TEAMS.items()
        ]
        session.add_all(teams)
        session.flush()
        ids = dict(home_team_id=teams[0].id, away_team_id=teams[1].id)
        game = dict(source="apif", league=PLAYED, kickoff_utc=KICKOFF, status="scheduled")
        session.add(Match(match_id="apif:237001", **ids, **game))
    other = schedule(home="阿尔巴尼亚", match_id="jc:2042693")
    sold = replace(schedule(home=home, league="世预赛"), away=away)
    with session_scope(database) as session:
        assert save_schedule(session, [other, sold], CAPTURED) == (2, 0)
        target = national_jc_candidate(session, session.get(Match, "apif:237001"))
        assert target.match_id == sold.match_id
        target.counterpart_id = "apif:237001"
        session.flush()
        fields = ("match_id", "source", "league", "kickoff_utc", "status", "counterpart_id")
        fixtures = {
            row.match_id: {key: getattr(row, key) for key in fields}
            | dict(home_id=row.home_team_id, away_id=row.away_team_id)
            for row in session.scalars(select(Match))
        }
    # The model knows the competition by the name the interface match carries.
    forecast, route = route_national_target(fixtures[sold.match_id], fixtures)
    assert forecast["league"] == route["model_league"] == PLAYED
    assert valid_national_route(sold.match_id, "世预赛", route)


@pytest.mark.parametrize(
    ("sold", "played", "same"),
    [
        ("世预赛", "世预赛南美区", True),
        ("世预赛", "世预赛洲际附加赛", True),
        ("国际赛", "世预赛亚洲区", True),
        ("世预赛", "国际友谊赛", False),
        ("世预赛", "亚洲杯", False),
        ("欧预赛", "世预赛欧洲区", False),
    ],
)
def test_the_label_stands_for_the_qualifiers_only(sold, played, same):
    assert compatible_national_league(sold, played) is same
