"""Order, worker and checkpoint independence on the offline T38 archive."""

from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from hashlib import sha256
from multiprocessing import get_context

import pytest

from test_injuries_storage import ingest
from test_injuries_storage import injury_database as injury_database
from test_t142_history import _fixture, _stat
from test_t150_expected import _history
from test_t164_players import _finish, _lineup, _seal, _store, _team
from test_t189_cache_bytes import _season
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_daily, t164_replay, technical
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE as FULL
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)
from zucai.stats_rows import ROW_TABLES

FIRST = utc("2024-09-22T12:00:00Z")
SEPTEMBER = utc("2024-09-01T00:00Z")
OCTOBER = utc("2024-10-01T00:00Z")
TRIALS = tuple(
    Trial("t164-b", 10, False, 0, "earned", mode, 10, use_absence_counts=False)
    for mode in ("weighted", "expected")
)


@pytest.fixture
def archive(injury_database):
    db = injury_database
    _season(db, FIRST)
    _lineup(db, "2024-09-10T10:00:00Z", away=range(51, 62))
    _store(
        db,
        "players",
        "100",
        [_team(1, range(10, 21), 0), _team(2, range(51, 62), 3)],
        "2024-09-10T15:00:00Z",
    )
    ingest(db)
    _finish(db)
    _seal(db)
    engine = get_engine(db)
    with session_scope(engine) as session:
        session.add(
            Match(
                match_id="jc:delayed",
                source="jc",
                league="英超",
                home_team_id=1,
                away_team_id=3,
                kickoff_utc="2024-08-20T12:00:00Z",
                status="finished",
                counterpart_id="fd:older",
            )
        )
        session.flush()
        session.add(
            Result(
                match_id="jc:delayed",
                home_goals=1,
                away_goals=0,
                ht_home_goals=0,
                ht_away_goals=0,
                available_utc="2024-09-27T12:00:00Z",
                available_source="captured",
            )
        )
    engine.dispose()
    return db


class _Replay(t164_replay.Replay):
    def complete_week(self, week):
        at, batch = week
        c = self._new_fold(at, BASELINE)
        targets = c.targets(batch)
        out = {}
        for trial in TRIALS:
            data = out[trial.personnel_mode] = dict(
                predictions=[
                    c.fold.predict(trial, targets, use_absences=enabled)
                    for enabled in (True, False)
                ],
                coefficients=c.coefficients(trial),
                training=c.fold.training_player_absence_counts(trial),
            )
            if trial.personnel_mode == "expected":
                predictor = c.personnel.expected
                data["receipt"] = predictor.receipts()
                data["models"] = {str(t): model for t, model in predictor.models.items()}
        return sha256(_json(out)).hexdigest()


def _worker(db):
    corpus = load_corpus(db, with_absences=True)
    schedule = MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True)
    return _Replay(corpus, db, schedule, {}, None, metric_profile=FULL)


def _folds(r):
    times = [FIRST + timedelta(weeks=i) for i in range(3)]
    return [(t, r.fixtures(t, t + timedelta(weeks=1))) for t in times]


def _alone(db, i):
    r = _worker(db)
    return r.complete_week(_folds(r)[i])


def test_month_snapshots_use_their_own_clock_even_within_one_fold(archive):
    r = _worker(archive)
    c = r._new_fold(_folds(r)[2][0], BASELINE)
    early = c.personnel._snapshot(SEPTEMBER)[0]
    late = c.personnel._snapshot(OCTOBER)[0]

    def target(rows):
        return next(row for row in rows if row["match_id"] == "jc:delayed")

    assert target(late)["available_utc"] == utc("2024-09-27T12:00Z")
    assert target(early)["available_utc"] == utc("2024-08-20T15:00Z")
    assert c.personnel.fitted(SEPTEMBER, 10).regression.n_sides == 2
    previous = r._new_fold(FIRST, BASELINE)
    assert previous.personnel._snapshot(SEPTEMBER)[0] is early
    assert previous.technical.earned_at(SEPTEMBER) is c.technical.earned_at(SEPTEMBER)
    assert previous.personnel.fitted(SEPTEMBER, 10) is c.personnel.fitted(SEPTEMBER, 10)


def test_three_orders_and_repeated_phases_match_independent_processes(archive):
    expected = []
    for i in range(3):
        with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
            expected.append(pool.submit(_alone, archive, i).result())
    observed = {}
    for order in ((0, 1, 2), (2, 1, 0), (1, 0, 2)):
        r = _worker(archive)
        weeks = _folds(r)
        observed[order] = {i: r.complete_week(weeks[i]) for i in order}
    r = _worker(archive)
    weeks = _folds(r)
    r.score_base(weeks, [BASELINE])
    r.score_candidates(weeks, BASELINE, TRIALS)
    observed["stages"] = dict(enumerate(r._weeks("complete_week", weeks)))
    assert observed == dict.fromkeys(observed, dict(enumerate(expected)))


def _init_archive(path):
    t164_replay._init_worker(_worker(path))


def test_worker_count_and_resume_keep_complete_output(archive, tmp_path):
    ref = _worker(archive)
    weeks = _folds(ref)
    expected = [_alone(archive, i) for i in range(3)]
    observed = {}
    for n in (1, 2, 3):
        r = _worker(archive)
        with ProcessPoolExecutor(
            max_workers=n,
            mp_context=get_context("spawn"),
            initializer=_init_archive,
            initargs=(archive,),
        ) as pool:
            r.executor = pool
            observed[n] = list(r._weeks("complete_week", weeks))
    for count in (1, 3):
        r = _worker(archive)
        with t164_replay.Checkpoint(tmp_path / "saved", dict(test="T212")) as saved:
            r.checkpoint = saved
            observed["resume"] = list(r._weeks("complete_week", weeks[:count]))
            assert observed["resume"][:1] == expected[:1]
    assert observed == dict.fromkeys(observed, expected)


@pytest.mark.parametrize(
    "name,args", [("score_base", ([BASELINE],)), ("score_candidates", (BASELINE, TRIALS))]
)
def test_scores_belong_to_the_supplied_folds(archive, name, args):
    r = _worker(archive)
    weeks = _folds(r)
    score = getattr(r, name)
    first = score(weeks[:1], *args)
    last = getattr(_worker(archive), name)(weeks[2:], *args)
    assert first != last
    assert score(weeks[2:], *args) == last
    assert score(weeks[:1], *args) == first


def test_form_prefix_tracks_revision_members(archive):
    r = _worker(archive)
    c = r._new_fold(FIRST, BASELINE)
    row = c.history[0]
    revised = dict(row, member_ids=(*row["member_ids"], "fd:extra"))

    def prefix(item, at):
        return type(c.technical)([item], r.corpus, metric_profile=FULL).prefix_key(at)

    assert prefix(row, row["available_utc"]) == prefix(revised, row["available_utc"])
    assert prefix(row, FIRST) != prefix(revised, FIRST)


def test_motivation_ablation_uses_its_own_context(archive):
    def run(r, disabled):
        fold = r._new_fold(FIRST, BASELINE, disabled_features=disabled).fold
        fold.prepare_motivation(1)
        return fold._context_arrays.tobytes()

    r = _worker(archive)
    original = run(r, ())
    disabled = ("next_match",)
    expected = run(_worker(archive), disabled)
    assert original != expected
    assert run(r, disabled) == expected
    assert run(r, ()) == original


def test_training_cache_distinguishes_roster_receipts_on_either_side(archive, monkeypatch):
    c = _worker(archive)._new_fold(FIRST, BASELINE)
    fold = c.fold
    row = c.history[-1]

    def read(item, at, trial, *, training):
        assert training
        return {
            s: {"absence_attack": item[s + "_absence"]["receipt_sha256"]} for s in ("home", "away")
        }

    monkeypatch.setattr(fold, "_personnel", read)

    def evidence(home, away):
        def cell(receipt):
            return dict(source="captured", missing_n=1, receipt_sha256=receipt)

        item = dict(row, home_absence=cell(home), away_absence=cell(away))
        return _json(fold._training_evidence(TRIALS[0], item, row["kickoff_utc"]))

    first = evidence("a", "b")
    assert evidence("a", "c") != first
    assert evidence("d", "b") != first
    assert evidence("a", "b") == first
    assert fold.personnel_cache_hits == 1


def test_previous_clock_cannot_change_current_or_following_lineup_fit():
    reference, _, positions = _history()
    players = reference.players
    rows = list(players._fixtures.values())
    previous, now, later = map(utc, ("2024-10-06T12:00Z", "2024-10-22T12:00Z", "2024-11-03T12:00Z"))

    def run(cache, at, month):
        delayed = utc("2024-10-12T14:00Z")
        clock = delayed if delayed < at else rows[260]["kickoff_utc"] + timedelta(hours=3)
        view = [
            dict(row, available_utc=clock) if row is rows[260] else row
            for row in rows
            if row["kickoff_utc"] < at
        ]
        engine = ExpectedLineups(players, view, at, lambda _: positions, cache, {})
        return _json(engine.models_at(month))

    common = {}
    old = run(common, previous, OCTOBER)
    cold = run({}, now, OCTOBER)
    assert old != cold
    assert run(common, now, OCTOBER) == cold
    november = utc("2024-11-01T00:00Z")
    assert run(common, later, november) == run({}, later, november)


def test_daily_batches_keep_separate_evidence(archive, tmp_path):
    engine = get_engine(archive)
    with session_scope(engine) as session:
        for i in range(5):
            match = _fixture(
                session,
                f"jc:{3000 + i}",
                SEPTEMBER - timedelta(days=6 + i),
                league="英超",
                goals=(i % 3, i % 2),
            )
            for side in ("home", "away"):
                _stat(session, match, "expected_goals", side, 2, 1 + i / 10)
                _stat(session, match, "shots", side, 2, i + 5)
                _stat(session, match, "passes", side, 2, 200 + i)
    engine.dispose()
    doc = read_version_parameters("t164-pre").document
    doc["metric_profile"] = FULL
    doc["selected_configuration"].update(personnel_mode="expected", use_absence_counts=False)

    params = tmp_path / "expected.json"
    write_version_parameters(params, doc)
    # Two disjoint kick-off months at the same cutoff, and a later cutoff.
    batches = []
    for i, (day, mid) in enumerate(
        ((0, "jc:2009"), (0, "jc:2012"), (14, "jc:2017"), (0, "jc:2001"))
    ):
        stamp = (FIRST + timedelta(days=day)).isoformat()
        batches.append(
            dict(
                batch_id=str(i),
                as_of_utc=stamp,
                generated_utc=stamp,
                predictions=[dict(match_id=mid)],
            )
        )

    def run(items):
        result = t164_daily.build_attachments(
            archive,
            items,
            "T212",
            code_sha="c" * 40,
            formal_seconds=None,
            technical=technical.TechnicalInputs("a" * 64, "b" * 64, dict.fromkeys(ROW_TABLES, 1)),
            requested_version="t164-pre",
            params_path=params,
            measure=False,
        )
        for key, data in result.items():
            status = "unavailable" if key == "3" else "predicted"
            assert data["predictions"][0]["status"] == status
        return result

    expected = {b["batch_id"]: run([b])[b["batch_id"]] for b in batches}

    combined = _json(expected)
    assert _json(run(batches)) == combined
    assert _json(run(batches[::-1])) == combined
