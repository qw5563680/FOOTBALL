"""T270. Entirely synthetic tables, predictions and static databases."""

import ast
import csv
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from zucai.predict.goal_pricing import exam_extras
from zucai.predict.goal_pricing import exam_handicap as ah

OLD = "t148-v1"
FD = "fd:E0:20260903:home:away"
STAMP = "2026-09-03T17:00:00Z"
ROW = {
    "Div": "E0",
    "Date": "03/09/2026",
    "Time": "18:00",
    "HomeTeam": "Home",
    "AwayTeam": "Away",
    "FTHG": "1",
    "FTAG": "0",
    "FTR": "H",
    "AvgCH": 1.5,
    "AvgCD": 3,
    "AvgCA": 6,
    "PSCH": 2,
    "PSCD": 4,
    "PSCA": 5,
    "AHh": -0.5,
    "AvgAHH": 2,
    "AvgAHA": 2,
    "MaxAHH": 2.2,
    "MaxAHA": 10,
    "AHCh": -0.5,
    "AvgCAHH": 1.75,
    "AvgCAHA": 2.25,
    "AvgC>2.5": 2,
    "AvgC<2.5": 2,
}


def _inputs(root, *, row=None, fixtures=None, prices=(), ids=(FD,), score=(1, 0)):
    tables, folder, db = root / "tables", root / "run", root / "feeds #1.db"
    tables.mkdir()
    folder.mkdir()
    (tables / "E2-2627.csv").write_text("not a table")
    (tables / "E0-notes.txt").write_text("not an input")
    with (tables / "E0-2627_stamp.csv").open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, ROW)
        writer.writeheader()
        writer.writerow(dict(ROW, FTAG="", AvgAHH=80))
        writer.writerow(row if row is not None else ROW)
    with closing(sqlite3.connect(db)) as con:
        con.executescript("""
        CREATE TABLE matches (match_id TEXT, league, kickoff_utc, counterpart_id);
        CREATE TABLE closing_odds (match_id TEXT, bookmaker, pool, h, d, a);
        """)
        con.executemany(
            "INSERT INTO matches VALUES (?,?,?,?)",
            fixtures if fixtures is not None else [(FD, "英超", STAMP, None)],
        )
        con.executemany("INSERT INTO closing_odds VALUES (?,?,?,?,?,?)", prices)
        con.commit()
    (folder / "summary.json").write_text('{"selected":"t164-a"}')
    with (folder / "predictions.jsonl").open("w") as out:
        for key in ids:
            data = dict(
                match_id=key,
                kickoff_utc=STAMP,
                actual=dict(home_goals=score[0], away_goals=score[1]),
                predictions={
                    OLD: {"score_matrix": [[0.3, 0.1], [0.6, 0]]},
                    "t164-a": {"score_matrix": [[0, 0.7], [0.3, 0]]},
                },
            )
            print(json.dumps(data), file=out)
    return [str(folder), "--database", str(db), "--tables", str(tables), "--out"]


def _files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _run(root, **kw):
    ah.main([*_inputs(root, **kw), str(root / "out")])
    return json.loads((root / "out/exam_handicap.json").read_bytes())


@pytest.mark.parametrize(
    "margin,line,home,away",
    [
        (0, 0, 1, 1),
        (1, -1, 1, 1),
        (-1, 1, 1, 1),
        (0, 0.25, 1.45, 0.5),
        (0, -0.25, 0.5, 1.55),
        (1, -0.75, 1.45, 0.5),
        (-1, 0.75, 0.5, 1.55),
        (1, -0.25, 1.9, 0),
        (-1, 0.25, 0, 2.1),
        (1, -1.25, 0.5, 1.55),
        (-1, 1.25, 1.45, 0.5),
        (2, -1.5, 1.9, 0),
    ],
)
def test_hand_settlements(margin, line, home, away):
    paid = ah._returns(ah._shares({margin: 1}, line), (1.9, 2.1))
    assert paid == pytest.approx((home, away))


def test_tie_threshold_and_whole_days():
    q = dict(line=-0.5, prices=(2.1, 2.1))
    even = {1: 0.5, 0: 0.5}
    pick = ah._pick(even, q, (0, 2.1))
    assert pick["side"] == "home" and pick["expected"] == 1.05 and not pick["picked"]
    assert ah._pick(even, dict(q, prices=(2.1, 2.10001)), (0, 2.1))["picked"]
    row = ah._series([("d1", 0), ("d2", 1), ("d2", 2), ("d3", 0.5)])
    assert row["bets"] == 4 and row["days"] == 3 and row["mean"] == 87.5
    assert row["interval"] == exam_extras._interval(
        {"d1": [0], "d2": [1, 2], "d3": [0.5]},
        lambda days: 100 * sum(map(sum, days)) / sum(map(len, days)),
    )


def test_fair_and_earlier_line():
    fair = ah._fair(dict(line=-0.5, prices=(1.75, 2.25)), (2, 2))
    assert ah._shares(fair, -0.5)[0] == pytest.approx((1 / 1.75) / (1 / 1.75 + 1 / 2.25), abs=1e-7)
    # Move from zero to -0.5. An early home price of 2 still refunds every draw.
    assert ah._returns(ah._shares(fair, 0), (2, 2))[0] == pytest.approx(2 * 0.5625 + 0.23600776235)
    # Level at closing. At the earlier +0.25 a draw wins half and pushes half.
    neutral = ah._fair(dict(line=0, prices=(1.9, 1.9)), (2, 2))
    mu = 2.6740603137 / 2
    draw = sum((math.exp(-mu) * mu**k / math.factorial(k)) ** 2 for k in range(16))
    assert ah._returns(ah._shares(neutral, 0.25), (2, 2))[0] == pytest.approx(
        1 + draw / 2, abs=1e-8
    )
    # Unequal total prices: 1 / 1.6 against 1 / 2.4 leaves a 0.6 chance of three goals or more.
    row = dict(ROW, AHh=0.25, AHCh=0, AvgCAHH=1.9, AvgCAHA=1.9)
    row.update({"AvgC>2.5": 1.6, "AvgC<2.5": 2.4})
    mu = 3.1053785973 / 2
    draw = sum((math.exp(-mu) * mu**k / math.factorial(k)) ** 2 for k in range(16))
    for score in ((1, 0), (0, 2)):
        game = ah._record(FD, FD, ("day", score, {OLD: {1: 1}}), "英超", row)
        assert game["models"][OLD]["early"]["closing_value"] == pytest.approx(1 + draw / 2)
    assert ah._fair(dict(line=-20, prices=(2, 2)), (2, 2)) is None


def test_immutable_repeatable_and_same_pick_for_maximum(tmp_path):
    args = _inputs(tmp_path)
    before = _files(tmp_path)
    one, two = tmp_path / "one", tmp_path / "two"
    ah.main([*args, str(one)])
    ah.main([*args, str(two)])
    assert _files(one) == _files(two)
    assert {p: b for p, b in _files(tmp_path).items() if p.parts[0] not in {"one", "two"}} == before
    for bad in (one, tmp_path / "run/results", tmp_path / "tables/deep/out"):
        with pytest.raises((ValueError, FileExistsError)):
            ah.main([*args, str(bad)])
    result = json.loads((one / "exam_handicap.json").read_bytes())
    c = result["coverage"]
    assert c["finished"] == c["matched"] == c["direct"] == 1
    assert c["first_day"] == c["last_day"] == "2026-09-04" and c["leagues"] == {"英超": 1}
    record = json.loads((one / "bets.jsonl").read_bytes())
    assert record["match_id"] == record["prediction_id"] == FD
    assert record["early"]["prices"] == [2, 2] and record["closing"]["line"] == -0.5
    assert set(record["models"]) == {OLD}
    pick = record["models"][OLD]["early"]
    assert pick["side"] == "home" and pick["paid"] == 2 and pick["expected"] == 1.2
    assert pick["closing_value"] == pytest.approx(1.125)
    model = result["models"][OLD]
    assert model["early"]["home"]["mean"] == model["early"]["preferred"]["mean"] == 200
    assert model["early"]["away"]["mean"] == 0
    assert model["closing"]["selected"]["bets"] == 0  # 0.6 * 1.75 == 1.05
    assert model["values"]["blind"]["mean"] == pytest.approx(100)
    top = model["maximum"]
    assert top["paid"]["mean"] == pytest.approx(220)
    assert top["payout"] == pytest.approx(100 / (1 / 2.2 + 1 / 10))
    assert top["value"]["mean"] == pytest.approx(123.75)
    assert top["blind"]["mean"] == pytest.approx(50 * (2.2 * 0.5625 + 10 * 0.4375))
    assert model["accuracy"]["model"] == pytest.approx(-math.log(0.6))
    assert model["accuracy"]["market"] == pytest.approx(-math.log(0.5625))
    assert model["accuracy"]["gap"]["mean"] == pytest.approx(math.log(0.5625 / 0.6))
    assert model["accuracy"]["coin"] == math.log(2)
    report = (one / "exam_handicap.md").read_text()
    assert all(
        term in report for term in ("注数太少", "按最高价", "收盘平均价（对照）", "这一科　过")
    )
    # The verdict lines are what people quote, so they carry the warning too.
    assert "- 甲　这批看得出能赚。注数太少\n- 乙　照收盘看，押的价是值的。注数太少\n" in report
    assert "t164-a" not in report


def test_gate_before_calculation_and_selected_only(tmp_path):
    args = _inputs(tmp_path)
    out = tmp_path / "out"
    for suffix in ("pre", "v1"):
        file = tmp_path / f"run/goal_pricing_t164-{suffix}.json"
        file.write_text('{"model_version":"t164-pre"}')
        with pytest.raises(ValueError, match="只能算"):
            ah.main([*args, str(out), "--model", "t164-v1"])
        assert not out.exists()
    file.write_text('{"model_version":"t164-v1"}')
    ah.main([*args, str(out), "--model", "t164-v1"])
    result = json.loads((out / "exam_handicap.json").read_bytes())
    assert set(result["models"]) == {OLD, "t164-a"}
    assert result["models"]["t164-a"]["early"]["selected"]["mean"] == 0


@pytest.mark.parametrize("reverse", [False, True])
def test_partial_book_subset_and_both_counterpart_directions(tmp_path, reverse):
    fixtures = [
        ("jc:1", "英超", "2026-09-04T23:59:00Z", None if reverse else "apif:1"),
        ("apif:1", "英超", STAMP, "jc:1" if reverse else None),
        ("jc:2", "英超", STAMP, None),
        ("jc:3", "英超", "2026-09-01T23:59:00Z", None),
        ("jc:4", "英冠", STAMP, None),
    ]
    prices = [(f"jc:{n}", "Avg", "had", 1.5, 3, 6) for n in range(1, 5)]
    prices.extend([("jc:2", "PS", "had", 2, 4, 5.01), ("jc:1", "PS", "hhad", 1, 2, 3)])
    c = _run(
        tmp_path,
        fixtures=fixtures,
        prices=prices,
        ids=("apif:1",),
        row=dict(ROW, HomeTeam="Renamed", AwayTeam="Another"),
    )["coverage"]
    assert c["by_price"] == c["matched"] == 1
    line = json.loads((tmp_path / "out/bets.jsonl").read_bytes())
    assert line["match_id"] == "jc:1" and line["prediction_id"] == "apif:1"


@pytest.mark.parametrize(
    "reason,kwargs",
    [
        (
            "no_prices",
            dict(
                fixtures=[], row={k: v for k, v in ROW.items() if not k.startswith(("PS", "AvgC"))}
            ),
        ),
        (
            "after_cutoff",
            dict(
                fixtures=[("x", "英超", "2026-09-02T23:00:00Z", None)],
                prices=[("x", "Avg", "had", 1.5, 3, 6.01)],
            ),
        ),
        (
            "through_cutoff",
            dict(fixtures=[("x", "英超", STAMP, None)], prices=[("x", "Max", "had", 1.5, 3, 6)]),
        ),
        (
            "ambiguous",
            dict(
                fixtures=[("x", "英超", STAMP, None), ("y", "英超", STAMP, None)],
                prices=[("x", "PS", "had", 2, 4, 5), ("y", "Avg", "had", 1.5, 3, 6)],
            ),
        ),
        ("no_prediction", dict(ids=("unknown",))),
        ("multiple_predictions", dict(fixtures=[(FD, "英超", STAMP, "jc:1")], ids=(FD, "jc:1"))),
        ("score_mismatch", dict(score=(0, 1))),
    ],
)
def test_do_not_guess(tmp_path, reason, kwargs):
    result = _run(tmp_path, **kwargs)
    c = result["coverage"]
    assert c[reason] == 1 and c["finished"] == 1 and not c["matched"]
    assert c["unmatched"] == int(reason in ("after_cutoff", "through_cutoff"))
    assert not (tmp_path / "out/bets.jsonl").read_bytes()
    assert result["models"][OLD]["conclusions"]["verdict"] == "没过，继续只记账"


@pytest.mark.parametrize("field,value", [("AvgC<2.5", ""), ("AHCh", -20), ("AvgCAHH", "bad")])
def test_unpriceable_only_removes_valuation(tmp_path, field, value):
    m = _run(tmp_path, row={**ROW, field: value, "MaxAHH": ""})["models"][OLD]
    assert m["early"]["selected"]["bets"] == m["values"]["missing"] == m["maximum"]["missing"] == 1
    assert m["values"]["selected"]["bets"] == m["maximum"]["paid"]["bets"] == 0


def test_only_closing_and_half_line_filter(tmp_path):
    m = _run(tmp_path, row=dict(ROW, AHh=""))["models"][OLD]
    assert not m["early"]["home"]["bets"]
    assert m["closing"]["home"]["bets"] == m["accuracy"]["gap"]["bets"] == 1
    other = ah._record(FD, FD, ("day", (1, 0), {OLD: {1: 1}}), "英超", dict(ROW, AHCh=-0.75))
    assert ah._accuracy([other], OLD)["gap"]["bets"] == 0


def test_conclusion_boundaries():
    def words(paid, lower, value, gap, highest=100, top=100):
        return ah._conclusions(
            dict(payout=93.3, selected=dict(bets=502, mean=paid, interval=[lower, 110])),
            dict(blind=dict(mean=94.1), selected=dict(interval=[value, 110])),
            gap,
            dict(paid=dict(mean=top), value=dict(interval=[highest, 110])),
        )

    assert words(94.5, 86.1, 93.6, [0.0014, 0.0386]) == dict(
        paid="还是赔", value="和闭着眼分不出", loss="不如盘口", verdict="没过，继续只记账"
    )
    assert words(93.3, 90, 94.1, [-0.1, 0.1])["paid"] == "不如闭着眼"
    assert words(95, 94, 94.2, [0, 0.1])["paid"] == "强一点，还是赔"
    assert words(100, 100, 100, [-0.2, 0]) == dict(
        paid="看不出能不能赚",
        value="比闭着眼强，还不到不赔",
        loss="分不出",
        verdict="没过，继续只记账",
    )
    assert words(100, 99, 100.1, [-0.2, -0.1])["verdict"] == "过"
    assert words(105, 101, 102, [-0.2, -0.1])["paid"] == "这批看得出能赚"
    assert (
        words(99, 98, 101, [-0.2, -0.1], 101)["verdict"] == "没过，继续只记账。要挑到好价才可能赚"
    )
    assert words(99, 98, 101, [-0.2, -0.1], 101, 99)["verdict"] == "没过，继续只记账"


def test_a_hundred_bets_are_enough():
    assert (ah._few(dict(bets=99)), ah._few(dict(bets=100))) == ("。注数太少", "")


def test_no_model_or_selection_imports():
    for node in ast.walk(ast.parse(Path(ah.__file__).read_text())):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names]
            if isinstance(node, ast.ImportFrom):
                names.append(node.module or "")
            assert not any(
                part.startswith(("t164_", "t157_", "formal"))
                for name in names
                for part in name.split(".")
            )


def test_highest_price_cannot_add_a_pick(tmp_path):
    result = _run(tmp_path, row=dict(ROW, AvgAHH=1.75, MaxAHH=4))
    model = result["models"][OLD]
    assert model["early"]["preferred"]["bets"] == model["maximum"]["available"] == 1
    assert not model["early"]["selected"]["bets"]
    assert not model["maximum"]["paid"]["bets"] and not model["maximum"]["value"]["bets"]


def test_duplicate_input_and_invalid_forecast_do_not_publish(tmp_path):
    args = _inputs(tmp_path)
    out = tmp_path / "out"
    path = tmp_path / "tables/E0.csv"
    path.write_bytes((tmp_path / "tables/E0-2627_stamp.csv").read_bytes())
    with pytest.raises(ValueError, match="多行"):
        ah.main([*args, str(out)])
    assert not out.exists()
    replay = tmp_path / "run/predictions.jsonl"
    row = json.loads(replay.read_bytes())
    row["predictions"][OLD]["score_matrix"][1][0] = 0.59
    replay.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="比分表"):
        ah.main([*args, str(out)])
    assert not out.exists()
