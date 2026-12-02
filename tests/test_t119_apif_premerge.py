"""Synthetic APIF originals exercise the premerge command without provider I/O."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parents[1] / "data/fixtures/t119/premerge"


def _run(root):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "zucai.sources.apif_premerge_check",
            "--archive",
            str(root),
            "--leagues",
            "90,66,18,3",
            "--aliases-file",
            str(root / "aliases.json"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def _hashes(root):
    return {
        path.relative_to(root): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    archive = shutil.copytree(FIXTURE, tmp_path_factory.mktemp("premerge") / "archive")
    before = _hashes(archive)
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    assert _hashes(archive) == before
    return json.loads(result.stdout)


def _leads(report, kind):
    return [lead for lead in report["leads"] if lead["kind"] == kind]


def _match_ids(lead):
    return [fixture["match_id"] for fixture in lead["fixtures"]]


def test_premerge_checks_formal_candidates_and_returns_read_only_leads(report):
    assert report["requests"] == 0
    assert report["identity_conclusions"] == []
    assert report["coverage"]["originals_read"] == 5
    assert report["coverage"]["missing_selected_leagues"] == []
    assert {row["team_id"] for row in report["candidates"]} == {
        "196",
        "200",
        "201",
        "202",
        "203",
        "204",
        "205",
        "206",
        "208",
        "211",
    }


def test_country_and_confederation_leads_use_formal_origin(report):
    leads = _leads(report, "geography_conflict")
    assert {
        (lead["team_id"], lead["origin_country"], lead["competition_code"]) for lead in leads
    } == {
        ("196", "Netherlands", "66"),
        ("211", "Portugal", "18"),
    }
    assert {_match_ids(lead)[0] for lead in leads} == {"apif:6601", "apif:1801"}


def test_distinct_opponents_use_same_round_and_ignore_canceled_matches(report):
    assert [
        (lead["team_id"], _match_ids(lead))
        for lead in _leads(report, "same_round_multiple_opponents")
    ] == [("208", ["apif:9002", "apif:9003"])]


def test_short_rest_compares_played_fixtures_across_leagues_below_44_hours(report):
    assert [
        (lead["team_id"], lead["hours"], _match_ids(lead)) for lead in _leads(report, "short_rest")
    ] == [("208", 43.0, ["apif:8904", "apif:9002"])]


def test_home_city_anomaly_uses_repeated_domestic_source_venues(report):
    assert [
        (lead["team_id"], lead["habitual_city"], lead["city"], _match_ids(lead))
        for lead in _leads(report, "unusual_home_city")
    ] == [("208", "Emmen", "Andere Stad", ["apif:9001"])]


def test_elimination_uses_actual_tie_winner_and_requires_two_valid_legs(report):
    assert {
        lead["team_id"]: (lead["decided_by"], _match_ids(lead))
        for lead in _leads(report, "appearance_after_elimination")
    } == {
        "203": ("aggregate", ["apif:3041", "apif:3042", "apif:3043"]),
        "205": ("shootout", ["apif:3061", "apif:3062", "apif:3063"]),
        "208": ("score", ["apif:9001", "apif:9002"]),
    }


def test_missing_original_is_visible_separately_from_identity_leads(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    next(archive.rglob("fixtures_*000066.json")).unlink()
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    raw = json.loads(result.stdout)
    assert raw["coverage"]["missing_selected_leagues"] == ["66"]
    assert [issue["reason"] for issue in raw["coverage"]["issues"]] == ["original_missing"]
    assert all(lead["team_id"] != "196" for lead in raw["leads"])


def _archive_original(root, body, url, relative, fetched="2025-12-01T11:00:00Z"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(body).encode()
    path.write_bytes(raw)
    path.with_suffix(".json.meta.json").write_text(
        json.dumps(
            dict(
                url=url,
                status_code=200,
                fetched_at_utc=fetched,
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        ),
        encoding="utf-8",
    )


def test_daily_original_is_read_alongside_backfill_originals(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    original = next(archive.rglob("fixtures_*000066.json"))
    body = json.loads(original.read_bytes())
    original.unlink()
    original.with_suffix(".json.meta.json").unlink()
    body["parameters"] = {"date": "2025-10-20"}
    _archive_original(
        archive,
        body,
        "https://v3.football.api-sports.io/fixtures?date=2025-10-20",
        "state/catalogue/t119-daily/api-football/2025-12-01/fixtures_daily.json",
    )
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["coverage"]["originals_read"] == 5
    assert {lead["team_id"] for lead in _leads(report, "geography_conflict")} == {"196", "211"}


def test_newer_original_can_remove_candidate_when_provider_corrects_both_sides(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    original = next(archive.rglob("fixtures_*000066.json"))
    body = json.loads(original.read_bytes())
    body["response"][0]["teams"]["home"]["id"] = 699
    _archive_original(
        archive,
        body,
        "https://v3.football.api-sports.io/fixtures?league=66&season=2025",
        str(original.relative_to(archive).with_name("fixtures_newer.json")),
    )
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["coverage"]["originals_read"] == 6
    assert all(candidate["team_id"] != "196" for candidate in report["candidates"])


def test_archive_binding_covers_already_merged_id_absent_from_formal_aliases(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    path = archive / "state/teams.jsonl"
    path.write_text(json.dumps([1, "Prior Team", '["apif:荷兰杯:team:299"]']) + "\n")
    manifest = dict(
        version=2,
        created_utc="2025-12-02T12:00:00Z",
        counts={"teams": 1},
        columns={"teams": ["id", "name", "aliases"]},
        files={str(key): value for key, value in _hashes(archive).items()},
    )
    (archive / "feed_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    prior = next(candidate for candidate in report["candidates"] if candidate["team_id"] == "299")
    assert prior["canonical"] == "Prior Team"
    assert prior["target_match_ids"] == ["apif:9008"]
    assert prior["candidate_basis"] == "archived_binding"


def test_ordinal_final_round_labels_are_recognized_as_knockout(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    original = next(archive.rglob("fixtures_*000090.json"))
    body = json.loads(original.read_bytes())
    body["response"][0]["league"]["round"] = "8th Finals"
    body["response"][1]["league"]["round"] = "Quarter-finals"
    _archive_original(
        archive,
        body,
        "https://v3.football.api-sports.io/fixtures?league=90&season=2025",
        str(original.relative_to(archive).with_name("fixtures_knockout.json")),
    )
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    lead = next(x for x in _leads(report, "appearance_after_elimination") if x["team_id"] == "208")
    assert _match_ids(lead) == ["apif:9001", "apif:9002"]


def test_historical_afc_cup_inter_zonal_round_uses_aggregate(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    original = next(archive.rglob("fixtures_*000003.json"))
    body = json.loads(original.read_bytes())
    body["parameters"] = {"league": "18", "season": "2018"}
    body["response"] = [
        row for row in body["response"] if row["fixture"]["id"] in {3041, 3042, 3043}
    ]
    body["results"] = 3
    for row, stage in zip(
        body["response"],
        ["Inter-zonal Semi-finals"] * 2 + ["Inter-zonal Finals"],
        strict=True,
    ):
        row["league"] = {"id": 18, "season": 2018, "round": stage}
        row["fixture"]["id"] += 10000
    _archive_original(
        archive,
        body,
        "https://v3.football.api-sports.io/fixtures?league=18&season=2018",
        str(original.relative_to(archive).with_name("fixtures_inter_zonal.json")),
    )
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    lead = next(
        x for x in _leads(report, "appearance_after_elimination") if x["target_code"] == "18"
    )
    assert lead["decided_by"] == "aggregate"
    assert _match_ids(lead) == ["apif:13041", "apif:13042", "apif:13043"]


def test_existing_binding_name_disagreement_does_not_hide_fixture_leads(tmp_path):
    archive = shutil.copytree(FIXTURE, tmp_path / "archive")
    path = archive / "state/teams.jsonl"
    path.write_text(json.dumps([1, "Emmen", '["apif:荷兰杯:team:208"]']) + "\n")
    manifest = dict(
        version=2,
        created_utc="2025-12-02T12:00:00Z",
        counts={"teams": 1},
        columns={"teams": ["id", "name", "aliases"]},
        files={str(key): value for key, value in _hashes(archive).items()},
    )
    (archive / "feed_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = _run(archive)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    candidate = next(row for row in report["candidates"] if row["team_id"] == "208")
    assert candidate["canonical"] is None
    assert candidate["archived_canonicals"] == ["Emmen"]
    assert candidate["formal_canonicals"] == ["埃门"]
    assert any(lead["team_id"] == "208" for lead in _leads(report, "appearance_after_elimination"))
