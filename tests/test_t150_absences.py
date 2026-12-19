"""Owner policy, sign gate and strict weekly/replay comparisons."""

from datetime import UTC, datetime, timedelta
from math import log

import pytest

from test_t164_report import _row, _write
from test_t164_version_parameters import selected_document
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t150_absences import check_strength
from zucai.predict.goal_pricing.t150_report import render_absences, weekly_impact
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_report import summarize
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters
from zucai.scoreboard.weekly_render import _absence_line


@pytest.mark.parametrize("mode", ["expected", "weighted"])
def test_fixed_trial_and_training_audit_have_no_count_or_lineup_arm(mode):
    doc = dict(selected_document(), model_version="t164-v1", metric_profile=FULL_METRIC_PROFILE)
    selected = doc["selected_configuration"]
    selected.update(personnel_mode=mode, use_absence_counts=False)
    trial = Trial(**validate_version_parameters(doc)["selected_configuration"])
    params, base = select_parameters(
        lambda choices: [0.0] * len(choices), coordinates=FULL_BASE_COORDINATES
    )
    plan = comparison_plan(params, trial, base, neutral_empty=True)
    for comparison in plan.values():
        for arm in (comparison.use, comparison.without):
            assert arm.trial.personnel_mode == mode and not arm.trial.use_absence_counts
    assert not {"absence_count", "lineup_strength"} & plan.keys()
    assert "人数" not in plan["strict_training_absence"].label
    for setting in (True, 0, None):
        selected["use_absence_counts"] = setting
        with pytest.raises(ValueError):
            validate_version_parameters(doc)
    for mode in ("count", "lineup"):
        selected.update(personnel_mode=mode, use_absence_counts=False)
        with pytest.raises(ValueError):
            validate_version_parameters(doc)
        del selected["use_absence_counts"]
        assert Trial(
            **validate_version_parameters(doc)["selected_configuration"]
        ).use_absence_counts


def _fit(own=0.0, other=0.1):
    return dict(
        cutoff_utc="2026-12-01T00:00:00Z",
        n_sides=464,
        training=dict(captured=7, backfilled=18),
        personnel=dict(
            league=dict(weighted_own_attack=own, weighted_other_defense=other),
            nonleague=dict(weighted_own_attack=0.25, weighted_other_defense=0.5),
        ),
    )


def _example():
    return dict(
        **_fit(),
        matches=34,
        configuration=dict(personnel_mode="weighted", use_absence_counts=False),
        sides={
            side: dict(
                players=[
                    dict(name="Kane", player_id=184, minutes_share=0.8, attack=0.5, defense=0.2)
                ],
                attack=0.5,
                defense=0.2,
                without_absences=1,
                with_absences=1,
            )
            for side in ("home", "away")
        },
    )


def test_both_zero_or_unchanged_example_stop_and_one_positive_continues():
    sample = _example()
    with pytest.raises(ValueError, match="两队"):
        check_strength(_fit(), sample)
    sample["sides"]["home"]["with_absences"] += 1e-12
    with pytest.raises(ValueError, match="联赛组"):
        check_strength(_fit(0, 0), sample)
    check_strength(_fit(0, 0.5), sample)
    check_strength(_fit(0.5, 0), sample)


def test_strict_coverage_and_paired_utc_weeks_do_not_need_prices(tmp_path):
    models, refs = tmp_path / "models", tmp_path / "refs"
    rows = []
    for i, date in enumerate(("2026-12-01", "2026-12-05", "2026-12-08", "2026-12-10")):
        row = _row(str(i), date + "T12:00:00Z")
        row["team_ids"] = [1, 2]
        if i != 3:
            row["predictions"]["t164-a"]["t164_inputs"] = dict(
                absence=dict(home={"known": True}, away={"known": False}),
                personnel=dict(
                    home=dict(
                        absence_attack=0.2,
                        absence_defense=0.1,
                        absence_players=[
                            dict(strength_basis=b)
                            for b in (
                                "measured",
                                "position_mean",
                                "no_observed_minutes_share",
                                "team_mean",
                            )
                        ],
                    ),
                    away=dict(absence_attack=None, absence_defense=None, absence_players=None),
                ),
            )
        row["predictions"]["without_absences"] = row["predictions"]["t148-v1"]
        rows.append(row)
    _write(models, rows)
    _write(refs, [dict(match_id=row["match_id"], comparisons={}) for row in rows])
    r = summarize(models, refs, primary="t164-a")["absences"]
    assert r["coverage"] == dict(
        players=12,
        measured=3,
        position_mean=3,
        team_mean=3,
        no_observed_minutes_share=3,
        empty_sides=3,
        listed_empty=0,
    )
    assert r["team_matches"] == {"1": 3, "2": 3}
    assert r["blocks"]["holdout"]["n"] == 1
    assert r["blocks"]["fresh"]["n"] == 2
    pair = r["blocks"]["combined"]["pools"]["had"]
    assert (pair["n"], pair["blocks"]) == (3, 2)
    assert pair["difference"] == pytest.approx(log(0.4 / 0.5))
    assert pair["interval"] == pytest.approx([pair["difference"]] * 2)
    r.update(
        monthly=[_fit()],
        example=_example(),
        review=dict(
            counts=dict(statistics=5, events=3, players=2, lineups=1),
            teams=[dict(team_id=1, name="主队", errors=2)],
        ),
    )
    text = "\n".join(render_absences(r, "d" * 40))
    for phrase in (
        "伤停带上减不带",
        "周数不够，区间不可靠",
        "| 7 | 18 |",
        "| 主队 | 2 | 3 |",
        "本队缺阵的进攻分不会直接扣减",
        "Kane",
        "41dbcf2d",
        "d" * 40,
    ):
        assert phrase in text
    assert "只数人数" not in text


def test_weekly_uses_strict_pairs_per_pool_and_waits_four_utc_weeks():
    switch = datetime(2026, 10, 4, 18, tzinfo=UTC)

    def match(i, strict=True):
        # Sunday UTC is Monday in Beijing. The second match is Monday UTC.
        k = switch + timedelta(weeks=i - 1, hours=7) if i else switch + timedelta(hours=1)
        return dict(
            kickoff_utc=k.isoformat(),
            generated_utc=(k - timedelta(minutes=5)).isoformat(),
            strict_absences=strict,
            scores=dict(
                with_absences={p: {"log_loss": i / 10} for p in BUCKETS},
                without_absences={p: {"log_loss": 0.2} for p in BUCKETS if p != "hafu" or i},
            ),
        )

    rows = [match(-1), match(0), match(1), match(2), match(4, False)]
    early = weekly_impact(rows, switch)
    assert early["n"] == 3 and early["pools"]["had"]["interval"] is None
    rows.append(match(3))
    current = weekly_impact(rows, switch)
    assert current["pools"]["had"]["difference"] == pytest.approx(-0.05)
    assert current["pools"]["had"]["blocks"] == 4
    assert current["pools"]["had"]["interval"] is not None
    assert current["pools"]["hafu"]["blocks"] == 3
    assert current["pools"]["hafu"]["interval"] is None
    line = _absence_line(current)
    assert "2026-10-05" in line and "周数不够，区间不可靠" in line
    assert "伤停起了多大作用" in line
    mature = weekly_impact([match(i) for i in range(13)], switch)
    assert "区间不可靠" not in _absence_line(mature)


def test_weekly_filters_only_same_batch_before_kickoff_and_never_a_fallback(monkeypatch):
    from zucai.scoreboard import weekly

    kickoff = datetime(2026, 12, 17, 20, tzinfo=UTC)
    released = kickoff - timedelta(hours=2)
    row = dict(
        match_id="jc:1",
        batch_id="day",
        generated_utc=released.isoformat(),
        kickoff_utc=kickoff.isoformat(),
        published_utc=released.isoformat(),
        model_name="goal-pricing",
        model_version="t164-v1",
        league="德甲",
        home="甲",
        away="乙",
        forecast_path="batch",
        forecast_sha256="a" * 64,
    )
    result = dict(
        home_goals=2,
        away_goals=1,
        ht_home_goals=None,
        ht_away_goals=None,
        available_utc=(kickoff + timedelta(hours=2)).isoformat(),
    )
    inputs = {"absence": {"home": {"known": False}, "away": {"known": True}}}
    pick = dict(
        status="predicted",
        probabilities={"had": {"h": 0.6, "d": 0.3, "a": 0.1}},
        t164_inputs=inputs,
    )
    source = dict(
        goal_path="model",
        goal_published=released,
        absences={"jc:1": pick},
        no_absences={"jc:1": pick},
        old_published=None,
    )
    monkeypatch.setattr(weekly, "archived_scores", lambda *_: ({}, {}))
    monkeypatch.setattr(weekly, "odds_scores", lambda *_: {})
    monkeypatch.setattr(weekly, "_attachments", lambda *_: source)

    def record(**updates):
        return weekly._record(
            None,
            {"files": {"model": "b" * 64}},
            {"batch": ({}, {})},
            dict(row, **updates),
            {"record_id": "id"},
            result,
            {},
            [],
            {},
            released,
        )

    assert record()["strict_absences"]
    assert "strict_absences" not in record(model_version="t148-v1")
    assert "strict_absences" not in record(formal_fallback_reason="old")
    inputs["absence"]["away"]["known"] = False
    assert not record()["strict_absences"]
    source["goal_published"] = kickoff
    assert "strict_absences" not in record()
    source.update(goal_published=released, no_absences={})
    assert "strict_absences" not in record()


def test_gate_refits_each_month_and_frozen_day_with_locked_configuration(monkeypatch):
    from types import SimpleNamespace

    from zucai.predict.base import utc
    from zucai.predict.goal_pricing import t150_absences as check

    cutoff = utc("2026-12-17T14:54:56.767814Z")
    frozen = object()
    seen = []
    trial = Trial("t164-b", 10, False, 0, "earned", "expected", 10, use_absence_counts=False)

    def prepare(at, params):
        seen.append(at)
        return SimpleNamespace(
            cutoff=at,
            coefficients=lambda cfg: {
                "players": dict(n_sides=23),
                "candidate": dict(
                    league=dict(personnel=dict(expected_own_attack=0.0, expected_other_defense=0.1))
                ),
            },
            fold=SimpleNamespace(
                training_player_absence_counts=lambda cfg: dict(captured=2, backfilled=3)
            ),
        )

    def sample(ctx, cfg, rosters):
        assert ctx.cutoff == cutoff and cfg is trial and rosters is frozen
        item = _example()
        item["sides"]["away"]["with_absences"] = 0.91
        return item

    monkeypatch.setattr(check, "read_example", lambda root: (cutoff, frozen))
    monkeypatch.setattr(check, "example", sample)
    audit = check.audit_strength(SimpleNamespace(_new_fold=prepare), None, cutoff, None, trial)
    assert [d.isoformat() for d in seen[:-1]] == [
        f"2026-{i:02}-01T00:00:00+00:00" for i in range(7, 13)
    ]
    assert seen[-1] == cutoff
    assert all(m["training"] == dict(captured=2, backfilled=3) for m in audit["monthly"])
