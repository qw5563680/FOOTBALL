"""T263-1: bench lists, dismissals, on-pitch scores, shape and video decisions."""

import json
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t150_expected import _history, games
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_expected_lineup as expected
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing import t164_selection as selection
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t263_on_pitch import (
    HALF_LIFE_DAYS,
    RIDGE,
    EventPage,
    PitchScores,
    Stints,
    cut_stints,
    fit_scores,
    read_page,
    shape_evidence,
    video_evidence,
)
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_storage import ingest_apif

NOW = utc("2025-03-01T00:00:00Z")
HOME, AWAY = tuple(range(1, 12)), tuple(range(21, 32))


def _item(kind, detail, minute, side="home", player=None, other=None, extra=None, key="a"):
    return SimpleNamespace(value=(kind, detail, minute, extra, player, other), side=side, key=key)


def _sub(minute, off, on, side="home", **kwargs):
    return _item("subst", "Substitution 1", minute, side, off, on, **kwargs)


def _goal(minute, side="home", detail="Normal Goal"):
    return _item("Goal", detail, minute, side)


def test_page_keeps_ninety_minutes_real_goals_and_every_dismissal():
    page = read_page(
        [
            _goal(90, "away"),
            _goal(20, "away", "Own Goal"),
            _goal(10),
            _goal(30, detail="Missed Penalty"),
            _goal(105),
            _item("Var", "Goal cancelled", 40),
            _item("Var", "Goal Disallowed - offside", 41, "away"),
            _item("Var", "Penalty confirmed", 42),
            _item("Card", "Yellow Card", 50, player=3),
            _item("Card", "Red Card", 70, player=5),
            _item("Card", "Second Yellow card", 118, "away", 25),
            _item("Card", "Red Card", 80),
            _sub(60, 1, 12),
        ]
    )
    assert page.goals == ((10, 0), (20, 1), (90, 1))
    assert page.changes == ((60, 0, 1, 12), (70, 0, 5, 0), (80, 0, None, 0))
    assert page.sent_off == (frozenset({5}), frozenset({25}))
    assert page.cancelled == (1, 1) and page.video and page.timed
    assert read_page([]) is None
    assert not read_page([_goal(None)]).timed
    assert not read_page([_goal(3)]).video
    assert read_page([_goal(0), _sub(0, 1, 12)]).goals == ((1, 0),)


def test_constants_are_those_fixed_before_august_2025():
    from zucai.predict.goal_pricing import t263_on_pitch as pitch

    fixed = pitch.HALF_LIFE_DAYS, pitch.RIDGE, pitch.USUAL_MATCHES
    fixed += pitch.RECENT_MATCHES, pitch.TEAM_MATCHES, pitch.VIDEO_DAYS
    assert fixed == (730, 1000, 8, 3, 5, 365)


def test_page_orders_changes_by_minute_stoppage_time_and_kind():
    red = _item("Card", "Red Card", 45, player=12, extra=2, key="event:1")
    subs = [_sub(45, off, off + 11, extra=2, key=f"event:{key}") for off, key in ((3, 10), (2, 9))]
    page = read_page([red, *subs, _sub(45, 1, 12, extra=1, key="event:20")])
    assert [change[2:] for change in page.changes] == [(1, 12), (2, 13), (3, 14), (12, 0)]


def test_stints_follow_the_men_and_count_a_goal_before_the_change_of_that_minute():
    page = read_page(
        [
            _goal(60),
            _sub(60, 1, 12),
            _item("Card", "Red Card", 75, "away", 21),
            _goal(80),
            _sub(90, 2, 13),
            _goal(90, "away"),
        ]
    )
    stints = cut_stints(page, (HOME, AWAY), (2, 1))
    assert stints.minutes.tolist() == [60, 15, 15]
    assert stints.goals.tolist() == [[1, 0], [0, 0], [1, 1]]
    first, second, third = (set(row[row > 0].tolist()) for row in stints.men)
    assert first == {*HOME, *AWAY}
    assert second == first - {1} | {12}
    assert third == second - {21} and (stints.men[2] == 0).sum() == 1
    assert (stints.men[2, 11:] == 0).any()


@pytest.mark.parametrize(
    "items,starters,score,usable",
    [
        ([_goal(5)], (HOME, AWAY), (1, 0), True),
        ([_goal(5)], (HOME, AWAY), (0, 0), False),
        ([_goal(5)], (HOME[1:], AWAY), (1, 0), False),
        ([_goal(5)], ((*HOME[1:], 2), AWAY), (1, 0), False),
        ([_goal(5), _goal(None, "away")], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 12, 1)], (HOME, AWAY), (1, 0), True),  # Both names swapped.
        ([_goal(5), _sub(50, 12, 13)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 1, 2)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 1, None)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, None, 12)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _item("Card", "Red Card", 50, player=40)], (HOME, AWAY), (1, 0), True),
    ],
)
def test_a_match_counts_only_when_names_and_goals_add_up(items, starters, score, usable):
    stints = cut_stints(read_page(items), starters, score)
    assert (stints is not None) == usable
    if usable:
        assert stints.minutes.sum() == 90
        assert (stints.men > 0).sum(axis=1).tolist() == [22] * len(stints.minutes)
    assert cut_stints(None, starters, score) is None


def _league(n=40, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        men = rng.choice(np.arange(1, 41), 22, replace=False).astype(np.int32)
        stints = np.stack([men, np.r_[men[:21], 0], np.r_[41 + i % 5, men[1:21], 0]])
        goals = rng.integers(0, 3, (3, 2)).astype(float)
        rows.append(
            (NOW - timedelta(days=7 * i + 1), Stints(np.array([50.0, 25, 15]), goals, stints))
        )
    return rows


@pytest.mark.parametrize(
    "cycle", [((True, False),), ((True, False), (False, False), (False, True))]
)
def test_fit_equals_a_dense_ridge_and_ignores_the_order_of_the_matches(cycle):
    rows = _league()
    grounds = [cycle[i % len(cycle)] for i in range(len(rows))]
    fitted = fit_scores(NOW, rows, grounds)
    players = sorted({int(p) for _, game in rows for p in game.men.ravel() if p})
    column = {player: k for k, player in enumerate(players)}
    n = len(players)
    design, target, weight = [], [], []
    for (kickoff, game), ground in zip(rows, grounds, strict=True):
        for minutes, goals, men in zip(game.minutes, game.goals, game.men, strict=True):
            sides = [[p for p in men[half] if p] for half in (slice(11), slice(11, 22))]
            for side, (own, other) in enumerate((sides, sides[::-1])):
                line = np.zeros(3 + 2 * n)
                line[:3] = 1, ground[side], len(own) - len(other)
                line[[3 + column[p] for p in own]] = 1
                line[[3 + n + column[p] for p in other]] = -1
                design.append(line)
                target.append(90 * goals[side] / minutes)
                age = (NOW - kickoff).days
                weight.append(minutes / 90 * 0.5 ** (age / HALF_LIFE_DAYS))
    design, target, weight = map(np.asarray, (design, target, weight))
    ridge = np.diag([1.0] * 3 + [RIDGE] * (2 * n))
    dense = np.linalg.solve(
        design.T @ (weight[:, None] * design) + ridge, design.T @ (weight * target)
    )
    got = [fitted.total([p]) for p in players]
    np.testing.assert_allclose(got, np.c_[dense[3 : 3 + n], dense[3 + n :]], rtol=0, atol=1e-9)
    assert fitted.receipt["goals_per_side"] == pytest.approx(dense[0], abs=1e-9)
    assert fitted.receipt["home"] == pytest.approx(dense[1], abs=1e-9)
    assert fitted.receipt["extra_man"] == pytest.approx(dense[2], abs=1e-9)
    assert (fitted.receipt["matches"], fitted.receipt["stints"]) == (40, 120)
    again = fit_scores(NOW, rows[::-1], grounds[::-1])
    np.testing.assert_allclose([again.total([p]) for p in players], got, rtol=0, atol=1e-12)
    assert fitted.total([players[0], 9999]) == fitted.total([players[0]])
    if len(cycle) == 1:
        assert fit_scores(NOW, rows).receipt == fitted.receipt


def _scores():
    """Player p attacks p tenths and defends p twentieths better than average."""
    players = np.arange(1, 30)
    return PitchScores(NOW, players, players / 10, players / 20)


def _games(elevens, *, days=7, **kwargs):
    return [
        expected.Game(
            NOW - timedelta(days=days * k + 1), "德甲", tuple(xi), {}, {}, set(), **kwargs
        )
        for k, xi in enumerate(elevens)
    ]


def test_evidence_compares_today_with_the_last_ten_and_those_with_the_usual_eleven():
    usual = _games([HOME] * 8)
    recent = [game for game in _games([(*HOME[1:], 12)] * 3)]
    got = _scores().evidence(7, (*HOME[1:], 13), recent, usual)
    assert got == pytest.approx(
        dict(recent_attack=1.1, recent_defense=0.55, today_attack=0.1, today_defense=0.05)
        | dict(usual_matches=8)
    )
    few = _scores().evidence(7, HOME, recent, usual[:7])
    assert few["recent_attack"] is None and few["today_attack"] == pytest.approx(-1.1)
    assert few["usual_matches"] == 7
    for xi, rows in ((HOME[1:], recent), ((), recent), (HOME, recent[:2])):
        assert _scores().evidence(7, xi, rows, usual)["today_attack"] is None
    assert _scores().evidence(7, HOME, recent[:2], usual)["recent_attack"] is None
    assert _scores().evidence(7, HOME, [], usual)["recent_defense"] is None


def test_usual_eleven_halves_every_two_years_and_skips_incomplete_ones():
    old = _games([HOME] * 8, days=0)
    late = [replace(game, kickoff=NOW - timedelta(days=HALF_LIFE_DAYS)) for game in old]
    changed = [replace(game, starters=(*HOME[1:], 12)) for game in late]
    now = [replace(game, kickoff=NOW) for game in old]
    short = [replace(game, starters=HOME[1:]) for game in now]
    usual, n = _scores().usual(3, [*now, *changed, *short])
    assert n == 16
    assert usual[0] == pytest.approx(sum(HOME) / 10 + 1.1 / 3)


def test_shape_and_video_need_five_known_matches():
    back = dict(zip(HOME, "GDDDDDMMMFF", strict=True))
    front = dict(zip(HOME, "GDDDDMMMFFF", strict=True))
    rows = [SimpleNamespace(lines=front)] * 3 + [SimpleNamespace(lines=back)] * 2
    assert shape_evidence(rows) == pytest.approx(dict(defenders=-0.4, forwards=0.4))
    assert shape_evidence([*rows[:4], SimpleNamespace(lines={})]) == dict(
        defenders=None, forwards=None
    )
    page = EventPage(cancelled=(2, 1), video=True)
    clean = EventPage()
    seen = [SimpleNamespace(league="德甲", page=page, side=side) for side in (0, 0, 1)]
    seen += [SimpleNamespace(league="德甲", page=clean, side=0)] * 2
    assert video_evidence(seen, {"德甲"}) == dict(cancelled_for=1.0, cancelled_against=0.8)
    unknown = dict(cancelled_for=None, cancelled_against=None)
    assert video_evidence(seen, {"英超"}) == unknown
    assert (
        video_evidence([*seen[:4], SimpleNamespace(page=None, league="德甲")], {"德甲"}) == unknown
    )


def test_roster_columns_say_where_a_player_was_when_he_did_not_start():
    rows = [
        SimpleNamespace(starters={1}, bench=(2,)),
        SimpleNamespace(starters={2}, bench=()),  # A page without a bench says nothing.
        SimpleNamespace(starters={2, 3}, bench=(1, 4)),
    ]

    def columns(player, sent_off=()):
        return expected._roster_columns(player, rows, sent_off)

    assert columns(1) == pytest.approx([0, 0, 0, 0, 1 / 1.49, 0])
    assert columns(2) == pytest.approx([1, 0, 0, 0, 1.19 / 2.19, 0])
    assert columns(3) == pytest.approx([0, 1, 0, 0, 1, 0])
    assert columns(4, {4}) == pytest.approx([0, 1, 0, 0, 0, 1])
    rows[1].bench = (9,)
    assert columns(3) == pytest.approx([0, 1, 1, 0, 1, 0])
    assert columns(5) == pytest.approx([0, 1, 1, 1, 0, 0])


def test_a_dismissal_counts_in_the_next_match_of_that_competition_and_old_columns_stay():
    prior = games()
    prior[0].page = EventPage(sent_off=(frozenset({7}), frozenset()))
    prior[1].page = EventPage(sent_off=(frozenset({9}), frozenset({5})))
    prior[2].page = EventPage(sent_off=(frozenset({11}), frozenset()))

    def suspended(league, now=NOW):
        pool = expected._pool(prior, now, league, (), {}, True)
        return {player for player, (_, values) in pool.items() if values[24]}

    assert suspended("德甲") == {9}
    assert suspended("德国杯") == {7}
    assert suspended("欧冠") == set()
    prior[1].side = 1
    assert suspended("德甲") == {5}
    prior[1].page = None
    assert suspended("德甲") == set()
    for missing in ((), {4}):
        old = expected.candidates(prior, NOW, "德甲", missing, {14: "M"})
        assert expected._pool(prior, NOW, "德甲", missing, {14: "M"}, False) == old
        pool = expected._pool(prior, NOW, "德甲", missing, {14: "M"}, True)
        assert {p: (line, values[:19]) for p, (line, values) in pool.items()} == old
        assert {len(values) for _, values in pool.values()} == {25}


def test_guess_with_the_roster_has_its_own_fit_and_receipt():
    engine, target, positions = _history()
    engine.roster = True
    kickoff, month = target["kickoff_utc"], expected.month_of(target["kickoff_utc"])
    engine.predict(target, 1, kickoff, [], positions)
    receipt = engine.receipts()
    assert "on_pitch" not in receipt and receipt["fields"] == [
        "intercept",
        *expected.FEATURES,
        *expected.ROSTER_FEATURES,
    ]
    assert len(receipt["months"][month.isoformat()]["groups"]["league"]["coefficients"]) == 26
    info = dict(expected_lineup=dict(source="predicted", month=month.isoformat(), group="league"))
    rows = [dict(status="predicted", t164_inputs=dict(personnel=dict(home=info, away=info)))]
    expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    with pytest.raises(ValueError, match="字段"):
        expected.validate_models(receipt, rows, engine.cutoff)
    receipt["on_pitch"] = {engine.cutoff.isoformat(): {}}
    expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    receipt["on_pitch"] = {"2025-01-01T00:00:00+00:00": {}}
    with pytest.raises(ValueError, match="晚于截点"):
        expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    plain = _history()[0]
    plain.predict(target, 1, kickoff, [], positions)
    with pytest.raises(ValueError, match="字段"):
        expected.validate_models(plain.receipts(), rows, plain.cutoff, roster=True)


def _trial(extras=EXTRAS, **kwargs):
    fields = dict(use_absence_counts=False, extras=extras) | kwargs
    return model.Trial("t164-b", 10, False, 0, "earned", "expected", 10, **fields)


def test_trials_name_known_inputs_once_in_order_and_only_with_a_guessed_eleven():
    assert _trial(list(EXTRAS)) == _trial() and hash(_trial(["shape"])) == hash(_trial(("shape",)))
    assert _trial(()) == model.Trial(
        "t164-b", 10, False, 0, "earned", "expected", 10, use_absence_counts=False
    )
    for extras in (("shape", "on_pitch"), ("shape", "shape"), ("odds",)):
        with pytest.raises(ValueError, match="候选配置"):
            _trial(extras)
    with pytest.raises(ValueError, match="候选配置"):
        model.Trial("t164-b", 10, False, 0, "earned", "lineup", 10, extras=("shape",))
    assert "extras" not in selection.trial_values(_trial(()))
    written = selection.trial_values(_trial(("video",)))
    assert written["extras"] == ["video"] and model.Trial(**written) == _trial(("video",))


def test_version_files_may_name_the_inputs():
    from test_t164_version_parameters import selected_document
    from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

    def check(extras, mode="expected"):
        document = dict(
            selected_document(), model_version="t164-v1", metric_profile=FULL_METRIC_PROFILE
        )
        trial = document["selected_configuration"]
        trial.update(personnel_mode=mode, use_absence_counts=False, extras=extras)
        return validate_version_parameters(document)

    check([])
    check(["roster", "video"])
    check([], "weighted")
    for wrong in (["video", "roster"], ["odds"], ("roster",), ["roster", "roster"], "roster"):
        with pytest.raises(ValueError):
            check(wrong)
    with pytest.raises(ValueError):
        check(["roster"], "weighted")


def test_every_input_starts_in_and_leaves_only_when_clearly_better_without():
    axes = (*selection.AXES, *selection.EXTRA_AXES)

    def run(cost):
        seen = []

        def score(trials):
            seen.extend(trials)
            return [
                3 + sum(cost.get(item, 0) for item in trial.extras) + 0.01 * (trial.motivation != 1)
                for trial in trials
            ]

        winners, _, rounds = selection.tune_trials(model.Trial, score, axes=axes)
        assert len(seen) == len(set(seen))
        return {name: trial.extras for name, trial in winners.items()}, rounds

    kept, rounds = run({})
    assert kept == dict.fromkeys(selection.VARIANTS, EXTRAS)
    assert all(trial["config"]["extras"] == [*EXTRAS] for trial in rounds[0]["trials"])
    assert run({"shape": 0.0004})[0]["t164-b"] == EXTRAS
    kept = tuple(item for item in EXTRAS if item != "shape")
    assert run({"shape": 0.0006})[0]["t164-b"] == kept
    # Together the others cost enough. The missing men's minutes only ever leave alone.
    # The referee never leaves. The owner said so.
    kept = "absent_minutes", "referee"
    assert run(dict.fromkeys(EXTRAS, 0.0004))[0]["t164-a"] == kept
    kept = tuple(item for item in EXTRAS if item != "absent_minutes")
    assert run({"absent_minutes": 0.0006})[0]["t164-b"] == kept
    kept = "video", "referee"
    assert run(dict.fromkeys(EXTRAS, 0.01) | {"video": -0.01})[0]["t164-a"] == kept


def test_columns_line_up_with_their_names_and_signed_signals_come_last():
    values = dict(
        recent_attack=1.0,
        recent_defense=2.0,
        today_attack=3.0,
        today_defense=4.0,
        defenders=5.0,
        forwards=6.0,
        cancelled_for=7.0,
        cancelled_against=8.0,
        nominal_attack=3.5,
        nominal_defense=4.0,
    )
    home = dict(lineup_attack_delta=0.1, lineup_defense_delta=0.2, extras=values)
    away = dict(
        lineup_attack_delta=0.3,
        lineup_defense_delta=0.4,
        extras={key: None if key == "today_defense" else 10 * v for key, v in values.items()},
    )

    def columns(trial, sides, counts=((1, 1), (1, 1)), **kwargs):
        options = dict(use_absences=True, disabled=set()) | kwargs
        flags, signals = model._full_personnel_fields(trial)
        rows = model._full_personnel_columns(trial, counts, sides, **options)
        assert all(len(row) == len(flags) + len(signals) for row in rows)
        assert signals[:2] == model._PERSONNEL_FIELDS["expected"]
        return [dict(zip((*flags, *signals), row, strict=True)) for row in rows], signals

    (own, other), signals = columns(_trial(), dict(home=home, away=away))
    assert signals[2:] == (
        "own_recent_attack",
        "other_recent_defense",
        "own_today_attack",
        "other_today_defense",
        "own_absent_minutes",
        "other_absent_minutes",
        "own_left_minutes",
        "other_left_minutes",
        "own_joined_minutes",
        "other_joined_minutes",
    )
    assert own["own_recent_attack"] == 1 and own["other_recent_defense"] == -20
    assert own["own_today_attack"] == 3
    assert own["other_today_defense"] == 0 and own["other_today_defense_known"] == 0
    assert other["other_today_defense"] == -4 and other["other_today_defense_known"] == 1
    assert (own["own_defenders"], own["other_forwards"]) == (5, 60)
    assert (own["own_cancelled_for"], own["other_cancelled_against"]) == (7, 80)
    # The guess counts without a roster too. Leaving absences out asks for the guess without one.
    unlisted = dict(counts=((np.nan, 1), (1, 1)))
    (own, _), _ = columns(_trial(), dict(home=home, away=away), **unlisted)
    assert own["own_today_attack"] == 3 and own["expected_own_attack"] == 0
    (own, _), _ = columns(_trial(), dict(home=home, away=away), use_absences=False)
    assert own["own_today_attack"] == 3.5 and own["own_today_attack_known"] == 1
    assert own["own_recent_attack"] == 1 and own["expected_own_attack"] == 0
    for switch in ("player_strength", "lineup_strength", "weighted_absence"):
        (own, _), _ = columns(_trial(), dict(home=home, away=away), disabled={switch})
        assert own["own_today_attack_known"] == own["own_today_attack"] == 0
        assert own["own_recent_attack"] == 1 and own["own_defenders"] == 5
    (own, _), _ = columns(_trial(), dict(home=dict(home, extras=None), away={}))
    assert own["own_recent_attack_known"] == 0 and own["other_forwards_known"] == 0
    plain = columns(_trial(()), dict(home=home, away=away))[0][0]
    assert columns(_trial(("roster",)), dict(home=home, away=away))[0][0] == plain
    assert tuple(plain) == (
        *model._FULL_KNOWN,
        *model._FULL_LINEUP_KNOWN,
        *model._PERSONNEL_FIELDS["expected"],
    )


def test_comparison_takes_each_input_out_alone():
    from zucai.predict.goal_pricing.selection import select_parameters
    from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan

    parameters, base = select_parameters(
        lambda choices: [0.0] * len(choices), coordinates=selection.FULL_BASE_COORDINATES
    )
    plan = comparison_plan(parameters, _trial(("roster", "shape")), base, neutral_empty=True)
    pairs = {
        item: (plan[item].use.trial.extras, plan[item].without.trial.extras) for item in EXTRAS
    }
    assert pairs == dict(
        roster=(("roster", "shape"), ("shape",)),
        on_pitch=(("roster", "on_pitch", "shape"), ("roster", "shape")),
        shape=(("roster", "shape"), ("roster",)),
        video=(("roster", "shape", "video"), ("roster", "shape")),
        absent_minutes=(("roster", "shape", "absent_minutes"), ("roster", "shape")),
        transfers=(("roster", "shape", "transfers"), ("roster", "shape")),
        referee=(("roster", "shape", "referee"), ("roster", "shape")),
        halves=(("roster", "shape", "halves"), ("roster", "shape")),
    )
    assert [item for item in EXTRAS if plan[item].enabled] == ["roster", "shape"]


def test_this_match_is_compared_at_the_month_start_and_before_kickoff():
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history()
    at = target["kickoff_utc"]
    month = expected.month_of(at)
    scores, asked = _scores(), []
    page = EventPage(cancelled=(1, 0), video=True)
    scores.video_leagues = {"德甲"}
    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: page)
    engine.scores_at = lambda when: asked.append(when) or scores
    engine.pitch_receipts = {}
    squads = _Squads(
        {p: (0, 0) for p in positions},
        {1: _games([HOME] * 8)},
        month,
        180,
        10,
        rosters={},
        player_positions=positions,
    )
    slot = engine.evidence(target, 1, at, [2], None, squads, None, details=True)
    recent = engine.recent(1, at)
    assert len(recent) == 10 and max(game.kickoff for game in recent) < at
    last = np.mean([sum(game.starters) / 10 for game in recent])
    xi = slot["expected_lineup"]["starters"]
    assert 2 not in xi and len(xi) == 11
    extras = slot["extras"]
    assert extras["today_attack"] == pytest.approx(sum(xi) / 10 - last)
    assert extras["recent_defense"] == pytest.approx((last - sum(HOME) / 10) / 2)
    assert extras["usual_matches"] == 8 and extras["cancelled_for"] == 1
    assert extras["defenders"] == extras["forwards"] == 0
    assert asked == [month] and engine.receipts()["on_pitch"] == {month.isoformat(): scores.receipt}
    training = engine.evidence(target, 1, at, [2], None, squads, None, details=False)
    nominal = {name: extras.pop(name) for name in ("nominal_attack", "nominal_defense")}
    assert training["extras"] == extras and "extras" not in _history()[0].evidence(
        target, 1, at, [2], None, squads, None, details=True
    )
    # Predictions without absences read the eleven that nobody was taken out of.
    everyone = slot["expected_lineup"]["without_missing"]
    assert 2 in everyone
    assert nominal["nominal_attack"] == pytest.approx(sum(everyone) / 10 - last)
    free = engine.evidence(target, 1, at, None, None, squads, None, details=True)
    assert free["expected_lineup"]["starters"] == everyone
    assert free["extras"] == extras | nominal | dict(
        today_attack=nominal["nominal_attack"],
        today_defense=nominal["nominal_defense"],
        absent_minutes=None,
    )
    # Nobody left to guess: neither prediction has an eleven, so nothing is adjusted.
    stuck = engine.evidence(target, 1, at, [1], None, squads, None, details=True)
    assert stuck["expected_lineup"]["reason"] and stuck["expected_lineup"]["without_missing"]
    assert stuck["extras"]["today_attack"] is None and stuck["extras"]["nominal_attack"] is None


def test_recent_matches_follow_the_clock_of_the_match_and_of_each_page():
    engine, target, positions = _history()
    row = engine.teams[1][250][0][1]
    at, team = row["kickoff_utc"], row["home_id"]
    late, page = at + timedelta(hours=1), EventPage(cancelled=(1, 0), video=True)
    engine.pitch = SimpleNamespace(
        clocks=lambda members: [late], page=lambda members, when: page if when > late else None
    )
    assert {game.page for game in engine.recent(team, at)} == {None}
    assert {game.page for game in engine.recent(team, at + timedelta(hours=2))} == {page}
    # An official eleven in the training rows never asks for the last ten matches itself.
    scores = _scores()
    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
    squads = SimpleNamespace(cutoff=expected.month_of(at), teams={}, lineup_strength=None)
    lineup = SimpleNamespace(players=HOME, positions=(), evidence={})
    slot = engine.evidence(row, team, at, None, lineup, squads, None, details=False)
    recent = scores.mean([game.starters for game in engine.recent(team, at)])
    assert slot["extras"]["today_attack"] == pytest.approx(sum(HOME) / 10 - recent[0])
    assert engine.pitch_receipts == {}


def _write(database, endpoint, fixture, response, captured):
    path = f"fixtures/{endpoint}"
    page = dict(get=path, parameters=dict(fixture=fixture), results=len(response), errors=[])
    page.update(response=response, paging=dict(current=1, total=1))
    raw = RawStore(database.parent / "raw").save(
        "api-football",
        endpoint,
        json.dumps(page).encode(),
        "json",
        captured_at=instant(captured),
        status_code=200,
        url=f"https://v3.football.api-sports.io/{path}?fixture={fixture}",
    )
    assert ingest_apif(database, raw, endpoint=endpoint, daily=True)["rejected"] == 0


def _lineups(home_bench):
    def side(team, starters, bench):
        return dict(
            team=dict(id=team),
            formation="4-3-3",
            startXI=[dict(player=dict(id=p, pos="F")) for p in starters],
            substitutes=[dict(player=dict(id=p, pos="F")) for p in bench],
        )

    return [side(1, range(10, 21), home_bench), side(3, range(31, 42), [])]


def _events(*rows):
    return [
        dict(
            time=dict(elapsed=minute, extra=None),
            team=dict(id=team),
            player=dict(id=player),
            assist=dict(id=other),
            type=kind,
            detail=detail,
        )
        for kind, detail, minute, team, player, other in rows
    ]


def test_archive_pages_follow_their_own_clocks(injury_database):
    from test_t164_players import _write_labels
    from zucai.predict.goal_pricing.health_inputs import added_inputs
    from zucai.predict.goal_pricing.history import load_corpus
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
    from zucai.stats_audit import audit_files

    first, second, third = "2024-08-20T15:00:00Z", "2024-08-22T12:00:00Z", "2024-08-23T12:00:00Z"
    _write_labels(injury_database)
    goal, sub = ("Goal", "Normal Goal", 10, 1, 10, None), ("subst", "Substitution 1", 60, 1, 10, 60)
    red = ("Card", "Red Card", 80, 3, 31, None)
    moved = (*goal[:2], 20, *goal[3:])
    _write(injury_database, "lineups", "103", _lineups([60, 61]), first)
    _write(injury_database, "lineups", "103", _lineups([60, 63]), second)
    _write(injury_database, "events", "103", _events(goal, sub, red), first)
    _write(injury_database, "events", "103", _events(moved, sub, red), second)
    _write(injury_database, "events", "103", _events(moved, sub), third)  # The card was wrong.

    def read():
        corpus = load_corpus(injury_database)
        return PitchHistory(corpus, PlayerHistory.read(injury_database, full_metrics=True))

    pitch = read()
    row = pitch.corpus.fixture("fd:older")
    later = utc("2024-09-01T00:00:00Z")
    members = pitch.players._members(row, later)
    assert pitch.clocks(members) == [utc(first), utc(second), utc(third)]
    assert pitch.page(members, utc(first)) is None
    between = pitch.page(members, utc(second))
    assert between.goals == ((10, 0),) and between.sent_off[1] == {31}
    assert between.changes == ((60, 0, 10, 60), (80, 1, 31, 0))
    corrected = pitch.page(members, later)
    assert corrected.goals == ((20, 0),) and corrected.sent_off == (frozenset(), frozenset())
    assert corrected.changes == ((60, 0, 10, 60),)
    assert pitch.players._lineup(members, "home", utc(second)).bench == (60, 61)
    assert pitch.players._lineup(members, "home", later).bench == (60, 63)

    def rows(at):
        return pitch.corpus.view(
            at, with_schedule=False, extended_technical=True, metric_profile=FULL_METRIC_PROFILE
        )

    def fitted(at):
        return pitch.scores(at, rows(at)).receipt

    assert (fitted(utc(second))["matches"], fitted(utc(second))["stints"]) == (1, 3)
    assert fitted(later)["stints"] == 2
    assert fitted(utc(first)) == dict(matches=0, stints=0, players=0)
    neutral = [dict(row, neutral_venue=True) for row in rows(later)]
    assert fitted(later)["home"] != 0 == read().scores(later, neutral).receipt["home"]

    cutoff = utc("2024-08-25T00:00:00Z")
    added = added_inputs(pitch, rows(cutoff), cutoff)
    assert {year: +counts for year, counts in added["years"].items()} == {
        "2024": dict(bench=1, event_pages=1, stitched=1)
    }
    assert added["month_utc"] == "2024-08-01T00:00:00+00:00" and added["on_pitch"]["matches"] == 0
    assert added_inputs(pitch, rows(later), later)["on_pitch"]["matches"] == 1
    unknown = [dict(row, available_utc=later) for row in rows(later)]
    assert added_inputs(read(), unknown, later)["on_pitch"]["matches"] == 0
    # Older archives have no whole-page receipts. Their rows still carry a clock each.
    for audit in audit_files(injury_database.parent / "state/audit/stats_ingest_audit.csv"):
        audit.unlink()
    assert read().clocks(members) == [utc(first), utc(second)]


def test_a_competition_uses_video_when_a_page_of_the_last_year_says_so(injury_database):
    from test_t164_players import _write_labels
    from zucai.predict.goal_pricing.health_inputs import added_inputs
    from zucai.predict.goal_pricing.history import load_corpus
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory

    _write_labels(injury_database)
    known = "2024-08-20T15:00:00Z"
    _write(injury_database, "lineups", "103", _lineups([60, 61]), known)
    page = _events(
        ("Var", "Goal cancelled", 30, 3, 31, None), ("Goal", "Normal Goal", 9, 1, 10, None)
    )
    _write(injury_database, "events", "103", [*page, *page[1:]], known)  # One goal too many.
    corpus = load_corpus(injury_database)
    pitch = PitchHistory(corpus, PlayerHistory.read(injury_database, full_metrics=True))
    for month, leagues in (("2024-09", {"英超"}), ("2025-08", {"英超"}), ("2025-09", set())):
        at = utc(month + "-01T00:00:00Z")
        scores = pitch.scores(at, corpus.view(at, extended_technical=True))
        assert scores.video_leagues == leagues and scores.receipt["matches"] == 0
        added = added_inputs(pitch, corpus.view(at, extended_technical=True), at)
        assert +added["years"]["2024"] == dict(bench=1, event_pages=1, video=1)


def test_health_report_lists_only_the_years_that_have_something():
    from zucai.predict.goal_pricing.health_report import _added

    years = {"2022": dict(bench=0), "2024": dict(bench=2, event_pages=1, stitched=1)}
    receipt = dict(matches=1, stints=2, players=24)
    listed = dict(sides=0, average=None)
    moves = dict(rows=1, years={})
    added = dict(years=years, on_pitch=receipt, absent_minutes=listed, transfers=moves)
    text = "\n".join(_added(dict(added, month_utc="2024-09-01T00:00:00+00:00")))
    assert "2022" not in text and "| 2024 | 2 | 1 | 0 | 0 | 1 |" in text
    assert "2024-09 用的在场攻防分" in text


def _small_fold(injury_database, **kwargs):
    from test_t164_players import (
        _TARGET,
        BASELINE,
        MotivationSchedule,
        PlayerHistory,
        _past_players,
        load_corpus,
        prepare_fold,
    )
    from test_t263_transfers import write_transfers

    _past_players(injury_database)
    write_transfers(injury_database.parent)
    corpus = load_corpus(injury_database, with_absences=True)
    context = prepare_fold(
        corpus,
        utc("2024-09-09T00:00:00Z"),
        parameters=BASELINE,
        schedule=MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True),
        zones={},
        players=PlayerHistory.read(injury_database, full_metrics=True),
        metric_profile=FULL_METRIC_PROFILE,
        **kwargs,
    )
    return context, corpus.fixture(_TARGET)


@pytest.mark.parametrize("order", [(True, False), (False, True)])
def test_month_scores_follow_the_neutral_list_of_their_fold(injury_database, order):
    from test_t164_players import BASELINE, prepare_fold
    from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

    known, month = "2024-08-20T15:00:00Z", utc("2024-09-01T00:00:00Z")
    _write(injury_database, "lineups", "103", _lineups([60, 61]), known)
    goal = ("Goal", "Normal Goal", 9, 1, 10, None)
    _write(injury_database, "events", "103", _events(goal), known)
    cache, features, hits = {}, {}, []
    first = _small_fold(injury_database, component_cache=cache)[0]
    (past,) = (r for r in first.personnel._snapshot(month)[0] if r["match_id"] == "fd:older")
    rule = None, instant(known).date(), frozenset((past["home"], past["away"]))
    listed, home = NeutralVenues(fixtures=frozenset({rule})), {}
    for uses_list in order:
        # The replay's control without the list shares one archive cache with the chosen fold.
        context = prepare_fold(
            first.corpus,
            first.cutoff,
            parameters=BASELINE,
            schedule=first.fold.schedule,
            zones={},
            players=first.personnel.players,
            metric_profile=FULL_METRIC_PROFILE,
            component_cache=cache,
            feature_cache=features,
            neutral_venues=listed if uses_list else NeutralVenues(),
        )
        lineups = context.personnel.lineups(
            context.fold.rows, context.cutoff, 10, 180, 900, False, EXTRAS
        )
        receipt = lineups.scores_at(month).receipt
        assert receipt["matches"] == 1
        home[uses_list] = receipt["home"]
        row = context.fold.rows[-1]
        for extras in ((), EXTRAS):
            context.fold._training_evidence(_trial(extras), row, row["kickoff_utc"])
        hits.append(context.fold.personnel_cache_hits)
    assert home[True] == 0 != home[False]
    # Only the evidence that knows no added input is the same with and without the list.
    assert hits == [0, 1]


def test_added_inputs_leave_everything_else_of_a_fold_alone(injury_database):
    cache = {}
    context, target = _small_fold(injury_database, component_cache=cache, feature_cache={})
    fold, trials = context.fold, [_trial(extras) for extras in ((), ("shape",), EXTRAS)]
    at, targets = context.cutoff, [target]
    plain = fold.inputs(trials[0], targets)[0]["personnel"]
    assert not any(isinstance(entry, dict) and "pitch" in entry for entry in cache.values())
    for trial in trials[1:]:
        slots = fold.inputs(trial, targets)[0]["personnel"]
        for side in ("home", "away"):
            names = {*model._EXTRA_VALUES, "usual_matches", "nominal_attack", "nominal_defense"}
            names |= {"nominal_joined_minutes"}
            if "transfers" not in trial.extras:
                names -= {"left_minutes", "joined_minutes", "nominal_joined_minutes"}
            names -= {"absent_minutes"} - {*trial.extras}
            assert set(slots[side].pop("extras")) == names
            assert slots[side].pop("transfers", None) is None
        assert slots == plain
    readers = [
        context.personnel.lineups(fold.rows, at, 10, 180, 900, False, trial.extras)
        for trial in trials
    ]
    assert [reader.roster for reader in readers] == [False, False, True]
    assert readers[0].pitch is None and readers[1].pitch is readers[2].pitch
    # The training rows of every setting go through one cache.
    row = fold.rows[-1]
    kept = [fold._training_evidence(trial, row, row["kickoff_utc"]) for trial in trials]
    assert ["extras" in slots["home"] for slots in kept] == [False, True, True]
    assert fold.personnel_cache_hits == 0
    assert fold._training_evidence(trials[1], row, row["kickoff_utc"]) is kept[1]


def test_a_match_without_rosters_is_the_same_match_with_absences_left_out(injury_database):
    """The daily file is refused as a whole when these two differ."""
    from zucai.predict.goal_pricing import daily
    from zucai.predict.goal_pricing.t164_daily import _absences

    context, target = _small_fold(injury_database)
    fold, trial = context.fold, _trial()
    target = dict(target, home_absence=None, away_absence=None)
    width = len(sum(model._full_personnel_fields(trial), ()))
    fold._fit[trial] = {
        scope: replace(part, slopes=np.r_[part.slopes[:-width], np.full(width, 0.1)])
        for scope, part in fold.fit(trial).items()
    }

    def both(nominal):
        values = dict.fromkeys(model._EXTRA_VALUES, 0.5)
        values.update(nominal_attack=nominal, nominal_defense=nominal, nominal_joined_minutes=0.5)
        fold._target_inputs.clear()
        fold._personnel = lambda *_, **__: dict(home=dict(extras=values), away={})
        return [fold.predict(trial, [target], use_absences=use)[0] for use in (False, True)]

    without, actual = both(0.5)
    assert not any(side["known"] for side in actual["t164_inputs"]["absence"].values())
    actual["absences"] = _absences(target, without, actual, full_profile=True)
    assert daily._valid_absence_effect(actual, without, context.cutoff)
    without, actual = both(0.9)
    assert actual["expected_home_goals"] != without["expected_home_goals"]


def _match(attack, defense, today, **weights):
    slot = dict(
        lineup_attack_delta=attack,
        lineup_defense_delta=defense,
        extras=dict(today_attack=today[0], today_defense=today[1]),
        expected_lineup=dict(
            source="official", reason=None, formation="4-3-3", would_start=[], replacements=[]
        ),
    )
    return dict(
        t164_fit=dict(personnel=weights),
        team_strengths=dict(home_expected_goals=2, away_expected_goals=1),
        absences={side: dict(missing_n=1, expected_goals_delta=-0.1) for side in ("home", "away")},
        t164_inputs=dict(personnel=dict(home=slot, away=slot)),
    )


@pytest.mark.parametrize(
    "attack,defense,today,weights,text",
    [
        (0.2, 0.2, (-0.4, -0.4), (1, 1, 1, 1), "，比平时弱"),
        (0.2, 0.2, (-0.4, -0.4), (1, 1, 0, 0), "，比平时强"),
        (0.2, 0.2, (-0.4, -0.4), (0, 1, 1, 0), "，进攻比平时弱、防守比平时强"),
        (0.2, 0.2, (-0.4, -0.4), (0, 0, 1, 1), "，比平时弱"),
        (None, None, (-0.4, 0.4), (1, 1, 1, 1), "，进攻比平时弱、防守比平时强"),
        (0.2, 0.2, (None, None), (1, 1, 1, 1), "，比平时强"),
        (None, None, (None, None), (1, 1, 1, 1), "，缺少实力对照"),
        (0.2, 0.2, (-0.4, -0.4), (0, 0, 0, 0), "学到的力度是 0"),
        (-0.2, -0.2, (0.4, 0.4), (1, 1), "，比平时弱"),
    ],
)
def test_daily_note_follows_what_the_model_really_did(attack, defense, today, weights, text):
    from zucai.digest_absences import _expected_note

    names = "expected_own_attack", "expected_other_defense"
    names += "own_today_attack", "other_today_defense"
    note = _expected_note(_match(attack, defense, today, **dict(zip(names, weights, strict=False))))
    assert text in note and ("力度是 0" in note) == (not any(weights))


def test_strength_check_and_report_count_both_measures():
    from test_t150_absences import _example, _fit
    from zucai.predict.goal_pricing.t150_absences import check_strength

    sample = _example()
    sample["sides"]["home"]["with_absences"] += 1e-12
    both = dict(expected_own_attack=0, expected_other_defense=0)
    for today, stops in (
        (dict(own_today_attack=0, other_today_defense=0), True),
        ({}, True),
        (dict(own_today_attack=0, other_today_defense=0.1), False),
    ):
        latest = dict(_fit(), personnel=dict(league={**both, **today}))
        if stops:
            with pytest.raises(ValueError, match="联赛组"):
                check_strength(latest, sample)
        else:
            check_strength(latest, sample)
    result = dict(
        example=dict(sample, configuration=dict(personnel_mode="expected")),
        quality={},
        monthly=[dict(_fit(), personnel=dict(league={**both, "own_today_attack": 0.1}))],
    )
    said = "".join(_until_blocks(result))
    assert "expected_own_attack 为 0" not in said and "expected_other_defense 为 0" in said


def _until_blocks(result):
    from unittest.mock import patch

    from zucai.predict.goal_pricing import t150_report

    lines = []
    with patch.object(t150_report, "render_quality", lambda quality: ()):
        for line in t150_report.render_absences(result, "d" * 40):
            if "伤停带上减不带" in line:
                break
            lines.append(line)
    return lines


@pytest.fixture
def replayed(inputs):
    return inputs("first")


def test_full_replay_starts_with_every_input_and_writes_what_it_kept(replayed):
    from zucai.predict.goal_pricing.version_parameters import read_version_parameters

    choice = json.loads((replayed / "selection.json").read_bytes())
    asked = [
        step["trials"] for step in choice["candidate_rounds"] if step["coordinate"] == "extras"
    ]
    assert len(asked) == len(choice["candidates"]) * len(EXTRAS)  # The referee has no round.
    assert asked[0][0]["config"]["extras"] == [*EXTRAS] and len(asked[0]) == 2
    version = read_version_parameters("t164-v99", path=replayed / "goal_pricing_t164-v99.json")
    assert version.trial == choice["candidates"][choice["primary"]]


def test_video_uses_regulation_and_stoppage_time_only():
    late = _item("Var", "Goal cancelled", 95)
    assert not read_page([late]).video
    page = read_page(
        [
            _item("Var", "Goal cancelled", 45, extra=1),
            _item("Var", "Goal Disallowed", 90, "away", extra=7),
            _item("Var", "Goal cancelled", -1),
            _item("Var", "Goal cancelled", None),
            late,
        ]
    )
    assert page.video and page.cancelled == (1, 1)


def test_bench_and_starters_reuse_the_same_player_number(monkeypatch):
    from zucai.predict.goal_pricing import t164_players as players

    def receipt(start, bench):
        return {
            "endpoint": "lineups",
            "outcome": "ingested",
            "provider_fixture_id": "123",
            "raw_sha256": "a" * 64,
            "raw_location": "lineups",
            "captured_utc": NOW.isoformat(),
            "detail": json.dumps(
                {"valid_keys": ["home:team", f"home:start:{start}", f"home:bench:{bench}"]}
            ),
        }

    rows = [receipt(52431, 67534), receipt(67534, 52431)]
    monkeypatch.setattr(players, "iter_audit", lambda path: rows)
    first, second = players._read_lineup_captures(None, {}, {})["123", "home"]
    assert first.starters == second.bench == (52431,)
    assert first.bench == second.starters == (67534,)
    assert first.starters[0] is second.bench[0]
    assert first.bench[0] is second.starters[0]
