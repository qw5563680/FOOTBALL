"""Verify the collector with constructed cases and both observed run 397 fixtures."""

import hashlib
import json
import shutil
import sqlite3
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlencode
from zipfile import ZipFile

import pytest
import responses

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from test_t139_fixture_first_batch import _accepted_fixtures, _register
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.league_registry import provider_entries
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.sources.api_football import API
from zucai.sources.apif_stats import fixture_identity, instant
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_batch_policy import POLICY, confirmed_fixture_charge
from zucai.stats_cursor import load_cursor
from zucai.stats_finished_fixtures import endpoint_view, read_batch
from zucai.stats_progress import progress_line
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import _batch_priority, plan
from zucai.stats_scope import DETAILS
from zucai.stats_storage import ingest_apif, ingest_apif_payload
from zucai.stats_tail import TailBudget

CONSTRUCTED = FIX / "t164-backfill/constructed-not-observed.json"
OBSERVED = FIX / "t164-backfill/47639144775-1.observed.json"


def table(database, name):
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        return list(db.execute(f"SELECT * FROM {name}"))


def _collect(batch, run_id, charge, endpoints="statistics,events,lineups,players", **options):
    database, archive, release, client = batch
    return collect_batch(
        database,
        archive,
        plan("2", "2024", endpoints, NOW),
        release=release,
        run_id=run_id,
        now=NOW,
        daily=True,
        client_factory=client,
        fixture_batch_charge=charge,
        **options,
    )


def _data_rows(database, name):
    excluded = {"id", "raw_sha256", "raw_location"}
    return {
        tuple(row[key] for key in row.keys() if key not in excluded)
        for row in table(database, name)
    }


def test_approved_batch_preserves_raw_provenance_and_single_parser_clocks(batch, tmp_path):
    database, archive, release, client = batch
    single_db = tmp_path / "single/data" / database.name
    single_archive = tmp_path / "single/archive"
    shutil.copytree(database.parent, single_db.parent)
    shutil.copytree(archive, single_archive)
    raw = CONSTRUCTED.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", body=raw)
        report = _collect(batch, "t164-batch-evidence", 2)
        assert not report.get("archive_failed"), report
        assert report["requests"] == len(http.calls) == 1
    assert report["fixture_batch"] == {"charge": 2, "requests": 1, "quota_units": 2}
    assert [row["batch_observations"] for row in report["coverage"]["rows"]] == [2] * 4
    assert [row["requests"] for row in report["coverage"]["rows"]] == [0] * 4
    with responses.RequestsMock() as http:
        for member in json.loads(raw)["response"]:
            fixture = str(member["fixture"]["id"])
            for endpoint in DETAILS:
                sample = dict(
                    get=f"fixtures/{endpoint}",
                    parameters={"fixture": fixture},
                    errors=[],
                    paging={"current": 1, "total": 1},
                    results=len(member[endpoint]),
                    response=member[endpoint],
                )
                http.get(f"{API}/fixtures/{endpoint}?fixture={fixture}", json=sample)
        single = _collect((single_db, single_archive, release, client), "t164-single", None)
        assert not single.get("archive_failed"), single
        assert single["requests"] == len(http.calls) == 8
    restored = tmp_path / "restored" / database.name
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    for table_name in ("match_stats", "match_events", "match_lineups"):
        rows = table(database, table_name)
        assert {row["provider_fixture_id"] for row in rows} == {"102", "103"}
        assert {row["raw_sha256"] for row in rows} == {digest}
        assert _data_rows(database, table_name) == _data_rows(single_db, table_name)
        assert [dict(row) for row in rows] == [dict(row) for row in table(restored, table_name)]
        assert all(
            row["raw_location"].endswith(f"fixture={row['provider_fixture_id']}/{row['endpoint']}")
            and instant(row["captured_utc"]) == NOW
            and instant(row["available_utc"]) == NOW
            for row in rows
        )
        for row in rows:
            release_file, member = row["raw_location"].removeprefix("release:").split("#")
            with ZipFile(release.root / release_file) as bundle:
                assert bundle.read(member.split("?fixture=")[0]) == raw
    assert all(not row["captured_before_kickoff"] for row in table(database, "match_lineups"))
    assert json.loads((archive / "state/api_football_quota.json").read_bytes())["used"] == 2
    with responses.RequestsMock() as http:
        assert _collect(batch, "t164-batch-resume", 2)["requests"] == len(http.calls) == 0


def test_missing_endpoint_counts_as_empty_once(batch):
    _, archive, _, _ = batch
    body = json.loads(CONSTRUCTED.read_bytes())
    body["response"][0].pop("events")
    body["response"][1]["events"] = []
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        report = _collect(batch, "t164-batch-empty", 1, endpoints="events")
        assert report["requests"] == len(http.calls) == 1
    state = load_cursor(archive / "state/stats_backfill_cursor.json")
    assert state["empty_circuits"]["2:2024:events"]["fixture_ids"] == ["103", "102"]
    assert {entry["outcome"] for entry in state["records"].values()} == {"empty"}
    assert len({entry["reason"] for entry in state["records"].values()}) == 2
    coverage = json.loads((archive / "state/stats_coverage.json").read_bytes())
    progress = coverage["fixture_progress"]
    assert progress["current"]["pending"] == progress["history"]["pending"] == 0
    assert progress["history"]["unavailable"]["events"] == 2
    line = progress_line(progress, {}, NOW)
    assert "本赛季还差 0 场，往年还差 0 场" in line
    assert "接口不给（更早历史）：比赛事件 2 场" in line
    with responses.RequestsMock() as http:
        assert (
            _collect(batch, "t164-batch-empty-resume", 1, endpoints="events")["requests"]
            == len(http.calls)
            == 0
        )


def test_wrong_team_identity_keeps_valid_member_only_and_reports_pending(batch):
    database, archive, _, _ = batch
    body = json.loads(CONSTRUCTED.read_bytes())
    wrong = body["response"][0]["teams"]
    wrong["away"], wrong["home"] = wrong["home"], wrong["away"]
    wrong_id = str(body["response"][0]["fixture"]["id"])
    right_id = str(body["response"][1]["fixture"]["id"])
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        report = _collect(batch, "t164-wrong-id", 1, endpoints="events")
    assert report["requests"] == 1
    assert report["reason_codes"] == ["RESPONSE_INVALID"]
    assert {row["provider_fixture_id"] for row in table(database, "match_events")} == {right_id}
    state = load_cursor(archive / "state/stats_backfill_cursor.json")
    entry = state["records"][f"apif:2:2024:events:{wrong_id}:history"]
    assert "与已存记录不符" in entry["reason"]
    assert entry["raw_location"].endswith(f"?fixture={wrong_id}/events")
    assert report["stats_progress"]["history"]["pending"] == 1


@pytest.mark.parametrize("charge", [1, 2])
def test_already_imported_fixture_is_not_requested_and_reserve_is_weighted(batch, charge):
    database, archive, release, _ = batch
    source = RawStore(database.parent / "manual")
    original = json.loads((FIX / "t30/events.json").read_bytes())
    original["parameters"] = {"fixture": "103"}
    path = source.save(
        "api-football",
        "events",
        json.dumps(original).encode(),
        "json",
        captured_at=NOW,
        url=f"{API}/fixtures/events?fixture=103",
        status_code=200,
    )
    assert ingest_apif(database, path, endpoint="events", daily=True)["inserted"]
    publish_rows(
        database,
        database.parent / "assets",
        release=release,
        tag="stats-raw-202611",
        run_id="manual-single",
    )
    export_feeds(database, archive, NOW.date(), "manual-single")
    body = json.loads(CONSTRUCTED.read_bytes())
    body.update(
        results=1,
        parameters={"ids": "102"},
        response=[row for row in body["response"] if row["fixture"]["id"] == 102],
    )
    quota_path = database.parent / "state/api_football_quota.json"
    quota = json.loads(quota_path.read_bytes())
    quota_path.write_text(json.dumps(dict(quota, remaining=1000 + charge)))
    with responses.RequestsMock() as http:
        assert _collect(batch, "t164-no-room", charge + 1, endpoints="events")["requests"] == 0
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=102", json=body)
        report = _collect(batch, "t164-reserve", charge, endpoints="events")
        assert len(http.calls) == report["requests"] == 1
    assert report["remaining_quota"] == 1000
    assert report["stats_progress"]["history"]["pending"] == 0
    assert json.loads((archive / "state/api_football_quota.json").read_bytes())["used"] == charge


def test_order_prefers_current_then_season_and_competition_type():
    routes = provider_entries("apif")
    fixtures = [
        SimpleNamespace(
            league_id=league, season=season, kickoff=NOW - timedelta(days=age), fixture_id=key
        )
        for key, league, season, age in (
            ("2024 league", 39, 2024, 730),
            ("2025 cup", 2, 2025, 330),
            ("current national", 5, 2026, 1),
            ("current cup", 2, 2026, 2),
            ("current league", 39, 2026, 3),
            ("2025 league", 39, 2025, 360),
        )
    ]
    ordered = sorted(fixtures, key=lambda item: _batch_priority(item, NOW, routes))
    assert [item.fixture_id for item in ordered] == [
        "current league",
        "current cup",
        "current national",
        "2025 league",
        "2025 cup",
        "2024 league",
    ]


def test_unreviewed_policy_uses_the_existing_single_requests(batch, tmp_path):
    policy = tmp_path / "unverified.json"
    policy.write_text('{"status": "unverified"}')
    charge = confirmed_fixture_charge(policy)
    assert charge is None
    with responses.RequestsMock() as http:
        for fixture in ("102", "103"):
            sample = json.loads((FIX / "t30/events.json").read_bytes())
            sample["parameters"] = {"fixture": fixture}
            http.get(f"{API}/fixtures/events?fixture={fixture}", json=sample)
        report = _collect(batch, "t164-unreviewed", charge, endpoints="events")
        assert report["requests"] == len(http.calls) == 2
    assert "fixture_batch" not in report


def test_catalogue_unavailable_endpoint_still_stores_a_batch(batch):
    database, archive, release, client = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        for index in session.query(ApifFixtureIndex):
            game = session.get(Match, index.match_id)
            index.provider_league_id = 104
            index.league = game.league = "挪甲"
            fixture = index.evidence["fixture"]
            index.evidence = dict(
                index.evidence, fixture=dict(fixture, league=dict(fixture["league"], id=104))
            )
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "unsupported-base")
    body = json.loads(CONSTRUCTED.read_bytes())
    for member in body["response"]:
        member["league"]["id"] = 104
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        report = collect_batch(
            database,
            archive,
            plan("104", "2024", "statistics", NOW),
            release=release,
            run_id="t164-unsupported",
            now=NOW,
            daily=True,
            client_factory=client,
            fixture_batch_charge=2,
        )
        assert report["requests"] == len(http.calls) == 1
    assert report["stats_progress"]["history"]["pending"] == 0
    assert report["stats_progress"]["history"]["unavailable"]["statistics"] == 0
    state = load_cursor(archive / "state/stats_backfill_cursor.json")
    assert {entry["outcome"] for entry in state["records"].values()} == {"ok"}
    assert {row["provider_fixture_id"] for row in table(database, "match_stats")} == {"103", "102"}


def test_pregame_lineup_remains_single_and_uses_same_saved_rows(batch, tmp_path):
    database, archive, release, client = batch
    pregame, recent, _ = _accepted_fixtures(database, archive)
    single_db = tmp_path / "baseline/data" / database.name
    single_archive = tmp_path / "baseline/archive"
    shutil.copytree(database.parent, single_db.parent)
    shutil.copytree(archive, single_archive)
    lineup = json.loads((FIX / "t30/lineups.json").read_bytes())["response"]
    engine = get_engine(database)
    with session_scope(engine) as session:
        members = [
            dict(session.get(ApifFixtureIndex, str(key)).evidence["fixture"], lineups=lineup)
            for key in recent
        ]
    engine.dispose()
    parameters = {"ids": "-".join(map(str, recent))}
    batch_raw = dict(
        get="fixtures",
        parameters=parameters,
        errors=[],
        results=2,
        paging={"current": 1, "total": 1},
        response=members,
    )
    selection = plan("39,78", "2026", "lineups", NOW)
    with responses.RequestsMock() as http:
        _register(http, [("lineups", pregame), *(("lineups", key) for key in recent)])
        before = collect_batch(
            single_db,
            single_archive,
            selection,
            release=release,
            run_id="t164-pregame-single",
            now=NOW,
            daily=True,
            phase="recent",
            client_factory=client,
        )
        assert before["requests"] == 3
        pregame_request = http.calls[0].request
    with responses.RequestsMock() as http:
        _register(http, [("lineups", pregame)])
        http.get(API + "/fixtures?" + f"ids={parameters['ids']}", json=batch_raw)
        after = collect_batch(
            database,
            archive,
            selection,
            release=release,
            run_id="t164-pregame-batch",
            now=NOW,
            daily=True,
            phase="recent",
            client_factory=client,
            fixture_batch_charge=2,
        )
        assert after["requests"] == 2
        replay_request = http.calls[0].request
        assert (replay_request.method, replay_request.url, replay_request.body) == (
            pregame_request.method,
            pregame_request.url,
            pregame_request.body,
        )
    assert _data_rows(database, "match_lineups") == _data_rows(single_db, "match_lineups")
    rows = table(database, "match_lineups")
    assert {row["provider_fixture_id"] for row in rows if row["captured_before_kickoff"]} == {
        str(pregame)
    }


def test_tail_requests_twenty_current_league_matches_and_reports_finished_fixtures(batch):
    database, archive, release, client = batch
    _accepted_fixtures(database, archive)
    expected = [992000 + offset for offset in range(40) if offset % 3][:20]
    events = json.loads((FIX / "t30/events.json").read_bytes())["response"]
    engine = get_engine(database)
    with session_scope(engine) as session:
        members = [
            dict(session.get(ApifFixtureIndex, str(key)).evidence["fixture"], events=events)
            for key in expected
        ]
    engine.dispose()
    ids = "-".join(map(str, expected))
    body = dict(
        get="fixtures",
        parameters={"ids": ids},
        errors=[],
        results=len(members),
        paging={"current": 1, "total": 1},
        response=members,
    )
    with responses.RequestsMock() as http:
        http.get(f"{API}/fixtures?ids={ids}", json=body)
        report = collect_batch(
            database,
            archive,
            plan("2,39,78", "2024,2026", "events", NOW),
            release=release,
            run_id="t164-tail-batch",
            now=NOW,
            daily=True,
            phase="tail",
            max_requests=1,
            tail_budget=TailBudget(NOW, lambda: False),
            client_factory=client,
            fixture_batch_charge=2,
        )
        assert len(http.calls) == report["requests"] == 1
    assert report["fixtures_by_beijing_day"] == {NOW.date().isoformat(): 20}
    assert report["stats_progress"]["current"]["pending"] == 482
    assert report["stats_progress"]["history"]["pending"] == 2
    assert {int(row["provider_fixture_id"]) for row in table(database, "match_events")} == set(
        expected
    )
    line = progress_line(report["stats_progress"], report, NOW + timedelta(days=1))
    assert "本赛季还差 482 场，往年还差 2 场" in line
    assert "按昨日补完 20 场估算，约 25 天" in line


def _seed_observed_matches(database, members, captured, provenance):
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        for member in members:
            identity = fixture_identity(member)
            fixture_id = identity["provider_fixture_id"]
            sides = {
                f"{side}_team_id": identity[f"{side}_provider_id"] for side in ("home", "away")
            }
            for team_id in sides.values():
                if session.get(Team, team_id) is None:
                    session.add(Team(id=team_id, name=f"team-{team_id}"))
            session.flush()
            league = member["league"]["name"]
            match_id = f"apif:{fixture_id}"
            kickoff = identity["kickoff_utc"]
            session.add(
                Match(
                    match_id=match_id,
                    source="apif",
                    league=league,
                    kickoff_utc=kickoff,
                    status="finished",
                    **sides,
                )
            )
            session.flush()
            session.add(
                ApifFixtureIndex(
                    match_id=match_id,
                    league=league,
                    captured_utc=captured,
                    raw_sha256=provenance["source_sha256"],
                    raw_location=provenance["source_path"],
                    parser_version="run-397-fixture",
                    evidence={"fixture": member},
                    **sides,
                    **{key: value for key, value in identity.items() if key != "status"},
                )
            )
    engine.dispose()


def _save_observed_envelope(store, document, captured):
    query = urlencode(document["parameters"])
    return store.save(
        "api-football",
        "run397",
        json.dumps(document).encode(),
        "json",
        captured_at=captured,
        url=f"{API}/{document['get']}?{query}",
        status_code=200,
    )


def test_measured_batch_persists_the_same_rows_as_all_eight_single_endpoints(tmp_path):
    sample = json.loads(OBSERVED.read_bytes())
    policy = json.loads(POLICY.read_bytes())
    assert confirmed_fixture_charge() == 1
    assert sample["run_id"] == f"{policy['run_id']}-1"
    assert sample["probe_sample_sha256"] == policy["sample_sha256"]
    batch_db, single_db = (tmp_path / path / "feeds.db" for path in ("batch", "single"))
    batch_doc = sample["batch"]
    single_docs = [row["response"] for row in sample["singles"]]
    # Equal capture clocks isolate the provider-format difference from observation time.
    observed = instant("2026-12-06T10:36:11.162024+00:00")
    original = _save_observed_envelope(RawStore(tmp_path / "raw"), batch_doc, observed)
    raw_bytes = original.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    fixtures = batch_doc["parameters"]["ids"].split("-")
    members, rejected, provenance = read_batch(original, fixtures, "fixture-batch.original.json")
    assert rejected == {}
    for database in (batch_db, single_db):
        _seed_observed_matches(database, members.values(), observed, sample)
    for document in single_docs:
        fixture = document["parameters"]["fixture"]
        endpoint = document["get"].split("/")[-1]
        raw = _save_observed_envelope(RawStore(tmp_path / "raw"), document, observed)
        single = ingest_apif(single_db, raw, endpoint=endpoint, daily=True)
        payload, meta, outcome, fixture_context = endpoint_view(
            members[fixture], fixture, endpoint, members[fixture], provenance
        )
        assert outcome == "ok"
        assert single["inserted"] > 0 and single["rejected"] == 0
        assert (
            ingest_apif_payload(
                batch_db, payload, meta, fixture=fixture_context, endpoint=endpoint, daily=True
            )
            == single
        )
        # A single observation followed by the batch view must not create a correction.
        assert (
            ingest_apif_payload(
                single_db, payload, meta, fixture=fixture_context, endpoint=endpoint, daily=True
            )["inserted"]
            == 0
        )
    assert original.read_bytes() == raw_bytes
    for name, count in {"match_stats": 72, "match_events": 27, "match_lineups": 16}.items():
        rows = table(batch_db, name)
        assert len(rows) == count
        assert _data_rows(batch_db, name) == _data_rows(single_db, name)
        assert {row["raw_sha256"] for row in rows} == {digest}
        assert all(
            row["raw_location"]
            == f"fixture-batch.original.json?fixture={row['provider_fixture_id']}/{row['endpoint']}"
            and instant(row["captured_utc"]) == observed
            and instant(row["available_utc"]) == observed
            for row in rows
        )
