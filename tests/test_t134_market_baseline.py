import hashlib
import json
import socket
import sqlite3
from contextlib import closing

import pytest

from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db
from zucai.scoreboard.command import run
from zucai.scoreboard.markets import BlindMarketBaseline


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "baseline.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO teams (id, name, aliases) VALUES (1, 'A', '[]'), (2, 'B', '[]')"
        )
    return path


def _game(
    connection,
    name,
    kickoff,
    available,
    *,
    full=(2, 1),
    half=(1, 0),
    source="fd",
    code="E0",
    league="英超",
    status="finished",
    basis="assumed",
    provider="fd",
):
    key = f"{source}:{code}:{name}"
    connection.execute(
        "INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,kickoff_utc,"
        "status,result_provider) VALUES (?,?,?,1,2,?,?,?)",
        (key, source, league, kickoff, status, provider),
    )
    connection.execute(
        "INSERT INTO results (match_id,home_goals,away_goals,ht_home_goals,ht_away_goals,"
        "available_utc,available_source) VALUES (?,?,?,?,?,?,?)",
        (key, *full, *half, available, basis),
    )
    return key


def test_market_baseline_uses_calendar_window_and_recorded_result_availability(database):
    cutoff = "2026-11-24T12:00:00Z"
    with closing(sqlite3.connect(database)) as connection, connection:
        _game(connection, "lower-bound", "2023-11-24T12:00:00Z", "2023-11-24T15:00:00Z")
        _game(
            connection,
            "too-old",
            "2023-11-24T11:59:59.999999Z",
            "2023-11-24T15:00:00Z",
        )
        _game(
            connection,
            "available-at-cutoff",
            "2026-11-24T09:00:00Z",
            cutoff,
            full=(0, 0),
            half=(None, None),
            basis="published",
        )
        _game(
            connection,
            "partial-half",
            "2026-11-23T15:00:00Z",
            "2026-11-23T18:00:00Z",
            full=(5, 3),
            half=(0, None),
            code="SP1",
            league="西甲",
            basis="captured",
        )
        _game(
            connection,
            "available-after-cutoff",
            "2026-11-24T09:00:00Z",
            "2026-11-24T12:00:00.000001Z",
        )
        _game(connection, "kickoff-at-cutoff", cutoff, cutoff)
    baseline = BlindMarketBaseline(database)
    markets = baseline(cutoff)
    assert markets == baseline("2026-11-24T20:00:00+08:00")
    scores, score_n = markets["score"]
    totals, total_n = markets["total_goals"]
    halves, half_n = markets["half_full_time"]
    assert (score_n, total_n, half_n) == (3, 3, 1)
    assert (len(scores), len(totals), len(halves)) == (31, 8, 9)
    assert scores["2:1"] == scores["0:0"] == scores["胜其他"] == 2 / 34
    assert scores["平其他"] == scores["负其他"] == 1 / 34
    assert totals["0"] == totals["3"] == totals["7+"] == 2 / 11
    assert totals["2"] == 1 / 11
    assert halves["hh"] == 2 / 10
    assert halves["dd"] == 1 / 10
    for probabilities, _ in markets.values():
        assert sum(probabilities.values()) == pytest.approx(1)
        assert min(probabilities.values()) > 0


def test_market_baseline_leap_day_clamps_to_february_28_at_the_same_utc_time(database):
    with closing(sqlite3.connect(database)) as connection, connection:
        _game(
            connection,
            "on-boundary",
            "2021-02-28T15:00:00Z",
            "2021-02-28T18:00:00Z",
            full=(0, 2),
            half=(0, 0),
        )
        _game(connection, "before-boundary", "2021-02-28T14:59:59Z", "2021-02-28T18:00:00Z")
    markets = BlindMarketBaseline(database)("2024-02-29T15:00:00Z")
    assert {count for _, count in markets.values()} == {1}
    assert markets["score"][0]["0:2"] == 2 / 32
    assert markets["half_full_time"][0]["da"] == 2 / 10


def test_market_baseline_reads_only_approved_fd_league_results_and_no_odds(database, monkeypatch):
    kickoff, available = "2025-07-18T18:00:00Z", "2025-07-18T21:00:00Z"
    with closing(sqlite3.connect(database)) as connection, connection:
        _game(connection, "valid", kickoff, available)
        _game(connection, "other-source", kickoff, available, source="fdorg", provider="fdorg")
        _game(connection, "cup", kickoff, available, league="足总杯")
        _game(connection, "candidate", kickoff, available, code="D2", league="德乙")
        _game(connection, "wrong-division", kickoff, available, code="E1")
        _game(connection, "unsettled", kickoff, available, status="scheduled")
        _game(connection, "cancelled", kickoff, available, status="cancelled")
        _game(connection, "unknown-time", kickoff, None)
        _game(connection, "unknown-basis", kickoff, available, basis=None)
        _game(connection, "wrong-provider", kickoff, available, provider="jc")
        connection.execute("DROP TABLE odds")
        connection.execute("DROP TABLE closing_odds")

    def no_network(*_args, **_kwargs):
        raise AssertionError("盲基线不得联网")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    original = hashlib.sha256(database.read_bytes()).hexdigest()
    baseline = BlindMarketBaseline(database)
    assert {count for _, count in baseline("2026-11-24T12:00:00Z").values()} == {1}
    assert hashlib.sha256(database.read_bytes()).hexdigest() == original


def test_market_baseline_reload_does_not_treat_a_later_correction_as_early_evidence(database):
    cutoff = "2024-12-02T12:00:00Z"
    with closing(sqlite3.connect(database)) as connection, connection:
        key = _game(connection, "correction", "2024-12-01T15:00:00Z", "2024-12-01T18:00:00Z")
    old = BlindMarketBaseline(database)(cutoff)
    assert old["score"][0]["2:1"] == 2 / 32
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "UPDATE results SET home_goals=3,available_utc=?,available_source='captured' "
            "WHERE match_id=?",
            ("2024-12-02T12:01:00Z", key),
        )
        _game(
            connection,
            "future-game",
            "2024-12-02T13:00:00Z",
            "2024-12-02T16:00:00Z",
        )
    baseline = BlindMarketBaseline(database)
    for probabilities, count in baseline(cutoff).values():
        assert count == 0
        assert set(probabilities.values()) == {1 / len(probabilities)}
    later = baseline("2024-12-02T12:01:00Z")
    assert later["score"][0]["3:1"] == 2 / 32
    assert later["score"][1] == 1


def test_scoreboard_keeps_frozen_baseline_bytes_after_fd_result_updates(scoreboard_archive):
    archive = scoreboard_archive
    database = archive.parent / "seed.db"
    with closing(sqlite3.connect(database)) as connection, connection:
        key = _game(connection, "before-cutoff", "2026-10-31T10:00:00Z", "2026-10-31T13:00:00Z")
    export_feeds(database, archive, NOW.date(), "fd-before-cutoff")
    run(archive, as_of=NOW)
    board = archive / "scoreboard"
    paths = [board / name for name in ("markets.jsonl", "scored.jsonl", "ledger.jsonl")]
    frozen = [path.read_bytes() for path in paths]
    markets = [json.loads(line) for line in frozen[0].splitlines()]
    assert len(markets) == 4
    assert {row["score"]["baseline_n"] for row in markets} == {1}

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "UPDATE results SET home_goals=3,available_utc=?,available_source='captured' "
            "WHERE match_id=?",
            ("2026-11-02T00:01:00Z", key),
        )
        _game(
            connection,
            "after-cutoff",
            "2026-11-02T00:30:00Z",
            "2026-11-02T03:30:00Z",
        )
    export_feeds(database, archive, NOW.date(), "fd-after-cutoff")
    run(archive, as_of=NOW)
    assert [path.read_bytes() for path in paths] == frozen
