"""Persist only unresolved API dates and disclose them when the daily window expires."""

from datetime import UTC, date, datetime, timedelta

import pytest

from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db

DATE = "2026-11-26"
FIRST = datetime(2026, 11, 26, 9, 40, tzinfo=UTC)
PATH = "state/api_missed_dates.json"
PREFIX = "接口比赛还有"


def _init_db(path):
    path.parent.mkdir(parents=True)
    engine = get_engine(path)
    try:
        init_db(engine)
    finally:
        engine.dispose()


def _header(archive, out, at):
    text = generate(archive, out, now=at, run_id="t117-offline").read_text(encoding="utf-8")
    return text.split("## ", 1)[0]


def _snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_missed_date_survives_export_and_clears_only_for_successful_source(tmp_path):
    from zucai.api_missed_dates import update_missed_dates

    db = tmp_path / "first" / "data" / "zucai.db"
    _init_db(db)
    archive = tmp_path / "archive"
    day = date.fromisoformat(DATE)
    failed = {source: {DATE} for source in ("apif", "fdorg")}
    update_missed_dates(db.parent, FIRST, attempted_dates=failed, failed_dates=failed)
    export_feeds(db, archive, day, "first")
    after_beijing_midnight = datetime(2026, 11, 28, 16, 30, tzinfo=UTC)
    assert PREFIX not in _header(archive, tmp_path / "within-window", after_beijing_midnight)

    db = tmp_path / "next" / "data" / "zucai.db"
    restore_feeds(archive, db)
    assert (db.parent / PATH).read_bytes() == (archive / PATH).read_bytes()
    repeat = FIRST + timedelta(days=2)
    update_missed_dates(db.parent, repeat, attempted_dates=failed, failed_dates=failed)
    later_date = (repeat + timedelta(days=1)).date().isoformat()
    update_missed_dates(
        db.parent,
        repeat + timedelta(days=1),
        attempted_dates={"apif": {later_date}},
        failed_dates={},
    )
    export_feeds(db, archive, day, "later")
    three_days_later = _header(archive, tmp_path / "apif-aged", FIRST + timedelta(days=3))
    assert f"{PREFIX} 1 个日期没补上：{DATE}（apif）。" in three_days_later
    four_days_later = _header(archive, tmp_path / "both-aged", FIRST + timedelta(days=4))
    assert f"{PREFIX} 1 个日期没补上：{DATE}（apif、fdorg）。" in four_days_later

    recovery = FIRST + timedelta(days=6)
    update_missed_dates(db.parent, recovery, attempted_dates={"apif": {DATE}}, failed_dates={})
    export_feeds(db, archive, day, "apif-recovery")
    assert f"{PREFIX} 1 个日期没补上：{DATE}（fdorg）。" in _header(
        archive, tmp_path / "partial-recovery", recovery
    )
    old_archive = archive / PATH
    assert old_archive.is_file()

    db = tmp_path / "recovery" / "data" / "zucai.db"
    restore_feeds(archive, db)
    update_missed_dates(db.parent, recovery, attempted_dates={"fdorg": {DATE}}, failed_dates={})
    export_feeds(db, archive, day, "recovered")
    assert PATH not in archive_info(archive)["files"]
    assert not old_archive.exists()
    assert PREFIX not in _header(archive, tmp_path / "recovered-report", recovery)
    stale_copy = tmp_path / "next" / "data" / "zucai.db"
    assert (stale_copy.parent / PATH).is_file()
    restore_feeds(archive, stale_copy)
    assert not (stale_copy.parent / PATH).exists()


def test_successful_batch_keeps_archive_and_digest_bytes(tmp_path, monkeypatch):
    from zucai.api_missed_dates import update_missed_dates

    class FrozenTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return FIRST.astimezone(tz) if tz else FIRST.replace(tzinfo=None)

    monkeypatch.setattr("zucai.cloud_feeds.datetime", FrozenTime)
    db = tmp_path / "data" / "zucai.db"
    _init_db(db)
    archive = tmp_path / "archive"
    export_feeds(db, archive, FIRST.date(), "same")
    before_archive = _snapshot(archive)
    before = generate(archive, tmp_path / "before", now=FIRST, run_id="same").read_bytes()

    update_missed_dates(
        db.parent, FIRST, attempted_dates={"apif": {DATE}, "fdorg": {DATE}}, failed_dates={}
    )
    export_feeds(db, archive, FIRST.date(), "same")
    after = generate(archive, tmp_path / "after", now=FIRST, run_id="same").read_bytes()
    assert after == before
    assert _snapshot(archive) == before_archive
    assert not (db.parent / PATH).exists()


def test_missed_date_requires_observed_attempt_and_is_hidden_before_report_cutoff(tmp_path):
    from zucai.api_missed_dates import missed_date_lines, update_missed_dates

    late = FIRST + timedelta(days=7)
    future = (late + timedelta(days=1)).date().isoformat()
    update_missed_dates(
        tmp_path,
        late,
        attempted_dates={"apif": {DATE, future}},
        failed_dates={"apif": {DATE, future}, "fdorg": {DATE}},
    )
    before = (tmp_path / PATH).read_bytes()
    earlier = late - timedelta(minutes=1)
    update_missed_dates(tmp_path, earlier, attempted_dates={"apif": {DATE}}, failed_dates={})
    assert (tmp_path / PATH).read_bytes() == before
    assert missed_date_lines(tmp_path, earlier) == []
    assert missed_date_lines(tmp_path, late) == [f"{PREFIX} 1 个日期没补上：{DATE}（apif）。"]


def test_malformed_pending_dates_block_archive_export(tmp_path):
    db = tmp_path / "data" / "zucai.db"
    _init_db(db)
    pending = db.parent / PATH
    pending.parent.mkdir()
    pending.write_text(
        '{"version":1,"pending":{"apif":{"20261126":"2026-11-26T09:40:00+00:00"}}}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="接口待补日期清单校验失败"):
        export_feeds(db, tmp_path / "archive", FIRST.date(), "malformed")
