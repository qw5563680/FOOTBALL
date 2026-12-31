"""Offline checks for the two clocks of a league draw settled on penalties."""

from bisect import bisect_left
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from test_t196_rules import BASE, read
from test_t196_standings import FIXED, GAMES, KEY, match
from test_t226_awarded_results import world as world
from zucai.models import MatchShootout
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, t157_model
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.league_standings import LeagueTables
from zucai.predict.goal_pricing.manual_lists import TableCensus
from zucai.result_source_links import record_result_link

ZONES = {KEY: replace(FIXED, shootout_points=(2, 1))}
LATE = utc("2026-09-05T15:00Z")


@pytest.mark.parametrize(
    "bad", [[3, 1], [1, 2], [2, -1], [2.0, 1], [2, True], [2], [2, 2], None, "21"]
)
def test_invalid_shootout_points(tmp_path, bad):
    with pytest.raises(ValueError, match="点球积分无效"):
        read(tmp_path, dict(BASE, shootout_points=bad))


def shootout(score=(5, 4), known=LATE):
    return dict(
        match(3, 1, 3, score=(1, 1)),
        home_penalties=score[0],
        away_penalties=score[1],
        penalties_available_utc=known,
    )


@pytest.mark.parametrize(("penalties", "points"), [((5, 4), (2, 1)), ((2, 4), (1, 2))])
def test_only_regular_draws_in_a_configured_season_use_the_shootout(tmp_path, penalties, points):
    zone = read(tmp_path, dict(BASE, shootout_points=[2, 1]))
    assert zone.shootout_points == (2, 1)
    draw = shootout(penalties)
    decider = dict(GAMES[3], home_penalties=1, away_penalties=4, penalties_available_utc=LATE)
    final = match(6, 1, 2, label="3rd place", score=(1, 1))
    for rules, (home, away) in [(zone, points), (FIXED, (1, 1))]:
        tables = LeagueTables([draw, decider, final], {KEY: rules})
        stamps, snapshots = tables._checkpoints[KEY]
        assert stamps[-1][0] == (LATE if rules == zone else utc(decider["available_utc"]))
        clubs = {club.team: club for club in snapshots[-1]}
        assert {i: c.points for i, c in clubs.items()} == {1: home, 3: away, 2: 3, 4: 0}
        assert clubs[1].scored == clubs[1].conceded == 1


def test_late_draw_rebuilds_in_kickoff_order_and_census_uses_the_same_clock():
    rows = [*GAMES[:2], shootout(), GAMES[3]]
    tables = LeagueTables(rows, ZONES)
    census = TableCensus(rows, ZONES)
    assert census._checkpoints == tables._checkpoints
    assert census.details[KEY]["timestamps"] == 4
    target = match(6, 1, 2)
    for at, points in [("2026-09-04T22:00Z", 3), (LATE, 3), ("2026-09-05T15:01Z", 5)]:
        assert tables.context(target, "home", at)["points"] == points
        assert census.context(target, "home", at) == tables.context(target, "home", at)
    missing = TableCensus([*GAMES[:2], match(3, 1, 3, score=(1, 1))], ZONES)
    assert missing.details[KEY]["stops"][0]["failure"] == ("m3", "平局没有点球胜负")
    assert missing.context(target, "home", LATE) is None


def test_motivation_cache_waits_for_penalties_and_separates_revisions():
    # GAMES is also used as JSON input by the playoff tests in the same process.
    rows = [dict(game) for game in (*GAMES[:2], shootout(), GAMES[3], match(6, 1, 2))]
    for row in rows:
        for name in ("kickoff_utc", "available_utc"):
            row[name] = utc(row[name])
    schedule = MotivationSchedule(rows, ZONES)

    def prefix(at):
        times, hashes = t157_model._timed_hashes(rows)
        return hashes[bisect_left(times, utc(at))]

    before = prefix(LATE)
    after = prefix("2026-09-05T15:01Z")
    assert before != after
    rows[2].update(home_penalties=3)
    assert prefix(LATE) == before
    assert prefix("2026-09-05T15:01Z") != after

    def run(known, cache):
        rows[2].update(home_penalties=3, away_penalties=4, penalties_available_utc=known)
        if known is None:
            rows[2].update(home_penalties=None, away_penalties=None)
        cutoff = utc("2026-09-09T12:00Z")
        fold = t157_model.CandidateFold(
            rows, SimpleNamespace(cutoff=cutoff), cutoff, schedule, ZONES, feature_cache=cache
        )
        fold.prepare_motivation(2)
        return fold._context_arrays[-2:]

    # A permanently missing shootout halts the table. A late one merely waits.
    clocks = (LATE, rows[-1]["kickoff_utc"], None)
    alone = [run(clock, None) for clock in clocks]
    assert not np.array_equal(alone[0], alone[1], equal_nan=True)
    assert not np.array_equal(alone[1], alone[2], equal_nan=True)
    for order in ((0, 1, 2), (2, 1, 0)):
        cache = {}
        for i in order:
            np.testing.assert_equal(run(clocks[i], cache), alone[i])


def stash(world, match_id, provider, captured, *, score=(4, 3), via="counterpart"):
    row = MatchShootout(
        match_id=match_id,
        provider=provider,
        provider_match_id=provider + ":42",
        via=via,
        home_penalties=score[0],
        away_penalties=score[1],
        captured_utc=utc(captured),
    )
    world.add(row)
    world.flush()
    return row


def evidence(world, key):
    frame = history.HistoryCorpus(world)._results
    row = frame[frame.match_id == key].to_dict("records")[0]
    return row["home_penalties"], row["away_penalties"], row["penalties_available_utc"]


def test_shootout_prefers_api_bounds_time_by_score_and_rejects_disagreement(world, caplog):
    stash(world, "fd:2", "fdorg", LATE)
    api = stash(world, "fd:2", "apif", "2026-09-01T14:00Z")
    assert evidence(world, "fd:2") == (4, 3, utc("2026-09-01T15:00Z"))
    api.captured_utc = LATE
    assert evidence(world, "fd:2") == (4, 3, LATE)
    api.away_penalties = 2
    assert evidence(world, "fd:2") == (None, None, None)
    assert "fd:2" in caplog.text and "点球" in caplog.text


@pytest.mark.parametrize("reverse", [False, True])
def test_only_the_dated_link_to_this_provider_releases_the_shootout(world, reverse):
    api = world.game("apif:42", 2, 1, 3, (0, 0))
    fd = world.game("fdorg:42", 2, 1, 3, (0, 0))
    target, provider = (api, fd) if reverse else (fd, api)
    stash(world, target.match_id, provider.source, "2026-09-03T12:00Z", via="result_link")
    assert evidence(world, target.match_id) == (None, None, None)
    record_result_link(world, api, fd, LATE)
    assert evidence(world, target.match_id) == (4, 3, LATE)
