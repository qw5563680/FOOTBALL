"""Synthetic offline copies of ordinary Release packages and T217-1 originals."""

import csv
import hashlib
import io
import json
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import requests
import responses
from sqlalchemy import select

import test_apif_ingest as apif
from test_apif_ingest import db as db
from test_t215_shootouts import raw
from zucai import cloud_feeds
from zucai.db import get_engine, session_scope
from zucai.match_shootouts import store_shootouts
from zucai.models import MatchShootout
from zucai.shootout_backfill import backfill_shootouts

TAG = "stats-raw-202612-9"
RAW = "stats-raw-1234-1.zip"
ORIGINALS = "stats-raw-originals-20261102-p2.zip"
APIF = "api-football/2026-10-12/fixtures_1.json"
STATS = "api-football/2026-10-12/stats-fixtures_2.json"
FDORG = "football-data-org/2026-10-12/matches_3.json"
PREFIX = "100-apis-source-12-1/"
PACKAGES = Path("state/audit/apif_shootout_packages.csv")
PENDING = Path("state/audit/apif_shootout_pending.csv")
SCAN = Path("state/audit/apif_shootout_scan.csv")


def fixture(number, state="PEN", pair=(4, 3)):
    return dict(
        fixture=dict(id=number, status=dict(short=state)),
        score=dict(penalty=dict(zip(("home", "away"), pair, strict=True))),
    )


def match(number, state="FINISHED", duration="PENALTY_SHOOTOUT"):
    return dict(
        id=number, status=state, score=dict(duration=duration, penalties=dict(home=0, away=3))
    )


def package(files, *, bad_meta=False):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        for path, rows in files.items():
            body = json.dumps(
                {"matches" if "football-data-org/" in path else "response": rows}
            ).encode()
            z.writestr(path, body)
            meta = dict(
                fetched_at_utc=apif.SEEN.isoformat(),
                sha256="f" * 64 if bad_meta else hashlib.sha256(body).hexdigest(),
            )
            z.writestr(path + ".meta.json", json.dumps(meta))
    return stream.getvalue()


class Store:
    def __init__(self, items):
        self.items = items
        self.calls = []
        self.bad = set()

    def _pages(self, endpoint):
        assert endpoint == "releases"
        assets = [
            dict(name=name, size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest())
            for name, data in self.items.items()
        ]
        yield dict(tag_name="experiments-202612", assets=assets)
        yield dict(tag_name=TAG, assets=assets)

    def public(self, tag, name, dest):
        assert tag == TAG
        self.calls.append(name)
        if name in self.bad:
            raise requests.Timeout
        dest.write_bytes(self.items[name])


def audit(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def pending():
    return {r["provider_match_id"]: r["reason"] for r in audit(PENDING)}


def test_both_kinds_capture_and_late_binding_after_restore(db, tmp_path):
    path = Path(db.url.database)
    store = Store(
        {
            RAW: package({APIF: [fixture(1)], STATS: [fixture(2)], FDORG: [match(9)]}),
            ORIGINALS: package(
                {
                    PREFIX + "raw/" + APIF: [fixture(3)],
                    PREFIX + "data/raw/" + STATS: [fixture(4)],
                    PREFIX + "raw/" + FDORG: [match(1)],
                    PREFIX + "data/raw/" + FDORG: [match(2)],
                    PREFIX + "state/catalogue/raw/" + APIF: [fixture(8)],
                }
            ),
            "other.zip": b"ignored",
        }
    )
    with session_scope(db) as s:
        for mid in ("apif:1", "apif:2", "apif:3", "fdorg:1", "fdorg:2", "fdorg:9", "apif:8"):
            apif.seed(s, mid)
    assert backfill_shootouts(path, store=store)["inserted"] == 5
    assert pending() == {"apif:4": "无已记录关联"}
    with session_scope(db) as s:
        rows = {r.match_id: r for r in s.scalars(select(MatchShootout))}
        assert set(rows) == {"apif:1", "apif:2", "apif:3", "fdorg:1", "fdorg:2"}
        for key, row in rows.items():
            assert row.provider == key.split(":")[0]
            assert (row.home_penalties, row.away_penalties) == (
                (0, 3) if key.startswith("fdorg:") else (4, 3)
            )
            assert datetime.fromisoformat(row.captured_utc) == apif.SEEN
        [source] = [r for r in audit(PACKAGES) if r["path"] == PREFIX + "raw/" + FDORG]
        assert source["sha256"] == rows["fdorg:1"].origin_sha256
        assert source["package"] == ORIGINALS
        assert source["package_sha256"] == hashlib.sha256(store.items[ORIGINALS]).hexdigest()
    before = PACKAGES.read_bytes()
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(path, archive, apif.SEEN.date(), "offline")
    dest = tmp_path / "restore/data/next.db"
    cloud_feeds.restore_feeds(archive, dest)
    assert (dest.parent / PACKAGES).read_bytes() == before

    restored = get_engine(dest)
    with session_scope(restored) as s:
        apif.seed(s, "apif:4")
    restored.dispose()
    assert backfill_shootouts(dest, store=store)["inserted"] == 1
    assert sorted(store.calls) == sorted([RAW, ORIGINALS])
    assert (dest.parent / PACKAGES).read_bytes() == before
    assert audit(dest.parent / PENDING) == []


def test_disagreements_live_and_original_bytes(db, tmp_path):
    path = Path(db.url.database)
    with session_scope(db) as s:
        for i in range(1, 7):
            apif.seed(s, f"apif:{i}")
        apif.seed(s, "fdorg:3")
        store_shootouts(s, [("apif:6", None, (4, 3), apif.SEEN + timedelta(days=1), "a" * 64)])
    raw(tmp_path, "cat", (1, "PEN", (3, 4)), (2, "PEN", (4, 3)), (3, "P", (0, 0)))
    store = Store(
        {
            RAW: package(
                {
                    APIF: [
                        fixture(1),
                        fixture(2, "P", (0, 0)),
                        fixture(3),
                        fixture(4, "INT"),
                        fixture(5),
                        fixture(6),
                    ]
                }
            ),
            ORIGINALS: package(
                {
                    PREFIX + "raw/" + APIF: [fixture(5, "FT")],
                    PREFIX + "raw/" + FDORG: [
                        match(3, "IN_PLAY"),
                        match(3),
                        match(4, "PAUSED"),
                        match(5, "FINISHED", "EXTRA_TIME"),
                    ],
                }
            ),
        }
    )
    result = backfill_shootouts(path, store=store)
    assert result["inserted"] == 3
    assert pending() == {
        "apif:1": "点球数冲突",
        "apif:4": "只有比赛进行中",
        "apif:5": "非点球决胜",
        "fdorg:4": "只有比赛进行中",
        "fdorg:5": "非点球决胜",
    }
    with session_scope(db) as s:
        assert set(s.scalars(select(MatchShootout.match_id))) == {
            "apif:2",
            "apif:3",
            "apif:6",
            "fdorg:3",
        }
        r = s.get(MatchShootout, ("apif:6", "apif"))
        assert r.origin_sha256 == "a" * 64
        assert datetime.fromisoformat(r.captured_utc) == apif.SEEN + timedelta(days=1)
    assert backfill_shootouts(path)["inserted"] == 0
    assert pending()["apif:1"] == "点球数冲突"


def test_cap_includes_failed_attempts_and_hash_changes(db):
    path = Path(db.url.database)
    empty = package({})
    items = {f"stats-raw-{i:04}-1.zip": empty for i in range(62)}
    store = Store(items)
    name = next(iter(items))
    store.bad.add(name)
    backfill_shootouts(path, store=store)
    assert len(store.calls) == 60 and len(audit(PACKAGES)) == 59
    store.bad.clear()
    backfill_shootouts(path, store=store)
    assert len(store.calls) == 63 and store.calls.count(name) == 2
    assert len(audit(PACKAGES)) == 62
    store.items[name] = package({STATS: [fixture(42)]})
    backfill_shootouts(path, store=store)
    assert store.calls[-1] == name and len(store.calls) == 64
    assert pending() == {"apif:42": "无已记录关联"}
    backfill_shootouts(path, store=store)
    assert len(store.calls) == 64


def test_bad_download_is_not_remembered_and_inventory_failure_does_not_stop_catalogue(db, tmp_path):
    path = Path(db.url.database)
    with session_scope(db) as s:
        apif.seed(s, "apif:1")
    raw(tmp_path, "cat", (1, "PEN", (4, 3)))
    store = Store({RAW: b"not a ZIP", ORIGINALS: package({PREFIX + "raw/" + FDORG: [match(2)]})})
    store.public = lambda tag, name, dest: dest.write_bytes(store.items[RAW])
    assert backfill_shootouts(path, store=store)["inserted"] == 1
    assert not PACKAGES.exists()
    store = Store({RAW: package({APIF: [fixture(2)]})})
    backfill_shootouts(path, store=store)
    assert pending() == {"apif:2": "无已记录关联"}

    def unavailable(endpoint):
        raise requests.ConnectionError

    store._pages = unavailable
    with session_scope(db) as s:
        apif.seed(s, "apif:2")
    assert backfill_shootouts(path, store=store)["inserted"] == 0
    assert audit(SCAN)[0]["status"] == "unavailable"
    assert backfill_shootouts(path)["inserted"] == 0
    assert backfill_shootouts(path, store=Store(store.items))["inserted"] == 1


def test_every_live_code_ignored_or_reported_when_alone(db):
    path = Path(db.url.database)
    apif_live = ("P", "ET", "BT", "1H", "2H", "HT", "LIVE", "INT", "SUSP")
    fd_live = ("IN_PLAY", "PAUSED", "SUSPENDED")
    rows = [fixture(i, code, (0, 0)) for i, code in enumerate(apif_live, 10)]
    rows.extend(fixture(42, code, (0, 0)) for code in apif_live)
    org = [match(i, code) for i, code in enumerate(fd_live, 10)]
    org.extend(match(42, code) for code in fd_live)
    with session_scope(db) as s:
        apif.seed(s, "apif:42")
        apif.seed(s, "fdorg:42")
    store = Store(
        {
            ORIGINALS: package(
                {
                    PREFIX + "raw/" + APIF: rows + [fixture(42)],
                    PREFIX + "data/raw/" + FDORG: org + [match(42)],
                }
            )
        }
    )
    result = backfill_shootouts(path, store=store)
    assert (result["inserted"], result["skipped"]) == (2, {"只有比赛进行中": 12})
    assert set(pending()) == {
        *(f"apif:{n}" for n in range(10, 19)),
        *(f"fdorg:{n}" for n in range(10, 13)),
    }
    assert all(
        int(row["skipped"]) + int(row["inserted"]) == int(row["fixtures"])
        for row in audit(PACKAGES)
    )


def test_cached_scores_still_veto_later_disagreement_and_bad_metadata(db):
    path = Path(db.url.database)
    store = Store({RAW: package({APIF: [fixture(11)]})})
    backfill_shootouts(path, store=store)
    assert pending() == {"apif:11": "无已记录关联"}
    with session_scope(db) as s:
        apif.seed(s, "apif:11")
        apif.seed(s, "apif:12")
    store.items[ORIGINALS] = package({PREFIX + "data/raw/" + APIF: [fixture(11, pair=(3, 4))]})
    store.items["stats-raw-99.zip"] = package({APIF: [fixture(12)]}, bad_meta=True)
    assert backfill_shootouts(path, store=store)["inserted"] == 0
    assert pending() == {"apif:11": "点球数冲突", "apif:12": "采集时刻或原件哈希无效"}
    assert store.calls.count(RAW) == 1


def test_daily_apis_uses_only_public_release_and_cli_reuses_audit(db, tmp_path, monkeypatch):
    path = Path(db.url.database)
    archive = tmp_path / "archive"
    with session_scope(db) as s:
        apif.seed(s, "apif:1")
    cloud_feeds.export_feeds(path, archive, apif.SEEN.date(), "before")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    target = work / "data/zucai.db"
    monkeypatch.setenv("ZUCAI_DB", str(target))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_JOB", "apis")
    monkeypatch.setenv("GITHUB_REPOSITORY", "offline/football")
    monkeypatch.setenv("GITHUB_TOKEN", "not-for-public-downloads")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    report = dict(
        status="complete", inserted=0, linked_existing=0, requests=0, rejected_rows=0, errors=[]
    )
    monkeypatch.setattr("zucai.cloud_apis.collect_apis", lambda *a, **k: {"apif": report.copy()})
    monkeypatch.setattr(
        "sys.argv", ["cloud_feeds", "apis", "--archive", str(archive), "--run-id", "offline"]
    )
    zipfile = package({APIF: [fixture(1)]})
    with responses.RequestsMock() as http:
        http.get(
            "https://api.github.com/repos/offline/football/releases",
            json=list(Store({RAW: zipfile})._pages("releases")),
        )
        http.get(f"https://github.com/offline/football/releases/download/{TAG}/{RAW}", body=zipfile)
        cloud_feeds.main()
        assert backfill_shootouts(target)["inserted"] == 0
        assert len(http.calls) == 2
        assert all("Authorization" not in call.request.headers for call in http.calls)
    meta = cloud_feeds.archive_info(archive)
    assert meta["match_shootouts"]["count"] == 1
    assert PACKAGES.as_posix() in meta["files"]
    assert meta["collection"]["apif"]["requests"] == 0


def test_partial_inventory_cannot_publish_one_side_of_a_later_conflict(db, tmp_path, monkeypatch):
    path = Path(db.url.database)
    with session_scope(db) as s:
        apif.seed(s, "apif:1")
        apif.seed(s, "apif:2")
    store = Store(
        {
            RAW: package({APIF: [fixture(1), fixture(2)]}),
            ORIGINALS: package({PREFIX + "raw/" + APIF: [fixture(1, pair=(4, 2))]}),
        }
    )
    store.bad.add(ORIGINALS)
    result = backfill_shootouts(path, store=store)
    assert (result["packages"], result["inserted"]) == (1, 0)
    [page] = audit(PACKAGES)
    assert json.loads(page["reasons"]) == {"等包读完再判": 2}
    [scan] = audit(SCAN)
    assert (scan["listed"], scan["read"], scan["remaining"]) == ("2", "1", "1")
    assert json.loads(scan["missing"]) == [ORIGINALS]
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(path, archive, apif.SEEN.date(), "apis")
    # Exercise the actual second job, including the restore and re-export.
    work = tmp_path / "sync"
    work.mkdir()
    monkeypatch.chdir(work)
    restored = work / "data/zucai.db"
    monkeypatch.setenv("ZUCAI_DB", str(restored))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_JOB", "sporttery")
    monkeypatch.setenv("GITHUB_REPOSITORY", "offline/football")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(
        "sys.argv", ["cloud_feeds", "sync", "--archive", str(archive), "--run-id", "sync"]
    )
    report = dict(
        status="complete", inserted=0, linked_existing=0, requests=0, rejected_rows=0, errors=[]
    )
    monkeypatch.setattr(cloud_feeds, "collect_jc", lambda *a, **kw: (report.copy(), True))
    monkeypatch.setattr("zucai.sources.sfc.collect_current_sfc", lambda *a, **kw: report.copy())
    monkeypatch.setattr("zucai.jc_fixture_backup.collect_backup", lambda *a, **kw: None)
    monkeypatch.setattr("zucai.sfc_draws.collect", lambda *a: None)
    with responses.RequestsMock() as http:
        cloud_feeds.main()
        assert not http.calls
    assert cloud_feeds.archive_info(archive).get("match_shootouts", {}).get("count", 0) == 0
    assert audit(restored.parent / SCAN) == [scan]
    assert backfill_shootouts(restored)["inserted"] == 0
    (restored.parent / SCAN).unlink()
    assert backfill_shootouts(restored)["inserted"] == 0
    store.bad.clear()
    result = backfill_shootouts(restored, store=store)
    assert (result["packages"], result["inserted"]) == (1, 1)
    assert store.calls.count(RAW) == 1
    assert audit(restored.parent / SCAN)[0]["status"] == "complete"
    assert audit(restored.parent / PENDING)[0]["provider_match_id"] == "apif:1"
    assert result["skipped"] == {"点球数冲突": 1}
