"""T264: play-offs keep out of a league's scoring level, the real host gets home, and the
exam asks every match once."""

import json
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t157_model import _row as form_game
from test_t164_model import Corpus, Personnel
from test_t185_health_check import _run
from test_t213_hand_lists import game, section
from test_train_output_t16 import training_db as training_db
from zucai.models import Base, Match, MatchRound, Result, Team
from zucai.predict.goal_pricing import formal, health_report, history, model, t157_model, t164_model
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.promotion_playoffs import PromotionPlayoffs
from zucai.predict.goal_pricing.same_level_form import FormHistory, competition_kind
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

START = pd.Timestamp("2025-04-01T10:00Z")
CUTOFF = pd.Timestamp("2026-12-01T00:00Z")
LEAGUE = "葡甲"


def _row(key, home, away, days, *, league=LEAGUE, members=None):
    return dict(
        match_id=key,
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=START + timedelta(days=days),
        member_ids=members or (key,),
    )


def _marked(rows, late=(), listed=()):
    PromotionPlayoffs(late, listed).mark(rows)
    return [row["match_id"] for row in rows if row.get("promotion_playoff")]


def test_a_late_round_is_a_play_off_when_one_team_never_played_in_the_league():
    season = [_row(f"s{n}", *pair, n) for n, pair in enumerate(((1, 2), (2, 3), (3, 1)))]
    final, crossing = _row("final", 1, 2, 200), _row("down", 3, 9, 200)
    return_leg = _row("back", 9, 3, 204)
    lower = _row("lower", 8, 9, 190)
    rows = [*season, lower, final, crossing, return_leg]
    late = ("final", "down", "back", "lower")
    assert _marked(rows, late) == ["lower", "down", "back"]
    # Without the label a stranger may just as well be a new name for a club of this league.
    assert _marked([dict(row) for row in rows if "promotion_playoff" not in row]) == []


def test_a_team_belongs_to_the_league_for_330_days_after_its_last_ordinary_match():
    for days, marked in ((330, []), (331, ["late"])):
        rows = [_row("a", 1, 2, 0), _row("late", 1, 2, days)]
        assert _marked(rows, ["late"]) == marked
    # The rows may come in any order.
    rows = [_row("late", 1, 2, 331), _row("b", 1, 2, 100), _row("a", 1, 2, 0)]
    assert _marked(rows, ["late"]) == []
    # The ordinary matches of the next season come later and prove nothing.
    rows = [_row("late", 1, 2, 0), _row("a", 1, 2, 30)]
    assert _marked(rows, ["late"]) == ["late"]


def test_any_copy_carries_the_label_and_only_leagues_count():
    copies = [
        _row("jc:1", 1, 9, 0, members=("fd:1", "jc:1")),
        _row("cup", 1, 9, 9, league="瑞典杯"),
    ]
    assert _marked(copies, ["fd:1", "cup"]) == ["jc:1"]


def test_a_written_down_play_off_needs_no_label_and_proves_no_membership():
    rows = [_row("jc:1", 1, 9, 0, members=("fd:1", "jc:1")), _row("next", 1, 9, 4)]
    assert _marked(rows, ["next"], ["fd:1"]) == ["jc:1", "next"]


def _stored(session):
    session.add_all(Team(id=number, name=f"球队{number}") for number in (11, 12, 13, 14))
    session.flush()
    games = (
        ("apif:1", 11, 12, 0, "Regular Season - 1"),
        ("fd:SWE:2", 11, 13, 200, None),
        ("jc:2", 11, 13, 200, None),
        ("apif:3", 11, 12, 210, "Regular Season - 2"),
        ("apif:4", 13, 12, 220, "Relegation Round"),
        ("apif:5", 14, 12, 230, "Apertura - 3"),
    )
    for key, home, away, days, label in games:
        kickoff = START + timedelta(days=days)
        pair = dict(home_team_id=home, away_team_id=away, status="finished")
        twin = dict(counterpart_id="fd:SWE:2") if key == "jc:2" else {}
        source = key.split(":")[0]
        session.add(
            Match(match_id=key, source=source, league=LEAGUE, kickoff_utc=kickoff, **pair, **twin)
        )
        session.flush()
        known = dict(available_utc=kickoff + timedelta(hours=3), available_source="captured")
        session.add(Result(match_id=key, home_goals=2, away_goals=1, **known))
        if label:
            session.add(
                MatchRound(
                    match_id=key,
                    provider="apif",
                    provider_match_id=key,
                    round_label=label,
                    via="own_row",
                    captured_utc=CUTOFF,
                )
            )
    session.flush()


@pytest.fixture
def corpus():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        _stored(session)
        yield history.HistoryCorpus(session)
    engine.dispose()


def test_the_archive_marks_a_play_off_and_keeps_its_league(corpus):
    # Team 13 did play here before the play-off, but no label or list says what that match was.
    # A label that names no stage says nothing either: team 14 may be new in this league.
    assert not any(row.get("promotion_playoff") for row in corpus.view(CUTOFF))
    corpus._playoffs = PromotionPlayoffs(corpus._playoffs.late_rounds, ["fd:SWE:2"])
    for view in (corpus, corpus.truncated(CUTOFF)):
        rows = view.view(CUTOFF)
        assert {row["league"] for row in rows} == {LEAGUE} and len(rows) == 5
        marked = [row["match_id"] for row in rows if row.get("promotion_playoff")]
        assert marked == ["jc:2", "apif:4"]


def test_the_shipped_adjustments_name_the_play_offs_without_a_round():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        playoffs = PromotionPlayoffs.read(session)
    engine.dispose()
    assert "fd:JPN:20221113:kyoto:kumamoto" in playoffs.listed and not playoffs.late_rounds
    assert competition_kind(model.PROMOTION_PLAYOFFS) != "league"


# Team 9 plays nowhere else: beaten three nil at home and away by two teams of the upper league.
TIES = ((1, 9, 3, 0), (9, 1, 0, 3), (2, 9, 3, 0), (9, 2, 0, 3), (3, 4, 1, 1), (4, 3, 1, 1))


def _season(extra=(), count=120, **mark):
    rng = np.random.default_rng(264)
    games = [
        (*(rng.choice(8, 2, replace=False) + 1), *rng.poisson((1.6, 1.0))) for _ in range(count)
    ]
    rows = []
    for index, (home, away, *goals) in enumerate([*games, *extra]):
        kickoff = START + timedelta(hours=12 * index)
        row = dict(home_id=int(home), away_id=int(away), kickoff_utc=kickoff, league="英超")
        row.update(match_id=str(index), available_utc=kickoff + timedelta(hours=3))
        row.update(home_goals=int(goals[0]), away_goals=int(goals[1]))
        rows.append(row | mark if index >= len(games) else row)
    return rows


def test_only_the_scoring_column_of_a_play_off_differs():
    together, separate = (
        model.prepare(_season(TIES, promotion_playoff=mark), CUTOFF) for mark in (False, True)
    )
    names = list(separate.league_index)
    column = [names[index] for index in separate.leagues]
    assert column == ([*["英超"] * 120, *[model.PROMOTION_PLAYOFFS] * len(TIES)]) * 2
    assert together.half_samples.keys() == separate.half_samples.keys() == {"英超"}
    assert together.team_index == separate.team_index
    for field in ("attack", "defense", "home", "actual", "earned", "context"):
        np.testing.assert_array_equal(getattr(together, field), getattr(separate, field))
    for left, right in zip(together.weight_inputs, separate.weight_inputs, strict=True):
        np.testing.assert_array_equal(left, right)


def test_a_play_off_teaches_strength_but_no_league_its_scoring_level():
    plain, learned, separate = (
        model.fit(rows, CUTOFF, model.Parameters())
        for rows in (_season(), _season(TIES), _season(TIES, promotion_playoff=True))
    )

    def level(fitted):
        column = fitted.league_index["英超"]
        return fitted.log_league_rates[column], fitted.home_advantage[column]

    def moved(fitted):
        return np.abs(np.subtract(level(fitted), level(plain)))

    assert set(learned.league_index) == {"英超"}
    assert set(separate.league_index) == {"英超", model.PROMOTION_PLAYOFFS}
    assert (moved(separate) < moved(learned)).all(), (moved(separate), moved(learned))
    win = [
        fitted.predict(dict(league="英超", home_id=1, away_id=9))["probabilities"]["had"]["h"]
        for fitted in (plain, learned, separate)
    ]
    assert win[0] < min(win[1:]), win
    # The published forecast names leagues only.
    record = dict(source="fd", available_source="captured", available_utc=START)
    published = formal._model_metadata(defaultdict(str), [record], separate, "t148-v1")
    assert published["prediction_leagues"] == ["英超"]


RULES = dict(
    version=1,
    editions=[
        dict(
            league="欧洲杯",
            edition="2024",
            start_beijing="2024-06-15",
            end_beijing="2024-07-15",
            hosts=["德国", "瑞士"],
        )
    ],
    fixtures=[
        dict(date_beijing="2025-04-01", home="甲", away="乙"),
        dict(date_beijing="2025-04-02", home="甲", away="乙", host="乙"),
        dict(date_beijing="2025-04-03", home="甲", away="乙", league="瑞超", host="甲"),
    ],
)


def _rules(tmp_path, document=RULES):
    path = tmp_path / "venues.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return NeutralVenues.read(path)


def _game(day, home="甲", away="乙", league="瑞超", **extra):
    return dict(league=league, home=home, away=away, kickoff_utc=f"{day}T10:00:00Z", **extra)


def test_a_rule_says_who_plays_at_home_whichever_way_the_match_is_listed(tmp_path):
    rules = _rules(tmp_path)
    cases = (
        (_game("2025-04-01"), "neutral"),
        (_game("2025-04-02"), "away"),
        (_game("2025-04-02", "乙", "甲"), "home"),
        (_game("2025-04-03"), "home"),
        (_game("2025-04-03", league="挪超"), None),
        (_game("2024-06-20", "法国", "荷兰", "欧洲杯"), "neutral"),
        (_game("2024-06-20", "法国", "德国", "欧洲杯"), "away"),
        (_game("2024-06-20", "瑞士", "德国", "欧洲杯"), "home"),
        (_game("2024-08-20", "法国", "德国", "欧洲杯"), None),
    )
    for row, ground in cases:
        assert rules.classify(row) == ground
        flags = dict(neutral={"neutral_venue": True}, away={"away_ground": True}).get(ground, {})
        assert rules.apply(row) == {**row, **flags}
    # A flag that an earlier rule left behind does not survive.
    stale = _game("2025-04-02", neutral_venue=True)
    assert rules.apply(stale) == dict(stale, neutral_venue=False, away_ground=True)
    stale = _game("2025-04-03", away_ground=True)
    assert rules.apply(stale) == dict(stale, away_ground=False)
    for host in ("丙", "", None, ["甲"]):
        with pytest.raises(ValueError):
            _rules(tmp_path, dict(RULES, fixtures=[dict(RULES["fixtures"][0], host=host)]))


def _turned(row):
    """The same match, listed the other way round and marked as played at the away side's."""
    swap = dict(home_id="away_id", away_id="home_id", home_goals="away_goals")
    swap["away_goals"] = "home_goals"
    return dict({key: row[swap.get(key, key)] for key in row}, away_ground=True)


def test_a_match_listed_the_wrong_way_round_teaches_the_same():
    rows = _season(count=160)
    turned = [_turned(row) if index % 3 == 0 else row for index, row in enumerate(rows)]
    wrong = [dict(row, away_ground=False) for row in turned]
    right, same, other = (
        model.fit(games, CUTOFF, model.Parameters()) for games in (rows, turned, wrong)
    )
    for field in ("attack", "defense", "log_league_rates", "home_advantage"):
        np.testing.assert_allclose(getattr(right, field), getattr(same, field), atol=1e-5)
    assert abs(other.home_advantage[0] - right.home_advantage[0]) > 0.05

    fixture = dict(league="英超", home_id=1, away_id=2)
    listed, away = right.predict(fixture), right.predict(dict(fixture, away_ground=True))
    flipped = dict(fixture, home_id=2, away_id=1)
    np.testing.assert_allclose(
        away["score_matrix"], np.transpose(right.predict(flipped)["score_matrix"])
    )
    had = [result["probabilities"]["had"]["h"] for result in (listed, away)]
    neutral = right.predict(dict(fixture, neutral_venue=True))["probabilities"]["had"]["h"]
    assert had[0] > neutral > had[1]

    turned, plain = (
        t157_model._current_baseline(right, row)[1:]
        for row in (dict(fixture, away_ground=True), flipped)
    )
    np.testing.assert_allclose(turned, [values[::-1] for values in plain])


class _Earned:
    """Every match has its earned goals ready, listed side by listed side."""

    def targets(self, rows, *, require_technical):
        return np.array([row["pair"] for row in rows]).reshape(-1, 2)

    def technical_revisions(self, row):
        stats = dict.fromkeys(("home_stats", "away_stats"), {"expected_goals": 1})
        pair = row["home_goals"] + 0.5, row["away_goals"] + 0.25 + row["home_goals"] / 8
        if row.get("away_ground"):
            pair = row["home_goals"] + 0.25 + row["away_goals"] / 8, row["away_goals"] + 0.5
        return [(pd.Timestamp(row["available_utc"]).value, dict(stats, pair=pair, stat_tier="xg"))]


@pytest.mark.parametrize("technical", [False, True])
def test_recent_form_expects_goals_from_the_side_that_really_played_at_home(technical):
    def history_of(games):
        if not technical:
            return FormHistory(games)
        months = pd.date_range("2025-04-01", periods=6, freq="MS", tz="UTC")
        return TechnicalFormHistory(
            games, _Earned(), earned_models=dict.fromkeys(months, _Earned())
        )

    rows = _season(count=160)
    turned = [_turned(row) if index % 3 == 0 else row for index, row in enumerate(rows)]
    wrong = [dict(row, away_ground=False) for row in turned]
    at = START + timedelta(days=90)
    target = dict(league="英超", home_id=1, away_id=2, kickoff_utc=at, match_id="next")
    right, same, other = (
        history_of(games).features(target, at, opponent_adjusted=True)
        for games in (rows, turned, wrong)
    )
    assert right == same and right != other
    if technical:
        ratios = [form["home"]["windows"][6]["earned_attack_ratio"] for form in (right, other)]
        assert ratios[0] != ratios[1]


def test_the_hand_list_report_names_the_real_host():
    hosted, neutral = (("友谊赛", date(2025, 3, day), frozenset("甲丙")) for day in (5, 6))
    venues = NeutralVenues(fixtures=frozenset((hosted, neutral)), hosts={hosted: "丙"})
    report = section([game("friendly", "友谊赛", "2025-03-05", 1, 3)], {}, venues=venues)
    assert [row.get("name") for row in report["venues"]["items"]] == ["丙", None]
    lines = health_report._hand_lists(report)
    assert [line.split("。")[1] for line in lines if "友谊赛 2025-03-" in line] == [
        "友谊赛 2025-03-05 丙对甲 东道主 丙",
        "友谊赛 2025-03-06 丙对甲",
    ]


def test_the_health_check_counts_real_hosts_and_play_offs(daily_database, tmp_path, monkeypatch):
    before = _run(daily_database, tmp_path / "before")
    corpus = history.load_corpus(daily_database)
    row = corpus.view(pd.Timestamp(before["as_of_utc"]))[-1]
    day = (row["kickoff_utc"] + timedelta(hours=8)).date()
    rule = row["league"], day, frozenset((row["home"], row["away"]))
    target = before["targets"][:2]
    [league] = {side["league"] for side in target}
    away = next(side["team"] for side in target if side["side"] == "away")
    day = (pd.Timestamp(target[0]["kickoff_utc"]) + timedelta(hours=8)).date()
    ahead = league, day, frozenset(side["team"] for side in target)
    hosts = {rule: row["away"], ahead: away}
    venues = NeutralVenues(fixtures=frozenset(hosts), hosts=hosts)
    monkeypatch.setattr(NeutralVenues, "read", lambda: venues)
    marks = PromotionPlayoffs((), [row["match_id"]])
    monkeypatch.setattr(PromotionPlayoffs, "read", lambda session: marks)
    after = _run(daily_database, tmp_path / "after")
    years = before["training"]["years"], after["training"]["years"]
    for key in ("away_ground", "promotion_playoff"):
        assert [sum(year[key] for year in doc.values()) for doc in years] == [0, 1]
        assert years[1][str(row["kickoff_utc"].year)][key] == 1
    assert [side["away_ground"] for side in after["targets"]] == [True, True, False, False]
    text = (tmp_path / "after" / "health.md").read_text(encoding="utf-8")
    year = row["kickoff_utc"].year
    assert f"| {year} | 名单上的客队是东道主 | — | — | 1 | 2 |" in text
    assert f"| {year} | 升降级附加赛 | — | — | 1 | — |" in text


def test_the_exam_asks_a_match_with_two_rows_once_and_as_the_daily_forecast_does():
    friendly, sold = "国际友谊赛", "国际赛"
    games = (
        ("apif:7", friendly, 21, 22, 0, (2, 0), None),
        ("jc:7", sold, 21, 22, 0, (2, 0), "apif:7"),
        ("apif:8", friendly, 21, 23, 3, (1, 1), None),
        ("jc:8", sold, 21, 23, 3, (1, 0), "apif:8"),  # nobody knows which score is right
        ("jc:9", sold, 23, 22, 6, (0, 0), None),
        ("apif:10", friendly, 22, 21, 9, (0, 3), None),
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            Team(id=n, name=name) for n, name in ((21, "中国"), (22, "日本"), (23, "韩国"))
        )
        session.flush()
        for key, league, home, away, days, goals, twin in games:
            kickoff = START + timedelta(days=days)
            session.add(
                Match(
                    match_id=key,
                    source=key.split(":")[0],
                    league=league,
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc=kickoff,
                    status="finished",
                    counterpart_id=twin,
                )
            )
            session.flush()
            known = dict(available_utc=kickoff + timedelta(hours=3), available_source="captured")
            session.add(Result(match_id=key, home_goals=goals[0], away_goals=goals[1], **known))
        session.flush()
        corpus = history.HistoryCorpus(session)
    engine.dispose()
    exam = Replay(corpus, None, None, {}, None, metric_profile=model.FULL_METRIC_PROFILE)
    asked = exam.fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"], row["member_ids"]) for row in asked] == [
        ("jc:7", friendly, ("apif:7", "jc:7")),
        ("jc:9", sold, ("jc:9",)),
        ("apif:10", friendly, ("apif:10",)),
    ]
    targets = corpus.targets(START, asked)
    daily = [
        route_national_target(corpus.fixture(row["match_id"]), corpus._fixtures)[0] for row in asked
    ]
    assert [row["league"] for row in targets] == [row["league"] for row in daily]
    # Replays of older models stay byte for byte.
    old = Replay(corpus, None, None, {}, None).fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"]) for row in old] == [
        (key, league) for key, league, *_ in games
    ]


def _listed_matches(tmp_path, entries):
    path = tmp_path / "adjustments.json"
    path.write_text(json.dumps({"adjustments": entries}), encoding="utf-8")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        playoffs = PromotionPlayoffs.read(session, path)
    engine.dispose()
    return playoffs.listed


def test_bad_table_adjustments_cannot_block_formal_history(tmp_path):
    entries = [
        {"kind": "points", "points": "bad"},
        {"match_id": "missing-kind"},
        {"kind": "playoff"},
        {"kind": "playoff", "match_id": ["fd:2"]},
        {"kind": "playoff", "match_id": "fd:1"},
    ]
    assert _listed_matches(tmp_path, entries) == {"fd:1"}


def test_non_mapping_adjustments_leave_the_valid_play_offs_in_place(tmp_path):
    entries = [None, "bad", [], {"kind": "playoff", "match_id": "fd:2"}]
    assert _listed_matches(tmp_path, entries) == {"fd:2"}


def test_full_prediction_evidence_identifies_the_away_side_as_host():
    past = [form_game(i) for i in range(24)]
    target = form_game(25)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    fold = t164_model.CandidateFold(
        past,
        model.fit(past, cutoff, BASELINE),
        cutoff,
        MotivationSchedule([], {}),
        {},
        technical=TechnicalFormHistory(past, Corpus()),
        personnel=Personnel(),
        full_profile=True,
    )
    trial = t164_model.Trial("t164-b", 6, False, 0, "both", "lineup", 3)
    hosting, ordinary = fold.inputs(trial, [dict(target, away_ground=True), form_game(26)])
    assert hosting["away_ground"] is True and hosting["neutral_venue"] is False
    assert "away_ground" not in ordinary
