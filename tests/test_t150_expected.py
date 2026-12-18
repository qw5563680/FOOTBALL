"""T150-4, pre-kickoff features and rolling starting XI."""

from datetime import timedelta

import numpy as np
import pytest
from scipy.optimize import minimize
from scipy.special import expit

from test_injuries_storage import injury_database as injury_database
from zucai.predict.base import utc
from zucai.predict.goal_pricing.t164_expected_lineup import (
    FEATURES,
    Game,
    candidates,
    fit_logit,
    model_group,
    pick,
    predict_lineup,
)

NOW = utc("2026-12-12T12:00:00Z")


def games(days=3.99):
    rows = []
    for i, (age, league) in enumerate(((days, "德国杯"), (10, "德甲"), (121, "德甲"))):
        lines = dict(enumerate("GDDDDMMMFFF", start=1))
        if i == 1:
            lines[2] = "M"
            lines[13] = lines.pop(3)
        if i == 0:
            lines[12] = lines.pop(3)
        minutes = {**dict.fromkeys(lines, 90), 14: 10, 15: 0, 16: 2, 2: 60}
        rows.append(
            Game(
                NOW - timedelta(days=age),
                league,
                tuple(lines),
                lines,
                minutes,
                {2} if i == 0 else set(),
            )
        )
    return rows


def test_candidates_and_all_features():
    prior = games()
    pool = candidates(prior, NOW, "德甲", {4}, {14: "M", 15: "D"})
    assert set(pool) == set(range(1, 15)) - {4}
    assert pool[2][0] == "D"
    assert pool[14][0] == "M"
    assert len(FEATURES) == 19
    assert pool[2][1] == pytest.approx(
        [1, 1, 1, 1, 1, 1, 1, 180 / 270, 1, 1, 0, 1, 0, 0, 3.99 / 120, 1, 0, 0, 5 / 10]
    )
    assert pool[3][1][2:6] == pytest.approx([0.49 / 2.19, 0.49 / 1.19, 1, 0.49 / 2.19])
    assert pool[3][1][14] == pool[14][1][14] == 1
    assert pool[14][1][15:18] == [0, 1, 0]
    assert pool[11][1][15:18] == [0, 0, 1]
    assert pool[1][1][15:18] == [0, 0, 0]
    for league, anchor, has_same in (("德甲", 0, 1), ("英超", 1, 0), ("德国杯", 1, 1)):
        values = candidates(prior, NOW, league, (), {})[12][1]
        assert values[0] == anchor and values[4] == has_same
    prior[2].lines[2] = "F"
    assert candidates(prior, NOW, "德甲", (), {})[2][0] == "D"
    prior[0].missing.add(12)
    assert candidates(prior, NOW, "德甲", (), {})[12][1][5] == 0


@pytest.mark.parametrize("days,values", [(4, [0, 0, 1, 0, 1, 0]), (7, [0, 0, 0, 0, 0, 1])])
def test_rest_boundaries(days, values):
    assert candidates(games(days), NOW, "德甲", (), {})[2][1][8:14] == values


def test_newton_matches_independent_fit():
    x = np.sin(np.arange(19 * 300).reshape(-1, 19) ** 1.3)
    y = (np.arange(len(x)) % 3 == 0).astype(float)
    fit = fit_logit(x, y)
    np.testing.assert_array_equal(fit, fit_logit(x, y))
    design = np.column_stack((np.ones(len(y)), x))

    def objective(b):
        z = design @ b
        return (np.logaddexp(0, z) - y * z).sum() + 0.5 * b[1:] @ b[1:], design.T @ (
            expit(z) - y
        ) + np.r_[0, b[1:]]

    other = minimize(objective, np.zeros(20), jac=True, method="BFGS", tol=1e-10)
    np.testing.assert_allclose(fit, other.x, rtol=0, atol=1e-6)
    assert [model_group(league) for league in ("德甲", "欧冠", "德国杯", "世界杯", "未知")] == [
        "league",
        "uefa",
        "cup",
        "national_other",
        "national_other",
    ]


def test_unconstrained_outfield_ties_replacements_and_reasons():
    players = [
        dict(player_id=p, line="G" if p < 3 else "D", probability=0.6 if p == 2 else 0.5)
        for p in reversed(range(1, 15))
    ]
    assert pick(players) == ([2, *range(3, 13)], None)
    assert pick(players[:-2])[1] == "没有门将候选"
    assert pick(players[3:])[1] == "外场候选不足 10 人"

    def guess(missing, prior=None, beta=(0,) * 20):
        return predict_lineup(
            games() if prior is None else prior, NOW, "德甲", missing, {14: "M"}, beta
        )

    assert guess([], games()[:2])["reason"] == "看得清的场不足"
    assert guess([], beta=None)["reason"] == "学把握的样本不够"
    assert guess([1])["reason"] == "没有门将候选"
    assert guess([2])["replacements"] == [12]
    result = guess([2, 12])
    assert result["replacements"] == [13] and result["would_start"] == [2]
    assert result["without_missing"] == guess([])["starters"]
    assert guess(None)["starters"] == guess([])["starters"]


def test_only_expected_strength_signals_and_usable_flags():
    from zucai.predict.goal_pricing.t164_model import (
        Trial,
        _full_personnel_columns,
        _full_personnel_fields,
    )

    trial = Trial("t164-b", 10, False, 0, "earned", "expected", 10, use_absence_counts=False)
    flags, signals = _full_personnel_fields(trial)
    assert signals == ("expected_own_attack", "expected_other_defense") and len(flags) == 4
    sides = dict(
        home=dict(lineup_attack_delta=-2, lineup_defense_delta=-3, absence_attack=10),
        away=dict(lineup_attack_delta=1, lineup_defense_delta=2, absence_defense=10),
    )

    def columns(n=0, enabled=True, disabled=()):
        return _full_personnel_columns(
            trial, [(n, 8), (8, n)], sides, use_absences=enabled, disabled=set(disabled)
        )

    assert columns() == [[1, 1, 1, 1, -2, -2], [1, 1, 1, 1, 1, 3]]
    assert columns(np.nan) == [[0, 1, 0, 1, 0, -2], [1, 0, 1, 0, 1, 0]]
    assert columns(enabled=False) == columns(disabled=["player_strength"]) == [[0] * 6] * 2
    del sides["home"]
    assert columns() == columns(np.nan)


@pytest.mark.parametrize(
    "official,zero,reason",
    [
        (False, False, None),
        (True, False, None),
        (False, True, None),
        (False, False, "看得清的场不足"),
    ],
)
def test_digest_has_replacements_or_explicit_reason(official, zero, reason):
    from zucai.digest_absences import _impact_note, _reading

    sides = ["home", "away"]
    match = dict(
        t164_fit=dict(
            personnel=dict(expected_own_attack=0 if zero else 0.1, expected_other_defense=0)
        ),
        team_strengths=dict(home_expected_goals=2, away_expected_goals=1),
        absences={side: dict(missing_n=1, expected_goals_delta=-0.1) for side in sides},
        t164_inputs=dict(
            personnel={
                side: dict(
                    lineup_attack_delta=-1,
                    lineup_defense_delta=-0.3,
                    expected_lineup=dict(
                        source="official" if official else "predicted",
                        reason=reason,
                        formation="4-3-3",
                        would_start=[12],
                        replacements=[13],
                        names={"12": "Kane", "13": "Karl"},
                    ),
                )
                for side in sides
            }
        ),
    )
    text = _impact_note(match, {}, "expected")
    if zero:
        assert (
            text
            == "按猜的首发计入：这一班学到的力度是 0，缺阵没有改动预测；主队缺 1 人、客队缺 1 人"
        )
    elif reason:
        assert "客队猜不出首发（最近看得清首发的比赛不足 3 场），缺阵没有计入" in text
    elif official:
        assert "按官方首发计入" in text and "顶上来" not in text
    else:
        assert "其中本来会首发的 1 人（Kane），顶上来的是 Karl" in text
        assert "猜的阵型 4-3-3，比平时弱" in text and "2.10→2.00（−4.8%）" in text
    assert "教练针对对手临时变阵" in _reading("expected")


def _history(change=False, *, leagues=("德甲",), late=False):
    from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
    from zucai.predict.goal_pricing.t164_players import PlayerHistory, _Appearance, _Record

    records, fixtures = {}, {}
    start = utc("2024-01-01T12:00:00Z")
    for i in range(300 * len(leagues)):
        kickoff = start + timedelta(days=i / len(leagues))
        known = kickoff + timedelta(hours=2)
        key = f"apif:{i + 1}"
        fixtures[key] = dict(
            match_id=key,
            home_id=1 if len(leagues) == 1 else 10000 + i % len(leagues),
            away_id=i + 2,
            kickoff_utc=kickoff,
            league=leagues[i % len(leagues)],
            available_utc=known,
        )
        lines = dict(enumerate("GDDDDMMMFFFFF", 1))
        bench = {11 + i % 3, 9 + i % 2}
        if late and i == 288:
            known = utc("2024-11-01T00:00:00Z")
        if change and i == 288:
            bench = {2, 3}
        records[key, "home"] = [
            _Record(
                str(i + 1),
                known,
                known,
                known,
                "hash",
                "file",
                "player_stats",
                p,
                1,
                False,
                _Appearance(p, 20 if p in bench else 90, line, (), p not in bench),
                name=f"P{p}",
            )
            for p, line in lines.items()
        ]
    players = PlayerHistory(records, fixtures, (), None, {}, full_metrics=True)
    engine = ExpectedLineups(
        players, list(fixtures.values()), utc("2024-12-01T00:00:00Z"), lambda t: lines, {}, {}
    )
    return engine, fixtures["apif:289"], lines


def test_changing_actual_lineup_and_minutes_cannot_change_prediction_or_earlier_models():
    from zucai.predict.goal_pricing.t164_expected_lineup import month_of

    engine, target, positions = _history()
    changed, _, _ = _history(change=True)
    kickoff = target["kickoff_utc"]
    month = month_of(kickoff)
    previous = month - timedelta(days=30)
    later = month + timedelta(days=31)
    assert engine.models_at(previous) == changed.models_at(previous)
    assert engine.models_at(month) == changed.models_at(month)
    assert engine.models_at(later) != changed.models_at(later)
    assert engine.models_at(later) == _history()[0].models_at(later)

    def run(reader):
        return reader.predict(target, 1, kickoff, [], positions)

    assert run(engine) == run(changed) == run(_history()[0])
    assert len(run(engine)["starters"]) == 11
    receipt = engine.receipts()["months"][month.isoformat()]["groups"]
    assert len(receipt["league"]["coefficients"]) == 20
    assert all(receipt[group]["rows"] == 0 for group in ["cup", "uefa", "national_other"])
    assert engine.models_at(utc("2024-06-01T00:00:00Z"))["league"]["coefficients"] is None


def test_missing_roster_and_recomputed_display_only_xi():
    from zucai.predict.goal_pricing import t164_expected_lineup as module
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history()
    at = target["kickoff_utc"]
    scores = {p: (p / 10, p / 12) for p in positions}
    squads = _Squads(
        scores, {}, module.month_of(at), 180, 10, rosters={}, player_positions=positions
    )

    def slot(missing, details=True):
        return engine.evidence(target, 1, at, missing, None, squads, None, details=details)

    unknown = slot(None)
    empty = slot(())
    assert unknown["lineup_attack_delta"] is None and not unknown["expected_lineup"]["roster_known"]
    assert empty["lineup_attack_delta"] is not None and empty["expected_lineup"]["roster_known"]
    assert unknown["expected_lineup"]["starters"] == empty["expected_lineup"]["starters"]
    main = slot([2])
    training = slot([2], False)
    assert main["expected_lineup"]["would_start"] == [2]
    assert "without_missing" not in training["expected_lineup"]
    assert main["lineup_attack_delta"] == training["lineup_attack_delta"]
    assert main["lineup_defense_delta"] == training["lineup_defense_delta"]
    from zucai.predict.goal_pricing.t150_lineup_report import Quality, render_quality

    q = Quality()
    info = main["expected_lineup"]
    actual = info["starters"]
    q.add("德甲", info, actual, {p: positions[p] for p in actual})
    report = q.summary()
    assert report["groups"]["league"]["expected"] == 11
    assert report["groups"]["known"]["without_missing"] == 10
    assert report["formation"] == [1, 1] and sum(b["n"] for b in report["bins"]) == 12
    assert "平均首发率基线" in "\n".join(render_quality({"fresh": report}))


def test_player_database_official_and_backfill_clocks(injury_database):
    from test_t164_players import (
        _AT,
        _BACKFILL_CAPTURE,
        _TARGET,
        BASELINE,
        FULL_METRIC_PROFILE,
        MotivationSchedule,
        PlayerHistory,
        Trial,
        _finish,
        _lineup,
        _past_players,
        _seal,
        ingest,
        load_corpus,
        prepare_fold,
    )

    _past_players(injury_database)
    _lineup(injury_database, "2024-09-10T10:00:00Z", away=range(51, 62))
    ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    _finish(injury_database)
    _seal(injury_database)
    corpus = load_corpus(injury_database, with_absences=True)
    archive = PlayerHistory.read(injury_database, full_metrics=True)
    context = prepare_fold(
        corpus,
        utc("2024-09-17T00:00:00Z"),
        parameters=BASELINE,
        schedule=MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True),
        zones={},
        players=archive,
        metric_profile=FULL_METRIC_PROFILE,
    )
    trial = Trial("t164-b", 10, False, 0, "goals", "expected", 10, use_absence_counts=False)
    inputs = context.fold._personnel(corpus.fixture(_TARGET), utc(_AT), trial)
    for slot in inputs.values():
        assert slot["expected_lineup"]["source"] == "official"
        assert not slot["expected_lineup"]["roster_known"]
        assert slot["lineup_attack_delta"] is None
    row = next(row for row in context.fold.rows if row["match_id"] == _TARGET)
    fitted = context.fold._personnel(row, row["kickoff_utc"], trial, training=True)
    assert fitted["home"]["expected_lineup"]["roster_known"]
    assert fitted["home"]["lineup_attack_delta"] is not None


def test_confirmed_only_and_strict_clocks_for_frozen_lists():
    from zucai.absences import LISTED
    from zucai.predict.goal_pricing.t164_context import _full_frozen_absences

    target = dict(kickoff_utc=NOW)
    page = dict(
        page=dict(collected_utc=NOW - timedelta(minutes=30)),
        home=dict(
            status=LISTED,
            missing_n=1,
            records=[dict(status="确定缺阵", player_id="2"), dict(status="存疑", player_id="3")],
        ),
        away=dict(status=LISTED, missing_n=0, records=[]),
    )
    assert _full_frozen_absences(target, page, NOW - timedelta(hours=1)) is target
    roster = _full_frozen_absences(target, page, NOW - timedelta(minutes=30))["absence_roster"]
    assert roster == {"home": (2,), "away": ()}
    pool = candidates(games(), NOW, "德甲", roster["home"], {})
    assert 2 not in pool and 3 in pool
    page["page"]["collected_utc"] = NOW
    assert _full_frozen_absences(target, page, NOW + timedelta(minutes=1)) is target


def test_exact_threshold_and_calibration():
    from zucai.predict.goal_pricing.t150_lineup_report import Quality
    from zucai.predict.goal_pricing.t164_expected_lineup import fit_group

    x = np.zeros((4000, 19))
    y = np.arange(4000) % 2
    assert fit_group([(NOW, x[:-1], y[:-1])])["coefficients"] is None
    assert fit_group([(NOW, x, y)])["coefficients"] == [0] * 20
    q = Quality()
    info = dict(
        source="predicted",
        reason=None,
        roster_known=True,
        starters=list(range(11)),
        previous=list(range(1, 12)),
        without_missing=list(range(2, 13)),
        returning=[0, 12],
        candidates=[dict(player_id=0, probability=0.75), dict(player_id=12, probability=0.1)],
        formation="4-3-3",
    )
    actual = list(range(11))
    q.add("世界杯", info, actual, {})
    q.add("世界杯", dict(info, source="official"), actual, {})
    q.add("世界杯", dict(info, source="unavailable", reason="没有门将候选"), actual, {})
    report = q.summary()
    assert report["coverage"] == {"official": 1, "predicted": 1, "没有门将候选": 1}
    assert report["returns"] == [1, 1] and report["formation"] == [0, 0]
    assert report["groups"]["national"] == dict(n=1, expected=11, previous=10, without_missing=9)
    assert report["bins"][1]["actual"] == 0 and report["bins"][7]["actual"] == 1
    assert report["brier"] == pytest.approx((0.25**2 + 0.1**2) / 2) and report["constant"] == 0.25


def test_categories_are_fitted_separately_and_delayed_labels_wait():
    leagues = ("德甲", "欧冠", "德国杯", "世界杯")
    month = utc("2024-11-01T00:00:00Z")
    groups = _history(leagues=leagues)[0].models_at(month)
    changed = _history(True, leagues=leagues)[0].models_at(month)
    assert all(v["positive"] >= 2000 and len(v["coefficients"]) == 20 for v in groups.values())
    assert [key for key in groups if groups[key] != changed[key]] == ["league"]
    late = _history(late=True)[0]
    changed_late = _history(True, late=True)[0]
    assert late.models_at(month) == changed_late.models_at(month)
    later = utc("2024-12-01T00:00:00Z")
    assert late.models_at(later) != changed_late.models_at(later)
    assert late.models_at(later) == _history(late=True)[0].models_at(later)


def test_expected_report_uses_frozen_mode_and_real_candidate_labels():
    from zucai.predict.goal_pricing.t150_lineup_report import render_example
    from zucai.predict.goal_pricing.t164_report import _selection_data

    lines = _selection_data(dict(n=10, features={}), {}, expected=True)
    assert "猜首发的对照组训练只用开赛前名单" in "".join(lines)
    assert "人数和按人算缺阵" not in "".join(lines)
    lineup = predict_lineup(games(), NOW, "德甲", [2], {14: "M"}, (0,) * 20)
    lineup.update(source="predicted")
    lineup["names"].update({"2": "Kane", "12": "Karl"})
    side = dict(lineup=lineup, attack=-0.1, defense=-0.05, with_absences=1.3, without_absences=1.5)
    sample = dict(cutoff_utc=NOW.isoformat(), sides=dict(home=side, away=side))
    output = "\n".join(render_example(sample, "commit"))
    assert "Kane" in output and "Karl" in output and "4.340 / 0.859" in output
