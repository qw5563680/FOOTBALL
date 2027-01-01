"""开球那一刻采的、赛前那份首发、当周补采的，各按自己的规矩算「什么时候知道」。"""

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _coach, _fixture, _stat
from test_t142_history import db_session as db_session
from zucai.predict.goal_pricing import history


@pytest.mark.parametrize("hours,kept", [(0, False), (1, True)])
def test_statistics_taken_at_kickoff_are_not_a_result(db_session, hours, kept):
    game = _fixture(db_session, "apif:1", kickoff=KICKOFF)
    _stat(db_session, game, "shots", "home", hours, 9)
    db_session.flush()
    assert bool(history.HistoryCorpus(db_session)._statistics.get("apif:1")) is kept


def test_a_lineup_taken_on_the_day_before_kickoff_is_read(db_session):
    # 23:30 UTC the previous day is still inside the three-hour lineup window.
    game = _fixture(db_session, "apif:1", kickoff=pd.Timestamp("2026-08-04T00:30Z"))
    _coach(db_session, game, "home", -1, 77)
    db_session.flush()
    assert [row.value for row in history.HistoryCorpus(db_session)._coaches["apif:1"]] == [77]


def test_one_clock_two_origins(db_session):
    game = _fixture(db_session, "apif:1", kickoff=KICKOFF)
    _stat(db_session, game, "shots", "home", 30, 9)
    _stat(db_session, game, "corners", "home", 30, 4, basis="backfilled")
    db_session.flush()
    rows = {row.key: row for row in history.HistoryCorpus(db_session)._statistics["apif:1"]}
    seen, monday = (rows[f"home:{key}"].conservative for key in ("shots", "corners"))
    assert seen == KICKOFF + pd.Timedelta(hours=30)
    assert monday == history.effective_technical_time(KICKOFF, seen, seen, "backfilled") > seen
    assert monday == pd.Timestamp("2026-08-10T12:00Z")
