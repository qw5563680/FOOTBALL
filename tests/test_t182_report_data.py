"""The full-model report distinguishes paired scores, coverage and source evidence."""

from math import log

import pytest

from test_t164_report import _row, _write
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.predict.goal_pricing.t164_report import data_prerequisites, render, summarize
from zucai.predict.goal_pricing.t182_report_data import summarize_selection

DAY = "2026-03-11T12:00:00+00:00"
PERIODS = dict(statistics=0, events=0, lineups=0, players=0)


def _probabilities(hit):
    actual = dict(had="h", crs="1:0", hafu="dh", ttg="1")
    return {
        pool: {
            pick: hit if pick == actual[pool] else (1 - hit) / (len(choices) - 1)
            for pick in choices
        }
        for pool, choices in BUCKETS.items()
    }


def _selection_row(key, *, half_known=True):
    enabled = dict(label="按人算缺阵", enabled=True, covered=half_known)
    disabled = dict(label="换帅折扣", enabled=False, covered=True)
    missing = dict(label="首发实力差", enabled=False, covered=False, missing="缺赛前首发")
    comparisons = {
        name: dict(item, use=_probabilities(use), without=_probabilities(without))
        for name, item, use, without in (
            ("player_absence", enabled, 0.5, 0.45),
            ("coach_discount", disabled, 0.5, 0.5),
            ("lineup_strength", missing, 0.4, 0.4),
        )
    }
    return dict(
        match_id=key,
        kickoff_utc=DAY,
        actual=dict(
            home_goals=1,
            away_goals=0,
            ht_home_goals=0 if half_known else None,
            ht_away_goals=0 if half_known else None,
        ),
        comparisons=comparisons,
    )


def test_selection_scores_are_paired_and_keep_the_three_conclusions():
    sample = _selection_row("one")
    sample["imputation"] = dict(
        absence_players_n=1,
        absence_imputed_players_n=0,
        lineup_players_n=11,
        lineup_imputed_players_n=1,
    )
    sample["comparisons"]["neutral_venue"] = dict(
        sample["comparisons"]["coach_discount"], label="中立场", enabled=True
    )
    result = summarize_selection(iter((sample, _selection_row("two", half_known=False))))
    assert result["n"] == 2
    active, tie, missing, enabled_tie = result["features"].values()
    assert active["conclusion"] == "用上了"
    assert active["covered"] == 1
    assert active["share"] == 0.5
    for pool, pair in active["pools"].items():
        assert pair["n"] == (1 if pool == "hafu" else 2)
        assert pair["use"] == pytest.approx(-log(0.5))
        assert pair["without"] == pytest.approx(-log(0.45))
        assert pair["difference"] == pytest.approx(log(0.45 / 0.5))
    assert tie["conclusion"] == "数据说没用"
    assert tie["pools"]["crs"]["difference"] == 0
    assert enabled_tie["enabled"] and enabled_tie["conclusion"] == "数据说没用"
    assert missing["conclusion"] == "没数据"
    assert missing["reason"] == "缺赛前首发"
    assert result["roster_coverage"]["lineup"]["share"] == 1 / 11


@pytest.mark.parametrize(
    "rows",
    [
        [_selection_row("duplicate"), _selection_row("duplicate")],
        [dict(_selection_row("holdout"), kickoff_utc="2026-08-01T00:00:00Z")],
    ],
)
def test_selection_rejects_duplicate_or_later_games(rows):
    with pytest.raises(ValueError, match="重复比赛或超出选参窗口"):
        summarize_selection(rows)


def test_final_data_prerequisites_preserve_missing_and_provider_unavailable():
    current = dict(pending=0, unavailable=dict(lineups=2))
    old = dict(pending=4)
    coverage = dict(
        fixture_progress=dict(pending_unit="fixture", current=current, history=old),
        direct_unknown_period=dict(PERIODS, players=3),
    )
    confirmations = dict(
        t181_merged=dict(satisfied=True, evidence="已合并 PR 回执"),
        neutral_approved=dict(satisfied=True, evidence="所有者批准本次留空"),
    )
    checks = data_prerequisites(coverage, {}, confirmations=confirmations, neutral_empty=True)
    assert checks["technical_backfill"]["status"] == "未满足"
    assert "本赛季接口不给（首发 2 场）" in checks["technical_backfill"]["evidence"]
    assert "往年待补 4 场" in checks["technical_backfill"]["evidence"]
    assert checks["t180_periods"]["status"] == "未满足"
    assert "球员 3" in checks["t180_periods"]["evidence"]
    assert checks["t181_merged"]["status"] == "满足"
    assert checks["t181_injuries"]["status"] == "待核"
    assert checks["t182_merged"]["status"] == "待核"
    assert checks["neutral_approved"]["status"] == "满足"
    assert "中立场表是空的" in checks["neutral_approved"]["evidence"]
    missing = data_prerequisites({"direct_unknown_period": {}}, {}, neutral_empty=False)
    assert missing["technical_backfill"]["status"] == missing["t180_periods"]["status"] == "待核"
    assert missing["neutral_approved"]["status"] == "待核"


def test_prerequisites_allow_explicit_two_run_fallback_for_old_archives():
    checks = data_prerequisites(
        {"direct_unknown_period": PERIODS},
        {},
        confirmations={
            "technical_fallback": {
                "satisfied": True,
                "evidence": "连续两班回执均零请求，四张技术表行数相同",
            }
        },
        neutral_empty=True,
    )
    assert checks["technical_backfill"]["status"] == checks["t180_periods"]["status"] == "满足"
    assert checks["neutral_approved"]["status"] == "待核"
    with pytest.raises(ValueError, match="核对结论及证据"):
        data_prerequisites(
            {}, {}, confirmations={"t181_merged": {"satisfied": True}}, neutral_empty=True
        )


def test_report_additions_leave_legacy_layout_intact_and_use_frozen_counts(tmp_path):
    models, references = tmp_path / "models.jsonl", tmp_path / "references.jsonl"
    row = _row("old:a", "2026-12-01T12:00:00+00:00")
    manifest = dict(
        status="实验",
        data_commit="a" * 40,
        database_sha256="b" * 64,
        elapsed_seconds=1,
        data_background=dict(coverage_text="覆盖", delay_text="延迟"),
        selection_sha256="c" * 64,
    )
    _write(models, [row])
    _write(references, [{"match_id": row["match_id"], "comparisons": {}}])
    legacy = summarize(models, references, primary="t164-a")
    text = render(legacy, manifest)
    assert "roster_coverage" not in legacy
    assert "最终回放使用的数据" not in text
    assert "各项数据在选参窗口" not in text
    assert "球员实力填补" not in text
    assert "训练按人算缺阵读到的名单" not in text

    row["predictions"]["t164-a"]["t164_inputs"] = dict(
        personnel={
            "home": dict(
                lineup_players_n=11,
                lineup_imputed_players_n=2,
                absence_players_n=2,
                absence_imputed_players_n=1,
            ),
            "away": None,
        }
    )
    _write(models, [row])
    report = summarize(models, references, primary="t164-a")
    report["selection_data"] = summarize_selection([_selection_row("support")])
    report["selection_data"]["training_player_absence_counts"] = [
        {
            "cutoff_utc": "2026-03-09T00:00:00+00:00",
            "use": {"captured": 5, "backfilled": 12},
            "captured_only": {"captured": 5, "backfilled": 0},
        }
    ]
    manifest.update(
        data_prerequisites=data_prerequisites(
            {"direct_unknown_period": PERIODS}, {}, neutral_empty=True
        ),
        competition_coverage=dict(
            competitions=[dict(league="英足总杯", kind="国内杯赛", matches=3)],
            unclassified=[dict(league="未知赛事", matches=2)],
            direct_missing_rounds=2,
        ),
        selection_edges=[dict(parameter="half_life_days", value=1460)],
    )
    text = render(report, manifest)
    assert text.index("最终回放使用的数据") < text.index("各项数据在选参窗口")
    assert "用上了" in text and "数据说没用" in text and "没数据（缺赛前首发）" in text
    assert "训练使用事后补到的伤停名单" in text and "回放按周冻结截点" in text
    assert "人数和按人算缺阵均参加训练只用开赛前名单的对照" in text
    assert "| 2026-03-09T00:00:00+00:00 | 5 | 12 | 5 | 0 |" in text
    assert "首发球员填补 2 / 11 人次（18.2%）" in text
    assert "缺阵球员填补 1 / 2 人次（50.0%）" in text
    assert "未知赛事 | 未归类 | 2" in text
    assert "顶到候选边界" in text
