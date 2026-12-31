"""Keep the last written side per player, even through a one-player correction."""

from test_injuries_storage import injury_database as injury_database
from test_t164_players import _HOME, _player, _store
from test_t261_swapped_pages import (
    FIXTURE,
    GUESTS,
    KICKOFF,
    MATCH,
    PAGE,
    SIDES,
    event,
    events,
    read,
)
from test_t261_swapped_pages import archive as archive
from zucai.predict.base import utc


def test_partial_change_between_swapped_and_corrected_player_pages(archive):
    def page(team, squad, minutes):
        return dict(
            team=dict(id=team),
            players=[_player(i, 1, minutes=minutes if i == _HOME[0] else 90) for i in squad],
        )

    events(archive, event(1, _HOME[0]))
    edited, fixed = "2024-08-22T15:00:00Z", "2024-08-24T15:00:00Z"
    for stamp, home, away, minutes in (
        (PAGE, GUESTS, _HOME, 90),
        (edited, GUESTS, _HOME, 85),
        (fixed, _HOME, GUESTS, 80),
    ):
        _store(archive, "players", FIXTURE, [page(1, home, minutes), page(3, away, minutes)], stamp)

    past = read(archive)
    changed = [
        row.player
        for side in SIDES
        for row in past._records[MATCH, side]
        if row.captured == utc(edited)
    ]
    assert changed == [_HOME[0]]
    for cutoff, minutes in ((edited, 90), (fixed, 85), ("2024-08-25T15:00:00Z", 80)):
        home, away = [
            {p.player: p.minutes for p in past._appearances((MATCH,), side, KICKOFF, utc(cutoff))}
            for side in SIDES
        ]
        assert home == {i: minutes if i == _HOME[0] else 90 for i in _HOME}
        assert away == dict.fromkeys(GUESTS, 90)
