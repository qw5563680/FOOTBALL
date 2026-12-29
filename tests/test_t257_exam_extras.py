"""Synthetic finished games only. No replay, odds service or live database."""

import json
import sqlite3
from datetime import date

import pytest

from zucai import daily_picks
from zucai.predict.goal_pricing import exam_extras as exam

OLD = "t148-v1"
MODELS = (OLD,)
KICKOFF = "2026-07-31T17:00:00Z"  # Beijing 1 August, 01:00
CUTOFF = "2026-07-26T23:59:59Z"


def _game(key, model=(0.7, 0.1, 0.2), odds=(2, 4, 4), result="h", day="2026-07-31", **kw):
    prices = dict(zip("hda", odds, strict=True))
    return exam.Game(
        match_id=key,
        day=day,
        odds=prices,
        probabilities={OLD: dict(zip("hda", model, strict=True)), "market": exam._market(prices)},
        result=result,
        home=kw.get("home", f"{key}H"),
        away=f"{key}A",
        single_open=kw.get("single", True),
        known=kw.get("known", True),
    )


@pytest.mark.parametrize(
    ("match_date", "number", "expected"),
    [
        ("2026-08-01", "周五001", "2026-07-31"),
        ("2027-01-01", "周四022", "2026-12-31"),
        ("2026-08-01", "周六002", "2026-08-01"),
        ("2026-08-01", "周日002", "2026-07-26"),
    ],
)
def test_sale_day_never_after_match_day(match_date, number, expected):
    assert exam._sale_day(date.fromisoformat(match_date), number) == expected


def test_exact_tail_and_strict_cutoff():
    # Five fair coins. P(>=4) = 6/32, P(>=5) = 1/32.
    assert exam._threshold([0.5] * 5) == 5
    # Unequal chances. P(both) = .04, P(at least one) = .46.
    assert exam._threshold([0.1, 0.4]) == 2
    assert exam._threshold([0.05]) == 2  # exactly 5% is not below 5%
    assert exam._threshold([]) is None


def test_upsets_two_rankings_include_zero_days_and_count_draws_as_small():
    # All five home favourites have probability 2/3 except 4 (3/4).
    # The absolute minimum ties on 10 and 2. Only 4 has the largest negative gap.
    games = [
        _game("2", (0.4, 0.3, 0.3), (1.5, 6, 6)),
        _game("10", (0.4, 0.3, 0.3), (1.5, 6, 6), "d"),
        _game("4", (0.41, 0.3, 0.29), (1.5, 9, 9), "a", "2026-08-01"),
        _game("1", odds=(1.5, 6, 6)),
        _game("5", odds=(1.5, 6, 6), day="2026-08-02"),
        _game("even", odds=(2, 4, 4)),  # exactly half
        _game("draw", odds=(6, 1.5, 6)),  # most likely result is a draw
    ]
    a = exam._upsets(games, MODELS)
    assert a == exam._upsets(games[::-1], MODELS)
    assert (a["matches"], a["one_sided"], a["days"], a["count"]) == (7, 5, 3, 1)
    assert (a["upsets"], a["big"], a["blind"]) == (2, 1, 0.4)
    assert a["expected_market"] == pytest.approx(4 / 3 + 1 / 4)
    assert a["first"][OLD] == {"hits": 1, "big": 0}
    assert a["first"]["market"] == {"hits": 0, "big": 0}
    (comparison,) = a["comparisons"]
    assert comparison["overlap"] == 0 and comparison["difference"] == 1
    assert comparison["interval"] == [0, 3]  # resample all three days, not just the picked day
    second = a["second"][OLD]
    assert (second["hits"], second["big"]) == (1, 1)
    assert second["expected_market"] == pytest.approx(0.25)
    assert second["expected_model"] == pytest.approx(0.59)
    assert second["threshold"] == 2


def test_away_favourite_rounding_overlap_and_empty_sample():
    games = [_game(str(i), odds=(6, 6, 1.5)) for i in range(3)]
    table = exam._upsets(games, MODELS)
    assert (table["count"], table["upsets"], table["big"]) == (1, 3, 3)
    assert table["comparisons"][0]["overlap"] == 1
    assert table["comparisons"][0]["interval"] == [0, 0]
    empty = exam._upsets([], MODELS)
    assert empty["count"] == 0 and empty["comparisons"][0]["interval"] is None


def test_gap_tie_and_predeclared_reading_of_intervals():
    games = [
        _game("2", (0.4, 0.3, 0.3), (1.5, 6, 6)),
        _game("10", (0.4, 0.3, 0.3), (1.5, 6, 6), "a"),
        _game("1", odds=(1.5, 6, 6)),
    ]
    table = exam._upsets(games, MODELS)
    assert table["second"][OLD]["big"] == 1  # tied gaps, 10 precedes 2
    assert table["comparisons"][0]["verdict"] == "比赔率会抓"
    reverse = [
        _game("1", odds=(1.5, 6, 6), result="a"),
        _game("2", (0.4, 0.3, 0.3), (1.5, 6, 6)),
        _game("3", odds=(1.5, 6, 6)),
    ]
    assert exam._upsets(reverse, MODELS)["comparisons"][0]["verdict"] == "不如赔率"
    assert exam._skill(5, [0.5] * 5, 4)["skill"] == "看得出本事"
    assert "看不出" in exam._skill(4, [0.5] * 5, 4)["skill"]
    assert exam._skill(2, [0.5] * 5, 4)["skill"] == "不如赔率"


def test_single_and_parlay_split_ties_and_use_string_id():
    # The best pair is 10 and 2. The three payouts are 2/2, 4/2 and 0.
    games = [
        _game("3", (0.4, 0.4, 0.2), result="a"),
        _game("2", (0.4, 0.4, 0.2), result="d"),
        _game("10", (0.4, 0.4, 0.2)),
    ]
    picks = exam._picks(games, OLD)
    assert picks["all"]["hits"] == 2 and picks["all"]["return_per_100"] == 100
    assert picks["best_pair"]["return_per_100"] == 200
    assert picks["pairs"]["bets"] == 3 and picks["pairs"]["hits"] == 1
    assert picks["pairs"]["return_per_100"] == pytest.approx(200 / 3)
    assert picks["eligible"]["bets"] == 0
    assert picks["daily_single"]["interval"] is None
    market = exam._picks([_game("1", odds=(2, 4, 2)), _game("2", odds=(2, 4, 2))], "market")
    assert set(market) == {"all", "open", "best_pair", "pairs"}
    assert market["pairs"]["hits"] == 1 and market["pairs"]["return_per_100"] == 100


def test_value_uses_best_product_strictly_above_105_percent_and_open_subset():
    games = [
        _game("a", (0.525, 0.25, 0.225)),  # maximum exactly 1.05
        _game("b", (0.55, 0.3, 0.15), result="d"),  # draw gives 1.20
        _game("c", (0.55, 0.3, 0.15), single=False),
    ]
    table = exam._picks(games, OLD)
    assert table["open"]["bets"] == 2
    assert table["value"]["bets"] == 2 and table["value"]["return_per_100"] == 200
    assert table["value_open"]["bets"] == 1
    assert table["value_open"]["return_per_100"] == 400


def test_daily_uses_real_choose_and_all_eligible_games(monkeypatch):
    called = []
    choose = daily_picks.choose

    def record(legs):
        called.append([item["match_id"] for item in legs])
        assert all(item["parlay_open"] for item in legs)
        return choose(legs)

    monkeypatch.setattr(daily_picks, "choose", record)
    games = [
        _game("2", home="shared", result="a"),
        _game("10", home="shared", single=False),
        _game("3", (0.6, 0.2, 0.2)),  # rounded difference exactly 0.10
        _game("4", (0.599, 0.2, 0.201)),
        _game("5", (0.8, 0.1, 0.1), known=False),
        _game("6", (0.45, 0.45, 0.10), odds=(4, 4, 2)),
    ]
    picks = exam._picks(games, OLD)
    assert called == [["10", "2", "3"]]
    assert picks["all"]["bets"] == 6
    assert picks["daily_single"]["hits"] == 0  # only 2 and 3 open
    assert picks["daily_double"]["return_per_100"] == 400  # 10 + 3, four different teams
    eligible = picks["eligible"]
    assert (eligible["bets"], eligible["hits"], eligible["days"]) == (3, 2, 1)
    assert eligible["expected_model"] == pytest.approx(2)
    assert eligible["expected_market"] == 1.5
    assert eligible["threshold"] == 4
    assert eligible["return_per_100"] == pytest.approx(400 / 3)
    monkeypatch.setattr(daily_picks, "AHEAD", 0.15)
    assert exam._picks(games, OLD)["eligible"]["bets"] == 2


def test_return_weights_bets_but_resamples_only_days_with_bets():
    games = [
        _game("1"),
        _game("2"),
        _game("3", day="2026-08-01", result="a"),
        _game("4", day="2026-08-02", single=False),
    ]
    table = exam._picks(games, OLD)
    assert table["open"]["days"] == 2 and table["open"]["bets"] == 3
    assert table["open"]["return_per_100"] == pytest.approx(400 / 3)
    assert table["open"]["interval"] == [0, 200]
    assert table["pairs"]["days"] == 1 and table["pairs"]["bets"] == 1


def test_fixed_bootstrap_and_return_verdict():
    assert (exam.DRAWS, exam.SEED) == (2000, 3301)
    assert exam._interval({"c": 0, "a": 1, "b": -1}, sum) == [-3, 3]
    for amount, low, expected in [
        (101, 100.1, "这批看得出能赚"),
        (101, 100, "看不出能不能赚"),
        (100, 90, "看不出能不能赚"),
        (99, 90, "强一点，还是赔"),
        (88, 70, "不如闭着眼"),
    ]:
        row = {"return_per_100": amount, "interval": [low, 120]}
        assert exam._return_verdict(row, 88) == expected


def _forecast(key, kickoff=KICKOFF, goals=(1, 0)):
    return {
        "match_id": key,
        "kickoff_utc": kickoff,
        "cutoff_utc": CUTOFF,
        "actual": dict(home_goals=goals[0], away_goals=goals[1]),
        "predictions": {
            OLD: {"probabilities": {"had": {"h": 0.7, "d": 0.2, "a": 0.1}}},
            "t164-a": None,  # no candidate probabilities are needed or usable
        },
    }


def _official(number, **fields):
    return {
        "matchId": number,
        "matchDate": "2026-08-01",
        "matchNumStr": "周五012",
        "allHomeTeam": "主队别名",
        "homeTeam": "主",
        "allAwayTeam": "客队全称",
        "awayTeam": "客队",
        "leagueNameAbbr": "甲级",
        "h": "1.8",
        "d": "3.6",
        "a": "3.6",
        "sectionsNo999": "1:0",
        "winFlag": "H",
        "poolStatus": "Payout",
        "bettingSingle": 1,
        **fields,
    }


def _page(folder, *rows):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "2026-08-01-p1.json"
    path.write_text(json.dumps({"value": {"matchResult": rows}}), encoding="utf-8")
    return path


@pytest.fixture
def run(tmp_path):
    archive = tmp_path / "archive"
    jc = archive / "state/catalogue"
    page = _page(jc / "43539673769-1/jc/2026-08", _official(1))
    page.with_suffix(".json.meta.json").write_bytes(b"not a page")
    _page(jc / "supplement/jc", _official(1))  # same row only counts once
    _page(jc / "supplement/jc/superseded/run", _official(1, h="6"))
    folder, db = tmp_path / "replay", tmp_path / "feeds.db"
    folder.mkdir()
    (folder / "goal_pricing_t164-pre.json").write_text('{"model_version":"t164-pre"}')
    (folder / "summary.json").write_text('{"selected":"t164-a"}')
    rows = [_forecast("a"), _forecast("b"), _forecast("c", goals=(0, 1)), _forecast("d")]
    (folder / "predictions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with sqlite3.connect(db) as con:
        con.executescript("""
            CREATE TABLE teams (id INTEGER, name TEXT, aliases TEXT);
            CREATE TABLE matches (match_id TEXT, home_team_id, away_team_id, kickoff_utc,
                                  counterpart_id);
            CREATE TABLE results (match_id TEXT, available_utc TEXT);
            CREATE TABLE closing_odds (match_id TEXT, bookmaker, pool, h, d, a);
            INSERT INTO teams VALUES (1,'主队','["主队别名"]'), (2,'客队','[]'),
                                     (3,'丙','[]'), (4,'丁','[]');
            INSERT INTO matches VALUES
              ('a',1,2,'2026-07-29T17:00:00Z','a2'),
              ('b',3,4,'2026-07-31T17:00:00Z','b2'),
              ('c',4,3,'2026-07-31T17:00:00Z',NULL),
              ('d',2,3,'2026-07-31T17:00:00Z',NULL),
              ('a2',1,2,'2026-07-29T17:00:00Z',NULL),
              ('b2',3,4,'2026-07-31T17:00:00Z',NULL),
              ('c2',4,3,'2026-07-31T17:00:00Z','c'),
              ('past',1,3,'2026-07-02T11:00:00Z',NULL);
            INSERT INTO results VALUES ('past','2026-07-01T03:00:00Z'),
                                       ('a2','2026-07-26T23:59:59Z');
            INSERT INTO closing_odds VALUES ('a','Avg','had',1.5,6,6),
              ('a2','Avg','had',6,6,1.5), ('b2','Avg','had',1.5,6,6),
              ('c2','Avg','had',6,6,1.5), ('d','Max','had',1.5,6,6), ('d','Avg','crs',1.5,6,6);
        """)
    return [str(folder), "--archive", str(archive), "--database", str(db), "--out"]


def test_command_counts_every_exclusion_and_uses_cutoff_not_current_results(tmp_path, run):
    _page(
        tmp_path / "archive/state/catalogue/supplement/jc",
        _official(2, poolStatus="Refund"),
        _official(3, d=""),
        _official(4, sectionsNo999="2:0"),
        _official(5, allHomeTeam="外队", homeTeam="主队 ", leagueNameAbbr="乙级"),
        _official(6, allHomeTeam="客队", awayTeam="主队"),  # reversed
        _official(7, matchDate="2026-07-31"),  # before first Beijing kickoff date
        _official(8, matchDate="2026-08-02"),
        _official(9, homeTeam="丙", allHomeTeam="丙", awayTeam="丁", bettingSingle=0),
    )
    out = tmp_path / "extra"
    exam.main([*run, str(out)])
    report = json.loads((out / "exam_extras.json").read_bytes())
    info = report["coverage"]
    assert info["official"] == 7 and info["matched"] == 2
    assert info["not_paid"] == info["no_odds"] == info["score_mismatch"] == 1
    assert info["unmatched"] == 2 and info["ambiguous"] == 0
    assert info["unmatched_by_league"] == {"甲级": 2, "乙级": 1}
    assert info["single_open"] == 1 and info["unknown"] == 2
    assert info["mean_return"] == pytest.approx(0.9)
    # a is at the two-day boundary. Team 2's first result is exactly at cutoff.
    picks = report["picks"][OLD]
    assert picks["all"]["bets"] == 2 and picks["pairs"]["bets"] == 1
    assert picks["daily_single"]["bets"] == picks["eligible"]["bets"] == 0
    assert report["blind"]["double"] == pytest.approx(81)
    # Closing is independent of JC matching, direct before counterpart, either link direction.
    closing = report["upsets"]["closing"]
    assert (closing["matches"], closing["one_sided"], closing["upsets"]) == (3, 3, 0)
    assert closing["days"] == 2
    assert report["upsets"]["jc"]["one_sided"] == 0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("UPDATE matches SET home_team_id=1, away_team_id=2 WHERE match_id='c'", "ambiguous"),
        ("UPDATE matches SET kickoff_utc='2026-07-28T17:00:00Z' WHERE match_id='a'", "unmatched"),
    ],
)
def test_unique_pair_before_score_check_and_two_day_limit(run, tmp_path, change, reason):
    with sqlite3.connect(run[4]) as con:
        con.execute(change)
    exam.main([*run, str(tmp_path / "out")])
    info = json.loads((tmp_path / "out/exam_extras.json").read_bytes())["coverage"]
    assert info["matched"] == 0 and info[reason] == 1
    assert info["unmatched_by_league"] == {"甲级": 1}


def test_conflicting_active_pages_stop_before_output(tmp_path, run):
    _page(tmp_path / "archive/state/catalogue/supplement/jc", _official(1, h="1.81"))
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="1"):
        exam.main([*run, str(out)])
    assert not out.exists()


def test_no_double_counting_when_two_official_ids_match_one_game(tmp_path, run):
    _page(tmp_path / "archive/state/catalogue/supplement/jc", _official(2))
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="同一场回放"):
        exam.main([*run, str(out)])
    assert not out.exists()


def test_superseded_page_alone_is_not_an_archive(tmp_path):
    _page(tmp_path / "state/catalogue/supplement/jc/superseded", _official(1))
    with pytest.raises(ValueError, match="没有竞彩赛果页"):
        exam._official(tmp_path)


def test_finished_run_is_read_only_and_repeatable(run, tmp_path):
    def snapshot(path):
        return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}

    with sqlite3.connect(run[4]) as db:
        db.execute("UPDATE results SET available_utc='2026-07-26T23:59:58Z' WHERE match_id='a2'")
    before = snapshot(tmp_path)
    one, two = tmp_path / "one", tmp_path / "two"
    exam.main([*run, str(one)])
    exam.main([*run, str(two), "--model", OLD])
    assert snapshot(one) == snapshot(two)
    assert {p.name for p in one.iterdir()} == {
        "exam_extras.json",
        "exam_extras.md",
        "matches.jsonl",
    }
    record = json.loads((one / "matches.jsonl").read_bytes())
    assert record["match_id"] == "a" and record["day"] == "2026-07-31"
    assert record["known"] and record["score"] == "1:0" and record["result"] == "h"
    assert record["odds"]["h"] == 1.8
    assert set(record["probabilities"]) == {OLD, "market"}
    assert record["probabilities"]["market"] == pytest.approx(dict(h=0.5, d=0.25, a=0.25))
    text = (one / "exam_extras.md").read_text("utf-8")
    for term in ["参考", "大冷", "单关", "二串一", "明显", "5 个百分点", "一半", OLD]:
        assert term in text
    assert "t164-a" not in text
    with pytest.raises(FileExistsError):
        exam.main([*run, str(one)])
    with pytest.raises(ValueError):
        exam.main([*run, str(tmp_path / "replay/extra")])
    assert snapshot(one) == snapshot(two)
    assert {
        k: v for k, v in snapshot(tmp_path).items() if k.parts[0] not in ("one", "two")
    } == before


def test_candidate_closed_on_preliminary_runs_even_if_renamed(run, tmp_path):
    out = tmp_path / "out"
    for renamed in (False, True):
        if renamed:
            (tmp_path / "replay/goal_pricing_t164-pre.json").rename(
                tmp_path / "replay/goal_pricing_t164-v1.json"
            )
        with pytest.raises(ValueError, match="t148-v1"):
            exam.main([*run, str(out), "--model", "t164-v1"])
        assert not out.exists()


def test_final_parameter_marker_only_controls_routing(tmp_path):
    # Only check the gate. No predictions are present and no candidate is scored.
    (tmp_path / "summary.json").write_text('{"selected":"t164-b"}')
    (tmp_path / "goal_pricing_t164-v1.json").write_text('{"model_version":"t164-v1"}')
    assert exam._models(tmp_path, OLD) == MODELS
    assert exam._models(tmp_path, "t164-v1") == ("t164-b", OLD)
