"""Archived rows keep their recorded season even after a directory correction."""

import copy
import json
import sqlite3

import pandas as pd
import pytest

from test_injuries_storage import KICKOFF
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t112_injury_features import change
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import observe as observe
from test_t148_injury_scope import _build, _retag, _save_page
from test_t211_pregame_routes import GAME, NOW, RAW, direct, no_index
from test_t218_season_from_page import _round
from zucai import stats_scope
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.pregame_import import import_pending
from zucai.stats_archive import check_injuries, check_stats


def _shift_and_close(monkeypatch, year):
    table = copy.deepcopy(stats_scope._catalogue(stats_scope.CATALOGUE_PATH))
    window = table["season_windows"]["40"][str(year)]
    window[0] = f"{year}-12-01"
    table["leagues"]["40"][str(year)]["injuries"] = False
    monkeypatch.setattr(stats_scope, "_catalogue", lambda path: table)


@pytest.mark.parametrize("indexed", [True, False])
@pytest.mark.parametrize("reader", ["archive", "daily", "replay"])
def test_retained_injuries(injury_database, indexed, reader, monkeypatch):
    db = injury_database
    _retag(db, 40, "英冠")
    if not indexed:
        change(db, ApifFixtureIndex, "100")
    with session_scope(get_engine(db)) as s:
        s.add(_round("fd:target", "apif:100", 2024))
    page = _save_page(db, 40)
    ingest_injuries(db, page, league_id=40, season=2024, daily=True)
    _seal(db)
    _shift_and_close(monkeypatch, 2024)
    if reader == "archive":
        with sqlite3.connect(db) as conn:
            check_injuries(conn)
    elif reader == "daily":
        assert _build(db, catalogue_scope=True)["home"]["missing_n"]["value"] == 2
    else:
        with session_scope(get_engine(db)) as s:
            hist = AbsenceHistory.read(s).full
            game = s.get(Match, "fd:target")
            at = pd.Timestamp(KICKOFF)
            target = dict(
                match_id=game.match_id,
                league=game.league,
                home_id=game.home_team_id,
                away_id=game.away_team_id,
                kickoff_utc=at,
            )
            for view in (hist, hist.truncated(at)):
                assert view.cells(target, at, mode="cutoff")["home_absence"]["missing_n"] == 2


def test_retained_pregame_lineups(lineup_database, observe, monkeypatch):
    db = lineup_database
    no_index(db, "scheduled")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET league='英冠'")
        for team, aliases in conn.execute("SELECT id, aliases FROM teams").fetchall():
            aliases = [a.replace("挪超", "英冠") for a in json.loads(aliases)]
            conn.execute("UPDATE teams SET aliases=? WHERE id=?", (json.dumps(aliases), team))
    with session_scope(get_engine(db)) as s:
        s.add(_round(GAME["match_id"], GAME["match_id"], 2026))
    game = direct()
    game.update(league="英冠", league_id=40)
    game["fixture"]["league"]["id"] = 40
    observe(45, RAW, games=[game])
    assert import_pending(db, observe.release, {}, NOW)["inserted"] == 39
    _shift_and_close(monkeypatch, 2026)
    with sqlite3.connect(db) as conn:
        check_stats(conn)
