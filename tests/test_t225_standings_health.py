"""Exercise both T225-1 health paths with 合成 evidence."""

import json

from test_injuries_storage import injury_database as injury_database
from test_t147_goal_pricing_daily import BATCH
from test_t185_health_check import PARAMETERS, _run
from zucai.predict.goal_pricing import health_check, health_report


def test_health_headers_share_count_and_original_hand_lists_never_change(injury_database, tmp_path):
    before = _run(injury_database, tmp_path)
    no_file = (tmp_path / "health.md").read_text()
    assert "### 对官方积分榜\n\n没给官方表，没对" in no_file
    assert "official_standings" not in before
    p = tmp_path / "weekly.json"
    row = dict(
        team_id=111,
        name="合成",
        played=2,
        points=3,
        goals_for=4,
        goals_against=1,
        update="2022-05-01T00:00Z",
    )
    p.write_text(
        json.dumps(
            dict(
                fetched_utc=BATCH["as_of_utc"],
                seasons=[dict(league="英超", season="2122", tables=[dict(teams=[row])])],
            )
        )
    )
    assert (
        health_check.main(
            [
                "--database",
                str(injury_database),
                "--batch",
                str(tmp_path / "batch"),
                "--parameters",
                str(PARAMETERS),
                "--out",
                str(tmp_path),
                "--standings",
                str(p),
            ]
        )
        == 0
    )
    after = json.loads((tmp_path / "health.json").read_bytes())
    text = (tmp_path / "health.md").read_text()
    assert after["official_standings"]["counts"] == {"官方表不是这一季的": 1}
    n = before["hand_lists"]["problems"] + 1
    assert f"手写名单和积分榜要处理 {n} 条" in text
    assert f"要处理 {n} 条" in text.split("## 9 手写名单与积分榜")[1]
    assert "英超" in text and "官方表不是这一季的" in text
    assert before["hand_lists"] == after["hand_lists"]
    del after["official_standings"]
    assert health_report.changes(before, after).count("\n") == 2
