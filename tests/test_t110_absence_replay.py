"""Orchestrator regressions over synthetic, offline rows only."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from zucai import t110_absence_replay as replay

KICKOFF = datetime(2024, 8, 1, tzinfo=UTC)


def sample(key, *, joined=True, main=(1, 2), status="both_listed"):
    return {
        "match_id": key,
        "league": "英超",
        "season": 2024,
        "provider_season": 2024,
        "kickoff_utc": KICKOFF,
        "actual": 0,
        "probabilities": [0.5, 0.3, 0.2],
        "joined": joined,
        "main": main,
        "main_status": status,
        "strict": (None, None),
        "final": (None, None),
    }


def test_raw_to_clean_uses_only_train_fields_and_exact_match_clock(tmp_path):
    raw, clean = tmp_path / "raw.jsonl", tmp_path / "clean.jsonl"
    row = dict(
        match_id="fd:one",
        season="2425",
        evaluation="backtest",
        actual=1,
        probabilities=[0.4, 0.35, 0.25],
        closing={"h": 2.6},
        market={"h": 2.7},
    )
    raw.write_text(json.dumps(row) + "\n")
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE matches (match_id TEXT, league TEXT, kickoff_utc TEXT)")
        db.execute("INSERT INTO matches VALUES (?,?,?)", ("fd:one", "英超", KICKOFF.isoformat()))
        records = replay.sanitize_predictions(raw, clean, db, "英超")
    assert not raw.exists()
    assert records[0]["kickoff_utc"] == KICKOFF
    saved = json.loads(clean.read_text())
    assert saved == {
        "match_id": "fd:one",
        "league": "英超",
        "season": 2024,
        "kickoff_utc": KICKOFF.isoformat(),
        "actual": 1,
        "probabilities": [0.4, 0.35, 0.25],
    }


def test_malformed_raw_removed_on_error(tmp_path):
    raw, clean = tmp_path / "raw.jsonl", tmp_path / "clean.jsonl"
    raw.write_text("not-json\n")
    with sqlite3.connect(":memory:") as db, pytest.raises(ValueError):
        replay.sanitize_predictions(raw, clean, db, "英超")
    assert not raw.exists()
    assert not clean.exists()


def test_one_side_missing_is_only_admitted_by_sensitivity():
    listed = sample("fd:one")
    one_side = sample("fd:two", main=(None, 2), status="one_side")
    absent = sample("fd:three", main=(None, None), status="fixture_absent")
    assert [r["match_id"] for r in replay.scoring_rows([listed, one_side, absent], "main")] == [
        "fd:one"
    ]
    sensitivity = replay.scoring_rows([listed, one_side, absent], "main", sensitivity=True)
    assert [(r["match_id"], r["d"]) for r in sensitivity] == [("fd:one", 1), ("fd:two", 2)]


def test_coverage_below_cutoff_stops_before_selecting_beta(tmp_path, monkeypatch):
    rows = [sample("fd:one"), sample("fd:two", joined=False, status="not_joined")]

    def never(*_):
        pytest.fail("low index coverage must not reach beta selection")

    monkeypatch.setattr(replay.analysis, "select_beta", never)
    result = replay.replay(rows, tmp_path, supplement=False)
    assert result["conclusion"] == "样本不足，未评估"
    assert result["reason"] == "index_coverage_below_80_percent"
    assert result["coverage"]["total"]["matched"] == 1
    assert not (tmp_path / "selection.json").exists()


def test_main_sample_shortage_stops_before_selecting_beta(tmp_path, monkeypatch):
    def never(*_):
        pytest.fail("fewer than 800 per segment must not fit beta")

    monkeypatch.setattr(replay.analysis, "select_beta", never)
    result = replay.replay([sample("fd:one")], tmp_path, supplement=False)
    assert result["conclusion"] == "样本不足，未评估"
    assert result["reason"] == "fewer_than_800_two_sided_matches"
    assert not (tmp_path / "selection.json").exists()


def test_beta_is_durably_selected_before_the_first_holdout_score(tmp_path, monkeypatch):
    prototype = sample("unused")
    later = datetime(2025, 8, 1, tzinfo=UTC)
    rows = [
        dict(prototype, match_id=f"fd:{n}-{group}", kickoff_utc=when)
        for group, when in (("select", KICKOFF), ("test", later))
        for n in range(800)
    ]
    calls = []

    def fit(selection):
        assert all(row["kickoff_utc"] == KICKOFF for row in selection)
        assert not (tmp_path / "selection.json").exists()
        calls.append("fit")
        return 0.04

    def holdout(selection, test, beta):
        assert all(row["kickoff_utc"] == later for row in test)
        assert len(selection) == len(test) == 800
        assert json.loads((tmp_path / "selection.json").read_text())["beta"] == beta
        calls.append("holdout")
        return {
            "n": len(test),
            "delta": -0.002,
            "gates": {"nonzero_beta": True, "ci_upper_negative": True, "placebo_pass": True},
        }

    monkeypatch.setattr(replay.analysis, "select_beta", fit)
    monkeypatch.setattr(replay.analysis, "evaluate_holdout", holdout)
    result = replay.replay(rows, tmp_path, supplement=False)
    assert calls == ["fit", "holdout"]
    assert result["conclusion"] == "回放过关"
    assert result["pre_vs_final"]["conclusion"] == "回放高估未检验"
    for line in (tmp_path / "paired-matches.jsonl").read_text().splitlines():
        assert not {"closing", "market"} & json.loads(line).keys()


def test_bundle_checks_pinned_metadata_and_derived_file_hash(tmp_path):
    commit = "a" * 40
    core = {}
    for relative in replay.REQUIRED:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if relative == "feed_manifest.json":
            continue
        path.write_text('{"row_shards":[]}\n')
        core[relative] = replay.digest(path)
    feed = tmp_path / "feed_manifest.json"
    feed.write_text(json.dumps({"files": core}))
    core["feed_manifest.json"] = replay.digest(feed)
    files = tmp_path / "t110-bundle.json"
    files.write_text(json.dumps({"archive_commit": commit, "files_sha256": core}))
    pins = {
        "archive_commit": commit,
        "feed_manifest_sha256": core["feed_manifest.json"],
        "archive_paths": core,
        "row_shards": [],
    }

    assert replay.verify_bundle(tmp_path, pins=pins)["database_sha256"] == core["zucai.db"]
    with pytest.raises(ValueError, match="data snapshot"):
        replay.verify_bundle(tmp_path, pins={**pins, "archive_commit": "b" * 40})
    (tmp_path / "zucai.db").write_bytes(b"other")
    with pytest.raises(ValueError, match="offline bundle hash mismatch"):
        replay.verify_bundle(tmp_path, pins=pins)
