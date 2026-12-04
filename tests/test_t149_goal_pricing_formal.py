"""Project one shared goal-pricing calculation into the formal frozen report."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from hashlib import sha256

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from test_t147_goal_pricing_daily import (
    CODE_SHA,
    CUT,
    KNOWN,
    MISSING,
    NEW_TEAM,
    RUN,
    UNSEEN_LEAGUE,
)
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_train_output_t16 import training_db as training_db
from zucai.models import Odds
from zucai.predict.base import utc
from zucai.predict.goal_pricing import daily, formal, technical
from zucai.report.batch import predict_batch
from zucai.report.render import load_batch, write_report


def _shell(engine):
    with Session(engine) as session:
        result = predict_batch(
            session,
            model_files=[],
            as_of=utc(CUT),
            generated=utc(CUT),
            match_ids=[KNOWN, NEW_TEAM, MISSING, UNSEEN_LEAGUE],
            persist=False,
            allow_empty=True,
            include_market=False,
        )
    result["batch_id"] = f"{RUN}-2026-10-25"
    return result


def _build(database, shell, version="t142-v1"):
    projection, attachments = formal.build_formal_batches(
        database,
        [shell],
        RUN,
        technical=technical.read_technical_inputs(database),
        code_sha=CODE_SHA,
        requested_version=version,
    )
    return projection[shell["batch_id"]], attachments[shell["batch_id"]]


def test_new_formal_rows_share_model_provenance_and_probabilities(daily_database, tmp_path):
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    batch, attachment = _build(daily_database, shell)
    assert batch["formal_model"] == "goal-pricing" and batch["formal_model_version"] == "t142-v1"
    [model] = batch["models"]
    assert model["training_games"] == attachment["training_matches"]
    assert model["params_sha256"] == attachment["params_sha256"]
    assert model["training_database_sha256"] == attachment["database_sha256"]
    by_id = {row["match_id"]: row for row in attachment["predictions"]}
    rows = {row["match_id"]: row for row in batch["predictions"]}
    assert rows[KNOWN]["status"] == rows[NEW_TEAM]["status"] == "predicted"
    for key in (KNOWN, NEW_TEAM):
        row, underlying = rows[key], by_id[key]
        assert row["p2_label"] == "实验" and row["p2_ready"] is row["paper_eligible"] is False
        assert row["score_matrix"] == underlying["score_matrix"]
        assert row["model_probabilities"] == underlying["probabilities"]["had"]
        assert row["half_full_time"]["probabilities"] == underlying["probabilities"]["hafu"]
        assert row["model_training_matches"] == underlying["training_matches"]
        assert len(row["top_scores"]) == 5
        strengths = row["team_strengths"]
        assert strengths["method"] == "goal_pricing_relative_to_fitted_average"
        assert strengths["home_expected_goals"] == underlying["expected_home_goals"]
        assert strengths["away_expected_goals"] == underlying["expected_away_goals"]
    assert rows[NEW_TEAM]["team_strengths"]["away_default_strength"]
    for key, reason in (
        (MISSING, "missing_identity"),
        (UNSEEN_LEAGUE, "competition_not_in_training"),
    ):
        assert rows[key]["status"] == "excluded"
        assert rows[key]["reason_code"] == by_id[key]["reason_code"] == reason
        assert rows[key].get("model_probabilities") is None
    frozen = write_report(batch, tmp_path / "new-report")
    assert load_batch(frozen) == batch
    assert "进球定价由球队历史比分和技术统计拟合" in frozen.with_name("report.md").read_text()
    rows[KNOWN]["paper_eligible"] = True
    with pytest.raises(ValueError, match="纸面资格"):
        write_report(batch, tmp_path / "invalid-report")


def test_market_is_read_only_after_model_and_dropped_odds_do_not_change_forecast(daily_database):
    engine = create_engine(f"sqlite:///{daily_database}")
    with Session(engine) as session, session.begin():
        session.add_all(
            Odds(match_id=KNOWN, pool="had", selection=side, price=price, snapshot_utc=CUT)
            for side, price in zip("hda", (2.5, 3.1, 2.9), strict=True)
        )
    sql = []
    event.listen(engine, "before_cursor_execute", lambda _c, _u, text, *_: sql.append(text))
    shell = _shell(engine)
    batch, attachment = _build(daily_database, shell)
    assert not any("odds" in statement.lower() for statement in sql)
    with Session(engine) as session:
        formal.attach_formal_market(session, batch)
    engine.dispose()
    row = batch["predictions"][0]
    assert row["market"] == row["market_reference"]
    assert row["market"]["prices"] == {"h": 2.5, "d": 3.1, "a": 2.9}
    assert any("odds" in statement.lower() for statement in sql)
    assert "market" not in json.dumps(attachment) and row["ev"] is None

    without = daily_database.with_name("without-prices.db")
    shutil.copyfile(daily_database, without)
    with closing(sqlite3.connect(without)) as connection, connection:
        connection.execute("DROP TABLE odds")
        connection.execute("DROP TABLE closing_odds")
    no_prices, _ = _build(without, shell)
    engine = create_engine(f"sqlite:///{without}")
    with Session(engine) as session:
        formal.attach_formal_market(session, no_prices)
    engine.dispose()
    [original, stripped] = [document["predictions"][0] for document in (batch, no_prices)]
    for key in (
        "model_probabilities",
        "score_matrix",
        "top_scores",
        "half_full_time",
        "team_strengths",
    ):
        assert json.dumps(original[key]) == json.dumps(stripped[key])
    assert stripped["market"] is stripped["market_reference"] is None


def test_formal_exclusion_agrees_with_attachment(daily_database, tmp_path):
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    shell["predictions"][0]["reason"] = "当前场次状态不适用于赛前预测"
    engine.dispose()
    formal_batch, attachment = _build(daily_database, shell)
    predicted_row = formal_batch["predictions"][0]
    shared_row = next(row for row in attachment["predictions"] if row["match_id"] == KNOWN)
    assert predicted_row["status"] == "excluded"
    assert predicted_row["reason_code"] == shared_row["reason_code"] == "fixture_not_eligible"
    assert predicted_row.get("score_matrix") is shared_row["score_matrix"] is None
    path = write_report(formal_batch, tmp_path / "frozen-batch")
    reference = tmp_path / "goal_pricing.json"
    reference.write_bytes((json.dumps(attachment, ensure_ascii=False, indent=2) + "\n").encode())
    reproduced = tmp_path / "reproduced-goal-pricing.json"
    daily.main(
        [
            "--database",
            str(daily_database),
            "--batch",
            str(path),
            "--run-id",
            RUN,
            "--code-sha",
            CODE_SHA,
            "--reference",
            str(reference),
            "--out",
            str(reproduced),
        ]
    )
    assert reproduced.read_bytes() == reference.read_bytes()


def test_bounded_worker_contract_restores_local_inputs_and_reports_version_failure(
    technical_case, tmp_path
):
    frozen, manifest, release, _ = technical_case
    engine = create_engine(f"sqlite:///{frozen}")
    shell = _shell(engine)
    engine.dispose()
    staged = tmp_path / "worker"
    staged.mkdir()
    request = {
        "database": str(frozen),
        "technical_manifest": str(manifest),
        "restored_database": str(staged / "restored.db"),
        "database_sha256": sha256(frozen.read_bytes()).hexdigest(),
        "technical_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
        "batches": [shell],
        "run_id": RUN,
        "code_sha": CODE_SHA,
        "requested_version": "t142-v1",
        "shard_cache": str(release.root),
    }
    args = tmp_path / "request.json"
    args.write_text(json.dumps(request), encoding="utf-8")
    output = tmp_path / "worker-result.json"
    command = [sys.executable, "-m", "zucai.predict.goal_pricing.formal", "--request", str(args)]
    subprocess.run([*command, "--out", str(output)], check=True, timeout=30)
    result = json.loads(output.read_bytes())
    doc = result["goal_pricing_documents"][shell["batch_id"]]
    assert doc["technical_rows"]["match_stats"] == 4
    assert result["formal_batches"][shell["batch_id"]]["predictions"][0]["status"] == "predicted"
    if doc["schema_version"] == 3:
        assert doc["absence_variant"]["model_version"] == "t148-v1"
        assert set(result["absences_documents"]) == {shell["batch_id"]}
    else:
        assert doc["schema_version"] == 2
        assert result["absences_documents"] == {}
    request["requested_version"] = "unavailable-version"
    args.write_text(json.dumps(request), encoding="utf-8")
    unavailable = tmp_path / "worker-unavailable.json"
    subprocess.run([*command, "--out", str(unavailable)], check=True, timeout=30)
    assert json.loads(unavailable.read_bytes()) == {
        "reason_code": "goal_pricing_version_unavailable"
    }


def test_adapter_selects_the_requested_future_variant(daily_database, monkeypatch):
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    shared = daily.build_attachments

    def with_absence_variant(*args, absences, **kwargs):
        result = shared(*args, **kwargs)
        document = result[shell["batch_id"]]
        document["absence_variant"] = {
            "model_version": "t148-v1",
            "status": "complete",
            "predictions": [
                dict(row, absences={"home": {"missing_n": 1}, "away": {"missing_n": 2}})
                for row in document["predictions"]
            ],
        }
        return result

    monkeypatch.setattr(daily, "build_attachments", with_absence_variant)
    batch, attachment = _build(daily_database, shell, "t148-v1")
    assert batch["formal_model_version"] == "t148-v1"
    assert batch["predictions"][0]["absences"] == {
        "home": {"missing_n": 1},
        "away": {"missing_n": 2},
    }
    chosen = attachment["absence_variant"]["predictions"]
    assert batch["predictions"][0]["score_matrix"] == next(
        row["score_matrix"] for row in chosen if row["match_id"] == KNOWN
    )


def test_early_absences_use_the_same_catalogue_additions_as_background(monkeypatch):
    from zucai import absences
    from zucai.parlay import archive as parlay_archive

    def capture_views(database, batches, *, catalogue_scope):
        assert catalogue_scope is True
        assert database == "offline.db" and batches == [{"batch_id": "sample"}]
        return (
            {"sample": {"jc:1": {"legacy_status": "unknown"}, "jc:2": {"missing_n": 4}}},
            {"sample": {"jc:1": {"missing_n": 2}}},
        )

    def make_apif_document(batch, run_id, matches, *, generated_utc):
        assert batch["batch_id"] == "sample" and run_id == RUN and generated_utc.tzinfo
        return matches

    monkeypatch.setattr(parlay_archive, "capture_injury_views", capture_views, raising=False)
    monkeypatch.setattr(absences, "make_apif_document", make_apif_document)
    assert formal._capture_absences("offline.db", [{"batch_id": "sample"}], RUN) == {
        "sample": {"jc:1": {"missing_n": 2}, "jc:2": {"missing_n": 4}}
    }
