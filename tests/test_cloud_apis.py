"""Real import/export pipeline over synthetic HTTP fixtures; never live credentials."""

import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import responses

from zucai.cloud_feeds import archive_info, export_feeds, main, restore_feeds
from zucai.db import get_engine, init_db

ROOT = Path(__file__).parents[1]
FIXTURES = ROOT / "data/fixtures/t14"
CLOCK = datetime(2026, 11, 2, 2, 40, tzinfo=UTC)


class FrozenTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return CLOCK.astimezone(tz) if tz else CLOCK.replace(tzinfo=None)


@pytest.fixture
def environment(tmp_path, monkeypatch):
    # Explicit fake credentials, with every HTTP call intercepted by responses.
    for key in ("FOOTBALL_DATA_ORG_TOKEN", "API_FOOTBALL_KEY"):
        monkeypatch.setenv(key, "offline-placeholder")
    for module in (
        "zucai.cloud_feeds",
        "zucai.sources.base",
        "zucai.sources.fdorg_command",
        "zucai.sources.football_data_org",
        "zucai.sources.api_football",
        "zucai.sources.apif_quota",
    ):
        monkeypatch.setattr(module + ".datetime", FrozenTime)
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    db = tmp_path / "seed/zucai.db"
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO teams VALUES (1,'Home','[]'),(2,'Away','[]')")
        con.execute(
            "INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES "
            "('jc:1','jc','Seed',1,2,'2026-10-01T12:00:00.000000Z','scheduled')"
        )
    # Most T14 scenarios exercise the other providers; FD is explicitly fresh.
    receipt = db.parent / "state/fd_collection.json"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(
        json.dumps(
            {
                "version": 1,
                "last_successful_run_started_utc": "2026-11-02T02:00:00+00:00",
            }
        )
    )
    archive = tmp_path / "archive"
    export_feeds(db, archive, CLOCK.date(), "seed")
    return archive


def forget_fd_success(archive):
    """Model an old archive with no persisted successful FD collection."""
    key = "state/fd_collection.json"
    (archive / key).unlink(missing_ok=True)
    path = archive / "feed_manifest.json"
    meta = json.loads(path.read_bytes())
    meta["files"].pop(key, None)
    path.write_text(json.dumps(meta))


def configure_fd(monkeypatch, tmp_path):
    from zucai import cloud_apis

    config = json.loads((ROOT / "data/football_data_co_uk/leagues.json").read_bytes())
    path = tmp_path / "leagues.json"
    path.write_text(json.dumps({k: config[k] for k in ("E0", "D2")}))
    monkeypatch.setattr(cloud_apis, "LEAGUES_PATH", path)


def run_apis(tmp_path, monkeypatch, archive, name, slot="early"):
    work = tmp_path / name
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("ZUCAI_DB", str(work / "data/zucai.db"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(work / "summary.md"))
    monkeypatch.setattr(
        sys, "argv", ["feeds", "apis", "--archive", str(archive), "--run-id", name, "--slot", slot]
    )
    main()
    return work


def archive_fd_stats(work, archive):
    """Complete the workflow's independent technical step before testing a weekly skip."""
    from test_stats_batch import Release
    from zucai.stats_batch import collect_batch
    from zucai.stats_schedule import plan

    with responses.RequestsMock() as http:
        report = collect_batch(
            work / "data/zucai.db",
            archive,
            plan("E0", "2026", "fd", CLOCK),
            release=Release(work.parent / "release"),
            run_id=work.name + "-fd",
            now=CLOCK,
            daily=True,
        )
        assert not http.calls and not report.get("archive_failed"), report
        assert report["fd_saved"]


def mock_apis(
    api,
    *,
    fd=False,
    fail_fdorg=False,
    rejected=False,
    remaining=None,
    apif_mode=None,
    paid=False,
    empty_fdorg=False,
    apif_days=3,
    ahead=(),
    fail_ahead=False,
):
    if fd:
        api.add(
            responses.GET,
            "https://www.football-data.co.uk/mmz4281/2627/E0.csv",
            body=(FIXTURES / "fd.csv").read_bytes(),
        )
    doc = json.loads((FIXTURES / "fdorg.json").read_bytes())
    if empty_fdorg:
        doc.update(resultSet={"count": 0}, matches=[])
    if rejected:
        doc["matches"][0]["score"]["fullTime"]["home"] = -1
    api.add(
        responses.GET,
        "https://api.football-data.org/v4/matches",
        status=403 if fail_fdorg else 200,
        json={"message": "denied"} if fail_fdorg else doc,
        match=[
            responses.matchers.query_param_matcher(
                {
                    "competitions": "PL,ELC,PD,SA,BL1,FL1,DED,PPL,BSA,CL",
                    "dateFrom": (CLOCK.date() - timedelta(days=3)).isoformat(),
                    "dateTo": (CLOCK.date() + timedelta(days=4)).isoformat(),
                }
            )
        ],
    )
    api.add(
        responses.GET,
        "https://api.football-data.org/v4/matches",
        status=403 if fail_fdorg or fail_ahead else 200,
        json={"message": "denied"}
        if fail_fdorg or fail_ahead
        else {"resultSet": {"count": len(ahead)}, "matches": list(ahead)},
        match=[
            responses.matchers.query_param_matcher(
                {
                    "competitions": "PL,ELC,PD,SA,BL1,FL1,DED,PPL,BSA,CL",
                    "dateFrom": (CLOCK.date() + timedelta(days=4)).isoformat(),
                    "dateTo": (CLOCK.date() + timedelta(days=13)).isoformat(),
                }
            )
        ],
    )
    for offset in range(apif_days):
        day = (CLOCK - timedelta(days=offset)).date().isoformat()
        doc = json.loads((FIXTURES / "apif.json").read_bytes())
        doc["parameters"]["date"] = day
        row = doc["response"][0]
        row["fixture"]["id"] += offset
        kickoff = datetime.fromisoformat(day + "T00:00:00+00:00")
        row["fixture"]["timestamp"] = int(kickoff.timestamp())
        row["fixture"]["date"] = kickoff.isoformat()
        if apif_mode == "unconfigured":
            row["league"]["id"] = 999999
        elif apif_mode:
            doc.update(results=0, response=[])
        if apif_mode in ("plan", "access"):
            errors = json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())[
                "errors"
            ]
            doc["errors"] = {apif_mode: errors[apif_mode]}
        if apif_mode == "malformed":
            doc["results"] = 1
        api.add(
            responses.GET,
            "https://v3.football.api-sports.io/fixtures",
            json=doc,
            status=401 if apif_mode == "http" else 200,
            headers={
                "x-ratelimit-requests-limit": "7500",
                "x-ratelimit-requests-remaining": str(7498 - offset),
            }
            if paid
            else {}
            if remaining is None
            else {"x-ratelimit-requests-remaining": str(remaining - offset)},
            match=[responses.matchers.query_param_matcher({"date": day})],
        )


def test_full_chain_restores_three_sources_closing_prices_and_reuses_quota(
    environment, tmp_path, monkeypatch
):
    forget_fd_success(environment)
    configure_fd(monkeypatch, tmp_path)
    manifest_path = environment / "feed_manifest.json"
    previous = json.loads(manifest_path.read_bytes())
    prior_sources = {
        source: {"status": "complete", "run_id": "previous-sync"} for source in ("jc", "sfc")
    }
    previous["collection"] = prior_sources
    manifest_path.write_text(json.dumps(previous))
    aliases_before = {p: p.read_bytes() for p in (ROOT / "data/team_aliases").glob("*.json")}
    with responses.RequestsMock() as api:
        mock_apis(api, fd=True)
        first = run_apis(tmp_path, monkeypatch, environment, "first")
    meta = archive_info(environment)
    assert meta["counts"]["matches"] == 6
    assert meta["counts"]["closing_odds"] == 1
    assert meta["collection_status"] == "complete"
    assert all(meta["collection"][key] == value for key, value in prior_sources.items())
    assert meta["collection"]["apif"]["run_id"] == "first"
    assert meta["collection"]["apif"]["requests"] == 3
    assert meta["collection"]["fdorg"]["requests"] == 2
    assert meta["collection"]["fd"]["inserted"] == 1
    assert meta["collection"]["fd"]["downloaded_files"] == 1
    assert "requests" not in meta["collection"]["fd"]
    quota = environment / "state/api_football_quota.json"
    assert json.loads(quota.read_bytes())["used"] == 3
    assert json.loads(quota.read_bytes())["remaining"] == 97
    assert (environment / "state/audit/fd_unmatched_teams.csv").is_file()
    assert (environment / "state/audit/fdorg_unmatched_teams.csv").is_file()
    assert (environment / "state/audit/apif_unmatched_teams.csv").is_file()
    assert (environment / "state/alias_candidates/fdorg.json").is_file()
    for label in ("fdorg", "apif", "97", "入库", "链接", "拒绝"):
        assert label in (first / "summary.md").read_text()
    archive_fd_stats(first, environment)
    with responses.RequestsMock() as api:
        mock_apis(api)
        second = run_apis(tmp_path, monkeypatch, environment, "second", slot="late")
    assert json.loads(quota.read_bytes())["used"] == 6
    assert json.loads(quota.read_bytes())["remaining"] == 94
    assert archive_info(environment)["collection"]["fd"]["status"] == "skipped"
    restored = tmp_path / "restored/data/zucai.db"
    restore_feeds(environment, restored)
    with sqlite3.connect(restored) as a, sqlite3.connect(second / "data/zucai.db") as b:
        for table in ("teams", "matches", "results", "odds", "closing_odds"):
            assert (
                a.execute(f"SELECT * FROM {table} ORDER BY 1,2").fetchall()
                == b.execute(f"SELECT * FROM {table} ORDER BY 1,2").fetchall()
            )
    assert {p: p.read_bytes() for p in aliases_before} == aliases_before


@pytest.mark.parametrize("failure", ["http", "rows"])
def test_source_failure_or_rejected_rows_marks_partial_but_keeps_other_sources(
    environment, tmp_path, monkeypatch, failure
):
    with responses.RequestsMock() as api:
        mock_apis(api, fail_fdorg=failure == "http", rejected=failure == "rows")
        run_apis(tmp_path, monkeypatch, environment, "partial", slot="late")
    meta = archive_info(environment)
    assert meta["collection_status"] == "partial"
    assert meta["collection"]["fdorg"]["status"] == "partial"
    assert meta["sources"]["apif"]["counts"]["results"] == 3
    assert json.loads((environment / "state/api_football_quota.json").read_bytes())["used"] == 3
    if failure == "rows":
        assert "state/audit/fdorg_rejected_rows.csv" in meta["files"]
    else:
        assert "403" in str(meta["collection"]["fdorg"]["errors"])


@pytest.mark.parametrize(
    ("instant", "slot", "expected"),
    [
        ("2026-11-02T02:40:00+00:00", "early", True),
        ("2026-11-02T09:40:00+00:00", "late", True),
        ("2026-11-01T02:40:00+00:00", "early", True),
        ("2026-11-03T02:40:00+00:00", "early", True),
        ("2026-11-02T02:40:00+08:00", "early", True),
    ],
)
def test_fd_without_success_evidence_is_due_in_any_slot(instant, slot, expected):
    from zucai.cloud_apis import fd_due

    assert fd_due(datetime.fromisoformat(instant), slot) is expected


def test_candidates_keep_evidence_across_runs_without_activating_aliases(
    environment, tmp_path, monkeypatch
):
    from zucai.cloud_feeds import digest

    payload = environment / "state/matches.jsonl"
    row = json.loads(payload.read_text())
    row[2] = "英超"
    row[5] = "2026-11-01T18:00:00.000000Z"
    payload.write_text(json.dumps(row) + "\n")
    meta = json.loads((environment / "feed_manifest.json").read_bytes())
    # A genuine pre-T14 archive has no per-source inventory.
    meta["version"] = 1
    meta.pop("sources")
    meta["files"]["state/matches.jsonl"] = digest(payload)
    (environment / "feed_manifest.json").write_text(json.dumps(meta))
    for number in range(2):
        with responses.RequestsMock() as api:
            mock_apis(api)
            run_apis(tmp_path, monkeypatch, environment, f"candidates-{number}", slot="late")
        candidates = json.loads((environment / "state/alias_candidates/fdorg.json").read_bytes())
        assert candidates["英超"]["90001"]["canonical"] == "Home"
        assert candidates["英超"]["90001"]["status"] == "auto_verified"
        evidence = candidates["英超"]["90001"]["evidence"]
        assert evidence[0]["jc_id"] == "jc:1"
        assert evidence[0]["fdorg_id"] == "fdorg:990001"
        assert len(evidence[0]["raw_sha256"]) == 64
        # Candidate never becomes active for the next import: JC is still not linked.
        with sqlite3.connect(tmp_path / f"candidates-{number}/data/zucai.db") as db:
            assert db.execute(
                "SELECT counterpart_id FROM matches WHERE match_id='jc:1'"
            ).fetchone() == (None,)
    assert len(evidence) == 2


def test_quota_reserve_survives_next_run_without_extra_requests(environment, tmp_path, monkeypatch):
    from zucai.cloud_feeds import digest

    quota = environment / "state/api_football_quota.json"
    quota.write_text(json.dumps(dict(date_utc="2026-11-02", used=89, remaining=11)))
    meta = json.loads((environment / "feed_manifest.json").read_bytes())
    meta["files"]["state/api_football_quota.json"] = digest(quota)
    (environment / "feed_manifest.json").write_text(json.dumps(meta))
    for index in range(2):
        with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
            mock_apis(api, remaining=10)
            run_apis(tmp_path, monkeypatch, environment, f"quota-{index}", slot="late")
        meta = archive_info(environment)
        assert meta["collection_status"] == "partial"
        assert meta["collection"]["apif"]["requests"] == (1 if index == 0 else 0)
        assert meta["collection"]["apif"]["remaining_quota"] == 10
        assert json.loads(quota.read_bytes())["used"] == 90


def test_fd_current_seasons_skip_unverified_leagues():
    from zucai.cloud_apis import fd_scopes

    config = json.loads((ROOT / "data/football_data_co_uk/leagues.json").read_bytes())
    config = {key: config[key] for key in ("E0", "JPN", "D2")}
    assert dict(fd_scopes(datetime(2026, 1, 5).date(), config)) == {
        "E0": {"div": "E0", "seasons": ["2526"]},
        "JPN": {"country": "JPN", "from_season": 2026, "to_season": 2026},
    }
    assert dict(fd_scopes(datetime(2026, 11, 2).date(), config))["E0"]["seasons"] == ["2627"]


def test_api_mode_preserves_official_watermark(environment, tmp_path, monkeypatch):
    path = environment / "feed_manifest.json"
    meta = json.loads(path.read_bytes())
    meta["through_beijing"] = "2026-10-01"
    path.write_text(json.dumps(meta))
    with responses.RequestsMock() as api:
        mock_apis(api)
        run_apis(tmp_path, monkeypatch, environment, "watermark", slot="late")
    assert archive_info(environment)["through_beijing"] == "2026-10-01"


def test_empty_credentials_fail_partially_without_using_runtime_secrets(
    environment, tmp_path, monkeypatch
):
    monkeypatch.delenv("FOOTBALL_DATA_ORG_TOKEN")
    monkeypatch.delenv("API_FOOTBALL_KEY")
    run_apis(tmp_path, monkeypatch, environment, "no-credentials", slot="late")
    meta = archive_info(environment)
    assert meta["collection_status"] == "partial"
    assert meta["collection"]["fdorg"]["requests"] == 0
    assert meta["collection"]["apif"]["requests"] == 0


def test_bad_quota_is_partial_and_does_not_discard_fdorg_results(
    environment, tmp_path, monkeypatch
):
    from zucai.cloud_feeds import digest

    quota = environment / "state/api_football_quota.json"
    quota.write_text("damaged")
    meta = json.loads((environment / "feed_manifest.json").read_bytes())
    meta["files"]["state/api_football_quota.json"] = digest(quota)
    (environment / "feed_manifest.json").write_text(json.dumps(meta))
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        mock_apis(api)
        run_apis(tmp_path, monkeypatch, environment, "bad-quota", slot="late")
    meta = archive_info(environment)
    assert meta["collection_status"] == "partial"
    assert meta["collection"]["fdorg"]["inserted"] == 1
    assert meta["collection"]["apif"]["requests"] == 0
    assert quota.read_text() == "damaged"


def test_apif_candidates_use_restored_jc_and_remain_outside_formal_aliases(
    environment, tmp_path, monkeypatch
):
    from zucai.cloud_feeds import digest

    payload = environment / "state/matches.jsonl"
    row = json.loads(payload.read_text())
    row[2], row[5] = "日职", "2026-11-01T00:00:00.000000Z"
    payload.write_text(json.dumps(row) + "\n")
    meta = json.loads((environment / "feed_manifest.json").read_bytes())
    meta["version"] = 1
    meta.pop("sources")
    meta["files"]["state/matches.jsonl"] = digest(payload)
    (environment / "feed_manifest.json").write_text(json.dumps(meta))
    with responses.RequestsMock() as api:
        mock_apis(api)
        run_apis(tmp_path, monkeypatch, environment, "apif-aliases", slot="late")
    candidates = json.loads((environment / "state/alias_candidates/apif.json").read_bytes())
    assert candidates["日职"]["551"]["canonical"] == "Home"
    evidence = candidates["日职"]["551"]["evidence"][0]
    assert evidence["counterpart_id"] == "jc:1"
    assert evidence["apif_id"] == "apif:9902"
    assert len(evidence["raw_sha256"]) == 64


def test_later_fdorg_window_failure_preserves_first_window_and_other_sources(
    environment, tmp_path, monkeypatch
):
    work = tmp_path / "windows"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("ZUCAI_DB", str(work / "data/zucai.db"))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "feeds",
            "apis",
            "--archive",
            str(environment),
            "--days",
            "7",
            "--slot",
            "late",
            "--run-id",
            "windows",
        ],
    )
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        mock_apis(api, apif_days=7)
        for start, end, fail in [
            ("2026-10-26", "2026-11-05", False),
            ("2026-11-05", "2026-11-10", True),
            ("2026-11-10", "2026-11-15", False),
        ]:
            doc = (
                {"message": "denied"}
                if fail
                else json.loads((FIXTURES / "fdorg.json").read_bytes())
            )
            api.add(
                responses.GET,
                "https://api.football-data.org/v4/matches",
                json=doc,
                status=403 if fail else 200,
                match=[
                    responses.matchers.query_param_matcher(
                        {
                            "competitions": "PL,ELC,PD,SA,BL1,FL1,DED,PPL,BSA,CL",
                            "dateFrom": start,
                            "dateTo": end,
                        }
                    )
                ],
            )
        main()
        requested_dates = [
            call.request.url.rsplit("?date=", 1)[-1]
            for call in api.calls
            if "/fixtures?" in call.request.url
        ]
    meta = archive_info(environment)
    assert meta["collection_status"] == "partial"
    assert meta["collection"]["fdorg"]["inserted"] == 1
    assert meta["collection"]["fdorg"]["requests"] == 3
    assert meta["sources"]["fdorg"]["counts"]["results"] == 1
    assert meta["sources"]["apif"]["counts"]["results"] == 7
    assert meta["collection"]["apif"]["requests"] == 7
    assert requested_dates == [
        (CLOCK.date() - timedelta(days=offset)).isoformat() for offset in range(7)
    ]


def test_restored_api_archive_is_readable_by_four_source_training(
    environment, tmp_path, monkeypatch
):
    from zucai.db import session_scope
    from zucai.predict.backtest import read_history

    forget_fd_success(environment)
    configure_fd(monkeypatch, tmp_path)
    with responses.RequestsMock() as api:
        mock_apis(api, fd=True)
        run_apis(tmp_path, monkeypatch, environment, "training")
    restored = tmp_path / "training-restored/data/zucai.db"
    restore_feeds(environment, restored)
    engine = get_engine(restored)
    try:
        with session_scope(engine) as session:
            history = read_history(session, league="英超", source="jc,fd,fdorg,apif")
        assert set(history.source) == {"fd", "fdorg"}
        assert len(history) == 2
        assert set(history.attrs["sources"]) == {"jc", "fd", "fdorg", "apif"}
    finally:
        engine.dispose()


@pytest.mark.parametrize("kind", ["unset", "empty", "invalid"])
def test_fdorg_credential_reason_is_bounded(environment, tmp_path, monkeypatch, kind, caplog):
    from uuid import uuid4

    if kind == "unset":
        monkeypatch.delenv("FOOTBALL_DATA_ORG_TOKEN")
    else:
        monkeypatch.setenv(
            "FOOTBALL_DATA_ORG_TOKEN", "" if kind == "empty" else uuid4().hex + "\u4e2d"
        )
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        mock_apis(api)
        work = run_apis(tmp_path, monkeypatch, environment, "credentials-" + kind, slot="late")
    report = archive_info(environment)["collection"]["fdorg"]
    reason = "环境凭据含非法字符" if kind == "invalid" else "环境凭据变量未设置/为空"
    assert report["errors"] == [f"{day}: {reason}" for day in ("2026-10-30", "2026-11-06")]
    assert report["requests"] == 0
    assert reason in (work / "summary.md").read_text()
    assert reason in caplog.text


@pytest.mark.parametrize("mode", ["empty", "unconfigured", "plan", "access", "malformed", "http"])
def test_apif_date_empty_or_local_validation_summary(environment, tmp_path, monkeypatch, mode):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        mock_apis(api, apif_mode=mode)
        work = run_apis(tmp_path, monkeypatch, environment, "date-" + mode, slot="late")
    report = archive_info(environment)["collection"]["apif"]
    assert report["requests"] == 3
    assert report["inserted"] == 0
    if mode in ("empty", "unconfigured"):
        assert report["status"] == "complete"
        assert report["errors"] == []
    else:
        reason = (
            "API-Football API 错误：errors."
            + mode
            + ": "
            + json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())["errors"][mode]
            if mode in ("plan", "access")
            else "API-Football fixtures 结构或 results 不符"
        )
        if mode == "http":
            reason = "HTTP 401"
        assert report["status"] == "partial"
        assert all(reason in error for error in report["errors"])
        summary = (work / "summary.md").read_text()
        assert reason in summary
        assert "offline-placeholder" not in summary


def test_transport_and_untrusted_value_errors_never_disclose_details():
    import requests

    from zucai.cloud_apis import failure_reason

    for error in (
        requests.ConnectionError,
        requests.Timeout,
        requests.HTTPError,
        requests.exceptions.JSONDecodeError,
    ):
        exc = (
            error("private HTTP 401 配额", "response body", 0)
            if error is requests.exceptions.JSONDecodeError
            else error("private HTTP 401 配额 https://example.invalid/private")
        )
        assert failure_reason(exc) == "网络请求失败"
    assert failure_reason(ValueError("private HTTP 401")) == "响应、配置或导入校验失败 (ValueError)"


def test_trusted_local_validation_summary_is_limited_to_80_characters():
    from zucai.cloud_apis import failure_reason
    from zucai.sources.api_common import LocalValidationError

    assert failure_reason(LocalValidationError("校验失败" * 30)) == ("校验失败" * 30)[:80]


def test_paid_daily_three_dates_plus_one_verified_free_status(environment, tmp_path, monkeypatch):
    cases = json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())
    state = {
        **cases["paid"],
        "date_utc": "2026-11-02",
        "status_free": True,
        "status_checked_utc": "2026-11-02T02:00:00Z",
        "status_evidence": ["a" * 64, "b" * 64],
    }
    quota_path = environment / "state/api_football_quota.json"
    quota_path.write_text(json.dumps(state))
    manifest_path = environment / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    from zucai.cloud_feeds import digest

    manifest["files"]["state/api_football_quota.json"] = digest(quota_path)
    manifest_path.write_text(json.dumps(manifest))
    with responses.RequestsMock() as api:
        api.get(
            "https://v3.football.api-sports.io/status",
            json=cases["status"],
            headers=cases["paid_headers"],
        )
        mock_apis(api, paid=True)
        work = run_apis(tmp_path, monkeypatch, environment, "paid-status", slot="late")
        assert sum("/fixtures?" in call.request.url for call in api.calls) == 3
        assert sum("/status" in call.request.url for call in api.calls) == 1
    report = archive_info(environment)["collection"]["apif"]
    assert report["status"] == "complete" and report["requests"] == 3
    assert report["status_requests"] == 1 and report["plan"] == "Pro"
    assert report["limit_day"] == 7500 and not report["quota_fallback"]
    summary = (work / "summary.md").read_text()
    assert "7500" in summary and "Pro" in summary
