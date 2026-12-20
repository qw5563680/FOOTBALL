"""Offline replay of geographic blocks and approved APIF fixture exclusions."""

import csv
import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from test_cup_identity import identity_inputs
from zucai.db import get_engine, init_db, session_scope
from zucai.sources.apif_command import fetch_apif
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_reconcile import reconcile
from zucai.sources.apif_scoped_reconcile import reconcile_scoped
from zucai.sources.cup_identity import resolve_cup_aliases

FIXTURE = json.loads(Path("data/fixtures/t119_guard/reconcile.json").read_bytes())


def _stock(tmp_path, monkeypatch, origin, target, *, scoped=False):
    db = tmp_path / "data" / "zucai.db"
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    entry = {"status": "auto_verified", "canonical": "合成甲"}
    aliases = {target: {}}
    if scoped:
        for key, name in (("9101", "合成甲"), ("9102", "合成乙")):
            aliases[target][key] = {
                **FIXTURE["approval"],
                "canonical": name,
                "binding_scope": {
                    "leagues": [target],
                    "category": "club/men/senior/first",
                },
            }
    else:
        aliases[origin] = {"9101": entry, "9102": {**entry, "canonical": "合成乙"}}
        # A proposed target alias cannot mask an origin-based legacy candidate.
        aliases[target]["9101"] = {"status": "proposed", "canonical": None}
    path = tmp_path / "aliases.json"
    path.write_text(json.dumps(aliases))
    monkeypatch.setattr("zucai.sources.apif_reconcile.ALIASES", path)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO teams VALUES (1,'合成甲','[]'), (2,'合成乙','[]'),"
            " (3,'apif:team:9101','[]'), (4,'apif:team:9102','[]')"
        )
        con.executemany(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES (?,'apif',?,3,4,?,'scheduled')",
            [(mid, target, FIXTURE["kickoff_utc"]) for mid in FIXTURE["match_ids"]],
        )
        con.execute(
            "UPDATE matches SET kickoff_utc='2024-08-27T20:00:00Z' WHERE match_id='apif:91002'"
        )
    return db, path


def _pairs(db):
    with sqlite3.connect(db) as con:
        return con.execute(
            "SELECT match_id, home.name, away.name FROM matches"
            " JOIN teams home ON home.id=matches.home_team_id"
            " JOIN teams away ON away.id=matches.away_team_id ORDER BY match_id"
        ).fetchall()


@pytest.mark.parametrize(
    ("origin", "target", "reason"),
    [
        ("葡超", "亚冠乙", "足联"),
        ("葡超", "葡萄牙杯", "杯赛等轮次"),
        ("荷甲", "法国杯", "国家"),
        ("荷甲", "荷兰杯", "杯赛等轮次"),
        ("葡超", "未登记", "未登记"),
        ("欧罗巴", "葡萄牙杯", "来源"),
        ("葡超", "世界杯", "国家队"),
        ("世界杯", "法国杯", "国家队"),
    ],
)
def test_ordinary_reconcile_checks_legacy_geography(tmp_path, monkeypatch, origin, target, reason):
    db, _ = _stock(tmp_path, monkeypatch, origin, target)
    report = reconcile(db, "offline-test", allow_legacy_reuse=True)
    expected = ("apif:team:9101", "apif:team:9102") if reason else ("合成甲", "合成乙")
    assert [row[1:] for row in _pairs(db)] == [expected, expected]
    if reason == "杯赛等轮次":
        assert report["skipped_identity_guard"] == 0
        with (db.parent / "state/audit/apif_identity_merges.csv").open() as stream:
            assert [r["reason"] for r in csv.DictReader(stream)] == [reason, reason]
        return
    assert report["skipped_identity_guard"] == (2 if reason else 0)
    if reason:
        with (db.parent / "state/audit/apif_identity_guard.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        assert {r["canonical"] for r in rows} == {"合成甲", "合成乙"}
        assert all(reason in r["reason"] and r["match_count"] == "2" for r in rows)


@pytest.mark.parametrize("entrypoint", ["ordinary", "scoped", "daily"])
@pytest.mark.parametrize("whole_team", [False, True])
def test_approved_exclusions_leave_entire_listed_matches_intact(
    tmp_path, monkeypatch, entrypoint, whole_team
):
    league = "欧罗巴" if entrypoint == "daily" else ("沙职" if entrypoint == "scoped" else "荷兰杯")
    excluded = {
        **FIXTURE["approval"],
        "league": league,
        "team_id": "9101",
        "reason": "合成同名球队",
        "evidence": [
            {"kind": "synthetic_fixture", "path": "data/fixtures/t119_guard/reconcile.json"}
        ],
    }
    if not whole_team:
        excluded["match_ids"] = [FIXTURE["match_ids"][0]]
    config = tmp_path / "exclusions.json"
    config.write_text(json.dumps({"version": 1, "exclusions": [excluded]}))
    monkeypatch.setattr("zucai.sources.apif_identity_guard.EXCLUSIONS_PATH", config, raising=False)
    if entrypoint == "daily":
        db, league, capture, entries = identity_inputs(tmp_path, "apif", official=False)
        aliases = {"葡超": entries["英超"]}
        original = capture["games"][0]
        capture["games"] = [
            replace(
                original,
                provider_match_id=int(mid.split(":")[1]),
                competition_code="3",
                status="FT",
                kickoff_utc=datetime.fromisoformat(stamp),
            )
            for mid, stamp in zip(
                FIXTURE["match_ids"],
                (FIXTURE["kickoff_utc"], "2024-08-27T20:00:00Z"),
                strict=True,
            )
        ]
        aliases = resolve_cup_aliases("apif", db, aliases, [capture], db.parent / "state/audit")
        engine = get_engine(db)
        try:
            with session_scope(engine) as session:
                result = import_apif_games(
                    session,
                    capture["games"],
                    seen=datetime.fromisoformat(capture["seen_utc"]),
                    assume=None,
                    aliases=aliases,
                )
            assert not result["rejected"], result["rejected"]
        finally:
            engine.dispose()
    else:
        db, aliases = _stock(tmp_path, monkeypatch, "荷甲", league, scoped=True)
        report = (
            reconcile_scoped(db, ["307"], "offline-test", aliases_path=aliases)
            if entrypoint == "scoped"
            else reconcile(db, "offline-test", allow_legacy_reuse=True)
        )
        expected_count = 1
        assert report["skipped_identity_guard"] == expected_count
    assert [row[1:] for row in _pairs(db)] == [
        ("apif:team:9101", "apif:team:9102"),
        ("apif:team:9101", "apif:team:9102") if whole_team else ("合成甲", "合成乙"),
    ]
    with (db.parent / "state/audit/apif_identity_guard.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert (rows[0]["canonical"], rows[0]["match_count"]) == ("合成甲", "2" if whole_team else "1")


@pytest.mark.parametrize("entrypoint", ["ordinary", "scoped", "daily"])
def test_incomplete_approval_aborts_before_any_db_change(tmp_path, monkeypatch, entrypoint):
    target = "沙职" if entrypoint == "scoped" else "荷兰杯"
    db, aliases = _stock(tmp_path, monkeypatch, "荷甲", target, scoped=entrypoint == "scoped")
    config = tmp_path / "exclusions.json"
    config.write_text(
        json.dumps(
            {
                "version": 1,
                "exclusions": [
                    {
                        "status": "approved",
                        "approved_by": "qw5563680",
                        "league": target,
                        "team_id": "9101",
                        "reason": "合成同名球队",
                        "evidence": [{"kind": "synthetic_fixture"}],
                    }
                ],
            }
        )
    )
    monkeypatch.setattr("zucai.sources.apif_identity_guard.EXCLUSIONS_PATH", config, raising=False)
    before = db.read_bytes()
    with pytest.raises(ValueError, match="审批"):
        if entrypoint == "scoped":
            reconcile_scoped(db, ["307"], "offline-test", aliases_path=aliases)
        elif entrypoint == "daily":
            resolve_cup_aliases("apif", db, {}, [], db.parent / "state/audit")
        else:
            reconcile(db, "offline-test", allow_legacy_reuse=True)
    assert db.read_bytes() == before


def test_old_propagated_target_alias_cannot_hide_original_country(tmp_path, monkeypatch):
    db, aliases_path = _stock(tmp_path, monkeypatch, "荷甲", "法国杯")
    aliases = json.loads(aliases_path.read_bytes())
    aliases["法国杯"]["9101"] = {
        **aliases["荷甲"]["9101"],
        "evidence": [{"kind": "same_provider_id", "source_league": "荷甲"}],
    }
    aliases_path.write_text(json.dumps(aliases))
    assert reconcile(db, "offline-test", allow_legacy_reuse=True)["skipped_identity_guard"] == 2
    assert _pairs(db)[0][1:] == ("apif:team:9101", "apif:team:9102")


def _raw_cup_replay(tmp_path, monkeypatch, origin, *, season=False):
    fixture = Path("data/fixtures/t20/apif_3_2024.json")
    data = json.loads(fixture.read_bytes())
    if season:
        scope = {"league_id": "3", "seasons": [2024], "assume": timedelta(days=1)}
        query = "league=3&season=2024"
    else:
        data["parameters"] = {"date": "2024-07-18"}
        scope = {"date": "2024-07-18"}
        query = "date=2024-07-18"
    data.update(response=data["response"][:1], results=1)
    raw = tmp_path / "raw.json"
    content = json.dumps(data).encode()
    raw.write_bytes(content)
    raw.with_suffix(".json.meta.json").write_text(
        json.dumps(
            {
                "status_code": 200,
                "sha256": hashlib.sha256(content).hexdigest(),
                "url": f"https://v3.football.api-sports.io/fixtures?{query}",
                "fetched_at_utc": "2024-07-19T00:00:00Z",
            }
        )
    )
    alias_path = tmp_path / "alias.json"
    alias_path.write_text(
        json.dumps(
            {
                origin: {
                    "648": {"status": "auto_verified", "canonical": "合成甲"},
                    "568": {"status": "auto_verified", "canonical": "合成乙"},
                }
            }
        )
    )
    monkeypatch.setattr("zucai.sources.apif_command.ALIASES", alias_path)
    db = tmp_path / "feeds.db"
    audit = tmp_path / "audit"
    return dict(scope, raw_file=raw, db=db, audit_dir=audit)


@pytest.mark.parametrize(("origin", "blocked"), [("韩职", True), ("荷甲", False)])
def test_daily_raw_replay_checks_geography_and_reports_count(
    tmp_path, monkeypatch, origin, blocked
):
    replay = _raw_cup_replay(tmp_path, monkeypatch, origin)
    report = fetch_apif(**replay)
    assert report["requests"] == 0
    assert report["inserted"] == 1
    assert report["skipped_identity_guard"] == (2 if blocked else 0)
    names = ("apif:team:648", "apif:team:568") if blocked else ("合成甲", "合成乙")
    assert _pairs(replay["db"]) == [("apif:1208489", *names)]
    path = replay["audit_dir"] / "apif_identity_guard.csv"
    if blocked:
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        assert sorted((r["canonical"], r["match_count"]) for r in rows) == [
            ("合成乙", "1"),
            ("合成甲", "1"),
        ]
    else:
        assert not path.exists()


@pytest.mark.parametrize("season", [False, True], ids=["daily", "season"])
@pytest.mark.parametrize(
    ("origin", "excluded"),
    [
        pytest.param("欧协联", False, id="same-confederation"),
        pytest.param("亚冠乙", False, id="different-confederation"),
        pytest.param("欧协联", True, id="approved-exclusion"),
    ],
)
def test_raw_replay_keeps_persisted_cup_identities_and_updates_result(
    tmp_path, monkeypatch, origin, excluded, season
):
    replay = _raw_cup_replay(tmp_path, monkeypatch, origin, season=season)
    if excluded:
        exclusions = tmp_path / "exclusions.json"
        entry = {
            **FIXTURE["approval"],
            "league": "欧罗巴",
            "team_id": "648",
            "reason": "合成排除例",
            "evidence": [{"kind": "synthetic_fixture"}],
            "match_ids": ["apif:1208489"],
        }
        exclusions.write_text(json.dumps({"version": 1, "exclusions": [entry]}))
        monkeypatch.setattr("zucai.sources.apif_identity_guard.EXCLUSIONS_PATH", exclusions)
    db = replay["db"]
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    with sqlite3.connect(db) as con:
        con.executemany(
            "INSERT INTO teams VALUES (?,?,?)",
            [
                (1, "合成甲", json.dumps(["apif:欧罗巴:team:648"])),
                (2, "合成乙", json.dumps(["apif:欧罗巴:team:568"])),
            ],
        )
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES ('apif:1208489','apif','欧罗巴',1,2,"
            "'2024-07-18T16:00:00+00:00','scheduled')"
        )

    report = fetch_apif(**replay)

    assert report["requests"] == 0
    assert not report["files"][0]["rejected"], report["files"][0]["rejected"]
    assert report["skipped_identity_guard"] == int(excluded)
    assert report["updated"] == int(not excluded)
    assert _pairs(db) == [("apif:1208489", "合成甲", "合成乙")]
    with sqlite3.connect(db) as con:
        fixture = con.execute(
            "SELECT m.home_team_id,m.away_team_id,m.status,r.home_goals,r.away_goals"
            " FROM matches m LEFT JOIN results r USING (match_id)"
        ).fetchone()
    assert fixture == ((1, 2, "scheduled", None, None) if excluded else (1, 2, "finished", 1, 2))
