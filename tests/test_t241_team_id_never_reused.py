"""Retired team IDs must survive deletion, archive round trips and checkpoint copies."""

import json
import re
import shutil
import sqlite3
from datetime import date

import pytest

from test_t68_canonical_approval import approved, creation  # noqa: F401
from test_t68_identity_archive_entry import archive as frozen_archive  # noqa: F401
from test_t68_provider_only import _approvals, _decision, database, facts  # noqa: F401
from zucai.cloud_feeds import MANIFEST, export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.identity_canonical import apply_approvals
from zucai.identity_provider_only import apply_provider_only
from zucai.models import Team
from zucai.sources import apif_ingest, fd_ingest, fdorg_ingest
from zucai.sources.apif_move import delete_if_unused
from zucai.sources.teams import upsert_team


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "data/feeds.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    return path


def _add(db, name, *, retire=False):
    with sqlite3.connect(db) as con:
        number = con.execute("INSERT INTO teams(name, aliases) VALUES (?, '[]')", (name,)).lastrowid
        if retire:
            con.execute("DELETE FROM teams WHERE id=?", (number,))
    return number


def _export(db, archive):
    return export_feeds(db, archive, date(2026, 12, 26), "offline")


@pytest.mark.parametrize(
    "create",
    [
        lambda s: upsert_team(s, "新队"),
        lambda s: fd_ingest._team(s, "新队", None, "测试联赛"),
        lambda s: apif_ingest._materialize(s, apif_ingest._Side("新队", None, None)),
        lambda s: fdorg_ingest._materialize(s, fdorg_ingest._Side("新队", None, None)),
    ],
    ids=["upsert_team", "fd", "apif", "fdorg"],
)
def test_same_session_after_merge(db, tmp_path, monkeypatch, create):
    monkeypatch.chdir(tmp_path)
    engine = get_engine(db)
    with session_scope(engine) as session:
        old = Team(name="并掉的队", aliases=[])
        session.add_all([Team(name="保留的队", aliases=[]), old])
        session.flush()
        assert delete_if_unused(session, old, {})
        new = create(session)
        session.flush()
        assert new.id > old.id
    engine.dispose()


def test_canonical_creation_after_retirement(creation):  # noqa: F811
    archive, path = creation
    decisions, _ = approved(archive)
    retired = _add(path, "已退", retire=True)
    assert apply_approvals(path, archive, decisions)["created"] == 1
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT id FROM teams").fetchone()[0] > retired


def test_provider_creation_after_retirement(database, tmp_path):  # noqa: F811
    retired = _add(database, "已退", retire=True)
    decisions = _approvals(tmp_path, [_decision()])
    assert apply_provider_only(database, tmp_path, decisions)["created"] == 1
    with sqlite3.connect(database) as con:
        assert con.execute("SELECT id FROM teams").fetchone()[0] > retired


@pytest.mark.parametrize("keep_first", [True, False])
def test_next_run_respects_deleted_highest_even_if_empty(db, tmp_path, keep_first):
    if keep_first:
        _add(db, "保留")
    retired = _add(db, "已退", retire=True)
    archive = tmp_path / "archive"
    _export(db, archive)
    restored = tmp_path / "next/feeds.db"
    restore_feeds(archive, restored)
    assert _add(restored, "新队") == retired + 1


@pytest.mark.parametrize(
    "current, saved, next_id", [(7, None, 10001), (10500, None, 10501), (9, 3, 10)]
)
def test_legacy_floor_and_larger_live_id(db, tmp_path, current, saved, next_id):
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO teams VALUES (?, '保留', '[]')", (current,))
    archive = tmp_path / "archive"
    manifest = _export(db, archive)
    if saved is None:
        manifest.pop("team_id_high", None)
    else:
        manifest["team_id_high"] = saved
    (archive / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    restored = tmp_path / "next/feeds.db"
    restore_feeds(archive, restored)
    assert _add(restored, "新队") == next_id


@pytest.mark.parametrize("bad", [True, -1, 3.5, "10001", 2**63])
def test_invalid_high_does_not_replace_database(db, tmp_path, bad):
    archive = tmp_path / "archive"
    manifest = _export(db, archive)
    manifest["team_id_high"] = bad
    (archive / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    _add(db, "保留")
    before = db.read_bytes()
    with pytest.raises(ValueError, match="team_id_high"):
        restore_feeds(archive, db)
    assert db.read_bytes() == before


def test_checkpoint_to_new_directory_uses_working_copy(db, tmp_path):
    _add(db, "保留")
    retired = _add(db, "已退", retire=True)
    archive = tmp_path / "archive"
    _export(db, archive)
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    copy = shutil.copytree(restored.parent, tmp_path / "copy") / restored.name
    latest = _add(copy, "副本中建了又删", retire=True)
    assert latest > retired
    stage = tmp_path / "stage"
    assert _export(copy, stage)["team_id_high"] == latest
    assert (stage / "state/teams.jsonl").read_bytes() == (
        archive / "state/teams.jsonl"
    ).read_bytes()
    restore_feeds(stage, restored)
    assert _add(restored, "下班新队") == latest + 1


def _snapshot(archive):
    files = {str(p.relative_to(archive)): p.read_bytes() for p in archive.rglob("*") if p.is_file()}
    files[MANIFEST] = re.sub(
        rb'"created_utc": "[^"]+"', b'"created_utc": ""', files[MANIFEST], count=1
    )
    return files


@pytest.mark.parametrize("empty", [True, False])
def test_repeat_exports_and_round_trip_are_stable(db, tmp_path, empty):
    if not empty:
        _add(db, "保留")
        _add(db, "已退", retire=True)
    first, second = tmp_path / "first", tmp_path / "second"
    assert _export(db, first)["team_id_high"] == (0 if empty else 2)
    _export(db, second)
    assert _snapshot(first) == _snapshot(second)
    restored = tmp_path / "next/feeds.db"
    restore_feeds(first, restored)
    # The technical manifest is sorted on restore. Compare its values and every file hash.
    first_meta = json.loads((first / MANIFEST).read_bytes())
    next_meta = _export(restored, second)
    for meta in (first_meta, next_meta):
        del meta["created_utc"]
    assert first_meta == next_meta
