"""T284: eight small fixes. No request, no forecast changes."""

import copy
import json
import os
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest

import test_apif_ingest as apif
import test_t215_shootout_points as shootouts
from test_fd_stats_links import FD_ID, ingest, mutate
from test_fd_stats_links import setup as setup
from test_sfc_report import build
from test_sfc_report import complete_issue as complete_issue
from test_t191_sfc_draws_collect import FULL, ITEMS, page, seed_complete
from test_t191_sfc_draws_collect import replay as replay
from test_t213_hand_lists import result, ruled, season, section
from test_t273_monthly import AT, _books, _draw, _draws, _freeze, _game
from zucai import sfc_draws as draws
from zucai.db import get_engine, init_db, session_scope, upsert_match
from zucai.fd_stats_links import validate_fd_links
from zucai.forecast_coverage import _pool_label
from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.identity_gate_evidence import outcome
from zucai.models import MatchKickoffMove, Team
from zucai.predict.pooled import POOL, POOL_FITTING_METHOD
from zucai.report.sfc import _markdown, _model_label
from zucai.scoreboard import monthly, monthly_render
from zucai.sources.apif_ingest import import_apif_games


# 1. The lottery report and the daily digest use one word for a standby forecast.
@pytest.mark.parametrize(
    "pool, method, label, word",
    [
        ("英格兰杯赛", POOL_FITTING_METHOD, "P2 实验", "P2 实验"),
        ("英格兰杯赛", POOL_FITTING_METHOD, "P2 可用", "正式预测"),
        (POOL, POOL_FITTING_METHOD, "P2 实验", "正式预测"),
        ("英超", "penaltyblog_slsqp", "P2 实验", "正式预测"),
        ("英超", "penaltyblog_slsqp", "可用（旧规，考核中）", "正式预测"),
    ],
)
def test_both_reports_name_a_standby_forecast_alike(complete_issue, pool, method, label, word):
    forecast = dict(
        formal_model=DIXON_COLES,
        p2_label=label,
        model_definition=dict(league=pool, fitting_method=method),
        metadata=dict(pooled=method == POOL_FITTING_METHOD),
    )
    digest = {}
    _pool_label(digest, forecast)
    assert (digest.get("p2_label") or "正式预测") == word
    report = build(*complete_issue)
    report["forecast_batch"].update(formal_model=DIXON_COLES, formal_model_version=None)
    for row in report["rows"]:
        row.update({k: forecast[k] for k in ("p2_label", "model_definition")})
    lines = [line for line in _markdown(report).decode().splitlines() if line.startswith("|1|")]
    assert len(lines) == 1 and lines[0].endswith(f"|{word}|")


def test_new_model_and_older_batches_keep_their_stored_word():
    assert _model_label(dict(p2_label="实验"), dict(formal_model=GOAL_PRICING)) == "实验"
    assert _model_label(dict(p2_label="P2 实验"), {}) == "P2 实验"
    assert _model_label({}, {}) == "P2 实验"


# 2. Zero sales on the other site mean that it never filled them in.
@pytest.mark.parametrize("count", [b"1129", b"1130"])
def test_zero_sales_are_listed_apart_and_still_read_again(replay, count):
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.pages[1] = page(1, ITEMS, total=len(ITEMS))
    empty = FULL.replace("19,886,438元".encode("gb18030"), "0元".encode("gb18030"))
    assert empty != FULL
    replay.checks["26178"] = empty.replace(b"1129", count)
    assert replay.run()["last_run"]["check"] == 1
    report = draws.report(replay.root)
    differs = count != b"1129"
    assert report["500网不一致期数"] == int(differs)
    assert [*report["500网差异"].get("26178", {})] == ["任九注数"] * differs
    assert [*report["500网没给销售额"]["26178"]] == ["任九销售额"]
    replay.sleep(86400)
    replay.checks["26178"] = FULL
    assert replay.run()["last_run"]["check"] == 1
    report = draws.report(replay.root)
    assert report["500网差异"] == report["500网没给销售额"] == {}


@pytest.mark.parametrize(
    "key, official, check, blank",
    [
        ("任九销售额", "21,465,214", "0", True),
        ("14场销售额", "18,334,562", "0", True),
        ("任九销售额", "21,465,214", "21,465,215", False),
        ("任九销售额", "0", "21,465,214", False),
        ("任九销售额", None, "0", False),
        ("任九销售额", "21,465,214", None, False),
        ("任九销售额", "21,465,214", "—", False),
        ("任九注数", "8,887", "0", False),
        ("奖池余额", "8,887", "0", False),
    ],
)
def test_only_missing_sales_count_as_not_given(key, official, check, blank):
    assert draws._not_given(key, dict(official=official, check=check)) is blank


# 3. A hand-entered result with its sides turned.
@pytest.mark.parametrize(
    "sides, answer", [(("乙", "甲"), ("added", "ok")), (("甲", "乙"), ("added_turned", "problem"))]
)
def test_added_result_on_the_wrong_ground_is_reported(sides, answer):
    # 乙 has played away to 甲 but not at home: the missing match is 乙 against 甲.
    rows = season("中超", 2025, [(1, 2), (2, 3), (3, 1), (3, 2), (1, 3)])
    zones = {("中超", "2025"): ruled(result("fd:forfeit", *sides, "2025-05-01T12:00Z"))}
    report = section(rows, zones)
    (entry,) = report["adjustments"]
    assert (entry["outcome"], entry["status"]) == answer
    assert report["problem_counts"]["adjustments"] == int(answer[1] == "problem")
    # With only one meeting so far nothing can be said.
    (entry,) = section(rows[1:], zones)["adjustments"]
    assert entry["outcome"] == "added"


# 4. A renamed club keeps its links through its old name; a lost name is spelled out.
def test_renamed_linked_club_needs_its_old_name(setup):
    database, _, _ = setup
    assert ingest(setup) == {"inserted": 16, "rejected": 0}

    def check(name, aliases, *, third=()):
        for row in ((name, json.dumps(aliases), 1), ("第三队", json.dumps(third), 3)):
            mutate(database, "UPDATE teams SET name=?, aliases=? WHERE id=?", row)
        with sqlite3.connect(database) as db:
            validate_fd_links(db)

    check("新名", ["主队"])
    for aliases, third in (([], []), (["主队"], ["主队"])):
        with pytest.raises(ValueError, match="FD 正式别名未唯一映射到既有规范球队") as caught:
            check("新名", aliases, third=third)
        assert str(caught.value).endswith(f"：关联 {FD_ID} 的「主队」")


# 5. One match, two rows, the score on one of them.
def _pair(lottery="finished", provider="scheduled", scores=(("jc:20", 2, 1),), **changes):
    row = dict(
        match_id="jc:20",
        source="jc",
        league="测试联赛",
        home_team_id=1,
        away_team_id=2,
        kickoff_utc="2026-10-20T12:00:00Z",
        status=lottery,
        counterpart_id="apif:10",
    )
    other = dict(row, match_id="apif:10", source="apif", status=provider, counterpart_id=None)
    other.update(changes)
    return dict(
        matches={r["match_id"]: r for r in (row, other)},
        results={m: dict(match_id=m, home_goals=h, away_goals=a) for m, h, a in scores},
    )


def test_unplayed_copy_follows_the_row_with_the_score():
    state = _pair()
    untouched = copy.deepcopy(state)
    row, score = outcome(state, "apif:10")
    assert (row["match_id"], row["status"]) == ("apif:10", "finished")
    assert (score["home_goals"], score["away_goals"]) == (2, 1)
    assert state == untouched
    mirrored = _pair("scheduled", "finished", (("apif:10", 2, 1),))
    assert outcome(mirrored, "apif:10") == (row, dict(score, match_id="apif:10"))
    before = outcome(_pair("scheduled", "scheduled", ()), "apif:10")
    assert before[0]["status"] == "scheduled" and before[1] is None


@pytest.mark.parametrize(
    "state",
    [
        _pair(provider="cancelled"),
        _pair(provider="finished"),
        _pair(provider="finished", scores=(("jc:20", 2, 1), ("apif:10", 1, 1))),
        _pair(scores=(("jc:20", 2, 1), ("apif:10", 2, 1))),
        _pair(scores=()),
        _pair(league="别的赛事"),
        _pair(home_team_id=2, away_team_id=1),
        _pair(kickoff_utc="2026-10-20T15:00:01Z"),
    ],
)
def test_real_contradictions_stay_refused(state):
    with pytest.raises(ValueError, match="contradictory replay fixture owners"):
        outcome(state, "apif:10")


# 6. A moved kickoff names its page, never the folder of the machine that read it.
@pytest.mark.parametrize(
    "location, stored",
    [
        ("/tmp/job/raw/api-football/2026-12-31/page.json", "api-football/2026-12-31/page.json"),
        ("X:\\job\\raw\\sporttery\\2026-12-31\\page.json", "page.json"),
        ("release:pack/a.zip#api-football/2026-12-31/page.json",) * 2,
        ("https://trade.500.com/jczq/",) * 2,
        ("", ""),
    ],
)
def test_every_writer_stores_the_page_without_its_folder(tmp_path, monkeypatch, location, stored):
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    engine = get_engine(tmp_path / "feeds.db")
    init_db(engine)
    fields = dict(source="apif", league="英超", status="scheduled", writer="apif_schedule")
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队", aliases=[]), Team(id=2, name="客队", aliases=[])])
        session.flush()
        for day in ("2026-12-30", "2026-12-31"):
            upsert_match(
                session,
                match_id="apif:10",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=f"{day}T12:00:00Z",
                captured_utc="2026-12-29T00:00:00Z",
                raw_location=location,
                **fields,
            )
        (move,) = session.query(MatchKickoffMove)
        assert move.raw_location == stored
    engine.dispose()


@pytest.mark.parametrize(
    "job, stored",
    [
        ("apis", "stats-raw-7-2.zip#api-football/2026-12-31/page.json"),
        ("collect", "state/catalogue/7-2/backfill/api-football/2026-12-31/page.json"),
    ],
)
def test_schedule_page_keeps_its_place_in_the_archive(tmp_path, monkeypatch, job, stored):
    for name, value in dict(ID="7", ATTEMPT="2").items():
        monkeypatch.setenv(f"GITHUB_RUN_{name}", value)
    monkeypatch.setenv("GITHUB_JOB", job)
    engine = get_engine(tmp_path / "feeds.db")
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(Team(name=n) for n in ("北港", "东岸", "南川", "西山"))
        for days in (0, 1):
            game = apif.game(status="NS", full=None, half=None)
            import_apif_games(
                session,
                [replace(game, kickoff_utc=apif.WHEN + timedelta(days=days))],
                seen=apif.WHEN - timedelta(hours=9 - days),
                assume=None,
                aliases=apif.SAMPLE["aliases"],
                origin_sha256="a" * 64,
                origin_location="/tmp/job/raw/api-football/2026-12-31/page.json",
            )
        (move,) = session.query(MatchKickoffMove)
        assert (move.writer, move.raw_location) == ("apif_schedule", stored)
    engine.dispose()


# 7. No test leaves something behind for the next one.
@pytest.mark.parametrize("turn", [1, 2])
def test_database_setting_does_not_reach_the_next_test(turn):
    assert os.environ.get("ZUCAI_DB") != "left-behind.db"
    os.environ["ZUCAI_DB"] = "left-behind.db"


def test_shared_standings_sample_stays_as_written():
    before = copy.deepcopy(shootouts.GAMES)
    shootouts.test_motivation_cache_waits_for_penalties_and_separates_revisions()
    assert shootouts.GAMES == before


# 8. The monthly page loses one block at most and never calls old numbers current.
@pytest.mark.parametrize("damage", ["cut", "no clock", "no list", "no report"])
def test_one_damaged_lottery_report_costs_only_its_own_section(tmp_path, damage):
    _books(tmp_path, [_game(1)])
    folder = _freeze(tmp_path, "26161")
    _draws(tmp_path, _draw("26161"))
    manifest = folder / "manifest.json"
    text = manifest.read_text()
    if damage == "no report":
        (folder / "sfc.json").unlink()
    else:
        manifest.write_text(
            {
                "cut": text[:-20],
                "no clock": text.replace('"generated_utc"', '"generated"'),
                "no list": "[]",
            }[damage]
        )
    monthly.update(tmp_path, [], AT)
    data = json.loads((tmp_path / "scoreboard/monthly.json").read_bytes())["months"]["2026-12"]
    assert data["count"] == 1 and "sfc" not in data


@pytest.mark.parametrize("hours, late", [(24, False), (25, True)])
def test_digest_says_how_far_an_old_monthly_page_counted(tmp_path, hours, late):
    _books(tmp_path, [_game(1)])
    monthly.update(tmp_path, [], AT)
    text = "\n".join(monthly_render.section(tmp_path, AT + timedelta(hours=hours), None))
    assert ("12 月到现在，报了 1 场" in text) is not late
    assert ("- 这张表只数到北京时间 2026-12-03 11:00，后面的还没数进去。" in text) is late
