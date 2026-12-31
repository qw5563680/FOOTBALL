"""Offline APIF season pages through the catalogue importer and tail checkpoint."""

import hashlib
import json
import sqlite3
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
import responses

import test_cloud_apis as clock
from test_cloud_apis import environment as environment
from test_t22_backfill import CASES, paid_status
from test_t61_catalogue_backfill import catalogue
from zucai import cloud_stats
from zucai.cloud_catalogue_backfill import collect_catalogue_backfill
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.league_registry import load_registry
from zucai.season_refresh import (
    CHECKPOINT,
    PROGRESS,
    _queue,
    active_reason,
    collect_refresh,
    preview,
    progress,
)
from zucai.sources.base import RawStore
from zucai.stats_tail import TailBudget

FIXTURES = Path(__file__).parents[1] / "data/fixtures"
DAY = date(2026, 11, 2)
URL = "https://v3.football.api-sports.io/fixtures"


def _directory(root, codes=("41",), years=(2026,)):
    base = catalogue(root)
    path = base / "offline-catalogue/apif.json"
    doc = json.loads(path.read_bytes())
    template = doc["leagues"].pop()
    for code in codes:
        name = load_registry()["providers"]["apif"][code]["config"]["api_name"]
        seasons = [
            dict(
                template["seasons"][0],
                year=y,
                start_date=f"{y}-01-01",
                end_date=f"{y}-12-31",
            )
            for y in years
        ]
        doc["leagues"].append(dict(template, id=code, name=name, seasons=seasons))
    path.write_text(json.dumps(doc))
    latest = json.loads((base / "latest.json").read_bytes())
    latest["providers"]["apif"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (base / "latest.json").write_text(json.dumps(latest))


def _page(code="41", year=2026, status="FT", *, number=9901, offset=0):
    doc = json.loads((FIXTURES / "t10/synthetic_page1.json").read_bytes())
    doc["parameters"] = dict(league=code, season=str(year))
    doc["paging"]["total"] = 1
    row = doc["response"][0]
    row["league"].update(id=int(code), season=year)
    kickoff = datetime(year, 9, 16, 8, tzinfo=UTC) + timedelta(days=offset)
    row["fixture"].update(
        id=number,
        timestamp=int(kickoff.timestamp()),
        date=kickoff.isoformat(),
        status={"short": status},
    )
    return doc


def _mock(http, doc, status=200):
    http.get(
        URL,
        json=doc,
        status=status,
        headers=CASES["paid_headers"],
        match=[responses.matchers.query_param_matcher(doc["parameters"])],
    )


@pytest.fixture
def database(environment, tmp_path, monkeypatch):
    paid_status(environment)
    db = tmp_path / "work/zucai.db"
    restore_feeds(environment, db)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    return db


def _run(db, run_id, *pages, budget=None, status=200):
    with responses.RequestsMock() as http:
        for page in pages:
            _mock(http, page, status)
        report = collect_refresh(
            db,
            run_id,
            budget or TailBudget(clock.CLOCK, lambda: False),
            now=lambda: clock.CLOCK,
        )
        assert len(http.calls) == report["requests"] == len(pages), report["errors"]
    return report


def test_selector_inclusive_bounds_latest_previous_winter_and_no_original():
    season = dict(year=2026, start_date="2026-08-15", end_date="2026-12-01")
    day = date(2026, 7, 16)
    assert active_reason(season, 2026, day) == "latest"
    assert active_reason(season, 2026, day - timedelta(days=1)) == "too_early"
    assert active_reason(season, 2027, DAY) == "older_finished"
    evidence = dict(unfinished=1, last_date="2026-12-31")
    end = date(2027, 4, 30)
    assert active_reason(season, 2027, end, evidence) == "unfinished"
    assert active_reason(season, 2027, end + timedelta(days=1), evidence) == "expired"
    assert active_reason(season, 2026, end) == "expired"


def _proof(root, run, doc, stamp):
    store = RawStore(root / f"state/catalogue/{run}/backfill")
    path = store.save(
        "api-football", "fixtures", json.dumps(doc).encode(), "json", captured_at=stamp
    )
    return dict(
        provider="apif",
        scope=f"{doc['parameters']['league']}/{doc['parameters']['season']}",
        run_id=run,
        raw_path=path.relative_to(root).as_posix(),
        raw_sha256=store.load_metadata(path)["sha256"],
    )


def test_migration_read_only_newest_scope_mapping_and_daily_exclusion(tmp_path):
    _directory(tmp_path, ("41", "292"), (2025, 2026))
    stamp = clock.CLOCK
    old = {
        f"old-{i}": _proof(tmp_path, str(i), _page(year=2025), stamp - timedelta(hours=i))
        for i in range(3)
    }
    old["daily"] = _proof(tmp_path, "daily", _page("292", 2025), stamp)
    old["active"] = _proof(tmp_path, "current", _page("41"), stamp)
    checkpoint = dict(version=1, completed=old)
    registry = load_registry()
    before = deepcopy(checkpoint)
    first = preview(tmp_path, DAY, checkpoint=checkpoint, registry=registry)
    assert checkpoint == before and not (tmp_path / CHECKPOINT).exists()
    assert not (tmp_path / PROGRESS).exists()
    assert len(first["completed"]) == 3
    assert {p["run_id"] for p in first["completed"].values()} == {"0", "daily", "current"}
    assert first["refresh"] == {"41/2026": "latest"}
    assert set(first["manual_skip"]) == {"41/2025", "292/2025"}
    assert set(first["manual_request"]) == {"41/2026", "292/2026"}
    migrated = dict(version=1, completed=first["completed"])
    entry = registry["providers"]["apif"]["41"]
    entry.update(daily=True, evidence=["different"])
    entry["config"].update(catalogue_seasons=[], seasons_available=[2025])
    second = preview(tmp_path, DAY, registry=registry, checkpoint=migrated)
    assert second["manual_skip"] == first["manual_skip"] and not second["refresh"]
    entry["config"]["league"] = "新映射"
    third = preview(tmp_path, DAY, registry=registry, checkpoint=migrated)
    assert third["manual_skip"] == ["292/2025"]
    assert "41/2025" in third["manual_request"]


def test_latest_between_manual_and_refresh_by_capture_not_retry_time(tmp_path):
    _directory(tmp_path, years=(2026, 2027))
    day = date(2026, 12, 20)
    older = _proof(tmp_path, "manual", _page(), clock.CLOCK)
    fresh = _proof(tmp_path, "new", _page(status="PST"), clock.CLOCK + timedelta(hours=1))
    rows = {"41/2026": dict(fresh, day=DAY.isoformat(), fetched_at_utc="2026-11-07T00:00:00Z")}
    checkpoint = dict(version=1, completed={"old": older})
    result = preview(tmp_path, day, rows=rows, checkpoint=checkpoint)
    assert result["refresh"]["41/2026"] == "unfinished"
    assert "41/2026" in result["manual_request"]
    checkpoint["completed"]["old"] = _proof(
        tmp_path, "manual2", _page(), clock.CLOCK + timedelta(hours=2)
    )
    result = preview(tmp_path, day, rows=rows, checkpoint=checkpoint)
    assert "41/2026" not in result["refresh"] and "41/2026" in result["manual_skip"]


@pytest.mark.parametrize("fault", ["hash", "season", "league", "missing"])
def test_legacy_evidence_must_match(tmp_path, fault):
    _directory(tmp_path)
    proof = _proof(tmp_path, "manual", _page(), clock.CLOCK)
    if fault == "hash":
        proof["raw_sha256"] = "0" * 64
    elif fault == "missing":
        (tmp_path / proof["raw_path"]).unlink()
    else:
        proof["scope"] = "41/2025" if fault == "season" else "42/2026"
    with pytest.raises((ValueError, FileNotFoundError)):
        preview(tmp_path, DAY, checkpoint=dict(version=1, completed={"old": proof}))


def test_220_requests_include_prior_runs_and_rotate_tomorrow():
    keys = [f"{i}/2026" for i in range(221)]
    ready, skipped = _queue(keys, {}, DAY)
    assert len(ready) == 220 and len(skipped) == 1
    rows = {
        k: dict(attempts=1, fetched_at_utc=clock.CLOCK.isoformat(), day=str(DAY), outcome="saved")
        for k in ready
    }
    assert not _queue(keys, rows, DAY)[0]
    tomorrow, _ = _queue(keys, rows, DAY + timedelta(days=1))
    assert len(tomorrow) == 220 and tomorrow[0] == next(iter(skipped))


def test_refresh_rejects_non_main_before_dispatch(database, monkeypatch):
    monkeypatch.setenv("GITHUB_REF", "refs/heads/topic")
    with responses.RequestsMock() as http, pytest.raises(ValueError, match="主干"):
        collect_refresh(database, "wrong-ref", None, now=lambda: clock.CLOCK)
    assert not http.calls


def test_rate_limit_does_not_spend_another_request(database):
    _directory(database.parent, ("41", "80"))
    report = _run(database, "limited", _page(), status=429)
    assert report["errors"] == ["41/2026: HTTP 429"]
    assert report["skipped"]["rate_limited"] == 1
    assert list(progress(database.parent)) == ["41/2026"]


def test_three_failed_attempts_then_stop(database):
    _directory(database.parent)
    for run in range(3):
        failed = _run(database, f"run-{run}", _page(), status=503)
        assert failed["errors"] == ["41/2026: HTTP 503"] and failed["changed"] == 0
    assert _run(database, "stop")["skipped"]["attempts"] == 1
    assert progress(database.parent)["41/2026"]["attempts"] == 3


@pytest.mark.parametrize("stop", ["queued", "reserve", "next_daily"])
def test_tail_stops_before_spending(database, stop, monkeypatch):
    _directory(database.parent)
    budget = TailBudget(clock.CLOCK, lambda: stop == "queued")
    if stop == "reserve":
        monkeypatch.setattr("zucai.season_refresh._quota", lambda source: 999)
    if stop == "next_daily":
        budget.deadline = clock.CLOCK
    assert _run(database, "stop", budget=budget)["skipped"][stop] == 1
    assert not (database.parent / PROGRESS).exists()
    assert not (database.parent / "state/catalogue/stop").exists()


def test_manual_migration_persists_even_without_requests(database, monkeypatch):
    from zucai import cloud_catalogue_backfill

    root = database.parent
    _directory(root, years=(2025, 2026))
    monkeypatch.setattr(cloud_catalogue_backfill, "datetime", clock.FrozenTime)
    old = _proof(root, "old", _page(year=2025), clock.CLOCK)
    current = _proof(root, "current", _page(), clock.CLOCK)
    path = root / CHECKPOINT
    path.write_text(json.dumps(dict(version=1, completed={"a": old, "b": current})))
    with responses.RequestsMock() as http:
        report = collect_catalogue_backfill(
            database, "only-old", provider="apif", codes="41", last="2025"
        )
        assert report["resumed_scopes"] == 1 and not http.calls
        assert all(
            p["apif_key_version"] == 2 for p in json.loads(path.read_bytes())["completed"].values()
        )
        _mock(http, _page())
        result = collect_catalogue_backfill(database, "all", provider="apif", codes="41")
        assert result["resumed_scopes"] == 1
        assert result["inserted"] == result["requests"] == len(http.calls) == 1
    original = path.read_bytes()
    assert _run(database, "next", _page())["unchanged"] == 1
    assert path.read_bytes() == original


def _tomorrow(monkeypatch):
    monkeypatch.setattr(clock, "CLOCK", clock.CLOCK + timedelta(days=1))


def test_refresh_no_change_and_feed_roundtrip(database, tmp_path, monkeypatch):
    root = database.parent
    _directory(root, ("41", "80"))
    pages = [_page(), _page("80", number=10001)]
    first = _run(database, "one", *pages)
    assert first["changed"] == 2 and first["audit_added"] == {"matches": 2, "scopes": 2}
    assert first["leagues"]["41"]["inserted"] == first["leagues"]["41"]["new_results"] == 1
    assert not (root / CHECKPOINT).exists()
    second = _run(database, "same-day")
    assert second["skipped"]["today"] == 2
    baseline = progress(root)
    audits = list((root / "state/audit").glob("apif_identity_*.csv"))
    assert len(audits) == 2
    originals = [root / r["raw_path"] for r in baseline.values()]
    frozen = {p: p.read_bytes() for p in [database, *audits, *originals]}
    pages[0]["unrelated"] = "new envelope only"
    for run in ("two", "three"):
        _tomorrow(monkeypatch)
        report = _run(database, run, *pages)
        assert report["unchanged"] == 2 and report["raw_bytes"] == 0
        assert report["audit_added"] == {"matches": 0, "scopes": 0}
        assert not (root / f"state/catalogue/{run}/backfill").exists()
        assert all(p.read_bytes() == raw for p, raw in frozen.items())
        for key, row in progress(root).items():
            assert row["outcome"] == "unchanged" and row["attempts"] == 1
            assert row["raw_path"] == baseline[key]["raw_path"]
    _tomorrow(monkeypatch)
    pages[0]["response"][0]["score"]["fulltime"]["home"] = 2
    changed = _run(database, "four", *pages)
    assert changed["changed"] == changed["unchanged"] == 1
    # The complete page replaces the previous row for 9901, keeping the original evidence.
    assert changed["audit_added"] == {"matches": 0, "scopes": 0}
    audit = (root / "state/audit/apif_identity_matches.csv").read_text()
    assert progress(root)["41/2026"]["raw_sha256"] in audit
    assert baseline["41/2026"]["raw_sha256"] not in audit
    assert all(path.read_bytes() == frozen[path] for path in originals)
    assert changed["leagues"]["41"]["score_corrections"] == 1
    folder = root / "state/catalogue/four"
    assert len(list(folder.rglob("fixtures_*.json"))) == 2  # page and HTTP metadata
    archive = tmp_path / "saved"
    export_feeds(database, archive, DAY, "export")
    restored = tmp_path / "restored/zucai.db"
    restore_feeds(archive, restored)
    for key in (PROGRESS, "state/catalogue/four/backfill.json"):
        assert (restored.parent / key).read_bytes() == (root / key).read_bytes()
    for row in progress(root).values():
        for suffix in ("", ".meta.json"):
            relative = row["raw_path"] + suffix
            assert (restored.parent / relative).read_bytes() == (root / relative).read_bytes()
    assert not preview(restored.parent, clock.CLOCK.date())["refresh"]


def _records(database):
    with sqlite3.connect(database) as db:
        return {
            key: (status, kickoff, home, away, available, link)
            for key, status, kickoff, home, away, available, link in db.execute(
                "SELECT match_id, status, kickoff_utc, home_goals, away_goals, "
                "available_utc, counterpart_id FROM matches LEFT JOIN results USING(match_id)"
            )
        }


def test_real_importer_score_reschedule_postponed_abandoned_and_unchanged(database, monkeypatch):
    _directory(database.parent)
    page = _page(status="NS")
    for i, status in enumerate(("CANC", "PST", "NS", "FT"), 1):
        row = _page(status=status, number=9901 + i, offset=i * 4)["response"][0]
        page["response"].append(row)
    page["results"] = 5
    first = _run(database, "initial", page)
    # Manual import outcomes classify newly stored cancellations separately.
    assert first["leagues"]["41"]["inserted"] == 3
    assert first["leagues"]["41"]["cancelled"] == 2
    assert first["leagues"]["41"]["new_fixtures"] == 5
    before = _records(database)
    assert before["apif:9901"][2] is None and before["apif:9902"][0] == "cancelled"
    assert before["apif:9903"][0] == "cancelled"
    _tomorrow(monkeypatch)
    page["response"][0] = _page()["response"][0]
    page["response"][1] = _page(number=9902, offset=5)["response"][0]
    page["response"][3]["fixture"]["status"]["short"] = "ABD"
    page["response"].append(_page(number=9906, offset=20)["response"][0])
    page["results"] = 6
    report = _run(database, "update", page)
    after = _records(database)
    assert after["apif:9901"][2:4] == after["apif:9902"][2:4] == (1, 1)
    assert after["apif:9902"][1].startswith("2026-09-21")
    assert after["apif:9903"] == before["apif:9903"]
    assert after["apif:9904"][0] == "cancelled"
    assert after["apif:9905"] == before["apif:9905"]
    assert after["apif:9906"][4].startswith("2026-10-06T11:00:00")
    totals = report["leagues"]["41"]
    assert totals["inserted"] == totals["kickoff_changed"] == totals["new_cancelled"] == 1
    assert totals["new_results"] == 3 and totals["score_corrections"] == 0


@pytest.mark.parametrize("mode", ["linked", "late", "unbound"])
def test_existing_jc_result_is_not_duplicated_and_unbound_is_held(database, mode):
    _directory(database.parent, ("137",))
    doc = _page("137")
    if mode != "unbound":
        doc["response"][0]["teams"] = {
            "home": {"id": 487, "name": "Lazio"},
            "away": {"id": 488, "name": "Sassuolo"},
        }
    with sqlite3.connect(database) as db:
        db.execute("UPDATE teams SET name='拉齐奥' WHERE id=1")
        db.execute("UPDATE teams SET name='萨索洛' WHERE id=2")
        db.execute(
            "UPDATE matches SET league='意大利杯', kickoff_utc='2026-09-16T08:00:00.000000Z', "
            "status='finished', counterpart_id=? WHERE match_id='jc:1'",
            ("apif:9901" if mode == "linked" else None,),
        )
        db.execute("INSERT INTO results (match_id, home_goals, away_goals) VALUES ('jc:1',1,1)")
    report = _run(database, "cup", doc)
    after = _records(database)
    assert "apif:9901" not in after and after["jc:1"][2:4] == (1, 1)
    totals = report["leagues"]["137"]
    assert totals["held_unbound"] == int(mode == "unbound"), report["scopes"]
    assert totals["new_linked_jc"] == int(mode == "late")
    assert after["jc:1"][5] == (None if mode == "unbound" else "apif:9901")
    # A held page still says how the match ended (T237-4).
    kept = database.parent / "state/audit/apif_unattached_scores.csv"
    assert kept.exists() == (mode == "unbound")


@pytest.fixture
def tail(database, environment, monkeypatch, tmp_path):
    _directory(database.parent)
    events = []
    summary = tmp_path / "job-summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    monkeypatch.setenv("ZUCAI_STATS_TAIL_STARTED", str(int(clock.CLOCK.timestamp())))
    monkeypatch.setattr(cloud_stats, "datetime", clock.FrozenTime)
    monkeypatch.setattr(cloud_stats, "actions_client", Mock())
    monkeypatch.setattr(cloud_stats, "queue_waiting", lambda *args: False)
    monkeypatch.setattr(cloud_stats, "ReleaseStore", Mock())
    monkeypatch.setattr(cloud_stats, "confirmed_fixture_charge", lambda: 1)
    monkeypatch.setattr(cloud_stats, "plan", lambda *args: {"endpoints": ["players"]})

    def publish(archive, receipt, **kwargs):
        events.append(receipt["checkpoint"])

    def stats(db, archive, *args, **kwargs):
        events.append("technical")
        return {"status": "complete", "requests": 0, "inserted": 0, "mode": "tail"}

    monkeypatch.setattr(cloud_stats, "publish_feed_checkpoint", publish)
    monkeypatch.setattr(cloud_stats, "collect_batch", stats)

    def run(run_id, *, status=200):
        events.clear()
        summary.write_text("")
        argv = ["tail", "--archive", str(environment), "--db", str(database), "--run-id", run_id]
        with responses.RequestsMock() as http:
            if status is not None:
                _mock(http, _page(), status)
            assert cloud_stats.main(argv) == 0
            assert len(http.calls) == int(status is not None)
        return events.copy(), summary.read_text()

    return run


@pytest.mark.parametrize("failure", [False, True])
def test_tail_publishes_refresh_before_stats_even_on_http_failure(
    database, environment, tail, failure
):
    events, summary = tail("tail-1", status=503 if failure else 200)
    assert events == ["season-refresh", "technical"], summary
    saved = json.loads((environment / "state/catalogue/tail-1/backfill.json").read_bytes())
    assert saved["operation"] == "season-refresh"
    assert bool(saved["errors"]) == failure
    assert saved["leagues"]["41"]["new_fixtures"] == int(not failure)
    assert "new_results" in saved["leagues"]["41"]
    assert ("apif:9901" in _records(database)) != failure
    assert "当季比分刷新" in summary


def _snapshot(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_second_tail_no_request_only_writes_job_summary(database, environment, tail, monkeypatch):
    events, _ = tail("morning")
    assert events == ["season-refresh", "technical"]
    before = _snapshot(database.parent), _snapshot(environment)
    guards = {}
    for name in ("shutil.copytree", "export_feeds", "_adopt"):
        guards[name] = Mock(side_effect=AssertionError(f"unexpected refresh {name}"))
        monkeypatch.setattr("zucai.season_refresh." + name, guards[name])

    events, summary = tail("afternoon", status=None)
    # The tail catches exceptions, so check the calls outside its error handler.
    for guard in guards.values():
        guard.assert_not_called()
    assert events == ["technical"]
    assert "请求 0" in summary and "今天已刷，跳过 1 季" in summary
    assert "跳过刷新检查点" in summary and "已发布" not in summary
    assert not (environment / "state/catalogue/afternoon").exists()
    assert before == (_snapshot(database.parent), _snapshot(environment))


def test_retry_and_unchanged_page_still_publish(database, environment, tail, monkeypatch):
    tail("failed", status=503)
    events, _ = tail("retry")
    assert events == ["season-refresh", "technical"]
    assert progress(environment)["41/2026"]["attempts"] == 2
    assert progress(environment)["41/2026"]["outcome"] == "saved"

    _tomorrow(monkeypatch)
    monkeypatch.setenv("ZUCAI_STATS_TAIL_STARTED", str(int(clock.CLOCK.timestamp())))
    events, summary = tail("tomorrow")
    assert events == ["season-refresh", "technical"]
    assert "请求 1" in summary and "未变 1 季" in summary
    row = progress(environment)["41/2026"]
    assert row["attempts"] == 1 and row["outcome"] == "unchanged"
    assert row["run_id"] == "tomorrow" and row == progress(database.parent)["41/2026"]
    folder = environment / "state/catalogue/tomorrow"
    assert (folder / "backfill.json").exists() and not (folder / "backfill").exists()


def test_history_waits_for_backfill_and_one_success_per_beijing_monday(tmp_path):
    _directory(tmp_path, ("41", "42", "144"))
    monday = datetime(2026, 11, 2, 12, tzinfo=UTC)
    before = monday - timedelta(seconds=1)
    result = preview(tmp_path, monday)
    assert set(result["refresh"]) == {"41/2026"}
    assert result["skipped"]["42/2026"] == "not_backfilled"
    assert "42/2026" in result["manual_request"]
    checkpoint = dict(
        version=1,
        completed={
            "early": _proof(tmp_path, "early", _page("144"), before - timedelta(days=2)),
            "late": _proof(tmp_path, "late", _page("42"), before),
        },
    )
    assert list(preview(tmp_path, before, checkpoint=checkpoint)["refresh"]) == ["41/2026"]
    assert list(preview(tmp_path, monday, checkpoint=checkpoint)["refresh"]) == [
        "41/2026",
        "144/2026",
        "42/2026",
    ]
    row = dict(
        checkpoint["completed"]["late"],
        outcome="unchanged",
        attempts=1,
        day=str(monday.date()),
        fetched_at_utc=monday.isoformat(),
    )

    def remaining(stamp):
        return preview(tmp_path, stamp, checkpoint=checkpoint, rows={"42/2026": row})["refresh"]

    assert "42/2026" not in remaining(monday + timedelta(hours=1))
    assert "42/2026" not in remaining(before + timedelta(days=7))
    assert "42/2026" in remaining(monday + timedelta(days=7))
    row["outcome"] = "failed"
    assert "42/2026" in remaining(monday)
    row["attempts"] = 3
    assert "42/2026" not in remaining(monday)


def test_history_has_no_automatic_first_download(database):
    _directory(database.parent, ("42", "144"))
    report = _run(database, "not-yet")
    assert report["skipped"]["not_backfilled"] == 2
    from zucai.season_refresh import _summary

    assert "还没补过，跳过 2 季" in _summary(report)


def test_weekly_overflow_yields_to_all_other_leagues():
    weekly = {f"{i}/2026": clock.CLOCK for i in range(200)}
    daily = [f"other{i}/2026" for i in range(28)]
    ready, skipped = _queue([*weekly, *daily], {}, DAY, weekly=weekly)
    assert set(ready[:28]) == set(daily)
    assert len(ready) == 220 and len(skipped) == 8
    assert skipped.keys() <= weekly.keys()
    assert set(skipped.values()) == {"limit"}


def test_unchanged_history_page_advances_the_week_without_a_new_original(database, monkeypatch):
    root = database.parent
    _directory(root, ("42",))
    page = _page("42")
    monday = datetime(2026, 11, 2, 12, tzinfo=UTC)
    proof = _proof(root, "saved", page, monday - timedelta(days=2))
    (root / CHECKPOINT).write_text(json.dumps(dict(version=1, completed={"a": proof})))
    monkeypatch.setattr(clock, "CLOCK", monday)
    assert _run(database, "same", page)["unchanged"] == 1
    assert progress(root)["42/2026"]["raw_path"] == proof["raw_path"]
    _tomorrow(monkeypatch)
    assert _run(database, "tuesday")["skipped"]["this_week"] == 1
    monkeypatch.setattr(clock, "CLOCK", monday + timedelta(days=7))
    assert _run(database, "next-week", page)["unchanged"] == 1
