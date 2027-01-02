"""One week of the exam is fitted many times over. What the arms share is computed once."""

from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest

from test_injuries_storage import injury_database as injury_database
from test_t212_cache_order import FIRST, _folds, _worker
from test_t212_cache_order import archive as archive
from test_t263_transfers import write_transfers
from zucai.predict.goal_pricing import history, t164_context, t164_replay
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.learned_competitions import extra_competitions
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues, _Edition
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t157_model import _STANDINGS
from zucai.predict.goal_pricing.t164_model import CandidateFold, Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
from zucai.predict.goal_pricing.t182_selection_audit import Arm, comparison_plan
from zucai.predict.goal_pricing.version_parameters import EXTRAS

TRIAL = Trial(
    "t164-b", 10, False, 3, "earned", "expected", 10, use_absence_counts=False, extras=EXTRAS
)
OTHER = replace(BASELINE, half_life_days=365)
INPUTS = ("next_match", "standings", "cup_status")


@pytest.fixture
def library(archive):
    write_transfers(archive.parent)
    return archive


@pytest.fixture
def computed(monkeypatch):
    """Count the training rows whose form or motivation is really computed."""
    seen = Counter()
    for name in ("_form_for", "_motivation"):
        original = getattr(CandidateFold, name)

        def counted(self, *args, _name=name, _original=original, **kwargs):
            seen[_name] += 1
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(CandidateFold, name, counted)
    return seen


def _fit(replay, parameters=BASELINE, cutoff=FIRST, **options):
    context = replay._new_fold(cutoff, parameters, **options)
    return len(context.history), _json(context.coefficients(TRIAL))


def test_the_next_arm_computes_no_training_row_again(library, computed, monkeypatch, caplog):
    replay = _worker(library)
    rows, first = _fit(replay)
    assert computed == dict(_form_for=rows, _motivation=rows)
    computed.clear()
    _, other = _fit(replay, OTHER)
    assert not computed and other != first
    assert other == _fit(_worker(library), OTHER)[1]
    assert "到了上限" not in caplog.text
    # Six rows for each match of the library with the domestic leagues.
    assert t164_replay.MAX_FEATURE_CACHE_ENTRIES > 6 * 240_000
    # A store too small for one fold is emptied before each, and saves nothing.
    stored = sum(map(len, replay.feature_cache.values()))
    monkeypatch.setattr(t164_replay, "MAX_FEATURE_CACHE_ENTRIES", stored)
    computed.clear()
    assert _fit(replay, OTHER)[1] == other
    assert computed == dict(_form_for=rows, _motivation=rows)
    assert caplog.text.count("到了上限") == 1
    assert f"{stored} 条" in caplog.text


def test_history_caches_fit_a_pass_with_the_domestic_leagues(library):
    # Distinct keys in the training pass through 2025-09-28, plus the domestic games.
    revisions = _worker(library).corpus._cached_technical_revisions
    assert history._season_start.cache_info().maxsize >= 32_462 + 90_000
    assert revisions.cache_info().maxsize >= 46_935 + 90_000


def test_a_later_week_computes_only_what_changed(library, computed):
    """The oldest match turns out to have been known late, so all rows after it are renewed."""
    replay = _worker(library)
    _fit(replay)
    for (cutoff, _), changed in zip(_folds(replay)[1:], (14, 3), strict=True):
        computed.clear()
        rows, found = _fit(replay, cutoff=cutoff)
        assert computed == dict(_form_for=changed, _motivation=changed) and changed < rows
        assert found == _fit(_worker(library), cutoff=cutoff)[1]


@pytest.fixture
def asked(monkeypatch):
    """One side with every input known and one with none, and the rows they are asked for."""
    known = dict(
        next_match=dict(days=3, kind="uefa"),
        standings=dict.fromkeys(_STANDINGS, 0.5),
        cup_status=dict(europe=0.5, domestic_cup=0.5),
    )
    unknown = dict(next_match=None, standings=None, cup_status=dict(europe=None, domestic_cup=None))
    seen = []

    def motivation(self, row, at, stage):
        seen.append(row["match_id"])
        return dict(home=known, away=unknown)

    monkeypatch.setattr(CandidateFold, "_motivation", motivation)
    return seen


def _motivation_rows(replay, stage, *disabled, stored=True):
    fold = replay._new_fold(FIRST, BASELINE, disabled_features=disabled).fold
    if not stored:
        fold.feature_cache = None
    fold.prepare_motivation(stage)
    found = fold._context_arrays
    # Training rows look like the targets, which are asked for without that input.
    assert found.tolist() == [
        side
        for row in fold.rows
        for side in fold._context_features(row, fold._motivation(row, FIRST, stage), stage)
    ]
    return found.tobytes()


@pytest.mark.parametrize("stage", [1, 2, 3])
@pytest.mark.parametrize("name", INPUTS)
def test_arms_without_one_input_share_the_stored_rows(library, asked, name, stage):
    replay = _worker(library)
    without = _motivation_rows(replay, stage, name)
    once = len(asked) // 2
    asked.clear()
    whole = _motivation_rows(replay, stage)
    assert _motivation_rows(replay, stage, name) == without
    assert len(asked) == 2 * once, "Only the comparison above asked"
    assert _motivation_rows(replay, stage, name, stored=False) == without
    assert (without != whole) == (stage > INPUTS.index(name))


def test_the_widest_stored_row_serves_every_stage(library, asked):
    replay = _worker(library)
    _motivation_rows(replay, 1)
    once = len(asked) // 2
    for stage, computed in ((3, once), (1, 0), (2, 0), (3, 0)):
        asked.clear()
        _motivation_rows(replay, stage)
        assert len(asked) == once + computed
        kept = [key for part in replay.feature_cache.values() for key in part]
        assert sum(key[0] == "motivation" for key in kept) == once


def test_arms_of_a_week_learn_from_one_set_of_rows(library, monkeypatch):
    parameters, base_trials = select_parameters(
        lambda candidates: [item.half_life_days for item in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    plan = comparison_plan(parameters, TRIAL, base_trials, neutral_empty=False)
    arms = {arm.fit_key() for pair in plan.values() for arm in (pair.use, pair.without)}
    away_from_home = _Edition("2024", date(2024, 1, 1), date(2024, 12, 31), frozenset())
    built, original = [], t164_context.full_history

    def counted(*args, **kwargs):
        rows = original(*args, **kwargs)
        choices = (kwargs["captured_training_only"], kwargs["left_out"])
        built.append((choices, rows, repr(rows)))
        return rows

    def measure():
        replay = _worker(library)
        replay.neutral_venues = NeutralVenues({"英超": (away_from_home,)})
        chosen = Arm(parameters, TRIAL)
        weeks = _folds(replay)[:2]
        return [_json(replay._selection_data_week(week, plan, chosen)) for week in weeks]

    monkeypatch.setattr(t164_context, "full_history", counted)
    shared = measure()
    extra = extra_competitions()
    chosen = (False, frozenset())
    assert [choices for choices, _, _ in built] == [
        chosen,
        chosen,  # Different neutral venues.
        (True, frozenset()),  # Pregame rosters only.
        chosen,
        (False, extra["extra_nations"]),
        (False, extra["extra_clubs"]),
        chosen,
    ] * 2
    assert all(repr(rows) == before for _, rows, before in built), "A fold only reads them"

    new_fold = Replay._new_fold
    monkeypatch.setattr(
        Replay,
        "_new_fold",
        lambda self, *args, last_history, **options: new_fold(self, *args, **options),
    )
    built.clear()
    assert measure() == shared
    assert len(arms) >= 20  # All fit groups, plus the alternate neutral list.
    assert len(built) == 2 * len(arms)


@pytest.mark.parametrize(
    "change", ["home_goals", "available_utc", "kickoff_utc", "round_name", "member_ids"]
)
def test_revision_recomputes_exactly_the_affected_rows(library, monkeypatch, change):
    replay = _worker(library)

    def matrices(fold):
        fold.prepare_motivation(3)
        return [a.tobytes() for a in (*fold._training_form(TRIAL), fold._context_arrays)]

    original = replay._new_fold(FIRST, BASELINE).fold
    matrices(original)
    stored = original.feature_cache.copy()
    match = "jc:2000"
    read = t164_context.full_history

    def revised(*args, **kwargs):
        rows = read(*args, **kwargs)
        row = next(r for r in rows if r["match_id"] == match)
        if change == "round_name":
            row[change] = "Round 2"  # Only in the official standings history.
        elif change == "member_ids":
            row[change] = (*row[change], "fd:extra")  # Only in the form history.
        elif change == "home_goals":
            row[change] += 1
        else:
            row[change] += timedelta(minutes=1)
        return rows

    monkeypatch.setattr(t164_context, "full_history", revised)
    updated = replay._new_fold(FIRST, BASELINE).fold
    found = matrices(updated)
    changed = {key for key, value in stored.items() if updated.feature_cache[key] is not value}
    game = next(r for r in original.rows if r["match_id"] == match)
    expected = {r["match_id"] for r in original.rows if r["kickoff_utc"] > game["available_utc"]}
    if change == "kickoff_utc":
        expected.add(match)
    assert {k[-1] for k in changed if k[0] == "motivation"} == expected
    assert {k[-1] for k in changed if k[0] == "full_form"} == (
        set() if change == "round_name" else expected
    )
    fresh = replay._new_fold(FIRST, BASELINE).fold
    fresh.feature_cache = None
    assert matrices(fresh) == found
