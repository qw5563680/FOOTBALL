"""Original receipts are checked without blocking an otherwise valid feed snapshot."""

import hashlib
import json

from test_cloud_predict import NOW as PREDICT_NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_daily_digest import NOW as DIGEST_NOW
from test_daily_digest import digest_archive as digest_archive

RAW = (
    "state/catalogue/43577639890-1/backfill/api-football/2026-11-14/"
    "fixtures_085442001285Z_080ea4da675b4f549c7861fc817110fb.json"
)


def archived_mismatch(archive):
    raw = b'{"goals": {"home": 0, "away": 1}}'
    reality = raw.replace(b'"away":', b'"away"2')
    meta = json.dumps({"sha256": hashlib.sha256(raw).hexdigest()}).encode()
    path = archive / RAW
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(reality)
    sidecar = RAW + ".meta.json"
    (archive / sidecar).write_bytes(meta)
    # The historical failure used a rewritten manifest; its integrity check passes.
    manifest_path = archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"].update(
        {RAW: hashlib.sha256(reality).hexdigest(), sidecar: hashlib.sha256(meta).hexdigest()}
    )
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_daily_digest_warns_about_corrupted_original(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    archived_mismatch(digest_archive)
    text = generate(digest_archive, tmp_path / "daily", now=DIGEST_NOW).read_text()
    assert "存档原件校验不符：1 份" in text.split("## ", 1)[0]


def test_prediction_reports_bad_receipt_and_still_produces_predictions(
    scheduled_archive, tmp_path, monkeypatch
):
    from zucai import cloud_predict

    archive, params = scheduled_archive
    archived_mismatch(archive)
    summary = tmp_path / "step-summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(cloud_predict, "_now", lambda: PREDICT_NOW)
    run = cloud_predict.run(archive, params, "t108-fixture")
    assert "存档原件校验不符：1 份" in summary.read_text()
    assert RAW in summary.read_text()
    assert any(
        row["status"] == "predicted"
        for entry in run["forecasts"].values()
        for row in json.loads((archive / entry["path"] / "forecast.json").read_bytes())[
            "predictions"
        ]
    )
    assert (archive / RAW).read_bytes() == b'{"goals": {"home": 0, "away"2 1}}'
