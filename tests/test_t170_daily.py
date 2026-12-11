"""Frozen export, real worker, and prior-model routing using offline personnel samples."""

import json
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_injuries_storage import document as injury_document
from test_stats_rows import LocalRelease
from test_t141_people_store import content
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t164_version_parameters import selected_document
from zucai import cloud_predict
from zucai.absences import validate_apif_document
from zucai.cloud_feeds import archive_info, digest, export_feeds
from zucai.db import get_engine, session_scope
from zucai.digest_views import formal_fallback_lines
from zucai.forecast_archive import _validate_formal_goal
from zucai.formal_model import load_formal_model
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_report import verify_team_output
from zucai.predict.goal_pricing.t170_selection import tune_turnover
from zucai.predict.goal_pricing.version_parameters import write_version_parameters
from zucai.sources.base import RawStore
from zucai.stats_audit import AUDIT_FILE, write_audit
from zucai.stats_people_identity import APPROVAL_SNAPSHOT
from zucai.stats_people_rows import PEOPLE_MANIFEST, publish_people_rows
from zucai.stats_people_store import ingest_people, migrate_people

_T148_SHA = "e37857b877088593bcc246a29d4135f537577d0a164fcb0307511f14e0c36574"
_T164_SHA = "7b2f0a4daf9dd62f4b5a15ef15a31984db1c42b6ecb564892550f05da3b1f29b"
_INJURED_MATCH = "jc:t17-today"


def _configure_formal(tmp_path, monkeypatch, version, *, full_profile):
    base = selected_document() | {"model_version": "t164-v1"}
    if full_profile:
        base["metric_profile"] = FULL_METRIC_PROFILE
    write_version_parameters(tmp_path / "goal_pricing_t164-v1.json", base)
    choice, _, losses = tune_turnover(
        base["selected_configuration"], lambda candidates: [1.0 for _ in candidates]
    )
    turnover = dict(
        mode=choice.mode,
        threshold=choice.threshold,
        discount=choice.discount,
        coefficients={},
        selection_losses=losses,
    )
    new = base | {"model_version": "t170-v1", "turnover": turnover}
    write_version_parameters(tmp_path / "goal_pricing_t170-v1.json", new)
    pointer = tmp_path / "formal_model.json"
    pointer.write_text(
        json.dumps(
            dict(
                formal="goal-pricing",
                version=version,
                changed_on="2026-11-02",
                reason="T170 offline fixture",
                **({"previous": "t164-v1"} if version == "t170-v1" else {}),
            )
        )
    )
    monkeypatch.setattr(
        cloud_predict, "load_formal_model", lambda **_: load_formal_model(path=pointer)
    )


def _add_cutoff_injuries(database):
    engine = get_engine(database)
    with session_scope(engine) as session:
        match = session.get(Match, _INJURED_MATCH)
        kickoff = match.kickoff_utc
        session.add(
            ApifFixtureIndex(
                provider_fixture_id="100",
                match_id=match.match_id,
                league=match.league,
                provider_league_id=39,
                season=2026,
                kickoff_utc=kickoff,
                home_provider_id=1,
                away_provider_id=2,
                home_team_id=match.home_team_id,
                away_team_id=match.away_team_id,
                captured_utc=NOW - timedelta(days=1),
                availability_basis="captured",
                raw_sha256="a" * 64,
                raw_location="fixture-context",
                parser_version="t170-offline",
                evidence={
                    "fixture": {
                        "fixture": {"id": 100, "date": kickoff, "status": {"short": "NS"}},
                        "league": {"id": 39, "season": 2026},
                        "teams": {"home": {"id": 1}, "away": {"id": 2}},
                    },
                },
            )
        )
    engine.dispose()
    page = injury_document()
    page["parameters"]["season"] = "2026"
    for injury in page["response"]:
        injury["fixture"]["date"] = kickoff
        injury["league"]["season"] = 2026
    storage = RawStore(database.parent / "raw")
    only_questionable = [injury for injury in page["response"] if injury["player"]["id"] == 11]
    for captured, rows in (
        (NOW, page["response"]),
        (NOW + timedelta(microseconds=1), only_questionable),
    ):
        path = storage.save(
            "api-football",
            "injuries",
            json.dumps(dict(page, response=rows, results=len(rows))).encode(),
            "json",
            captured_at=captured,
            status_code=200,
            url="https://v3.football.api-sports.io/injuries?league=39&season=2026",
        )
        ingest_injuries(database, path, league_id=39, season=2026, daily=True)


def _add_people(archive, tmp_path, release, mode):
    database = tmp_path / "seed.db"
    capture = NOW if mode == "after_cutoff" else NOW - timedelta(days=1)
    if mode == "empty":
        engine = get_engine(database)
        migrate_people(engine)
        engine.dispose()
    elif mode != "missing":
        engine = get_engine(database)
        migrate_people(engine)
        raw = content("transfers-47")
        with session_scope(engine) as session:
            observed = ingest_people(
                session,
                raw,
                endpoint="transfers",
                provider_team_id=47,
                captured_utc=capture,
                raw_sha256=sha256(raw).hexdigest(),
                raw_location="fixture/transfers-47.json",
                initial_capture_utc=capture,
                bootstrap=True,
            )
            assert observed["inserted"] == 17
        engine.dispose()
    if mode == "missing":
        return
    write_audit(
        tmp_path / AUDIT_FILE,
        [
            dict(
                endpoint="transfers",
                record_key=f"team:47:capture:{capture.isoformat()}",
                outcome="ok",
                captured_utc=capture.isoformat(),
            )
        ],
    )
    publish_people_rows(
        database,
        tmp_path / "people-shards",
        release=release,
        tag="stats-raw-202611",
        run_id="t170-offline",
    )
    export_feeds(database, archive, NOW.date(), "t170-seed")
    assert digest(archive / APPROVAL_SNAPSHOT) == archive_info(archive)["files"][APPROVAL_SNAPSHOT]
    if mode == "bad_hash":
        path = archive / PEOPLE_MANIFEST
        block = json.loads(path.read_bytes())
        block["shards"]["player_transfers"]["sha256"] = "f" * 64
        path.write_text(json.dumps(block))
        feed = archive / "feed_manifest.json"
        document = json.loads(feed.read_bytes())
        document["files"][PEOPLE_MANIFEST] = digest(path)
        feed.write_text(json.dumps(document))


@pytest.mark.parametrize(
    ("mode", "reason", "full_profile"),
    [
        ("missing", "turnover_manifest_missing", False),
        ("bad_hash", "turnover_data_invalid", False),
        ("empty", "turnover_data_empty", False),
        ("after_cutoff", "turnover_capture_after_cutoff", False),
        ("valid", None, False),
        pytest.param("valid", None, True, id="valid-full"),
    ],
)
def test_t170_actual_worker_and_prior_model_fallback(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
    mode,
    reason,  # noqa: F811
    full_profile,
):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    if full_profile:
        _add_cutoff_injuries(tmp_path / "seed.db")
    _add_release_technical_rows(archive, tmp_path, release)
    _add_people(archive, tmp_path, release, mode)
    prepare_remote(archive, (NOW - timedelta(minutes=2)).isoformat())
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    original = cloud_predict._goal_worker

    def clocked_worker(directory, request, timeout):
        request["generated_utc"] = NOW.isoformat()
        return original(directory, request, timeout)

    monkeypatch.setattr(cloud_predict, "_goal_worker", clocked_worker)
    _configure_formal(tmp_path, monkeypatch, "t170-v1", full_profile=full_profile)

    def run(run_id):
        return cloud_predict.run(
            archive,
            params,
            run_id,
            production_state=tmp_path / run_id,
            technical_cache=release.root,
        )

    result = run("t170-test")
    assert result.get("formal_fallback_reason") == reason
    if reason:
        assert result["formal_model_version"] == "t164-v1"
        assert reason in "".join(formal_fallback_lines(result))
        for entry in result["forecasts"].values():
            frozen = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
            assert "people_manifest_sha256" not in frozen
    else:
        assert result["formal_model_version"] == "t170-v1"
        pointer = tmp_path / "formal_model.json"
        control = json.loads(pointer.read_bytes())
        control["version"] = control.pop("previous")
        pointer.write_text(json.dumps(control))
        plain = run("t164-control")
        forecast_rows = 0
        saw_injured_match = False
        for day, entry in result["forecasts"].items():
            new = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
            old = json.loads((archive / plain["forecasts"][day]["goal_pricing_path"]).read_bytes())
            verify_team_output(new)
            assert new["people_manifest_sha256"] == digest(archive / PEOPLE_MANIFEST)
            published = json.loads((archive / entry["path"] / "forecast.json").read_bytes())
            if full_profile:
                assert published["metric_profile"] == FULL_METRIC_PROFILE
                _validate_formal_goal(new, published, result)
                for tampered in (
                    dict(published, metric_profile=LEGACY_METRIC_PROFILE),
                    dict(
                        published,
                        models=[dict(published["models"][0], people_manifest_sha256="f" * 64)],
                    ),
                ):
                    with pytest.raises(ValueError, match="数据快照与附件不符"):
                        _validate_formal_goal(new, tampered, result)
                injury = json.loads((archive / entry["absences_path"]).read_bytes())
                assert validate_apif_document(injury, published, result["run_id"]) == injury
                if any(row["match_id"] == _INJURED_MATCH for row in published["predictions"]):
                    snapshot = injury["matches"][_INJURED_MATCH]
                    assert snapshot["page"]["collected_utc"] == NOW.isoformat()
                    assert snapshot["home"]["missing_n"] == 2
                    assert snapshot["model_used"]
                    with pytest.raises(ValueError, match="缺阵冻结文件"):
                        validate_apif_document(
                            injury,
                            {k: v for k, v in published.items() if k != "metric_profile"},
                            result["run_id"],
                        )
            else:
                assert "metric_profile" not in published
            for new_row, old_row in zip(
                new["absence_variant"]["predictions"],
                old["absence_variant"]["predictions"],
                strict=True,
            ):
                if old_row["status"] != "predicted":
                    continue
                forecast_rows += 1
                assert (
                    new_row["t170_inputs"]["people_manifest_sha256"]
                    == new["people_manifest_sha256"]
                )
                if full_profile and new_row["match_id"] == _INJURED_MATCH:
                    saw_injured_match = True
                    assert new_row["t164_inputs"]["absence"]["home"] == {
                        "known": True,
                        "missing_n": 2,
                    }
                    assert new_row["absences"]["home"]["captured_utc"] == NOW.isoformat()
                for field in ("score_matrix", "probabilities", "t164_inputs"):
                    assert (
                        json.dumps(new_row[field]).encode() == json.dumps(old_row[field]).encode()
                    )
        assert forecast_rows > 0
        assert saw_injured_match == full_profile
    evidence = reason or "same score matrices and four markets"
    print(f"{mode}: {result['formal_model_version']}, {evidence}")


def test_t170_legacy_parameters_exact_hash():
    directory = Path(__file__).resolve().parents[1] / "data/model"
    assert sha256((directory / "goal_pricing.json").read_bytes()).hexdigest() == _T148_SHA
    assert sha256((directory / "goal_pricing_t164-pre.json").read_bytes()).hexdigest() == _T164_SHA
