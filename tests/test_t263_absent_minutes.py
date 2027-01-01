"""T263-1, fifth input: the men a roster takes away, by the minutes they usually play."""

from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t150_expected import _history
from test_t263_on_pitch import _match, _scores, _small_fold, _trial, _until_blocks
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_inputs
from zucai.predict.goal_pricing import t164_expected_lineup as expected
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing.t157_model import _fit_correction
from zucai.predict.goal_pricing.t263_on_pitch import minutes_evidence
from zucai.predict.goal_pricing.version_parameters import EXTRAS

NOW = utc("2025-03-01T00:00:00Z")
FOUR = "roster", "on_pitch", "shape", "video"
FIVE = (*FOUR, "absent_minutes")
PEOPLE = (*FIVE, "transfers")
TAUGHT = {
    "absence_own_known",
    "absence_other_known",
    "lineup_own_known",
    "lineup_other_known",
    "expected_own_attack",
    "expected_other_defense",
    "own_today_attack_known",
    "other_today_defense_known",
    "own_today_attack",
    "other_today_defense",
    "own_absent_minutes_known",
    "other_absent_minutes_known",
    "own_absent_minutes",
    "other_absent_minutes",
    "referee_goals",
    "referee_home",
    "own_first_half",
    "other_first_half",
}


def _missing(men, games):
    recent = [SimpleNamespace(minutes=minutes) for minutes in games]
    return minutes_evidence(men, recent)["absent_minutes"]


def test_a_regular_weighs_more_than_a_substitute_and_both_count():
    games = [{1: 90, 2: 90, 14: 20 * (i % 2)} for i in range(10)]
    assert _missing([1], games) == 1
    assert _missing([14], games) == pytest.approx(100 / 900)
    assert _missing([1, 2, 14], games) == pytest.approx(2 + 100 / 900)
    assert _missing([1, 1], games) == 1
    assert _missing([], games) == _missing([99], games) == 0
    assert _missing([1], [{1: 120}] * 10) == 1  # Extra time makes nobody more than one man.


def test_minutes_need_a_roster_and_five_matches_with_minutes():
    assert _missing(None, [{1: 90}] * 10) is None
    assert _missing([1], [{1: 90}] * 4) is None
    assert _missing([1], [{1: 90}] * 4 + [{}] * 6) is None
    assert _missing([1], [{1: 90}] * 5 + [{}] * 5) == 1  # An empty page is not a match he missed.
    assert _missing([1], [{1: 90}] * 5 + [{2: 90}] * 5) == 0.5


def _evidence(missing, **changes):
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history(**changes)
    at, scores = target["kickoff_utc"], _scores()
    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: None)
    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
    skills = {p: (0, 0) for p in positions}
    squads = _Squads(
        skills, {1: ()}, expected.month_of(at), 180, 10, rosters={}, player_positions=positions
    )
    slot = engine.evidence(target, 1, at, missing, None, squads, None, details=False)
    return slot["extras"]["absent_minutes"]


def test_the_ten_matches_before_this_one_say_who_plays():
    # In those ten man 11 started seven times and came on for twenty minutes three times.
    assert _evidence([1, 11]) == pytest.approx(1 + (7 * 90 + 3 * 20) / 900)
    assert _evidence([]) == 0 and _evidence(None) is None
    # Men 2 and 3 sit out this very match. Nobody knows that before kickoff.
    assert _evidence([2, 3], change=True) == _evidence([2, 3]) == 2


def _slot(minutes):
    return dict(extras=dict(absent_minutes=minutes))


def _rows(trial, home, away, counts=((1, 1), (1, 1)), **kwargs):
    options = dict(use_absences=True, disabled=set()) | kwargs
    sides = dict(home=_slot(home), away=_slot(away))
    return model._full_personnel_columns(trial, counts, sides, **options)


def _named(trial, rows):
    names = [f"{who}_absent_minutes{flag}" for who in ("own", "other") for flag in ("_known", "")]
    fields = sum(model._full_personnel_fields(trial), ())
    return [[row[fields.index(name)] for name in names] for row in rows]


def test_columns_can_only_cost_own_goals_and_add_the_opponents():
    trial = _trial(FIVE)
    # The last columns are the ones whose slopes cannot go below 0.
    assert model._full_personnel_fields(trial)[1][-2:] == model._MINUTES
    assert _named(trial, _rows(trial, 2.0, 0.5)) == [[1, -2, 1, 0.5], [1, -0.5, 1, 2]]
    nobody = [[0, 0, 0, 0]] * 2
    assert _named(trial, _rows(trial, None, None)) == nobody
    unlisted = ((np.nan, 1), (1, np.nan))
    assert _named(trial, _rows(trial, 2.0, 0.5, unlisted)) == [[0, 0, 1, 0.5], [1, -0.5, 0, 0]]
    assert _named(trial, _rows(trial, 2.0, 0.5, use_absences=False)) == nobody
    assert _named(trial, _rows(trial, 2.0, 0.5, disabled={"weighted_absence"})) == nobody
    # Listed and nobody missing is known, and is not the same as no roster.
    assert _named(trial, _rows(trial, 0.0, None)) == [[1, 0, 0, 0], [0, 0, 1, 0]]


@pytest.fixture
def listed_fold(monkeypatch):
    """Two training matches with rosters, one without, and everything else left out."""
    rosters = {"a": (2.0, 0.5), "b": (1.0, None), "c": (None, None)}

    def counts(row, at, *, training):
        home, away = (np.nan if n is None else 1 for n in rosters.get(row["match_id"], (1, 1)))
        return np.array([[home, away], [away, home]])

    def evidence(trial, row, at):
        return dict(zip(("home", "away"), map(_slot, rosters[row["match_id"]]), strict=True))

    monkeypatch.setattr(model, "_full_absence_counts", counts)
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold.disabled_features, fold.cutoff = True, set(), NOW
    fold.personnel = SimpleNamespace(first_strength_cutoff=utc("2023-01-01T00:00:00Z"))
    fold.rows = [dict(match_id=key, kickoff_utc=utc("2024-05-01T00:00:00Z")) for key in rosters]
    fold._personnel_arrays, fold._usual_absent_minutes = {}, {}
    fold._training_player_absence_counts, fold._training_evidence = {}, evidence
    return fold


def test_only_more_or_fewer_than_the_usual_training_side_counts(listed_fold):
    fold, trial, usual = listed_fold, _trial(PEOPLE), 3.5 / 3
    kept = _named(trial, fold._training_personnel(trial))
    expected_rows = [
        [1, usual - 2, 1, 0.5 - usual],
        [1, usual - 0.5, 1, 2 - usual],
        [1, usual - 1, 0, 0],
        [0, 0, 1, 1 - usual],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
    ]
    np.testing.assert_allclose(kept, expected_rows)
    assert fold.usual_absent_minutes(trial) == pytest.approx(usual)
    # The next matches are held against the same number, however many they miss themselves.
    for missing in (4.0, 0.0):
        sides = dict(home=_slot(missing), away=_slot(None))
        rows = fold._personnel_columns(trial, dict(match_id="x"), NOW, sides, use_absences=True)
        np.testing.assert_allclose(_named(trial, rows)[0], [1, usual - missing, 0, 0])
        assert fold.usual_absent_minutes(trial) == pytest.approx(usual)
    fold.rows = fold.rows[2:]
    fold._personnel_arrays.clear()
    assert fold.usual_absent_minutes(trial) == 0  # Nobody listed yet.


def _learning_fold(trial, league, seed=1):
    """Leagues and the others live by opposite rules, so nobody can mistake whose were learned."""
    fields = sum(model._full_personnel_fields(trial), ())
    n, rng = len(league), np.random.default_rng(seed)
    people = rng.normal(size=(n, len(fields)))
    slopes = {
        True: [0.12 if name in TAUGHT else 0.05 for name in fields],
        False: [0.24 if name in TAUGHT else 0.15 for name in fields],
    }
    change = np.where(league, people @ slopes[True], people @ slopes[False])
    truth = rng.poisson(np.exp(0.2 + change)).astype(float)
    ratios = 2 * len(model.WINDOWS) * len(trial.families)
    zero = np.zeros(n)
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold._fit, fold._training_rates = True, {}, {}
    fold._training_form = lambda trial: (np.zeros((n, 2 * ratios)), zero, league, zero)
    fold._training_context = lambda stage, references: np.zeros((n, 0))
    fold._training_personnel = lambda trial: people
    fold._training_baseline = lambda: (zero, zero, zero + 0.2, zero + 1, truth)
    key = trial.personnel_mode, trial.player_parameters, trial.use_absence_counts, trial.extras
    fold._usual_absent_minutes = {key: 0.97}

    def alone(pick, offset=0.0, columns=slice(0, 0)):
        design = np.column_stack((np.zeros((n, 2 * ratios)), people))[pick]
        design[:, columns] = 0
        options = dict(variant=trial.former_variant, league=bool(league[pick].all()))
        options |= dict(ratio_columns=ratios, form_columns=2 * ratios)
        tail = len(model._full_personnel_fields(trial)[1])
        start, ones, none = 0.2 + offset, zero[pick] + 1, zero[pick]
        start = start + none
        return _fit_correction(
            design, truth[pick], ones, start, none, none, positive_tail=tail, **options
        )

    return fold, people, alone


def _same(one, other):
    np.testing.assert_array_equal(one.slopes, other.slopes)
    assert (one.intercept, one.reference) == (other.intercept, other.reference)


@pytest.mark.parametrize("extras", [EXTRAS, PEOPLE, FOUR, ("shape",)])
def test_the_other_half_borrows_what_leagues_learn_about_who_plays(extras):
    trial, league = _trial(extras), np.arange(6000) % 2 == 0
    fields = sum(model._full_personnel_fields(trial), ())
    places, taught = model._league_taught(trial), TAUGHT & {*fields}
    assert {fields[i] for i in places} == taught and len(places) == len(taught) >= 6
    fold, people, alone = _learning_fold(trial, league)
    leagues, others = fold.fit(trial)[True], fold.fit(trial)[False]
    _same(leagues, alone(league))
    lent = leagues.slopes[places]
    # Two more columns change the seeded sample. Keep the original bound for every old trial.
    assert lent.min() > (0.04 if "referee" in extras else 0.05)
    np.testing.assert_array_equal(others.slopes[places], lent)
    # Its own columns it still learns itself, from what the borrowed ones leave over.
    rest = alone(~league, people[~league][:, places] @ lent, places)
    own = np.setdiff1d(np.arange(len(others.slopes)), np.array(places) + len(others.slopes))
    np.testing.assert_array_equal(others.slopes[own], rest.slopes[own])
    assert others.intercept == rest.intercept
    # Twice what the leagues say would fit these rows better. They are not asked.
    assert alone(~league).slopes[places].mean() > 1.5 * lent.mean()
    receipt = fold.coefficients(trial)
    for name, value in zip((fields[i] for i in places), lent, strict=True):
        assert receipt["nonleague"]["personnel"][name] == value
    usual = {part.get("usual_absent_minutes") for part in receipt.values()}
    assert usual == ({0.97} if "absent_minutes" in extras else {None})


def test_without_any_league_row_the_borrowed_columns_say_nothing():
    trial = _trial()
    fold, _, _ = _learning_fold(trial, np.zeros(600, dtype=bool))
    fitted = fold.fit(trial)
    assert fitted.keys() == {False}
    assert not fitted[False].slopes[model._league_taught(trial)].any()
    assert fitted[False].slopes.any()


def test_versions_frozen_before_these_inputs_learn_each_half_alone():
    trial, league = _trial(()), np.arange(2000) % 2 == 0
    fold, _, alone = _learning_fold(trial, league)
    assert not model._league_taught(trial)
    _same(fold.fit(trial)[True], alone(league))
    _same(fold.fit(trial)[False], alone(~league))
    assert "usual_absent_minutes" not in fold.coefficients(trial)["league"]


def test_versions_without_this_input_never_mention_it(injury_database):
    context, target = _small_fold(injury_database)
    fold, targets = context.fold, [target]
    five, four = (fold.inputs(_trial(extras), targets)[0] for extras in (FIVE, FOUR))
    for side in ("home", "away"):
        assert "absent_minutes" not in four["personnel"][side]["extras"]
        del five["personnel"][side]["extras"]["absent_minutes"]
    assert five == four
    for extras in (FIVE, FOUR):
        said = fold.predict(_trial(extras), targets)[0]["t164_fit"]
        assert ("usual_absent_minutes" in said) == (extras == FIVE)


def test_report_says_where_the_minutes_were_known():
    from zucai.predict.goal_pricing.t182_selection_audit import (
        _EXTRA_LABELS,
        _MISSING_EVIDENCE,
        _availability,
    )

    assert tuple(_EXTRA_LABELS) == EXTRAS and _EXTRA_LABELS.keys() <= _MISSING_EVIDENCE.keys()
    target, venues = dict(home_id=1, away_id=2), SimpleNamespace(classify=lambda row: None)
    rest = dict(motivation={}, absence={}, form=dict.fromkeys(("home", "away"), dict(windows={})))
    for minutes, known in ((0.0, True), (1.2, True), (None, False)):
        inputs = dict(rest, personnel=dict(home={}, away=_slot(minutes)))
        found = _availability(target, inputs, (set(), set(), set(), set()), venues)
        assert found["absent_minutes"] is known


def test_health_check_counts_listed_sides_and_whom_they_miss(monkeypatch):
    from zucai.predict.goal_pricing.health_report import _added

    recent = {
        "a": [SimpleNamespace(minutes={1: 90})] * 10,
        "b": [SimpleNamespace(minutes={1: 90})] * 4,
    }
    rosters, asked = {"x": ((1,), (1,)), "y": ((), None)}, []

    def recall(team, at):
        asked.append((team, at))
        return recent[team]

    monkeypatch.setattr(health_inputs, "ExpectedLineups", lambda *_: SimpleNamespace(recent=recall))
    source = SimpleNamespace(training_players=lambda row, at: (rosters[row["match_id"]], {}))
    players = SimpleNamespace(_absences=source)
    rows = [
        dict(match_id="x", home_id="a", away_id="b", kickoff_utc=1),
        dict(match_id="y", home_id="a", away_id="a", kickoff_utc=2),
    ]
    found = health_inputs._absent_minutes(players, rows, NOW)
    assert found == dict(sides=2, average=0.5) and asked == [("a", 1), ("b", 1), ("a", 2)]
    assert health_inputs._absent_minutes(players, [], NOW) == dict(sides=0, average=None)
    added = dict(years={}, month_utc="2025-03", on_pitch={}, absent_minutes=found)
    added["transfers"] = dict(reason="没有名单")
    assert _added(added)[-3].endswith(" 2 队次，平均缺 0.50 个踢满的人。")


def test_health_check_reads_the_rosters_it_counts(injury_database, tmp_path, monkeypatch):
    from test_injuries_storage import document, ingest
    from test_t185_health_check import _past_players, _run, _seal

    _past_players(injury_database)
    listed = document()
    listed.update(response=listed["response"][:1], results=1)
    listed["response"][0]["fixture"] = dict(id=103, date="2024-08-20T12:00:00Z")
    ingest(injury_database, data=listed, captured="2024-08-20T10:00:00Z")
    _seal(injury_database)
    found, read = dict(sides=3, average=1.25), []

    def count(players, rows, cutoff):
        read.extend(players._absences.indices)
        return found

    monkeypatch.setattr(health_inputs, "_absent_minutes", count)
    assert _run(injury_database, tmp_path)["added_inputs"]["absent_minutes"] == found
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert read and "3 队次，平均缺 1.25 个踢满的人" in report


def test_absences_are_not_called_idle_when_only_the_minutes_move_a_prediction():
    from test_t150_absences import _example, _fit
    from zucai.digest_absences import _expected_note
    from zucai.predict.goal_pricing.t150_absences import check_strength

    sample = _example()
    sample["sides"]["home"]["with_absences"] += 1e-12
    idle = dict.fromkeys(name for name in TAUGHT if not name.endswith("_known"))
    idle = dict.fromkeys(idle, 0)
    with pytest.raises(ValueError, match="联赛组"):
        check_strength(dict(_fit(), personnel=dict(league=idle)), sample)
    assert "力度是 0" in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **idle))
    for name, silent, said in (
        ("own_absent_minutes", "expected_own_attack 为 0", "expected_other_defense 为 0"),
        ("other_absent_minutes", "expected_other_defense 为 0", "expected_own_attack 为 0"),
    ):
        weights = idle | {name: 0.01}
        fitted = dict(_fit(), personnel=dict(league=weights))
        check_strength(fitted, sample)
        assert "力度是 0" not in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **weights))
        example = dict(sample, configuration=dict(personnel_mode="expected"))
        text = "".join(_until_blocks(dict(example=example, quality={}, monthly=[fitted])))
        assert silent not in text and said in text


@pytest.mark.parametrize(
    "missing,weights,text",
    [
        (2.5, (0.1, 0.1, 0.02, 0.04), "，比平时弱"),  # The eleven looks stronger. Many are missing.
        (0.0, (0.1, 0.1, 0.02, 0.04), "，比平时强"),
        (2.5, (0.1, 0.1, 0.0, 0.04), "，进攻比平时强、防守比平时弱"),
        (2.5, (0.1, 0.1, 0.0, 0.0), "，比平时强"),
        (None, (0.1, 0.1, 0.02, 0.04), "，比平时强"),
        (1.0, (0.0, 0.0, 0.02, 0.04), "，和平时一样"),
    ],
)
@pytest.mark.parametrize("today", [True, False])
def test_daily_note_weighs_the_missing_men_too(missing, weights, text, today):
    from zucai.digest_absences import _expected_note

    names = "expected_own_attack", "expected_other_defense", *model._MINUTES
    weights = dict(zip(names, weights, strict=True))
    if today:
        weights |= dict(own_today_attack=0, other_today_defense=0)
    match = _match(0.05, 0.05, (0.3, 0.3), **weights)
    match["t164_fit"]["usual_absent_minutes"] = 1.0
    match["t164_inputs"]["personnel"]["home"]["extras"]["absent_minutes"] = missing
    assert text in _expected_note(match)


@pytest.mark.parametrize(
    "missing,text", [(1.5, "只按缺的人平时踢多少时间计入"), (None, "缺阵没有计入")]
)
def test_daily_note_says_when_only_the_minutes_count(missing, text):
    from zucai.digest_absences import _expected_note

    match = _match(None, None, (None, None), own_absent_minutes=0.02, other_absent_minutes=0.04)
    slot = match["t164_inputs"]["personnel"]["home"]
    slot["expected_lineup"]["reason"] = "看得清的场不足"
    slot["extras"]["absent_minutes"] = missing
    assert f"不足 3 场），{text}" in _expected_note(match)
