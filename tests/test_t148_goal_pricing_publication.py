"""Offline publication of goal pricing with roster evidence from the same frozen batch."""

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from sfc_publication_support import commit_report, git
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_injuries_storage import document as injury_page
from test_stats_rows import LocalRelease
from test_t147_goal_pricing_publication import RUN, _add_release_technical_rows, _prepare_formal
from zucai import cloud_predict, experimental_archive, forecast_archive, forecast_publication
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match, Result
from zucai.sources.base import RawStore

LISTED_TARGET = "jc:t17-today"
UNLISTED_TARGET = "jc:t17-tomorrow"
CAPTURE = NOW - timedelta(minutes=10)


def _seed_rosters(database, tmp_path):
    engine = get_engine(database)
    history, current = [], []
    with session_scope(engine) as session:
        training = list(
            session.execute(
                select(Match, Result)
                .join(Result, Match.match_id == Result.match_id)
                .where(Match.source == "fd")
                .order_by(Match.kickoff_utc)
                .limit(12)
            )
        )
        target = session.get(Match, LISTED_TARGET)
        for fixture_id, (match, result) in enumerate([*training, (target, None)], 100):
            league = {"id": 39, "season": 2026}
            fixture = {"id": fixture_id, "date": match.kickoff_utc}
            sides = {side: getattr(match, f"{side}_team_id") for side in ("home", "away")}
            session.add(
                ApifFixtureIndex(
                    provider_fixture_id=str(fixture_id),
                    provider_league_id=39,
                    season=2026,
                    match_id=match.match_id,
                    league=match.league,
                    kickoff_utc=match.kickoff_utc,
                    home_team_id=sides["home"],
                    away_team_id=sides["away"],
                    home_provider_id=sides["home"],
                    away_provider_id=sides["away"],
                    captured_utc=NOW - timedelta(days=1),
                    availability_basis="backfilled",
                    raw_sha256="a" * 64,
                    raw_location="offline-t148-test",
                    parser_version="t148-fixture",
                    evidence={
                        "fixture": {
                            "fixture": fixture | {"status": {"short": "FT" if result else "NS"}},
                            "league": league,
                            "teams": {side: {"id": team} for side, team in sides.items()},
                        },
                    },
                )
            )
            for side, team in sides.items():
                missing = (
                    (6 if getattr(result, f"{side}_goals") == 0 else 1)
                    if result
                    else (4 if side == "home" else 1)
                )
                destination = history if result else current
                for player in range(missing):
                    destination.append(
                        {
                            "league": league,
                            "fixture": fixture,
                            "team": {"id": team},
                            "player": {
                                "id": 100 * team + player,
                                "name": f"Fixture player {team}-{player}",
                                "type": "Missing Fixture",
                                "reason": "offline fixture injury",
                            },
                        }
                    )
    engine.dispose()
    for daily, rows, captured in (
        (False, history, CAPTURE - timedelta(minutes=1)),
        (True, current, CAPTURE),
    ):
        page = injury_page()
        page["parameters"]["season"] = "2026"
        page.update(response=rows, results=len(rows))
        raw = RawStore(tmp_path / "raw").save(
            "api-football",
            "injuries",
            json.dumps(page).encode(),
            "json",
            captured_at=captured,
            status_code=200,
            url="https://v3.football.api-sports.io/injuries?league=39&season=2026",
        )
        assert ingest_injuries(database, raw, league_id=39, season=2026, daily=daily)[
            "inserted"
        ] == len(rows)
    return len(history)


def test_same_published_batch_supplies_t148_target_counts_without_touching_formal_files(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    archive, params = scheduled_archive
    state = tmp_path / "production-state"
    release = LocalRelease(tmp_path / "release")
    training_absence_rows = _seed_rosters(tmp_path / "seed.db", tmp_path)
    _add_release_technical_rows(archive, tmp_path, release)
    _, remote, _, formal_published = _prepare_formal(archive, params, state, monkeypatch)
    frozen_db = (state / "zucai.db").read_bytes()

    worker = experimental_archive.freeze_parallel
    monkeypatch.setattr(
        experimental_archive,
        "freeze_parallel",
        lambda *args, **kwargs: worker(*args, **kwargs, release_factory=lambda: release),
    )
    experiment_time = formal_published + timedelta(minutes=1)
    monkeypatch.setattr(cloud_predict, "_now", lambda: experiment_time)
    cloud_predict.run_experiments(archive, params, RUN, state)
    run, batches, files = cloud_predict._read_frozen_run(archive, RUN, require_publication=True)
    assert not cloud_predict._read_frozen_absences(archive, run, batches, files)

    commit_report(archive, (experiment_time + timedelta(seconds=1)).isoformat())
    absence_published = experiment_time + timedelta(minutes=1)
    forecast_publication.confirm_publication(archive, clock=lambda: absence_published)
    commit_report(archive, (absence_published + timedelta(seconds=1)).isoformat())
    run, batches, files = cloud_predict._read_frozen_run(archive, RUN, require_publication=True)
    # A receipt from the future cannot supply an input to the background job.
    assert not cloud_predict._read_frozen_absences(archive, run, batches, files)
    monkeypatch.setattr(cloud_predict, "_now", lambda: absence_published + timedelta(seconds=2))
    rosters = cloud_predict._read_frozen_absences(archive, run, batches, files)
    assert set(rosters) == {batch["batch_id"] for batch in batches}

    before = {name: (archive / name).read_bytes() for name in files}
    run = cloud_predict.run_goal_pricing(archive, RUN, state, code_sha="a" * 40, release=release)
    docs = {
        day: json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        for day, entry in run["forecasts"].items()
    }
    for day, entry in run["forecasts"].items():
        assert {"experimental_path", "absences_path", "web_facts_path"} <= entry.keys()
        document = docs[day]
        assert document["schema_version"] == 3
        assert document["model_version"] == "t142-v1"
        variant = document["absence_variant"]
        assert variant["model_version"] == "t148-v1"
        assert variant["status"] == "complete"
        assert variant["training_absence_rows"] == training_absence_rows
        absence = json.loads(before[entry["absences_path"]])
        assert all(match["model_used"] is False for match in absence["matches"].values())
        originals = {row["match_id"]: row for row in document["predictions"]}
        for row in variant["predictions"]:
            original = originals[row["match_id"]]
            if row["match_id"] == LISTED_TARGET:
                frozen = absence["matches"][LISTED_TARGET]
                for side in ("home", "away"):
                    evidence = row["absences"][side]
                    assert evidence["missing_n"] == frozen[side]["missing_n"]
                    assert evidence["captured_utc"] == CAPTURE.isoformat()
                    assert evidence["source"] == "captured"
                    assert evidence["expected_goals_delta"] == pytest.approx(
                        row[f"expected_{side}_goals"] - original[f"expected_{side}_goals"]
                    )
            elif row["match_id"] == UNLISTED_TARGET:
                assert row["absences"]["reason"] == "没查到名单，未调整"
                for field in (
                    "probabilities",
                    "score_matrix",
                    "expected_home_goals",
                    "expected_away_goals",
                ):
                    assert json.dumps(row[field], allow_nan=False) == json.dumps(
                        original[field], allow_nan=False
                    )
    assert {LISTED_TARGET, UNLISTED_TARGET} <= {
        row["match_id"] for doc in docs.values() for row in doc["absence_variant"]["predictions"]
    }

    generated = max(datetime.fromisoformat(doc["generated_utc"]) for doc in docs.values())
    commit_report(archive, (generated + timedelta(seconds=1)).isoformat())
    forecast_publication.confirm_publication(
        archive, clock=lambda: generated + timedelta(seconds=2), goal_pricing_run=RUN
    )
    commit_report(archive, (generated + timedelta(seconds=3)).isoformat())
    published = tmp_path / "published"
    git(tmp_path, "clone", "--branch", "data/football-feeds", str(remote), str(published))
    assert forecast_archive.verify_forecasts(
        published, require_goal_pricing_receipts=True, require_web_facts_receipts=True
    )
    assert {name: (published / name).read_bytes() for name in before} == before
    assert (state / "zucai.db").read_bytes() == frozen_db
