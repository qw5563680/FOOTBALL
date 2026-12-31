"""Synthetic frozen archive only: rendering must never rescore or train."""

import hashlib
import json
import time
from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import responses

from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db
from zucai.forecast_archive import publish_forecasts
from zucai.report.render import write_report

FIXTURES = Path(__file__).parents[1] / "data/fixtures/t25"
NOW = datetime(2026, 11, 3, 10, tzinfo=UTC)
WATCHDOG_RUNS = json.loads((FIXTURES.parent / "t101/watchdog_runs.json").read_bytes())
WATCHDOG_LIST = (
    "https://api.github.com/repos/example/football/actions/workflows/football-watchdog.yml/runs"
)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def install_scoreboard(archive, fixture="summary.json", *, scored_fixture="scored.jsonl"):
    board = archive / "scoreboard"
    board.mkdir(exist_ok=True)
    summary = json.loads((FIXTURES / fixture).read_bytes())
    for name in ("scored.jsonl", "ledger.jsonl"):
        source = scored_fixture if name == "scored.jsonl" else name
        (board / name).write_bytes((FIXTURES / source).read_bytes())
    (board / "scoreboard.md").write_text("非购买建议 · BET 禁用\n离线合成记分板。\n")
    summary["files"] = {
        name: hashlib.sha256((board / name).read_bytes()).hexdigest()
        for name in ("scored.jsonl", "ledger.jsonl", "scoreboard.md")
    }
    (board / "summary.json").write_text(json.dumps(summary, ensure_ascii=False))


def add_forecasts(archive, stage, run_id, generated, *, empty=False, failed=None):
    batch = json.loads((FIXTURES / "forecast.json").read_bytes())
    batch["generated_utc"] = batch["as_of_utc"] = generated
    model_path = f"models/{run_id}/测试联赛.pkl"
    train_path = f"models/{run_id}/测试联赛.train.json"
    (stage / model_path).parent.mkdir(parents=True)
    (stage / model_path).write_bytes(b"t25-offline-model")
    (stage / train_path).write_text("{}")
    failures = {}
    for league, reason in (failed or {}).items():
        path = f"models/{run_id}/{league}.train.json"
        result = {"status": "failed", "training_json_path": path, "reason": reason}
        (stage / path).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        failures[league] = result
    forecasts = {}
    for day in ("2026-11-03", "2026-11-04"):
        frozen = deepcopy(batch)
        frozen["batch_id"] = f"{run_id}-{day}"
        frozen["input"]["kickoff_date_beijing"] = day
        if empty or day == "2026-11-04":
            frozen["predictions"] = []
        directory = f"forecasts/{day}/{run_id}"
        write_report(frozen, stage / directory)
        forecasts[day] = {
            "path": directory,
            "batch_id": frozen["batch_id"],
            "generated_utc": generated,
        }
    publish_forecasts(
        archive,
        stage,
        {
            "run_id": run_id,
            "generated_utc": generated,
            "database_sha256": "b" * 64,
            "leagues": {
                "测试联赛": {
                    "status": "trained",
                    "model_path": model_path,
                    "training_json_path": train_path,
                    "sha256": batch["models"][0]["model_version"],
                    "training_database_sha256": "b" * 64,
                },
                **failures,
            },
            "forecasts": forecasts,
        },
    )

    from forecast_publication_support import confirm_fixture

    confirm_fixture(archive)


@pytest.fixture
def digest_archive(tmp_path, monkeypatch):
    # These are presentation-only score/ledger fixtures with no source forecast.
    # Publication selection is exercised end to end in test_forecast_publication;
    # keep this fixture focused on verbatim rendering of supplied eligible evidence.
    from zucai.scoreboard import paper, score

    monkeypatch.setattr(
        score, "published_score_keys", lambda rows, *_: {r["record_id"] for r in rows}
    )
    monkeypatch.setattr(
        paper,
        "publication_view",
        lambda _f, _r, ledger, _at: (ledger, {"filtered_in_memory": False}),
    )
    archive = tmp_path / "archive"
    database = tmp_path / "empty.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    collection = json.loads((FIXTURES / "collection.json").read_bytes())
    export_feeds(database, archive, date(2026, 11, 3), "fixture", collection=collection)
    # Freeze wall-clock-independent feed metadata as part of the synthetic fixture.
    path = archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["created_utc"] = "2026-11-03T09:40:00+00:00"
    path.write_text(json.dumps(manifest, ensure_ascii=False))
    add_forecasts(archive, tmp_path / "stage", "digest-late", "2026-11-03T09:45:00+00:00")
    install_scoreboard(archive)
    return archive


@pytest.mark.parametrize("scenario", ["partial", "gates", "empty"])
def test_expected_markdown_and_inputs_unchanged(digest_archive, tmp_path, scenario):
    from zucai.daily_digest import generate

    archive = digest_archive
    if scenario == "gates":
        install_scoreboard(archive, "summary_gates.json")
    elif scenario == "empty":
        add_forecasts(
            archive, tmp_path / "empty-stage", "empty", "2026-11-03T09:55:00+00:00", empty=True
        )
    before = snapshot(archive)
    output = tmp_path / "daily"
    path = generate(archive, output, now=NOW, run_id="offline-1")
    assert path.name == "2026-11-03.md"
    assert path.read_text() == (FIXTURES / f"expected_{scenario}.md").read_text()
    assert (output / "latest.md").read_bytes() == path.read_bytes()
    assert snapshot(archive) == before
    assert path.read_text().splitlines()[0] == "非购买建议 · BET 禁用"
    assert "建议购买" not in path.read_text() and "推荐" not in path.read_text()
    assert "由当日 1 场逐场评分平均，非记分板原字段" in path.read_text()


@pytest.mark.parametrize(
    ("run_id", "at", "shown"),
    [
        ("failed-run", NOW, True),
        ("digest-late", NOW, False),
        ("failed-run", datetime(2026, 11, 3, 9, 46, tzinfo=UTC), False),
    ],
)
def test_top_warning_uses_only_this_visible_run(digest_archive, tmp_path, run_id, at, shown):
    from zucai.daily_digest import generate

    archive = digest_archive
    add_forecasts(
        archive,
        tmp_path / "failed-stage",
        "failed-run",
        "2026-11-03T09:50:00+00:00",
        failed={
            "欧战": "ValueError: 同联赛三小时内存在跨来源重复\n诊断第二行",
            "荷甲": "历史样本不足",
        },
    )
    before = snapshot(archive)
    text = generate(archive, tmp_path / "daily", now=at, run_id=run_id).read_text()
    header = text.split("## ", 1)[0]
    warnings = [line for line in header.splitlines() if line.startswith("模型训练失败：")]
    assert warnings == (
        ["模型训练失败：欧战（ValueError: 同联赛三小时内存在跨来源重复）、荷甲（历史样本不足）"]
        if shown
        else []
    )
    assert "诊断第二行" not in text
    assert snapshot(archive) == before


@pytest.mark.parametrize(
    ("expires", "observed", "expected"),
    [
        (
            "2026-11-09T16:30:00+00:00",
            "2026-11-02T08:00:00+00:00",
            "接口订阅还有 6 天到期（到期日 2026-11-10）",
        ),
        ("2026-11-11T10:00:00+00:00", "2026-11-02T08:00:00+00:00", None),
        ("2026-11-10T10:00:00+00:00", "2026-11-02T08:00:00+00:00", None),
        (
            "2026-11-03T09:59:59+00:00",
            "2026-11-02T08:00:00+00:00",
            "接口订阅已到期",
        ),
        (
            "2026-11-03T10:00:00+00:00",
            "2026-11-02T08:00:00+00:00",
            "接口订阅已到期",
        ),
        ("2026-11-09T00:00:00+00:00", "2026-11-03T10:01:00+00:00", None),
        ("2026-11-09T00:00:00+00:00", None, None),
        ("offline-secret", "2026-11-02T08:00:00+00:00", None),
    ],
)
def test_apif_subscription_warning_uses_archive_and_beijing_date(
    digest_archive, tmp_path, expires, observed, expected
):
    from zucai.daily_digest import generate

    path = digest_archive / "state/api_football_quota.json"
    path.write_text(
        json.dumps(
            dict(
                date_utc="2026-11-02",
                used=100,
                remaining=7400,
                limit_day=7500,
                subscription_expires_utc=expires,
                subscription_observed_utc=observed,
            )
        )
    )
    manifest_path = digest_archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"]["state/api_football_quota.json"] = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False))

    text = generate(digest_archive, tmp_path / "daily", now=NOW, run_id="current").read_text()
    header = text.split("## ", 1)[0]
    lines = [line for line in header.splitlines() if line.startswith("接口订阅")]
    assert lines == ([expected] if expected else [])
    assert "offline-secret" not in text


@pytest.mark.parametrize(
    ("record_run", "observed", "events", "expected"),
    [
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {
                "quota_limit_drop": {"previous": 7500, "current": 100},
                "quota_blocked": {"used": 610, "limit_day": 100},
            },
            [
                "接口每日额度由 7,500 变为 100",
                "接口数据本班没有采集：额度不足（已用 610，上限 100）",
            ],
        ),
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {"quota_limit_drop": {"previous": 7500, "current": 100}},
            ["接口每日额度由 7,500 变为 100"],
        ),
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {"quota_blocked": {"used": 610, "limit_day": 100}},
            ["接口数据本班没有采集：额度不足（已用 610，上限 100）"],
        ),
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {"requests": 1, "quota_blocked": {"used": 610, "limit_day": 100}},
            ["接口数据本班未采集完整：额度不足（已用 610，上限 100）"],
        ),
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {"quota_blocked": {"used": 610, "limit_day": 100, "partial": True}},
            ["接口数据本班未采集完整：额度不足（已用 610，上限 100）"],
        ),
        (
            "fixture-1",
            "2026-11-03T09:45:00+00:00",
            {"quota_blocked": {"used": 610, "limit_day": 100}},
            [],
        ),
        (
            "fixture-2",
            "2026-11-03T10:01:00+00:00",
            {"quota_limit_drop": {"previous": 7500, "current": 100}},
            [],
        ),
        (
            "fixture-2",
            "2026-11-03T09:45:00+00:00",
            {
                "quota_limit_drop": {"previous": 100, "current": 7500},
                "quota_blocked": {"used": True, "limit_day": 100},
            },
            [],
        ),
        ("fixture-2", "2026-11-03T09:45:00+00:00", {}, []),
    ],
)
def test_apif_quota_warnings_use_only_this_visible_collection_run(
    digest_archive, tmp_path, record_run, observed, events, expected
):
    from zucai.daily_digest import generate

    path = digest_archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["collection"]["apif"].update(
        run_id=record_run,
        observed_utc=observed,
        status="partial",
        errors=["2026-11-03: 配额不足或配额状态无效"],
        requests=0,
        remaining_quota=0,
        limit_day=100,
    )
    manifest["collection"]["apif"].update(events)
    path.write_text(json.dumps(manifest, ensure_ascii=False))

    text = generate(digest_archive, tmp_path / "daily", now=NOW, run_id="fixture-2").read_text()
    header = text.split("## ", 1)[0]
    lines = [line for line in header.splitlines() if line.startswith(("接口每日", "接口数据本班"))]
    assert lines == expected


def test_cup_and_apif_notices_share_the_digest_header(digest_archive, tmp_path):
    from zucai.daily_digest import generate
    from zucai.digest_notify import _report_header
    from zucai.forecast_archive import LATEST

    feed_path = digest_archive / "feed_manifest.json"
    feed = json.loads(feed_path.read_bytes())
    feed["collection"]["apif"].update(
        run_id="digest-late",
        observed_utc="2026-11-03T09:45:00+00:00",
        quota_limit_drop={"previous": 7500, "current": 100},
    )
    feed_path.write_text(json.dumps(feed, ensure_ascii=False))

    forecasts_path = digest_archive / "forecast_manifest.json"
    forecasts = json.loads(forecasts_path.read_bytes())
    model = forecasts["runs"]["digest-late"]["leagues"]["测试联赛"]
    model["cup_training_selection"] = {"excluded_teams": ["未纳入队"]}
    latest_path = digest_archive / LATEST
    latest = json.loads(latest_path.read_bytes())
    latest["models"]["测试联赛"] = model
    latest_path.write_text(json.dumps(latest, ensure_ascii=False))
    forecasts["files"][LATEST] = hashlib.sha256(latest_path.read_bytes()).hexdigest()
    forecasts_path.write_text(json.dumps(forecasts, ensure_ascii=False))

    before = snapshot(digest_archive)
    text = generate(digest_archive, tmp_path / "daily", now=NOW, run_id="digest-late").read_text()
    notices = (
        "接口每日额度由 7,500 变为 100\n\n"
        "杯赛模型池有球队暂未纳入：测试联赛 1 支（与入选球队没有交手记录）"
    )
    assert notices in _report_header(text)
    assert snapshot(digest_archive) == before


@pytest.mark.parametrize("has_yesterday", [True, False])
def test_daily_mean_uses_only_frozen_active_yesterday_values(
    digest_archive, tmp_path, has_yesterday
):
    from zucai.daily_digest import generate

    # Scores intentionally differ from probabilities: recomputing the loss must fail this test.
    rows = [json.loads(line) for line in (FIXTURES / "scored_daily.jsonl").read_text().splitlines()]
    install_scoreboard(digest_archive, scored_fixture="scored_daily.jsonl")
    summary_path = digest_archive / "scoreboard/summary.json"
    summary = json.loads(summary_path.read_bytes())
    summary["audit"]["active_keys"] = [row["record_id"] for row in rows[:4]]
    if not has_yesterday:
        summary["audit"]["active_keys"] = [row["record_id"] for row in rows[2:4]]
    summary_path.write_text(json.dumps(summary))
    before = snapshot(digest_archive)
    text = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    assert snapshot(digest_archive) == before
    assert "累计样本：37；累计 LogLoss：0.9786；累计 Brier：0.6123" in text
    if has_yesterday:
        for key, label in (("log_loss", "LogLoss"), ("brier", "Brier")):
            expected = sum(row["model"][key] for row in rows[:2]) / 2
            assert f"当日 {label}：{expected:.4f}" in text
            for row in rows[:2]:
                assert f"{row['model'][key]}" in text  # Preserve the unrounded individual values.
        assert "由当日 2 场逐场评分平均，非记分板原字段" in text
        assert "daily-first" in text and "daily-last" in text
    else:
        assert "昨日无已结算场次" in text
        assert "当日 LogLoss：" not in text and "当日 Brier：" not in text
    assert not any(row["record_id"] in text for row in rows[2:])


def test_corruption_fails_before_replacing_digest(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    output = tmp_path / "daily"
    path = generate(digest_archive, output, now=NOW)
    before = snapshot(output)
    ledger = digest_archive / "scoreboard/ledger.jsonl"
    ledger.write_bytes(ledger.read_bytes() + b"{}\n")
    with pytest.raises(ValueError, match="SHA256"):
        generate(digest_archive, output, now=NOW)
    assert path.exists() and snapshot(output) == before


def test_output_cannot_overwrite_archive_inputs(digest_archive):
    from zucai.daily_digest import generate

    with pytest.raises(ValueError, match="daily"):
        generate(digest_archive, digest_archive / "scoreboard", now=NOW)


def test_unknown_collection_is_not_complete(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    path = digest_archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["collection"] = {}
    manifest["collection_status"] = "complete"
    path.write_text(json.dumps(manifest))
    output = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    assert (
        "竞彩 jc=未记录 / football-data 英国站 fd=未记录 / "
        "football-data.org fdorg=未记录 / API-Football apif=未记录" in output
    )
    assert "配额剩余：未记录" in output


@pytest.mark.parametrize(
    ("release_usage", "expected"),
    [
        ({"tag": "stats-raw-202611-2", "used": 808}, "`stats-raw-202611-2` 已用 808 / 1000。"),
        ({"tag": "stats-raw-202611", "used": 0}, "`stats-raw-202611` 已用 0 / 1000。"),
        (None, "缺失。"),
        ({"tag": "stats-raw-202611", "used": True}, "缺失。"),
        ({"tag": "stats-raw-202611-1", "used": 2}, "缺失。"),
        ({"tag": "stats-raw-202611-2", "used": 1001}, "缺失。"),
    ],
)
def test_digest_reports_recorded_release_usage_after_apif_quota(
    digest_archive, tmp_path, release_usage, expected
):
    from zucai.daily_digest import generate

    manifest_path = digest_archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["collection"]["stats"] = (
        {"release_usage": release_usage} if release_usage is not None else {}
    )
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False))
    before = snapshot(digest_archive)
    output = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    lines = output.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("- apif 配额剩余："))
    assert lines[index + 1] == f"- 技术附件库：{expected}"
    assert snapshot(digest_archive) == before


@pytest.mark.parametrize(
    "source, expected",
    [
        ("schedule", "自动保险检查：北京时间 2026-11-03 18:05:00，GitHub 定时触发。"),
        ("alarm", "自动保险检查：北京时间 2026-11-03 18:35:00，采集机闹钟触发。"),
        ("manual", "自动保险检查：北京时间 2026-11-03 18:36:00，手动触发。"),
        (None, "本档自动保险检查没有运行。"),
    ],
)
@responses.activate
def test_digest_reports_latest_watchdog_run_in_current_slot(
    digest_archive, tmp_path, source, expected
):
    from zucai.daily_digest import generate

    candidates = [
        dict(WATCHDOG_RUNS["manual"], id=104, created_at="2026-11-03T09:29:59Z"),
        dict(WATCHDOG_RUNS["manual"], id=105, created_at="2026-11-03T10:40:01Z"),
        dict(WATCHDOG_RUNS["manual"], id=106, created_at="2026-11-02T10:35:00Z"),
        dict(WATCHDOG_RUNS["manual"], id=107, head_branch="other"),
    ]
    if source in {"alarm", "manual"}:
        candidates.append(WATCHDOG_RUNS["schedule"])
    if source == "manual":
        candidates.append(WATCHDOG_RUNS["alarm"])
    if source:
        candidates.append(WATCHDOG_RUNS[source])
    responses.get(
        WATCHDOG_LIST,
        json={"total_count": len(candidates), "workflow_runs": candidates},
        match=[
            responses.matchers.query_param_matcher(
                {
                    "branch": "main",
                    "created": "2026-11-03T09:30:00Z..2026-11-03T10:40:00Z",
                    "per_page": "100",
                }
            )
        ],
    )
    out = tmp_path / "daily"
    markdown = generate(
        digest_archive,
        out,
        now=NOW.replace(minute=40),
        repository="example/football",
        watchdog_token="offline-token",
    ).read_text()
    assert expected in markdown.split("## 竞彩销售日", 1)[0].splitlines()
    assert len(responses.calls) == 1
    assert responses.calls[0].request.headers["Authorization"] == "Bearer offline-token"
    if source:
        receipt = json.loads((out / "2026-11-03/local.json").read_text())
        assert receipt["inputs"]["watchdog"]["run_id"] == WATCHDOG_RUNS[source]["id"]
        assert "offline-token" not in json.dumps(receipt)


@pytest.mark.parametrize("failure", ["unauthorized", "limit", "timeout", "malformed", "incomplete"])
@responses.activate
def test_watchdog_read_failure_still_renders_frozen_digest(
    digest_archive, tmp_path, monkeypatch, failure
):
    import requests

    from zucai.daily_digest import generate

    epoch = int(time.time())
    monkeypatch.setenv("ZUCAI_GITHUB_DEADLINE", str(epoch + 300))
    monkeypatch.setattr(time, "sleep", lambda _: pytest.fail("watchdog read waited for quota"))
    if failure == "unauthorized":
        responses.get(WATCHDOG_LIST, status=401, json={"message": "offline-token"})
    elif failure == "limit":
        responses.get(WATCHDOG_LIST, status=429, headers={"Retry-After": "30"})
    elif failure == "timeout":
        responses.get(WATCHDOG_LIST, body=requests.Timeout("offline-token"))
    elif failure == "malformed":
        responses.get(WATCHDOG_LIST, json={"total_count": 1, "workflow_runs": [{}]})
    else:
        responses.get(WATCHDOG_LIST, json={"total_count": 101, "workflow_runs": []})
    markdown = generate(
        digest_archive,
        tmp_path / "daily",
        now=NOW,
        repository="example/football",
        watchdog_token="offline-token",
    ).read_text()
    assert "自动保险检查：未能读取 Actions 运行记录。" in markdown
    assert "本档自动保险检查没有运行" not in markdown
    assert "offline-token" not in markdown
    assert "## 今日与明日预测" in markdown
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    "clock, slot_start",
    [("02:40", "02:30"), ("07:40", "07:30"), ("09:40", "09:30"), ("16:00", None)],
)
@responses.activate
def test_watchdog_slot_changes_at_the_daily_boundary(clock, slot_start):
    from zucai.digest_watchdog import read

    at = datetime.fromisoformat(f"2026-11-03T{clock}:00Z")
    if slot_start:
        responses.get(
            WATCHDOG_LIST,
            json={"total_count": 0, "workflow_runs": []},
            match=[
                responses.matchers.query_param_matcher(
                    {
                        "branch": "main",
                        "per_page": "100",
                        "created": f"2026-11-03T{slot_start}:00Z..2026-11-03T{clock}:00Z",
                    }
                )
            ],
        )
    assert read(at, "example/football", "offline-token") == {"status": "missing"}
    assert len(responses.calls) == bool(slot_start)


def test_missing_archives_are_explicit_not_zero(digest_archive, tmp_path):
    import shutil

    from zucai.daily_digest import generate

    for directory in ("forecasts", "models", "scoreboard"):
        shutil.rmtree(digest_archive / directory)
    (digest_archive / "forecast_manifest.json").unlink()
    output = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    assert "尚无冻结预测" in output
    assert "尚无记分板" in output
    assert "累计样本：未提供" in output


def test_newer_future_batch_does_not_replace_current_day(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    add_forecasts(
        digest_archive, tmp_path / "future", "future", "2026-11-03T10:05:00+00:00", empty=True
    )
    text = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    assert "digest-late-2026-11-03" in text and "future-2026-11-03" not in text
    assert "1:1 6.00%" in text and "1:2 6.00%" not in text  # Exactly frozen first five.


@responses.activate
def test_cli_read_only_and_absolute_links(digest_archive, monkeypatch):
    from zucai.daily_digest import main

    before = snapshot(digest_archive)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "offline-token")
    assert (
        main(
            [
                "--archive",
                str(digest_archive),
                "--out",
                str(digest_archive / "daily"),
                "--repository",
                "qw5563680/FOOTBALL",
                "--run-id",
                "offline-cli",
            ]
        )
        == 0
    )
    text = (digest_archive / "daily/latest.md").read_text()
    assert "自动保险检查：未能读取 Actions 运行记录。" in text
    assert not responses.calls
    assert (
        "https://github.com/qw5563680/FOOTBALL/blob/data/football-feeds/scoreboard/summary.json"
        in text
    )
    assert all((digest_archive / name).read_bytes() == raw for name, raw in before.items())


def test_failed_second_write_restores_both_files(digest_archive, tmp_path, monkeypatch):
    import zucai.daily_digest as module

    out = tmp_path / "daily"
    module.generate(digest_archive, out, now=NOW, run_id="first")
    before = snapshot(out)
    write = module._atomic_write
    calls = 0

    def fail_second(path, content):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("offline disk failure")
        write(path, content)

    monkeypatch.setattr(module, "_atomic_write", fail_second)
    with pytest.raises(OSError, match="disk failure"):
        module.generate(digest_archive, out, now=NOW, run_id="second")
    assert snapshot(out) == before


def test_symlink_output_and_corrupt_forecast_refused(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    out = tmp_path / "alias"
    out.symlink_to(digest_archive / "scoreboard", target_is_directory=True)
    with pytest.raises(ValueError, match="符号链接"):
        generate(digest_archive, out, now=NOW)
    forecast = next((digest_archive / "forecasts").rglob("forecast.json"))
    forecast.write_bytes(forecast.read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA256"):
        generate(digest_archive, tmp_path / "daily", now=NOW)
    assert not (tmp_path / "daily").exists()


def test_started_fixture_is_excluded_not_labelled_missing_model():
    from zucai.daily_digest import _forecast_sections

    batch = json.loads((FIXTURES / "forecast.json").read_bytes())
    batch["predictions"] = [batch["predictions"][1]]
    batch["predictions"][0]["reason"] = "预测截点时已开赛"
    text = "\n".join(
        _forecast_sections([("2026-11-03", "forecast.json", batch)], date(2026, 11, 3), None)
    )
    assert "球队模型未生成（预测截点时已开赛）" in text
    assert "无模型：预测截点时已开赛" not in text


def test_new_teams_are_dated_by_the_run_that_writes_the_report(
    digest_archive, tmp_path, monkeypatch
):
    import zucai.daily_digest as module

    asked = []
    monkeypatch.setattr(module, "team_lines", lambda *_, **kw: asked.append(kw) or ["头一句"])
    text = module.generate(digest_archive, tmp_path / "daily", now=NOW, run_id="night").read_text()
    assert asked == [{"run_id": "night"}] and "头一句" in text


def test_a_broken_team_list_costs_its_own_lines_and_not_the_report(
    digest_archive, tmp_path, monkeypatch, caplog
):
    import zucai.daily_digest as module
    from zucai.digest_notify import _report_header

    def write(name, lines):
        monkeypatch.setattr(module, "team_lines", lines)
        return module.generate(digest_archive, tmp_path / name, now=NOW, run_id="night").read_text()

    whole = write("whole", lambda *_, **kw: ["今天没有新冒出来的队。"])
    missing = "新冒出来的队这一节没写成，别的照旧。"
    text = write("broken", lambda *_, **kw: {}["kind"])
    assert text == whole.replace("今天没有新冒出来的队。", missing) != whole
    assert "没写成（KeyError" in caplog.text
    # The short comment keeps the line, and what comes after it, as on any other day.
    assert _report_header(text) == _report_header(whole).replace("今天没有新冒出来的队。", missing)
    assert missing in _report_header(text)


def test_team_notice_survives_a_weekly_card_in_the_short_comment(
    digest_archive, tmp_path, monkeypatch
):
    import zucai.daily_digest as module
    from zucai.digest_notify import GITHUB_BODY_LIMIT, _comment_body

    monkeypatch.setattr("zucai.scoreboard.weekly.digest_card", lambda *_: "weekly/report.md")
    monkeypatch.setattr(module, "team_lines", lambda *_args, **_kw: {}["kind"])
    text = module.generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    overlong = text.replace("\n## ", "\n" + "长" * GITHUB_BODY_LIMIT + "\n## ", 1)
    assert len(overlong) > GITHUB_BODY_LIMIT
    short = _comment_body(overlong, "https://example.com/full")
    assert "新冒出来的队这一节没写成，别的照旧。" in short
    assert "本周成绩单已出。" in short


def test_broken_shared_team_evidence_does_not_block_the_report(
    digest_archive, tmp_path, monkeypatch
):
    import zucai.daily_digest as module

    def broken(*_):
        raise ValueError("本班认队清单有误")

    monkeypatch.setattr("zucai.digest_aliases.current_program", broken)
    monkeypatch.setattr("zucai.digest_teams.current_program", broken)
    text = module.generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    assert text.count("新冒出来的队这一节没写成，别的照旧。") == 1
    assert "采集状态：" in text and "\n## " in text
