"""T112 offline archive, timeout recovery, and paper selection contracts."""

import copy
import json
import shutil
import sys
from collections import defaultdict
from datetime import date, timedelta

import pytest

from forecast_publication_support import confirm_fixture
from test_injuries_storage import document as injury_page
from test_parlay_archive import DAY, RUN, STAMP
from test_parlay_archive import archive_setup as archive_setup
from test_stats_rows import LocalRelease
from zucai import (
    cloud_predict,
    digest_absences,
    experimental_archive,
    forecast_archive,
    forecast_publication,
)
from zucai.cloud_feeds import archive_info, digest, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match
from zucai.parlay.single_double import build
from zucai.predict.experiments.parallel import raw_json, sha
from zucai.scoreboard.score import instant
from zucai.sources.base import RawStore
from zucai.stats_rows import publish_rows


class ExperimentTimeout(BaseException):
    pass


def _seed_absences(database, sample, tmp_path, *, scopes=None):
    templates = injury_page()["response"]
    captures = defaultdict(list)
    engine = get_engine(database)
    with session_scope(engine) as session:
        for index, game in enumerate(sample["identities"].values(), 100):
            code, league = (scopes or {}).get(game["match_id"], (39, game["league"]))
            session.get(Match, game["match_id"]).league = league
            teams = {side: {"id": game[f"{side}_team_id"]} for side in ("home", "away")}
            raw = dict(
                fixture=dict(id=index, date=game["kickoff_utc"], status=dict(short="NS")),
                league=dict(id=code, season=2026),
                teams=teams,
            )
            session.add(
                ApifFixtureIndex(
                    provider_fixture_id=str(index),
                    provider_league_id=str(code),
                    season=2026,
                    match_id=game["match_id"],
                    league=league,
                    kickoff_utc=game["kickoff_utc"],
                    home_team_id=game["home_team_id"],
                    away_team_id=game["away_team_id"],
                    home_provider_id=str(teams["home"]["id"]),
                    away_provider_id=str(teams["away"]["id"]),
                    captured_utc="2026-11-05T00:00:00+00:00",
                    available_utc="2026-11-05T00:00:00+00:00",
                    availability_basis="captured",
                    raw_sha256="a" * 64,
                    raw_location="offline-t112-fixture",
                    parser_version="t112-test",
                    evidence=dict(fixture=raw),
                )
            )
            for template in templates:
                side = "home" if template["team"]["id"] == 1 else "away"
                row = copy.deepcopy(template)
                row["fixture"].update(id=index, date=game["kickoff_utc"])
                row["league"].update(id=code, season=2026)
                row["team"].update(id=teams[side]["id"])
                captures[code].append(row)
    engine.dispose()
    captured = instant("2026-11-05T12:00:00Z")
    for code, response in captures.items():
        if code == 848:
            continue  # The observed provider catalogue has no injury source for this league.
        page = injury_page()
        page["parameters"].update(league=str(code), season="2026")
        page.update(response=response, results=len(response))
        raw_path = RawStore(tmp_path / "raw").save(
            "api-football",
            "injuries",
            json.dumps(page).encode(),
            "json",
            captured_at=captured,
            status_code=200,
            url=f"https://v3.football.api-sports.io/injuries?league={code}&season=2026",
        )
        assert ingest_injuries(database, raw_path, league_id=code, season=2026, daily=True)[
            "inserted"
        ] == len(response)


def _production_state(archive, state):
    database = state / "zucai.db"
    restore_feeds(archive, database)
    manifest = forecast_archive.verify_forecasts(archive)
    run = manifest["runs"][RUN]
    run.update(
        training_cutoff_utc=run["generated_utc"],
        database_sha256=digest(database),
        feed_manifest_sha256=digest(archive / "feed_manifest.json"),
    )
    latest_path = archive / forecast_archive.LATEST
    latest = json.loads(latest_path.read_bytes())
    for league, training in run["leagues"].items():
        training["training_database_sha256"] = run["database_sha256"]
        latest["models"][league] = training
    forecast_archive._write(latest_path, latest)
    manifest["files"][forecast_archive.LATEST] = digest(latest_path)
    forecast_archive._write(archive / forecast_archive.MANIFEST, manifest)
    return run, database


def _attachment(archive, run, day, key):
    return json.loads((archive / run["forecasts"][day][key]).read_bytes())


def _protected_bytes(archive):
    return {
        path: path.read_bytes()
        for name in ("forecast.json", "experimental.json")
        for path in archive.rglob(name)
    }


def _picks(document):
    return [
        (
            group["group_id"],
            group["match_ids"],
            group["single_selection"],
            group["double_selections"],
        )
        for group in document["groups"]
    ]


def test_timeout_recovers_same_verified_page_for_absences_and_parlay(
    archive_setup, tmp_path, monkeypatch
):
    from zucai import source_version_training

    archive, source, sample = archive_setup
    _seed_absences(source, sample, tmp_path)
    release = LocalRelease(tmp_path / "release")
    publish_rows(source, tmp_path / "rows", release=release, tag="stats-raw-202611", run_id=RUN)
    export_feeds(source, archive, date(2026, 11, 6), RUN)
    state = tmp_path / "production-state"
    run, database = _production_state(archive, state)

    monkeypatch.setattr(cloud_predict, "_now", lambda: instant(STAMP))
    monkeypatch.setattr(source_version_training, "train_candidates", lambda *a, **k: ([], {}, None))
    original_freeze = experimental_archive.freeze_parallel
    monkeypatch.setattr(
        experimental_archive,
        "freeze_parallel",
        lambda *a, **k: original_freeze(*a, **k, release_factory=lambda: release),
    )

    def timeout(*args, **kwargs):
        raise ExperimentTimeout

    monkeypatch.setattr(experimental_archive, "compute", timeout)
    protected = _protected_bytes(archive)
    batches = cloud_predict._resume_run(archive, RUN, state)[2]
    with pytest.raises(ExperimentTimeout):
        cloud_predict._freeze_additions(
            archive, tmp_path, database, archive_info(archive), batches, run, {}, state=state
        )
    assert release.downloads  # The fixture shards and complete-page receipt really restored.
    assert not list(archive.rglob("absences.json"))
    finished = cloud_predict.record_experiment_unavailable(
        archive, RUN, state, reason="experiment_timeout"
    )
    assert all(path.read_bytes() == raw for path, raw in protected.items())
    absence = _attachment(archive, finished, DAY, "absences_path")
    parlay = _attachment(archive, finished, DAY, "parlay_path")
    baseline = build(**dict(sample, injuries={}))
    assert len(baseline["groups"]) == 3
    assert _picks(parlay) == _picks(baseline)
    assert {group["injury_coverage"] for group in parlay["groups"]} == {"complete"}
    for match in parlay["boards"][0]["matches"]:
        recorded = absence["matches"][match["match_id"]]
        assert recorded["identity_path"] == "index"
        assert recorded["page"]["collected_utc"] == "2026-11-05T12:00:00+00:00"
        assert recorded["model_used"] is False
        for side, count in [("home", 2), ("away", 1)]:
            assert match["injuries"][side]["confirmed_injured_out"] == recorded[side]["missing_n"]
            assert recorded[side]["missing_n"] == count
            assert len(recorded[side]["records"]) == (3 if side == "home" else 1)


def test_catalogue_absence_freeze_and_digest_keep_same_legacy_paper(
    archive_setup, tmp_path, monkeypatch
):
    from zucai import source_version_training

    archive, source, sample = archive_setup
    champions, europa, conference = "jc:t45-1", "jc:t45-2", "jc:t45-3"
    scopes = {champions: (2, "欧冠"), europa: (3, "欧罗巴"), conference: (848, "欧协联")}
    _seed_absences(source, sample, tmp_path, scopes=scopes)
    release = LocalRelease(tmp_path / "release")
    publish_rows(source, tmp_path / "rows", release=release, tag="stats-raw-202611", run_id=RUN)
    export_feeds(source, archive, date(2026, 11, 6), RUN)
    state = tmp_path / "production-state"
    run, database = _production_state(archive, state)
    monkeypatch.setattr(cloud_predict, "_now", lambda: instant(STAMP))
    monkeypatch.setattr(source_version_training, "train_candidates", lambda *a, **k: ([], {}, None))
    original_freeze = experimental_archive.freeze_parallel
    monkeypatch.setattr(
        experimental_archive,
        "freeze_parallel",
        lambda *a, **k: original_freeze(*a, **k, release_factory=lambda: release),
    )

    def timeout(*args, **kwargs):
        raise ExperimentTimeout

    monkeypatch.setattr(experimental_archive, "compute", timeout)
    _, _, batches = cloud_predict._resume_run(archive, RUN, state)
    protected = _protected_bytes(archive)
    with pytest.raises(ExperimentTimeout):
        cloud_predict._freeze_additions(
            archive, tmp_path, database, archive_info(archive), batches, run, {}, state=state
        )
    assert release.downloads
    assert not list(archive.rglob("absences.json"))
    payload = json.loads((state / "parlay-injuries.json").read_bytes())["payload"]
    staged = payload["batches"][sample["batch"]["batch_id"]]
    assert set(staged["catalogue_matches"]) == {champions, europa}

    # Replay the same frozen batch from an old-format stage, with the optional
    # catalogue field absent. Use its archived bytes as the compatibility baseline.
    old_archive = tmp_path / "old-archive"
    old_state = tmp_path / "old-production-state"
    shutil.copytree(archive, old_archive)
    shutil.copytree(state, old_state)
    del staged["catalogue_matches"]
    (old_state / "parlay-injuries.json").write_bytes(
        raw_json(dict(payload=payload, sha256=sha(payload)))
    )
    old_run = cloud_predict.record_experiment_unavailable(
        old_archive, RUN, old_state, reason="experiment_timeout"
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_predict",
            "experiment-unavailable",
            "--archive",
            str(archive),
            "--run-id",
            RUN,
            "--production-state",
            str(state),
            "--reason",
            "experiment_timeout",
        ],
    )
    cloud_predict.main()
    confirm_fixture(archive, published=STAMP)
    manifest = forecast_archive.verify_forecasts(archive)
    finished = manifest["runs"][RUN]
    entry = finished["forecasts"][DAY]
    original = old_run["forecasts"][DAY]
    assert (archive / entry["parlay_path"]).read_bytes() == (
        old_archive / original["parlay_path"]
    ).read_bytes()
    assert all(path.read_bytes() == raw for path, raw in protected.items())

    matches = _attachment(archive, finished, DAY, "absences_path")["matches"]
    old_matches = _attachment(old_archive, old_run, DAY, "absences_path")["matches"]
    for match_id, match in matches.items():
        if match_id in {champions, europa}:
            assert match["home"]["status"] == match["away"]["status"] == "已列出"
            assert (match["home"]["missing_n"], match["away"]["missing_n"]) == (2, 1)
            assert match["page"]["collected_utc"] == "2026-11-05T12:00:00+00:00"
            assert old_matches[match_id]["home"]["reason_code"] == "no_injury_source_for_league"
        else:
            assert raw_json(match) == raw_json(old_matches[match_id])
    assert matches[conference]["home"]["reason_code"] == "no_injury_source_for_league"

    lines, hashes = digest_absences.section(
        archive,
        instant(STAMP) + timedelta(minutes=1),
        manifest=manifest,
        publications=forecast_publication.publication_times(archive, manifest),
        latest={
            row["match_id"]: dict(
                row,
                as_of_utc=sample["batch"]["as_of_utc"],
                batch_id=sample["batch"]["batch_id"],
                forecast_path=entry["path"] + "/forecast.json",
            )
            for row in sample["batch"]["predictions"]
        },
        planned_days=[DAY],
        web_enabled_at=None,
    )
    assert "6 场中接口取得 5 场，联网取得 0 场，未取得 1 场" in "\n".join(lines)
    for row in sample["batch"]["predictions"]:
        match_id = row["match_id"]
        if match_id not in scopes:
            continue
        line = next(line for line in lines if f"| {row['home']} VS {row['away']} |" in line)
        if match_id == conference:
            assert "该联赛没有接口伤停来源" in line
        else:
            assert "接口 11-05 20:00" in line
            for side in ("home", "away"):
                for player in matches[match_id][side]["records"]:
                    if player["status"] == "确定缺阵":
                        assert player["player_name"] in line
    assert hashes == {entry["absences_path"]: manifest["files"][entry["absences_path"]]}


@pytest.mark.parametrize("staged_state", ["missing", "invalid_json", "incomplete_match"])
def test_no_staged_rows_freezes_unknown_with_publication_and_retry(
    archive_setup, tmp_path, staged_state
):
    archive, _, sample = archive_setup
    state = tmp_path / "production-state"
    _production_state(archive, state)
    state_path = state / "parlay-injuries.json"
    if staged_state == "invalid_json":
        state_path.write_text("{")
    elif staged_state == "incomplete_match":
        batches = cloud_predict._resume_run(archive, RUN, state)[2]
        staged = {
            batch["batch_id"]: dict(as_of_utc=batch["as_of_utc"], matches={}) for batch in batches
        }
        staged[sample["batch"]["batch_id"]]["matches"]["jc:t45-1"] = {"home": {}}
        state_path.write_text(json.dumps(dict(run_id=RUN, batches=staged)))
    finished = cloud_predict.record_experiment_unavailable(
        archive, RUN, state, reason="experiment_timeout"
    )
    manifest = forecast_archive.verify_forecasts(archive)
    entry = finished["forecasts"][DAY]
    assert "parlay_path" in entry
    path = archive / entry["absences_path"]
    raw = path.read_bytes()
    assert manifest["files"][entry["absences_path"]] == digest(path)
    assert (entry, entry["absences_path"], "absences_") in list(
        forecast_publication.candidates(manifest)
    )
    docs = json.loads(raw)["matches"]
    assert set(docs) == set(sample["identities"])
    assert {data[side]["reason_code"] for data in docs.values() for side in ("home", "away")} == {
        "rows_restore_failed"
    }
    assert all(
        data[side]["missing_n"] is None for data in docs.values() for side in ("home", "away")
    )
    cloud_predict.record_experiment_unavailable(archive, RUN, state, reason="experiment_timeout")
    assert path.read_bytes() == raw
    assert forecast_archive.verify_forecasts(archive) == manifest


def test_absences_receipt_requires_confirmation_after_generation(
    archive_setup, tmp_path, monkeypatch
):
    archive, _, _ = archive_setup
    state = tmp_path / "production-state"
    _production_state(archive, state)
    attachment_time = instant(STAMP) + timedelta(minutes=1)
    monkeypatch.setattr(cloud_predict, "_now", lambda: attachment_time)
    run = cloud_predict.record_experiment_unavailable(
        archive, RUN, state, reason="experiment_timeout"
    )
    paths = {entry["absences_path"] for entry in run["forecasts"].values()}

    def git_evidence(_archive, hashes, *, published_ref):
        return {
            name: dict(
                candidate_path=name, candidate_sha256=sha, commit="c" * 40, ref=published_ref
            )
            for name, sha in hashes.items()
        }

    monkeypatch.setattr(forecast_publication, "git_evidence", git_evidence)
    assert paths.isdisjoint(
        forecast_publication.confirm_publication(archive, clock=lambda: instant(STAMP))
    )
    confirmation_time = attachment_time + timedelta(minutes=1)
    confirmed = forecast_publication.confirm_publication(archive, clock=lambda: confirmation_time)
    assert paths <= set(confirmed)
    manifest = forecast_archive.verify_forecasts(archive)
    receipts = forecast_publication.publication_times(archive, manifest)
    for path in paths:
        assert receipts[path]["published_utc"] == confirmation_time.isoformat()
        assert receipts[path]["candidate_sha256"] == digest(archive / path)


@pytest.mark.parametrize("failure_point", ["attachment", "manifest"])
def test_failed_absences_write_rolls_back_only_one_day(
    archive_setup, tmp_path, monkeypatch, failure_point
):
    archive, _, _ = archive_setup
    state = tmp_path / "production-state"
    _production_state(archive, state)
    monkeypatch.setattr(cloud_predict, "_now", lambda: instant(STAMP))
    protected = _protected_bytes(archive)
    original_write = forecast_archive._write
    original_atomic_write = forecast_archive._atomic_write

    def fail_attachment(path, document):
        original_write(path, document)
        if path.name == "absences.json" and path.parents[2].name == DAY:
            raise OSError("offline partial attachment write")

    def fail_manifest(path, raw):
        original_atomic_write(path, raw)
        entry = json.loads(raw)["runs"][RUN]["forecasts"][DAY]
        if "absences_path" in entry:
            raise OSError("offline manifest replacement failure")

    with monkeypatch.context() as fault:
        if failure_point == "attachment":
            fault.setattr(forecast_archive, "_write", fail_attachment)
        else:
            fault.setattr(forecast_archive, "_atomic_write", fail_manifest)
        partial = cloud_predict.record_experiment_unavailable(
            archive, RUN, state, reason="experiment_timeout"
        )
    entry, other = (partial["forecasts"][day] for day in (DAY, "2026-11-07"))
    assert "absences_path" not in entry
    assert not (archive / entry["path"] / "absences.json").exists()
    assert "parlay_path" in entry and "experimental_path" in entry
    assert "absences_path" in other
    assert forecast_archive.verify_forecasts(archive)["runs"][RUN] == partial
    assert all(path.read_bytes() == raw for path, raw in protected.items())

    other_bytes = (archive / other["absences_path"]).read_bytes()
    complete = cloud_predict.record_experiment_unavailable(
        archive, RUN, state, reason="experiment_timeout"
    )
    assert "absences_path" in complete["forecasts"][DAY]
    assert (archive / other["absences_path"]).read_bytes() == other_bytes
    assert all(path.read_bytes() == raw for path, raw in protected.items())
