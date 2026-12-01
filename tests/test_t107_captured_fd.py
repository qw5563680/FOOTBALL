"""A cropped #328 redirect + successful FD response reproduces the real pre-ingest failure."""

import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Team
from zucai.sources.fd_ingest import fd_match_id
from zucai.sources.football_data import FootballDataCoUk
from zucai.stats_captured_fd import ingest_captured_files
from zucai.stats_schedule import empty_cursor, plan

FIX = Path(__file__).parents[1] / "data/fixtures/t107"
NOW = datetime(2026, 11, 30, 13, tzinfo=UTC)


def test_redirect_without_successful_response_is_reported_unavailable(tmp_path):
    raw = tmp_path / "raw/football-data-co-uk/2026-11-30"
    raw.mkdir(parents=True)
    for path in FIX.glob("D1-redirect.csv*"):
        shutil.copyfile(path, raw / path.name)
    result = ingest_captured_files(
        tmp_path / "not-opened.db",
        raw.parent.parent,
        plan("D1", "2026", "fd", NOW),
        NOW,
        empty_cursor(),
        lambda path: "fixture://t107/" + path.name,
    )
    assert result == {"inserted": 0, "rejected_rows": 0, "reused_files": 0, "unavailable_files": 1}


def test_real_328_redirect_does_not_block_captured_successful_statistics(tmp_path):
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    game = FootballDataCoUk(div_code="D1", season="2627").parse_statistics(
        (FIX / "D1-response.csv").read_bytes()
    )[0]
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="拜仁"), Team(id=2, name="斯图加特")])
        session.flush()
        session.add(
            Match(
                match_id=fd_match_id(game),
                source="fd",
                league="德甲",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=game.kickoff_utc,
                status="finished",
            )
        )
    engine.dispose()
    raw = tmp_path / "raw/football-data-co-uk/2026-11-30"
    raw.mkdir(parents=True)
    for path in FIX.glob("D1-*"):
        shutil.copyfile(path, raw / path.name)
    original = {path.name: path.read_bytes() for path in raw.iterdir()}
    cursor = empty_cursor()
    result = ingest_captured_files(
        database,
        raw.parent.parent,
        plan("D1", "2026", "fd", NOW),
        NOW,
        cursor,
        lambda p: "fixture://t107/" + p.name,
    )
    assert result["inserted"] == 16 and result["reused_files"] == 1
    assert result["rejected_rows"] == 0
    assert {path.name: path.read_bytes() for path in raw.iterdir()} == original
    captured = json.loads((FIX / "D1-response.csv.meta.json").read_bytes())["fetched_at_utc"]
    with sqlite3.connect(database) as db:
        values = db.execute(
            "SELECT side,value,captured_utc,availability_basis FROM match_stats "
            "WHERE stat_key='shots_on_target' ORDER BY side"
        ).fetchall()
    assert [value[:2] for value in values] == [("away", 4.0), ("home", 9.0)]
    assert all(
        datetime.fromisoformat(row[2]) == datetime.fromisoformat(captured) and row[3] == "captured"
        for row in values
    )
    assert (
        ingest_captured_files(
            database,
            raw.parent.parent,
            plan("D1", "2026", "fd", NOW),
            NOW,
            cursor,
            lambda p: "fixture://t107/" + p.name,
        )["inserted"]
        == 0
    )
