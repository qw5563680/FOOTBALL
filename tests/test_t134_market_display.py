"""Offline display of the archived T134 market scores."""

import hashlib
import json
from datetime import timedelta

import pytest

from test_daily_digest import FIXTURES, NOW, snapshot
from test_daily_digest import digest_archive as digest_archive
from zucai.daily_digest import generate
from zucai.scoreboard.render import render_scoreboard
from zucai.scoreboard.score import summarize_scores
from zucai.scoreboard.statistics import account_statistics


@pytest.fixture
def market_summary():
    summary = json.loads((FIXTURES / "summary.json").read_bytes())
    summary["probability"] = summarize_scores([], NOW)
    summary["accounts"] = account_statistics([], NOW)
    summary["audit"].update(newly_scored=0, excluded={}, paper_skips={}, late_batches=0)
    common = {
        "n": 42,
        "model_log_loss": 1.2,
        "baseline_log_loss": 1.5,
        "difference": -0.3,
        "interval": [-0.4, -0.2],
        "model_accuracy": 0.6,
        "baseline_accuracy": 0.5,
        "weeks": 3,
    }
    decomposition = {
        "outcome": {"difference": -0.2, "interval": [-0.3, -0.1]},
        "conditional": {"difference": -0.1, "interval": [-0.2, 0.0]},
    }
    score = dict(common, top_five_accuracy=0.8, decomposition=decomposition)
    summary["market_scores"] = {
        "missing_matrix": 2,
        "total": {
            "score": score,
            "total_goals": dict(common, expected_goals=2.5, actual_goals=3.0, weeks=9),
            "half_full_time": dict(common, n=32, decomposition=decomposition),
        },
        "leagues": {"英超": {"score": dict(score, n=30)}},
    }
    return summary


def test_scoreboard_market_tables_keep_pair_counts_and_show_breakdowns(market_summary):
    markdown = render_scoreboard(market_summary)
    assert "## 比分、总进球、半全场\n" in markdown
    section = markdown.split("## 比分、总进球、半全场\n")[1]
    overall, leagues = section.split("### 分赛事\n")
    assert "| 总计 | 比分 | 42 | 1.2000 | 1.5000 | -0.3000 [-0.4000, -0.2000]" in overall
    assert "60.00% / 50.00%" in overall
    assert "前五命中率 80.00%" in overall
    assert "模型平均预期进球 / 实际平均进球 2.5000 / 3.0000" in overall
    assert "| 总计 | 半全场（实验） | 32 |" in overall
    assert overall.count("拆开看") == 2
    assert "胜平负 -0.2000 [-0.3000, -0.1000]" in overall
    assert "定了胜平负后的比分 -0.1000 [-0.2000, 0.0000]" in overall
    assert "定了胜平负后的半场 -0.1000 [-0.2000, 0.0000]" in overall
    assert overall.count("周数不足，区间仅供参考") == 2
    assert "| 英超 | 比分 | 30 |" in leagues
    assert leagues.count("| 英超 |") == 2


def test_no_paired_scores_are_reported_as_unavailable(market_summary):
    market_summary["market_scores"]["leagues"] = {}
    for stats in market_summary["market_scores"]["total"].values():
        stats.update(n=0, weeks=0, interval=None)
    markdown = render_scoreboard(market_summary)
    assert "## 比分、总进球、半全场\n" in markdown
    section = markdown.split("## 比分、总进球、半全场\n")[1]
    assert "暂无" in section
    assert "| 总计 | 比分 |" not in section


def test_scoreboard_reports_zero_for_a_market_without_paired_scores(market_summary):
    half = market_summary["market_scores"]["total"]["half_full_time"]
    half.update(
        n=0,
        weeks=0,
        interval=None,
        difference=None,
        model_log_loss=None,
        baseline_log_loss=None,
        model_accuracy=None,
        baseline_accuracy=None,
    )
    markdown = render_scoreboard(market_summary)
    assert "| 总计 | 半全场（实验） | 0 | — | — | — | — / — |" in markdown
    assert "半全场（实验） · 拆开看" not in markdown


def _install_markets(archive, market_summary, **times):
    board = archive / "scoreboard"
    path = board / "summary.json"
    summary = dict(json.loads(path.read_bytes()), market_scores=market_summary["market_scores"])
    summary.update(times)
    rendered = render_scoreboard(dict(market_summary, **times)).encode()
    (board / "scoreboard.md").write_bytes(rendered)
    summary["files"]["scoreboard.md"] = hashlib.sha256(rendered).hexdigest()
    # This fixture tests the summary as consumed by the digest, independent of market scoring.
    (board / "markets.jsonl").write_bytes(b"")
    summary["files"]["markets.jsonl"] = hashlib.sha256(b"").hexdigest()
    path.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")


def test_daily_review_links_to_the_same_archived_market_scores(
    digest_archive, tmp_path, market_summary
):
    _install_markets(digest_archive, market_summary)
    before = snapshot(digest_archive)
    markdown = generate(
        digest_archive, tmp_path / "daily", now=NOW, repository="example/football"
    ).read_text(encoding="utf-8")
    review = markdown.split("## 复盘（本周已开球）\n")[1].split("### 竞彩完整清单逐号核对")[0]
    assert "- 比分 42 场，Log Loss 差 -0.3000，首选命中率 60.00% / 50.00%。" in review
    assert "- 总进球 42 场，Log Loss 差 -0.3000，首选命中率 60.00% / 50.00%。" in review
    assert "- 半全场（实验） 32 场，Log Loss 差 -0.3000，首选命中率 60.00% / 50.00%。" in review
    assert (
        "https://github.com/example/football/blob/data/football-feeds/scoreboard/scoreboard.md"
        "#%E6%AF%94%E5%88%86%E6%80%BB%E8%BF%9B%E7%90%83%E5%8D%8A%E5%85%A8%E5%9C%BA" in review
    )
    assert snapshot(digest_archive) == before


def test_daily_review_does_not_display_market_scores_from_a_later_cutoff(
    digest_archive, tmp_path, market_summary
):
    later = (NOW + timedelta(minutes=1)).isoformat()
    _install_markets(digest_archive, market_summary, as_of_utc=later, generated_utc=later)
    output = generate(digest_archive, tmp_path / "daily", now=NOW).read_text(encoding="utf-8")
    assert "首选命中率 60.00% / 50.00%" not in output


def test_daily_review_does_not_display_market_scores_after_publication_correction(
    digest_archive, tmp_path, market_summary, monkeypatch
):
    from zucai.scoreboard import score

    _install_markets(digest_archive, market_summary)
    monkeypatch.setattr(score, "published_score_keys", lambda *_: set())
    before = snapshot(digest_archive)
    output = generate(digest_archive, tmp_path / "daily", now=NOW).read_text(encoding="utf-8")
    assert "首选命中率 60.00% / 50.00%" not in output
    assert snapshot(digest_archive) == before
