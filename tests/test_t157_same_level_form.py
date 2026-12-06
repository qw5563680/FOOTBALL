from datetime import datetime, timedelta

import pytest

from zucai.predict.goal_pricing.same_level_form import WINDOWS, FormHistory, competition_kind


def _game(match_id, league, kickoff, home, away, score=(2, 1), *, available=None):
    kickoff = (
        datetime.fromisoformat(kickoff + "T12:00+00:00") if isinstance(kickoff, str) else kickoff
    )
    return {
        "match_id": match_id,
        "league": league,
        "kickoff_utc": kickoff,
        "available_utc": available if available is not None else kickoff + timedelta(hours=2),
        "home_id": home,
        "away_id": away,
        "home_goals": score[0],
        "away_goals": score[1],
    }


def _rounds(league, campaign, count, *, prefix, team=1):
    start = datetime.fromisoformat(campaign + "T12:00+00:00")
    rows = []
    for index in range(count):
        opponent = index + 100
        sides = (team, opponent) if index % 2 == 0 else (opponent, team)
        rows.append(_game(f"{prefix}-{index}", league, start + timedelta(days=index), *sides))
    return rows


def _windows(form, target, *, side="home", **kwargs):
    return form.features(target, target["kickoff_utc"], **kwargs)[side]["windows"]


def test_windows_join_only_the_immediately_preceding_campaign_at_same_level():
    target = _game("target", "英超", "2026-11-25", 1, 2)
    rows = [
        *_rounds("英超", "2026-09-01", 8, prefix="current"),
        *_rounds("英超", "2026-05-01", 16, prefix="previous"),
        *_rounds("英超", "2025-05-01", 20, prefix="older"),
        *_rounds("欧冠", "2026-11-01", 2, prefix="europe"),
        *_rounds("英足总杯", "2026-11-05", 2, prefix="domestic-cup"),
        *_rounds("英冠", "2026-11-10", 2, prefix="lower"),
        _game(
            "became-known-at-cutoff",
            "英超",
            "2026-11-24",
            1,
            3,
            available=target["kickoff_utc"],
        ),
    ]
    windows = _windows(FormHistory(rows), target)
    recent = [f"current-{i}" for i in reversed(range(8))]
    recent += [f"previous-{i}" for i in reversed(range(4, 16))]
    assert [windows[size]["count"] for size in WINDOWS] == [6, 10, 15, 20]
    assert all(windows[size]["match_ids"] == recent[:size] for size in WINDOWS)


@pytest.mark.parametrize("current,previous", [("英超", "英冠"), ("英冠", "英超")])
def test_mover_uses_14_games_without_borrowing_from_other_level(current, previous):
    target = _game("target", current, "2026-11-25", 1, 2)
    rows = [
        *_rounds(current, "2026-09-01", 14, prefix="current"),
        *_rounds(previous, "2026-05-01", 20, prefix="previous-level"),
        *_rounds(current, "2025-05-01", 20, prefix="old-level"),
    ]
    output = FormHistory(rows).features(target, target["kickoff_utc"])
    assert output["home"]["new_level"] and output["promoted_or_relegated"]
    assert not output["away"]["new_level"] and output["away"]["reference_only"]
    windows = output["home"]["windows"]
    assert [windows[size]["count"] for size in WINDOWS] == [6, 10, 14, 14]
    assert windows[15]["match_ids"] == windows[20]["match_ids"]
    assert all(key.startswith("current-") for key in windows[20]["match_ids"])


def test_venue_means_and_opponent_adjustment_against_manual_values():
    target = _game("target", "英超", "2026-01-05", 1, 6)
    rows = [
        _game("one", "英超", "2026-01-01", 2, 3, (1, 4)),
        _game("two", "英超", "2026-01-02", 4, 5, (3, 0)),
        _game("three", "英超", "2026-01-03", 1, 2, (3, 2)),
        _game("four", "英超", "2026-01-04", 3, 1, (5, 1)),
    ]
    form = FormHistory(rows)
    natural = _windows(form, target, shrink=3)
    adjusted = _windows(form, target, shrink=3, opponent_adjusted=True)
    # Venue means are 3 home and 1.75 away goals. A played once at each venue.
    expected = 4.75
    # At Jan 3, B's attack was 7/8, defense 5/4. At Jan 4, C's attack was 5/4,
    # defense 6/7, with no opportunity to count either A result beforehand.
    adjusted_scored = 3 / (5 / 4) + 1 / (6 / 7)
    adjusted_conceded = 2 / (7 / 8) + 5 / (5 / 4)
    for size in WINDOWS:
        assert natural[size]["match_ids"] == adjusted[size]["match_ids"] == ["four", "three"]
        assert natural[size]["attack_ratio"] == pytest.approx((2 * 4 / expected + 3) / 5)
        assert natural[size]["defense_ratio"] == pytest.approx((2 * 7 / expected + 3) / 5)
        assert adjusted[size]["attack_ratio"] == pytest.approx(
            (2 * adjusted_scored / expected + 3) / 5
        )
        assert adjusted[size]["defense_ratio"] == pytest.approx(
            (2 * adjusted_conceded / expected + 3) / 5
        )


def test_nonleague_fixtures_use_each_sides_own_league_or_senior_national_history():
    rows = [
        _game("english", "英超", "2026-11-01", 1, 4),
        _game("french", "法甲", "2026-11-02", 2, 3),
        _game("finished-cup", "欧冠", "2026-11-03", 1, 2),
        _game("older-domestic", "意甲", "2024-09-01", 5, 6),
        _game("national", "国际友谊赛", "2026-11-01", 7, 8),
        _game("national-official", "亚洲杯", "2026-10-01", 7, 9),
        _game("youth", "U20亚洲杯", "2026-11-04", 7, 10),
        _game("womens", "女足亚洲杯", "2026-11-06", 7, 10),
    ]
    form = FormHistory(rows)
    europe = _game("europe", "欧冠", "2026-11-25", 1, 2)
    unsampled = _game("domestic-cup", "西国王杯", "2026-11-25", 5, 6)
    nation = _game("national-target", "国际赛", "2026-11-25", 7, 8)
    european = form.features(europe, europe["kickoff_utc"])
    assert european["kind"] == "uefa"
    assert european["home"]["league"] == "英超" and european["away"]["league"] == "法甲"
    assert european["home"]["windows"][20]["match_ids"] == ["english"]
    assert european["away"]["windows"][20]["match_ids"] == ["french"]
    assert form.domestic_league(europe, "away", europe["kickoff_utc"]) == "法甲"
    assert form.domestic_league(europe, "away", rows[1]["available_utc"]) is None
    assert form.domestic_league(nation, "home", nation["kickoff_utc"]) is None
    assert form.features(unsampled, unsampled["kickoff_utc"])["home"]["reference_only"]
    assert _windows(form, nation)[20]["match_ids"] == ["national", "national-official"]
    assert competition_kind("德甲／德乙升降级附加赛") == "other"


def test_cutoff_fingerprint_and_features_survive_deleting_unknown_results():
    target = _game("target", "西甲", "2026-11-07", 1, 2)
    cutoff = datetime.fromisoformat("2026-11-04T12:00+00:00")
    before = _game("known", "西甲", "2026-11-01", 3, 1)
    delayed = _game("delayed", "西甲", "2026-11-02", 1, 4, available=cutoff)
    in_week = _game("not-held-yet", "西甲", "2026-11-06", 4, 1)
    after = _game("post-target", "西甲", "2026-11-10", 1, 3)
    truncated = FormHistory([before])
    complete = FormHistory([before, delayed, in_week, after])
    modified = FormHistory(
        [before, delayed, dict(in_week, home_goals=9), dict(after, away_goals=9)]
    )
    revised_before = FormHistory([dict(before, home_goals=3)])
    assert (
        complete.prefix_key(cutoff) == truncated.prefix_key(cutoff) == modified.prefix_key(cutoff)
    )
    assert complete.prefix_key(cutoff) != revised_before.prefix_key(cutoff)
    original = complete.features(target, cutoff, opponent_adjusted=True)
    assert original == truncated.features(target, cutoff, opponent_adjusted=True)
    assert original == modified.features(
        dict(target, home_goals=4, away_goals=8), cutoff, opponent_adjusted=True
    )
    assert original["home"]["windows"][6]["match_ids"] == ["known"]
    compact = complete.features(target, cutoff, opponent_adjusted=True, include_match_ids=False)
    for side in ("home", "away"):
        for size in WINDOWS:
            original[side]["windows"][size].pop("match_ids")
    assert original == compact
