"""Seven leagues finished 2019-20 after 1 July 2020; those matches belong to that season."""

import pandas as pd
import pytest

from zucai.predict.goal_pricing.history import _Schedule
from zucai.predict.seasons import next_season, season_bounds, season_for

# Last match of 2019-20 and first match of 2020-21 on the provider's own season pages.
DELAYED = {
    "俄超": ("2020-07-22T16:00Z", "2020-08-08T13:00Z"),
    "丹超": ("2020-07-29T18:00Z", "2020-09-11T17:00Z"),
    "德乙": ("2020-07-11T16:15Z", "2020-09-18T16:30Z"),
    "德丙": ("2020-07-04T12:00Z", "2020-09-18T15:45Z"),
    "英甲": ("2020-07-13T18:30Z", "2020-09-12T14:00Z"),
    "沙职": ("2020-09-09T17:35Z", "2020-10-17T15:00Z"),
    "澳超": ("2020-08-30T08:30Z", "2020-12-28T08:05Z"),
}


def utc(value):
    return pd.Timestamp(value).tz_convert("UTC")


@pytest.mark.parametrize("league", DELAYED)
def test_delayed_matches_stay_in_their_season(league):
    last, first = DELAYED[league]
    assert season_for("2019-06-30T23:59Z", league) == "1819"
    assert season_for("2019-07-01T00:00Z", league) == "1920"
    assert season_for(last, league) == "1920"
    assert season_for(first, league) == "2021"
    assert season_for("2021-07-01T00:00Z", league) == "2122"

    start, end = season_bounds("1920", league)
    assert start == utc("2019-07-01T00:00Z")
    assert utc(last) < end <= utc(first)
    assert season_bounds("1819", league) == (utc("2018-07-01T00:00Z"), start)
    assert season_bounds("2021", league) == (end, utc("2021-07-01T00:00Z"))
    assert next_season("1920", league) == "2021"


def test_other_leagues_and_the_frozen_calendar_do_not_move():
    # 法乙 stopped in March 2020 and never played on, so 1 July stays right for it.
    assert season_for("2020-07-03T12:00Z", "法乙") == "2021"
    for league in DELAYED:
        assert season_for("2020-07-03T12:00Z", league, legacy=True) == "2021"
        assert season_bounds("1920", league, legacy=True) == (
            utc("2019-07-01T00:00Z"),
            utc("2020-07-01T00:00Z"),
        )


@pytest.mark.parametrize("full_profile, expected", [(True, 0), (False, 6)])
def test_the_new_season_starts_counting_from_zero(full_profile, expected):
    delayed = pd.date_range("2020-07-02T17:00Z", periods=6, freq="3D")
    rows = [
        dict(
            league="俄超",
            home_id=1,
            away_id=2,
            kickoff_utc=kickoff,
            available_utc=kickoff + pd.Timedelta(hours=2),
        )
        for kickoff in delayed
    ]
    target = dict(league="俄超", home_id=1, away_id=2, kickoff_utc=utc("2020-08-08T13:00Z"))
    schedule = _Schedule(rows, full_profile=full_profile)
    schedule.advance(target["kickoff_utc"])
    for side in ("home", "away"):
        assert schedule.context(target, side)["season_games"] == expected
