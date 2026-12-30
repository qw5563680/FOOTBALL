"""Exercise the tail with the existing offline fixture index, HTTP and Release adapters."""

import hashlib
import json
import re
import sqlite3
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest
import responses

from test_stats_batch import NOW, register, run
from test_stats_batch import batch as batch
from test_t75_half_statistics import fixture, raw
from test_t141_people_tail import calls, register_people
from test_t167_tail_collection import _fixture
from zucai import stats_batch, stats_halves, stats_people_queue
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.cloud_stats import write_summary
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_client import StatsClient
from zucai.stats_halves import DIRECTORY, HalfStore, eligible_fixtures, read_halves
from zucai.stats_people_queue import TeamScope
from zucai.stats_schedule import plan
from zucai.stats_tail import TailBudget

URL = API + "/fixtures/statistics?fixture={}&half=true"
MANIFEST = "state/stats_rows_manifest.json"


@pytest.fixture
def full(batch):
    with responses.RequestsMock() as http:
        for number in [103, 102]:
            register(http, number)
        report = run(batch)
        assert report["requests"] == len(http.calls) == 2 and "half_statistics" not in report
    return batch


def tail(
    batch,
    name,
    *,
    publish=None,
    waiting=lambda: False,
    limit=7000,
    people=True,
    seasons="2024",
    charge=None,
):
    db, archive, release, client = batch
    return collect_batch(
        db,
        archive,
        plan("2", seasons, "statistics", NOW),
        release=release,
        run_id=name,
        now=NOW,
        daily=True,
        phase="tail",
        include_people=people,
        max_requests=limit,
        fixture_batch_charge=charge,
        tail_budget=TailBudget(NOW, waiting),
        client_factory=client,
        publish_checkpoint=publish,
    )


def answer(number):
    doc = json.loads(raw("epl2026"))
    doc["parameters"]["fixture"] = str(number)
    for team, key in zip(doc["response"], [1, 2], strict=True):
        team["team"]["id"] = key
    return doc


def quota(db, remaining):
    path = db.parent / "state/api_football_quota.json"
    state = json.loads(path.read_bytes())
    state.update(remaining=remaining, used=7500 - remaining)
    path.write_text(json.dumps(state))


def test_tail_only_and_id_validation(tmp_path):
    source = StatsClient(quota_path=tmp_path / "quota.json")
    with pytest.raises(ValueError, match="补采"):
        source.fetch_half_statistics(102)
    source.batch_preflight = lambda now: None
    for value in (False, 0, -1, "102", "1&half=false"):
        with pytest.raises(ValueError, match="编号"):
            source.fetch_half_statistics(value)
    assert source.request_count == 0


def test_half_only_archive_originals_and_summary(full, tmp_path, monkeypatch):
    db, archive, release, _ = full
    before = (archive / MANIFEST).read_bytes()
    block = archive_info(archive)["technical_data"]
    release.uploads.clear()
    monkeypatch.setattr(stats_batch, "publish_rows", lambda *a, **kw: pytest.fail("rewrote stats"))
    with responses.RequestsMock() as http:
        for key in (102, 103):
            http.get(URL.format(key), json=answer(key))
        report = tail(full, "only-half", charge=1)
        assert [call.request.url for call in http.calls] == [URL.format(103), URL.format(102)]
    assert report["status"] == "complete", report
    assert report["half_statistics"] == dict(
        requests=2, ok=2, none=0, error=0, refused=0, remaining=0, stopped_seasons=[]
    )
    assert report["requests_by_beijing_day"] == {"2026-11-04": 2}
    assert (archive / MANIFEST).read_bytes() == before
    meta = archive_info(archive)
    assert meta["technical_data"] == block
    assert meta["collection"]["stats_tail"]["half_statistics"] == report["half_statistics"]
    assert len(release.uploads) == 2
    store = HalfStore(archive / DIRECTORY)
    assert list(store.rows) == [102, 103] and len(store.packages) == 1
    assert (archive / DIRECTORY / "2024-10.jsonl").read_bytes() == (
        db.parent / DIRECTORY / "2024-10.jsonl"
    ).read_bytes()
    asset = store.packages[0]
    package = release.root / asset["tag"] / asset["name"]
    assert hashlib.sha256(package.read_bytes()).hexdigest() == asset["sha256"]
    with ZipFile(package) as z:
        for row in store.rows.values():
            prefix, key = row.location.split("#")
            assert prefix == f"release:{asset['tag']}/{asset['name']}"
            assert hashlib.sha256(z.read(key)).hexdigest() == row.sha256
    with sqlite3.connect(db) as conn:
        assert conn.execute("select count(*) from match_half_stats").fetchone() == (0,)
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    write_summary(report)
    assert "上下半场统计：这一趟问 2 场，有数 2，还剩 0 场" in path.read_text()
    path.unlink()
    write_summary(dict(report, mode="daily"))
    assert "上下半场统计" not in path.read_text()


@pytest.mark.parametrize("remaining,requests", [(2500, 0), (2501, 1)])
def test_normal_stop_with_2500_left(full, remaining, requests):
    quota(full[0], remaining)
    with responses.RequestsMock() as http:
        if requests:
            http.get(URL.format(103), json=answer(103))
        report = tail(full, "reserved")
        assert report["requests"] == len(http.calls) == requests
    assert report["remaining_quota"] == 2500
    assert report["status"] == "complete" and report["tail_stop"] == "halves_reserve"
    assert report["half_statistics"]["remaining"] == 2 - requests


def test_http_and_unsafe_body_still_count_as_attempts(full):
    with responses.RequestsMock() as http:
        http.get(URL.format(103), status=500, json={})
        http.get(URL.format(102), body="not json", content_type="text/plain")
        result = tail(full, "broken-http")
    assert result["half_statistics"]["error"] == result["requests"] == 2
    rows = read_halves(full[1] / DIRECTORY)
    assert rows[103].sha256 and rows[103].reason == "HTTP 500"
    assert rows[102].sha256 is rows[102].location is None
    assert all(row.attempts == 1 and row[11:15] == ([], [], [], []) for row in rows.values())
    with responses.RequestsMock() as http:
        assert tail(full, "too-soon")["requests"] == len(http.calls) == 0


def test_archive_restore_reexport_and_legacy_cleanup(full, tmp_path):
    db, archive, _, _ = full
    legacy = tmp_path / "legacy"
    export_feeds(db, legacy, NOW.date(), "old")
    with responses.RequestsMock() as http:
        for key in (102, 103):
            http.get(URL.format(key), json=answer(key))
        assert tail(full, "new")["half_statistics"]["ok"] == 2
    meta = archive_info(archive)
    target = tmp_path / "copy/feeds.db"
    stale = target.parent / DIRECTORY / "2025-09.jsonl"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale")
    restore_feeds(archive, target)
    assert not stale.exists()
    copy = tmp_path / "copy-archive"
    export_feeds(target, copy, NOW.date(), "new", collection=meta["collection"])
    for path in (archive / DIRECTORY).iterdir():
        assert path.read_bytes() == (copy / DIRECTORY / path.name).read_bytes()
    assert archive_info(copy)["files"] == meta["files"]
    restore_feeds(legacy, target)
    assert not list(stale.parent.iterdir())


@pytest.mark.parametrize("problem", ["month", "packages", "exception", "write"])
def test_broken_half_step_keeps_other_results(full, monkeypatch, problem):
    db, archive, _, _ = full
    _fixture(db, 104, 2026)
    folder = db.parent / DIRECTORY
    folder.mkdir()

    def fail(*args, **kwargs):
        raise OSError("offline failure")

    if problem == "write":
        monkeypatch.setattr(HalfStore, "write", fail)
    elif problem == "exception":
        monkeypatch.setattr(stats_halves, "eligible_fixtures", fail)
    else:
        (folder / ("2024-10.jsonl" if problem == "month" else "packages.json")).write_text("bad")
    export_feeds(db, archive, NOW.date(), "test")
    before = archive_info(archive)["technical_data"]["counts"]["match_stats"]
    with responses.RequestsMock() as http:
        register(http, 104)
        register_people(http, (1, 2))
        if problem == "write":
            for key in (102, 103):
                http.get(URL.format(key), json=answer(key))
        result = tail(full, "isolate", seasons="2024-2026")
        assert len(http.calls) == (9 if problem == "write" else 7)
    assert not result.get("archive_failed")
    assert result["issues"] == [
        {"provider": "apif", "endpoint": "statistics_half", "code": "COLLECTION_FAILED"}
    ]
    assert archive_info(archive)["technical_data"]["counts"]["match_stats"] > before


@pytest.mark.parametrize("limit", [1, 2, 4, 5, 7])
def test_current_people_and_history_before_halves(full, monkeypatch, limit):
    db, archive, _, _ = full
    _fixture(db, 104, 2026)
    _fixture(db, 105, 2025)
    monkeypatch.setattr(
        stats_people_queue, "people_teams", lambda *_: ([TeamScope(47, False, NOW, True)], {})
    )
    export_feeds(db, archive, NOW.date(), "newer")
    expected = [
        ("fixtures/statistics", {"fixture": ["104"]}),
        *((endpoint, {"team": ["47"]}) for endpoint in ("coachs", "transfers", "players/squads")),
        ("fixtures/statistics", {"fixture": ["105"]}),
        *(
            ("fixtures/statistics", {"fixture": [str(number)], "half": ["true"]})
            for number in (103, 102)
        ),
    ]
    if limit == 5:
        quota(db, 1005)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        register(http, 104)
        register_people(http, (47,))
        register(http, 105)
        for number in (103, 102):
            http.get(URL.format(number), json=answer(number))
        report = tail(full, "ordered", limit=limit, seasons="2024-2026")
        assert calls(http) == expected[:limit]
        assert report["requests"] == limit and not report.get("archive_failed")
    if limit == 5:
        assert report["remaining_quota"] == 1000 and report["tail_stop"] == "halves_reserve"
    if limit == 7:
        assert report["half_statistics"]["ok"] == 2
        assert len(HalfStore(archive / DIRECTORY).packages) == 1
    else:
        assert not (archive / DIRECTORY).exists()


def test_eligible_only_completed_selected_unmixed_nonempty_since_2024(full):
    db = full[0]
    selection = plan("2", "2023-2026", "statistics", NOW)

    def ids():
        return [f["fixture"]["id"] for f in eligible_fixtures(db, selection, NOW)]

    assert ids() == [103, 102]
    with sqlite3.connect(db) as conn:
        conn.execute("update match_stats set value=0 where provider_fixture_id='102'")
        conn.execute("update match_stats set value=null where provider_fixture_id='103'")
    assert ids() == [102]
    for period, extra in [("incl_extra_time", 1), ("unknown", 0)]:
        with sqlite3.connect(db) as conn:
            conn.execute(
                "update match_stats set period_basis=?,extra_time_included=?,"
                "eligible_90=0 where id=(select min(id) "
                "from match_stats where provider_fixture_id='102')",
                (period, extra),
            )
        assert not ids()
    with sqlite3.connect(db) as conn:
        conn.execute("update match_stats set period_basis='90',extra_time_included=0,eligible_90=1")
        conn.execute("update matches set status='scheduled' where match_id='jc:1'")
    assert not ids()
    with sqlite3.connect(db) as conn:
        conn.execute("update matches set status='finished' where match_id='jc:1'")
        conn.execute(
            "update apif_fixture_index set season=2023,"
            "evidence=json_set(evidence,'$.fixture.league.season',2023)"
        )
    assert not ids()
    selection["leagues"].append(999999)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "update apif_fixture_index set season=2024,provider_league_id=999999,"
            "evidence=json_set(evidence,'$.fixture.league.id',999999,"
            "'$.fixture.league.season',2024)"
        )
    assert not ids()


def test_direct_unknown_needs_regulation_proof(batch, tmp_path):
    from test_stats_t180_pipeline import _fixture as direct_game
    from test_stats_t180_pipeline import _seed_legacy

    game = direct_game(9001, NOW - timedelta(days=160))
    _seed_legacy(batch, tmp_path, [game], bundled=True)
    db = batch[0]
    selection = plan("39", "2025", "statistics", NOW)
    assert eligible_fixtures(db, selection, NOW) == []
    with sqlite3.connect(db) as conn:
        conn.execute("update match_stats set period_basis='90',eligible_90=1")
    (selected,) = eligible_fixtures(db, selection, NOW)
    assert selected["fixture"]["status"]["short"] == "FT" and selected["direct"]
    assert selected["teams"]["home"]["id"] == game["teams"]["home"]["id"]
    assert selected["teams"]["away"]["id"] == game["teams"]["away"]["id"]


def test_recovered_direct_collects_halves_once_on_the_next_run(batch, tmp_path):
    from test_stats_t180_pipeline import _collect, _register_batch, _seed_legacy
    from test_stats_t180_pipeline import _fixture as direct_game
    from zucai.stats_scope import DETAILS

    game = direct_game(3101, NOW - timedelta(days=270))
    _seed_legacy(batch, tmp_path, [game], bundled=False)
    game.update(dict.fromkeys(DETAILS, []))
    with responses.RequestsMock() as http:
        _register_batch(http, game)
        assert _collect(batch, "repair", max_requests=1)["requests"] == len(http.calls) == 1
    manifest = batch[1] / MANIFEST
    before = manifest.read_bytes()
    doc = answer(3101)
    for part, side in zip(doc["response"], ("home", "away"), strict=True):
        part["team"]["id"] = game["teams"][side]["id"]
    with responses.RequestsMock() as http:
        http.get(URL.format(3101), json=doc)
        report = _collect(batch, "recovered")
        assert report["half_statistics"]["ok"] == report["requests"] == len(http.calls) == 1
        assert http.calls[0].request.url == URL.format(3101)
    with responses.RequestsMock() as http:
        assert _collect(batch, "repeat")["requests"] == len(http.calls) == 0
    assert manifest.read_bytes() == before


def many(monkeypatch, n):
    games = []
    for number in range(10000, 10000 + n):
        game = fixture("epl2026")
        game["league"].update(id=2, season=2024)
        game["fixture"].update(id=number)
        game["teams"]["home"]["id"] = 1
        game["teams"]["away"]["id"] = 2
        games.append(game)
    monkeypatch.setattr(stats_halves, "eligible_fixtures", lambda *a, **kw: games)


def test_600_checkpoint_resume_and_no_technical_rewrite(full, monkeypatch, tmp_path):
    db, archive, release, client = full
    before = (archive / MANIFEST).read_bytes()
    technical = archive_info(archive)["technical_data"]
    many(monkeypatch, 601)
    monkeypatch.setattr(stats_batch, "publish_rows", lambda *a, **kw: pytest.fail("rewrote stats"))
    seen, checkpoints = [], []

    def publish(path, receipt):
        assert (path / MANIFEST).read_bytes() == before
        assert archive_info(path)["technical_data"] == technical
        checkpoints.append((receipt["requests"], len(read_halves(path / DIRECTORY))))

    def reply(request):
        number = int(parse_qs(urlsplit(request.url).query)["fixture"][0])
        seen.append(number)
        return 200, {"Content-Type": "application/json"}, json.dumps(answer(number))

    with responses.RequestsMock() as http:
        http.add_callback(
            responses.GET,
            re.compile(re.escape(API) + r"/fixtures/statistics\?fixture=\d+&half=true$"),
            callback=reply,
        )
        first = tail(
            full, "six-hundred", waiting=lambda: bool(checkpoints), publish=publish, charge=1
        )
        assert first["tail_stop"] == "queued" and first["checkpoints_committed"] == 1
        assert checkpoints == [(600, 600), (0, 600)]
        assert first["half_statistics"]["ok"] == 600 and first["half_statistics"]["remaining"] == 1
        restored = tmp_path / "restored/feeds.db"
        restore_feeds(archive, restored)
        second = tail((restored, archive, release, client), "last-one", publish=publish, charge=1)
    assert seen == list(range(10000, 10601))
    assert checkpoints[-1] == (1, 601)
    assert second["half_statistics"]["ok"] == 1 and second["half_statistics"]["remaining"] == 0
    assert archive_info(archive)["collection"]["stats_tail"]["requests_by_beijing_day"] == {
        "2026-11-04": 601
    }
    store = HalfStore(archive / DIRECTORY)
    assert [a["name"] for a in store.packages] == [
        "stats-raw-six-hundred-cp-001.zip",
        "stats-raw-last-one-cp-001.zip",
    ]
    assert all(row.attempts == 1 for row in store.rows.values())


def test_clock_checkpoint_and_tenth_mature_none_stop_immediately(full, monkeypatch):
    many(monkeypatch, 12)
    client = full[3]
    checkpoints = []

    def reply(request):
        number = int(parse_qs(urlsplit(request.url).query)["fixture"][0])
        if number == 10001:
            client.clock[0] += timedelta(minutes=15)
        doc = json.loads(raw("epl2023"))
        doc["parameters"]["fixture"] = str(number)
        return 200, {"Content-Type": "application/json"}, json.dumps(doc)

    with responses.RequestsMock() as http:
        http.add_callback(
            responses.GET,
            re.compile(re.escape(API) + r"/fixtures/statistics\?fixture=\d+&half=true$"),
            callback=reply,
        )
        result = tail(full, "ten", publish=lambda path, r: checkpoints.append(r["requests"]))
        assert len(http.calls) == 10
    assert checkpoints == [2, 8]
    assert result["half_statistics"]["stopped_seasons"] == [[2, 2024]]
    assert result["half_statistics"]["remaining"] == 0
    with responses.RequestsMock() as http:
        assert tail(full, "ten-again")["requests"] == len(http.calls) == 0


def test_half_rate_limit_stops_and_keeps_only_attempted_receipt(full):
    with responses.RequestsMock() as http:
        http.get(URL.format(103), status=429, json={})
        result = tail(full, "limited")
        assert result["requests"] == len(http.calls) == 1
    assert result["tail_stop"] == "rate_limited"
    assert result["half_statistics"]["remaining"] == 1
    assert result["half_statistics"]["error"] == 1
    assert read_halves(full[1] / DIRECTORY)[103].reason == "HTTP 429"


def test_switch_off_keeps_prior_archive_readable(full, monkeypatch, tmp_path):
    db, archive, _, _ = full
    with responses.RequestsMock() as http:
        http.get(URL.format(103), json=answer(103))
        first = tail(full, "half-first", limit=1)
        assert first["half_statistics"]["remaining"] == 1
    monkeypatch.setattr(stats_halves, "COLLECT_HALVES", False)
    working = db.parent / DIRECTORY / "2024-10.jsonl"
    original = working.stat()
    with responses.RequestsMock() as http:
        result = tail(full, "disabled")
        assert result["requests"] == len(http.calls) == 0
    assert "half_statistics" not in result
    assert (
        working.stat().st_ino == original.st_ino
        and working.stat().st_mtime_ns == original.st_mtime_ns
    )
    target = tmp_path / "reload/feeds.db"
    restore_feeds(archive, target)
    assert list(read_halves(target.parent / DIRECTORY)) == [103]


def test_shared_publication_failure_still_fails_the_checkpoint(full, monkeypatch):
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 1)

    def fail(*args):
        raise OSError("lost push response")

    with responses.RequestsMock() as http:
        http.get(URL.format(103), json=answer(103))
        result = tail(full, "publish-error", publish=fail)
    assert result["archive_failed"] and result["tail_stop"] == "archive_failed"
    assert result["saved_requests"] == 0
