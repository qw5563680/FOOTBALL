"""Synthetic /leagues answers. All HTTP calls are intercepted, including quota failures."""

import hashlib
import json
import logging
from copy import deepcopy
from datetime import timedelta

import pytest
import responses

import test_cloud_apis as clock
from test_cloud_apis import environment as environment
from test_t22_backfill import CASES
from test_t194_season_refresh import _mock, _page
from test_t194_season_refresh import database as database
from zucai import cloud_catalogue, season_refresh, stats_client, stats_scope
from zucai.cloud_catalogue_backfill import catalogue_scopes
from zucai.cloud_feeds import restore_feeds
from zucai.identity_gate_inventory import season_windows
from zucai.league_registry import provider_config
from zucai.sources.base import RawStore
from zucai.stats_tail import TailBudget

URL = "https://v3.football.api-sports.io/leagues"
NOW = clock.CLOCK
WEEK = timedelta(days=7)
ROUTES = provider_config("apif")


def season(year, *, start=None, end=None, injuries=True):
    return dict(
        year=year,
        start=start or f"{year}-01-01",
        end=end or f"{year}-12-31",
        current=False,
        coverage=dict(
            injuries=injuries,
            fixtures=dict(
                statistics_fixtures=True, statistics_players=True, lineups=True, events=True
            ),
        ),
    )


def league(code, *seasons, name=None):
    return dict(
        league=dict(id=code, name=name or ROUTES[str(code)]["api_name"], type="League"),
        country=dict(name="Synthetic"),
        seasons=list(seasons),
    )


def answer(*rows):
    return dict(
        get="leagues",
        parameters={},
        results=len(rows),
        paging=dict(current=1, total=1),
        errors=[],
        response=list(rows),
    )


def save(root, doc, *, run="old", stamp=NOW - WEEK, parse=True):
    """Save synthetic evidence in exactly the format used by the manual probe."""
    folder = root / "state/catalogue" / run
    folder.mkdir(parents=True)
    raw = json.dumps(doc).encode()
    store = RawStore(root.parent / ("raw-" + run))
    path = store.save(
        "api-football", "leagues", raw, url=URL, status_code=200, captured_at=stamp, ext="json"
    )
    _, _, proof = cloud_catalogue._archive_response(root, folder, "apif", path, store)
    parsed = cloud_catalogue.parse_apif_catalogue(raw, raw_path=proof["raw_path"]) if parse else {}
    payload = cloud_catalogue._json_bytes(dict(parsed, provenance=proof))
    (folder / "apif.json").write_bytes(payload)
    pointer = dict(
        path=f"state/catalogue/{run}/apif.json",
        run_id=run,
        sha256=hashlib.sha256(payload).hexdigest(),
        raw_sha256=proof["raw_sha256"],
    )
    index = root / stats_scope.LATEST
    latest = json.loads(index.read_bytes()) if index.is_file() else dict(version=1, providers={})
    latest["providers"]["apif"] = pointer
    index.write_bytes(cloud_catalogue._json_bytes(latest))
    return index


def feed(root):
    return {
        "files": {
            str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (root / "state").rglob("*")
            if p.is_file()
        }
    }


def run(db, name, doc=None, *, at=NOW, status=200, game=None, queued=False):
    with responses.RequestsMock() as http:
        if doc is not None:
            headers = {**CASES["paid_headers"], "X-RateLimit-Requests-Remaining": "7497"}
            http.get(URL, json=doc, status=status, headers=headers)
        if game:
            _mock(http, game)
        report = season_refresh.collect_refresh(
            db, name, TailBudget(at, lambda: queued), now=lambda: at
        )
        assert report["requests"] == len(http.calls) == (doc is not None) + bool(game)
    return report


def test_weekly_charge_checks_registered_only_and_keeps_the_success_clock(database, monkeypatch):
    root = database.parent
    doc = answer(league(40, season(2026)), league(999999, season(2025), name="Synthetic"))
    index = save(root, doc)
    before = index.read_bytes()
    doc["response"][-1]["league"]["name"] = "Another"
    run(database, "early", at=NOW - timedelta(seconds=1))
    run(database, "queued", queued=True)
    assert not season_refresh.progress(root)
    first = run(database, "first", doc)
    assert "没变" in season_refresh._summary(first)
    assert first["quota_before"] - first["quota_after"] == 1
    assert not (index.parent / "first/apif-raw.json").exists()
    row = season_refresh.progress(root)["leagues"]
    assert row["outcome"] == "unchanged" and not row["raw_path"]
    run(database, "twice")
    run(database, "six", at=NOW + timedelta(days=6))
    monkeypatch.setattr(clock, "CLOCK", NOW + WEEK)
    run(database, "seven", doc, at=NOW + WEEK)
    assert index.read_bytes() == before


@pytest.mark.parametrize("fault", ["http", "pagination", "errors"])
def test_bad_read_keeps_pointer_and_retries_three_times_per_beijing_day(
    database, fault, monkeypatch
):
    doc = answer(league(40, season(2026)))
    index = save(database.parent, doc)
    before = index.read_bytes()
    if fault == "pagination":
        doc["paging"]["total"] = 2
    elif fault == "errors":
        doc["errors"] = {"plan": "test"}
    for attempt in range(3):
        report = run(database, f"bad-{attempt}", doc, status=503 if fault == "http" else 200)
        assert report["errors"]
        assert index.read_bytes() == before
    run(database, "no-fourth")
    row = season_refresh.progress(database.parent)["leagues"]
    assert row["outcome"] == "failed" and row["attempts"] == 3 and not row["raw_path"]
    tomorrow = NOW.replace(hour=16)
    monkeypatch.setattr(clock, "CLOCK", tomorrow)
    run(database, "tomorrow", answer(league(40, season(2026))), at=tomorrow)
    row = season_refresh.progress(database.parent)["leagues"]
    assert (row["outcome"], row["attempts"]) == ("unchanged", 1)


def test_new_directory_plans_new_season_in_this_run_and_only_moves_apif(database):
    root = database.parent
    index = save(root, answer(league(41, season(2023))))
    pointers = json.loads(index.read_bytes())
    others = {"fd": {"run_id": "offline-fd"}, "fdorg": {"run_id": "offline-fdorg"}}
    pointers["providers"].update(others)
    index.write_bytes(cloud_catalogue._json_bytes(pointers))
    fresh = answer(league(41, season(2026)))
    report = run(database, "changed", fresh, game=_page())
    assert report["leagues"]["41"]["new_fixtures"] == 1
    assert "英甲 2026 新增" in season_refresh._summary(report)
    assert "英甲 2023 目录里没有" in season_refresh._summary(report)
    assert {p.name for p in (index.parent / "changed").glob("apif*")} == {
        "apif-raw.json",
        "apif-meta.json",
        "apif.json",
    }
    saved = json.loads(index.read_bytes())["providers"]
    assert saved.pop("apif")["run_id"] == "changed"
    assert saved == others
    row = season_refresh.progress(root)["leagues"]
    assert row["outcome"] == "saved" and not row["raw_path"]
    assert "apif" in cloud_catalogue._previous_pointers(root)[0]


@pytest.mark.parametrize("changed", [False, True])
def test_directory_only_tail_publishes_and_restores(database, environment, tmp_path, changed):
    doc = answer(league(40, season(2026)))
    save(database.parent, doc)
    if changed:
        doc["response"][0]["seasons"][0]["coverage"]["injuries"] = False
    published = []
    with responses.RequestsMock() as http:
        http.get(URL, json=doc, headers=CASES["paid_headers"])
        season_refresh.refresh_before_stats(
            database,
            environment,
            "only",
            TailBudget(NOW, lambda: False),
            published.append,
            now=lambda: NOW,
        )
        assert len(http.calls) == 1
    assert published == [environment]
    copied = tmp_path / "repeat" / "feed.db"
    restore_feeds(environment, copied)
    row = season_refresh.progress(copied.parent)["leagues"]
    assert row["outcome"] == ("saved" if changed else "unchanged")
    assert cloud_catalogue._previous_pointers(copied.parent)[1] == []
    assert stats_scope.read_directory(copied.parent).run == ("only" if changed else "old")


def test_mismatched_and_absent_teams_do_not_stop_all_scopes(tmp_path):
    save(tmp_path, answer(league(41, season(2026)), league(66, season(2026), name="Changed")))
    result = catalogue_scopes(tmp_path, "apif")
    reasons = {entry["code"]: entry["reason"] for entry in result["missing"]}
    assert reasons["66"] == stats_scope.RENAMED
    assert "没有" in reasons["137"]
    assert result["scopes"] == [("41", dict(league_id="41", season=2026))]
    with pytest.raises(ValueError, match="须人工核对"):
        catalogue_scopes(tmp_path, "apif", "66")
    with pytest.raises(ValueError, match="没有该已核准"):
        catalogue_scopes(tmp_path, "apif", "41,137")


@pytest.fixture
def two_leagues(monkeypatch):
    # Keep real route names but make an entire synthetic directory small and explicit.
    routes = {c: stats_scope._ROUTES[c] for c in ("40", "41")}
    stock = dict(version=1, source_sha256="a" * 64, leagues={}, season_windows={})
    for code in routes:
        stock["season_windows"][code] = {"2026": ["2026-07-01", "2027-06-30"]}
        stock["leagues"][code] = {"2026": stats_scope._coverage(season(2026))}
    monkeypatch.setattr(stats_scope, "_ROUTES", routes)
    monkeypatch.setattr(stats_scope, "_catalogue", lambda path: stock)
    stats_scope._project.cache_clear()
    yield stock
    stats_scope._project.cache_clear()


def latest(*seasons):
    return answer(league(40, *seasons), league(41, season(2026), season(2027)))


def test_overlay_only_crops_once_and_retains_unlisted_season(tmp_path, two_leagues, caplog):
    base = deepcopy(two_leagues)
    index = save(tmp_path, answer(league(40, season(2027)), league(41, season(2026))))
    with caplog.at_level(logging.INFO, logger="zucai.stats_scope"):
        current = stats_scope.read_directory(tmp_path, files=feed(tmp_path)["files"])
        assert current == stats_scope.read_directory(tmp_path)
    assert stats_scope._project.cache_info().misses == 1
    assert current.digest[:12] in caplog.text and "停住 0 项" in caplog.text
    assert current.table["season_windows"]["41"]["2026"] == ["2026-01-01", "2026-12-31"]
    assert current.table["season_windows"]["40"]["2026"] == base["season_windows"]["40"]["2026"]
    with stats_scope.use_directory(current):
        assert stats_scope.catalogue_supports(40, 2027, "injuries") is True
        assert "2027" not in stats_scope.archived_calendar("40")[0]
    assert stats_scope._table() == base
    assert stats_scope.catalogue_supports(40, 2027, "injuries") is None
    assert index.is_file()


@pytest.mark.parametrize(
    "bad",
    [
        {"start": "2026-09-10", "end": "2026-01-01"},
        {"end": None},
        {"start": "2026-02-30"},
        {"end": "2031-01-01"},
        {"start": "2021-12-31"},
    ],
)
def test_dates_fail_per_season_and_switches_still_change(tmp_path, two_leagues, bad):
    s = season(2026, injuries=False) | bad
    if s["end"] is None:
        del s["end"]
    save(tmp_path, latest(s, season(2027), season(2028, start="2034-01-01")), parse=False)
    current = stats_scope.read_directory(tmp_path)
    windows = current.table["season_windows"]["40"]
    assert windows["2026"] == two_leagues["season_windows"]["40"]["2026"]
    assert windows["2027"] == ["2027-01-01", "2027-12-31"]
    assert "2028" not in windows and not current.stopped
    assert current.table["leagues"]["40"]["2026"]["injuries"] is False
    assert current.table["leagues"]["40"]["2028"]["injuries"] is True
    assert set(current.bad_dates) == {("40", "2026"), ("40", "2028")}


def test_duplicates_choose_earliest_then_compare_against_code_dates(tmp_path, two_leagues):
    late = season(2026, start="2026-09-01")
    early = season(2026, end="2026-05-01", injuries=False)
    save(tmp_path, latest(late, early, season(2027)))
    current = stats_scope.read_directory(tmp_path)
    assert current.duplicates == [("40", "2026")]
    assert current.table["leagues"]["40"]["2026"]["injuries"] is False
    assert "2027" in current.table["season_windows"]["40"]
    old = two_leagues["season_windows"]["40"]["2026"]
    new = ["2026-01-01", "2026-05-01"]
    assert current.disjoint == {("40", "2026"): (old, new)}
    assert current.table["season_windows"]["40"]["2026"] == old
    two_leagues["season_windows"]["40"]["2026"] = ["2026-04-01", "2026-05-01"]
    changed = stats_scope.read_directory(tmp_path)
    assert not changed.disjoint and changed.table["season_windows"]["40"]["2026"] == new


@pytest.mark.parametrize("fault", ["name", "id", "missing", "switch", "year"])
def test_whole_league_fallback_uses_newest_good_not_future_or_baseline(
    tmp_path, two_leagues, fault
):
    doc = latest(season(2026), season(2027))
    first = doc["response"][0]
    if fault == "name":
        first["league"]["name"] = "New"
    elif fault == "id":
        doc = answer(*doc["response"], first)
    elif fault == "missing":
        doc = answer(doc["response"][-1])
    elif fault == "switch":
        first["seasons"][0]["coverage"]["injuries"] = 1
    else:
        first["seasons"][0]["year"] = 26
    save(tmp_path, latest(season(2029)), run="future", stamp=NOW + WEEK)
    save(tmp_path, latest(season(2025)), run="old", stamp=NOW - 2 * WEEK)
    prior = save(tmp_path, latest(season(2024)), run="good")
    prior_sha = stats_scope.pointer(prior.read_bytes())["raw_sha256"]
    save(tmp_path, doc, run="new", stamp=NOW, parse=False)
    current = stats_scope.read_directory(tmp_path)
    assert set(current.stopped) == {"40"}
    assert set(current.table["leagues"]["40"]) == {"2024", "2026"}
    assert "2027" in current.table["leagues"]["41"]
    two_leagues["source_sha256"] = prior_sha
    assert set(stats_scope.read_directory(tmp_path).table["leagues"]["40"]) == {"2025", "2026"}
    (prior.parent / "old/apif-raw.json").unlink()
    assert (
        stats_scope.read_directory(tmp_path).table["leagues"]["40"] == two_leagues["leagues"]["40"]
    )


def test_unavailable_directory_uses_exact_code_projection_even_with_older_files(tmp_path):
    stock = stats_scope._catalogue(stats_scope.CATALOGUE_PATH)
    for root in (None, tmp_path):
        assert stats_scope.read_directory(root) == stats_scope.Directory(stock)
    save(tmp_path, latest(season(2031)))
    index = save(tmp_path, latest(season(2027)), run="new", stamp=NOW)
    files = feed(tmp_path)["files"]
    (index.parent / "new/apif-raw.json").write_bytes(b"{}")
    for checks in (files, None):
        current = stats_scope.read_directory(tmp_path, files=checks)
        assert current.table == stock and not current.run
        assert current.stopped == dict.fromkeys(stats_scope._ROUTES, stats_scope.UNREADABLE)
    with pytest.raises(ValueError):
        stats_scope.pointer(index.read_bytes().replace(b"new", b"../outside"))
    index.unlink()
    assert stats_scope.read_directory(tmp_path) == stats_scope.Directory(stock)


def test_only_the_collection_list_expands(monkeypatch):
    from zucai.features import injuries
    from zucai.features.injuries import InjuryPages

    legacy = {39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188}
    assert legacy == stats_scope.LEGACY_INJURY_LEAGUES == stats_client.INJURY_LEAGUES
    assert stats_scope.ALWAYS_ASK_INJURIES == legacy | {2, 3, 235}
    for flag, reason in [(None, "目录未确认伤停"), (False, "目录标注不提供"), (True, None)]:
        monkeypatch.setattr(stats_scope, "catalogue_supports", lambda *args, v=flag: v)
        for code in stats_scope.ALWAYS_ASK_INJURIES:
            assert stats_scope.unsupported_reason(code, 2027, "injuries") is None
        for code in (40, 41, 71):
            assert stats_scope.unsupported_reason(code, 2027, "injuries") == reason
    calls = []

    def resolve(at, code, recorded, *, catalogue_only=False):
        calls.append((code, catalogue_only))
        return 2026

    monkeypatch.setattr(injuries, "technical_season", resolve)
    pages = InjuryPages([], {})
    for code in (2, 3, 235):
        game = dict(
            match_id="apif:1", league=ROUTES[str(code)]["league"], kickoff_utc=NOW.isoformat()
        )
        assert pages._strict_scope(game, catalogue_scope=True) == (code, 2026)
    assert calls == [(2, True), (3, True), (235, True)]


def test_gate_uses_latest_authenticated_original_at_cutoff(tmp_path):
    save(tmp_path, latest(season(2025)))
    save(tmp_path, latest(season(2026)), stamp=NOW, run="new")
    (tmp_path / "feed_manifest.json").write_text(json.dumps(feed(tmp_path)))
    assert season_windows(tmp_path, (NOW - 2 * WEEK).isoformat()) == {}
    for at, year in [(NOW - WEEK / 2, 2025), (NOW, 2026), (NOW + WEEK, 2026)]:
        rows = season_windows(tmp_path, at.isoformat())["40"]
        assert [r["year"] for r in rows] == [year]


def test_optional_daily_notice_and_summary(tmp_path, two_leagues):
    def alert(at=NOW):
        return season_refresh.directory_alerts(tmp_path, feed(tmp_path), at)

    assert not alert()
    save(tmp_path, latest(season(2026)))
    assert not alert()
    assert "14 天" in alert(NOW + WEEK)[0]
    save(
        tmp_path,
        latest(
            season(2026, injuries=False),
            season(2020, end="2019-08-01"),
            season(2027, end="2026-12-30"),
        ),
        run="bad",
        stamp=NOW,
    )
    [line] = alert()
    assert "英冠 2026 伤停开关关了" in line and "英冠 2027" in line and "2020" not in line
    assert "40/2020" in str(season_refresh._directory_notes(stats_scope.read_directory(tmp_path)))
    save(tmp_path, answer(league(41, season(2027))), run="missing", stamp=NOW + WEEK)
    [line] = alert(NOW + WEEK)
    assert "英冠 停住，目录里没有" in line and "英甲 2026 目录里没有这一季" in line


def test_alert_once_for_disjoint_dates_and_none_for_dates_covered_by_code(tmp_path, two_leagues):
    save(tmp_path, latest(season(2026, end="2025-09-01")))

    def alert():
        return season_refresh.directory_alerts(tmp_path, feed(tmp_path), NOW)

    assert not alert()
    save(tmp_path, latest(season(2026, end="2026-04-30")), run="updated", stamp=NOW)
    assert not alert()  # Pre-existing manual pointer is not a weekly write.
    row = dict(
        scope="leagues",
        run_id="updated",
        outcome="saved",
        attempts=1,
        day=NOW.date().isoformat(),
        fetched_at_utc=NOW.isoformat(),
    )
    season_refresh._save_progress(tmp_path, {"leagues": row})
    [line] = alert()
    assert all(s in line for s in ("英冠", "2026-07-01", "2026-04-30", "日期不重叠"))
    md = tmp_path / "daily" / row["day"] / "first.md"
    md.parent.mkdir(parents=True)
    md.write_text(line)
    assert not alert()
    assert "日期不重叠" in str(
        season_refresh._directory_notes(stats_scope.read_directory(tmp_path))
    )


def test_no_fixtures_after_throttled_directory_read(database):
    save(database.parent, answer(league(41, season(2026))))
    report = run(database, "limited", {}, status=429)
    assert "leagues: HTTP 429" in report["errors"]
    assert report["skipped"]["rate_limited"] == 1


def test_summary_lists_registered_changes():
    before = answer(league(40, season(2026)), league(41, season(2026)))
    after = answer(league(40, season(2026, injuries=False, end="2027-05-01"), name="Other"))

    def registered(doc):
        return season_refresh._registered(json.dumps(doc), stats_scope._ROUTES)

    diff = season_refresh._differences(registered(before), registered(after), stats_scope._ROUTES)
    assert set(diff) == {
        "英冠 目录改名",
        "英甲 目录里没有",
        "英冠 2026 伤停 开 → 关",
        "英冠 2026 日期 2026-01-01 至 2026-12-31 → 2026-01-01 至 2027-05-01",
    }


def test_other_providers_only_and_current_cross_year_notice(tmp_path, two_leagues):
    index = tmp_path / stats_scope.LATEST
    index.parent.mkdir(parents=True)
    index.write_text(json.dumps(dict(version=1, providers=dict(fd={}))))
    assert stats_scope.read_directory(tmp_path) == stats_scope.Directory(two_leagues)
    assert not season_refresh.directory_alerts(tmp_path, feed(tmp_path), NOW)
    ongoing = season(2025, end="invalid") | {"current": True}
    save(tmp_path, latest(ongoing, season(2026)), parse=False)
    [line] = season_refresh.directory_alerts(tmp_path, feed(tmp_path), NOW)
    assert "英冠 2025" in line
