"""Activity uses archived prematch outcomes with confirmed publication, without scoring."""

import json
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from zucai.digest_experimental_activity import activity
from zucai.predict.experiments.parallel import TECHNICAL_NAMES, empty_row

NOW = datetime.fromisoformat("2026-12-01T01:30:00+00:00")
FIXTURE = Path(__file__).parents[1] / "data/fixtures/t25/forecast.json"
SOT, XG = TECHNICAL_NAMES


@pytest.fixture
def archive(tmp_path):
    manifest = {"runs": {}, "files": {}}
    publications = {}
    forecast = json.loads(FIXTURE.read_bytes())
    target = dict(forecast["predictions"][0], league="英超")

    def add(
        generated,
        outcome,
        *,
        published=None,
        kickoff=None,
        mode="prematch",
        confirm=True,
        missing_attachment=False,
    ):
        generated = datetime.fromisoformat(generated)
        stamp = generated.isoformat()
        published = published or stamp
        ident = str(len(manifest["runs"]))
        directory = f"forecasts/{generated.date()}/{ident}"
        path = f"{directory}/experimental.json"
        entry = {"batch_id": ident, "path": directory, "experimental_path": path}
        manifest["runs"][ident] = {"forecasts": {str(generated.date()): entry}}
        (tmp_path / directory).mkdir(parents=True)
        match = dict(target, kickoff_utc=kickoff or (generated + timedelta(days=4)).isoformat())
        (tmp_path / directory / "forecast.json").write_text(
            json.dumps(dict(forecast, predictions=[match])), encoding="utf-8"
        )
        if missing_attachment:
            return
        rows = []
        for name, status in outcome.items():
            row = empty_row(match, name, stamp, status)
            if status == "predicted":
                row.update(
                    status="predicted",
                    fallback_reason=None,
                    model_probabilities=match["model_probabilities"],
                )
            rows.append(row)
        source = json.dumps(
            dict(
                schema_version=1,
                availability_mode="strict",
                batch_id=ident,
                mode=mode,
                as_of_utc=stamp,
                generated_utc=stamp,
                predictions=rows,
            )
        ).encode()
        (tmp_path / path).write_bytes(source)
        manifest["files"][path] = sha256(source).hexdigest()
        if confirm:
            publications[path] = {"published_utc": published}

    def status():
        section, warnings = activity(tmp_path, manifest, NOW, publications=publications)
        return "\n".join(section), "\n".join(warnings)

    return add, status


def test_three_beijing_days_of_zero_warn_per_model_then_positive_clears(archive):
    add, status = archive
    add("2026-11-27T22:00:00+00:00", {SOT: "predicted"})
    add("2026-11-28T16:00:00+00:00", {SOT: "strict_features_missing", XG: "predicted"})
    add("2026-11-29T16:00:00+00:00", {SOT: "strict_features_missing"})
    add("2026-11-30T16:00:00+00:00", {SOT: "strict_features_missing"})
    section, warnings = status()
    assert SOT in warnings and XG not in warnings and "连续 3 天" in warnings
    assert f"`{SOT}` 最近一次赛前预测发布日：2026-11-28" in section
    assert f"`{XG}` 最近一次赛前预测发布日：2026-11-29" in section
    add("2026-12-01T01:00:00+00:00", {SOT: "predicted"})
    add("2026-12-01T01:01:00+00:00", {SOT: "strict_features_missing"})
    section, warnings = status()
    assert not warnings
    assert f"`{SOT}` 最近一次赛前预测发布日：2026-12-01" in section


@pytest.mark.parametrize(
    "evidence",
    ["no_run", "missing_attachment", "unconfirmed", "unsupported", "after_kickoff", "archival"],
)
def test_missing_or_ineligible_evidence_does_not_count_as_zero(archive, evidence):
    add, status = archive
    add("2026-11-29T00:00:00+00:00", {SOT: "strict_features_missing"})
    add("2026-11-29T01:00:00+00:00", {SOT: "strict_features_missing"})
    if evidence != "no_run":
        add(
            "2026-11-30T00:00:00+00:00",
            {SOT: "unsupported_league" if evidence == "unsupported" else "strict_features_missing"},
            confirm=evidence != "unconfirmed",
            missing_attachment=evidence == "missing_attachment",
            kickoff="2026-11-29T23:00:00+00:00" if evidence == "after_kickoff" else None,
            mode="historical_replay" if evidence == "archival" else "prematch",
        )
    add("2026-12-01T00:00:00+00:00", {SOT: "strict_features_missing"})
    section, warnings = status()
    assert not warnings
    assert section.count("未找到可核实的赛前预测") == 2


def test_cross_midnight_publication_counts_once_and_future_receipt_stays_invisible(archive):
    add, status = archive
    add(
        "2026-11-29T15:59:00+00:00",
        {XG: "predicted"},
        published="2026-11-29T16:00:00+00:00",
    )
    add(
        "2026-12-01T01:00:00+00:00",
        {XG: "predicted"},
        published="2026-12-01T02:00:00+00:00",
    )
    section, warnings = status()
    assert not warnings
    assert f"`{XG}` 最近一次赛前预测发布日：2026-11-30" in section


def test_legacy_archive_without_experiment_evidence_keeps_old_digest_shape(archive):
    _, status = archive
    assert status() == ("", "")
