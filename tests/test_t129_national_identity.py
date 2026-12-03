"""T129 same-number consolidation reuses scope approval and stored identity evidence."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from zucai.db import get_engine, init_db
from zucai.league_registry import provider_config
from zucai.sources.apif_command import fetch_apif
from zucai.sources.apif_scoped_reconcile import reconcile_scoped
from zucai.sources.base import RawStore

SAMPLE = json.loads(Path("data/fixtures/t41/reconcile_jc.json").read_bytes())


@pytest.fixture
def national_db(tmp_path):
    db = tmp_path / "data/feeds.db"
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    with sqlite3.connect(db) as con:
        con.executemany(
            "INSERT INTO teams VALUES(?,?,?)",
            [
                (1, "荷兰", '["apif:欧国联:team:1118"]'),
                (2, "法国", '["apif:欧国联:team:2"]'),
                (3, "apif:team:1118", "[]"),
                (4, "apif:team:2", "[]"),
                (5, "俱乐部", "[]"),
            ],
        )
        con.executemany(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES(?,'apif',?,?,?,?,'finished')",
            [
                ("apif:12900", "欧国联", 1, 2, SAMPLE["kickoff_utc"]),
                ("apif:12901", "国际友谊赛", 3, 4, SAMPLE["kickoff_utc"]),
                ("apif:12902", "世预赛欧洲区", 3, 4, SAMPLE["kickoff_utc"]),
            ],
        )
        con.execute(
            "INSERT INTO results(match_id,home_goals,away_goals,available_utc) VALUES(?,?,?,?)",
            ("apif:12901", 2, 1, SAMPLE["available_utc"]),
        )
    aliases = tmp_path / "aliases.json"
    aliases.write_text(
        json.dumps(
            {
                "欧国联": {
                    "1118": dict(
                        canonical="荷兰",
                        status="approved",
                        approved_by="qw5563680",
                        approved_utc=SAMPLE["approved_utc"],
                        approval_pr=SAMPLE["approval_pr"],
                        evidence=[{"kind": "offline_fixture"}],
                        binding_scope=dict(
                            leagues=["欧国联", "国际友谊赛"],
                            category="national/men/senior/standard",
                        ),
                    )
                }
            }
        ),
        encoding="utf-8",
    )
    return db, aliases


def test_approved_nations_league_identity_consolidates_only_its_authorized_matches(national_db):
    db, path = national_db
    with sqlite3.connect(db) as con:
        before_nations = con.execute("SELECT * FROM matches WHERE match_id='apif:12900'").fetchone()
        before_results = con.execute("SELECT * FROM results").fetchall()
        before_aliases = path.read_bytes()

    report = reconcile_scoped(db, ["10", "32"], "t129-offline", aliases_path=path)

    assert report["rekeyed_matches"] == 1
    assert report["changed_match_ids"] == ["apif:12901"]
    assert report["status"] == "complete"
    with sqlite3.connect(db) as con:
        assert con.execute(
            "SELECT home_team_id, away_team_id FROM matches WHERE match_id='apif:12901'"
        ).fetchone() == (1, 4)
        assert con.execute(
            "SELECT home_team_id, away_team_id FROM matches WHERE match_id='apif:12902'"
        ).fetchone() == (3, 4)
        assert con.execute("SELECT * FROM matches WHERE match_id='apif:12900'").fetchone() == (
            before_nations
        )
        assert con.execute("SELECT * FROM results").fetchall() == before_results
    assert path.read_bytes() == before_aliases
    assert (
        reconcile_scoped(db, ["10", "32"], "t129-again", aliases_path=path)["rekeyed_matches"] == 0
    )


@pytest.mark.parametrize("league", ["英超", "欧锦赛21", "女亚洲杯"])
def test_approved_target_rejects_same_number_observed_in_incompatible_category(national_db, league):
    db, path = national_db
    aliases = json.loads(path.read_bytes())
    aliases["国际友谊赛"] = aliases["欧国联"].copy()
    path.write_text(json.dumps(aliases), encoding="utf-8")
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES('apif:12910','apif',?,3,5,?,'finished')",
            (league, SAMPLE["kickoff_utc"]),
        )
    before = db.read_bytes()

    report = reconcile_scoped(db, ["10"], "t129-conflict", aliases_path=path)

    assert report["rekeyed_matches"] == 0 and report["status"] == "partial"
    assert league in report["decisions"][0]["reason"]
    assert db.read_bytes() == before


def test_unverified_nations_number_does_not_authorize_a_same_named_row(national_db):
    db, path = national_db
    approvals = json.loads(path.read_bytes())
    approvals["欧国联"]["4"] = approvals["欧国联"].pop("1118")
    path.write_text(json.dumps(approvals), encoding="utf-8")
    before = db.read_bytes()

    with pytest.raises(ValueError, match="与欧国联核验表不同"):
        reconcile_scoped(db, ["10"], "t129-unverified-number", aliases_path=path)

    assert db.read_bytes() == before


@pytest.mark.parametrize("collision", [False, True])
def test_new_fixture_replay_uses_the_same_scoped_national_approval(
    national_db, tmp_path, monkeypatch, collision
):
    db, aliases = national_db
    assert reconcile_scoped(db, ["10"], "t129-seed", aliases_path=aliases)["rekeyed_matches"] == 1
    if collision:
        with sqlite3.connect(db) as con:
            con.execute(
                "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) VALUES('apif:12910','apif','欧锦赛21',3,5,?,'finished')",
                (SAMPLE["kickoff_utc"],),
            )
    payload = json.loads(Path("data/fixtures/t10/synthetic_season.json").read_bytes())
    payload.update(parameters={"league": "10", "season": "2026"}, results=1)
    fixture = payload["response"][3]
    kickoff = datetime.fromisoformat(SAMPLE["kickoff_utc"]) + timedelta(days=3)
    fixture["fixture"].update(
        id=12920, timestamp=int(kickoff.timestamp()), date=kickoff.isoformat()
    )
    fixture["league"].update(id=10, season=2026)
    fixture["teams"] = {
        "home": {"id": 1118, "name": "Netherlands"},
        "away": {"id": 2, "name": "France"},
    }
    payload["response"] = [fixture]
    raw = RawStore(tmp_path / "raw").save(
        "api-football",
        "synthetic",
        json.dumps(payload).encode(),
        "json",
        captured_at=kickoff + timedelta(hours=6),
        url="https://v3.football.api-sports.io/fixtures?league=10&season=2026",
        status_code=200,
    )
    config = tmp_path / "leagues.json"
    config.write_text(
        json.dumps({"10": {**provider_config("apif")["10"], "seasons_available": [2026]}}),
        encoding="utf-8",
    )

    def offline(*args, **kwargs):
        pytest.fail("offline fixture replay attempted a network request")

    monkeypatch.setattr("requests.sessions.Session.request", offline)
    report = fetch_apif(
        league_id=10,
        seasons=[2026],
        assume=timedelta(hours=3),
        db=db,
        raw_file=raw,
        aliases_path=aliases,
        leagues_path=config,
        audit_dir=tmp_path / "audit",
    )

    assert report["requests"] == 0
    if collision:
        assert report["rejected_rows"] == 1 and report["inserted"] == 0
        assert "欧锦赛21" in report["files"][0]["rejected"][0]["reason"]
    else:
        assert report["rejected_rows"] == 0 and report["inserted"] == 1
        with sqlite3.connect(db) as con:
            assert con.execute(
                "SELECT home_team_id, away_team_id FROM matches WHERE match_id='apif:12920'"
            ).fetchone() == (1, 4)
