"""Carry the fitted sample's exclusions through frozen records to the daily header."""

import json
from datetime import timedelta
from hashlib import sha256

import pytest

from test_cloud_predict import NOW as FIT_NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_daily_digest import NOW as DIGEST_NOW
from test_daily_digest import add_forecasts, snapshot
from test_daily_digest import digest_archive as digest_archive
from zucai import cloud_predict
from zucai.daily_digest import generate
from zucai.forecast_archive import verify_forecasts

FIELD = "placeholder_overlap_exclusions"
ALERT = "占位球队比赛暂未用于训练"


def exclusion(fixture, kickoff, league="瑞超"):
    return {
        "match_id": f"apif:{fixture}",
        "league": league,
        "source": "apif",
        "kickoff_utc": kickoff.isoformat(),
        "placeholder_teams": ["apif:team:376"],
        "home_goals": 0,
        "away_goals": 2,
        "overlaps": [{"match_id": "fd:known", "source": "fd", "home_goals": 1, "away_goals": 0}],
    }


def test_run_preserves_training_exclusions_in_primary_and_candidate_records(
    scheduled_archive, monkeypatch
):
    archive, params = scheduled_archive
    evidence = [exclusion(1649505, FIT_NOW - timedelta(days=2))]
    original_train = cloud_predict.train

    def trainer(**kwargs):
        return {**original_train(**kwargs), FIELD: evidence}

    monkeypatch.setattr(cloud_predict, "train", trainer)
    monkeypatch.setattr(cloud_predict, "_now", lambda: FIT_NOW)
    cloud_predict.run(archive, params, "t111-test")
    manifest = verify_forecasts(archive)["runs"]["t111-test"]
    for result in (manifest["leagues"]["英超"], manifest["source_versions"]["leagues"]["英超"]):
        assert result[FIELD] == evidence
        training = json.loads((archive / result["training_json_path"]).read_bytes())
        assert training[FIELD] == evidence


@pytest.mark.parametrize("number", [0, 1, 20])
def test_header_reports_only_recent_matches_and_keeps_training_failure(
    digest_archive, tmp_path, number
):
    run_id = "digest-t111"
    add_forecasts(
        digest_archive,
        tmp_path / "stage-t111",
        run_id,
        "2026-11-03T09:50:00+00:00",
        failed={"欧战": "对阵不连通"},
    )
    manifest_path = digest_archive / "forecast_manifest.json"
    document = json.loads(manifest_path.read_bytes())
    result = document["runs"][run_id]["leagues"]["测试联赛"]
    oldest = DIGEST_NOW - timedelta(days=14)
    result[FIELD] = [
        exclusion(100 + i, oldest + timedelta(minutes=i), "挪超" if i else "瑞超")
        for i in range(number)
    ]
    result[FIELD].append(exclusion(999, oldest - timedelta(seconds=1)))
    training_path = result["training_json_path"]
    (digest_archive / training_path).write_text(json.dumps({FIELD: result[FIELD]}))
    latest_path = "models/latest.json"
    latest = json.loads((digest_archive / latest_path).read_bytes())
    latest["models"]["测试联赛"] = result
    (digest_archive / latest_path).write_text(json.dumps(latest))
    for path in (training_path, latest_path):
        document["files"][path] = sha256((digest_archive / path).read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    original = snapshot(digest_archive)

    render = generate(digest_archive, tmp_path / "daily", now=DIGEST_NOW, run_id=run_id).read_text()
    header = render.split("## ", 1)[0].splitlines()
    warnings = [line for line in header if ALERT in line]
    assert "模型训练失败：欧战（对阵不连通）" in header
    assert len(warnings) == bool(number)
    if number:
        warning = warnings[0]
        assert f"测试联赛 {number} 场" in warning and "瑞超 1" in warning
        assert "apif:100" in warning and "apif:999" not in warning
        assert warning.count("apif:") == min(number, 5)
        assert warning.endswith("明细见训练记录。")
        if number > 5:
            assert "挪超 19" in warning and "等 20 场" in warning
    assert snapshot(digest_archive) == original


def test_header_uses_the_current_visible_run_and_labels_source_candidates():
    from zucai import digest_views

    evidence = [exclusion(1649505, DIGEST_NOW - timedelta(days=2))]
    run = {
        "generated_utc": DIGEST_NOW.isoformat(),
        "leagues": {},
        "source_versions": {"leagues": {"英超": {FIELD: evidence}}},
    }
    assert digest_views.training_placeholder_lines(run, DIGEST_NOW) == [
        "占位球队比赛暂未用于训练：英超新来源候选 1 场（瑞超 1；apif:1649505），明细见训练记录。"
    ]
    assert not digest_views.training_placeholder_lines(run, DIGEST_NOW - timedelta(seconds=1))
