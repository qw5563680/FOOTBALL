"""T235 写单时试做的例子（不是交付的测试；Codex 照任务单自己写）。
放进仓库副本的 tests/ 里跑：在主干原样上应当有 6 条不过（改前），在试改的副本上全过（改后）。
"""

import copy
import io
import json
import logging
import signal
from datetime import timedelta
from time import monotonic, sleep

import pytest
from test_t109_facts_parser import MATERIAL, provider  # noqa: F401
from test_t190_schedule import AT, FIX, KEY, _prior, seeded  # noqa: F401
from test_t191_sfc_draws_collect import FULL, replay, seed_complete  # noqa: F401

import zucai.sfc_draws as draws
from zucai import web_research_provider
from zucai.db import session_scope
from zucai.forecast_coverage import build_coverage
from zucai.forecast_kickoff import REASONS
from zucai.models import Match
from zucai.sources.sporttery import SportteryCalculator


# ---- C52：比分写法 ----
def test_c52_full_width_colon_and_hyphen_are_scores(replay):  # noqa: F811
    seed_complete(replay)
    row = copy.deepcopy(draws.read_draws(replay.root)["26178"])
    assert not [f for f in draws._self_check(row) if f.endswith("场比分")]
    first, second, third = row["matches"][:3]
    first["score"] = first["score"].replace(":", "：")
    second["score"] = second["score"].replace(":", "-")
    third["score"], third["result"] = "9:0", "0"
    row["result"] = "".join(m["result"] for m in row["matches"])
    assert [f for f in draws._self_check(row) if f.endswith("场比分")] == ["第 3 场比分"]


# ---- C51：不一致的重读 ----
def _checks(folder):
    return draws._lines(folder / "draws-check.jsonl")


def test_c51_mismatch_is_read_again_after_a_day_and_report_follows_the_latest(replay):  # noqa: F811
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = FULL.replace(b"1129", b"1130")
    replay.run()
    (first,) = _checks(folder)
    assert draws.report(replay.root)["500网不一致期数"] == 1
    replay.checks["26178"] = FULL
    replay.sleep(23 * 3600)
    replay.run()
    assert _checks(folder) == [first]  # 不到 24 小时不重读
    replay.sleep(21 * 3600)  # 官方那边 20 小时内不再读，500 网跟着不读（T191 的老规矩）
    replay.run()
    rows = _checks(folder)
    assert len(rows) == 2 and rows[0] == first  # 追加一行，老行不改
    report = draws.report(replay.root)
    assert report["500网核对期数"] == 1 and report["500网不一致期数"] == 0
    assert report["500网差异"] == {} and report["500网重读次数"] == {"26178": 1}
    replay.sleep(72 * 3600)
    replay.run()
    assert len(_checks(folder)) == 2  # 对上了就不再读


def test_c51_mismatch_stops_after_three_rereads(replay):  # noqa: F811
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = FULL.replace(b"1129", b"1130")
    replay.run()
    for _ in range(6):
        replay.sleep(25 * 3600)
        replay.run()
    assert len(_checks(folder)) == 4  # 头一次 + 重读 3 次
    report = draws.report(replay.root)
    assert report["500网核对期数"] == 1 and report["500网不一致期数"] == 1
    assert report["500网重读次数"] == {"26178": 3}


# ---- C55：到点的信号落在写日志那一下 ----
@pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="POSIX real timer")
def test_c55_deadline_landing_inside_a_log_write_still_stops_the_request(provider, monkeypatch):  # noqa: F811
    swallowed = []

    class SlowStream(io.StringIO):
        def write(self, message):
            sleep(0.2)  # 真闹钟（0.05 秒）就落在这一下里
            return super().write(message)

    handler = logging.StreamHandler(SlowStream())
    handler.handleError = swallowed.append
    logger = logging.getLogger("t235.try")
    logger.addHandler(handler)

    def post(*_, **__):
        logger.warning("写一行日志")
        sleep(1.0)
        raise AssertionError("到点以后还在等")

    monkeypatch.setattr(web_research_provider.requests, "post", post)
    monkeypatch.setattr(web_research_provider, "_FACTS_REQUEST_SECONDS", 0.05)
    original = signal.getsignal(signal.SIGALRM)
    start = monotonic()
    try:
        with pytest.raises(web_research_provider.ProviderError, match="^timeout$"):
            provider.facts_research("提示词", MATERIAL)
    finally:
        logger.removeHandler(handler)
    assert monotonic() - start < 0.75 and not swallowed
    assert signal.getsignal(signal.SIGALRM) == original
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


# ---- C48：前一个销售日的场次，本班算的过程中开了球 ----
def _previous_day_case(session, feed, *, generated, earlier, excluded):
    after_midnight = AT + timedelta(hours=1)
    base = dict(feed.catalog[0], source="jc", model_name="dixon-coles")
    batches = []
    if excluded:
        batches.append(
            dict(
                as_of_utc=after_midnight.isoformat(),
                generated_utc=generated.isoformat(),
                mode="prematch",
                predictions=[dict(base, status="excluded", reason=REASONS["kickoff_passed_during_prediction"])],
            )
        )
    previous = []
    if earlier:
        previous.append(
            dict(
                base,
                status="predicted",
                mode="prematch",
                model_probabilities={"h": 0.4, "d": 0.3, "a": 0.3},
                as_of_utc=AT.isoformat(),
                generated_utc=AT.isoformat(),
                published_utc=(AT + timedelta(minutes=5)).isoformat(),
                forecast_path="forecasts/2026-11-06/earlier-1/forecast.json",
            )
        )
    return build_coverage(
        session,
        run_id="t235",
        as_of=after_midnight,
        generated=generated,
        catalog=feed.catalog,
        skipped=feed.skipped,
        schedule={},
        batches=batches,
        configured_leagues={"德乙", "瑞超"},
        previous_rows=previous,
    )


def test_c48_previous_day_match_that_kicked_off_during_the_run(seeded):  # noqa: F811
    engine, _, _ = seeded
    feed = SportteryCalculator()
    assert not feed.parse(FIX.read_bytes(), captured=AT)
    with session_scope(engine) as session:
        _prior(session)
        session.flush()
        session.get(Match, KEY).home_team_id = 1
        session.flush()
        after_kickoff = AT + timedelta(hours=2, minutes=10)  # 开球 17:30Z，算完 17:36Z
        before_kickoff = AT + timedelta(hours=1, minutes=30)  # 算完 16:56Z，还没开球

        def gap(document):
            return KEY in [r["match_id"] for r in document["gaps"]]

        # 以前发布过正式预测、本班算的过程中开了球：不算缺口
        fixed = _previous_day_case(session, feed, generated=after_kickoff, earlier=True, excluded=True)
        assert not gap(fixed)
        json.dumps(fixed)
        # 以前没发布过：照旧是缺口
        assert gap(_previous_day_case(session, feed, generated=after_kickoff, earlier=False, excluded=True))
        # 本班算完时还没开球、本班没出预测：照旧是缺口（T190 第 231 行），哪怕以前发布过
        assert gap(_previous_day_case(session, feed, generated=before_kickoff, earlier=True, excluded=False))
