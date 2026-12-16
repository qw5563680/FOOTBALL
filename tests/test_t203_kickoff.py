"""Offline clocks on the real forecast, attachment and archive paths."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_digest_review_regressions import install
from test_stats_rows import LocalRelease
from test_t94_coverage import _catalog
from test_t147_goal_pricing_daily import CODE_SHA, CUT, FUTURE, KNOWN, RUN
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t148_goal_pricing_daily import _frozen_roster
from test_t148_goal_pricing_daily import injected_roster_counts as injected_roster_counts
from test_t149_goal_pricing_formal import _shell
from test_t164_version_parameters import selected_document
from test_train_output_t16 import training_db as training_db
from zucai import cloud_predict
from zucai.absences import make_apif_document, record_formal_usage, validate_apif_document
from zucai.digest_context import frozen_exclusions
from zucai.forecast_archive import _validate_formal_goal, verify_forecasts
from zucai.forecast_coverage import read_coverage
from zucai.forecast_kickoff import DURING, FREEZE, validate_kickoffs, withdraw
from zucai.formal_model import FormalModel
from zucai.predict.goal_pricing import daily, formal, technical
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)
from zucai.report.render import load_batch, write_report

START = datetime(2026, 11, 3, 14, tzinfo=UTC)
BEFORE = START - timedelta(seconds=1)
CALC = "计算结束时已开赛"
FREEZE_TEXT = "报告冻结时已开赛"


def _clocks(*times):
    return [stamp.isoformat() for stamp in (NOW - timedelta(seconds=1), NOW, *times)]


@pytest.mark.parametrize("model", ["goal", "previous", "dixon"])
@pytest.mark.parametrize("step", [0, 1, 2])
def test_only_started_match_is_withdrawn(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
    model,
    step,
):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    install(archive, _catalog("jc:t17-today"))
    prepare_remote(archive, (NOW - timedelta(minutes=2)).isoformat())
    pointer = {
        "goal": FormalModel("goal-pricing", "t142-v1"),
        "previous": FormalModel(
            "goal-pricing", "unknown", "goal_pricing_version_unavailable", "t142-v1"
        ),
        "dixon": FormalModel("dixon-coles", None),
    }[model]
    monkeypatch.setattr(cloud_predict, "load_formal_model", lambda **kwargs: pointer)
    monkeypatch.setattr(cloud_predict, "_now", lambda: pytest.fail("unexpected wall clock"))

    def run(key, times):
        result = cloud_predict.run(
            archive,
            params,
            key,
            production_state=tmp_path / key,
            technical_cache=release.root,
            offline_clock=_clocks(*times),
        )
        assert verify_forecasts(archive)["runs"][key] == result
        assert result["formal_model"] == ("dixon-coles" if model == "dixon" else "goal-pricing")
        if model == "previous":
            assert result["formal_fallback_reason"] == "goal_pricing_version_unavailable"
        else:
            assert "formal_fallback_reason" not in result
        coverage = read_coverage(archive, result)["jc"]["2026-11-03"][0]
        if key == "after":
            assert not coverage["formal"] and coverage["baseline"] is None
            assert coverage["reason"] == (CALC if step == 0 else FREEZE_TEXT)
        else:
            assert coverage["formal"]
        rows = {}
        for entry in result["forecasts"].values():
            directory = archive / entry["path"]
            batch = load_batch(directory / "forecast.json")
            assert batch["as_of_utc"] == NOW.isoformat()
            rows.update({r["match_id"]: r for r in batch["predictions"]})
            if key == "after" and "jc:t17-today" in batch["input"]["match_ids"]:
                evidence = frozen_exclusions(
                    [(None, entry["path"], batch)],
                    START,
                    kickoffs={"jc:t17-today": (START + timedelta(days=1)).isoformat()},
                )
                assert "赛程推迟" in evidence["jc:t17-today"]["reason"]
                assert entry["predicted"] == 0
                assert entry["reasons"][CALC if step == 0 else FREEZE_TEXT] == 1
                for path in ("report.csv", "report.md"):
                    assert (CALC if step == 0 else FREEZE_TEXT) in (directory / path).read_text()
                if model != "dixon":
                    doc = json.loads((directory / "goal_pricing.json").read_bytes())
                    for variant in (doc, doc["absence_variant"]):
                        for row in variant["predictions"]:
                            if row["match_id"] == "jc:t17-today":
                                assert row["reason_code"] == rows[row["match_id"]]["reason_code"]
                                assert row["score_matrix"] is None
                    roster = json.loads((directory / "absences.json").read_bytes())
                    assert not roster["matches"]["jc:t17-today"]["model_used"]
        if model == "dixon":
            assert result["leagues"]["英超"]["predicted"] == (2 if key == "control" else 1)
        return rows

    control = run("control", [BEFORE] * 3)
    actual = run("after", [BEFORE] * step + [START] * (3 - step))
    assert control.pop("jc:t17-today")["status"] == "predicted"
    late = actual.pop("jc:t17-today")
    assert late["reason"] == late["market_missing_reason"] == (CALC if step == 0 else FREEZE_TEXT)
    assert late["status"] == "excluded" and late["market_reference"] is None
    assert not any(
        late.get(k) for k in ("score_matrix", "half_full_time", "model_probabilities", "absences")
    )
    if model == "dixon":
        assert late["experimental_blend"]["status"] == "not_generated"
        assert "probabilities" not in late["experimental_blend"]
    assert actual == control


def test_no_clock_override_in_actions_or_reverse_time(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(ValueError, match="仅用于离线演练"):
        cloud_predict.run(tmp_path, None, "ci", offline_clock=_clocks(START, START, START))
    monkeypatch.delenv("GITHUB_ACTIONS")
    with pytest.raises(ValueError, match="时间"):
        cloud_predict.run(tmp_path, None, "offline", offline_clock=_clocks(START, BEFORE, START))


@pytest.mark.parametrize("code", [DURING, FREEZE])
def test_t148_frozen_roster_and_cli_reproduction(
    daily_database, injected_roster_counts, tmp_path, code
):
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    key = shell["batch_id"]
    roster = make_apif_document(shell, RUN, {}, generated_utc=CUT)
    roster["matches"][KNOWN] = _frozen_roster()["matches"][KNOWN]
    frozen, documents = formal.build_formal_batches(
        daily_database,
        [shell],
        RUN,
        technical=injected_roster_counts,
        code_sha=CODE_SHA,
        requested_version="t148-v1",
        absences={key: roster},
        generated_utc=CUT,
    )
    batch, doc = frozen[key], documents[key]
    roster = record_formal_usage(roster, batch)
    assert roster["matches"][KNOWN]["model_used"]
    run = dict(run_id=RUN, formal_model_version="t148-v1", database_sha256=doc["database_sha256"])
    when = datetime.fromisoformat(FUTURE)
    late = deepcopy(batch)
    late["generated_utc"] = FUTURE
    with pytest.raises(ValueError, match="已开赛"):
        _validate_formal_goal(doc, late, run)
    predicted = {r["match_id"] for r in batch["predictions"] if r["status"] == "predicted"}
    withdraw(batch, predicted, code, when, goal=doc, absences=roster)
    _validate_formal_goal(doc, batch, run)
    assert not roster["matches"][KNOWN]["model_used"]
    validate_apif_document(roster, batch, RUN)
    for group in (doc, doc["absence_variant"]):
        for row in group["predictions"]:
            if row["match_id"] in predicted:
                assert row["reason_code"] == code and row.get("absences") is None
                assert row["probabilities"] is row["score_matrix"] is row["half_share"] is None
    bad = deepcopy(roster)
    bad["matches"][KNOWN]["model_used"] = True
    with pytest.raises(ValueError):
        validate_apif_document(bad, batch, RUN)
    bad = deepcopy(doc)
    next(r for r in bad["absence_variant"]["predictions"] if r["match_id"] == KNOWN)[
        "reason_code"
    ] = "missing_identity"
    with pytest.raises(ValueError):
        _validate_formal_goal(bad, batch, run)
    for time in (CUT, (when + timedelta(seconds=1)).isoformat()):
        bad = deepcopy(batch)
        next(r for r in bad["predictions"] if r["match_id"] == KNOWN)["kickoff_utc"] = time
        with pytest.raises(ValueError, match="开球"):
            validate_kickoffs(bad)
    directory = tmp_path / "batch"
    write_report(batch, directory)
    (directory / "absences.json").write_text(json.dumps(roster))
    reference = directory / "goal_pricing.json"
    reference.write_text(json.dumps(doc))
    output = tmp_path / "recomputed.json"
    assert (
        daily.main(
            [
                "--database",
                str(daily_database),
                "--batch",
                str(directory),
                "--reference",
                str(reference),
                "--run-id",
                RUN,
                "--code-sha",
                CODE_SHA,
                "--out",
                str(output),
            ]
        )
        == 0
    )
    assert json.loads(output.read_bytes()) == doc


def test_two_successive_commit_rollbacks_do_not_retrain(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    archive, params = scheduled_archive
    clock = [NOW]
    monkeypatch.setattr(cloud_predict, "_now", lambda: clock[0])
    publish = cloud_predict.publish_forecasts
    calls = []
    attempts = iter((START, START + timedelta(hours=3), START + timedelta(hours=4)))

    def check(*args, before_commit):
        def enter():
            clock[0] = next(attempts)
            calls.append(verify_forecasts(archive)["runs"]["retry"]["leagues"]["英超"]["predicted"])
            before_commit()

        return publish(*args, before_commit=enter)

    original = cloud_predict._train_dixon_coles

    def once(*args, **kwargs):
        monkeypatch.setattr(
            cloud_predict, "_train_dixon_coles", lambda *args, **kwargs: pytest.fail("retrained")
        )
        return original(*args, **kwargs)

    monkeypatch.setattr(cloud_predict, "_train_dixon_coles", once)
    monkeypatch.setattr(cloud_predict, "publish_forecasts", check)
    result = cloud_predict.run(archive, params, "retry", production_state=tmp_path / "retry")
    assert calls == [2, 1, 0]
    assert verify_forecasts(archive)["runs"]["retry"] == result
    for entry in result["forecasts"].values():
        assert entry["predicted"] == 0 and entry["reasons"][FREEZE_TEXT] == 1


def test_full_model_rejects_stale_inputs_and_mistimed_freeze(daily_database, tmp_path):
    version = "t164-pre"
    path = tmp_path / f"goal_pricing_{version}.json"
    write_version_parameters(path, dict(selected_document(), model_version=version))
    config = read_version_parameters(version, path=path)
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    frozen, documents = formal.build_formal_batches(
        daily_database,
        [shell],
        RUN,
        technical=technical.read_technical_inputs(daily_database),
        code_sha=CODE_SHA,
        requested_version=version,
        version_parameters=dict(document=config.document, sha256=config.sha256),
        generated_utc=CUT,
        absences={},
    )
    batch = frozen[shell["batch_id"]]
    doc = documents[shell["batch_id"]]
    run = dict(run_id=RUN, formal_model_version=version, database_sha256=doc["database_sha256"])
    ids = {r["match_id"] for r in batch["predictions"] if r["status"] == "predicted"}
    assert KNOWN in ids
    withdraw(batch, ids, FREEZE, datetime.fromisoformat(FUTURE), goal=doc)
    _validate_formal_goal(doc, batch, run)
    for part in (doc, doc["absence_variant"]):
        row = next(r for r in part["predictions"] if r["match_id"] == KNOWN)
        assert row["t164_inputs"] is None and row["t164_fit"] is None
        row["t164_inputs"] = {}
        with pytest.raises(ValueError, match="不得保留"):
            _validate_formal_goal(doc, batch, run)
        row["t164_inputs"] = None
    del batch["kickoff_checks_utc"]
    with pytest.raises(ValueError, match="开球"):
        _validate_formal_goal(doc, batch, run)
