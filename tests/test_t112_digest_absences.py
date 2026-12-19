import hashlib
import json
from datetime import UTC, datetime

import pytest

from zucai.absences import make_apif_document, validate_apif_document, validate_web_document
from zucai.digest_absences import section
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE

MATCH_ID = "jc:12"
CUTOFF = "2026-12-02T04:00:00+00:00"
FETCHED = "2026-12-02T03:00:00+00:00"
GENERATED = "2026-12-02T04:10:00+00:00"
PUBLISHED = "2026-12-02T04:12:00+00:00"
KICKOFF = "2026-12-02T12:00:00+00:00"
RUN = "17-1"
DIRECTORY = f"forecasts/2026-12-02/{RUN}"
MATCH = {
    "match_id": MATCH_ID,
    "home": "主队",
    "away": "客队",
    "jc_num": "周三001",
    "kickoff_utc": KICKOFF,
    "forecast_path": DIRECTORY + "/forecast.json",
    "batch_id": "a-batch",
    "as_of_utc": CUTOFF,
}
BATCH = {
    "batch_id": MATCH["batch_id"],
    "as_of_utc": CUTOFF,
    "predictions": [MATCH],
    "exclusions": [],
}
EVIDENCE = {
    "raw_sha256": "a" * 64,
    "raw_location": "stats-raw-123.zip:injuries.json",
}
NOW = datetime(2026, 12, 2, 5, tzinfo=UTC)


def _side(status, records, missing=None, doubtful=None, reason=None):
    return dict(
        status=status,
        reason_code=reason,
        missing_n=missing,
        questionable_n=doubtful,
        records=records,
    )


def _web_record(name, provenance="annotation"):
    return {
        "match_id": MATCH_ID,
        "side": "away",
        "player_name": name,
        "player_id": None,
        "status": "确定缺阵",
        "reason": "INJ",
        "source": "web",
        "evidence": ["https://example.com/news"] if provenance != "none" else [],
        "source_date": FETCHED[:10] if provenance != "none" else None,
        "collected_utc": FETCHED,
        "run_id": "16-1",
        "quote": "He will miss the match through injury.",
        "provenance": provenance,
        "freshness": "ok" if provenance != "none" else "unverified",
    }


def _web(**changes):
    return {
        "schema_version": 1,
        "match_id": MATCH_ID,
        "run_id": "16-1",
        "kickoff_utc": KICKOFF,
        "collected_utc": FETCHED,
        "status": "ok",
        "home": _side("来源未提及", []),
        "away": _side("已列出", [_web_record("Away A"), _web_record("Unknown", "none")], 1, 0),
        "lineups": [],
        "truncated": False,
        "prompt_version": "v1",
        "prompt_sha256": "b" * 64,
        "raw_sha256": "c" * 64,
        **changes,
    }


def _freeze(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False).encode()
    target.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def _reader(feature_count=1):
    def records(side, count):
        return [
            {
                "match_id": MATCH_ID,
                "side": side,
                "player_id": str(i + 1),
                "player_name": f"{side}-{i + 1}",
                "injury_type": "Missing Fixture",
                "reason": "Injury",
                "captured_utc": FETCHED,
            }
            for i in range(count)
        ]

    return {
        "identity_path": "read_time",
        "page": {"collected_utc": FETCHED, **EVIDENCE},
        "home": {"missing_n": {"value": feature_count}, "questionable_n": {"value": 0}},
        "away": {
            "missing_n": {"value": None, "missing_reason": "team_absent_from_capture"},
            "questionable_n": {"value": None},
        },
        "sides": {
            "home": {"status": "已列出", "records": records("home", feature_count)},
            "away": {"status": "页内有本场但未列出该队", "records": []},
        },
    }


def _apif(root, reader, *, allow_at_cutoff=None):
    path = DIRECTORY + "/absences.json"
    document = make_apif_document(
        BATCH,
        RUN,
        {MATCH_ID: reader} if reader is not None else {},
        generated_utc=GENERATED,
        allow_at_cutoff=allow_at_cutoff,
    )
    sha = _freeze(root, path, document)
    manifest = {
        "runs": {
            RUN: {
                "forecasts": {
                    "2026-12-02": {"path": DIRECTORY, "absences_path": path},
                }
            }
        },
        "files": {path: sha},
    }
    return path, manifest, {path: {"published_utc": PUBLISHED}}


def _render(root, manifest=None, pubs=None, *, enabled_at="2026-12-02T02:00:00+00:00"):
    return section(
        root,
        NOW,
        manifest=manifest,
        publications=pubs or {},
        latest={MATCH_ID: MATCH},
        planned_days=["2026-12-02"],
        web_enabled_at=enabled_at,
    )


def test_no_frozen_evidence_keeps_digest_empty(tmp_path):
    assert _render(tmp_path) == ([], {})


def test_render_api_and_opposite_side_web_data_and_evidence(tmp_path):
    path, manifest, pubs = _apif(tmp_path, _reader(feature_count=9))
    web_path = "web_research/facts/2026-12-02/jc-12/16-1.json"
    sha = _freeze(tmp_path, web_path, _web())
    lines, hashes = _render(tmp_path, manifest, pubs)
    rendered = "\n".join(lines)
    assert "1 场中接口取得 1 场，联网取得 1 场，未取得 0 场" in rendered
    assert "home-8" in rendered and "home-9" not in rendered and "等 9 人" in rendered
    assert "Away A" in rendered and "Unknown" not in rendered
    assert "联网，来源提及" in rendered and "距截点 1 小时" in rendered
    assert "未计入（正式模型不读伤停）" in rendered
    assert "球队模型是否计入" in rendered and "现在的正式版本只数" not in rendered
    assert hashes == {path: manifest["files"][path], web_path: sha}


def test_api_no_list_is_unknown_and_rows_restore_failure_has_reason(tmp_path):
    _, manifest, pubs = _apif(tmp_path, _reader())
    assert "页内有本场但未列出该队" in "\n".join(_render(tmp_path, manifest, pubs)[0])
    path, manifest, pubs = _apif(tmp_path, None)
    contents = json.loads((tmp_path / path).read_bytes())
    assert contents["matches"][MATCH_ID]["away"]["missing_n"] is None
    assert "行表恢复失败" in "\n".join(_render(tmp_path, manifest, pubs)[0])


def test_web_freeze_rejects_unknown_fields_untrusted_count_and_market_text(tmp_path):
    path = "web_research/facts/2026-12-02/jc-12/16-1.json"
    for changes in (
        {"market": 0.4},
        {"away": _side("已列出", [_web_record("Unknown", "none")], 1, 0)},
        {"away": _side("已列出", [dict(_web_record("Away A"), quote="赔率 2.1")], 1, 0)},
        {
            "away": _side(
                "已列出", [dict(_web_record("Away A"), quote="Our prediction: 2-1.")], 1, 0
            )
        },
        {"away": _side("已列出", [dict(_web_record("Away A"), source_date="2026-11-15")], 1, 0)},
    ):
        web = _web(**changes)
        _freeze(tmp_path, path, web)
        assert validate_web_document(web) is None
        assert _render(tmp_path) == ([], {})


def test_cutoff_and_daily_enable_are_strict(tmp_path):
    path = "web_research/facts/2026-12-02/jc-12/16-1.json"
    _freeze(tmp_path, path, _web())
    assert _render(tmp_path, enabled_at=FETCHED) == ([], {})
    assert _render(tmp_path, enabled_at=None) == ([], {})
    late = _web(
        collected_utc=CUTOFF,
        away=_side("已列出", [dict(_web_record("Away A"), collected_utc=CUTOFF)], 1, 0),
    )
    _freeze(tmp_path, path, late)
    assert _render(tmp_path) == ([], {})


def test_absences_attachment_requires_publication(tmp_path):
    _, manifest, _ = _apif(tmp_path, _reader())
    assert _render(tmp_path, manifest, {}) == ([], {})


def test_frozen_full_profile_preserves_cutoff_roster_in_digest(tmp_path):
    reader = _reader()
    reader["page"]["collected_utc"] = CUTOFF
    reader["sides"]["home"]["records"][0]["captured_utc"] = CUTOFF
    path, manifest, pubs = _apif(tmp_path, reader, allow_at_cutoff=True)
    document = json.loads((tmp_path / path).read_bytes())
    selected = dict(
        BATCH,
        generated_utc=GENERATED,
        formal_model="goal-pricing",
        formal_model_version="t164-v2",
    )
    frozen = dict(selected, metric_profile=FULL_METRIC_PROFILE)
    assert validate_apif_document(document, frozen, RUN) == document
    for batch in (selected, dict(selected, metric_profile=LEGACY_METRIC_PROFILE)):
        with pytest.raises(ValueError, match="缺阵冻结文件"):
            validate_apif_document(document, batch, RUN)

    _, hashes = section(
        tmp_path,
        NOW,
        manifest=manifest,
        publications=pubs,
        latest={MATCH_ID: MATCH},
        planned_days=["2026-12-02"],
        batches=[("2026-12-02", MATCH["forecast_path"], frozen)],
    )
    assert hashes == {path: manifest["files"][path]}


def test_unconfirmed_or_sfc_only_batch_does_not_hide_published_jc_exclusions(tmp_path):
    attached, manifest, pubs = _apif(tmp_path, _reader())
    path = MATCH["forecast_path"]
    pubs[path] = {"published_utc": PUBLISHED}
    batch = {
        **BATCH,
        "generated_utc": GENERATED,
        "predictions": [dict(MATCH, status="excluded")],
    }
    sfc_only = {
        **batch,
        "generated_utc": PUBLISHED,
        "input": {"scope": "sfc_only"},
    }
    newer_unpublished = {**batch, "generated_utc": PUBLISHED}
    lines, hashes = section(
        tmp_path,
        NOW,
        manifest=manifest,
        publications=pubs,
        latest={},
        batches=[
            ("2026-12-02", path, batch),
            ("2026-12-02", DIRECTORY + "/unpublished", newer_unpublished),
            ("2026-12-02", DIRECTORY + "/sfc", sfc_only),
        ],
        planned_days=["2026-12-02"],
    )
    assert "周三001" in "\n".join(lines)
    assert list(hashes) == [attached]
