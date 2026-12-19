"""Prior-model attachments have their own post-official clocks and remain diagnostics."""

import json
import shutil
from datetime import timedelta

import pytest

from forecast_publication_support import confirm_fixture
from test_t144_weekly_scorecard import _promote_goal_fixture
from test_t149_model_archive import DAYS, PUBLISHED, RUN, _stage_goal_run
from zucai import cloud_predict, forecast_archive, previous_goal_pricing
from zucai.forecast_publication import publication_times
from zucai.report.render import load_batch, write_report
from zucai.scoreboard import weekly


@pytest.fixture
def previous_archive(tmp_path):
    stage, run, _ = _stage_goal_run(tmp_path / "staging")
    _promote_goal_fixture(stage, run)
    run["previous_model_version"] = "t148-v1"
    documents = {}
    for day, entry in run["forecasts"].items():
        folder = stage / entry["path"]
        batch = load_batch(folder / "forecast.json")
        goal = json.loads((stage / entry["goal_pricing_path"]).read_bytes())
        batch["previous_model_version"] = "t148-v1"
        shutil.rmtree(folder)
        write_report(batch, folder)
        forecast_archive._write(stage / entry["goal_pricing_path"], goal)
        documents[day] = dict(goal, generated_utc=(PUBLISHED + timedelta(minutes=1)).isoformat())
    archive = tmp_path / "archive"
    forecast_archive.publish_forecasts(archive, stage, run)
    return archive, documents


def _official_bytes(archive):
    return {
        path.relative_to(archive): path.read_bytes()
        for path in archive.glob("forecasts/*/*/*")
        if path.name in (*forecast_archive.REPORT_FILES, "goal_pricing.json")
    }


def test_previous_attaches_only_after_official_and_weekly_reads_it(previous_archive):
    archive, documents = previous_archive
    before = _official_bytes(archive)
    with pytest.raises(ValueError, match="回执"):
        forecast_archive.attach_previous_goal(archive, documents[DAYS[0]], RUN, DAYS[0])
    confirm_fixture(archive, PUBLISHED.isoformat())
    for day in DAYS:
        forecast_archive.attach_previous_goal(archive, documents[day], RUN, day)
    index = forecast_archive.verify_forecasts(archive)
    run = index["runs"][RUN]
    for day, entry in run["forecasts"].items():
        path = archive / entry["goal_pricing_previous_path"]
        # The payload is exactly the same t148 envelope, with no re-projection.
        assert (
            path.read_bytes()
            == (json.dumps(documents[day], ensure_ascii=False, indent=2) + "\n").encode()
        )
    with pytest.raises(ValueError, match="上一任模型附件缺少有效发布回执"):
        forecast_archive.verify_forecasts(archive, require_previous_goal_receipts=True)
    confirm_fixture(archive, (PUBLISHED + timedelta(minutes=2)).isoformat(), only_unpublished=True)
    index = forecast_archive.verify_forecasts(archive, require_previous_goal_receipts=True)
    run = index["runs"][RUN]
    entry = run["forecasts"][DAYS[0]]
    values = weekly._attachments(archive, index, run, entry, {})
    assert values["old_path"] == entry["goal_pricing_previous_path"]
    assert set(values["old_rows"]) == {documents[DAYS[0]]["predictions"][0]["match_id"]}
    assert "probabilities" in next(iter(values["old_rows"].values()))
    assert entry["goal_pricing_previous_path"] not in publication_times(archive, index)
    assert _official_bytes(archive) == before


@pytest.mark.parametrize("reason", [None, "timeout", "memory"])
def test_prior_compute_failure_records_reason_without_touching_official(
    previous_archive, tmp_path, monkeypatch, reason
):
    archive, _ = previous_archive
    confirm_fixture(archive, PUBLISHED.isoformat())
    before = _official_bytes(archive)
    monkeypatch.setattr(cloud_predict, "_now", lambda: PUBLISHED + timedelta(minutes=1))

    def failed(*args, **kwargs):
        raise OSError("offline fixture unavailable")

    monkeypatch.setattr(cloud_predict, "_goal_pricing_technical_source", failed)
    result = previous_goal_pricing.run(
        archive, RUN, tmp_path / "state", code_sha="a" * 40, reason=reason
    )
    for entry in result["forecasts"].values():
        doc = json.loads((archive / entry["goal_pricing_previous_path"]).read_bytes())
        assert doc["status"] == "unavailable" and doc["reason_code"] == (reason or "failed")
        assert doc["predictions"] == doc["absence_variant"]["predictions"] == []
    assert _official_bytes(archive) == before


def test_prior_compute_does_not_start_before_paired_formal_receipts(
    previous_archive, tmp_path, monkeypatch
):
    archive, _ = previous_archive
    confirm_fixture(archive, PUBLISHED.isoformat())
    path = archive / "forecast_manifest.json"
    index = json.loads(path.read_bytes())
    for entry in index["runs"][RUN]["forecasts"].values():
        entry.pop("goal_pricing_publication_evidence")
        entry.pop("goal_pricing_published_utc")
    path.write_text(json.dumps(index))
    monkeypatch.setattr(
        cloud_predict,
        "_goal_pricing_technical_source",
        lambda *a, **k: pytest.fail("no restoration before formal publication"),
    )
    with pytest.raises(ValueError, match="有效回执"):
        previous_goal_pricing.run(archive, RUN, tmp_path / "state", code_sha="a" * 40)
