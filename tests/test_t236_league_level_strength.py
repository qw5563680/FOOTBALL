"""Synthetic T236 experiments. No web sources, prices or production data."""

import gzip
import hashlib
import json
import math
import sqlite3
from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing import evaluation, model
from zucai.predict.goal_pricing import level_trial as trial

CUT = pd.Timestamp("2026-08-01T12:00Z")
PARAMS = model.Parameters(half_life_days=730)


def _game(league, home, away, age, score=(1, 1)):
    kickoff = CUT - pd.Timedelta(days=age)
    return dict(
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=kickoff,
        available_utc=kickoff + pd.Timedelta(hours=2),
        home_goals=int(score[0]),
        away_goals=int(score[1]),
        ht_home_goals=int(score[0]) // 2,
        ht_away_goals=int(score[1]) // 2,
    )


def _two_tiers():
    # Only two promoted teams connect the 12-team divisions. The leader of the
    # lower division has not played in the upper one.
    rng = np.random.default_rng(236)
    rows = []
    for league, start in (("英超", 0), ("英冠", 12)):
        for home in range(12):
            for away in range(12):
                if home == away:
                    continue
                diff = 0.03 * (away - home) + 0.18 * ((home == 0) - (away == 0))
                goals = rng.poisson(np.exp([0.36 + diff, 0.16 - diff]))
                rows.append(_game(league, start + home, start + away, 90 + home * 12 + away, goals))
    for team in (13, 14):
        for opponent in range(12):
            rows.append(
                _game("英超", opponent, team, 30 + opponent, (2 + opponent % 2, opponent % 2))
            )
    return rows


def _database(path):
    engine = get_engine(path)
    init_db(engine)
    with session_scope(engine) as s:
        s.add_all(Team(id=i, name=f"合成{i}") for i in range(1, 7))
        s.flush()
        games = [(f"2022-01-{i + 1:02d}", "英超", 1 + i % 3, 1 + (i + 1) % 3) for i in range(18)]
        games += [
            ("2022-09-01", "英超", 1, 2),
            ("2022-10-12", "欧冠", 2, 3),
            ("2025-07-28", "英冠", 4, 5),
            ("2025-08-07", "英超", 4, 1),
            ("2025-08-22", "英超", 3, 2),
            ("2025-09-20", "英冠", 2, 4),
            ("2026-07-12", "英超", 6, 4),
            ("2026-07-20", "中超", 1, 2),
            ("2026-07-30", "欧预赛", 3, 4),
        ]
        for i, (day, league, h, a) in enumerate(games):
            at = pd.Timestamp(day + "T12:00Z")
            key = f"jc:{i}"
            s.add(
                Match(
                    match_id=key,
                    source="jc",
                    league=league,
                    home_team_id=h,
                    away_team_id=a,
                    kickoff_utc=at,
                    status="finished",
                )
            )
            s.flush()
            # A completed game with no scored target still determines promotion.
            if day != "2025-07-28":
                s.add(
                    Result(
                        match_id=key,
                        home_goals=1 + i % 3,
                        away_goals=i % 2,
                        ht_home_goals=i % 2,
                        ht_away_goals=0,
                        available_utc=at + pd.Timedelta(hours=3),
                        available_source="captured",
                    )
                )
    engine.dispose()
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE odds")
        db.execute("DROP TABLE closing_odds")


def test_trial_outputs_and_parallel_reproducibility(tmp_path):
    path = tmp_path / "sample.db"
    _database(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    first, second = tmp_path / "one", tmp_path / "two"
    args = ["--db", str(path), "--as-of", CUT.isoformat(), "--fixture", "--out"]
    trial.main([*args, str(first)])
    original = {p.name: p.read_bytes() for p in first.iterdir()}
    with pytest.raises(FileExistsError):
        trial.main([*args, str(first)])
    assert original == {p.name: p.read_bytes() for p in first.iterdir()}
    trial.main([*args, str(second), "--workers", "2", "--params-file", str(trial.DEFAULT_PARAMS)])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert original.keys() == {
        "timing.json",
        "summary.json",
        "README.md",
        "SHA256SUMS",
        trial.PREDICTIONS,
    }
    assert original["SHA256SUMS"] == (second / "SHA256SUMS").read_bytes()
    listed = set()
    for line in original["SHA256SUMS"].decode().splitlines():
        value, name = line.split("  ")
        assert hashlib.sha256(original[name]).hexdigest() == value
        assert original[name] == (second / name).read_bytes()
        listed.add(name)
    assert listed == {"summary.json", "README.md", trial.PREDICTIONS}
    doc = json.loads(original["summary.json"])
    assert doc["database_sha256"] == digest and doc["fixture"]
    assert doc["used_after_cutoff"] == 0 and doc["parameters"] == asdict(PARAMS)
    assert "seconds" not in str(doc)
    assert "合成夹具" in original["README.md"].decode()
    assert doc["grouping"]["all"]["n"] == 8
    assert doc["grouping"]["holdout"]["group_fallback_matches"] == 1
    assert set(doc["premier_seasons"]) == {"2223", "2526", "2627"}
    for scopes in doc["scopes"].values():
        assert len(scopes) == 9 and {"英超", "欧冠", "中超", "欧预赛"} <= scopes.keys()
        assert [r["level_sd"] for r in scopes["全部"]] == list(trial.WIDTHS)
    assert doc["team_groups"]["selection_holdout"]["升上英超的队"][0]["n"] == 2
    # Both teams in the September second-tier game played in the top tier in August.
    assert doc["team_groups"]["all"]["降下来的队"][0]["n"] == 2
    assert original[trial.PREDICTIONS][4:8] == bytes(4)
    records = [json.loads(s) for s in gzip.decompress(original[trial.PREDICTIONS]).splitlines()]
    assert len(records) == 8 * 5
    for row in records:
        assert row["fixture"] and not row["bet_allowed"]
        assert set(row["probabilities"]) == set(trial.POOLS)
        assert row["level_sd"] in trial.WIDTHS
        assert pd.Timestamp(row["cutoff_utc"]) < pd.Timestamp(row["kickoff_utc"])
    for candidate in doc["selection"]["candidates"]:
        losses = [
            -math.log(row["probabilities"]["crs"][evaluation.actual_buckets(row)["crs"]])
            for row in records
            if row["window"] == "selection" and row["level_sd"] == candidate["level_sd"]
        ]
        assert len(losses) == 3
        assert candidate["selection_crs_loss"] == pytest.approx(math.fsum(losses) / 3)
    assert len(json.loads(original["timing.json"])["fits"]) == len(doc["folds"])
    path.with_name(path.name + "-wal").write_bytes(b"not static")
    with pytest.raises(ValueError, match="静态"):
        trial.main([*args, str(tmp_path / "blocked")])


def _strengths(m):
    return m.attack, m.defense, m.log_league_rates, m.home_advantage


def test_off_equals_original_strength_and_all_grids_bit_for_bit():
    rows = _two_tiers()
    data = model.prepare(rows, CUT)
    weights = model.training_weights(rows, CUT, PARAMS, {})
    attack, defense, rates, homes, logs = model._fit_strength(data, PARAMS, np.tile(weights, 2))
    original = (attack, defense, rates, homes)
    intercept = model._fit_poisson(data.context, data.actual.T.ravel(), np.tile(weights, 2), logs)
    logs += intercept.linear(data.context)
    dispersion, rho = model._fit_score_shape(
        logs, rates[data.leagues[: len(rows)]], data.actual, weights
    )
    off = model.fit(data, CUT, PARAMS)
    for fitted in (
        off,
        model.fit(data, CUT, PARAMS, level_sd=0),
        *model.fit_pair(data, CUT, PARAMS, level_sd=0),
    ):
        assert not fitted.team_groups and not fitted.group_strengths
        for got, expected in zip(_strengths(fitted), original, strict=True):
            assert got.tobytes() == expected.tobytes()
        for i, fixture in enumerate(rows):
            h, a = fitted.team_index[fixture["home_id"]], fitted.team_index[fixture["away_id"]]
            j = data.leagues[i]
            # This fixture has no schedule or absence inputs.
            means = np.exp(
                [
                    rates[j] + attack[h] + defense[a] + homes[j] + intercept.coefficients[0],
                    rates[j] + attack[a] + defense[h] + intercept.coefficients[0],
                ]
            )
            expected = model.score_matrix(
                *means, league_mean=np.exp(rates[j]), dispersion=dispersion, rho=rho
            )
            assert fitted.predict_score_matrix(fixture).tobytes() == expected.tobytes()


def test_two_tiers_retain_the_leaders_relative_strength():
    rows = _two_tiers()
    points = dict.fromkeys(range(12, 24), 0)
    for r in rows:
        if r["league"] == "英冠":
            h, a = r["home_goals"], r["away_goals"]
            points[r["home_id"]] += 3 * (h > a) + (h == a)
            points[r["away_id"]] += 3 * (a > h) + (h == a)
    assert max(points, key=points.get) == 12
    off = model.fit(rows, CUT, PARAMS)
    on, pair = model.fit_pair(rows, CUT, PARAMS, level_sd=0.3)
    assert pair.group_strengths == on.group_strengths
    assert (
        list(on.team_groups.values()).count("英超")
        == list(on.team_groups.values()).count("英冠")
        == 12
    )
    a, d = on.group_strengths["英冠"]
    high_a, high_d = on.group_strengths["英超"]
    assert a - d < high_a - high_d
    strength = on.attack - on.defense
    i = on.team_index[12]
    assert strength[12:].mean() < strength[i] < off.attack[i] - off.defense[i]
    assert strength[i] > a - d


def test_vanishing_level_width():
    rows = _two_tiers()
    data = model.prepare(rows, CUT)
    off = model.fit(data, CUT, PARAMS)
    tiny = model.fit(data, CUT, PARAMS, level_sd=1e-5)
    for a, b in zip(_strengths(off), _strengths(tiny), strict=True):
        np.testing.assert_allclose(a, b, atol=1e-6, rtol=0)
    assert (
        max(np.abs(off.predict_score_matrix(r) - tiny.predict_score_matrix(r)).max() for r in rows)
        < 1e-6
    )


def test_groups_look_back_400_days_then_last_league_then_other_competitions():
    rows = []
    for team, games in {
        1: [("英超", 400), ("英冠", 3), ("英超", 30), ("英冠", 401), ("欧冠", 1)],
        2: [("英冠", 500), ("英冠", 600), ("英超", 450), ("欧冠", 10)],
        3: [("欧冠", 600), ("欧冠", 500), ("欧罗巴", 30)],
        4: [("英冠", 5), ("英超", 8)],
        5: [("欧冠", 1), ("欧罗巴", 7)],
    }.items():
        rows.extend(_game(name, team, 100 + team, age) for name, age in games)
    groups = model._level_groups(model.prepare(rows[::-1], CUT))
    assert [groups[i] for i in range(1, 6)] == ["英超", "英超", "欧冠", "英冠", "欧冠"]


def test_unseen_team_uses_group_only_if_present_and_keeps_unknown_flag():
    rows = _two_tiers() + [_game("欧冠", 1, 12, 3)]
    for width in (0, 0.3):
        fitted = model.fit(rows, CUT, PARAMS, level_sd=width)
        for name in ("英冠", "欧冠", "无记录的杯赛"):
            expected = fitted.group_strengths["英冠"] if name == "英冠" and width else (0, 0)
            surrogate = replace(
                fitted,
                team_index={**fitted.team_index, 99: len(fitted.attack)},
                attack=np.append(fitted.attack, expected[0]),
                defense=np.append(fitted.defense, expected[1]),
            )
            for h, a in [(99, 1), (1, 99), (99, 100)]:
                game = dict(league=name, home_id=h, away_id=a)
                assert fitted.predict(game) == surrogate.predict(game)
        assert 99 not in fitted.team_index and 100 not in fitted.team_index


def test_mutating_results_unavailable_at_cutoff_cannot_change_levels():
    rows = _two_tiers()
    later = [_game("德甲", 1, 50, -1), dict(_game("英冠", 51, 1, 1), available_utc=CUT)]
    a = model.fit(rows + later, CUT, PARAMS, level_sd=0.3)
    b = model.fit(
        rows + [dict(r, home_goals=9, league="英超", home_id=20) for r in later],
        CUT,
        PARAMS,
        level_sd=0.3,
    )
    assert a.team_groups == b.team_groups and 50 not in a.team_index and 51 not in a.team_index
    assert a.group_strengths == b.group_strengths
    assert a.predict(rows[2]) == b.predict(rows[2])
    for x, y in zip(_strengths(a), _strengths(b), strict=True):
        assert x.tobytes() == y.tobytes()


def test_choice_only_uses_fixed_candidates_and_strict_tie_tolerance():
    assert trial.WIDTHS == (0, 0.15, 0.3, 0.5, 0.9)
    assert trial._choose([1.00049, 1, 2, 3, 4]) == 0
    assert trial._choose([2, 0.0005, 0.00049, 0, 1]) == 0.3
    assert trial._choose([2, 1, 0.5, 0.01, 0]) == 0.9
    with pytest.raises(ValueError):
        trial._choose([0.2, 0.1, np.nan, 0, 1])


@pytest.mark.parametrize("width,limit", [(0, 500), (0.3, 3000)])
def test_iteration_cap_and_failed_optimization(monkeypatch, width, limit):
    from types import SimpleNamespace

    def fail(*args, **kwargs):
        assert kwargs["options"]["maxiter"] == limit
        return SimpleNamespace(nit=limit, success=False, message="iteration limit")

    monkeypatch.setattr(model, "minimize", fail)
    steps = []
    with pytest.raises(ValueError, match="球队攻防拟合失败"):
        model.fit(_two_tiers(), CUT, PARAMS, level_sd=width, on_strength_iterations=steps.append)
    assert steps == [limit]
