"""T164 player contribution checks against frozen rows and actual capture receipts."""

import hashlib
import json
import math

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import update

from test_injuries_storage import CAPTURE, KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from test_t148_absence_history import _finish
from zucai.db import get_engine, session_scope
from zucai.models import MatchLineup, Result
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_context import prepare_fold
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_players import (
    PLAYER_FEATURES,
    PlayerHistory,
    _add,
    _add_batch,
    _Appearance,
    _per90,
    _scores,
    _totals,
)
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_audit import audit_files
from zucai.stats_storage import ingest_apif

_AT = "2024-09-10T11:00:00Z"
_MONTH = "2024-09-01T00:00:00Z"
_PAST = "2024-08-20T15:00:00Z"
_TARGET = "fd:target"
_HOME, _AWAY = range(10, 21), range(20, 31)
_BACKFILL_AVAILABLE = pd.Timestamp("2024-09-16T12:00:00Z")
_BACKFILL_CAPTURE = "2026-12-04T08:00:00Z"


def _store(database, endpoint, fixture, response, captured, *, daily=True):
    path = f"fixtures/{endpoint}"
    data = dict(
        get=path,
        parameters={"fixture": fixture},
        results=len(response),
        response=response,
        errors=[],
        paging={"current": 1, "total": 1},
    )
    content = json.dumps(data).encode()
    raw = RawStore(database.parent / "raw").save(
        "api-football",
        endpoint,
        content,
        "json",
        captured_at=instant(captured),
        status_code=200,
        url=f"https://v3.football.api-sports.io/{path}?fixture={fixture}",
    )
    result = ingest_apif(database, raw, endpoint=endpoint, daily=daily)
    assert result["inserted"] > 0 and result["rejected"] == 0
    return hashlib.sha256(content).hexdigest()


def _lineup(database, captured, *, home=_HOME, away=_AWAY, fixture="100", away_team=2, daily=True):
    def side(team, starters):
        return dict(
            team=dict(id=team),
            formation="4-3-3",
            startXI=[dict(player=dict(id=pid, pos="F")) for pid in starters],
            substitutes=[],
        )

    return _store(
        database, "lineups", fixture, [side(1, home), side(away_team, away)], captured, daily=daily
    )


def _player(pid, shots, *, minutes=90, bench=False):
    return dict(
        player=dict(id=pid),
        statistics=[
            dict(
                games=dict(minutes=minutes, position="F", substitute=bench),
                shots=dict(total=shots),
            )
        ],
    )


def _team(team, ids, shots):
    return dict(team=dict(id=team), players=[_player(pid, shots) for pid in ids])


def _write_labels(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            for fixture, time in (("fd:older", _PAST), ("fd:homeprev", "2024-09-01T15:00:00Z")):
                session.add(
                    Result(
                        match_id=fixture,
                        home_goals=1,
                        away_goals=0,
                        ht_home_goals=0,
                        ht_away_goals=0,
                        available_utc=time,
                        available_source="captured",
                    )
                )
    finally:
        engine.dispose()


def _past_players(database):
    _write_labels(database)
    _store(database, "players", "103", [_team(1, _HOME, 1), _team(3, range(31, 42), 0)], _PAST)


def _load(database, *, at=_AT, full_metrics=False):
    corpus = load_corpus(database)
    known = corpus.view(_MONTH, with_schedule=False)
    forecasts = np.array([[3, 2] for _ in known]).reshape(-1, 2)
    (target,) = corpus.targets(at, [corpus.fixture(_TARGET)])
    history = corpus.view(at, with_schedule=False)
    player = PlayerHistory.read(database, full_metrics=full_metrics)
    return player.fit(at, known, forecasts), target, history


def _flag_team(team, ids, *, substitutes=(), captain=None):
    squad = _team(team, ids, 1)
    for player in squad["players"]:
        pid = player["player"]["id"]
        games = player["statistics"][0]["games"]
        games.update(substitute=pid in substitutes, captain=pid == captain)
    return squad


@pytest.mark.parametrize("marked", [(), (13, 14)])
def test_invalid_player_flags_use_only_the_visible_xi_per_side(injury_database, marked):
    database = injury_database
    home = _flag_team(1, range(10, 24), substitutes=marked)
    away = _flag_team(3, range(31, 45), substitutes=(31, 32, 33), captain=34)
    _store(database, "players", "103", [home, away], _PAST)
    capture = "2024-08-21T12:00:00Z"
    # Both XIs disagree with the flags. Only the broken side should change.
    xi = range(13, 24)
    _lineup(database, capture, home=xi, away=range(31, 42), fixture="103", away_team=3)
    before = database.read_bytes()
    history = PlayerHistory.read(database, full_metrics=True)
    members = ("fd:older",)
    kickoff = history._fixtures["fd:older"]["kickoff_utc"]
    at = pd.Timestamp(capture)
    later = at + pd.Timedelta(seconds=1)
    sub = history.feature_names.index("substitute")
    cap = history.feature_names.index("captain")

    # Read the later view first to catch mutations of the shared player records.
    fixed, valid = history._match_appearances(members, kickoff, later)
    assert [p.player for p in fixed if p.starter] == list(xi)
    assert [p.per90[sub] for p in fixed] == [1] * 3 + [0] * 11
    assert all(math.isnan(p.per90[cap]) for p in fixed)
    assert valid == history._appearances(members, "away", kickoff, later)
    assert [p.per90[sub] for p in valid] == [1] * 3 + [0] * 11
    assert [p.player for p in valid if p.per90[cap] == 1] == [34]
    game = history._match_data(members, kickoff, later)
    np.testing.assert_array_equal(game.vectors[0][[sub, cap]], [3, np.nan])
    np.testing.assert_array_equal(game.vectors[1][[sub, cap]], [3, 1])

    unknown, other = history._match_appearances(members, kickoff, at)
    assert len(unknown) == 14 and other == valid
    assert all(not p.starter and math.isnan(p.per90[sub]) for p in unknown)
    assert all(math.isnan(p.per90[cap]) for p in unknown)
    early = history._match_data(members, kickoff, at)
    assert np.isnan(early.vectors[0][[sub, cap]]).all()
    raw = history._appearances(members, "home", kickoff, at)
    assert [p.player for p in raw if p.per90[sub] == 1] == list(marked)
    assert all(p.per90[cap] == 0 for p in raw)
    players = {pid: _totals(history.feature_names) for pid, _ in early.identities}
    _add_batch([(early, 1)], players, {"F": _totals(history.feature_names)})
    assert players[10].minutes[sub] == players[10].minutes[cap] == 0
    assert players[10].minutes[history.feature_names.index("shots")] == 90

    legacy = PlayerHistory.read(database)
    for cutoff in (at, later):
        original = tuple(
            legacy._appearances(members, side, kickoff, cutoff) for side in ("home", "away")
        )
        assert legacy._match_appearances(members, kickoff, cutoff) == original
        assert [p.player for p in original[0] if not p.starter] == list(marked)
    assert database.read_bytes() == before


@pytest.mark.parametrize("starters", [10, 11])
def test_valid_starter_count_ignores_nonplaying_rows(injury_database, starters):
    home = _flag_team(1, range(10, 10 + starters), captain=10)
    home["players"].extend([_player(21, 0, minutes=0), _player(22, 0, minutes=121)])
    _store(injury_database, "players", "103", [home], _PAST)
    history = PlayerHistory.read(injury_database, full_metrics=True)
    kickoff = history._fixtures["fd:older"]["kickoff_utc"]
    at = pd.Timestamp(_MONTH)
    squad, _ = history._match_appearances(("fd:older",), kickoff, at)
    assert squad == history._appearances(("fd:older",), "home", kickoff, at)
    assert len(squad) == starters and all(p.starter for p in squad)


def test_convert_player_fields_per_90_without_zero_filling():
    inputs = dict(
        shots=dict(total=3, on=1),
        passes=dict(key=2),
        dribbles=dict(success=1),
        fouls=dict(drawn=None, committed=0),
        offsides=2,
        tackles=dict(total=3, interceptions=1, blocks=2),
        duels=dict(won=5),
        goals=dict(saves=2, prevented=-0.5),
    )
    values = dict(zip(PLAYER_FEATURES, _per90(inputs, 6, "G", 45), strict=True))
    assert list(values.values()) == pytest.approx(
        [12, 6, 2, 4, 2, math.nan, 4, 6, 2, 4, 10, 0, 4, -1], nan_ok=True
    )
    other = _per90(inputs, 6, "F", 45)
    assert all(math.isnan(v) for v in other[-2:])


def test_position_prior_and_time_minute_weighting_by_hand():
    players = {10: _totals(), 20: _totals()}
    positions = {"F": _totals()}
    for player, minutes, per90, weight in ((10, 90, 1, 0.5), (10, 45, 4, 1), (20, 90, 10, 1)):
        appearance = _Appearance(
            player, minutes, "F", (per90, *[np.nan] * (len(PLAYER_FEATURES) - 1)), True
        )
        _add(players[player], appearance, weight)
        _add(positions["F"], appearance, weight)
    weights = np.zeros((len(PLAYER_FEATURES), 2))
    weights[0] = [2, -1]
    # Position's mean is (45*1+45*4+90*10)/180 = 6.25; the player recorded 90 effective minutes.
    scores = _scores(players, positions, weights, 90)
    assert scores[10] == pytest.approx((8.75, -4.375))
    assert scores[20] == pytest.approx((16.25, -8.125))


def test_month_fit_is_reproducible_and_rejects_late_players(injury_database):
    database = injury_database
    _past_players(database)
    early_at = "2024-09-03T11:00:00Z"
    original, target, rows = _load(database, at=early_at)
    assert original.coefficients["n_sides"] == 2
    # Team shot totals 11 and 0, targets (2, -1) and (1, -2). On standardized totals
    # +/-1, alpha=1 divides each slope of 0.5 by two, then convert to raw units.
    assert original.coefficients["attack"]["shots"] == pytest.approx(1 / 22)
    assert original.coefficients["defense"]["shots"] == pytest.approx(1 / 22)
    _store(database, "players", "101", [_team(1, _HOME, 17)], "2024-09-05T09:00:00Z")
    revised, new_target, new_rows = _load(database, at=early_at)
    assert revised.coefficients == original.coefficients
    assert revised.features(new_target, early_at, new_rows) == original.features(
        target, early_at, rows
    )
    old_scores = original._squads(rows, pd.Timestamp(early_at), 180, 0, 10).scores
    new_scores = revised._squads(new_rows, pd.Timestamp(early_at), 180, 0, 10).scores
    assert new_scores == old_scores
    assert new_scores[10] == pytest.approx((1 / 22, 1 / 22))


@pytest.mark.parametrize(
    ("capture", "at", "n", "expected"),
    [
        ("2024-09-10T10:59:59Z", _AT, 11, True),
        (_AT, _AT, 11, False),
        ("2024-09-10T11:30:00Z", _AT, 11, False),
        ("2024-09-10T12:00:01Z", "2024-09-10T13:00:00Z", 11, False),
        ("2024-09-10T10:59:59Z", _AT, 10, False),
    ],
)
def test_only_complete_official_lineup_captured_before_both_clocks(
    injury_database, capture, at, n, expected
):
    database = injury_database
    _past_players(database)
    sha256 = _lineup(database, capture, home=tuple(_HOME)[:n], away=range(51, 62))
    model, target, rows = _load(database, at=at)
    home = model.features(target, at, rows)["home"]
    assert home["lineup_official"] is expected
    if expected:
        assert home["lineup_evidence"]["raw_sha256"] == sha256
        assert home["lineup_evidence"]["player_ids"] == list(_HOME)
        assert home["lineup_attack_delta"] == pytest.approx(0)
        assert home["lineup_defense_delta"] == pytest.approx(0)
    else:
        assert home["lineup_evidence"] is None
        assert home["lineup_attack_delta"] is None
        assert home["lineup_defense_delta"] is None


def test_official_xi_and_absence_use_transferable_scores_but_team_minutes(injury_database):
    database = injury_database
    _past_players(database)
    # 41 played for the former club in August; two rates for the same provider
    # player now join after the transfer. The club only credits his new match minutes.
    _store(
        database,
        "players",
        "101",
        [
            dict(
                team=dict(id=1),
                players=[
                    *[_player(pid, 1) for pid in _HOME],
                    _player(41, 4, minutes=45, bench=True),
                ],
            ),
        ],
        "2024-09-01T15:00:00Z",
    )
    # For the arithmetic, the historical 11 remained the same in both eligible
    # fixtures because 41 was a substitute for his new club in September.
    _lineup(database, "2024-09-10T10:00:00Z", home=(*list(_HOME)[1:], 41), away=range(51, 62))
    injury = dict(document()["response"][0])
    injury["player"] = dict(injury["player"], id=41, type="Missing Fixture", reason="Suspended")
    ingest(database, data=_page(injury), captured=CAPTURE)
    _seal(database)
    snapshot = database.read_bytes()
    model, target, rows = _load(database)
    home = model.features(target, _AT, rows, half_life_days=12, shrinkage_minutes=0)["home"]
    assert home["lineup_official"] and home["lineup_evidence"]["typical_matches"] == 2
    # Aug 20 vs Sep 1 are 12 days apart. August's 90 minutes are weighted as much
    # as September's 45. The transferred player's two shot rates are 0 and 8.
    assert home["lineup_attack_delta"] == pytest.approx((4 - 1) / 22)
    assert home["lineup_defense_delta"] == pytest.approx((4 - 1) / 22)
    (absent,) = home["absence_players"]
    assert absent["player_id"] == 41
    assert absent["minutes_share"] == pytest.approx(45 / (45 + 90))
    assert home["absence_attack"] == pytest.approx(4 / 22 / 3)
    assert home["absence_defense"] == pytest.approx(4 / 22 / 3)
    assert home["absence_evidence"]["captured_utc"] == "2024-09-09T10:00:00+00:00"
    assert database.read_bytes() == snapshot


def test_full_player_imputation_preserves_the_rest_of_the_team(injury_database):
    database = injury_database
    _write_labels(database)
    home_players = [_player(pid, pid - 8) for pid in range(10, 20)] + [
        dict(player=dict(id=20), statistics=[dict(games=dict(minutes=90, position="D"))]),
        dict(player=dict(id=21), statistics=[dict(games=dict(minutes=45))]),
    ]
    home_players[0]["statistics"][0]["games"]["position"] = "D"
    _store(
        database,
        "players",
        "103",
        [dict(team=dict(id=1), players=home_players), _team(3, range(31, 42), 0)],
        _PAST,
    )
    _lineup(database, _PAST, fixture="103", away=range(31, 42), away_team=3)
    _lineup(database, "2024-09-10T10:00:00Z", home=(*range(10, 20), 65), away=range(51, 62))

    model, target, rows = _load(database, full_metrics=True)
    features = model.features(target, _AT, rows, absence_roster={"home": (20, 21, 66), "away": ()})
    home, away = features["home"], features["away"]
    assert home["lineup_official"] and home["lineup_evidence"]["typical_matches"] == 1
    assert home["lineup_attack_delta"] is not None
    assert home["lineup_players_n"] == 11 and home["lineup_imputed_players_n"] == 1
    assert away["lineup_players_n"] == 11 and away["lineup_imputed_players_n"] == 0
    assert away["lineup_attack_delta"] is None  # No reference roster or strengths for this club.

    scores = model._squads(rows, pd.Timestamp(_AT), 180, 450, 10).scores
    assert {20, 21, 66}.isdisjoint(scores)
    assert home["absence_players_n"] == 3
    assert home["absence_imputed_players_n"] == 2 and home["absence_unseen_players_n"] == 1
    expected = [scores[10][i] + sum(scores[pid][i] for pid in range(10, 20)) / 20 for i in (0, 1)]
    assert [home["absence_attack"], home["absence_defense"]] == pytest.approx(expected)
    observed, unknown_position, unseen = home["absence_players"]
    assert observed["strength_basis"] == "position_mean" and observed["minutes_share"] == 1
    assert unknown_position["strength_basis"] == "team_mean"
    assert unseen["strength_basis"] == "no_observed_minutes_share" and unseen["minutes_share"] == 0
    assert unseen["attack"] == unseen["defense"] == 0
    other = model.features(target, _AT, rows, absence_roster={"home": (20, 21), "away": ()})
    for axis in ("absence_attack", "absence_defense"):
        assert home[axis] is not None and home[axis] == other["home"][axis]
    assert away["absence_attack"] == 0 and away["absence_players_n"] == 0
    assert model.features(target, _AT, rows)["home"]["absence_players_n"] is None

    legacy, target, rows = _load(database)
    old = legacy.features(target, _AT, rows, absence_roster={"home": (20, 66)})["home"]
    assert old["absence_players"] is None and "absence_unseen_players_n" not in old
    assert old["lineup_attack_delta"] is None and "lineup_imputed_players_n" not in old


def test_later_injury_page_and_unverified_old_archive_do_not_enter_model(injury_database):
    database = injury_database
    _past_players(database)
    ingest(database, captured=CAPTURE, daily=False)
    ingest(database, captured="2024-09-10T11:01:00Z")
    ingest(database, captured=KICKOFF)
    _seal(database)
    model, target, rows = _load(database)
    before = model.features(target, _AT, rows)
    assert before["home"]["absence_players"] is None
    assert before["home"]["absence_attack"] is None
    assert before["away"]["absence_defense"] is None

    later = model.features(target, "2024-09-10T11:03:00Z", rows, shrinkage_minutes=0)["home"]
    assert [entry["player_id"] for entry in later["absence_players"]] == [10, 12]
    assert later["absence_evidence"]["captured_utc"] == "2024-09-10T11:01:00+00:00"
    assert later["absence_attack"] == pytest.approx(2 / 22)


def test_training_player_ids_follow_effective_time_and_count_only_keeps_its_data(injury_database):
    ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    _finish(injury_database)
    _seal(injury_database)
    row = load_corpus(injury_database).fixture(_TARGET)
    engine = get_engine(injury_database)
    try:
        with session_scope(engine) as session:
            count_only = AbsenceHistory.read(session)
            detailed = AbsenceHistory.read(session, with_players=True)
    finally:
        engine.dispose()

    for delta in (pd.Timedelta(seconds=-1), pd.Timedelta(0)):
        ids, cells = detailed.training_players(row, _BACKFILL_AVAILABLE + delta)
        assert ids == (None, None)
        assert all(not cells[f"{side}_absence"]["listed"] for side in ("home", "away"))

    cutoff = _BACKFILL_AVAILABLE + pd.Timedelta(seconds=1)
    ids, cells = detailed.training_players(row, cutoff)
    assert ids == ((10, 12), (20,))
    assert cells == count_only.cells(row, cutoff, mode="training")
    assert cells["home_absence"]["available_utc"] == _BACKFILL_AVAILABLE
    assert cells["home_absence"]["captured_utc"] == pd.Timestamp(_BACKFILL_CAPTURE) > cutoff
    assert all(item.player_ids == (None, None) for item in count_only.backfills.values())
    assert detailed.players(row, cutoff)[0] == (None, None)
    assert detailed.training_players(row, cutoff, captured_only=True)[0] == (None, None)


def test_training_players_prefer_a_verified_pregame_list_with_zero_missing(injury_database):
    _, questionable, _, away = document()["response"]
    ingest(injury_database, data=_page(questionable, away), captured=CAPTURE)
    ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    _seal(injury_database)
    history = PlayerHistory.read(injury_database, full_metrics=True)._absences
    row = load_corpus(injury_database).fixture(_TARGET)
    cutoff = _BACKFILL_AVAILABLE + pd.Timedelta(seconds=1)

    for captured_only in (False, True):
        ids, cells = history.training_players(row, cutoff, captured_only=captured_only)
        assert ids == ((), (20,))
        assert cells["home_absence"]["missing_n"] == 0
        assert cells["home_absence"]["source"] == "captured"


@pytest.mark.parametrize("counts", [True, False])
def test_weighted_training_isolates_cutoffs_and_the_pregame_control(injury_database, counts):
    _past_players(injury_database)
    ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    _finish(injury_database)
    _seal(injury_database)
    corpus = load_corpus(injury_database, with_absences=True)
    archive = PlayerHistory.read(injury_database, full_metrics=True)
    schedule = MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True)
    component_cache, feature_cache = {}, {}
    trial = Trial("t164-b", 10, False, 0, "goals", "weighted", 10, use_absence_counts=counts)
    late = _BACKFILL_AVAILABLE + pd.Timedelta(seconds=1)

    def prepare(cutoff, *, captured_only=False, truncate=False):
        active = corpus.truncated(cutoff) if truncate else corpus
        players = archive.truncated(cutoff, inclusive_absences=True) if truncate else archive
        return prepare_fold(
            active,
            cutoff,
            parameters=BASELINE,
            schedule=schedule,
            zones={},
            players=players,
            component_cache=component_cache,
            feature_cache=feature_cache,
            metric_profile=FULL_METRIC_PROFILE,
            captured_training_only=captured_only,
        )

    def training(cutoff, **options):
        fold = prepare(cutoff, **options).fold
        values = fold._training_personnel(trial)
        i = next(i for i, row in enumerate(fold.rows) if row["match_id"] == _TARGET)
        return values[i * 2 : i * 2 + 2], fold.training_player_absence_counts(trial)

    # Populate the shared cache with the later roster before reading the early fold.
    included, after_counts = training(late)
    assert included.shape == (2, 10 if counts else 8)
    early, early_counts = training(_BACKFILL_AVAILABLE)
    captured_only, control_counts = training(late, captured_only=True)
    rebuilt, rebuilt_counts = training(late, truncate=True)
    np.testing.assert_array_equal(early, captured_only)
    np.testing.assert_array_equal(included, rebuilt)
    assert included[0, -2] < 0 and early[0, -2] == captured_only[0, -2] == 0
    assert after_counts == rebuilt_counts == {"captured": 0, "backfilled": 2}
    assert early_counts == control_counts == {"captured": 0, "backfilled": 0}
    np.testing.assert_array_equal(training(late)[0], included)
    target = corpus.fixture(_TARGET)
    target_evidence = prepare(late).fold._personnel(target, target["kickoff_utc"], trial)
    assert all(side["absence_players_n"] is None for side in target_evidence.values())


def test_full_archived_player_roster_uses_the_exact_batch_clock(injury_database):
    database = injury_database
    _past_players(database)
    ingest(database, captured=_AT)
    ingest(database, captured=KICKOFF)
    _seal(database)
    model, target, rows = _load(database, full_metrics=True)
    legacy, _, _ = _load(database)

    visible = model.features(target, _AT, rows)["home"]
    assert visible["absence_players_n"] == 2
    assert legacy.features(target, _AT, rows)["home"]["absence_players"] is None
    assert (
        model.features(target, KICKOFF, rows)["home"]["absence_evidence"]
        == visible["absence_evidence"]
    )
    cropped = model.history.truncated(_AT, inclusive_absences=True)
    known = load_corpus(database).view(_MONTH, with_schedule=False)
    replay = cropped.fit(_AT, known, np.tile([3, 2], (len(known), 1)))
    assert replay.features(target, _AT, rows)["home"] == visible


def test_lineup_revision_uses_receipt_to_identify_unchanged_starters(injury_database):
    database = injury_database
    _past_players(database)
    _lineup(database, "2024-09-10T10:00:00Z", away=range(51, 62))
    # The versioned archive inserts only the changed member of this new response.
    starters = (*list(_HOME)[1:], 65)
    changed_at = "2024-09-10T11:05:00Z"
    sha256 = _lineup(database, changed_at, home=starters, away=range(51, 62))
    model, target, rows = _load(database)
    before = model.features(target, _AT, rows)
    assert before["home"]["lineup_evidence"]["player_ids"] == list(_HOME)
    later = model.features(target, "2024-09-10T11:10:00Z", rows)
    assert later["home"]["lineup_evidence"]["player_ids"] == list(starters)
    assert later["home"]["lineup_evidence"]["raw_sha256"] == sha256
    assert later["home"]["lineup_evidence"]["captured_utc"] == "2024-09-10T11:05:00+00:00"
    assert later["home"]["lineup_official"] is True
    assert later["home"]["lineup_attack_delta"] is None  # Replacement's score is unavailable.
    assert later["away"]["lineup_official"] is True

    # A restored old archive without the complete ingest audit cannot stitch
    # an official XI from the sparse revision and rows from an older snapshot.
    for audit in audit_files(database.parent / "state/audit/stats_ingest_audit.csv"):
        audit.unlink()
    restored, target, rows = _load(database)
    assert restored.features(target, _AT, rows)["home"]["lineup_official"]
    later = restored.features(target, "2024-09-10T11:10:00Z", rows)
    assert later["home"]["lineup_attack_delta"] is None
    assert later["home"]["lineup_official"] is False
    assert later["away"]["lineup_official"] is True


def test_truncation_drops_only_future_player_lineup_and_absence_evidence(injury_database):
    database = injury_database
    _past_players(database)
    _lineup(database, "2024-09-10T10:00:00Z", away=range(51, 62))
    _lineup(database, "2024-09-10T11:05:00Z", home=(*list(_HOME)[1:], 65), away=range(51, 62))
    ingest(database, captured="2024-09-10T11:01:00Z")
    _seal(database)
    original, target, rows = _load(database)
    corpus = load_corpus(database)
    known = corpus.view(_MONTH, with_schedule=False)
    truncated = original.history.truncated(_AT)
    model = truncated.fit(_AT, known, np.array([[3, 2]]))
    assert model.coefficients == original.coefficients
    assert model.features(target, _AT, rows) == original.features(target, _AT, rows)

    later = "2024-09-10T11:07:00Z"
    full_home = original.features(target, later, rows)["home"]
    cropped_home = model.features(target, later, rows)["home"]
    assert (
        full_home["lineup_evidence"]["player_ids"] != cropped_home["lineup_evidence"]["player_ids"]
    )
    assert full_home["absence_players"] is not None and cropped_home["absence_players"] is None


def test_frozen_month_strength_and_live_receipts_keep_separate_clocks(injury_database):
    database = injury_database
    _past_players(database)
    _store(
        database,
        "players",
        "101",
        [_team(1, _HOME, 18)],
        "2024-09-01T15:00:00Z",
    )
    _lineup(database, "2024-09-10T10:00:00Z", away=range(51, 62))
    ingest(database, data=_page(document()["response"][0]), captured=CAPTURE)
    _seal(database)
    model, target, rows = _load(database)
    recent = model.features(target, _AT, rows, shrinkage_minutes=0)
    monthly = model.features(target, _AT, rows, score_as_of=_MONTH, shrinkage_minutes=0)
    home = monthly["home"]
    assert home["absence_attack"] == pytest.approx(1 / 22)
    assert recent["home"]["absence_attack"] > home["absence_attack"]
    assert home["absence_evidence"]["captured_utc"] == "2024-09-09T10:00:00+00:00"
    assert home["lineup_official"]
    assert home["lineup_evidence"]["typical_matches"] == 1
    assert recent["home"]["lineup_evidence"]["typical_matches"] == 2
    state = model._state[2]
    repeated = model.features(
        target, "2024-09-10T11:58:00Z", rows, score_as_of=_MONTH, shrinkage_minutes=0
    )
    assert repeated == monthly
    assert model._state[2] is state
    with pytest.raises(ValueError, match="球员实力截点"):
        model.features(target, _AT, rows, score_as_of="2024-09-10T11:00:01Z")


def test_month_before_first_player_capture_can_skip_training_rows(injury_database):
    _past_players(injury_database)
    archive = PlayerHistory.read(injury_database)

    def unavailable_training_rows():
        pytest.fail("before any player data the fit must not scan history")
        yield

    model = archive.fit("2024-08-30T12:00:00Z", unavailable_training_rows(), None)
    assert model.coefficients["n_sides"] == 0


@pytest.mark.parametrize(
    ("daily", "captured", "published", "known"),
    [
        (False, _PAST, None, "2024-08-26T12:00:00Z"),
        (False, "2024-09-03T09:00:00Z", None, "2024-08-26T12:00:00Z"),
        (True, "2024-08-27T12:00:01Z", None, "2024-08-26T12:00:00Z"),
        (True, "2024-08-27T12:00:00Z", None, "2024-08-27T12:00:00Z"),
        (True, _PAST, "2024-08-22T12:00:00Z", "2024-08-22T12:00:00Z"),
    ],
)
def test_player_first_observation_and_snapshot_use_conservative_clock(
    injury_database, daily, captured, published, known
):
    database = injury_database
    _write_labels(database)
    _store(
        database,
        "players",
        "103",
        [_team(1, _HOME, 1), _team(3, range(31, 42), 0)],
        captured,
        daily=daily,
    )
    if published is not None:
        engine = get_engine(database)
        try:
            with session_scope(engine) as session:
                session.execute(
                    update(MatchLineup)
                    .where(MatchLineup.endpoint == "players")
                    .values(available_utc=published)
                )
        finally:
            engine.dispose()
    archive = PlayerHistory.read(database)
    stamp = pd.Timestamp(known)
    assert archive.first_player_observation == stamp
    corpus = load_corpus(database)
    month_rows = corpus.view(_MONTH, with_schedule=False)
    for offset in (-1, 0, 1):
        at = stamp + pd.Timedelta(seconds=offset)
        for view in (archive, archive.truncated(at)):
            evidence = view.snapshot_rows(month_rows, at)
            assert bool(evidence) == (offset == 1)
    model = archive.fit(_MONTH, month_rows, np.array([[3, 2]]))
    assert model.coefficients["n_sides"] == 2
    assert model.coefficients["attack"]["shots"] == pytest.approx(1 / 22)


def test_historical_lineup_revision_uses_assumed_clock_and_preserves_raw_receipt(injury_database):
    database = injury_database
    _write_labels(database)
    original = _lineup(database, _PAST, away=range(31, 42), fixture="103", away_team=3)
    changed = (*list(_HOME)[1:], 65)
    captured = "2024-09-02T12:00:00Z"
    corrected = _lineup(
        database, captured, home=changed, away=range(31, 42), fixture="103", away_team=3
    )
    archive = PlayerHistory.read(database)
    monday = pd.Timestamp("2024-08-26T12:00:00Z")
    for offset in (-1, 0, 1):
        at = monday + pd.Timedelta(seconds=offset)
        for view in (archive, archive.truncated(at)):
            lineup = view._lineup(("fd:older",), "home", at)
            assert lineup.players == (changed if offset == 1 else tuple(_HOME))
            assert lineup.evidence["raw_sha256"] == (corrected if offset == 1 else original)
            if offset == 1:
                assert lineup.evidence["captured_utc"] == "2024-09-02T12:00:00+00:00"


def test_late_historical_lineup_never_resurrects_pregame_evidence(injury_database):
    database = injury_database
    _past_players(database)
    pregame = "2024-09-10T10:50:00Z"
    late = "2024-09-30T12:00:00Z"
    first = _lineup(database, pregame, away=range(51, 62))
    changed = (*list(_HOME)[1:], 65)
    corrected = _lineup(database, late, home=changed, away=range(51, 62))
    model, target, rows = _load(database)
    before_first = model.features(target, "2024-09-10T10:49:00Z", rows)["home"]
    assert before_first["lineup_official"] is False
    assert model.features(target, _AT, rows)["home"]["lineup_evidence"]["raw_sha256"] == first
    historical = pd.Timestamp("2024-09-16T12:00:01Z")
    for archive in (model.history, model.history.truncated(historical)):
        record = archive._lineup(("fd:target",), "home", historical)
        assert record.players == changed and record.evidence["raw_sha256"] == corrected
        # The same archived capture is valid past-form evidence but is after
        # kickoff and cannot retroactively change the published pregame XI.
        assert archive._lineup(
            ("fd:target",), "home", pd.Timestamp(KICKOFF), pregame=True
        ).players == (tuple(_HOME))
