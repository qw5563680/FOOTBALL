"""T274: draws and kinds of competitions, on synthetic finished games only."""

import json
import math
from datetime import date

import pytest

from test_t257_exam_extras import run as run
from zucai.predict.goal_pricing import exam_extras as exam

NEW, OLD = "t164-b", "t148-v1"
FLAT = dict(h=0.4, d=0.25, a=0.35)


def _scores(draw, home=None):
    home = (1 - draw) * 0.6 if home is None else home
    return dict(h=home, d=draw, a=1 - draw - home)


def _game(key, new, old=None, odds=(2, 4, 4), result="h", day="2026-08-01", league="英超"):
    prices = dict(zip("hda", odds, strict=True))
    return exam.Game(
        match_id=key,
        day=day,
        odds=prices,
        probabilities={
            NEW: _scores(new),
            OLD: _scores(new if old is None else old),
            "market": exam._market(prices),
        },
        result=result,
        league=league,
    )


def _forecast(league, new, old, result="h", day=date(2026, 8, 1)):
    return exam.Forecast(day, None, "", result, {NEW: new, OLD: old}, league)


def _row(table, source, way):
    (row,) = [r for r in table["lines"] if r["source"] == source and r["way"] == way]
    return row


def test_lines_are_inclusive_fixed_and_only_one_gets_a_verdict():
    assert exam.DRAW_LINES == (0.27, 0.28, 0.29, 0.30) and exam.DRAW_LINE == 0.29
    games = [
        _game("1", 0.29, result="d"),
        _game("2", 0.1 + 0.19),  # 0.29000000000000004
        _game("3", 0.28999999999999992, result="d"),  # one step below 0.29
        _game("4", 0.2899),
        _game("5", 0.30, result="d"),
    ]
    table = exam._draws(games, (NEW,))
    assert (table["matches"], table["days"], table["draws"]) == (5, 1, 3)
    assert [_row(table, NEW, w)["matches"] for w in exam.DRAW_LINES] == [5, 5, 4, 1]
    main = _row(table, NEW, 0.29)
    assert main["draws"] == 3
    assert main["expected_own"] == pytest.approx(1.17)
    assert main["expected_market"] == pytest.approx(1.0)  # four games at 25%
    assert main["threshold"] == 4 and main["skill"] == "多中了一些，仍看不出本事"
    # The odds are at 25% on every game, so no line of theirs is reached.
    assert all(_row(table, "market", w)["matches"] == 0 for w in exam.DRAW_LINES)
    judged = [(r["source"], r["way"]) for r in table["lines"] if "skill" in r]
    assert judged == [(NEW, 0.29)]


def test_first_choice_on_the_called_games_splits_ties():
    games = [
        _game("1", 0.3, result="h"),  # home 0.42 is the first choice
        _game("2", 0.4, result="d"),  # draw 0.40 beats home 0.36
    ]
    assert _row(exam._draws(games, (NEW,)), NEW, 0.30)["first_choice"] == 2
    assert exam._first_choice(dict(h=0.4, d=0.4, a=0.2), "d") == 0.5
    assert exam._first_choice(dict(h=0.4, d=0.4, a=0.2), "a") == 0
    # The odds share a first choice too: 2.5 on both the draw and the away team.
    tied = exam._draws([_game("1", 0.3, odds=(5, 2.5, 2.5), result="d")], (NEW,))
    assert _row(tied, "market", 0.30)["first_choice"] == 0.5


def test_equal_numbers_break_ties_by_id_and_resample_every_day():
    # Twenty games on two days, one twentieth is one game each.
    games = [_game(f"{i:02d}", 0.25, 0.25, day="2026-08-02") for i in range(17)]
    games += [
        _game("90", 0.33, 0.2, result="d"),
        _game("9", 0.33, 0.2, result="a"),  # "9" sorts before "90"; an upset, but no draw
        _game("a", 0.2, 0.2, odds=(4, 2, 4), result="d"),
    ]
    table = exam._draws(games, (NEW, OLD))
    assert table == exam._draws(games[::-1], (NEW, OLD))
    new, old, market = table["equal"]
    assert [row["matches"] for row in (new, old, market)] == [1, 1, 1]
    assert (new["draws"], old["draws"], market["draws"]) == (0, 0, 1)
    assert market["expected_own"] == market["expected_market"] == pytest.approx(0.5)
    by_name = {(c["left"], c["right"]): c for c in table["comparisons"]}
    assert set(by_name) == {(NEW, OLD), (NEW, "market"), (OLD, "market")}
    pair = by_name[NEW, "market"]
    # The odds caught one on 1 August. 2 August has no pick but is still resampled.
    assert pair["difference"] == -1 and pair["interval"] == [-2, 0]
    assert pair["overlap"] == 0 and pair["verdict"] == "分不出谁强"
    assert by_name[NEW, OLD]["difference"] == 0


def test_draw_or_not_is_scored_apart_from_which_side_wins():
    # Same draw chance, opposite sides. Draws cannot be told apart, the result can.
    left, right = _scores(0.3, home=0.6), _scores(0.3, home=0.1)
    forecasts = {
        "1": _forecast("英超", left, right),
        "2": _forecast("英超", left, right, "d", date(2026, 8, 2)),
    }
    senses, kinds = exam._by_pair(forecasts, [], (NEW, OLD))
    assert [(r["left"], r["right"]) for r in senses] == [
        (NEW, OLD),
        (NEW, "market"),
        (OLD, "market"),
    ]
    assert senses[0]["matches"] == 2 and senses[0]["draws"] == 1
    assert senses[0]["expected"] == pytest.approx([0.6, 0.6])
    assert senses[0]["difference"] == pytest.approx(0)
    assert senses[1]["matches"] == 0 and senses[1]["interval"] is None
    league = kinds[0]
    assert (league["kind"], league["matches"], league["hits"]) == ("league", 2, [1, 0])
    assert league["draws"] == 1 and league["expected"] == pytest.approx([0.6, 0.6])
    # Only the home win separates them: ln(0.1) - ln(0.6), over two games.
    assert league["difference"] == pytest.approx(100 * math.log(0.1 / 0.6) / 2)
    assert league["interval"] == pytest.approx([100 * math.log(0.1 / 0.6), 0])


def test_negative_gap_means_the_left_source_is_better_and_days_stay_whole():
    good, bad = _scores(0.4), _scores(0.2)
    rows = [
        ("d1", good, bad, "d"),
        ("d1", good, bad, "d"),
        ("d2", good, bad, "d"),
    ]
    gap = exam._loss_gap(rows)
    assert gap["matches"] == 3
    assert gap["difference"] == pytest.approx(-100 * math.log(2))
    assert gap["interval"] == pytest.approx([-100 * math.log(2)] * 2)
    named = dict(left=NEW, right="market", **gap)
    assert exam._gap(named) == ("-69.3（-69.3 到 -69.3）", f"{NEW}更准")
    assert exam._gap({**named, "interval": [-1, 1]})[1] == "分不出"
    assert exam._gap({**named, "interval": [-1, 0]})[1] == "分不出"
    assert exam._gap({**named, "interval": [0.1, 1]})[1] == "赔率更准"
    assert exam._gap({**named, "matches": 0, "interval": None}) == ("—", "没有样本")
    # One better and one worse on the same day cancel, whichever days are drawn.
    mixed = exam._loss_gap([("d1", good, bad, "d"), ("d1", bad, good, "d")])
    assert mixed["interval"] == pytest.approx([0, 0])


def test_zero_chance_is_finite():
    gap = exam._loss_gap([("d1", dict(h=1, d=0, a=0), FLAT, "d")])
    assert math.isfinite(gap["difference"]) and gap["difference"] > 3000


def test_every_kind_is_counted_once_and_named():
    leagues = dict(英超="league", 德国杯="cup", 欧冠="uefa", 欧国联="national", 亚冠精英="other")
    forecasts = {k: _forecast(k, _scores(0.3), _scores(0.2)) for k in [*leagues, ""]}
    games = [_game(k, 0.3, league=k) for k in leagues]
    senses, rows = exam._by_pair(forecasts, games, (NEW, OLD))
    assert senses[0]["draws"] == 0 and senses[0]["expected"] == pytest.approx([1.8, 1.2])
    assert rows[1]["draws"] == 0 and rows[1]["expected"] == pytest.approx([0.3, 0.2])
    assert [row["kind"] for row in rows] == [*exam.KINDS] * 3
    counted = {(r["left"], r["right"], r["kind"]): r["matches"] for r in rows}
    for kind in exam.KINDS:
        # A row without a competition name lands in the last kind and stays visible.
        assert counted[NEW, OLD, kind] == (2 if kind == "other" else 1)
        assert counted[NEW, "market", kind] == counted[OLD, "market", kind] == 1
    single, _ = exam._by_pair(forecasts, games, (OLD,))
    assert [(r["left"], r["right"]) for r in single] == [(OLD, "market")]


def test_report_keeps_the_earlier_parts_first_and_prints_every_new_row():
    games = [
        _game("1", 0.3, 0.27, result="d"),
        _game("2", 0.2, 0.31, day="2026-08-02", league="欧国联"),
    ]
    forecasts = {
        g.match_id: _forecast(
            g.league,
            g.probabilities[NEW],
            g.probabilities[OLD],
            g.result,
            date.fromisoformat(g.day),
        )
        for g in games
    }
    coverage = dict(
        **dict.fromkeys(("official", "not_paid", "no_odds", "unmatched", "ambiguous"), 0),
        score_mismatch=0,
        start="2026-08-01",
        end="2026-08-02",
        forecasts=2,
        matched=2,
        unmatched_by_league={},
        days=2,
        single_open=0,
        unknown=0,
        mean_return=0.9,
    )
    report = exam._report(games, coverage, [], (NEW, OLD), forecasts)
    json.loads(exam._json(report))
    text = exam._render(report)
    heads = [line for line in text.splitlines() if line.startswith("## ")]
    assert heads == ["## 抓冷门", "## 单关、二串一", "## 平局", "## 分开看各类赛事"]
    draws, kinds = text.split("## 平局")[1].split("## 分开看各类赛事")
    rows = [line for line in draws.splitlines() if line.startswith("| ") and "---" not in line]
    # Three pairs, then per ruler one total, 4 lines x 3 sources and 3 equal-number rows.
    assert len(rows) == 1 + 3 + 1 + 2 * (1 + 12 + 3)
    widths = {line.count("|") for line in rows[:4]}, {line.count("|") for line in rows[4:]}
    assert widths == ({9}, {11})
    rows = [line for line in kinds.splitlines() if line.startswith("| ") and "---" not in line]
    assert len(rows) == 1 + 3 * 5 and {line.count("|") for line in rows} == {12}
    assert sum("没有样本" in line for line in rows) == 9
    assert "market" not in text


def test_command_takes_the_competition_name_from_the_replay(run, tmp_path):
    path = tmp_path / "replay/predictions.jsonl"
    rows = [json.loads(line) | {"league": "德国杯"} for line in path.read_bytes().splitlines()]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    exam.main([*run, str(tmp_path / "out")])
    report = json.loads((tmp_path / "out/exam_extras.json").read_bytes())
    counted = {row["kind"]: row["matches"] for row in report["kinds"]}
    assert counted == dict(league=0, cup=1, uefa=0, national=0, other=0)
    # Three replayed games have an average closing price, only one was on official sale.
    assert [report["draws"][key]["matches"] for key in ("jc", "closing")] == [1, 3]
