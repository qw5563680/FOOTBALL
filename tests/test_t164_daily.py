"""Full daily inference from checked-in synthetic training and technical fixtures."""
# ruff: noqa: F401, F811

import json
from datetime import timedelta

import numpy as np
import pytest
from sqlalchemy import create_engine

from test_t147_goal_pricing_daily import CODE_SHA, CUT, KNOWN, RUN, daily_database, technical_case
from test_t149_goal_pricing_formal import _shell
from test_t164_version_parameters import selected_document
from test_train_output_t16 import training_db
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, t164_daily, technical
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_context import DailySchedule, prepare_fold
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)


@pytest.mark.parametrize("version", ["t164-pre", "t164-v2", "t164-v3"])
def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs(
    daily_database, tmp_path, version
):
    params = dict(selected_document(), model_version=version)
    if version != "t164-pre":
        params["metric_profile"] = FULL_METRIC_PROFILE
    if version == "t164-v3":
        params["selected_configuration"].update(personnel_mode="expected", use_absence_counts=False)
    path = tmp_path / f"goal_pricing_{version}.json"
    write_version_parameters(path, params)
    config = read_version_parameters(version, path=path)
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    envelope = dict(document=config.document, sha256=config.sha256)
    batches, docs = formal.build_formal_batches(
        daily_database,
        [shell],
        RUN,
        technical=technical.read_technical_inputs(daily_database),
        code_sha=CODE_SHA,
        requested_version=version,
        version_parameters=envelope,
        generated_utc=utc(CUT),
        absences={},
    )
    batch, doc = batches[shell["batch_id"]], docs[shell["batch_id"]]
    assert doc["schema_version"] == 4 and doc["params_sha256"] == config.sha256
    assert doc["version_parameters"] == params
    assert batch.get("metric_profile") == params.get("metric_profile")
    row = next(row for row in batch["predictions"] if row["match_id"] == KNOWN)
    fields = {"form", "motivation", "personnel"}
    if version != "t164-pre":
        fields.update(("absence", "coach", "neutral_venue"))
    assert row["status"] == "predicted" and row["t164_inputs"].keys() == fields
    assert row["model_version"] == version
    if version == "t164-v3":
        slot = row["t164_inputs"]["personnel"]["home"]["expected_lineup"]
        assert slot["source"] == "unavailable" and slot["reason"] == "看得清的场不足"
        receipt = doc["expected_lineup_models"]
        assert len(receipt["fields"]) == 20
        assert len(receipt["months"][slot["month"]]["groups"]) == 4
    for values in next(
        row for row in doc["absence_variant"]["predictions"] if row["match_id"] == KNOWN
    )["probabilities"].values():
        if values is not None:
            assert abs(sum(values.values()) - 1) <= 1e-9
    original = t164_daily.prepare_fold
    rebuilt = []

    def capture(*args, **kwargs):
        context = original(*args, **kwargs)
        profile = config.metric_profile
        assert context.technical.earned_at(CUT).metric_profile == profile
        assert context.personnel.players.full_metrics == (profile == FULL_METRIC_PROFILE)
        predict = context.fold.predict

        def observe(trial, targets, **flags):
            values = predict(trial, targets, **flags)
            if flags.get("use_absences"):
                rebuilt.extend(zip(targets, values, strict=True))
            return values

        context.fold.predict = observe
        return context

    from unittest.mock import patch

    with patch.object(t164_daily, "prepare_fold", capture):
        repeat = t164_daily.build_attachments(
            daily_database,
            [shell],
            RUN,
            code_sha=CODE_SHA,
            formal_seconds=None,
            technical=technical.read_technical_inputs(daily_database),
            requested_version=version,
            version_parameters=envelope,
            measure=False,
            generated_utc=utc(CUT),
            absences={},
        )[shell["batch_id"]]
    predicted = {row["match_id"]: row for row in repeat["absence_variant"]["predictions"]}
    assert rebuilt
    if version == "t164-v3":
        from zucai.predict.goal_pricing.history import load_corpus
        from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
        from zucai.predict.goal_pricing.t164_model import Trial
        from zucai.predict.goal_pricing.t164_replay import Replay

        corpus = load_corpus(daily_database, with_absences=True)
        worker = Replay(
            corpus,
            daily_database,
            MotivationSchedule(corpus._fixtures, {}, full_profile=True),
            {},
            None,
            metric_profile=FULL_METRIC_PROFILE,
        )
        context = worker._new_fold(utc(CUT), config.parameters)
        targets = context.targets([corpus.fixture(row["match_id"]) for row, _ in rebuilt])
        for enabled, group in ((True, repeat["absence_variant"]), (False, repeat)):
            daily_rows = {r["match_id"]: r for r in group["predictions"]}
            values = context.fold.predict(Trial(**config.trial), targets, use_absences=enabled)
            for target, replayed in zip(targets, values, strict=True):
                stored = daily_rows[target["match_id"]]
                assert stored["t164_inputs"]["personnel"] == replayed["t164_inputs"]["personnel"]
                np.testing.assert_allclose(
                    stored["score_matrix"], replayed["score_matrix"], atol=1e-9, rtol=0
                )
        assert repeat["expected_lineup_models"] == context.personnel.expected.receipts()
    for target, forecast in rebuilt:
        np.testing.assert_allclose(
            predicted[target["match_id"]]["score_matrix"], forecast["score_matrix"], atol=1e-9
        )
    assert "market" not in json.dumps(doc) and "odds" not in json.dumps(doc)


def test_daily_schedule_snapshots_next_fixture_without_changing_historical_rules():
    from test_t157_model import _row

    first, second = _row(25), _row(26)
    second["home_id"] = first["home_id"]
    # The current snapshot includes these actual future identities even without round proofs.
    cutoff = first["kickoff_utc"] - timedelta(hours=1)
    schedule = DailySchedule([first, second], {}, {}, cutoff=cutoff)
    current = schedule.next_match(first, "home", cutoff)
    assert current is not None and current["proof"] == "frozen_daily_schedule"
    assert (
        schedule._proof(schedule._fixtures[-1], cutoff - timedelta(days=1))
        != "frozen_daily_schedule"
    )
