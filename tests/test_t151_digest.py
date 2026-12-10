"""Switch-date notices, market comparisons, and paper pauses on verified offline archives."""

import re
from datetime import timedelta

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_digest_review_regressions import install
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW as OLD_CUTOFF
from test_stats_rows import LocalRelease
from test_t94_coverage import _catalog
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t149_formal_execution import _confirm
from test_t151_scoring import AFTER_RESULT, _add_observations, _publish_goal
from zucai import cloud_predict, daily_digest
from zucai.digest_context import formal_report_context
from zucai.digest_display import _day, _probabilities
from zucai.forecast_coverage import read_coverage
from zucai.frozen_models import load_frozen_batch
from zucai.scoreboard.command import run as score_archive
from zucai.scoreboard.paper import PAPER_PAUSE_NOTICE


def test_new_digest_and_fallback_read_only_the_effective_formal_forecasts(
    scheduled_archive, tmp_path, monkeypatch
):
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    install(archive, _catalog("jc:t17-today", "jc:t17-tomorrow", "jc:t17-missing"))
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    clock = NOW
    monkeypatch.setattr(cloud_predict, "_now", lambda: clock)
    worker = cloud_predict._goal_worker
    monkeypatch.setattr(
        cloud_predict,
        "_goal_worker",
        lambda directory, request, timeout: worker(
            directory, dict(request, generated_utc=clock.isoformat()), timeout
        ),
    )

    def publish(run_id, pointer):
        run = cloud_predict.run(
            archive,
            params,
            run_id,
            formal_model=pointer,
            production_state=tmp_path / run_id,
            technical_cache=release.root,
        )
        _confirm(archive, clock + timedelta(seconds=2))
        return run

    def report(run_id):
        return daily_digest.generate(
            archive, tmp_path / "digest", now=clock + timedelta(seconds=3), run_id=run_id
        ).read_text()

    def section(text, name):
        return text.split("## " + name, 1)[1].split("\n## ", 1)[0]

    old = publish("before", "dixon-coles")
    old_text = report("before")
    assert "球队＋市场（实验）" in old_text
    clock += timedelta(minutes=1)
    warning = "实验模型 shots 连续 3 天的已核实批次均无赛前预测（北京时间）。"
    monkeypatch.setattr(
        daily_digest,
        "experimental_activity",
        lambda *_args, **_kwargs: (["实验逐日明细"], [warning]),
    )
    new = publish("after", "goal-pricing:t142-v1")
    # Separate report task IDs can render the same frozen production batch.
    assert new["formal_model"] == "goal-pricing"
    text = report("separate-digest")
    forecast = section(text, "今日与明日预测")
    assert "日报里的预测来自新模型（进球定价，版本 t142-v1）" in text
    assert all(name in forecast for name in ("胜 / 平 / 负", "比分前五", "总进球", "半全场"))
    body, anomalies = text.split("## 异常与采集记录")
    assert warning not in body and warning in anomalies and "实验逐日明细" not in text
    assert "0球 " in forecast and "7+球 " in forecast
    assert "竞彩赔率" in forecast and "2.30 / 3.20 / 2.80" in forecast
    assert "市场信息状态" in text and "市场参考榜" in text
    assert "球队模型" not in text
    assert re.search(
        r"正式模型与市场参考差距最大的方向：[^，]+ VS [^，]+，"
        r"(?:主胜|平局|客胜)，(?:正式模型|市场参考)高 \d+\.\d 个百分点。",
        forecast,
    )
    assert "正式模型是否计入" in text
    headings = ("### 旧模型，到 11 月 3 日 02:00 止", "### 新模型，自 11 月 3 日 02:01 起")
    assert all(title in text for title in headings)
    score_archive(archive, as_of=clock + timedelta(seconds=3))
    score_markdown = (archive / "scoreboard" / "scoreboard.md").read_text()
    assert all(title in score_markdown for title in headings)
    assert "进攻 / 防守强度\n" in forecast and "进攻 / 防守强度（球队模型）" not in forecast
    assert all(word not in text for word in ("球队＋市场（实验）", "实验模型参考榜", "融合有结果"))
    for account in ("二串一候选", "虚拟账户"):
        assert section(text, account).split("\n", 1)[1].strip() == PAPER_PAUSE_NOTICE
    assert section(text, "实验模型").strip() == "实验线在后台运行，成绩见每周成绩单。"

    day = "2026-11-03"
    rows = load_frozen_batch(archive, new["forecasts"][day])["predictions"]
    primary = next(r for r in rows if r["match_id"] == "jc:t17-today")
    lines = [line for line in forecast.splitlines() if "A VS B" in line and "%" in line]
    assert len(lines) == 1 and _probabilities(primary) in lines[0]
    assert "11 月 3 日起" in text
    missing = next(r for r in rows if r["match_id"] == "jc:t17-missing")
    assert missing["reason"] and missing["status"] == "excluded"
    missing_line = next(line for line in forecast.splitlines() if "A VS D" in line)
    assert f"未生成（{missing['reason']}） | — | — | —" in missing_line
    coverage = {r["match_id"]: r for r in read_coverage(archive, new)["jc"][day]}
    assert coverage["jc:t17-today"]["formal_probabilities"] == primary["model_probabilities"]
    assert not coverage["jc:t17-missing"]["formal"]
    assert coverage["jc:t17-missing"]["reason"] == missing["reason"]
    old_primary = next(
        r
        for r in load_frozen_batch(archive, old["forecasts"][day])["predictions"]
        if r["match_id"] == primary["match_id"]
    )
    assert _probabilities(old_primary) != _probabilities(primary)
    assert _probabilities(old_primary) not in forecast

    def fail(*_):
        raise TimeoutError("offline timeout")

    clock += timedelta(minutes=1)
    monkeypatch.setattr(cloud_predict, "_goal_worker", fail)
    fallback = publish("fallback", "goal-pricing:t142-v1")
    assert fallback["formal_model"] == "dixon-coles" and fallback["formal_fallback_reason"]
    text = report("separate-fallback-digest")
    assert "正式预测由旧模型出" in "\n".join(text.splitlines()[:10])
    assert "日报里的预测换回旧模型" not in text
    assert "球队＋市场（实验）" in section(text, "今日与明日预测")
    account = section(text, "虚拟账户")
    assert PAPER_PAUSE_NOTICE in account and "旧模型纸面账户 · 模拟盈利证据" in account


def test_switch_notices_follow_publication_and_expire_on_the_eighth_beijing_day():
    # 16:05 UTC is already the next day in Beijing. Include one temporary fallback
    # and an unconfirmed run; neither changes the permanent switch date.
    from zucai.scoreboard.score import instant

    start = instant("2026-11-07T15:59:00Z")
    entries, receipts = [], {}

    def add(name, model, day, *, fallback=False, published=True):
        gen = start + timedelta(days=day)
        batch = dict(
            mode="prematch",
            generated_utc=gen.isoformat(),
            formal_model=model,
            formal_model_version="t148-v1" if model == "goal-pricing" else None,
        )
        if fallback:
            batch["formal_fallback_reason"] = "goal_pricing_timeout"
        entries.append((name, batch))
        if published:
            receipts[name] = {"published_utc": (gen + timedelta(minutes=6)).isoformat()}

    add("old", "dixon-coles", -1)
    add("new", "goal-pricing", 0)
    add("cover", "dixon-coles", 2, fallback=True)
    add("recovered", "goal-pricing", 3)
    add("unpublished revert", "dixon-coles", 5, published=False)
    add("approved revert", "dixon-coles", 9)

    def notice(now):
        batch, change = formal_report_context(entries, receipts, now)
        return "".join(daily_digest._switch_lines(change, batch, _day(now)))

    assert not notice(start)
    released = start + timedelta(minutes=6)
    assert "11 月 8 日起" in notice(released)
    assert not notice(released + timedelta(days=2))
    assert "11 月 8 日起" in notice(released + timedelta(days=6))
    assert not notice(released + timedelta(days=7))
    revert = released + timedelta(days=9)
    assert "11 月 17 日起，日报里的预测换回旧模型" in notice(revert)
    assert "换回旧模型" in notice(revert + timedelta(days=6))
    assert not notice(revert + timedelta(days=7))


def test_earlier_digest_uses_only_the_then_published_model_after_the_board_has_split(
    scoreboard_archive, tmp_path
):
    archive = scoreboard_archive
    _add_observations(archive, tmp_path / "seed.db")
    score_archive(archive, as_of=OLD_CUTOFF)
    _publish_goal(archive, tmp_path / "goal-stage")
    summary = score_archive(archive, as_of=AFTER_RESULT)
    assert "by_formal_model" in summary["probability"]
    past = daily_digest.generate(archive, tmp_path / "past", now=OLD_CUTOFF).read_text()
    assert "新模型，自" not in past
    assert "进球定价（实验" not in past
    assert "累计样本：4" in past
