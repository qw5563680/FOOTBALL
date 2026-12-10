"""Verify the retained-match batch path and archive period rules with offline fixtures."""

import json
import sqlite3
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256

import pytest
import responses
import zstandard

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.t164_players import _read_records
from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import API
from zucai.sources.apif_stats import instant
from zucai.stats_batch import collect_batch
from zucai.stats_direct import direct_context
from zucai.stats_finished_fixtures import batch_fixture_context
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import plan
from zucai.stats_scope import DETAILS

EXPECTED = {
    "201": ("90", 1, 0),
    "202": ("incl_extra_time", 0, 1),
    "203": ("incl_extra_time", 0, 1),
    "204": ("unknown", 0, 0),
}
TABLES = ("match_stats", "match_events", "match_lineups")


@pytest.fixture
def direct_batch(batch):
    database, archive, _, _ = batch
    sample = json.loads((FIX / "t164-backfill/constructed-not-observed.json").read_bytes())
    member = sample["response"][0]
    kickoff = instant("2025-10-01T19:00:00Z")
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            for team_id in (1, 2):
                session.get(Team, team_id).aliases = [f"apif:欧冠:team:{team_id}"]
            members = []
            for offset, state in enumerate(("FT", "AET", "PEN", "AWD")):
                fixture_id = 201 + offset
                starts = kickoff + timedelta(days=offset)
                match_id = f"apif:{fixture_id}"
                session.add(
                    Match(
                        match_id=match_id,
                        source="apif",
                        league="欧冠",
                        home_team_id=1,
                        away_team_id=2,
                        kickoff_utc=starts,
                        status="finished",
                    )
                )
                session.flush()
                session.add(Result(match_id=match_id, home_goals=1, away_goals=0))
                case = deepcopy(member)
                case["fixture"].update(
                    id=fixture_id, date=starts.isoformat(), status={"short": state}
                )
                case["league"]["season"] = 2025
                case["lineups"][0]["coach"] = {"id": 42}
                members.append(case)
    finally:
        engine.dispose()
    export_feeds(database, archive, NOW.date(), "t180-direct-matches")
    sample.update(parameters={"ids": "204-203-202-201"}, results=len(members), response=members)
    return batch, sample


def _collect(direct_batch):
    (database, archive, release, client), sample = direct_batch
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=204-203-202-201", json=sample)
        report = collect_batch(
            database,
            archive,
            plan("2", "2025", ",".join(DETAILS), NOW),
            release=release,
            run_id="t180-direct-period",
            now=NOW,
            daily=True,
            client_factory=client,
            fixture_batch_charge=1,
        )
        assert report["requests"] == len(http.calls) == 1, report
    assert not report.get("archive_failed") and report["rejected_rows"] == 0, report


def test_batch_direct_period_reaches_archive_and_existing_model_readers(direct_batch, tmp_path):
    (database, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    assert sum(restore_rows(restored, archive, release=release).values()) > 0
    with sqlite3.connect(database) as original, sqlite3.connect(restored) as replay:
        labels = []
        for table in TABLES:
            assert (
                replay.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                == original.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            )
            labels.extend(
                replay.execute(f"""SELECT DISTINCT provider_fixture_id,endpoint,
                period_basis,eligible_90,extra_time_included,captured_utc,available_utc,
                availability_basis,parser_version FROM {table}""")
            )
        assert {(fixture, endpoint) for fixture, endpoint, *_ in labels} == {
            (fixture, endpoint) for fixture in EXPECTED for endpoint in DETAILS
        }
        for fixture, _, period, eligible, extra, capture, available, basis, parser in labels:
            assert (period, eligible, extra) == EXPECTED[fixture]
            assert instant(capture) == NOW
            assert available == capture
            assert basis == "captured"
            assert parser.endswith("+t139-direct:2025")

    engine = get_engine(restored)
    try:
        with session_scope(engine) as session:
            corpus = HistoryCorpus(session)
            for observations in (corpus._statistics, corpus._events, corpus._coaches):
                assert set(observations) == {"apif:201"}
                assert {ob.conservative for ob in observations["apif:201"]} == {
                    instant("2025-10-06T12:00:00Z")
                }
            players = [
                (match_id, row.effective)
                for (match_id, _), records in _read_records(session).items()
                for row in records
                if row.role == "player_stats"
            ]
            assert players == [("apif:201", instant("2025-10-06T12:00:00Z"))] * 2
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("fixture", "id", 9001),
        ("fixture", "date", "2025-10-01T19:01:00Z"),
        ("league", "id", 39),
        ("league", "season", 2024),
        ("teams", "home", {"id": 3}),
        ("teams", "away", {"id": 3}),
    ],
)
def test_retained_batch_period_never_bypasses_the_fixture_identity(
    direct_batch, section, field, value
):
    (database, _, _, _), sample = direct_batch
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            context = direct_context(session, session.get(Match, "apif:201"))
    finally:
        engine.dispose()
    member = sample["response"][0]
    assert batch_fixture_context(member, "201", context)["fixture"]["status"]["short"] == "FT"
    assert context["fixture"]["status"]["short"] == "UNKNOWN"
    member[section][field] = value
    with pytest.raises(LocalValidationError, match="已存记录不符"):
        batch_fixture_context(member, "201", context)


@pytest.mark.parametrize(
    ("assignment", "reason"),
    [
        ("eligible_90=0", "统计时段未核实"),
        ("period_basis='incl_extra_time',eligible_90=0,extra_time_included=1", "统计时段矛盾"),
    ],
)
def test_archive_rejects_invalid_direct_period_labels(direct_batch, assignment, reason, tmp_path):
    (database, _, release, _), _ = direct_batch
    _collect(direct_batch)
    with sqlite3.connect(database) as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(f"UPDATE match_events SET {assignment} WHERE match_id='apif:201'")
    with pytest.raises(ValueError, match=reason):
        publish_rows(
            database, tmp_path / "out", release=release, tag="stats-raw-202611", run_id="bad"
        )


def test_restore_rejects_conflicting_period_in_a_hash_valid_shard(direct_batch, tmp_path):
    (_, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    before = restored.read_bytes()
    manifest = json.loads((archive / "state/stats_rows_manifest.json").read_bytes())
    (shard,) = manifest["row_shards"]
    path = release.root / shard["tag"] / shard["name"]
    with path.open("rb") as stream:
        with zstandard.ZstdDecompressor().stream_reader(stream) as decoder:
            entries = [json.loads(line) for line in decoder.read().splitlines()]
    changed = False
    for entry in entries:
        row, columns = entry["row"], entry["columns"]
        if entry["table"] == "match_lineups" and row[columns.index("match_id")] == "apif:201":
            row[columns.index("period_basis")] = "unknown"
            row[columns.index("eligible_90")] = 0
            changed = True
    assert changed
    compressed = zstandard.ZstdCompressor().compress(
        ("\n".join(json.dumps(entry) for entry in entries) + "\n").encode()
    )
    path.write_bytes(compressed)
    shard.update(sha256=sha256(compressed).hexdigest(), size=len(compressed))
    altered = tmp_path / "altered-manifest.json"
    altered.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="统计时段矛盾"):
        restore_rows(restored, altered, release=release)
    assert restored.read_bytes() == before
