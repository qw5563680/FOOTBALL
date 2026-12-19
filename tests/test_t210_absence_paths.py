"""Shared fixture clock and offline daily/replay diagnostics."""

from datetime import timedelta

import pytest

from test_injuries_storage import CAPTURE, KICKOFF, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t112_injury_features import change
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t181_injuries import _prepare_direct
from test_t184_full_history import _jc_target
from test_t185_health_check import _run
from test_train_output_t16 import training_db as training_db
from zucai.models import Match
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, health_check, history, t164_model
from zucai.predict.goal_pricing.t164_players import PlayerHistory


def test_two_hour_offset_uses_same_page_and_players_as_daily(injury_database):
    db = injury_database
    _jc_target(db)
    _prepare_direct(db)
    change(
        db,
        Match,
        "jc:duplicate",
        kickoff_utc=(utc(KICKOFF) + timedelta(hours=2)).isoformat(),
        counterpart_id="apif:100",
    )
    ingest(db)
    _seal(db)
    at = utc(CAPTURE) + timedelta(minutes=1)
    key = "jc:duplicate"
    batch = dict(batch_id="test", as_of_utc=at.isoformat(), predictions=[{"match_id": key}])
    [document] = formal._capture_absences(
        db, [batch], "20240909", generated_utc=at.isoformat(), allow_at_cutoff=True
    ).values()
    frozen = document["matches"][key]
    assert frozen["identity_path"] == "direct"
    corpus = history.load_corpus(db, with_absences=True)
    target = corpus.fixture(key)
    original = corpus._absences.cells(target, at, mode="cutoff")
    assert original["home_absence"]["reason"] == "fixture_identity_missing"
    archive = PlayerHistory.read(db, full_metrics=True)._absences
    ids, cells = archive.players(target, at)
    assert ids == ((10, 12), (20,))
    assert cells == corpus._absences.full.cells(target, at, mode="cutoff")
    assert not archive.identity_receipt(target, at)["read_time"]
    assert (
        archive.cells(target, at, mode="training")["home_absence"]["reason"]
        == "fixture_identity_missing"
    )
    assert archive.training_players(target, at)[0] == (None, None)
    for side, players in zip(("home", "away"), ids, strict=True):
        cell = cells[f"{side}_absence"]
        assert cell["provider_fixture_id"] == "100"
        assert cell["missing_n"] == frozen[side]["missing_n"] == len(players)
        assert cell["raw_sha256"] == frozen["page"]["raw_sha256"]
        assert cell["captured_utc"] == utc(frozen["page"]["collected_utc"])
        assert players == tuple(
            sorted(
                int(row["player_id"])
                for row in frozen[side]["records"]
                if row["status"] == "确定缺阵"
            )
        )
    assert archive.players(target, utc(CAPTURE))[0] == (None, None)
    assert corpus._absences.cells(target, at, mode="cutoff") == original


@pytest.mark.parametrize(
    "reason,category",
    [
        ("read_time_team_identity_missing", "frozen_incomplete"),
        ("rows_restore_failed", "frozen_incomplete"),
        ("fixture_identity_missing", "reader_difference"),
        (None, "reader_difference"),
    ],
)
def test_path_reason_requires_frozen_evidence(
    daily_database, tmp_path, monkeypatch, reason, category
):
    original = health_check._read_batch
    predict = t164_model.CandidateFold.predict

    def read(directory):
        batch, _ = original(directory)
        if not reason:
            return batch, None
        return batch, {
            r["match_id"]: {"home": {"reason_code": reason}} for r in batch["predictions"]
        }

    def with_recovered_list(self, trial, targets, **options):
        rows = predict(self, trial, targets, **options)
        if "use_absences" not in options:  # Replay call, after daily predictions.
            row = rows[0]
            row["t164_inputs"]["absence"]["home"].update(known=True, missing_n=2)
            pool = next(v for v in row["probabilities"].values() if v)
            pool[next(iter(pool))] += 0.01
        return rows

    monkeypatch.setattr(health_check, "_read_batch", read)
    monkeypatch.setattr(t164_model.CandidateFold, "predict", with_recovered_list)
    paths = _run(daily_database, tmp_path, paths=True)["paths"]
    [difference] = [r for r in paths["matches"] if r["max_difference"] > 1e-9]
    assert difference["category"] == category
    assert paths["categories"][category] == paths["over_tolerance"] == 1
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    if category == "frozen_incomplete":
        assert difference["frozen_reasons"] == {"home": reason}
        assert "冻结时数据不全、后来补上" in report and reason in report
    else:
        assert "读法不同 1 场" in report


@pytest.mark.parametrize("other_difference", [True, False])
def test_compare_effective_counts_keeps_raw_note(
    daily_database, tmp_path, monkeypatch, other_difference
):
    predict = t164_model.CandidateFold.predict
    evidence = []

    def capped(self, trial, targets, **options):
        rows = predict(self, trial, targets, **options)
        row = rows[0]
        daily = "use_absences" in options
        raw = 11 if daily else 10
        targets[0]["away_absence"].update(missing_n=raw, listed=True)
        inputs = row["t164_inputs"]
        inputs["absence"]["away"].update(known=True, missing_n=10)
        cell = inputs["personnel"]["away"]["absence_evidence"]
        cell["missing_n"] = raw
        evidence.append(cell)
        if daily and other_difference:
            pool = next(v for v in row["probabilities"].values() if v)
            pool[next(iter(pool))] += 0.01
            inputs["form"]["home"]["league"] = "different"
        return rows

    monkeypatch.setattr(t164_model.CandidateFold, "predict", capped)
    paths = _run(daily_database, tmp_path, paths=True)["paths"]
    first = paths["matches"][0]
    assert paths["over_tolerance"] == int(other_difference)
    assert first["different_fields"] == (["form.home.league"] if other_difference else [])
    assert first["category"] == ("other" if other_difference else None)
    assert first["capped_counts"] == {"away": 11}
    assert [cell["missing_n"] for cell in evidence] == [11, 11, 10]
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert f"人数超过 10：{first['match_id']} 客队，原数 11" in report
