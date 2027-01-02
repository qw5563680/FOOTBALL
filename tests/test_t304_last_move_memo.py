"""T304: a man's last move is worked out once for as long as the answer holds."""

from datetime import timedelta
from itertools import groupby
from operator import itemgetter
from random import Random

import numpy as np

from zucai.predict.base import utc
from zucai.predict.goal_pricing.t263_transfers import TransferHistory

NUMBERS = ((1, 100), (2, 200), (3, 200))
CLUBS = (100, 200, 300, 400)
DAYS = [f"2024-0{month}-{day:02d}" for month in range(1, 7) for day in (1, 9, 17, 25)]
HOUR = 3600 * 10**9


def move(player, date, origin, target, *, known=None):
    """One stored row. It is known the day after the move unless the test says otherwise."""
    known = known or (utc(f"{date}T00:00Z") + timedelta(days=1)).isoformat()
    return player, date, origin, target, known, 0


def plain(history, player, club, at):
    """The scan as it stood before T304, every time from the stored rows."""
    begin, end = np.searchsorted(history._men, (player, player + 1))
    last = None
    rows = (row for row in history._moves[begin:end].tolist() if row[4] < at)
    for day, group in groupby(rows, key=itemgetter(1)):
        origins, targets = map(set, zip(*(row[2:4] for row in group), strict=True))
        left, joined = origins - targets - {0}, targets - origins - {0}
        if club in left:
            last = day, False, None
        elif joined == {club}:
            last = day, True, min(left) if len(left) == 1 else None
    return last


def _list(seed):
    """Moves with everything that makes the order matter: late news, shared days, shared hours."""
    random = Random(seed)
    stamps = [
        f"2024-0{month}-{day:02d}T{hour:02d}:00:00Z"
        for month in (2, 4, 7)
        for day in (3, 20)
        for hour in (0, 12)
    ]
    rows = []
    for player in range(1, 9):
        for _ in range(random.randint(0, 9)):
            origin, target = random.choice((0, *CLUBS)), random.choice((0, *CLUBS))
            known = random.choice((None, None, *stamps))
            rows.append(
                move(player, random.choice(DAYS), origin or None, target or None, known=known)
            )
    random.shuffle(rows)
    return rows


def _moments(history):
    known = sorted(set(history._moves[:, 4].tolist()))
    return sorted(
        {at + step for at in known for step in (-HOUR, -1, 0, 1, HOUR)} | {0, known[-1] * 2}
    )


def test_every_answer_is_the_plain_scan_whatever_was_asked_before():
    for seed in range(20):
        history = TransferHistory(_list(seed), NUMBERS)
        questions = [
            (player, club, at)
            for player in range(0, 10)  # Two of them are not on the list at all.
            for club in (*CLUBS, 500)
            for at in _moments(history)
        ]
        for order in range(3):
            Random(seed * 10 + order).shuffle(questions)
            for player, club, at in questions:
                assert history._last_move(player, club, at) == plain(history, player, club, at), (
                    seed,
                    player,
                    club,
                    at,
                )


def test_an_answer_is_worked_out_once_until_more_is_known(monkeypatch):
    early, late = utc("2024-03-02T00:00Z").value, utc("2024-05-02T00:00Z").value
    history = TransferHistory(
        [move(7, "2024-03-01", 100, 200), move(7, "2024-05-01", 200, 300)], NUMBERS
    )
    scans = []
    scan = TransferHistory._scan
    monkeypatch.setattr(
        TransferHistory, "_scan", staticmethod(lambda *args: scans.append(args[1:]) or scan(*args))
    )
    day = utc("2024-03-01T00:00Z").value // (24 * HOUR)
    for at in (
        early + 1,
        early + HOUR,
        late - HOUR,
        late,
    ):  # A row known at ``late`` is not yet known.
        assert history._last_move(7, 200, at) == (day, True, 100)
    assert len(scans) == 1
    assert history._last_move(7, 200, late + 1)[1] is False and len(scans) == 2
    assert history._last_move(7, 100, late + 1) == (day, False, None) and len(scans) == 3
    assert history._last_move(7, 200, early) is None and len(scans) == 4
    for at in (early + 1, late, late + 1, early):
        history._last_move(7, 200, at)
    assert len(scans) == 4

    # A cut keeps the same first move. An equal answer must still be computed independently.
    cut = history.truncated("2024-04-01T00:00Z")
    assert cut._last_move(7, 200, late + HOUR) == (day, True, 100)
    assert len(scans) == 5
    assert cut._last_move(7, 100, late) == (day, False, None)
    assert history._last_move(7, 100, late) == (day, False, None)
    assert len(scans) == 7


def test_a_cut_copy_never_borrows_an_answer():
    late = utc("2024-05-02T00:00Z").value
    history = TransferHistory(
        [move(7, "2024-03-01", 100, 200), move(7, "2024-05-01", 200, 300)], NUMBERS
    )
    after = history._last_move(7, 200, late + HOUR)
    assert after[1] is False
    cut = history.truncated("2024-04-01T00:00Z")
    assert cut._last_move(7, 200, late + HOUR)[1] is True
    assert cut._last_move(7, 300, late + HOUR) is None
    assert history._last_move(7, 200, late + HOUR) == after
    assert history._last_move(7, 300, late + HOUR)[1] is True
