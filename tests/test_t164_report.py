from pathlib import Path

import pytest

from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t164_report import summarize


def _row(key, day, *, with_lineup=False):
    def probabilities(value):
        return {"had": dict(h=value, d=0.4, a=0.6 - value)}

    return {
        "match_id": key,
        "league": "英超",
        "scope": "league",
        "technical": True,
        "lineup": with_lineup,
        "level_change": False,
        "kickoff_utc": day,
        "actual": {"home_goals": 1, "away_goals": 0},
        "predictions": {
            key: {"probabilities": probabilities(score)}
            for key, score in {
                "t164-a": 0.5,
                "t164-b": 0.45,
                "t164-base": 0.42,
                "t148-v1": 0.4,
                "t157-b": 0.4,
            }.items()
        },
    }


def _write(file: Path, rows):
    file.write_bytes(b"".join(_json(row) for row in rows))


def test_fresh_block_does_not_report_small_sample_intervals(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    rows = [
        _row("old:a", "2026-12-01T12:00:00+00:00"),
        _row("fresh:b", "2026-12-05T01:00:00+00:00"),
        _row("fresh:c", "2026-12-08T01:00:00+00:00", with_lineup=True),
    ]
    _write(models, rows)
    _write(references, [{"match_id": r["match_id"], "comparisons": {}} for r in rows])
    report = summarize(models, references, primary="t164-a")
    assert report["blocks"]["holdout"]["n"] == 1
    assert report["blocks"]["fresh"]["n"] == 2
    assert report["blocks"]["fresh"]["comparisons"]["had"]["t148-v1"]["interval"] is None
    assert report["blocks"]["combined"]["comparisons"]["had"]["t148-v1"]["interval"]
    assert report["blocks"]["combined"]["comparisons"]["had"]["t148-v1"]["n"] == 3
    assert report["by_group"]["with_lineup"]["n"] == 1
    assert report["by_group"]["without_lineup"]["n"] == 2


def test_references_only_score_paired_games(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    rows = [_row("has", "2026-12-01T12:00:00+00:00"), _row("missing", "2026-12-02T12:00:00Z")]
    _write(models, rows)
    _write(
        references,
        [
            {"match_id": "has", "comparisons": {"market": {"had": dict(h=0.2, d=0.4, a=0.4)}}},
            {"match_id": "missing", "comparisons": {}},
        ],
    )
    pair = summarize(models, references, primary="t164-b")["blocks"]["combined"]["comparisons"][
        "had"
    ]["market"]
    assert pair["n"] == 1
    assert pair["difference"] == pytest.approx(-0.8109302162163288)


def test_market_fields_in_nested_model_receipt_are_rejected(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    row = _row("candidate", "2026-12-01T12:00:00Z")
    row["predictions"]["t164-a"]["t164_inputs"] = {"home": [{"prices": [1.2]}]}
    _write(models, [row])
    _write(references, [{"match_id": "candidate", "comparisons": {}}])
    with pytest.raises(ValueError, match="市场字段"):
        summarize(models, references, primary="t164-a")
