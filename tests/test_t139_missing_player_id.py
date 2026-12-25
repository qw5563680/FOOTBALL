"""T139 recovers incomplete archived squads without accepting malformed structure."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from sqlalchemy import select

from test_stats_rows import LocalRelease
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, Match, MatchLineup, Result, Team
from zucai.sources.apif_stats import fixture_identity, instant, parse_endpoint
from zucai.sources.base import RawStore
from zucai.stats_audit import audit_files
from zucai.stats_direct import direct_context
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_storage import ingest_apif, read_audit, store_rows, transaction, write_audit

FIXTURES = Path(__file__).parents[1] / "data/fixtures"
ORIGINAL = FIXTURES / "t139/missing-player-id"
CAPTURE = "2026-11-10T10:52:07.064279Z"
FIXTURE_ID = "1494796"
RAW_SHA256 = "6e7ae99502d84ea7b9e61b730b3eacedfe4b09714b348607212638e199312767"


def _fixture():
    return json.loads((ORIGINAL / f"fixture-{FIXTURE_ID}.json").read_bytes())


def _lineups():
    return json.loads((ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes())


@pytest.fixture
def lineup_database(tmp_path):
    database = tmp_path / "lineups.db"
    engine = get_engine(database)
    init_db(engine)
    fixture = _fixture()
    identity = fixture_identity(fixture)
    with session_scope(engine) as session:
        for number, side in enumerate(("home", "away"), start=1):
            session.add(Team(id=number, name=fixture["teams"][side]["name"]))
        session.flush()
        match_id = f"apif:{FIXTURE_ID}"
        session.add(
            Match(
                match_id=match_id,
                source="apif",
                league="挪超",
                kickoff_utc=identity["kickoff_utc"],
                status="finished",
                home_team_id=1,
                away_team_id=2,
            )
        )
        session.flush()
        session.add(
            Result(
                match_id=match_id,
                home_goals=fixture["score"]["fulltime"]["home"],
                away_goals=fixture["score"]["fulltime"]["away"],
                available_utc=CAPTURE,
                available_source="captured",
            )
        )
        session.add(
            ApifFixtureIndex(
                **{k: v for k, v in identity.items() if k != "status"},
                match_id=match_id,
                league="挪超",
                home_team_id=1,
                away_team_id=2,
                captured_utc=CAPTURE,
                raw_sha256="3c29c8f301d3d9adea513dd8730607dd0d849691abc5dfd1c553ac7af0510dfd",
                raw_location=f"fixture-{FIXTURE_ID}.json",
                parser_version="offline-test",
                evidence={"fixture": fixture},
            )
        )
    engine.dispose()
    return database


def _archive(tmp_path, endpoint, raw, *, capture=CAPTURE):
    return RawStore(tmp_path / "raw").save(
        "api-football",
        endpoint,
        raw if isinstance(raw, bytes) else json.dumps(raw).encode(),
        "json",
        captured_at=instant(capture),
        url=f"https://v3.football.api-sports.io/fixtures/{endpoint}?fixture={FIXTURE_ID}",
        status_code=200,
    )


def _lineup_rows(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return list(session.scalars(select(MatchLineup).order_by(MatchLineup.id)))
    finally:
        engine.dispose()


def _audit(database):
    return database.parent / "state/audit/stats_ingest_audit.csv"


def test_archived_lineups_keep_37_players_and_record_missing_bench_id(lineup_database, tmp_path):
    raw = (ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == RAW_SHA256
    saved = _archive(tmp_path, "lineups", raw)
    result = ingest_apif(lineup_database, saved, endpoint="lineups")
    assert result == {"inserted": 39, "rejected": 0, "empty": False}
    rows = _lineup_rows(lineup_database)
    assert len([r for r in rows if r.player_id is not None]) == 37
    teams = {r.record_key: r for r in rows if r.role == "team"}
    assert set(teams) == {"home:team", "away:team"}
    assert teams["home:team"].value["skipped_start"] == 0
    assert teams["home:team"].value["skipped_bench"] == 1
    assert "skipped_bench" not in teams["home:team"].raw_value
    assert "skipped_bench" not in teams["away:team"].value
    skips = [row for row in read_audit(_audit(lineup_database)) if row["outcome"] == "skipped"]
    assert len(skips) == 1
    assert skips[0]["provider_fixture_id"] == FIXTURE_ID
    assert skips[0]["reason"] == "球员没有供应商编号"
    assert skips[0]["raw_sha256"] == RAW_SHA256
    assert json.loads(skips[0]["detail"]) == {
        "match_id": f"apif:{FIXTURE_ID}",
        "side": "home",
        "role": "bench",
        "name": "Chris Pondy",
        "number": 27,
    }
    (part,) = audit_files(_audit(lineup_database))
    before = part.read_bytes()
    assert ingest_apif(lineup_database, saved, endpoint="lineups")["duplicate"]
    assert part.read_bytes() == before


def test_corrected_complete_lineup_does_not_inherit_old_skip_count(lineup_database, tmp_path):
    initial = _archive(tmp_path, "lineups", (ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes())
    ingest_apif(lineup_database, initial, endpoint="lineups")
    complete = _lineups()
    for entry in complete["response"][0]["substitutes"]:
        if entry["player"]["id"] is None:
            entry["player"]["id"] = 2147483647
    later = _archive(tmp_path, "lineups", complete, capture="2026-11-10T11:30:00Z")
    assert ingest_apif(lineup_database, later, endpoint="lineups")["inserted"] == 2
    versions = [r for r in _lineup_rows(lineup_database) if r.record_key == "home:team"]
    assert [r.version for r in versions] == [1, 2]
    assert versions[0].value["skipped_bench"] == 1
    assert "skipped_bench" not in versions[1].value


def test_same_original_recovers_home_side_after_legacy_partial_receipt(lineup_database, tmp_path):
    raw = (ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes()
    saved = _archive(tmp_path, "lineups", raw)
    legacy_rows = [
        dict(row, match_id=f"apif:{FIXTURE_ID}", team_id=2)
        for row in parse_endpoint(raw, endpoint="lineups", fixture=_fixture(), captured_utc=CAPTURE)
        if row["side"] == "away"
    ]
    metadata = dict(captured_utc=CAPTURE, raw_sha256=RAW_SHA256, raw_location=str(saved))
    with transaction(lineup_database, "stats_ingest_audit.csv") as (session, audit):
        assert store_rows(session, legacy_rows, metadata) == 20
        write_audit(
            audit,
            [
                dict(
                    provider_fixture_id=FIXTURE_ID,
                    endpoint="lineups",
                    league="挪超",
                    season=2026,
                    outcome="ingested",
                    detail=dict(
                        inserted=20, rejected=1, valid_keys=[r["record_key"] for r in legacy_rows]
                    ),
                    **metadata,
                )
            ],
        )
    (part,) = audit_files(_audit(lineup_database))
    before = part.read_bytes()
    assert ingest_apif(lineup_database, saved, endpoint="lineups")["inserted"] == 19
    assert len(_lineup_rows(lineup_database)) == 39
    assert part.read_bytes().startswith(before)
    assert ingest_apif(lineup_database, saved, endpoint="lineups")["duplicate"]


def test_direct_apif_ingest_and_restore_keep_provenance_without_inventing_index(
    lineup_database, tmp_path
):
    engine = get_engine(lineup_database)
    try:
        with session_scope(engine) as session:
            session.delete(session.get(ApifFixtureIndex, FIXTURE_ID))
            for number, side in enumerate(("home", "away"), start=1):
                pid = _fixture()["teams"][side]["id"]
                session.get(Team, number).aliases = [f"apif:挪超:team:{pid}"]
            session.flush()
            context = direct_context(session, session.get(Match, f"apif:{FIXTURE_ID}"))
    finally:
        engine.dispose()
    assert context["fixture"]["status"]["short"] == "UNKNOWN"
    raw = _archive(tmp_path, "lineups", (ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes())
    forged = deepcopy(context)
    forged["teams"]["home"]["id"] = 12345678
    assert ingest_apif(lineup_database, raw, endpoint="lineups", direct_context=forged) == {
        "inserted": 0,
        "rejected": 1,
    }
    forged = deepcopy(context)
    forged["fixture"]["status"]["short"] = "FT"
    assert ingest_apif(lineup_database, raw, endpoint="lineups", direct_context=forged) == {
        "inserted": 0,
        "rejected": 1,
    }
    assert ingest_apif(lineup_database, raw, endpoint="lineups", direct_context=context) == {
        "inserted": 39,
        "rejected": 0,
        "empty": False,
    }
    release = LocalRelease(tmp_path / "release")
    publish_rows(
        lineup_database, tmp_path / "assets", release=release, tag="stats-raw-202611", run_id="t139"
    )
    archive = tmp_path / "archive"
    export_feeds(lineup_database, archive, instant(CAPTURE).date(), "t139")
    restored = tmp_path / "restored/feeds.db"
    restored.parent.mkdir()
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    engine = get_engine(restored)
    try:
        with session_scope(engine) as session:
            assert not session.get(ApifFixtureIndex, FIXTURE_ID)
    finally:
        engine.dispose()
    original_rows = _lineup_rows(lineup_database)
    restored_rows = _lineup_rows(restored)
    assert len(restored_rows) == len(original_rows) == 39
    for row, original in zip(restored_rows, original_rows, strict=True):
        assert row.record_key == original.record_key and row.value == original.value
        assert row.period_basis == "unknown" and not row.eligible_90
        assert row.parser_version.endswith("+t139-direct:2026")
        assert row.raw_sha256 == RAW_SHA256
    (source_part,) = audit_files(_audit(lineup_database))
    (restored_part,) = audit_files(_audit(restored))
    assert restored_part.read_bytes() == source_part.read_bytes()


def test_missing_starter_updates_team_count_without_inventing_identity(lineup_database, tmp_path):
    original = _lineups()
    home = original["response"][0]
    missing = next(x for x in home["substitutes"] if x["player"]["id"] is None)
    home["substitutes"].remove(missing)
    home["startXI"][0]["player"]["id"] = 0
    saved = _archive(tmp_path, "lineups", original)
    assert ingest_apif(lineup_database, saved, endpoint="lineups")["inserted"] == 38
    team = next(r for r in _lineup_rows(lineup_database) if r.record_key == "home:team")
    assert (team.value["skipped_start"], team.value["skipped_bench"]) == (1, 0)
    skip = next(row for row in read_audit(_audit(lineup_database)) if row["outcome"] == "skipped")
    assert json.loads(skip["detail"])["role"] == "start"


def _players():
    original = json.loads((FIXTURES / "t30/players.json").read_bytes())
    original["parameters"]["fixture"] = FIXTURE_ID
    row = original["response"][0]
    row["team"]["id"] = _fixture()["teams"]["home"]["id"]
    orphan = deepcopy(row["players"][0])
    orphan["player"].update(id=None, name="Missing ID Player")
    row["players"].append(orphan)
    return original


def test_players_skips_only_invalid_id_and_audits_jersey_number(lineup_database, tmp_path):
    saved = _archive(tmp_path, "players", _players())
    assert ingest_apif(lineup_database, saved, endpoint="players") == {
        "inserted": 1,
        "rejected": 0,
        "empty": False,
    }
    (player,) = _lineup_rows(lineup_database)
    assert player.player_id == 10 and player.rating == 7.2
    skip = next(row for row in read_audit(_audit(lineup_database)) if row["outcome"] == "skipped")
    detail = json.loads(skip["detail"])
    assert detail == {
        "match_id": f"apif:{FIXTURE_ID}",
        "side": "home",
        "role": "start",
        "name": "Missing ID Player",
        "number": 9,
    }


@pytest.mark.parametrize(
    "bad", ["team_id", "team_repeat", "player_repeat", "missing_roster", "stats"]
)
def test_roster_structure_failure_refuses_both_sides(lineup_database, tmp_path, bad):
    endpoint = "players" if bad == "stats" else "lineups"
    original = _players() if bad == "stats" else _lineups()
    home, *rest = original["response"]
    if bad == "team_id":
        rest[0]["team"]["id"] = 12345678
    elif bad == "team_repeat":
        rest[0]["team"]["id"] = home["team"]["id"]
    elif bad == "player_repeat":
        rest[0]["substitutes"].append(deepcopy(rest[0]["startXI"][0]))
    elif bad == "missing_roster":
        del rest[0]["startXI"]
    else:
        orphan = home["players"][-1]
        orphan["statistics"].append(deepcopy(orphan["statistics"][0]))
    saved = _archive(tmp_path, endpoint, original)
    if bad == "player_repeat":
        result = ingest_apif(lineup_database, saved, endpoint=endpoint)
        assert result == {"inserted": 38, "rejected": 0, "empty": False}
        rows = _lineup_rows(lineup_database)
        assert rest[0]["startXI"][0]["player"]["id"] not in {r.player_id for r in rows}
        team = next(r for r in rows if r.record_key == "away:team")
        assert (team.value["skipped_start"], team.value["skipped_bench"]) == (1, 1)
        return
    assert ingest_apif(lineup_database, saved, endpoint=endpoint) == {"inserted": 0, "rejected": 1}
    assert _lineup_rows(lineup_database) == []
    (receipt,) = read_audit(_audit(lineup_database))
    assert receipt["outcome"] == "rejected"


@pytest.mark.parametrize(
    "endpoint,legacy_sha",
    [
        ("lineups", "b8cd17936b0e60d78a0c3d71819fdb01e842a30ab494a917ca7cf27934dfa354"),
        ("players", "220dc2a9b97483c3486f6ba279d14fcb855f941de95a8ed8b89b0b295e93801d"),
    ],
)
def test_complete_parses_keep_every_existing_field(endpoint, legacy_sha):
    raw = (FIXTURES / "t30" / f"{endpoint}.json").read_bytes()
    fixture = json.loads((FIXTURES / "t31/fixture.json").read_bytes())
    rows = parse_endpoint(
        raw, endpoint=endpoint, fixture=fixture, captured_utc="2026-11-04T12:00:00Z"
    )
    assert hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() == legacy_sha
