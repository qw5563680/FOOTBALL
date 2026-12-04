"""Old experiment inputs follow frozen choices, without consulting today's pointer."""
# ruff: noqa: F811

import json
from copy import deepcopy
from datetime import UTC, datetime

import pytest

from test_scoreboard_command import scoreboard_archive  # noqa: F401
from zucai.cloud_feeds import digest
from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.report.render import load_batch


def _entry(archive):
    manifest = json.loads((archive / "forecast_manifest.json").read_bytes())
    run_id, run = next(iter(manifest["runs"].items()))
    return run_id, next(iter(run["forecasts"].values())), manifest


def _shadow(archive, entry, run_id, *, status="complete", reason=None):
    batch = load_batch(archive / entry["path"] / "forecast.json")
    parent = deepcopy(batch)
    parent.update(formal_model=GOAL_PRICING, formal_model_version="t142-v1")
    parent["predictions"][0]["model_probabilities"] = dict(h=0.01, d=0.01, a=0.98)
    document = dict(
        schema_version=1,
        run_id=run_id,
        batch_id=batch["batch_id"],
        as_of_utc=batch["as_of_utc"],
        generated_utc=batch["generated_utc"],
        status=status,
        reason_code=reason,
        models=batch["models"] if status == "complete" else [],
        predictions=batch["predictions"] if status == "complete" else [],
    )
    path = entry["path"] + "/dixon_coles.json"
    (archive / path).write_text(json.dumps(document))
    entry = dict(entry, dixon_coles_path=path)
    return batch, parent, entry, path


def test_old_route_returns_exact_batch_and_forecast_rows(scoreboard_archive, monkeypatch):
    from zucai.frozen_models import load_frozen_batch, load_old_batch, load_old_forecasts
    from zucai.scoreboard.score import load_forecasts

    archive = scoreboard_archive
    run_id, entry, _ = _entry(archive)
    expected = load_batch(archive / entry["path"] / "forecast.json")
    monkeypatch.setattr("zucai.formal_model.load_formal_model", lambda **k: pytest.fail("pointer"))
    assert load_frozen_batch(archive, entry) == expected
    assert load_old_batch(archive, entry, run_id=run_id) == (expected, None)
    at = datetime(2026, 11, 5, tzinfo=UTC)
    assert load_old_forecasts(archive, at) == load_forecasts(archive, at)


def test_switched_route_projects_validated_old_rows_and_training_provenance(scoreboard_archive):
    from zucai.frozen_models import load_old_batch

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    old, parent, entry, path = _shadow(archive, entry, run_id)
    manifest["files"][path] = digest(archive / path)
    actual, reason = load_old_batch(
        archive, entry, run_id=run_id, formal_batch=parent, manifest=manifest
    )
    assert reason is None
    assert actual["predictions"] == old["predictions"]
    assert actual["models"] == old["models"]
    assert actual["formal_model"] == DIXON_COLES
    assert actual["validation_status"] == "league_gated"
    entries = manifest["runs"][run_id]["forecasts"]
    entries[next(iter(entries))] = entry
    assert load_old_batch(
        archive,
        entry["path"] + "/forecast.json",
        run_id=run_id,
        formal_batch=parent,
        manifest=manifest,
    ) == (actual, None)
    assert (
        parent["predictions"][0]["model_probabilities"]
        != actual["predictions"][0]["model_probabilities"]
    )


@pytest.mark.parametrize("reason", [None, "dixon_coles_failed", "dixon_coles_timeout"])
def test_missing_old_artifact_never_uses_new_probabilities(scoreboard_archive, reason):
    from zucai.frozen_models import load_old_batch

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    _, parent, registered, path = _shadow(
        archive, entry, run_id, status="unavailable", reason=reason or "dixon_coles_failed"
    )
    manifest["files"][path] = digest(archive / path)
    # An unregistered physical file is not evidence that the old model completed.
    selected = entry if reason is None else registered
    assert load_old_batch(
        archive, selected, run_id=run_id, formal_batch=parent, manifest=manifest
    ) == (None, reason or "dixon_coles_missing")


def test_registered_old_artifact_must_match_hash_and_parent(scoreboard_archive):
    from zucai.frozen_models import load_old_batch

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    _, parent, entry, path = _shadow(archive, entry, run_id)
    manifest["files"][path] = "0" * 64
    with pytest.raises(ValueError, match="SHA256"):
        load_old_batch(archive, entry, run_id=run_id, formal_batch=parent, manifest=manifest)
    manifest["files"][path] = digest(archive / path)
    with pytest.raises(ValueError, match="批次"):
        load_old_batch(archive, entry, run_id="wrong", formal_batch=parent, manifest=manifest)


def _confirm(entry, path, sha, stamp):
    return dict(
        entry,
        dixon_coles_published_utc=stamp,
        dixon_coles_publication_evidence=dict(
            method="post_push_confirmation",
            commit="a" * 40,
            ref="refs/remotes/origin/data/football-feeds",
            candidate_path=path,
            candidate_sha256=sha,
            published_utc=stamp,
        ),
    )


@pytest.mark.parametrize("status", ["complete", "unavailable"])
def test_strict_old_input_requires_its_own_receipt_even_when_unavailable(
    scoreboard_archive, status
):
    from zucai.frozen_models import load_old_batch

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    _, parent, entry, path = _shadow(
        archive,
        entry,
        run_id,
        status=status,
        reason=None if status == "complete" else "dixon_coles_failed",
    )
    manifest["files"][path] = digest(archive / path)
    assert load_old_batch(
        archive,
        entry,
        run_id=run_id,
        formal_batch=parent,
        manifest=manifest,
        require_publication=True,
    ) == (None, "dixon_coles_publication_failed")
    confirmed = _confirm(entry, path, manifest["files"][path], parent["generated_utc"])
    old, reason = load_old_batch(
        archive,
        confirmed,
        run_id=run_id,
        formal_batch=parent,
        manifest=manifest,
        require_publication=True,
    )
    assert (old is not None, reason) == (
        status == "complete",
        None if status == "complete" else "dixon_coles_failed",
    )


def test_old_scoring_rows_use_shadow_hash_and_publication_clock(scoreboard_archive, monkeypatch):
    from zucai import frozen_models

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    old, parent, attached, path = _shadow(archive, entry, run_id)
    manifest["files"][path] = digest(archive / path)
    receipt_clock = "2026-11-01T10:01:00+00:00"
    confirmed = _confirm(attached, path, manifest["files"][path], receipt_clock)
    forecasts = manifest["runs"][run_id]["forecasts"]
    day = next(iter(forecasts))
    forecasts[day] = confirmed
    original_loader = frozen_models.load_frozen_batch
    monkeypatch.setattr(frozen_models, "verify_forecasts", lambda archive: manifest)
    monkeypatch.setattr(
        frozen_models,
        "load_frozen_batch",
        lambda archive, forecast: (
            parent if forecast["path"] == entry["path"] else original_loader(archive, forecast)
        ),
    )
    rows = frozen_models.load_old_forecasts(
        archive, datetime(2026, 11, 5, tzinfo=UTC), publications={}
    )
    legacy = [row for row in rows if row["forecast_path"] == path]
    assert len(legacy) == len(old["predictions"])
    assert legacy[0]["model_probabilities"] == old["predictions"][0]["model_probabilities"]
    assert legacy[0]["forecast_sha256"] == manifest["files"][path]
    assert legacy[0]["published_utc"] == receipt_clock
    forecasts[day] = attached
    audit = []
    rows = frozen_models.load_old_forecasts(
        archive, datetime(2026, 11, 5, tzinfo=UTC), publications={}, audit=audit
    )
    assert not any(row["batch_id"] == parent["batch_id"] for row in rows)
    assert audit == [
        dict(
            batch_id=parent["batch_id"],
            forecast_path=entry["path"] + "/forecast.json",
            reason="dixon_coles_publication_failed",
        )
    ]


def test_missing_legacy_batches_freeze_identity_only_without_compute(tmp_path, monkeypatch):
    from zucai import experimental_archive
    from zucai.predict.experiments.global_rating_contract import RATING_NAME, RATING_VERSION

    captured = {}
    parent = dict(
        batch_id="new-formal",
        input={"kickoff_date_beijing": "2026-12-05"},
        mode="prematch",
        predictions=[
            dict(
                match_id="jc:unavailable",
                source="jc",
                league="英超",
                home="A",
                away="B",
                kickoff_utc="2026-12-05T12:00:00Z",
                model_name=GOAL_PRICING,
                model_version="t142-v1",
                status="predicted",
                model_probabilities=dict(h=0.9, d=0.05, a=0.05),
            )
        ],
    )
    run = dict(
        run_id="new-run",
        training_cutoff_utc="2026-12-04T12:00:00Z",
        global_rating_version=RATING_VERSION,
    )

    def attach(archive, docs, run_id, **kwargs):
        captured.update(docs)
        return docs

    monkeypatch.setattr(experimental_archive, "attach_experiments", attach)
    monkeypatch.setattr(experimental_archive, "compute", lambda *a, **k: pytest.fail("compute"))

    def now():
        return datetime(2026, 12, 4, 13, tzinfo=UTC)

    for freeze in (experimental_archive.freeze_unavailable, experimental_archive.freeze_parallel):
        args = (
            (tmp_path, [], run)
            if freeze is experimental_archive.freeze_unavailable
            else (tmp_path, tmp_path / "absent.db", {}, [], run)
        )
        kwargs = {"reason": "optional_deadline"} if freeze.__name__ == "freeze_unavailable" else {}
        freeze(
            *args,
            **kwargs,
            clock=now,
            unavailable_batches=[(parent, "dixon_coles_missing")],
        )
        rows = captured["2026-12-05"]["predictions"]
        assert {r["model_name"] for r in rows} == {"dc-sot-v1", "dc-xg-v1", RATING_NAME}
        assert all(r["fallback_reason"] == "dixon_coles_missing" for r in rows)
        assert all(r["model_probabilities"] is r["features"] is None for r in rows)
        assert all("formal_model_version" not in r for r in rows)


def test_mixed_freeze_computes_only_verified_old_targets(tmp_path, monkeypatch):
    from zucai import experimental_archive
    from zucai.db import get_engine, init_db
    from zucai.predict.experiments.global_rating_contract import RATING_VERSION
    from zucai.predict.experiments.parallel import unavailable

    cutoff = "2026-12-04T12:00:00Z"
    identity = dict(
        match_id="jc:old",
        source="jc",
        league="英超",
        home="A",
        away="B",
        kickoff_utc="2026-12-05T12:00:00Z",
    )
    old = dict(
        batch_id="verified-old",
        input={"kickoff_date_beijing": "2026-12-05"},
        mode="prematch",
        as_of_utc=cutoff,
        models=[dict(model_version="old-fit", model_as_of_utc=cutoff)],
        predictions=[
            dict(identity, model_name=DIXON_COLES, model_version="old-fit", status="predicted")
        ],
    )
    parent = dict(
        old,
        batch_id="new-formal",
        input={"kickoff_date_beijing": "2026-12-06"},
        predictions=[
            dict(
                identity,
                match_id="jc:new",
                kickoff_utc="2026-12-06T12:00:00Z",
                model_name=GOAL_PRICING,
            )
        ],
    )
    run = dict(run_id="mixed", training_cutoff_utc=cutoff, global_rating_version=RATING_VERSION)
    database = tmp_path / "seed.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    captured, calls = {}, []

    def compute(session, targets, *, cutoff):
        calls.append(targets)
        assert targets == [identity]
        return unavailable(targets, cutoff, "test_old"), []

    def rating(database, targets, cutoff):
        assert len(targets) == 1 and targets[0]["formal_model_version"] == "old-fit"
        assert targets[0]["formal_model_cutoff_utc"] == cutoff
        return unavailable([], cutoff, "test_old", rating_targets=targets), []

    monkeypatch.setattr(experimental_archive, "compute", compute)
    monkeypatch.setattr(experimental_archive, "_rating_rows", rating)
    monkeypatch.setattr(experimental_archive, "upload_verified", lambda *a: {})
    monkeypatch.setattr(experimental_archive, "upload_checksums", lambda *a: {})
    monkeypatch.setattr(
        experimental_archive,
        "attach_experiments",
        lambda archive, docs, run_id, **kwargs: captured.update(docs),
    )
    experimental_archive.freeze_parallel(
        tmp_path,
        database,
        {},
        [old],
        run,
        clock=lambda: datetime(2026, 12, 4, 13, tzinfo=UTC),
        release_factory=object,
        unavailable_batches=[(parent, "dixon_coles_timeout")],
    )
    assert len(calls) == 1
    assert {r["fallback_reason"] for r in captured["2026-12-05"]["predictions"]} == {"test_old"}
    assert {r["fallback_reason"] for r in captured["2026-12-06"]["predictions"]} == {
        "dixon_coles_timeout"
    }


def test_experiment_reader_retains_safe_missing_rows_and_rejects_new_probabilities(
    scoreboard_archive, monkeypatch
):
    from zucai.predict.experiments.global_rating_contract import RATING_VERSION
    from zucai.predict.experiments.parallel import unavailable
    from zucai.scoreboard import experimental

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    _, parent, _, _ = _shadow(archive, entry, run_id)
    # No registered old attachment: parent rows establish identities only.
    missing = unavailable(
        parent["predictions"],
        parent["as_of_utc"],
        "dixon_coles_missing",
        rating_targets=parent["predictions"],
    )
    doc = dict(
        schema_version=1,
        availability_mode="strict",
        mode="prematch",
        batch_id=parent["batch_id"],
        as_of_utc=parent["as_of_utc"],
        generated_utc=parent["generated_utc"],
        predictions=missing,
    )
    path = entry["path"] + "/experimental.json"
    (archive / path).write_text(json.dumps(doc))
    manifest["files"][path] = digest(archive / path)
    entry["experimental_path"] = path
    run = dict(
        run_id=run_id, training_cutoff_utc=parent["as_of_utc"], global_rating_version=RATING_VERSION
    )
    # The lightweight probe of the frozen model must see the same recorded
    # choice as the validated fixture returned by load_frozen_batch.
    (archive / entry["path"] / "forecast.json").write_text(json.dumps(parent))
    monkeypatch.setattr(experimental, "load_frozen_batch", lambda *a: parent)
    audit = []
    rows = experimental._load_experiment_file(
        archive, manifest, entry, datetime(2026, 11, 5, tzinfo=UTC), {}, run, audit
    )
    assert len(rows) == len(missing) and audit == []
    assert all(row["fallback_reason"] == "dixon_coles_missing" for row in rows)
    doc["predictions"][0].update(
        status="predicted", fallback_reason=None, model_probabilities=dict(h=0.9, d=0.05, a=0.05)
    )
    (archive / path).write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="旧模型缺失"):
        experimental._load_experiment_file(
            archive, manifest, entry, datetime(2026, 11, 5, tzinfo=UTC), {}, run, []
        )


def test_new_formal_scores_cannot_enter_old_experiment_pairs():
    from test_experimental_scoreboard import scores
    from zucai.scoreboard.experimental import summarize_experiments

    rows, _, experiments, production, audit = scores()
    new_scores = [dict(row, model_name=GOAL_PRICING) for row in production]
    summary = summarize_experiments(
        experiments,
        [],
        new_scores,
        audit["active_keys"],
        datetime(2026, 11, 2, tzinfo=UTC),
        activated=rows[0]["as_of_utc"],
    )
    assert all(group["production_n"] == group["common_n"] == 0 for group in summary["groups"])


def test_rating_validation_uses_old_attachment_training_cutoff(scoreboard_archive, monkeypatch):
    from zucai.predict.experiments.global_rating_contract import RATING_NAME, RATING_VERSION
    from zucai.predict.experiments.parallel import unavailable
    from zucai.scoreboard import experimental

    archive = scoreboard_archive
    run_id, entry, manifest = _entry(archive)
    old, parent, entry, old_path = _shadow(archive, entry, run_id)
    cutoff = old["as_of_utc"]
    legacy_doc = json.loads((archive / old_path).read_bytes())
    legacy_doc["models"][0]["model_as_of_utc"] = cutoff
    (archive / old_path).write_text(json.dumps(legacy_doc))
    manifest["files"][old_path] = digest(archive / old_path)
    entry = _confirm(entry, old_path, manifest["files"][old_path], parent["generated_utc"])
    parent["models"] = [
        dict(
            model_name=GOAL_PRICING, model_version="new-fit", model_as_of_utc="2026-10-01T00:00:00Z"
        )
    ]
    (rating,) = unavailable([], cutoff, "test", rating_targets=[old["predictions"][0]])
    rating.update(
        status="predicted", fallback_reason=None, model_probabilities=dict(h=0.6, d=0.25, a=0.15)
    )
    path = entry["path"] + "/experimental.json"
    doc = dict(
        schema_version=1,
        availability_mode="strict",
        mode="prematch",
        batch_id=parent["batch_id"],
        as_of_utc=cutoff,
        generated_utc=parent["generated_utc"],
        predictions=[rating],
    )
    (archive / path).write_text(json.dumps(doc))
    manifest["files"][path] = digest(archive / path)
    entry["experimental_path"] = path
    run = dict(run_id=run_id, training_cutoff_utc=cutoff, global_rating_version=RATING_VERSION)
    # The lightweight probe of the frozen model must see the same recorded
    # choice as the validated fixture returned by load_frozen_batch.
    (archive / entry["path"] / "forecast.json").write_text(json.dumps(parent))
    monkeypatch.setattr(experimental, "load_frozen_batch", lambda *a: parent)
    audit = []
    rows = experimental._load_experiment_file(
        archive,
        manifest,
        entry,
        datetime(2026, 11, 5, tzinfo=UTC),
        {path: {"published_utc": parent["generated_utc"]}},
        run,
        audit,
    )
    assert audit == []
    assert [(row["model_name"], row["status"]) for row in rows] == [(RATING_NAME, "predicted")]
