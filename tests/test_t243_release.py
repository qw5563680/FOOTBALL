"""Exercise idle GitHub pools and repeated technical saves without live requests."""

import errno
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_stats_rows import LocalRelease
from test_stats_rows import seed as seed_stats
from test_t141_people_rows import TAG
from test_t141_people_rows import seed as seed_people
from test_t227_release_retry import ASSETS, BY_TAG, SIGNED, UPLOAD
from zucai import stats_release
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_people_rows import PEOPLE_MANIFEST, PEOPLE_TABLES, publish_people_rows
from zucai.stats_rows import publish_rows


@pytest.fixture
def release(monkeypatch):
    events = []
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(stats_release, "time", SimpleNamespace(monotonic=lambda: clock.now))

    def request(method, url, **kwargs):
        assert kwargs["timeout"] == 120
        events.append((method, url))
        clock.now += 3
        return SimpleNamespace(status_code=200, headers={})

    session = SimpleNamespace(request=request, close=lambda: events.append("close"))
    store = stats_release.ReleaseStore("owner/repo", "test", session=session)
    return store, clock, events


def test_active_connection_stays_open_through_sixty_seconds(release):
    store, clock, events = release
    for wait in (0, 59, 60):
        clock.now += wait
        store._request("GET", BY_TAG)
    assert events == [("GET", BY_TAG)] * 3


def test_idle_connection_closed_and_logged_before_get(release, caplog):
    store, clock, events = release
    store._request("GET", BY_TAG)
    clock.now += 61
    with caplog.at_level("INFO", logger=stats_release.__name__):
        store._request("GET", ASSETS)
    assert events == [("GET", BY_TAG), "close", ("GET", ASSETS)]
    assert caplog.messages == ["GitHub 连接闲置 61 秒，换新连接"]


def test_first_request_has_no_idle_time(release):
    store, clock, events = release
    store._request("GET", BY_TAG)
    clock.now += 500
    store._request("GET", SIGNED)
    assert events == [("GET", BY_TAG), ("GET", SIGNED)]


def test_upload_activity_does_not_mask_idle_download_host(release):
    store, clock, events = release
    store._request("GET", SIGNED)
    for _ in range(2):
        clock.now += 27
        store._request("POST", UPLOAD)
    clock.now += 1  # Two uploads took three seconds each, so the download host was idle for 61.
    store._request("GET", SIGNED)
    assert events == [("GET", SIGNED), ("POST", UPLOAD), ("POST", UPLOAD), "close", ("GET", SIGNED)]


def test_get_and_non_get_both_refresh_idle_connections(release):
    store, clock, events = release
    store._request("GET", ASSETS)
    clock.now += 61
    store._request("POST", ASSETS)
    clock.now += 61
    store._request("GET", ASSETS)
    assert events == [("GET", ASSETS), "close", ("POST", ASSETS), "close", ("GET", ASSETS)]


def add_rows(database, number):
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        for table in ("match_stats", *PEOPLE_TABLES):
            row = dict(db.execute(f"SELECT * FROM {table} ORDER BY id LIMIT 1").fetchone())
            del row["id"]
            row["raw_sha256"] = str(number) * 64
            if table == "match_stats":
                row["version"] = number
            else:
                row["record_key"] += f"-{number}"
            columns = ", ".join(row)
            values = ", ".join("?" for _ in row)
            db.execute(f"INSERT INTO {table} ({columns}) VALUES ({values})", tuple(row.values()))


def three_saves(root, cache=None):
    root.mkdir()
    database = root / "feeds.db"
    seed_stats(database)
    seed_people(database)
    release = LocalRelease(root / "release")
    out = root / "assets"
    manifests = []
    for number in (1, 2, 3):
        if number > 1:
            add_rows(database, number)
        release.downloads.clear()
        options = dict(release=release, tag=TAG, run_id=str(number), shard_cache=cache)
        rows = publish_rows(database, out, **options)
        people = publish_people_rows(database, out, **options)
        shards = [*rows["row_shards"], *people["shards"].values()]
        assert len(shards) == 4
        if cache is not None:
            for shard in shards:
                saved = cache / f"{shard['sha256']}.jsonl.zst"
                assert saved.read_bytes() == (out / shard["name"]).read_bytes()
        assert len(release.downloads) == (4 if number > 1 and cache is None else 0)
        manifests.append(
            ((root / ROWS_MANIFEST).read_bytes(), (root / PEOPLE_MANIFEST).read_bytes())
        )
    return manifests, {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}


def test_three_saves_reuse_both_archives_without_changing_bytes(tmp_path, monkeypatch):
    uncached = three_saves(tmp_path / "uncached")
    assert three_saves(tmp_path / "cached", tmp_path / "cache") == uncached

    def cross_device(self, target):
        raise OSError(errno.EXDEV, "different filesystems")

    monkeypatch.setattr(Path, "hardlink_to", cross_device)
    assert three_saves(tmp_path / "other", tmp_path / "other-cache") == uncached
