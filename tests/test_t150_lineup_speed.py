"""Exact comparisons with #467 on synthetic player records and database fixtures."""

from collections import Counter, defaultdict
from datetime import timedelta

import numpy as np

from test_injuries_storage import injury_database as injury_database
from test_t150_expected import _history
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_expected_lineup as el
from zucai.predict.goal_pricing.same_level_form import competition_kind

WEIGHTS = tuple(0.7**k for k in range(10))


def _old_candidates(games, kickoff, league, missing, positions):
    """Newest first. A skip in either denominator does not renumber older games."""
    kind = competition_kind(league)
    starts = defaultdict(list)
    lines = defaultdict(list)
    appeared = set()
    same = set()
    unavailable = defaultdict(list)
    age = []
    for k, g in enumerate(games):
        age.append((kickoff - g.kickoff).total_seconds() / 86400)
        same_kind = g.league == league if kind == "league" else competition_kind(g.league) == kind
        if same_kind:
            same.add(k)
        for p in g.starters:
            starts[p].append(k)
            if line := g.lines.get(p):
                lines[p].append(line)
        appeared.update(p for p, n in g.minutes.items() if n > 0)
        for p in g.missing:
            unavailable[p].append(k)
    anchor = min(same) if same and kind == "league" else 0
    total = sum(WEIGHTS[: len(games)])
    same_total = sum(WEIGHTS[k] for k in sorted(same))
    short, medium = age[0] < 4, 4 <= age[0] < 7
    pool = {}
    for p in sorted((appeared | starts.keys()).difference(missing or ())):
        # Counter preserves first occurrence in ties, hence the most recent line.
        if p in starts:
            if not lines[p]:
                continue
            votes = Counter(lines[p])
            line = max(votes, key=votes.get)
        else:
            line = positions.get(p)
        if line in ("G", "D", "M", "F"):
            pool[p] = line
    counts = Counter(pool.values())
    result = {}
    for p, line in pool.items():
        indices = starts.get(p, ())
        last = 0 in indices
        absent = unavailable.get(p, ())
        weight = sum(WEIGHTS[k] for k in indices)
        avail = sum(WEIGHTS[k] for k in range(len(games)) if k not in absent) if absent else total
        available_weight = sum(WEIGHTS[k] for k in indices if k not in absent)
        result[p] = (
            line,
            [
                anchor in indices,
                last,
                weight / total,
                sum(WEIGHTS[k] for k in indices if k in same) / same_total if same else 0,
                bool(same),
                available_weight / avail if avail else 0,
                0 in absent,
                sum(g.minutes.get(p, 0) for g in games[:3]) / 270,
                short and games[0].minutes.get(p, 0) >= 60,
                short,
                medium,
                last and short,
                last and medium,
                last and age[0] >= 7,
                min(1.0, age[indices[0]] / 120) if indices else 1.0,
                line == "D",
                line == "M",
                line == "F",
                counts[line] / 10,
            ],
        )
    return result


class _Original(el.ExpectedLineups):
    """Original full index and sorted monthly fit, with no cross-fold reuse."""

    def __init__(
        self, players, rows, cutoff, positions, cache, position_cache, *, captured_only=False
    ):
        self.cutoff, self.players, self.positions = cutoff, players, positions
        self.position_cache = position_cache
        self.captured_only = captured_only
        self.teams = defaultdict(list)
        self.events, self.games, self.models, self.used = [], {}, {}, set()
        for row in players.snapshot_rows(rows, cutoff):
            stamps = self._clocks(row)
            ref = row["kickoff_utc"], row, stamps
            for side in el.SIDES:
                self.teams[row[side + "_id"]].append((ref, side))
            if ref[0] >= el.START:
                self.events.extend((stamp, ref) for stamp in stamps)
        for team in self.teams.values():
            team.sort(key=lambda item: (item[0][0], item[0][1]["match_id"]))

    def models_at(self, month):
        until = min(month, self.cutoff)
        if until not in self.models:
            self.samples = {g: {} for g in el.GROUPS}
            for ref in {
                ref[1]["match_id"]: ref for time, ref in self.events if time < until
            }.values():
                self._update(ref, until)
            self.models[until] = {
                g: el.fit_group([data[k] for k in sorted(data)]) for g, data in self.samples.items()
            }
        return self.models[until]

    def _predict(self, target, team, at, games, missing, positions, details):
        kickoff = target["kickoff_utc"]
        month = el.month_of(kickoff)
        if details:
            self.used.add(month)
        group = el.model_group(target["league"])
        beta = self.models_at(month)[group]["coefficients"]
        result = el.predict_lineup(
            games, kickoff, target["league"], missing, positions, beta, details=details
        )
        result.update(month=month.isoformat(), group=group)
        return result

    def _label_design(self, row, side, missing):
        kickoff = row["kickoff_utc"]
        games = self.recent(row[f"{side}_id"], kickoff)
        if not el.clear(games):
            return None
        pool = _old_candidates(
            games, kickoff, row["league"], missing, self.positions(el.month_of(kickoff))
        )
        if not pool:
            return None
        return tuple(pool), np.asarray([values for _, values in pool.values()], dtype=float)


def _engine(archive, cutoff, cache, cls=el.ExpectedLineups):
    reader, target, positions = archive
    players = reader.players
    return cls(players, list(players._fixtures.values()), cutoff, lambda _: positions, cache, {})


def _run(archive, cutoff, cache, cls=el.ExpectedLineups):
    engine = _engine(archive, cutoff, cache, cls)
    _, target, positions = archive
    at = target["kickoff_utc"]
    predicted = engine.predict(target, 1, at, [2], positions)
    assert predicted["would_start"] == [2]
    return (
        [engine.models_at(utc(f"2024-{month:02d}-01T00:00:00Z")) for month in range(1, 13)],
        predicted,
        engine.receipts(),
    )


def test_changed_archive_never_reuses_labels_or_the_target():
    archive = _history()
    edited = _history(change=True)
    cutoff = utc("2024-12-01T00:00:00Z")
    cache = {}
    original, before, _ = _run(archive, cutoff, cache)
    changes, after, receipt = _run(edited, cutoff, cache)
    assert before == after
    assert original[:10] == changes[:10]
    for old, new in zip(original[10:], changes[10:], strict=True):
        assert old["league"]["coefficients"] != new["league"]["coefficients"]
    assert (changes, after, receipt) == _run(edited, cutoff, {})


def test_cold_warm_order_and_earlier_cutoff_are_identical(monkeypatch):
    archive = _history(late=True)
    a, b = utc("2024-10-25T00:00:00Z"), utc("2024-12-01T00:00:00Z")
    with monkeypatch.context() as patch:
        patch.setattr(el, "candidates", _old_candidates)
        reference = {t: _run(archive, t, {}, _Original) for t in (a, b)}
    assert reference[a][0][-1] != reference[b][0][-1]
    for order in ((a, b, a), (b, a, b)):
        cache = {}
        for t in order:
            assert _run(archive, t, cache) == reference[t]
            assert _run(archive, t, {}) == reference[t]


def test_hot_month_needs_no_global_event_scan():
    archive = _history()
    cache = {}
    month = utc("2024-10-01T00:00:00Z")
    engine = _engine(archive, month, cache)
    expected = engine.models_at(month)
    warmed = _engine(archive, month + timedelta(days=7), cache)
    assert warmed.models_at(month) is expected
    assert warmed.events is None
    rollback = _engine(archive, month, cache)
    assert not rollback.models
    assert rollback.models_at(month) == expected


def test_pre_kickoff_design_join_requires_same_exclusions_and_position_snapshot():
    archive = _history()
    _, target, positions = archive
    cutoff = utc("2024-12-01T00:00:00Z")
    kickoff = target["kickoff_utc"]
    following = utc("2024-11-01T00:00:00Z")
    reference = _engine(archive, cutoff, {}, _Original)
    expected = reference.models_at(following)
    for missing, lines, reuse in (
        ([], positions, True),
        ([2], positions, False),
        ([], dict(positions), False),
    ):
        engine = _engine(archive, cutoff, {})
        engine.predict(target, 1, kickoff, missing, lines, details=False)
        saved = engine._pending[target["match_id"], 1][-1]
        assert engine.models_at(following) == expected
        _, x, y = engine.samples["league"][kickoff, target["match_id"], "home"]
        assert (x is saved) is reuse
        _, old_x, old_y = reference.samples["league"][kickoff, target["match_id"], "home"]
        assert x.tobytes() == old_x.tobytes()
        assert y.tobytes() == old_y.tobytes()


def test_candidate_input_order_and_values_are_exact():
    # Include ties, position changes, zero denominators and nonconsecutive masks.
    rng = np.random.default_rng(1505)
    now = utc("2024-12-01T00:00:00Z")
    games = []
    for i in range(10):
        players = rng.permutation(17).tolist()
        starters = tuple(players[:11])
        lines = dict(zip(starters, "GDDDDMMMFFF", strict=True))
        games.append(
            el.Game(
                now - timedelta(days=4 + 3 * i),
                ("德甲", "欧冠", "德国杯")[i % 3],
                starters,
                lines,
                dict(zip(players, rng.integers(0, 91, 17).tolist(), strict=True)),
                {1, *players[3:6]},
            )
        )
    for length in range(3, 11):
        for league in ("德甲", "英超", "欧冠", "德国杯"):
            for absent in ((), (2, 4, 6)):
                args = (games[:length], now, league, absent, {12: "D", 14: "F"})
                assert list(el.candidates(*args).items()) == list(_old_candidates(*args).items())


def test_database_replay_respects_backfill_boundary_in_both_orders(injury_database, monkeypatch):
    from test_t164_players import (
        _AT,
        _BACKFILL_AVAILABLE,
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
    trial = Trial("t164-b", 10, False, 0, "goals", "expected", 10, use_absence_counts=False)
    a, b = _BACKFILL_AVAILABLE, _BACKFILL_AVAILABLE + timedelta(seconds=1)

    def run(at, shared, *, captured=False):
        context = prepare_fold(
            corpus,
            at,
            parameters=BASELINE,
            schedule=MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True),
            zones={},
            players=archive,
            metric_profile=FULL_METRIC_PROFILE,
            feature_cache=shared.setdefault("features", {}),
            component_cache=shared.setdefault("components", {}),
            captured_training_only=captured,
        )
        fold = context.fold
        values = fold._training_personnel(trial)
        inputs = fold._personnel(corpus.fixture(_TARGET), utc(_AT), trial)
        return values.tobytes(), fold.training_player_absence_counts(trial), inputs

    with monkeypatch.context() as patch:
        patch.setattr(el, "ExpectedLineups", _Original)
        patch.setattr(el, "candidates", _old_candidates)
        reference = {t: run(t, {}) for t in (a, b)}
    assert reference[a][0] != reference[b][0]
    assert reference[a][1]["backfilled"] == 0 < reference[b][1]["backfilled"]
    for order in ((a, b), (b, a)):
        shared = {}
        for at in order:
            assert run(at, shared) == reference[at] == run(at, {})
        assert run(b, shared, captured=True) == reference[a]


def test_all_monthly_groups_and_both_prediction_variants_match_original(monkeypatch):
    import json

    from test_t157_model import _row
    from zucai.predict.goal_pricing.absence_replay import BASELINE
    from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
    from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, fit
    from zucai.predict.goal_pricing.t164_model import CandidateFold, Trial
    from zucai.predict.goal_pricing.t164_players import _Squads
    from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

    archive = _history(leagues=("德甲", "欧冠", "德国杯", "世界杯"))
    kickoff = utc("2024-10-16T12:00:00Z")
    cutoff = kickoff - timedelta(hours=1)

    def match(i):
        row = _row(i, start=kickoff - timedelta(days=72))
        missing = (2,) if i % 8 == 0 else ()
        at = row["kickoff_utc"] - timedelta(days=2)
        row.update(
            league="德甲",
            home_goals=4 if missing else 1 + i % 2,
            home_absence=dict(
                listed=True,
                missing_n=len(missing),
                available_utc=at,
                captured_utc=at,
                source="captured",
            ),
            absence_roster=dict(home=missing),
        )
        return row

    rows = [match(i) for i in range(24)]
    targets = [match(i) for i in (24, 28)]
    baseline = fit(rows, cutoff, BASELINE)
    trial = Trial("t164-b", 10, False, 0, "earned", "expected", 10, use_absence_counts=False)

    class History:
        def view(self, *args, **kwargs):
            return []

        def technical_revisions(self, *args, **kwargs):
            return []

    def run(cls):
        reader = _engine(archive, cutoff, {}, cls)
        positions = archive[-1]
        scores = {p: (p / 10, p / 12) for p in positions}

        class Personnel:
            def features(self, row, at, history, **kwargs):
                squads = _Squads(
                    scores, {}, el.month_of(at), 180, 10, rosters={}, player_positions=positions
                )
                return {
                    side: reader.evidence(
                        row,
                        10000 + index,
                        at,
                        row["absence_roster"].get(side),
                        None,
                        squads,
                        row.get(side + "_absence"),
                        details="training_cutoff" not in kwargs,
                    )
                    for index, side in enumerate(el.SIDES)
                }

        fold = CandidateFold(
            rows,
            baseline,
            cutoff,
            MotivationSchedule([], {}, full_profile=True),
            {},
            technical=TechnicalFormHistory(rows, History(), metric_profile=FULL_METRIC_PROFILE),
            personnel=Personnel(),
            full_profile=True,
        )
        predictions = [
            fold.predict(trial, targets, use_absences=enabled) for enabled in (True, False)
        ]
        assert all(
            row["t164_inputs"]["personnel"]["home"]["expected_lineup"]["starters"]
            for row in predictions[0]
        )
        assert all(item["coefficients"] for item in reader.models_at(el.month_of(cutoff)).values())
        assert fold.training_player_absence_counts(trial)["captured"] > 0
        assert predictions[0][0]["probabilities"] != predictions[1][0]["probabilities"]
        return json.dumps(
            [predictions, reader.receipts(), fold.training_player_absence_counts(trial)],
            sort_keys=True,
            allow_nan=False,
            default=str,
        )

    with monkeypatch.context() as patch:
        patch.setattr(el, "candidates", _old_candidates)
        reference = run(_Original)
    assert run(el.ExpectedLineups) == reference


def test_monthly_accumulation_keeps_the_order_of_every_float_and_tie():
    from functools import partial

    from zucai.predict.goal_pricing.t164_players import (
        FULL_PLAYER_FEATURES,
        _add_batch,
        _add_lineup_totals,
        _PlayerMatch,
        _scores,
        _totals,
    )

    rng = np.random.default_rng(467)
    dimensions = len(FULL_PLAYER_FEATURES)
    games = []
    for n in range(1047):
        # Several batches, indicators, missing metrics, position ties and
        # additions where a different grouping changes the last bit.
        values = rng.standard_normal((7, dimensions))
        values[rng.random(values.shape) < 0.2] = np.nan
        game = _PlayerMatch(
            None,
            [],
            [],
            (
                (0, "F" if n % 2 else "M"),
                (1, None),
                (2, "D"),
                (3, "G"),
                (4, "D"),
                (5, "F"),
                (6 + n % 16, "F"),
            ),
            np.array([90, 1, 33, 90, 0, 51, 90]),
            values,
        )
        games.append((game, 0.7 ** (n // 2 % 10)))
    make = partial(_totals, FULL_PLAYER_FEATURES)
    players, positions = defaultdict(make), defaultdict(make)
    for i in range(0, len(games), 256):
        _add_batch(games[i : i + 256], players, positions)
    observed, groups = defaultdict(make), defaultdict(make)
    _add_lineup_totals(games, observed, groups)
    for new, old in ((observed, players), (groups, positions)):
        assert list(new) == list(old)
        for key in old:
            assert new[key].minutes.tobytes() == old[key].minutes.tobytes()
            assert new[key].weighted.tobytes() == old[key].weighted.tobytes()
            assert list(new[key].positions.items()) == list(old[key].positions.items())
    weights = rng.standard_normal((dimensions, 2))
    assert _scores(observed, groups, weights, 450) == _scores(players, positions, weights, 450)


def test_squads_cache_is_bounded_and_never_aliases_another_fit(injury_database):
    from collections import OrderedDict

    from test_t164_players import _MONTH, _load, _past_players

    _past_players(injury_database)
    fitted, _, rows = _load(injury_database, full_metrics=True)
    other, _, _ = _load(injury_database, full_metrics=True)
    cache = OrderedDict()
    args = rows, utc(_MONTH), 180, 450, 10
    original = fitted._squads(*args)
    current = fitted._squads(*args, lineup_cache=cache)
    assert current is not original
    assert current.scores == original.scores and current.scores
    assert current.player_positions == original.player_positions
    assert current.rosters == original.rosters
    fitted.clear_squads()
    assert fitted._squads(*args, lineup_cache=cache) is current
    assert other._squads(*args, lineup_cache=cache) is not current
    for days in (90, 365):
        for minutes in (270, 900):
            assert (
                fitted._squads(rows, utc(_MONTH), days, minutes, 10, lineup_cache=cache)
                is not current
            )
    assert len(cache) == 4
    assert fitted._squads(*args, lineup_cache=cache) is not current
