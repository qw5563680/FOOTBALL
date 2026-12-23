"""Additional FD linkage survives real feeds and external row-shard restoration."""

import hashlib
import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from zucai import fd_stats_archive
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.fd_stats_links import _digest
from zucai.models import Match, Team
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_archive import row_snapshot
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_storage import ingest_fd

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t31"
LINK_FILE = "state/fd_stats_links.jsonl"


class LocalRelease:
    """Only the remote asset boundary is replaced with a local directory."""

    def __init__(self, root):
        self.root = root

    def upload(self, tag, path):
        target = self.root / tag / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_bytes() != path.read_bytes():
            raise ValueError("asset collision")
        shutil.copyfile(path, target)
        return dict(
            tag=tag,
            name=path.name,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            size=path.stat().st_size,
        )

    def download(self, tag, name, dest):
        shutil.copyfile(self.root / tag / name, dest)
        return dest


def seed(tmp_path, *, counterpart="fdorg:77", legacy=False, games=1):
    database = tmp_path / "source/feeds.db"
    database.parent.mkdir(parents=True)
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队", aliases=[]), Team(id=2, name="客队", aliases=[])])
        session.flush()
        session.add_all(
            Match(
                match_id=f"jc:{day}",
                source="jc",
                league="英超",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=f"2024-10-{day:02}T19:00:00Z",
                status="scheduled",
                counterpart_id=counterpart,
            )
            for day in range(1, games + 1)
        )
    engine.dispose()
    aliases = tmp_path / "aliases.json"
    aliases.write_text(
        json.dumps(
            {
                "英超": {
                    "Home": {
                        "canonical": "主队",
                        "status": "approved",
                        "approved_by": "owner",
                        "approved_utc": "2026-11-04T00:00:00Z",
                        "approval_pr": "https://example.org/approval/1",
                    },
                    "Away": {
                        "canonical": "客队",
                        "status": "approved",
                        "approved_by": "owner",
                        "approved_utc": "2026-11-04T00:00:00Z",
                        "approval_pr": "https://example.org/approval/1",
                    },
                }
            },
            ensure_ascii=False,
        )
    )
    header, row = (FIXTURE / "fd.csv").read_bytes().splitlines(keepends=True)
    raw = RawStore(tmp_path / "raw").save(
        "football-data",
        "E0",
        header
        + b"".join(
            row.replace(b"01/10/2024", f"{day:02}/10/2024".encode()) for day in range(1, games + 1)
        ),
        "csv",
        captured_at=instant("2026-11-04T12:00:00Z"),
        url="https://www.football-data.co.uk/mmz4281/2425/E0.csv",
        status_code=200,
    )
    options = {} if legacy else {"aliases_path": aliases}
    assert (
        ingest_fd(
            database,
            raw,
            div="E0",
            season="2425",
            leagues_path=FIXTURE / "fd_leagues.json",
            **options,
        )["inserted"]
        > 0
    )
    return database


def publish(tmp_path, database):
    release = LocalRelease(tmp_path / "release")
    publish_rows(
        database, tmp_path / "assets", release=release, tag="stats-raw-202611", run_id="archive"
    )
    archive = tmp_path / "archive"
    meta = export_feeds(database, archive, date(2026, 11, 4), "archive")
    return archive, meta, release


def snapshot(database):
    with sqlite3.connect(database) as db:
        return (
            db.execute("SELECT * FROM fd_stats_links ORDER BY provider_fixture_id").fetchall(),
            row_snapshot(db),
            db.execute("SELECT match_id,counterpart_id FROM matches ORDER BY match_id").fetchall(),
        )


def save_manifest(archive, meta):
    (archive / "feed_manifest.json").write_text(json.dumps(meta))


def test_additional_link_survives_feeds_then_external_rows(tmp_path):
    database = seed(tmp_path)
    before = snapshot(database)
    archive, meta, release = publish(tmp_path, database)
    assert LINK_FILE in meta["files"]
    assert "fd_stats_links" not in meta["technical_data"]["columns"]
    dest = tmp_path / "dest/feeds.db"
    restore_feeds(archive, dest)
    with sqlite3.connect(dest) as db:
        assert db.execute("SELECT count(*) FROM match_stats").fetchone() == (0,)
        assert db.execute("SELECT match_id FROM fd_stats_links").fetchone() == ("jc:1",)
    assert restore_rows(dest, archive, release=release)["match_stats"] > 0
    assert snapshot(dest) == before
    assert restore_rows(dest, archive, release=release)["match_stats"] == 0
    again = export_feeds(dest, tmp_path / "again", date(2026, 11, 4), "again")
    assert again["files"][LINK_FILE] == meta["files"][LINK_FILE]
    assert again["technical_data"] == meta["technical_data"]
    assert snapshot(dest)[2] == [("jc:1", "fdorg:77")]


def test_legacy_counterpart_archive_needs_no_additional_index(tmp_path):
    database = seed(tmp_path, counterpart="fd:E0:20241001:home:away", legacy=True)
    archive, meta, release = publish(tmp_path, database)
    assert LINK_FILE not in meta["files"] and "fd_stats_links" not in meta
    dest = tmp_path / "dest/feeds.db"
    restore_feeds(archive, dest)
    assert restore_rows(dest, archive, release=release)["match_stats"] > 0
    assert snapshot(dest) == snapshot(database)


@pytest.mark.parametrize(
    "damage", ["missing", "hash", "shape", "columns", "count", "team", "evidence"]
)
@pytest.mark.parametrize("version", [1, 2])
def test_invalid_link_archive_never_replaces_destination(tmp_path, damage, version, monkeypatch):
    monkeypatch.setattr(fd_stats_archive, "WRITE_VERSION", version)
    database = seed(tmp_path)
    archive, meta, _ = publish(tmp_path, database)
    link = archive / LINK_FILE
    if damage == "missing":
        link.unlink()
    elif damage == "hash":
        link.write_bytes(link.read_bytes() + b"\n")
    else:
        if damage == "columns":
            meta["fd_stats_links"]["columns"] = []
        elif damage == "count":
            meta["fd_stats_links"]["count"] += 1
        else:
            rows = [json.loads(line) for line in link.read_text().splitlines()]
            columns = meta["fd_stats_links"]["columns"]
            if damage == "shape":
                rows[-1].pop()
            elif damage == "team":
                rows[-1][columns.index("home_team_id")] = 2
            else:
                rows[-1][columns.index("evidence")] = "{}"
            link.write_text("".join(json.dumps(row) + "\n" for row in rows))
            meta["files"][LINK_FILE] = hashlib.sha256(link.read_bytes()).hexdigest()
        save_manifest(archive, meta)
    target = tmp_path / "keep.db"
    target.write_bytes(b"existing destination")
    with pytest.raises(ValueError):
        restore_feeds(archive, target)
    assert target.read_bytes() == b"existing destination"


def test_dropped_optional_link_is_rejected_when_dependent_rows_restore(tmp_path):
    database = seed(tmp_path)
    archive, meta, release = publish(tmp_path, database)
    del meta["files"][LINK_FILE]
    del meta["fd_stats_links"]
    save_manifest(archive, meta)
    target = tmp_path / "dest/feeds.db"
    restore_feeds(archive, target)
    before = target.read_bytes()
    with pytest.raises(ValueError, match="身份|fd|FD"):
        restore_rows(target, archive, release=release)
    assert target.read_bytes() == before


@pytest.mark.parametrize(
    "column,value",
    [
        ("raw_sha256", "b" * 64),
        ("captured_utc", "2026-11-05T12:00:00Z"),
        ("raw_location", "forged://raw.csv"),
    ],
)
def test_link_cannot_authorize_unobserved_stat_provenance(tmp_path, column, value):
    database = seed(tmp_path)
    with sqlite3.connect(database) as db:
        db.execute(f"UPDATE match_stats SET {column}=?", (value,))
    with pytest.raises(ValueError, match="身份|证据|原件|fd|FD"):
        publish(tmp_path, database)


def test_repeated_alias_table_separated_and_rollback_byte_exact(tmp_path, monkeypatch):
    database = seed(tmp_path, counterpart=None, games=4)
    # Encounter the lexicographically larger hash first. The third row has the
    # same canonical hash but a different byte order and must stay inline.
    first = json.loads((tmp_path / "aliases.json").read_text())
    second = json.loads((tmp_path / "aliases.json").read_text())
    second["英超"]["Home"]["approved_by"] = "second"
    small, large = sorted([first, second], key=_digest)
    reordered = {"英超": dict(reversed(large["英超"].items()))}
    with sqlite3.connect(database) as db:
        for day, aliases in enumerate([large, large, reordered, small], 1):
            match_id = f"jc:{day}"
            (text,) = db.execute(
                "SELECT evidence FROM fd_stats_links WHERE match_id=?", (match_id,)
            ).fetchone()
            evidence = json.loads(text)
            evidence["aliases"] = aliases
            db.execute(
                "UPDATE fd_stats_links SET evidence=?, aliases_sha256=? WHERE match_id=?",
                (json.dumps(evidence), _digest(aliases), match_id),
            )
    before = snapshot(database)[0]
    archive, meta, _ = publish(tmp_path, database)
    descriptor = meta["fd_stats_links"]
    assert descriptor["version"] == 2
    assert descriptor["count"] == 4 and descriptor["alias_tables"] == 2
    lines = [json.loads(line) for line in (archive / LINK_FILE).read_text().splitlines()]
    assert lines[:2] == [
        {"aliases_sha256": _digest(t), "aliases": json.dumps(t)} for t in (small, large)
    ]
    rows = lines[2:]
    assert [row[:-1] for row in rows] == [list(row[:-1]) for row in before]
    assert rows[2][-1] == before[2][-1]
    assert ["aliases" in json.loads(row[-1]) for row in rows] == [False, False, True, False]
    dest = tmp_path / "restored/db"
    monkeypatch.setattr(fd_stats_archive, "WRITE_VERSION", 1)
    restore_feeds(archive, dest)
    assert snapshot(dest)[0] == before
    old = tmp_path / "old"
    legacy = export_feeds(dest, old, date(2026, 11, 4), "old")
    assert legacy["fd_stats_links"] == {"version": 1, "columns": descriptor["columns"], "count": 4}
    assert (old / LINK_FILE).read_bytes() == "".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in before
    ).encode()
    restored = tmp_path / "legacy/db"
    monkeypatch.setattr(fd_stats_archive, "WRITE_VERSION", 2)
    restore_feeds(old, restored)
    assert snapshot(restored)[0] == before
    again = export_feeds(restored, tmp_path / "again", date(2026, 11, 4), "again")
    assert again["files"][LINK_FILE] == meta["files"][LINK_FILE]


@pytest.mark.parametrize("layout", ["key_order", "whitespace"])
def test_inline_evidence_preserves_nonstandard_layout(tmp_path, layout):
    database = seed(tmp_path)
    with sqlite3.connect(database) as db:
        evidence = json.loads(db.execute("SELECT evidence FROM fd_stats_links").fetchone()[0])
        if layout == "key_order":
            evidence["aliases"] = evidence.pop("aliases")
            text = json.dumps(evidence)
        else:
            text = json.dumps(evidence, separators=(",", ":"))
        db.execute("UPDATE fd_stats_links SET evidence=?", (text,))
    archive, meta, _ = publish(tmp_path, database)
    assert meta["fd_stats_links"]["alias_tables"] == 0
    assert json.loads((archive / LINK_FILE).read_text())[-1] == text
    dest = tmp_path / "restored/db"
    restore_feeds(archive, dest)
    assert snapshot(dest)[0] == snapshot(database)[0]


@pytest.mark.parametrize(
    "damage, message",
    [
        ("bad_hash", "内容校验"),
        ("duplicate", "重复"),
        ("unused", "未使用"),
        ("missing", "缺队名表"),
        ("late", "关联行之前"),
        ("table_count", "数量不符"),
        ("invalid_type", "manifest"),
        ("wrong_key", "缺队名表"),
        ("bad_json", None),
        ("wrong_evidence", "证据格式"),
        ("missing_table_count", "manifest"),
        ("v1_with_table_count", "manifest"),
        ("unknown_version", "manifest"),
        ("extra_manifest_field", "manifest"),
        ("extra_table_field", "格式无效"),
    ],
)
def test_alias_table_corruption_is_atomic(tmp_path, damage, message):
    database = seed(tmp_path)
    archive, meta, _ = publish(tmp_path, database)
    desc = meta["fd_stats_links"]
    link = archive / LINK_FILE
    table, row = [json.loads(line) for line in link.read_text().splitlines()]
    items = [table, row]
    if damage == "bad_hash":
        table["aliases"] = "{}"
    elif damage == "duplicate":
        items.insert(0, table)
    elif damage == "unused":
        row[-1] = snapshot(database)[0][0][-1]
    elif damage == "missing":
        items.pop(0)
        desc["alias_tables"] = 0
    elif damage == "late":
        row[-1] = snapshot(database)[0][0][-1]
        items.reverse()
    elif damage == "table_count":
        desc["alias_tables"] = 0
    elif damage == "invalid_type":
        desc["alias_tables"] = True
    elif damage == "wrong_key":
        row[-2] = "0" * 64
    elif damage == "bad_json":
        table["aliases"] = "broken"
    elif damage == "wrong_evidence":
        row[-1] = "[]"
    elif damage == "missing_table_count":
        del desc["alias_tables"]
    elif damage == "v1_with_table_count":
        desc["version"] = 1
    elif damage == "unknown_version":
        desc["version"] = 3
    elif damage == "extra_manifest_field":
        desc["extra"] = 0
    else:
        table["extra"] = 0
    link.write_text("".join(json.dumps(entry) + "\n" for entry in items))
    meta["files"][LINK_FILE] = hashlib.sha256(link.read_bytes()).hexdigest()
    save_manifest(archive, meta)
    target = tmp_path / "protected.db"
    target.write_bytes(b"original")
    with pytest.raises(ValueError, match=message):
        restore_feeds(archive, target)
    assert target.read_bytes() == b"original"
