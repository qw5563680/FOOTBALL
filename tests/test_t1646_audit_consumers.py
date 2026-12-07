"""Archived receipt shards reach real injury, player and background restore inputs."""

import csv
import json
from datetime import date

from test_injuries_archive import archived_injury_database as archived_injury_database  # noqa: F401
from test_injuries_storage import injury_database as injury_database  # noqa: F401
from test_injury_features import build, setup_complete
from test_stats_rows import LocalRelease
from test_t153_technical_callers import scoped_archive as scoped_archive  # noqa: F401
from test_t164_players import _HOME, _lineup, _load, _past_players
from zucai import stats_audit
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.predict.goal_pricing.t164_players import _read_lineup_captures
from zucai.predict.goal_pricing.technical import main as restore_technical_main
from zucai.predict.goal_pricing.technical import read_technical_inputs
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_audit import audit_files
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_storage import write_audit


def test_shared_reader_keeps_good_lineup_receipts_after_bad_optional_details(tmp_path):
    audit = tmp_path / "state/audit/stats_ingest_audit.csv"
    part = audit.with_suffix("") / "000001.csv"
    base = dict.fromkeys(stats_audit.AUDIT_FIELDS, "") | {
        "provider_fixture_id": "100",
        "endpoint": "lineups",
        "outcome": "ingested",
        "raw_sha256": "a" * 64,
        "raw_location": "fixture://lineups",
    }
    for path, captured, player in (
        (audit, "2024-09-10T10:00:00Z", 11),
        (part, "2024-09-10T11:00:00Z", 22),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        valid = base | {
            "captured_utc": captured,
            "detail": json.dumps({"valid_keys": ["home:team", f"home:start:{player}"]}),
        }
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=stats_audit.AUDIT_FIELDS)
            writer.writeheader()
            writer.writerow(valid | {"detail": "malformed optional JSON"})
            writer.writerow(valid | {"captured_utc": "malformed optional time"})
            writer.writerow(valid)
    captures = _read_lineup_captures(audit, {}, {})
    assert [row.starters for row in captures["100", "home"]] == [(11,), (22,)]


def test_sharded_lineup_receipts_survive_restore_and_keep_injury_intersection(
    archived_injury_database, tmp_path
):
    database = archived_injury_database
    setup_complete(database)
    before = build(database)
    audit = database.parent / "state/audit/stats_ingest_audit.csv"
    parts = audit_files(audit)
    assert parts and not audit.exists()
    release = LocalRelease(tmp_path / "release")
    publish_rows(
        database, tmp_path / "assets", release=release, tag="stats-raw-202611", run_id="parts"
    )
    archive = tmp_path / "archive"
    export_feeds(database, archive, date(2024, 9, 9), "parts")
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    after = build(restored)
    assert after == before
    assert after["home"]["missing_last_starters_n"]["value"] == 1
    assert after["away"]["missing_last_starters_n"]["value"] == 1
    assert [
        part.read_bytes()
        for part in audit_files(restored.parent / audit.relative_to(database.parent))
    ] == [part.read_bytes() for part in parts]


def test_player_model_uses_complete_revision_receipt_without_legacy_csv(
    injury_database, monkeypatch
):
    database = injury_database
    _past_players(database)
    _lineup(database, "2024-09-10T10:00:00Z", away=range(51, 62))
    audit = database.parent / "state/audit/stats_ingest_audit.csv"
    parts = audit_files(audit)
    monkeypatch.setattr(stats_audit, "AUDIT_PART_BYTES", parts[-1].stat().st_size)
    starters = (*list(_HOME)[1:], 65)
    digest = _lineup(database, "2024-09-10T11:05:00Z", home=starters, away=range(51, 62))
    assert not audit.exists() and len(audit_files(audit)) >= 2
    model, target, rows = _load(database)
    features = model.features(target, "2024-09-10T11:10:00Z", rows)
    home = features["home"]
    assert home["lineup_official"] is True
    assert home["lineup_evidence"]["player_ids"] == list(starters)
    assert home["lineup_evidence"]["raw_sha256"] == digest
    assert features["away"]["lineup_official"] is True


def test_background_restore_cli_keeps_sharded_receipts(scoped_archive, tmp_path):
    source, _, release = scoped_archive
    audit = source.parent / "state/audit/stats_ingest_audit.csv"
    write_audit(
        audit,
        [
            dict(
                provider_fixture_id="1630372",
                endpoint="statistics",
                outcome="ingested",
                detail={"valid_keys": ["home:shots"], "record_keys": ["home:shots"]},
                captured_utc="2026-12-05T08:00:00Z",
                raw_sha256="a" * 64,
                raw_location="fixture://t1646/statistics.json",
            )
        ],
    )
    output = tmp_path / "background"
    assert (
        restore_technical_main(
            [
                "--database",
                str(source),
                "--manifest",
                str(source.parent / ROWS_MANIFEST),
                "--shard-cache",
                str(release.root),
                "--out",
                str(output),
            ]
        )
        == 0
    )
    restored = output / "zucai.db"
    assert read_technical_inputs(restored).rows["match_stats"] == 1
    source_parts = audit_files(audit)
    restored_parts = audit_files(output / "state/audit/stats_ingest_audit.csv")
    assert [part.relative_to(source.parent) for part in source_parts] == [
        part.relative_to(output) for part in restored_parts
    ]
    assert [part.read_bytes() for part in restored_parts] == [
        part.read_bytes() for part in source_parts
    ]
