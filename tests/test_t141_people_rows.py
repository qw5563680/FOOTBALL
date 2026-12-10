"""Local Release round trips isolate new tables from frozen technical model inputs."""

import sqlite3
from datetime import date

import pytest

from test_stats_rows import LocalRelease
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import CoachTenure, PlayerTransfer, TeamSquadSnapshot
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_people_rows import (
    PEOPLE_MANIFEST,
    PEOPLE_TABLES,
    publish_people_rows,
    restore_people_rows,
)
from zucai.stats_people_store import migrate_people
from zucai.stats_release import descriptor

NOW = "2026-12-05T01:00:00Z"
LATER = "2026-12-12T01:00:00Z"
DAY = date(2026, 12, 5)
TAG = "stats-raw-202612"


def seed(database):
    engine = get_engine(database)
    init_db(engine)
    migrate_people(engine)
    common = {
        "provider": "apif",
        "available_utc": NOW,
        "captured_utc": NOW,
        "raw_sha256": "f" * 64,
        "availability_basis": "captured",
    }
    with session_scope(engine) as session:
        session.add_all(
            [
                PlayerTransfer(
                    **common,
                    record_key="101:2026-08-01::47",
                    player_id=101,
                    player_name="A",
                    transfer_date="2026-08-01",
                    to_provider_team_id=47,
                    type_text="Loan",
                    api_updated="2026-12-04",
                    last_captured_utc=NOW,
                    raw_location="transfers.json",
                    suspicious_date=False,
                ),
                TeamSquadSnapshot(
                    **common,
                    record_key="101",
                    provider_team_id=47,
                    player_id=101,
                    player_name="A",
                    position="Midfielder",
                    shirt_number=16,
                    age=22,
                    row_kind="player",
                    content_sha256="a" * 64,
                    raw_location="squads.json",
                ),
                CoachTenure(
                    **common,
                    record_key="47:101:2025-09-01",
                    provider_team_id=47,
                    coach_id=101,
                    coach_name="C",
                    start_date="2025-09-01",
                    last_captured_utc=NOW,
                    raw_location="coachs.json",
                ),
            ]
        )
    engine.dispose()


def rows(database):
    with sqlite3.connect(database) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {
            table: (
                db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                if table in tables
                else []
            )
            for table in PEOPLE_TABLES
        }


def test_people_release_isolated_roundtrip_and_no_silent_loss(tmp_path):
    seed_db = tmp_path / "source/feeds.db"
    engine = get_engine(seed_db)
    init_db(engine)
    engine.dispose()
    prior = tmp_path / "pre-t141"
    before = export_feeds(seed_db, prior, DAY, "pre")
    assert PEOPLE_MANIFEST not in before["files"]
    assert restore_people_rows(seed_db, release=LocalRelease(tmp_path / "unused")) == dict.fromkeys(
        PEOPLE_TABLES, 0
    )

    seed(seed_db)
    release = LocalRelease(tmp_path / "release")
    assets = tmp_path / "assets"
    with pytest.raises(ValueError, match="尚未发布"):
        export_feeds(seed_db, tmp_path / "unpublished", DAY, "unpublished")
    evidence = tmp_path / "stats-raw-first.zip"
    evidence.write_bytes(b"source archive fixture")
    raw = release.upload(TAG, evidence)
    assert raw == descriptor(TAG, evidence)
    published = publish_people_rows(
        seed_db, assets, release=release, tag=TAG, run_id="first", raw_archives=[raw]
    )
    assert set(published["shards"]) == set(PEOPLE_TABLES)
    assert published["raw_archives"] == [raw]
    assert all(item["rows"] == 1 for item in published["shards"].values())
    archive = tmp_path / "archive"
    after = export_feeds(seed_db, archive, DAY, "after")
    assert after["technical_data"] == before["technical_data"]
    assert after["files"][ROWS_MANIFEST] == before["files"][ROWS_MANIFEST]
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]

    restored = tmp_path / "restore/feeds.db"
    restore_feeds(archive, restored)
    assert rows(restored) == {table: [] for table in PEOPLE_TABLES}
    assert release.downloads == []
    with sqlite3.connect(restored) as db:
        assert not {row[0] for row in db.execute("SELECT name FROM sqlite_master")} & set(
            PEOPLE_TABLES
        )
    copy = tmp_path / "ordinary-collection-reexport"
    reexported = export_feeds(restored, copy, DAY, "after")
    assert reexported["files"][PEOPLE_MANIFEST] == after["files"][PEOPLE_MANIFEST]

    assert restore_people_rows(restored, release=release) == dict.fromkeys(PEOPLE_TABLES, 1)
    assert rows(restored) == rows(seed_db)
    frozen_db = restored.read_bytes()
    assert restore_people_rows(restored, release=release) == dict.fromkeys(PEOPLE_TABLES, 0)
    assert restored.read_bytes() == frozen_db

    engine = get_engine(restored)
    with session_scope(engine) as session:
        session.get(PlayerTransfer, 1).last_captured_utc = LATER
    engine.dispose()
    refreshed = publish_people_rows(restored, assets, release=release, tag=TAG, run_id="after")
    assert refreshed["raw_archives"] == [raw]
    for table in PEOPLE_TABLES:
        assert (refreshed["shards"][table] == published["shards"][table]) is (
            table != "player_transfers"
        )

    with sqlite3.connect(restored) as db:
        db.execute("UPDATE player_transfers SET player_name='changed' WHERE id=1")
    with pytest.raises(ValueError, match="历史行缺失或改变"):
        publish_people_rows(restored, assets, release=release, tag=TAG, run_id="refused")
    restored_state = restored.parent / PEOPLE_MANIFEST
    assert refreshed["shards"]["player_transfers"]["sha256"] in restored_state.read_text()

    # Generic restore into a reused destination removes descriptors when the archive lacks them.
    restore_feeds(prior, restored)
    assert not restored_state.exists()


def test_people_release_corrupt_asset_does_not_change_database(tmp_path):
    database = tmp_path / "source/feeds.db"
    seed(database)
    release = LocalRelease(tmp_path / "release")
    document = publish_people_rows(
        database, tmp_path / "assets", release=release, tag=TAG, run_id="bound"
    )
    archive = tmp_path / "archive"
    export_feeds(database, archive, DAY, "archive")
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    third = document["shards"]["coach_tenures"]
    (release.root / third["tag"] / third["name"]).write_bytes(b"bad")
    before = restored.read_bytes()
    with pytest.raises(ValueError, match="SHA256"):
        restore_people_rows(restored, release=release)
    assert restored.read_bytes() == before
    assert rows(restored) == {table: [] for table in PEOPLE_TABLES}


@pytest.mark.parametrize("corrupt", [False, True])
def test_people_restore_from_separate_frozen_database_is_atomic(tmp_path, corrupt):
    from zucai.models import Team

    original = tmp_path / "people-source/feeds.db"
    seed(original)
    release = LocalRelease(tmp_path / "release")
    document = publish_people_rows(
        original, tmp_path / "assets", release=release, tag=TAG, run_id="staged"
    )
    archive = tmp_path / "archive"
    export_feeds(original, archive, DAY, "archive")
    frozen = tmp_path / "frozen/feeds.db"
    restore_feeds(archive, frozen)
    engine = get_engine(frozen)
    with session_scope(engine) as session:
        session.add(Team(name="Frozen technical input"))
    engine.dispose()
    before = frozen.read_bytes()

    database = tmp_path / "working/feeds.db"
    manifest = database.parent / PEOPLE_MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes((archive / PEOPLE_MANIFEST).read_bytes())
    assert not database.exists()

    if corrupt:
        shard = document["shards"]["team_squad_snapshots"]
        (release.root / shard["tag"] / shard["name"]).write_bytes(b"bad shard")
        with pytest.raises(ValueError, match="SHA256"):
            restore_people_rows(database, archive, release=release, source_database=frozen)
        assert not database.exists()
    else:
        assert restore_people_rows(
            database, archive, release=release, source_database=frozen
        ) == dict.fromkeys(PEOPLE_TABLES, 1)
        assert rows(database) == rows(original)
        with sqlite3.connect(database) as db:
            assert db.execute("SELECT name FROM teams").fetchall() == [("Frozen technical input",)]
        after = database.read_bytes()
        with pytest.raises(ValueError, match="新路径"):
            restore_people_rows(database, archive, release=release, source_database=frozen)
        assert database.read_bytes() == after
    assert frozen.read_bytes() == before
    assert list(database.parent.glob("stats-people-restore-*")) == []


def test_people_release_can_hold_an_empty_observation_raw_archive(tmp_path):
    database = tmp_path / "source/feeds.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    release = LocalRelease(tmp_path / "release")
    evidence = tmp_path / "stats-raw-empty.zip"
    evidence.write_bytes(b"empty transfer result archived")
    raw = release.upload(TAG, evidence)
    block = publish_people_rows(
        database, tmp_path / "assets", release=release, tag=TAG, run_id="empty", raw_archives=[raw]
    )
    assert block == {"version": 1, "shards": {}, "raw_archives": [raw]}
    archive = tmp_path / "archive"
    export_feeds(database, archive, DAY, "archive")
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    assert restore_people_rows(restored, release=release) == dict.fromkeys(PEOPLE_TABLES, 0)
    assert release.downloads == []


def test_restore_people_cli_uses_local_release_hashes_without_network(tmp_path, monkeypatch):
    from zucai.cli import main
    from zucai.stats_release import ReleaseStore

    database = tmp_path / "source/feeds.db"
    seed(database)
    release = LocalRelease(tmp_path / "release")
    assets = tmp_path / "assets"
    publish_people_rows(database, assets, release=release, tag=TAG, run_id="cli")
    archive = tmp_path / "archive"
    export_feeds(database, archive, DAY, "archive")
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)

    def denied(*args, **kwargs):
        pytest.fail("offline restore initialized GitHub access")

    monkeypatch.setattr(ReleaseStore, "__init__", denied)
    args = [
        "stats",
        "restore-people",
        "--db",
        str(restored),
        "--archive",
        str(archive),
        "--shard-cache",
        str(assets),
    ]
    assert main(args) == 0
    assert rows(restored) == rows(database)
    next(assets.glob("stats-people-*.jsonl.zst")).unlink()
    before = restored.read_bytes()
    assert main(args) == 2
    assert restored.read_bytes() == before
