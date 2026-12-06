"""Compare the digest with the API roster and expected goals frozen by the formal worker."""

import json
from copy import deepcopy
from datetime import timedelta

import pytest

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_stats_rows import LocalRelease
from test_t112_digest_absences import (
    BATCH,
    DIRECTORY,
    GENERATED,
    MATCH,
    MATCH_ID,
    PUBLISHED,
    RUN,
    _freeze,
    _reader,
    _web,
)
from test_t112_digest_absences import NOW as DIGEST_NOW
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t148_goal_pricing_publication import LISTED_TARGET, UNLISTED_TARGET, _seed_rosters
from test_t149_formal_execution import _confirm
from zucai import cloud_predict, daily_digest
from zucai.absences import make_apif_document, record_formal_usage, validate_apif_document
from zucai.digest_absences import section
from zucai.forecast_archive import verify_forecasts
from zucai.frozen_models import load_frozen_batch


@pytest.mark.parametrize("version", ["t148-v1", "t142-v1"])
def test_formal_worker_freezes_actual_roster_usage_and_digest_reads_it(
    scheduled_archive,
    tmp_path,
    monkeypatch,
    version,
):
    archive, params = scheduled_archive
    _seed_rosters(tmp_path / "seed.db", tmp_path)
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    worker = cloud_predict._goal_worker

    def clocked_worker(directory, request, timeout):
        return worker(directory, dict(request, generated_utc=NOW.isoformat()), timeout)

    monkeypatch.setattr(cloud_predict, "_goal_worker", clocked_worker)
    run_id = "151-injuries"
    run = cloud_predict.run(
        archive,
        params,
        run_id,
        production_state=tmp_path / "production-state",
        technical_cache=release.root,
        formal_model=f"goal-pricing:{version}",
    )
    assert run["formal_model"] == "goal-pricing" and run["formal_model_version"] == version
    published = NOW + timedelta(seconds=2)
    _confirm(archive, published)
    manifest = verify_forecasts(archive, require_goal_pricing_receipts=True)
    report = daily_digest.generate(
        archive, tmp_path / "digest", run_id=run_id, now=published + timedelta(seconds=1)
    ).read_text()
    injury_table = report.split("## 赛前缺阵一览\n", 1)[1].split("\n## ", 1)[0]
    assert "正式模型不读伤停" not in injury_table
    targets = set()
    for entry in manifest["runs"][run_id]["forecasts"].values():
        batch = load_frozen_batch(archive, entry)
        document = json.loads((archive / entry["absences_path"]).read_bytes())
        assert document["schema_version"] == 1
        assert (
            entry["absences_publication_evidence"]["commit"]
            == entry["publication_evidence"]["commit"]
        )
        baseline = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        for row in batch["predictions"]:
            key = row["match_id"]
            roster = document["matches"][key]
            assert roster["model_used"] is (version == "t148-v1" and key == LISTED_TARGET)
            if key not in {LISTED_TARGET, UNLISTED_TARGET}:
                continue
            targets.add(key)
            line = next(
                line
                for line in injury_table.splitlines()
                if f"{row['home']} VS {row['away']}" in line
            )
            if version == "t142-v1":
                assert "未计入（这个版本不带伤停）" in line
            elif key == UNLISTED_TARGET:
                assert "没查到名单，未调整" in line
            else:
                old = next(item for item in baseline["predictions"] if item["match_id"] == key)
                changes = []
                for side in ("home", "away"):
                    before = old[f"expected_{side}_goals"]
                    after = row["team_strengths"][f"{side}_expected_goals"]
                    assert after - before == row["absences"][side]["expected_goals_delta"]
                    changes.append(f"{before:.2f}→{after:.2f}")
                assert f"已计入：主队预期进球 {changes[0]}，客队 {changes[1]}" in line
    assert targets == {LISTED_TARGET, UNLISTED_TARGET}


@pytest.mark.parametrize("version", ["t148-v1", "t164-pre"])
def test_web_late_and_pre_t151_rosters_follow_the_original_frozen_inputs(tmp_path, version):
    formal = {"formal_model": "goal-pricing", "formal_model_version": version}
    match = dict(
        MATCH,
        model_name="goal-pricing",
        model_version=version,
        status="predicted",
        team_strengths={"home_expected_goals": 1.25, "away_expected_goals": 0.875},
        absences={
            "reason": None,
            "home": {
                "missing_n": 1,
                "source": "captured",
                "captured_utc": _reader()["page"]["collected_utc"],
                "expected_goals_delta": -0.25,
            },
            "away": {"missing_n": None, "expected_goals_delta": 0.125},
        },
    )
    batch = dict(BATCH, **formal, generated_utc=GENERATED, predictions=[match])
    apif_path = DIRECTORY + "/absences.json"
    parent_path = match["forecast_path"]
    document = make_apif_document(batch, RUN, {MATCH_ID: _reader()}, generated_utc=GENERATED)
    # The pre-T151 boolean alone could never establish that a roster had been used.
    assert document["matches"][MATCH_ID]["model_used"] is False
    entry = {"path": DIRECTORY, "absences_path": apif_path}
    manifest = {"runs": {RUN: {**formal, "forecasts": {"2026-12-02": entry}}}, "files": {}}
    manifest["files"][apif_path] = _freeze(tmp_path, apif_path, document)
    original = {"published_utc": PUBLISHED, "commit": "a" * 40}
    pubs = {parent_path: original, apif_path: original}

    def render():
        lines, _ = section(
            tmp_path,
            DIGEST_NOW,
            manifest=manifest,
            publications=pubs,
            latest={MATCH_ID: match},
            batches=[("2026-12-02", parent_path, batch)],
            planned_days=["2026-12-02"],
            web_enabled_at="2026-12-02T02:00:00+00:00",
        )
        return "\n".join(lines)

    assert "已计入：主队预期进球 1.50→1.25，客队 0.75→0.88" in render()
    pubs[apif_path] = dict(original, commit="b" * 40)
    assert "未计入（这份接口名单未用于本场正式预测）" in render()
    web_path = "web_research/facts/2026-12-02/jc-12/16-1.json"
    _freeze(tmp_path, web_path, _web())
    del pubs[apif_path]
    assert "未计入（联网名单还没过对照门槛）" in render()

    # A later page or another formal version cannot claim a T148 count/capture match.
    claimed = deepcopy(document)
    claimed["matches"][MATCH_ID]["model_used"] = True
    validate_apif_document(claimed, batch, RUN)
    for header in (
        {"formal_model": "dixon-coles", "formal_model_version": None},
        {**formal, "formal_model_version": "t142-v1"},
    ):
        with pytest.raises(ValueError):
            validate_apif_document(claimed, dict(batch, **header), RUN)
    match["absences"]["home"]["captured_utc"] = batch["as_of_utc"]
    with pytest.raises(ValueError):
        validate_apif_document(claimed, batch, RUN)


def test_listed_zero_and_excluded_match_are_distinct():
    features = _reader()
    features["sides"]["home"]["records"][0]["injury_type"] = "Questionable"
    features["home"] = {"missing_n": {"value": 0}, "questionable_n": {"value": 1}}
    document = make_apif_document(BATCH, RUN, {MATCH_ID: features}, generated_utc=GENERATED)
    match = dict(
        MATCH,
        model_name="goal-pricing",
        model_version="t148-v1",
        status="predicted",
        absences={
            "reason": None,
            "home": {
                "missing_n": 0,
                "source": "captured",
                "captured_utc": features["page"]["collected_utc"],
            },
            "away": {"missing_n": None},
        },
    )
    batch = dict(
        BATCH, formal_model="goal-pricing", formal_model_version="t148-v1", predictions=[match]
    )
    assert record_formal_usage(document, batch)["matches"][MATCH_ID]["model_used"] is True
    match["status"] = "excluded"
    assert record_formal_usage(document, batch)["matches"][MATCH_ID]["model_used"] is False
