"""Synthetic, offline: a page that the provider corrected, or broke, after it was first stored."""

from collections import defaultdict

import pytest

from test_injuries_storage import injury_database as injury_database
from test_t164_players import _HOME, _lineup, _player, _store
from test_t261_swapped_pages import FIXTURE, GUESTS, KICKOFF, MATCH, SIDES, event, events, read
from test_t261_swapped_pages import archive as archive
from zucai.predict.base import utc
from zucai.predict.goal_pricing.health_inputs import Audit, Values, _dates_and_features
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_storage import ingest_apif

# Kick-off is Tuesday 2024-08-20 12:00Z, so the assumed clock is Monday 2024-08-26 12:00Z.
DAY, NEXT = "2024-08-21T09:00:00Z", "2024-08-22T09:00:00Z"
NIGHT, MONTH, LAST = "2024-08-26T22:04:00Z", "2024-09-25T10:00:00Z", "2024-10-25T10:00:00Z"
GOAL = "2024-08-26T22:03:00Z"
RIGHT, WRONG = (tuple(_HOME), tuple(GUESTS)), (tuple(GUESTS), tuple(_HOME))
FAR = utc("2025-01-01T00:00:00Z")


def page(database, role, sides, captured, *, rating="7.0"):
    if role == "start":
        return _lineup(
            database, captured, fixture=FIXTURE, home=sides[0], away=sides[1], away_team=3
        )
    blocks = []
    for team, ids in zip((1, 3), sides, strict=True):
        men = [_player(i, 1, minutes=90) for i in ids]
        for man in men:
            man["statistics"][0]["games"]["rating"] = rating
        blocks.append(dict(team=dict(id=team), players=men))
    return _store(database, "players", FIXTURE, blocks, captured)


def seen(past, role, cutoff):
    at = utc(cutoff) if isinstance(cutoff, str) else cutoff
    if role == "start":
        found = [past._lineup((MATCH,), side, at) for side in SIDES]
        return tuple(tuple(sorted(x.players)) if x else None for x in found)
    found = [past._appearances((MATCH,), side, KICKOFF, at) for side in SIDES]
    return tuple(tuple(sorted(x.player for x in side)) or None for side in found)


ROLES = pytest.mark.parametrize("role", ["start", "player_stats"])


@ROLES
@pytest.mark.parametrize(
    ("first", "second", "goal"),
    [(DAY, NEXT, DAY), (MONTH, LAST, MONTH), (NIGHT, MONTH, GOAL)],
    ids=["same week", "same known time", "known times the other way round"],
)
@pytest.mark.parametrize("order", [(WRONG, RIGHT), (RIGHT, WRONG)], ids=["mended", "broken"])
def test_only_the_wrong_edition_is_turned(archive, role, first, second, goal, order):
    events(archive, event(1, _HOME[0]), captured=goal)
    first_sha = page(archive, role, order[0], first)
    single = read(archive)
    assert seen(single, role, FAR) == RIGHT
    second_sha = page(archive, role, order[1], second)
    past = read(archive)
    assert seen(past, role, FAR) == RIGHT
    assert past.swapped_pages == ((MATCH, role),)
    if role == "start":
        for side in SIDES:
            assert single._lineup((MATCH,), side, FAR).evidence["raw_sha256"] == first_sha
            assert past._lineup((MATCH,), side, FAR).evidence["raw_sha256"] == second_sha
    if first == DAY:
        for history in (past, past.truncated(NEXT)):
            assert seen(history, role, NEXT) == RIGHT
            if role == "start":
                for side in SIDES:
                    assert (
                        history._lineup((MATCH,), side, utc(NEXT)).evidence["raw_sha256"]
                        == first_sha
                    )
    # No fold in between reads it the wrong way round.
    for at in (
        "2024-08-21T12:00:00Z",
        "2024-08-26T13:00:00Z",
        "2024-08-26T22:03:30Z",
        "2024-09-01T00:00:00Z",
    ):
        assert seen(past, role, at) in (RIGHT, (None, None))


@ROLES
@pytest.mark.parametrize(("first", "second", "goal"), [(DAY, NEXT, DAY), (NIGHT, MONTH, GOAL)])
def test_one_changed_man_does_not_hide_the_swap(archive, role, first, second, goal):
    events(archive, event(1, _HOME[0]), captured=goal)
    page(archive, role, WRONG, first)
    changed = (WRONG[0], (*_HOME[:-1], 250))
    page(archive, role, changed, second)
    past = read(archive)
    home, away = seen(past, role, FAR)
    assert set(away) == set(GUESTS)
    assert set(home) == ({*_HOME[:-1], 250} if role == "start" else {*_HOME, 250})


def repeat(database, endpoint, day, captured):
    """Ingest the exact same bytes again, exercising the receipt-only path."""
    raw = RawStore(database.parent / "raw")
    snapshots = (raw.root / "api-football" / day[:10]).glob(f"{endpoint}_*.json")
    (original,) = (p for p in snapshots if not p.name.endswith(".meta.json"))
    fresh = raw.save(
        "api-football",
        endpoint,
        original.read_bytes(),
        "json",
        captured_at=instant(captured),
        status_code=200,
        url=raw.load_metadata(original)["url"],
    )
    result = ingest_apif(database, fresh, endpoint=endpoint, daily=True)
    assert result["inserted"] == result["rejected"] == 0


@ROLES
@pytest.mark.parametrize("back", [DAY, NEXT], ids=["back to the wrong page", "still right"])
def test_a_receipt_without_new_rows_follows_its_own_players(archive, role, back):
    events(archive, event(1, _HOME[0]), captured=DAY)
    for sides, captured in ((WRONG, DAY), (RIGHT, NEXT)):
        page(archive, role, sides, captured)
    third = "2024-08-23T09:00:00Z"
    repeat(archive, "lineups" if role == "start" else "players", back, third)
    past = read(archive)
    assert seen(past, role, FAR) == RIGHT
    if role == "start":
        for side in SIDES:
            assert utc(past._lineup((MATCH,), side, FAR).evidence["captured_utc"]) == utc(third)


@ROLES
def test_late_goals_still_do_not_turn_the_first_edition(archive, role):
    page(archive, role, WRONG, DAY)
    before = seen(read(archive), role, NEXT)
    events(archive, event(1, _HOME[0]), captured=NEXT)
    page(archive, role, (WRONG[0], (*_HOME[:-1], 250)), "2024-08-23T09:00:00Z")
    past = read(archive)
    assert seen(past, role, NEXT) == before == WRONG
    home, away = seen(past, role, FAR)
    assert home == WRONG[0] and 250 in away and not past.swapped_pages


def test_the_later_row_of_a_player_wins(archive):
    events(archive, event(1, _HOME[0]), captured=DAY)
    page(archive, "player_stats", WRONG, DAY, rating="5.0")
    page(archive, "player_stats", WRONG, NEXT, rating="6.0")
    page(archive, "player_stats", RIGHT, "2024-08-23T09:00:00Z", rating="8.0")
    past = read(archive)
    rows = [
        r for r in past._records[MATCH, "home"] if r.role == "player_stats" and r.player == _HOME[0]
    ]
    newest = max(rows, key=lambda r: r.captured)
    got = {p.player: p for p in past._appearances((MATCH,), "home", KICKOFF, FAR)}
    assert len(rows) == 3 and got[_HOME[0]] is newest.appearance
    target = past._fixtures[MATCH]
    audit = Audit(FAR)
    _dates_and_features(past, target, "home", got.values(), audit, defaultdict(Values))
    assert audit.latest["players"] == newest.effective


@ROLES
@pytest.mark.parametrize("moved", [5, 6])
def test_six_players_crossing_sides_starts_a_new_decision(archive, role, moved):
    events(archive, event(1, _HOME[0]), captured=DAY)
    page(archive, role, RIGHT, DAY)
    reported_away = (*_HOME[:moved], *range(70, 81 - moved))
    page(archive, role, (range(50, 61), reported_away), NEXT)
    past = read(archive)
    assert bool(past.swapped_pages) == (moved == 6)
    side = "home" if moved == 6 else "away"
    assert {
        row.player
        for row in past._records[MATCH, side]
        if row.role == role and row.captured == utc(NEXT)
    } == set(reported_away)


@ROLES
def test_a_reversed_backfill_waits_for_its_witness(archive, role):
    events(archive, event(1, _HOME[0]), captured=GOAL)
    page(archive, role, RIGHT, NIGHT)
    page(archive, role, WRONG, MONTH)
    past = read(archive)
    # The backfill would normally be visible at noon. Its proof arrives at 22:03.
    assert seen(past, role, GOAL) == (None, None)
    assert seen(past, role, "2024-08-26T22:03:30Z") == RIGHT
