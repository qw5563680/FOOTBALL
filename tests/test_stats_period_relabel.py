"""Replay T180 against saved ZIPs and real archive and model reader entry points."""

import copy
import hashlib
import json
import sqlite3
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from test_stats_rows import LocalRelease
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.fixture_batch import split_block
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.t164_players import _read_records
from zucai.result_source_identity import record_result_identity
from zucai.sources.apif_stats import instant
from zucai.stats_archive import LEGACY_ROW_TABLES
from zucai.stats_direct import direct_context
from zucai.stats_period_relabel import SavedRawArchives, relabel_periods
from zucai.stats_release import descriptor
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_scope import DETAILS
from zucai.stats_storage import ingest_apif_payload

TAG = "stats-raw-202612-3"
BASE = Path("data/fixtures/t164-1/fixture-batch.constructed.json")
PERIOD = ("period_basis", "eligible_90", "extra_time_included")


@pytest.fixture
def replay(tmp_path):
    database = tmp_path / "data/feeds.db"
    database.parent.mkdir()
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(
            [
                Team(id=team, name=f"离线球队{team}", aliases=[f"apif:英超:team:{team}"])
                for team in (1, 2)
            ]
        )
    engine.dispose()
    return database, LocalRelease(tmp_path / "release")


def _sample(fixture, status="FT", *, season=2026):
    member = json.loads(BASE.read_bytes())["response"][0]
    info = member["fixture"]
    info.update(id=fixture, status={"short": status}, date=f"{season}-11-23T18:00:00+00:00")
    member["league"]["season"] = season
    member["lineups"][0]["coach"] = {"id": 71}
    member["events"][0]["detail"] = "Penalty"
    return member


def _store(database, member, location, digest, *, endpoints=DETAILS):
    fixture = str(member["fixture"]["id"])
    match_id = f"apif:{fixture}"
    kickoff = instant(member["fixture"]["date"])
    engine = get_engine(database)
    with session_scope(engine) as session:
        match = session.get(Match, match_id)
        if match is None:
            match = Match(
                match_id=match_id,
                source="apif",
                league="英超",
                kickoff_utc=kickoff,
                home_team_id=1,
                away_team_id=2,
                status="finished",
            )
            session.add(match)
            session.flush()
            session.add(
                Result(
                    match_id=match_id,
                    home_goals=2,
                    away_goals=1,
                    ht_home_goals=1,
                    ht_away_goals=0,
                    available_utc=kickoff + timedelta(hours=3),
                    available_source="captured",
                )
            )
            session.refresh(match)
            record_result_identity(session, match, kickoff + timedelta(hours=3))
        context = direct_context(session, match)
    engine.dispose()
    for endpoint in endpoints:
        _, payload, _ = split_block(member, fixture, endpoint)
        raw_location = (
            f"{location}?fixture={fixture}/{endpoint}"
            if "stats-fixture-batch_" in location
            else location
        )
        report = ingest_apif_payload(
            database,
            json.dumps(payload).encode(),
            dict(
                captured_utc=(kickoff + timedelta(days=10)).isoformat(),
                raw_sha256=digest,
                raw_location=raw_location,
            ),
            fixture=context,
            endpoint=endpoint,
            daily=False,
        )
        assert report["inserted"] and not report["rejected"], report


def _original(release, name, members, *, include=(), requested=None):
    body = json.loads(BASE.read_bytes())
    body.update(response=members, results=len(members))
    ids = requested or [m["fixture"]["id"] for m in members]
    body["parameters"] = {"ids": "-".join(map(str, ids))}
    raw = json.dumps(body).encode()
    root = release.root / TAG
    root.mkdir(parents=True, exist_ok=True)
    archive = root / f"stats-raw-{name}.zip"
    path = f"api-football/2026-12-09/stats-fixture-batch_{name}.json"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(path, raw)
        for path_extra, content in include:
            package.writestr(path_extra, content)
    return (
        descriptor(TAG, archive),
        f"release:{TAG}/{archive.name}#{path}",
        hashlib.sha256(raw).hexdigest(),
    )


def _rows(database):
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        return {
            table: [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY id")]
            for table in LEGACY_ROW_TABLES
        }


def _flags(rows):
    result = defaultdict(set)
    for values in rows.values():
        for row in values:
            result[row["provider_fixture_id"]].add(tuple(row[field] for field in PERIOD))
    return dict(result)


def _reader_evidence(database, cutoff):
    engine = get_engine(database)
    with session_scope(engine) as session:
        corpus = HistoryCorpus(session)
        selected = {
            row["match_id"]: row
            for row in corpus.view(cutoff, with_schedule=False, extended_technical=True)
        }
        player_stats = {
            record.fixture: record.effective
            for records in _read_records(session).values()
            for record in records
            if record.role == "player_stats"
        }
    engine.dispose()
    return selected, player_stats


def test_saved_batch_updates_only_three_fields_round_trips_and_feeds_model(replay, tmp_path):
    database, release = replay
    members = [
        _sample(number, status) for number, status in enumerate(("FT", "AET", "PEN", "ABD"), 1000)
    ]
    asset, location, digest = _original(release, "legacy", members)
    for member in members:
        _store(database, member, location, digest)
    single = _sample(1004, season=2025)
    _store(
        database,
        single,
        "release:stats-raw-202612-3/stats-raw-single.zip#api-football/2026-12-05/stats-statistics_single.json",
        "d" * 64,
    )
    old_rows = _rows(database)
    out = tmp_path / "assets"
    old = publish_rows(
        database, out, release=release, tag=TAG, run_id="before", raw_archives=[asset]
    )
    cutoff = pd.Timestamp("2026-12-03T12:00Z")
    before, players_before = _reader_evidence(database, cutoff)
    assert "apif:1000" in before and before["apif:1000"]["stat_tier"] == "none"
    assert players_before == {}

    result = relabel_periods(
        database, raw_archives=old["raw_archives"], release=SavedRawArchives(release.root)
    )
    assert result.summary["updated_matches"] == 3
    assert result.summary["updated_by_status"] == {"FT": 1, "AET": 1, "PEN": 1}
    assert result.summary["unknown_by_status"] == {"ABD": 1}
    assert [(row["outcome"], row["reason"]) for row in result.audit] == [
        ("unchanged", "unrecognized_status")
    ]
    after_rows = _rows(database)
    expected = {
        "1000": {("90", 1, 0)},
        "1001": {("incl_extra_time", 0, 1)},
        "1002": {("incl_extra_time", 0, 1)},
        "1003": {("unknown", 0, 0)},
        "1004": {("unknown", 0, 0)},
    }
    assert _flags(after_rows) == expected
    assert result.summary["updated_rows"] == sum(
        row["provider_fixture_id"] in ("1000", "1001", "1002")
        for rows in old_rows.values()
        for row in rows
    )
    for table in LEGACY_ROW_TABLES:
        assert len(after_rows[table]) == len(old_rows[table])
        for before, after in zip(old_rows[table], after_rows[table], strict=True):
            assert {k: v for k, v in before.items() if k not in PERIOD} == {
                k: v for k, v in after.items() if k not in PERIOD
            }

    with pytest.raises(ValueError, match="行 ID 冲突"):
        publish_rows(database, out, release=release, tag=TAG, run_id="no-proof")
    release.uploaded_tags.clear()
    new = publish_rows(
        database, out, release=release, tag=TAG, run_id="after", period_relabel=result
    )
    assert new["counts"] == old["counts"]
    assert len(release.uploaded_tags) == 2  # changed scope and its checksum asset
    assert new["row_shards"][0] == old["row_shards"][0]  # 2025 standalone scope unchanged
    assert new["row_shards"][1] != old["row_shards"][1]
    archive = tmp_path / "feed"
    export_feeds(database, archive, date(2026, 12, 10), "after")
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    assert _rows(restored) == after_rows

    uploads = release.uploaded_tags.copy()
    again = relabel_periods(
        database, raw_archives=new["raw_archives"], release=SavedRawArchives(release.root)
    )
    assert again.summary["updated_rows"] == 0 and not again.changes
    assert release.uploaded_tags == uploads and _rows(database) == after_rows

    after, players_after = _reader_evidence(restored, cutoff)
    assert after["apif:1000"]["home_stats"]["shots"] == 9
    assert after["apif:1000"]["home_events"]["penalties"] == 1
    assert after["apif:1000"]["home_coach_id"] == 71
    monday = pd.Timestamp("2026-11-30T12:00Z")
    assert after["apif:1000"]["technical_available_utc"] == monday
    assert players_after == {"1000": monday}
    earlier, _ = _reader_evidence(restored, monday)
    assert earlier["apif:1000"]["stat_tier"] == "none"
    for key in ("apif:1001", "apif:1002", "apif:1003", "apif:1004"):
        assert after[key]["stat_tier"] == "none"
        assert after[key]["home_events"] == {} and after[key]["home_coach_id"] is None


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("package_missing", "unavailable_archive"),
        ("descriptor_missing", "unavailable_archive"),
        ("package_hash", "archive_hash_mismatch"),
        ("member_missing", "missing_raw_member"),
        ("row_hash", "raw_hash_mismatch"),
        ("fixture_missing", "missing_fixture"),
        ("kickoff", "identity_mismatch"),
        ("home_away", "identity_mismatch"),
        ("season", "identity_mismatch"),
        ("league", "identity_mismatch"),
        ("status_conflict", "conflicting_statuses"),
        ("extra_status_conflict", "conflicting_statuses"),
    ],
)
def test_bad_evidence_leaves_whole_match_unknown_and_audits_it(replay, fault, reason):
    database, release = replay
    rejected, unaffected = _sample(1000), _sample(1001)
    if fault == "extra_status_conflict":
        rejected["fixture"]["status"]["short"] = "AET"
    valid, location, digest = _original(release, "valid", [rejected, unaffected])
    _store(database, rejected, location, digest, endpoints=("statistics",))
    _store(database, unaffected, location, digest, endpoints=("statistics",))

    observation = copy.deepcopy(rejected)
    if fault == "fixture_missing":
        observation["fixture"]["id"] = 1002
    if fault == "kickoff":
        observation["fixture"]["date"] = "2026-11-23T18:05:00+00:00"
    if fault == "home_away":
        observation["teams"] = {"home": {"id": 2}, "away": {"id": 1}}
    if fault == "season":
        observation["league"]["season"] = 2025
    if fault == "league":
        observation["league"]["id"] = 2
    if fault in ("status_conflict", "extra_status_conflict"):
        observation["fixture"]["status"]["short"] = "PEN"
    invalid, invalid_location, invalid_digest = _original(
        release,
        "bad",
        [observation],
        requested=[1000, 1002] if fault == "fixture_missing" else None,
    )
    if fault == "package_missing":
        (release.root / TAG / invalid["name"]).unlink()
    if fault == "package_hash":
        invalid["sha256"] = "f" * 64
    if fault == "member_missing":
        invalid_location = invalid_location.replace("batch_bad.json", "batch_missing.json")
    if fault == "row_hash":
        invalid_digest = "f" * 64
    _store(database, rejected, invalid_location, invalid_digest, endpoints=("events",))
    assets = [valid] if fault == "descriptor_missing" else [valid, invalid]

    result = relabel_periods(database, raw_archives=assets, release=release)
    assert result.summary["updated_matches"] == 1
    assert result.summary["audited_matches"] == 1
    assert _flags(_rows(database)) == {"1000": {("unknown", 0, 0)}, "1001": {("90", 1, 0)}}
    [audit] = result.audit
    assert (audit["provider_fixture_id"], audit["reason"]) == ("1000", reason)
    assert audit["raw_location"] and audit["raw_sha256"]
    assert audit["detail"]["match_id"] == "apif:1000"


def test_relabel_proof_cannot_authorize_any_other_column_change(replay, tmp_path):
    database, release = replay
    member = _sample(1000)
    asset, location, digest = _original(release, "legacy", [member])
    _store(database, member, location, digest, endpoints=("statistics",))
    out = tmp_path / "assets"
    publish_rows(database, out, release=release, tag=TAG, run_id="before", raw_archives=[asset])
    result = relabel_periods(database, raw_archives=[asset], release=release)
    assert result.summary["updated_matches"] == 1
    with sqlite3.connect(database) as db:
        db.execute("UPDATE match_stats SET value=10 WHERE stat_key='shots' AND side='home'")
    with pytest.raises(ValueError, match="行 ID 冲突"):
        publish_rows(database, out, release=release, tag=TAG, run_id="after", period_relabel=result)
