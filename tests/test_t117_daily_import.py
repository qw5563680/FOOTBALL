"""Exercise daily cup identity decisions through the archived provider entry points."""

import csv
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import responses

from zucai.db import get_engine, init_db
from zucai.sources.api_football import API as APIF_API
from zucai.sources.apif_command import fetch_apif
from zucai.sources.base import RawStore
from zucai.sources.fdorg_command import fetch_fdorg
from zucai.sources.football_data_org import API as FDORG_API

FIXTURES = Path(__file__).resolve().parents[1] / "data/fixtures"
CONFLICT = "跨联赛的同源数字球队 ID 存在规范名冲突"


def _seed_bindings(tmp_path, monkeypatch, provider, league, team_id, *, conflict, persisted=True):
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    binding = f"{provider}:{league}:team:{team_id}"
    names = [] if conflict else ["Brighton"]
    if persisted:
        names.append(binding)
    with sqlite3.connect(database) as con:
        con.execute(
            "INSERT INTO teams(name,aliases) VALUES (?,?)",
            ("布赖顿", json.dumps(names)),
        )
        if conflict:
            con.execute("INSERT INTO teams(name,aliases) VALUES ('Brighton','[]')")
    aliases = tmp_path / f"{provider}-aliases.json"
    aliases.write_text(
        json.dumps({"英超": {str(team_id): {"status": "auto_verified", "canonical": "Brighton"}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(f"zucai.sources.{provider}_command.ALIASES", aliases)
    return database


def _matches(database):
    with sqlite3.connect(database) as con:
        return con.execute(
            "SELECT m.match_id,t.name,r.home_goals,r.away_goals FROM matches m"
            " JOIN teams t ON t.id=m.home_team_id JOIN results r USING (match_id)"
            " ORDER BY m.match_id"
        ).fetchall()


def _apif_replay(tmp_path, *, season=False):
    europa = json.loads((FIXTURES / "t20/apif_3_2024.json").read_bytes())
    conf = json.loads((FIXTURES / "t20/apif_848_2024.json").read_bytes())
    first, second = europa["response"][0], conf["response"][0]
    first["teams"]["home"].update(id=51, name="Brighton")
    second["fixture"]["timestamp"] = first["fixture"]["timestamp"] + 3600
    second["fixture"]["date"] = datetime.fromtimestamp(
        second["fixture"]["timestamp"], UTC
    ).isoformat()
    args = (
        {"league_id": 3, "seasons": [2024], "assume": timedelta(hours=3)}
        if season
        else {"date": "2024-07-18"}
    )
    url_query = "league=3&season=2024" if season else "date=2024-07-18"
    rows = [first] if season else [first, second]
    if not season:
        europa["parameters"] = args
    europa.update(results=len(rows), response=rows)
    raw_file = RawStore(tmp_path / "raw").save(
        "api-football",
        "t117",
        json.dumps(europa).encode(),
        "json",
        captured_at=datetime(2024, 7, 19, tzinfo=UTC),
        url=f"{APIF_API}/fixtures?{url_query}",
        status_code=200,
    )
    return dict(
        args, raw_file=raw_file, audit_dir=tmp_path / "audit", quota_path=tmp_path / "quota"
    )


def _assert_conflict(report, *, league, team_id, dates):
    assert report["status"] == "partial"
    assert len(report["identity_conflicts"]) == 1
    conflict = report["identity_conflicts"][0]
    assert conflict["league"] == league
    assert conflict["team_id"] == team_id
    assert set(conflict["names"]) == {"Brighton", "布赖顿"}
    assert conflict["reason"] == CONFLICT and conflict["dates"] == dates
    assert report["files"][0]["identity_conflicts"] == [conflict]


@pytest.mark.parametrize("conflict", [False, True], ids=["old-name", "different-team"])
@responses.activate
def test_apif_daily_replay_only_withholds_a_conflicting_cup(tmp_path, monkeypatch, conflict):
    database = _seed_bindings(tmp_path, monkeypatch, "apif", "欧罗巴", 51, conflict=conflict)
    run = fetch_apif(db=database, **_apif_replay(tmp_path))

    assert run["requests"] == len(responses.calls) == 0
    other_league = ("apif:1208435", "apif:team:697", 3, 1)
    if conflict:
        _assert_conflict(run, league="欧罗巴", team_id="51", dates=["2024-07-18"])
        assert run["inserted"] == 1
        assert _matches(database) == [other_league]
    else:
        assert "identity_conflicts" not in run and "identity_conflicts" not in run["files"][0]
        assert run["inserted"] == 2
        assert _matches(database) == [other_league, ("apif:1208489", "布赖顿", 1, 2)]


@responses.activate
def test_apif_season_conflict_still_aborts_before_import(tmp_path, monkeypatch):
    database = _seed_bindings(tmp_path, monkeypatch, "apif", "欧罗巴", 51, conflict=True)
    with pytest.raises(ValueError, match=CONFLICT):
        fetch_apif(db=database, **_apif_replay(tmp_path, season=True))
    assert _matches(database) == []
    assert len(responses.calls) == 0


@responses.activate
def test_successful_legacy_alias_keeps_its_existing_audit_bytes(tmp_path, monkeypatch):
    database = _seed_bindings(
        tmp_path, monkeypatch, "apif", "欧罗巴", 51, conflict=False, persisted=False
    )
    kwargs = _apif_replay(tmp_path)
    report = fetch_apif(db=database, **kwargs)

    assert report["requests"] == len(responses.calls) == 0
    assert "identity_conflicts" not in report
    assert _matches(database)[-1] == ("apif:1208489", "布赖顿", 1, 2)
    with (kwargs["audit_dir"] / "apif_cup_aliases.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        row = next(row for row in csv.DictReader(stream) if row["team_id"] == "51")
    assert row["canonical"] == "Brighton"


@responses.activate
def test_fdorg_daily_window_keeps_other_dates_and_competitions(tmp_path, monkeypatch):
    database = _seed_bindings(tmp_path, monkeypatch, "fdorg", "欧冠", 64, conflict=True)
    cup, later_cup, unaffected_cup, same_day, *_ = json.loads(
        (FIXTURES / "t20/fdorg_cl_2024.json").read_bytes()
    )["matches"]
    later_cup["homeTeam"] = cup["homeTeam"].copy()
    unaffected_cup["utcDate"] = "2025-03-13T19:00:00Z"
    same_day["utcDate"] = "2025-03-11T19:00:00Z"
    domestic = json.loads((FIXTURES / "t09/synthetic_command.json").read_bytes())["matches"][0]
    domestic["utcDate"] = "2025-03-11T12:00:00Z"
    domestic["season"]["startDate"] = "2024-08-14"
    rows = [cup, later_cup, unaffected_cup, same_day, domestic]
    doc = {"resultSet": {"count": len(rows)}, "matches": rows}
    raw_file = RawStore(tmp_path / "raw").save(
        "football-data-org",
        "t117",
        json.dumps(doc).encode(),
        "json",
        captured_at=datetime(2025, 3, 14, tzinfo=UTC),
        url=f"{FDORG_API}/matches?dateFrom=2025-03-11&dateTo=2025-03-18&competitions=CL,PL",
        status_code=200,
    )
    run = fetch_fdorg(
        db=database, competition="CL,PL", days=3, raw_file=raw_file, audit_dir=tmp_path / "audit"
    )

    _assert_conflict(run, league="欧冠", team_id="64", dates=["2025-03-11", "2025-03-12"])
    assert run["requests"] == len(responses.calls) == 0
    assert run["inserted"] == 2
    assert _matches(database) == [
        ("fdorg:524119", "fdorg:team:108", 3, 3),
        ("fdorg:990001", "fdorg:team:90001", 1, 0),
    ]
