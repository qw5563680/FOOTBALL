"""Verify the complete model's cutoff inputs and independently retained old paths."""

from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from test_injuries_storage import CAPTURE as INJURY_CAPTURE
from test_injuries_storage import document as injury_document
from test_injuries_storage import ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from test_t142_history import KICKOFF, _event, _fixture, _observation, _stat
from test_t142_history import db_session as db_session
from test_t147_goal_pricing_daily import BATCH, CODE_SHA, CUT, KNOWN, RUN
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t148_absence_history import _finish
from test_t148_goal_pricing_daily import _frozen_roster
from test_t157_model import _row
from test_t164_version_parameters import selected_document
from test_train_output_t16 import training_db as training_db
from zucai.absences import validate_apif_document
from zucai.models import MatchLineup
from zucai.predict.base import utc
from zucai.predict.goal_pricing import (
    formal,
    history,
    model,
    t157_model,
    t164_daily,
    t164_model,
    technical,
)
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.t164_context import full_history
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)
from zucai.stats_audit import AUDIT_FILE, write_audit

FULL = model.FULL_METRIC_PROFILE


def _cell(count, captured, *, source="captured", available=None):
    return dict(
        listed=count is not None,
        missing_n=count,
        source=source,
        captured_utc=utc(captured),
        available_utc=utc(available or captured),
    )


class _FixtureRosters:
    """Synthetic cutoff-known rosters on an actual restored goal-pricing corpus."""

    def __init__(self, target_count, captured):
        self.target_count = target_count
        self.captured = utc(captured)

    def cells(self, row, cutoff, *, mode):
        if mode == "training":
            captured = row["kickoff_utc"] - timedelta(hours=1)
            return {
                f"{side}_absence": _cell(3 if row[f"{side}_goals"] == 0 else 0, captured)
                for side in ("home", "away")
            }
        if row["match_id"] == KNOWN and self.captured < min(cutoff, row["kickoff_utc"]):
            return {"home_absence": _cell(self.target_count, self.captured)}
        return {}


def _frozen_at_cutoff(count):
    frozen = _frozen_roster()
    target = frozen["matches"][KNOWN]
    target["page"]["collected_utc"] = CUT
    # A page with questioned players can legitimately report a known zero.
    records = target["home"]["records"][: max(count, 1)]
    for record in records:
        record["collected_utc"] = CUT
        record["status"] = "确定缺阵" if count else "存疑"
    target["home"].update(records=records, missing_n=count, questionable_n=int(count == 0))
    return frozen


def test_full_worker_freezes_actual_equal_clock_receipt_and_archive_reads_it(injury_database):
    ingest(injury_database, captured=INJURY_CAPTURE)
    later = (utc(INJURY_CAPTURE) + timedelta(microseconds=1)).isoformat()
    _, questionable, _, _ = injury_document()["response"]
    ingest(injury_database, captured=later, data=_page(questionable))
    batch = dict(
        batch_id="equal-cutoff", as_of_utc=INJURY_CAPTURE, predictions=[{"match_id": "fd:target"}]
    )
    [legacy] = formal._capture_absences(
        injury_database, [batch], RUN, generated_utc=INJURY_CAPTURE
    ).values()
    [full] = formal._capture_absences(
        injury_database, [batch], RUN, generated_utc=INJURY_CAPTURE, allow_at_cutoff=True
    ).values()
    assert legacy["matches"]["fd:target"]["home"]["missing_n"] is None
    assert full["matches"]["fd:target"]["home"]["missing_n"] == 2
    assert utc(full["matches"]["fd:target"]["page"]["collected_utc"]) == utc(INJURY_CAPTURE)
    published = dict(batch, formal_model="goal-pricing", formal_model_version="t164-v1")
    assert validate_apif_document(full, dict(published, metric_profile=FULL), RUN) == full
    for version in ("t148-v1", "t164-pre"):
        with pytest.raises(ValueError, match="缺阵冻结文件"):
            validate_apif_document(full, dict(published, formal_model_version=version), RUN)


@pytest.mark.parametrize("mode", ["count", "weighted"])
def test_full_daily_frozen_roster_changes_rates_and_matches_replay_at_exact_cutoff(
    daily_database, tmp_path, monkeypatch, mode
):
    config_path = tmp_path / "goal_pricing_t164-v1.json"
    params = dict(selected_document(), model_version="t164-v1", metric_profile=FULL)
    params["selected_configuration"].update(personnel_mode=mode, motivation=1)
    if mode == "weighted":
        from zucai.predict.goal_pricing import t164_context

        params["selected_configuration"]["use_absence_counts"] = False
        adapter = t164_context.PersonnelAdapter

        class KnownStrengths(adapter):
            # Synthetic player inputs, real training, forecast and replay matrices.
            def __init__(self, *args):
                super().__init__(*args)
                self.first_strength_cutoff = utc("2000-01-01T00:00:00Z")

            def features(self, target, cutoff, history, **kwargs):
                result = {}
                for side in ("home", "away"):
                    roster = target.get(f"{side}_absence") or {}
                    n = roster.get("missing_n")
                    result[side] = dict(
                        absence_attack=n / 3 if n is not None else None,
                        absence_defense=0 if n is not None else None,
                        absence_players_n=n,
                        absence_unseen_players_n=0,
                        absence_evidence={"source": roster.get("source")},
                    )
                return result

        monkeypatch.setattr(t164_context, "PersonnelAdapter", KnownStrengths)
    write_version_parameters(config_path, params)
    trial = t164_model.Trial(**read_version_parameters("t164-v1", path=config_path).trial)
    contexts = []
    original = t164_daily.prepare_fold

    def capture(*args, **kwargs):
        result = original(*args, **kwargs)
        contexts.append(result)
        return result

    counts = iter((3, 0))

    def load(database, **kwargs):
        corpus = history.load_corpus(database, **kwargs)
        corpus._absences = _FixtureRosters(next(counts), CUT)
        return corpus

    monkeypatch.setattr(t164_daily, "prepare_fold", capture)
    monkeypatch.setattr(t164_daily, "load_corpus", load)
    forecasts = []
    for count in (3, 0):
        frozen = _frozen_at_cutoff(count)
        with pytest.raises(ValueError, match="缺阵冻结文件"):
            validate_apif_document(frozen, BATCH, RUN)
        assert (
            validate_apif_document(
                frozen,
                dict(
                    BATCH,
                    formal_model="goal-pricing",
                    formal_model_version="t164-v1",
                    metric_profile=FULL,
                ),
                RUN,
            )
            == frozen
        )
        [document] = t164_daily.build_attachments(
            daily_database,
            [BATCH],
            RUN,
            code_sha=CODE_SHA,
            formal_seconds=None,
            technical=technical.read_technical_inputs(daily_database),
            requested_version="t164-v1",
            params_path=config_path,
            measure=False,
            generated_utc=CUT,
            absences={BATCH["batch_id"]: frozen},
        ).values()
        daily = next(
            row for row in document["absence_variant"]["predictions"] if row["match_id"] == KNOWN
        )
        assert daily["t164_inputs"]["absence"]["home"] == {"known": True, "missing_n": count}
        assert daily["t164_inputs"]["absence"]["away"] == {"known": False, "missing_n": None}
        assert daily["absences"]["home"]["captured_utc"] == CUT
        context = contexts[-1]
        if mode == "weighted":
            from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
            from zucai.predict.goal_pricing.t164_replay import Replay

            zones = context.fold.zones
            schedule = MotivationSchedule(
                context.corpus._fixtures, zones, context.fold.schedule.rounds, full_profile=True
            )
            worker = Replay(
                context.corpus, daily_database, schedule, zones, None, metric_profile=FULL
            )
            saved = read_version_parameters("t164-v1", path=config_path)
            context = worker._new_fold(utc(CUT), saved.parameters)
        target = context.targets([context.corpus.fixture(KNOWN)])
        [replay] = context.fold.predict(trial, target)
        np.testing.assert_allclose(replay["score_matrix"], daily["score_matrix"], atol=1e-9, rtol=0)
        if mode == "weighted":
            fit = daily["t164_fit"]["personnel"]
            assert "count_own_attack" not in fit and "count_other_defense" not in fit
            assert fit["weighted_own_attack"] > 0
            assert {"absence_own_known", "weighted_own_known", "absence_other_unseen"} <= fit.keys()
            base = next(r for r in document["predictions"] if r["match_id"] == KNOWN)
            [off] = context.fold.predict(trial, target, use_absences=False)
            np.testing.assert_allclose(off["score_matrix"], base["score_matrix"], atol=1e-9, rtol=0)
            if count:
                assert daily["expected_home_goals"] != base["expected_home_goals"]
        forecasts.append(daily["expected_home_goals"])
    assert forecasts[0] < forecasts[1]


def test_full_training_uses_backfill_after_effective_time_before_actual_capture(injury_database):
    captured = "2026-12-04T08:00:00Z"
    ingest(injury_database, daily=False, captured=captured)
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    cutoff = utc("2024-09-16T12:00:01Z")
    venues = NeutralVenues.read()

    [ordinary] = full_history(corpus, cutoff, neutral_venues=venues)
    [pregame] = full_history(corpus, cutoff, neutral_venues=venues, captured_training_only=True)
    home = ordinary["home_absence"]
    assert home["source"] == "backfilled" and home["missing_n"] == 2
    assert home["available_utc"] == utc("2024-09-16T12:00:00Z") < cutoff
    assert home["captured_utc"] == utc(captured) > cutoff
    assert not pregame["home_absence"]["listed"]
    assert pregame["absence_roster_rows"] == 0
    assert np.isnan(t164_model._full_absence_counts(ordinary, cutoff, training=False)).all()
    assert t164_model._full_absence_counts(ordinary, cutoff, training=True)[0][0] == 2
    assert full_history(corpus.truncated(cutoff), cutoff, neutral_venues=venues) == [ordinary]


@pytest.mark.parametrize("seconds_before", (0, 1))
def test_full_training_rejects_backfill_at_or_before_its_effective_time(
    injury_database, seconds_before
):
    # Even a page already in the archive cannot bypass the following Monday clock.
    ingest(injury_database, daily=False, captured="2024-09-12T14:00:00Z")
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    cutoff = utc("2024-09-16T12:00:00Z") - timedelta(seconds=seconds_before)
    [row] = full_history(corpus, cutoff, neutral_venues=NeutralVenues.read())
    assert not row["home_absence"]["listed"]
    assert np.isnan(t164_model._full_absence_counts(row, cutoff, training=True)).all()


def test_full_training_uses_same_verified_backfill_revision_as_t148(injury_database):
    early = "2024-09-12T14:00:00Z"
    late = "2024-09-20T14:00:00Z"
    ingest(injury_database, daily=False, captured=early)
    _, questionable, _, _ = injury_document()["response"]
    ingest(injury_database, daily=False, captured=late, data=_page(questionable))
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    venues = NeutralVenues.read()

    def target_row(source, cutoff, **opts):
        rows = full_history(source, cutoff, neutral_venues=venues, **opts)
        return next(row for row in rows if row["match_id"] == "fd:target")

    early_fit, later_fit = utc("2024-09-17T00:00:00Z"), utc("2024-09-21T00:00:00Z")
    first = target_row(corpus, early_fit)
    assert first["home_absence"]["missing_n"] == 0
    assert first["home_absence"]["captured_utc"] == utc(late)
    assert target_row(corpus, later_fit)["home_absence"] == first["home_absence"]
    assert (
        target_row(corpus.truncated(early_fit), early_fit)["home_absence"] == first["home_absence"]
    )
    assert not target_row(corpus, early_fit, captured_training_only=True)["home_absence"]["listed"]
    legacy = next(row for row in corpus.view(early_fit) if row["match_id"] == "fd:target")
    assert legacy["home_absence"] == first["home_absence"]


@pytest.mark.parametrize("late", ("cutoff", "kickoff"))
def test_full_target_does_not_read_a_future_or_at_kickoff_roster(late):
    row = _row(0)
    kickoff = utc(row["kickoff_utc"])
    cutoff = kickoff - timedelta(seconds=1) if late == "cutoff" else kickoff
    future = cutoff + timedelta(milliseconds=50) if late == "cutoff" else kickoff
    row["home_absence"] = _cell(3, future)
    assert np.isnan(t164_model._full_absence_counts(row, cutoff, training=False)).all()


def test_correction_reuses_selected_decay_with_exact_legacy_weights_at_730_days():
    rows = [_row(i) for i in range(18)]
    for i, row in enumerate(rows):
        row["home_coach_id"] = 11 if i < 12 else 12
        row["home_coach_available_utc"] = row["available_utc"]
    cutoff = utc(rows[-1]["kickoff_utc"]) + timedelta(days=5)
    baseline = model.fit(rows, cutoff, BASELINE)
    legacy = t157_model.CandidateFold(rows, baseline, cutoff, None, {})
    default = t157_model.CandidateFold(
        rows, baseline, cutoff, None, {}, training_parameters=BASELINE
    )
    for previous, current in zip(
        legacy._training_baseline(), default._training_baseline(), strict=True
    ):
        assert previous.tobytes() == current.tobytes()
    params = replace(BASELINE, half_life_days=1460, season_discount=0.6, coach_discount=0.5)
    changed = t157_model.CandidateFold(rows, baseline, cutoff, None, {}, training_parameters=params)
    changes = model._known_coach_changes(rows, cutoff)
    weights = changed._training_baseline()[-2]
    assert changes and not np.array_equal(weights, legacy._training_baseline()[-2])
    np.testing.assert_array_equal(
        weights, np.repeat(model.training_weights(rows, cutoff, params, changes), 2)
    )


def test_coach_unknown_and_verified_changes_are_distinct_without_90_minute_stats(db_session):
    games = [
        _fixture(db_session, f"apif:{211 + i}", KICKOFF + timedelta(days=i * 2)) for i in range(4)
    ]
    for i, game in enumerate(games[:3]):
        for side, coach in (("home", 10 if i < 2 else 11), ("away", 20)):
            fields = _observation(game, f"{side}:team", side, 4)
            fields.update(
                period_basis="incl_extra_time", eligible_90=False, extra_time_included=True
            )
            db_session.add(
                MatchLineup(
                    **fields,
                    endpoint="lineups",
                    role="team",
                    captured_before_kickoff=False,
                    raw_value={"coach": {"id": coach}},
                    value={"coach": {"id": coach}},
                )
            )
    db_session.flush()
    cutoff = KICKOFF + timedelta(days=10)
    corpus = history.HistoryCorpus(db_session)
    first, second, third, fourth = corpus.view(cutoff, extended_technical=True, metric_profile=FULL)
    assert (
        first["home_context"]["coach_state"] == second["home_context"]["coach_state"] == "unknown"
    )
    assert second["home_context"]["new_coach_first_five"] is None
    assert third["home_context"]["coach_state"] == "unchanged"
    assert fourth["home_context"]["coach_state"] == "changed"
    assert fourth["away_context"]["coach_state"] == "unchanged"
    assert first["home_coach_id"] == 10 and first["home_stats"] == {}
    legacy = corpus.view(cutoff)
    assert legacy[0]["home_coach_id"] is None
    assert legacy[-1]["home_context"]["new_coach_first_five"] is False
    assert "coach_state" not in legacy[-1]["home_context"]


def test_latest_complete_event_membership_drops_stale_record_keys_only_in_full(
    db_session, tmp_path
):
    game = _fixture(db_session, "apif:710")
    _event(db_session, game, 0, "home", 4, "Goal", "Normal Goal", 1)
    _event(db_session, game, 85, "home", 4, "Goal", "Penalty", 80)
    _stat(db_session, game, "goals_prevented", "away", 4, -0.8)
    db_session.flush()
    sibling_removed = KICKOFF + timedelta(hours=6)
    write_audit(
        tmp_path / AUDIT_FILE,
        [
            dict(
                provider_fixture_id="710",
                endpoint="events",
                outcome="ingested",
                captured_utc=sibling_removed.isoformat(),
                raw_sha256="f" * 64,
                detail=dict(record_keys=["event:0"], rejected=0),
            )
        ],
    )
    corpus = history.HistoryCorpus(db_session, absence_root=tmp_path)
    [before] = corpus.view(sibling_removed, extended_technical=True, metric_profile=FULL)
    [after] = corpus.view(
        sibling_removed + timedelta(seconds=1), extended_technical=True, metric_profile=FULL
    )
    [legacy] = corpus.view(sibling_removed + timedelta(seconds=1), extended_technical=True)
    assert before["home_events"]["penalties"] == legacy["home_events"]["penalties"] == 1
    assert after["home_events"]["penalties"] == 0
    assert after["technical_available_utc"] == sibling_removed
    names = model.earned_feature_names(extended=True, metric_profile=FULL)
    _, values = model._side_features(after, "away", extended=True, metric_profile=FULL)
    assert values[names.index("goals_prevented")] == -0.8
    assert [
        version["home_events"]["penalties"]
        for _, version in corpus.technical_revisions(after, metric_profile=FULL)
    ] == [1, 0]
