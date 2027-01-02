"""The day of the switch on a small archive: from three forecasts to every page written."""

from datetime import date, timedelta

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_stats_rows import LocalRelease
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t149_formal_execution import _confirm
from zucai import cloud_predict, daily_digest
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.scoreboard import command


def test_every_page_tells_the_two_versions_apart(scheduled_archive, tmp_path, monkeypatch, caplog):
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(cloud_predict, "_now", lambda: clock)
    worker = cloud_predict._goal_worker
    monkeypatch.setattr(
        cloud_predict,
        "_goal_worker",
        lambda directory, request, timeout: worker(
            directory, dict(request, generated_utc=clock.isoformat()), timeout
        ),
    )
    # The last forecast is made between the two kick-offs, so each version has one match.
    clocks = NOW, NOW + timedelta(minutes=1), NOW.replace(day=3, hour=15)
    models = "dixon-coles", "goal-pricing:t142-v1", "goal-pricing:t164-pre"
    for n, (clock, model) in enumerate(zip(clocks, models, strict=True)):
        run = cloud_predict.run(
            archive,
            params,
            f"run-{n}",
            formal_model=model,
            production_state=tmp_path / f"state-{n}",
            technical_cache=release.root,
        )
        assert not run.get("formal_fallback_reason")
        _confirm(archive, clock + timedelta(seconds=2))
    report = daily_digest.generate(
        archive, tmp_path / "digest", now=clock + timedelta(seconds=3), run_id="digest"
    ).read_text()
    assert "手写名单与积分榜要处理" in report.split("覆盖情况")[0]

    engine = get_engine(tmp_path / "seed.db")
    with session_scope(engine) as session:
        for key in ("jc:t17-today", "jc:t17-tomorrow"):
            session.get(Match, key).status = "finished"
            session.add(
                Result(
                    match_id=key,
                    home_goals=1,
                    away_goals=1,
                    available_utc="2026-11-03T20:00:00+00:00",
                    available_source="captured",
                )
            )
    engine.dispose()
    export_feeds(tmp_path / "seed.db", archive, date(2026, 11, 4), "results")
    with caplog.at_level("INFO"):
        summary = command.run(archive)
    assert list(summary["formal_model_periods"]) == ["dixon-coles", "t142-v1", "t164-pre"]
    assert "t142-v1 前瞻 1 场、t164-pre 前瞻 1 场" in caplog.text
    pages = archive / "scoreboard"
    board = (pages / "scoreboard.md").read_text()
    for title in (
        "### 旧模型，到 11 月 3 日 02:00 止",
        "### 上一个模型（t142-v1），11 月 3 日到 11 月 3 日",
        "### 新模型（t164-pre），自 11 月 3 日起",
    ):
        assert title in board
    month = (pages / "monthly/2026-11.md").read_text()
    assert "上一个模型（goal-pricing，t142-v1） | 1 |" in month
    assert "现在的模型（goal-pricing，t164-pre） | 1 |" in month
    review = (pages / "monthly_review/2026-11.md").read_text()
    assert "这个月 3 号换的模型：换以前 1 场中 0 场，换以后 1 场中 0 场。" in review
