"""T235 写单时试做的例子，第二批（审查窗口指出的两处）。不是交付的测试。
放在仓库副本外面跑，PYTHONPATH=<树>/src:<树>/tests。主干原样上 3 条都不过，打完 try_patch4.py 的副本上 3 条都过。
"""

from datetime import timedelta

from test_t144_weekly_scorecard import FRIDAY, SCORE_AT, weekly_archive  # noqa: F401
from test_t191_sfc_draws_collect import FULL, replay, seed_complete  # noqa: F401

import zucai.sfc_draws as draws
from zucai import daily_digest
from zucai.scoreboard import weekly

CUT = FULL[: FULL.rindex(b"</html>")]  # 没读全的页：没有 </html>


def _checks(folder):
    return draws._lines(folder / "draws-check.jsonl")


def _mismatch(replay):  # noqa: F811
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = FULL.replace(b"1129", b"1130")
    replay.run()
    assert len(_checks(folder)) == 1 and draws.report(replay.root)["500网不一致期数"] == 1
    return folder


def _reads(replay):  # noqa: F811
    """这一班读了几次 500 网 26178 那一页（回放每班开头会清空记录）。"""
    return sum(url.startswith(draws.CHECK_URL) and "26178" in url for _, url in replay.events)


def test_c51_unfinished_reread_waits_a_day_and_counts(replay):  # noqa: F811
    folder = _mismatch(replay)
    replay.checks["26178"] = CUT
    replay.sleep(25 * 3600)
    replay.run()
    assert _reads(replay) == 1 and len(_checks(folder)) == 1  # 读了一次，没读全，不写行
    for _ in range(5):  # 后面五班，每班隔 4 小时：不到 24 小时不许再读
        replay.sleep(4 * 3600)
        replay.run()
        assert _reads(replay) == 0
    replay.checks["26178"] = FULL
    replay.sleep(4 * 3600 + 60)
    replay.run()
    rows = _checks(folder)
    assert len(rows) == 2 and not draws._differs(rows[-1])
    assert draws.report(replay.root)["500网不一致期数"] == 0


def test_c51_unfinished_rereads_use_up_the_three_tries(replay):  # noqa: F811
    folder = _mismatch(replay)
    replay.checks["26178"] = CUT
    total = 0
    for _ in range(6):
        replay.sleep(25 * 3600)
        replay.run()
        total += _reads(replay)
    assert total == 3 and len(_checks(folder)) == 1  # 没读全的也算一次，三次用完就停


def test_c63_friday_run_carrying_an_older_week_still_links_today(weekly_archive, tmp_path):  # noqa: F811
    archive, _ = weekly_archive
    weekly.run(archive, FRIDAY)
    today_card = f"scoreboard/weekly/{FRIDAY}.md"
    older = "scoreboard/weekly/2026-10-30.md"  # 这一班手上带的是上一周那张
    report = daily_digest.generate(archive, tmp_path / "out", now=SCORE_AT, weekly_scorecard=older)
    lines = [line for line in report.read_text().splitlines() if "本周成绩单已出" in line]
    assert len(lines) == 1 and today_card in lines[0] and older not in lines[0]
    saturday = daily_digest.generate(
        archive, tmp_path / "sat", now=SCORE_AT + timedelta(days=1), weekly_scorecard=older
    )
    assert "本周成绩单已出" not in saturday.read_text()
