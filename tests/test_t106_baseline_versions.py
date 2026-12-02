"""Offline published v1/v2 baselines score independently without rewriting history."""

import hashlib
import json
from copy import deepcopy

import pytest

from sfc_publication_support import commit_report, prepare_remote
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW
from test_t94_baseline_scoreboard import (
    BASELINE,
    coverage_snapshot,
)
from test_t94_baseline_scoreboard import (
    baseline_archive as baseline_archive,
)
from zucai.forecast_archive import verify_forecasts
from zucai.forecast_publication import confirm_publication
from zucai.scoreboard.command import run
from zucai.scoreboard.score import instant


def _write_version(archive, *, run_id, version, template=None):
    """Attach a new coverage sidecar to an existing synthetic forecast run."""
    manifest_path = archive / "forecast_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    info = manifest["runs"][run_id]
    name = info["forecasts"]["2026-11-01"]["path"] + "/coverage.json"
    document = deepcopy(template) if template else json.loads((archive / name).read_bytes())
    document.update(
        run_id=run_id,
        as_of_utc=info["generated_utc"],
        generated_utc=info["generated_utc"],
    )
    for row in [
        *(row for rows in document["jc"].values() for row in rows),
        *(row for rows in document["sfc"].values() for row in rows),
        *document["gaps"],
    ]:
        if row["baseline"]:
            row["baseline"]["model_version"] = version
            if version == "v2":
                row["baseline"].update(
                    probabilities={"h": 0.6, "d": 0.2, "a": 0.2},
                    history_count=150,
                )
    raw = (json.dumps(document, ensure_ascii=False) + "\n").encode()
    (archive / name).write_bytes(raw)
    info["coverage_path"] = name
    manifest["files"][name] = hashlib.sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return name, raw, document


def test_published_v1_v2_scores_are_append_only_and_do_not_touch_formal_accounts(baseline_archive):
    archive = baseline_archive
    formal = run(archive, as_of=NOW)
    tracked = ("scoreboard/scored.jsonl", "scoreboard/ledger.jsonl", "sfc/settled.jsonl")
    original_outputs = {path: (archive / path).read_bytes() for path in tracked}
    original_forecasts = {
        path: (archive / path).read_bytes()
        for path in json.loads((archive / "forecast_manifest.json").read_bytes())["files"]
    }

    coverage_snapshot(archive)
    old_path, old_coverage, template = _write_version(archive, run_id="early", version="v1")
    prepare_remote(archive, "2026-11-01T13:20:00Z")
    assert confirm_publication(archive, clock=lambda: instant("2026-11-01T14:00:00Z")) == [old_path]
    first = run(archive, as_of=NOW)
    old_scores = (archive / BASELINE).read_bytes()
    assert len(old_scores.splitlines()) == 1
    assert json.loads(old_scores)["model_version"] == "v1"

    new_path, new_coverage, _ = _write_version(
        archive, run_id="late", version="v2", template=template
    )
    commit_report(archive, "2026-11-01T14:10:00Z")
    assert confirm_publication(archive, clock=lambda: instant("2026-11-01T14:20:00Z")) == [new_path]
    verify_forecasts(archive)
    second = run(archive, as_of=NOW)
    scores = (archive / BASELINE).read_bytes()
    assert scores.startswith(old_scores)
    records = [json.loads(line) for line in scores.splitlines()]
    assert [row["model_version"] for row in records] == ["v1", "v2"]
    assert {row["match_id"] for row in records} == {"jc:baseline"}
    assert len({row["record_id"] for row in records}) == 2
    assert records[0]["probabilities"] == {"h": 0.5, "d": 0.25, "a": 0.25}
    assert records[1]["probabilities"] == {"h": 0.6, "d": 0.2, "a": 0.2}
    models = {model["model_version"]: model for model in second["coverage_baseline"]["models"]}
    assert set(models) == {"v1", "v2"}
    assert models["v1"] == first["coverage_baseline"]["models"][0]
    assert models["v1"]["n"] == models["v2"]["n"] == 1
    assert models["v2"]["brier"] == pytest.approx(0.24)

    assert (archive / old_path).read_bytes() == old_coverage
    assert (archive / new_path).read_bytes() == new_coverage
    assert all((archive / path).read_bytes() == raw for path, raw in original_forecasts.items())
    assert original_outputs == {path: (archive / path).read_bytes() for path in tracked}
    for key in ("probability", "accounts", "gates", "experiments", "sfc"):
        assert second[key] == first[key] == formal[key]

    repeated = run(archive, as_of=NOW)
    assert (archive / BASELINE).read_bytes() == scores
    assert repeated["coverage_baseline"] == second["coverage_baseline"]
    assert original_outputs == {path: (archive / path).read_bytes() for path in tracked}
