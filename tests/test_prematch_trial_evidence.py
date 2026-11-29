"""The evidence gate reparses offline official receipts, not packet declarations."""

import hashlib
import importlib.util
import json
import shutil
import sqlite3
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from zucai.db import get_engine, init_db
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.prematch.audit import historical_supplements
from zucai.prematch.history import History
from zucai.prematch.official import OfficialStatistics
from zucai.prematch.schema import CONTEXT, METRICS, slots
from zucai.sources.apif_stats import instant

FIXTURES = Path(__file__).resolve().parents[1] / "data/fixtures/t75/epl2026"
CAPTURED = instant("2026-11-18T18:13:33.619134Z")
CUTOFF = CAPTURED + timedelta(seconds=1)
TARGET = {
    "match_id": "jc:target",
    "league": "英超",
    "home": "Arsenal",
    "away": "Coventry",
    "kickoff_utc": (CUTOFF + timedelta(minutes=5)).isoformat(),
}
FEATURE = "team/for.corners.apif"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def trial(tmp_path):
    database = tmp_path / "facts.db"
    engine = get_engine(database)
    init_db(engine)
    fixture = json.loads((FIXTURES / "fixture.json").read_bytes())
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    raw = raw_dir / "full.json"
    for source in (FIXTURES / "full.json", FIXTURES / "full.json.meta.json"):
        shutil.copyfile(source, raw_dir / source.name)
    with Session(engine) as session:
        session.add_all([Team(id=1, name="Arsenal"), Team(id=2, name="Coventry")])
        session.flush()
        session.add(
            Match(
                match_id="jc:past",
                source="jc",
                league="英超",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=fixture["fixture"]["date"],
                status="finished",
            )
        )
        session.flush()
        session.add(
            ApifFixtureIndex(
                provider_fixture_id="1557367",
                match_id="jc:past",
                league="英超",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=fixture["fixture"]["date"],
                provider_league_id=39,
                season=2026,
                home_provider_id=42,
                away_provider_id=1346,
                captured_utc="2026-11-18T18:13:31Z",
                raw_sha256="5d27c1adfbd84f1cf51c6c4458ba6f1ffda17caea323b257c78ef1e01bcf1b10",
                raw_location="fixture://t75/epl2026",
                parser_version="t31.1",
                evidence={"fixture": fixture},
            )
        )
        session.commit()
        history = History(session)
        result = OfficialStatistics([raw], clock=lambda: CUTOFF).collect(
            history,
            history.matches["jc:past"],
            [{"key": "corners", "side": "home", "provider": "apif"}],
            at=CUTOFF,
            live=False,
            deadline=instant(TARGET["kickoff_utc"]),
        )
    engine.dispose()
    fact = result["facts"][0]
    cell = {k: v for k, v in fact.items() if k not in ("key", "home", "away")}
    cell["value"] = fact["home"]
    game = {
        "match_id": "jc:past",
        "league": "英超",
        "home": "Arsenal",
        "away": "Coventry",
        "kickoff_utc": fixture["fixture"]["date"],
        "score_status": "known",
        "goals": [3, 0],
        "half": [2, 0],
        "archived": {"goals": [3, 0], "half": [2, 0]},
        "statistics": {side: slots(METRICS) for side in ("home", "away")},
        "statistics_archived": {side: slots(METRICS) for side in ("home", "away")},
    }
    game["statistics"]["home"]["corners"] = cell
    packet = {
        "target": TARGET,
        "cutoff_utc": CUTOFF.isoformat(),
        "games": {"jc:past": game},
        "recent": {"home": ["jc:past"], "away": ["jc:past"]},
        "context": {side: slots(CONTEXT) for side in ("home", "away")},
    }
    row = {
        "match_id": TARGET["match_id"],
        "target": TARGET,
        "status": "predicted",
        "cutoff_utc": CUTOFF.isoformat(),
        "input_file": "input.json",
        "apif_input_features": [FEATURE],
        "web_input_features": [],
        "feature_contributions": {"home": {FEATURE: {"value": 8}}},
        "probabilities": {"h": 0.6, "d": 0.25, "a": 0.15},
        "score": [1, 0],
    }
    batch = {
        "mode": "historical_replay",
        "provider_requests": 0,
        "api_football_requests": 0,
        "estimated_usd": "0",
        "started_utc": (CUTOFF + timedelta(days=1)).isoformat(),
        "generated_utc": (CUTOFF + timedelta(days=1, seconds=1)).isoformat(),
        "predictions": [row],
    }
    cache = tmp_path / "web.sqlite"
    with sqlite3.connect(cache) as db:
        db.execute("CREATE TABLE searches (started TEXT,captured TEXT,payload TEXT,query TEXT)")
    prediction = tmp_path / "prediction"
    prediction.mkdir()
    return {
        "database": database,
        "raw_dir": raw_dir,
        "raw": raw,
        "cache": cache,
        "prediction": prediction,
        "evidence": tmp_path / "evidence",
        "packet": packet,
        "batch": batch,
    }


def execute(trial, monkeypatch, *, offline=True, reported=None):
    spec = importlib.util.spec_from_file_location(
        "trial_evidence", Path(__file__).resolve().parents[1] / "scripts/prematch_trial_evidence.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    packet, batch = trial["packet"], trial["batch"]
    row = batch["predictions"][0]
    row["historical_supplements"] = (
        historical_supplements(packet, row["feature_contributions"])
        if reported is None
        else reported
    )
    original = trial["prediction"] / row["input_file"]
    original.write_text(json.dumps(packet, ensure_ascii=False))
    row["input_sha256"] = sha(original)
    (trial["prediction"] / "forecast.json").write_text(json.dumps(batch))
    argv = [
        "prematch_trial_evidence.py",
        "--match-id",
        TARGET["match_id"],
        "--fact-store",
        str(trial["cache"]),
        "--prediction-dir",
        str(trial["prediction"]),
        "--evidence-dir",
        str(trial["evidence"]),
        "--db",
        str(trial["database"]),
        "--apif-raw-dir",
        str(trial["raw_dir"]),
    ]
    if offline:
        argv.append("--offline")
    monkeypatch.setattr(sys, "argv", argv)
    code = module.main()
    return code, json.loads((trial["evidence"] / "summary.json").read_bytes())


def live(trial):
    batch = trial["batch"]
    batch.update(
        mode="prematch",
        api_football_requests=1,
        started_utc=(CAPTURED - timedelta(seconds=1)).isoformat(),
        generated_utc=(CUTOFF + timedelta(seconds=1)).isoformat(),
    )


def test_offline_official_only_reparses_raw_and_preserves_true_times(trial, monkeypatch):
    before = sha(trial["database"])
    step_summary = trial["evidence"].parent / "step-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step_summary))
    code, summary = execute(trial, monkeypatch)
    assert code == 0 and summary["verified"]
    assert summary["verification_mode"] == "offline_archive_replay"
    assert summary["source_counts"] == {
        "official": {"requests": 0, "added": 1, "used": 1, "verified_added": 1, "verified_used": 1},
        "web": {"requests": 0, "added": 0, "used": 0, "verified_added": 0, "verified_used": 0},
    }
    [record] = summary["verified_official_historical_fields"]
    assert record["value"] == 8 and record["provider_fixture_id"] == "1557367"
    assert "published_utc" not in record
    assert sha(trial["evidence"] / record["raw_file"]) == sha(trial["raw"])
    assert (trial["evidence"] / record["sidecar_file"]).read_bytes() == trial["raw"].with_suffix(
        ".json.meta.json"
    ).read_bytes()
    assert summary["generated_utc"] == trial["batch"]["generated_utc"]
    assert sha(trial["database"]) == before
    assert "离线归档" in step_summary.read_text()
    assert "官方接口" in step_summary.read_text() and "网页" in step_summary.read_text()


def test_live_official_only_does_not_require_web_request(trial, monkeypatch):
    live(trial)
    code, summary = execute(trial, monkeypatch, offline=False)
    assert code == 0 and summary["verified"]
    assert summary["official_requests"] == 1 and summary["web_requests"] == 0


@pytest.mark.parametrize("problem", ["old_receipt", "no_official_request"])
def test_live_official_evidence_requires_its_own_current_run_request(trial, monkeypatch, problem):
    live(trial)
    if problem == "old_receipt":
        trial["batch"]["started_utc"] = CUTOFF.isoformat()
    else:
        trial["batch"].update(api_football_requests=0, provider_requests=1)
    code, summary = execute(trial, monkeypatch, offline=False)
    assert code == 1 and summary["source_counts"]["official"]["verified_used"] == 0


def test_not_generated_retains_requests_and_recounts_added_without_model_use(trial, monkeypatch):
    live(trial)
    row = trial["batch"]["predictions"][0]
    row.update(
        status="not_generated", reason="no_fitted_features_for_target", feature_contributions={}
    )
    code, summary = execute(trial, monkeypatch, offline=False)
    assert code == 1 and summary["reason"] == "no_fitted_features_for_target"
    assert summary["source_counts"]["official"] == {
        "requests": 1,
        "added": 1,
        "used": 0,
        "verified_added": 1,
        "verified_used": 0,
    }


def test_conflict_retains_both_receipts_without_crediting_an_added_or_used_field(
    trial, monkeypatch
):
    game = trial["packet"]["games"]["jc:past"]
    candidate = game["statistics"]["home"]["corners"]
    game["statistics_apif"] = {"home": {"corners": [candidate]}, "away": {}}
    game["statistics"]["home"]["corners"] = None
    row = trial["batch"]["predictions"][0]
    row.update(apif_input_features=[], feature_contributions={})
    body = "API-Football conflicting report: Arsenal corners 9"
    url = "https://example.org/conflict"
    payload = {
        "status": "ok",
        "query": {"kind": "stats"},
        "source_receipts": {
            url: {
                "dates": ["2026-11-18T17:00:00Z"],
                "text": [body],
                "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "fetched_utc": CAPTURED.isoformat(),
            }
        },
    }
    with sqlite3.connect(trial["cache"]) as db:
        db.execute(
            "INSERT INTO searches VALUES (?,?,?,?)",
            (CAPTURED.isoformat(), CUTOFF.isoformat(), json.dumps(payload), "conflict"),
        )
    code, summary = execute(trial, monkeypatch)
    assert code == 1 and summary["source_counts"]["official"]["added"] == 0
    assert summary["source_counts"]["official"]["used"] == 0
    [proof] = summary["official_candidate_evidence"]
    assert proof["selected"] is False and (trial["evidence"] / proof["raw_file"]).is_file()
    assert len(list((trial["evidence"] / "pages").glob("*.txt"))) == 1


@pytest.mark.parametrize("tamper", ["value", "fixture", "hash", "future", "symlink", "metric"])
def test_packet_declarations_cannot_replace_exact_official_raw(trial, monkeypatch, tamper):
    cell = trial["packet"]["games"]["jc:past"]["statistics"]["home"]["corners"]
    if tamper == "value":
        cell["value"] += 1
        trial["batch"]["predictions"][0]["feature_contributions"]["home"][FEATURE]["value"] = cell[
            "value"
        ]
    elif tamper == "fixture":
        cell["provider_fixture_id"] = "9999999"
    elif tamper == "hash":
        cell["source_sha256"] = "a" * 64
    elif tamper == "future":
        meta = trial["raw"].with_suffix(".json.meta.json")
        obj = json.loads(meta.read_bytes())
        obj["fetched_at_utc"] = (CUTOFF + timedelta(seconds=1)).isoformat()
        meta.write_text(json.dumps(obj))
    elif tamper == "metric":
        # A valid official raw also contains xG, but this official route disallows it.
        cell["value"] = 3.38
        game = trial["packet"]["games"]["jc:past"]
        game["statistics"]["home"]["expected_goals"] = game["statistics"]["home"]["corners"]
        game["statistics"]["home"]["corners"] = None
        row = trial["batch"]["predictions"][0]
        row["apif_input_features"] = ["team/for.expected_goals.apif"]
        row["feature_contributions"] = {"home": {"team/for.expected_goals.apif": {"value": 3.38}}}
    else:
        outside = trial["raw_dir"].parent / "outside.json"
        shutil.move(trial["raw"], outside)
        trial["raw"].symlink_to(outside)
    code, summary = execute(trial, monkeypatch)
    assert code == 1 and not summary["verified"]
    assert summary["source_counts"]["official"]["used"] == 1
    assert summary["source_counts"]["official"]["verified_used"] == 0
    assert summary["unverified_provider_fields"]


@pytest.mark.parametrize("source", ["provider_requests", "api_football_requests"])
def test_explicit_offline_rejects_either_request_counter(trial, monkeypatch, source):
    trial["batch"][source] = 1
    code, summary = execute(trial, monkeypatch)
    assert code == 1 and summary["errors"]


def test_reported_counts_must_match_recomputed_measurements(trial, monkeypatch):
    reported = {"apif": {"added": 9, "used": 1}, "web": {"added": 0, "used": 0}}
    code, summary = execute(trial, monkeypatch, reported=reported)
    assert code == 1 and any("计数" in error for error in summary["errors"])


def test_contribution_value_must_equal_recomputed_frozen_feature(trial, monkeypatch):
    trial["batch"]["predictions"][0]["feature_contributions"]["home"][FEATURE]["value"] = 777
    code, summary = execute(trial, monkeypatch)
    assert code == 1 and any("特征" in error for error in summary["errors"])


def test_unused_official_addition_is_not_claimed_as_model_use(trial, monkeypatch):
    row = trial["batch"]["predictions"][0]
    row.update(apif_input_features=[], feature_contributions={})
    code, summary = execute(trial, monkeypatch)
    assert code == 1 and summary["source_counts"]["official"] == {
        "requests": 0,
        "added": 1,
        "used": 0,
        "verified_added": 1,
        "verified_used": 0,
    }


@pytest.mark.parametrize("missing_official_db", [False, True])
def test_web_only_keeps_original_page_and_provider_provenance(
    trial, monkeypatch, missing_official_db
):
    live(trial)
    batch = trial["batch"]
    batch.update(provider_requests=1, api_football_requests=0)
    game = trial["packet"]["games"]["jc:past"]
    cell = deepcopy(game["statistics"]["home"]["corners"])
    body = "Data provided by API-Football. Arsenal corners: 8"
    published = "2026-11-18T17:00:00+00:00"
    url = "https://example.org/match"
    cell.update(
        source_method="deepseek_fetch",
        url=url,
        source_sha256=hashlib.sha256(body.encode()).hexdigest(),
        published_utc=published,
        quote="Arsenal corners: 8",
    )
    game["statistics"]["home"]["corners"] = cell
    row = batch["predictions"][0]
    row.update(apif_input_features=[], web_input_features=[FEATURE])
    payload = {
        "status": "ok",
        "facts": [{}],
        "query": {"kind": "stats"},
        "source_receipts": {
            url: {
                "dates": [published],
                "text": [body],
                "body_sha256": cell["source_sha256"],
                "fetched_utc": cell["source_fetched_utc"],
            }
        },
    }
    with sqlite3.connect(trial["cache"]) as db:
        db.execute(
            "INSERT INTO searches VALUES (?,?,?,?)",
            (batch["started_utc"], CUTOFF.isoformat(), json.dumps(payload), "test"),
        )
    if missing_official_db:
        trial["database"] = trial["database"].with_name("not-present.db")
    code, summary = execute(trial, monkeypatch, offline=False)
    assert code == 0 and summary["source_counts"]["web"]["verified_used"] == 1
    assert not summary["verified_official_historical_fields"]
    assert summary["verified_web_historical_fields"][0]["published_utc"] == published
