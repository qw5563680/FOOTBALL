"""Exercise the paired background model and historical attachment compatibility."""

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from test_t147_goal_pricing_daily import BATCH, CODE_SHA, CUT, KNOWN, RUN, UNSEEN_LEAGUE
from test_t147_goal_pricing_daily import _build as build_t142
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_train_output_t16 import training_db as training_db
from zucai.absences import batch_match_ids, make_apif_document
from zucai.predict.goal_pricing import daily, model, technical

CAPTURE = "2026-10-23T22:01:00+00:00"


def _build(database, inputs, absences):
    return daily.build_attachments(
        database,
        [BATCH],
        RUN,
        code_sha=CODE_SHA,
        formal_seconds=None,
        technical=inputs,
        measure=False,
        absences=absences,
    )[BATCH["batch_id"]]


@pytest.fixture
def injected_roster_counts(daily_database, monkeypatch):
    """Inject verified counts to test fitting separately from archive restoration."""
    inputs = technical.read_technical_inputs(daily_database)
    simulated = replace(inputs, rows={**inputs.rows, "match_injuries": 1000})
    load = daily.load_corpus

    def corpus_with_rosters(database, *, with_absences=False, new_teams=False):
        corpus = load(database, new_teams=new_teams)
        if with_absences:
            view = corpus.view

            def roster_view(cutoff, **kwargs):
                rows = view(cutoff, **kwargs)
                for row in rows[:12]:
                    for side in ("home", "away"):
                        row[f"{side}_absence"] = {
                            "listed": True,
                            "missing_n": 6 if row[f"{side}_goals"] == 0 else 1,
                            "available_utc": row["kickoff_utc"],
                        }
                    row["absence_roster_rows"] = sum(
                        row[f"{side}_absence"]["missing_n"] for side in ("home", "away")
                    )
                return rows

            corpus.view = roster_view
        return corpus

    monkeypatch.setattr(daily, "load_corpus", corpus_with_rosters)
    monkeypatch.setattr(daily, "read_technical_inputs", lambda _: simulated)
    return simulated


def _frozen_roster():
    features = {
        "identity_path": "index",
        "page": {"collected_utc": CAPTURE, "raw_sha256": "c" * 64, "raw_location": "offline"},
        "home": {"missing_n": {"value": 12}, "questionable_n": {"value": 0}},
        "away": {
            "missing_n": {"value": None, "missing_reason": "team_absent_from_capture"},
            "questionable_n": {"value": None},
        },
        "sides": {
            "home": {
                "status": "已列出",
                "records": [
                    dict(
                        match_id=KNOWN,
                        side="home",
                        player_id=str(i),
                        player_name=f"球员{i}",
                        injury_type="Missing Fixture",
                        reason="离线样本",
                        captured_utc=CAPTURE,
                    )
                    for i in range(1, 13)
                ],
            },
            "away": {"status": "页内有本场但未列出该队", "records": []},
        },
    }
    return make_apif_document(BATCH, RUN, {KNOWN: features}, generated_utc=CUT)


def test_no_usable_training_rosters_still_returns_baseline(daily_database):
    baseline = build_t142(daily_database)
    paired = _build(
        daily_database,
        technical.read_technical_inputs(daily_database),
        {BATCH["batch_id"]: _frozen_roster()},
    )
    assert paired["schema_version"] == 3
    assert paired["predictions"] == baseline["predictions"]
    assert paired["absence_variant"] == {
        "model_version": "t148-v1",
        "reason_code": "absence_training_empty",
        "status": "unavailable",
        "training_absence_rows": 0,
        "predictions": [],
    }
    assert daily.validate_attachment(baseline, BATCH, RUN) == baseline
    legacy = dict(baseline, schema_version=1)
    for field in ("technical_manifest_sha256", "technical_rows", "technical_training_matches"):
        del legacy[field]
    legacy["timings_seconds"] = {
        field: value
        for field, value in baseline["timings_seconds"].items()
        if field != "restore_technical"
    }
    assert daily.validate_attachment(legacy, BATCH, RUN) == legacy


def test_unreadable_training_receipts_leave_the_baseline_usable(daily_database, monkeypatch):
    baseline = build_t142(daily_database)
    load = daily.load_corpus

    def load_with_receipt_failure(database, *, with_absences=False, new_teams=False):
        if with_absences:
            raise OSError("离线名单凭证不可读")
        return load(database, new_teams=new_teams)

    monkeypatch.setattr(daily, "load_corpus", load_with_receipt_failure)
    paired = _build(daily_database, technical.read_technical_inputs(daily_database), {})
    assert paired["predictions"] == baseline["predictions"]
    assert paired["absence_variant"]["status"] == "unavailable"
    assert paired["absence_variant"]["reason_code"] == "absence_history_unavailable"
    assert paired["absence_variant"]["training_absence_rows"] is None


def test_absence_fit_failure_preserves_t142_with_one_strength_fit(
    daily_database, injected_roster_counts, monkeypatch
):
    baseline = build_t142(daily_database)
    strengths = model._fit_strength
    calls = []

    def fit_strength(*args):
        calls.append(1)
        return strengths(*args)

    def fail_absences(*args):
        raise ValueError("离线拟合故障")

    monkeypatch.setattr(model, "_fit_strength", fit_strength)
    monkeypatch.setattr(model, "_fit_absence", fail_absences)
    paired = _build(daily_database, injected_roster_counts, {})
    assert calls == [1]
    assert paired["predictions"] == baseline["predictions"]
    assert paired["absence_variant"]["reason_code"] == "absence_fit_failed"
    assert paired["absence_variant"]["training_absence_rows"] > 0
    assert paired["absence_variant"]["predictions"] == []


def test_v3_cli_recalculates_and_validates_same_batch_roster(
    daily_database, injected_roster_counts, tmp_path
):
    roster = _frozen_roster()
    paired = _build(daily_database, injected_roster_counts, {BATCH["batch_id"]: roster})
    assert paired["predictions"] == build_t142(daily_database)["predictions"]
    variant = paired["absence_variant"]
    assert variant["status"] == "complete"
    rows = {row["match_id"]: row for row in variant["predictions"]}
    assert rows[KNOWN]["absences"]["home"]["missing_n"] == 12
    assert rows[KNOWN]["absences"]["home"]["effective_missing_n"] == 10
    assert rows[KNOWN]["absences"]["home"]["captured_utc"] == CAPTURE
    assert rows[KNOWN]["absences"]["away"]["missing_n"] is None
    assert rows[UNSEEN_LEAGUE]["absences"] is None

    frozen = tmp_path / "absences.json"
    matches = tmp_path / "matches.json"
    reference = tmp_path / "reference.json"
    output = tmp_path / "computed.json"
    frozen.write_text(json.dumps(roster), encoding="utf-8")
    matches.write_text(json.dumps(sorted(batch_match_ids(BATCH))), encoding="utf-8")
    reference.write_text(json.dumps(paired, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert (
        daily.main(
            [
                "--db",
                str(daily_database),
                "--matches",
                str(matches),
                "--as-of",
                CUT,
                "--batch-id",
                BATCH["batch_id"],
                "--run-id",
                RUN,
                "--code-sha",
                CODE_SHA,
                "--absences",
                str(frozen),
                "--reference",
                str(reference),
                "--out",
                str(output),
            ]
        )
        == 0
    )
    assert output.read_bytes() == reference.read_bytes()

    for field, value in (
        ("source", "backfilled"),
        ("captured_utc", CUT),
        ("captured_utc", None),
        ("effective_missing_n", 12),
        ("expected_goals_delta", 9.9),
    ):
        changed = deepcopy(paired)
        target = next(
            row for row in changed["absence_variant"]["predictions"] if row["match_id"] == KNOWN
        )
        target["absences"]["home"][field] = value
        with pytest.raises(ValueError, match="附件结构或归属批次不符"):
            daily.validate_attachment(changed, BATCH, RUN)
