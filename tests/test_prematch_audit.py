from zucai.prematch.audit import render_audit
from zucai.prematch.schema import METRICS

URL = "https://example.org/match/1"
SOURCE = {
    "provider": "example",
    "url": URL,
    "published_utc": "2026-11-26T13:00:00Z",
    "captured_utc": "2026-11-28T07:00:00Z",
}


def _packet():
    target = dict(
        match_id="jc:12",
        league="英超",
        home="曼联",
        away="切尔西",
        kickoff_utc="2026-11-29T14:00:00Z",
    )
    fixture = dict(
        match_id="fdorg:1",
        league="英超",
        home="曼联",
        away="曼城",
        kickoff_utc="2026-11-26T10:00:00Z",
        goals=[1, 0],
        half=None,
        venue=None,
        score_status="known",
        score_source="fdorg",
        score_captured_utc="2026-11-26T12:03:00Z",
    )
    web = dict(**(fixture | {"half": [0, 0], "venue": "neutral"}), **SOURCE)
    archived_stats = {
        "home": {"passes": {"value": 100, "provider": "example"}},
        "away": {"shots_on_target": {"value": 4, "provider": "example"}},
    }
    game = {
        **fixture,
        "half": [0, 0],
        "venue": "neutral",
        "archived": fixture,
        "web": [web],
        "statistics_archived": archived_stats,
        "statistics_web": {
            "home": {"shots_on_target": [dict(value=0, **SOURCE)]},
            "away": {"shots_on_target": [dict(value=9, **SOURCE)]},
        },
        "statistics": {
            "home": {
                **archived_stats["home"],
                "shots_on_target": dict(value=0, **SOURCE),
            },
            "away": archived_stats["away"],
        },
    }
    return {
        "target": target,
        "cutoff_utc": "2026-11-29T12:00:00Z",
        "recent": {"home": [fixture["match_id"]], "away": []},
        "games": {fixture["match_id"]: game},
        "searches": {
            "q1": {
                "kind": "stats",
                "match_id": fixture["match_id"],
                "status": "ok",
                "rejections": ["stat_definition_or_period"],
            }
        },
        "context_archived": {"home": {"suspended_n": dict(value=1, provider="apif")}},
        "context_web": {"home": {"suspended_n": [dict(value=2, **SOURCE)]}},
        "context": {"home": {"suspended_n": dict(value=2, **SOURCE)}},
        "players": [
            dict(side="home", player="Player A", state="confirmed_start", position="FW", **SOURCE),
            dict(side="away", player="Player B", state="expected_rotation", **SOURCE),
        ],
        "notes": [dict(side="home", topic="tactics", quote="Pressing from the front", **SOURCE)],
    }


def _rows(report, field):
    return [line for line in report.splitlines() if line.startswith("| ") and field in line]


def test_audit_compares_both_historical_sides_and_traces_real_feature_use():
    packet = _packet()
    report = render_audit(
        packet,
        {
            "home": {"team/for.shots_on_target.example": {"value": 0.0}},
            "away": {"opponent/for.half_goals": {"value": 0.5}},
        },
    )
    assert "英超" in report and "曼联 1/10" in report and "切尔西 0/10" in report
    assert "两场同联赛开球间隔为 3.17 天" in report
    assert "库里原值" in report and "网页查到的值" in report and "是否实际入模" in report
    assert "2026-11-26 18:00:00" in report and "中立场" in report
    assert len(METRICS) == 39
    assert len(_rows(report, "90 分钟")) >= 76
    shots = _rows(report, "| 射正 |")
    assert len(shots) == 2
    assert "新增" in shots[0] and "team/for.shots_on_target.example" in shots[0]
    assert "冲突" in shots[1] and "否" in shots[1] and "9" in shots[1]
    assert (
        URL in shots[0] and "2026-11-26 21:00:00" in shots[0] and "2026-11-28 15:00:00" in shots[0]
    )
    assert "复核" in _rows(report, "| 90 分钟比分 |")[0]
    assert "新增" in _rows(report, "| 半场比分 |")[0] and "opponent/for.half_goals" in report
    assert "上半场" in _rows(report, "| 上半场角球 |")[0]
    assert "缺失" in _rows(report, "| 绝佳机会 |")[0]


def test_audit_displays_context_updates_and_distinguishes_player_reports():
    report = render_audit(_packet(), {"home": {"team/context.suspended_n": {"value": 2.0}}})
    suspension = _rows(report, "| 适用本场的停赛人数 |")[0]
    assert "更新" in suspension and "team/context.suspended_n" in suspension
    assert "官宣首发" in _rows(report, "Player A")[0]
    assert "预计轮换" in _rows(report, "Player B")[0]
    assert "故障或缺项" in report
    assert "Pressing from the front" in report


def test_no_prediction_never_marks_found_data_as_used():
    report = render_audit(_packet())
    assert "未生成模型结果" in _rows(report, "| 射正 |")[0]
    assert "未生成模型结果" in _rows(report, "| 适用本场的停赛人数 |")[0]


def test_shared_game_contributes_to_each_teams_own_average_and_keeps_half_source():
    packet = _packet()
    [game] = packet["games"].values()
    packet["target"]["away"] = game["away"]
    packet["recent"]["away"] = [game["match_id"]]
    game["half_from_web"] = True
    game["half_web_evidence"] = SOURCE
    game["archived"]["score_clock_basis"] = "published"
    report = render_audit(
        packet,
        {
            "home": {"team/for.goals": {"value": 1.15}},
            "away": {
                "team/for.goals": {"value": 0.75},
                "opponent/for.half_goals": {"value": 0.3},
            },
        },
    )
    [full_score] = _rows(report, "| 90 分钟比分 |")
    assert "主队计算 `team/for.goals` = 1.15" in full_score
    assert "客队计算 `team/for.goals` = 0.75" in full_score
    publication, capture = full_score.split(" | ")[-3:-1]
    assert "原库 2026-11-26 20:03:00" in publication and "原库" not in capture
    assert "是（网页值参与" in _rows(report, "| 半场比分 |")[0]
