"""Exercise T180 through the post-digest collector and checked row archives offline."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import responses

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from test_t164_batch_backfill import CONSTRUCTED
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.fixture_batch import batch_parameters, split_block
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.result_source_identity import record_result_identity
from zucai.sources.api_football import API
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import save_cursor
from zucai.stats_direct import direct_context
from zucai.stats_release import publish_raw
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import empty_cursor, plan, record, unit
from zucai.stats_scope import DETAILS
from zucai.stats_storage import ingest_apif_payload, link_archive
from zucai.stats_tail import TailBudget

TAG = "stats-raw-202611"
TABLES = ("match_stats", "match_events", "match_lineups")
PERIOD = {"period_basis", "eligible_90", "extra_time_included"}
COVERAGE = "state/stats_coverage.json"


def _fixture(fixture_id, kickoff, *, season=2025, status="FT"):
    member = json.loads(CONSTRUCTED.read_bytes())["response"][0]
    member["fixture"] = dict(id=fixture_id, date=kickoff.isoformat(), status={"short": status})
    member["league"] = dict(id=39, season=season)
    for side in member["statistics"]:
        side["statistics"].append({"type": "expected_goals", "value": 1.2})
    member["events"][0]["detail"] = "Penalty"
    for coach, side in enumerate(member["lineups"], start=41):
        side["coach"] = {"id": coach, "name": f"Synthetic Coach {coach}"}
    return member


def _register_matches(database, members):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            for provider_id in (1, 2):
                session.get(Team, provider_id).aliases = [f"apif:英超:team:{provider_id}"]
            for member in members:
                fixture = member["fixture"]
                kickoff = datetime.fromisoformat(fixture["date"])
                match_id = f"apif:{fixture['id']}"
                game = Match(
                    match_id=match_id,
                    source="apif",
                    league="英超",
                    home_team_id=1,
                    away_team_id=2,
                    kickoff_utc=kickoff,
                    status="finished",
                )
                session.add(game)
                assert record_result_identity(session, game, kickoff)
                session.add(
                    Result(
                        match_id=match_id,
                        home_goals=1,
                        away_goals=0,
                        available_utc=kickoff + timedelta(hours=2),
                        available_source="captured",
                    )
                )
    finally:
        engine.dispose()


def _doc(*members):
    return dict(
        get="fixtures",
        parameters=batch_parameters([member["fixture"]["id"] for member in members]),
        errors=[],
        results=len(members),
        paging={"current": 1, "total": 1},
        response=members,
    )


def _seed_legacy(batch, tmp_path, members, *, bundled):
    """Reproduce the old direct parser's UNKNOWN context with correct original provenance."""
    database, archive, release, _ = batch
    _register_matches(database, members)
    capture = NOW - timedelta(days=1)
    originals = RawStore(tmp_path / "legacy-originals")
    assets = tmp_path / "legacy-assets"
    run_id = "legacy-batch" if bundled else "legacy-standalone"
    package = f"release:{TAG}/stats-raw-{run_id}.zip#"
    if bundled:
        reply = _doc(*members)
        path = originals.save(
            "api-football",
            "stats-fixture-batch",
            json.dumps(reply).encode(),
            "json",
            url=f"{API}/fixtures?ids={reply['parameters']['ids']}",
            status_code=200,
            captured_at=capture,
        )
    engine = get_engine(database)
    cursor = empty_cursor()
    try:
        with session_scope(engine) as session:
            contexts = {
                fixture: direct_context(session, session.get(Match, f"apif:{fixture}"))
                for fixture in (str(member["fixture"]["id"]) for member in members)
            }
    finally:
        engine.dispose()
    for member in members:
        fixture = str(member["fixture"]["id"])
        for endpoint in DETAILS:
            outcome, payload, _ = split_block(member, fixture, endpoint)
            assert outcome == "ok"
            encoded = json.dumps(payload).encode()
            if not bundled:
                path = originals.save(
                    "api-football",
                    f"stats-{endpoint}",
                    encoded,
                    "json",
                    url=f"{API}/fixtures/{endpoint}?fixture={fixture}",
                    status_code=200,
                    captured_at=capture,
                )
            relative = path.relative_to(originals.root).as_posix()
            metadata = dict(
                captured_utc=capture.isoformat(),
                raw_sha256=originals.load_metadata(path)["sha256"],
                raw_location=package
                + relative
                + (f"?fixture={fixture}/{endpoint}" if bundled else ""),
            )
            result = ingest_apif_payload(
                database,
                encoded,
                metadata,
                fixture=contexts[fixture],
                endpoint=endpoint,
                daily=True,
            )
            assert result["inserted"] > 0 and result["rejected"] == 0
            row = unit(
                endpoint,
                39,
                member["league"]["season"],
                fixture,
                league="英超",
                match_id=f"apif:{fixture}",
                kickoff_utc=member["fixture"]["date"],
            )
            record(
                cursor,
                row,
                "ok",
                capture,
                requested=True,
                received=True,
                batched=bundled,
                **metadata,
            )
    save_cursor(database.parent / "state/stats_backfill_cursor.json", cursor)
    original = publish_raw(originals.root, assets, release=release, tag=TAG, run_id=run_id)
    snapshot = publish_rows(
        database, assets, release=release, tag=TAG, run_id=run_id, raw_archives=[original]
    )
    existing = archive_info(archive)
    export_feeds(database, archive, NOW.date(), run_id, collection=existing["collection"])
    return snapshot


def _rows(database):
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        return {
            name: [dict(row) for row in conn.execute(f"SELECT * FROM {name} ORDER BY id")]
            for name in TABLES
        }


def _collect(batch, run_id, *, max_requests=7000, phase="tail"):
    database, archive, release, client = batch
    result = collect_batch(
        database,
        archive,
        plan("39", "2025-2026", ",".join(DETAILS), NOW),
        release=release,
        run_id=run_id,
        now=NOW,
        daily=True,
        phase=phase,
        tail_budget=TailBudget(NOW, lambda: False) if phase == "tail" else None,
        max_requests=max_requests,
        fixture_batch_charge=1,
        client_factory=client,
    )
    assert not result.get("archive_failed"), result
    return result


def _coverage(archive):
    return json.loads((archive / COVERAGE).read_bytes())["direct_unknown_period"]


def _register_batch(http, *members):
    reply = _doc(*members)
    http.get(f"{API}/fixtures?ids={reply['parameters']['ids']}", json=reply)


def _requested_ids(http):
    return [parse_qs(urlparse(call.request.url).query)["ids"][0] for call in http.calls]


def _link_index(database, root, member):
    reply = _doc({key: member[key] for key in ("fixture", "league", "teams")})
    reply["parameters"] = {"league": "39", "season": "2025"}
    path = RawStore(root).save(
        "api-football",
        "stats-fixtures",
        json.dumps(reply).encode(),
        "json",
        url=f"{API}/fixtures?league=39&season=2025",
        status_code=200,
        captured_at=NOW,
    )
    result = link_archive(
        database, path, league_id=39, season=2025, aliases_path=FIX / "t31/aliases.json"
    )
    assert result["linked"] == 1 and result["rejected"] == 0


def test_tail_relabels_legacy_batch_and_trains_only_on_regulation_rows(
    batch, tmp_path, without_halves
):
    database, archive, release, _ = batch
    kickoff = datetime(2026, 2, 2, 19, tzinfo=UTC)
    members = [
        _fixture(9001 + index, kickoff + timedelta(days=index), status=status)
        for index, status in enumerate(("FT", "AET", "PEN", "ABD"))
    ]
    previous = _seed_legacy(batch, tmp_path, members, bundled=True)
    before = _rows(database)
    previous_shards = release.uploads.copy()
    assert PlayerHistory.read(database).first_player_observation is None
    pre_corpus = load_corpus(database)
    assert all(
        row["technical_available_utc"] is None for row in pre_corpus.view(NOW, with_schedule=False)
    )

    with responses.RequestsMock() as http:
        report = _collect(batch, "t180-relabel")
        assert report["requests"] == len(http.calls) == 0
    after = _rows(database)
    current = archive_info(archive)["technical_data"]
    assert current["counts"] == previous["counts"]
    assert current["raw_archives"] == previous["raw_archives"]
    assert current["row_shards"] != previous["row_shards"]
    assert any(name.startswith("stats-rows-") for name in release.uploads[len(previous_shards) :])
    expect = {
        "9001": ("90", 1, 0),
        "9002": ("incl_extra_time", 0, 1),
        "9003": ("incl_extra_time", 0, 1),
        "9004": ("unknown", 0, 0),
    }
    for table in TABLES:
        for old, new in zip(before[table], after[table], strict=True):
            assert old["period_basis"] == "unknown"
            assert (new["period_basis"], new["eligible_90"], new["extra_time_included"]) == expect[
                new["provider_fixture_id"]
            ]
            assert {k: old[k] for k in old.keys() - PERIOD} == {
                k: new[k] for k in new.keys() - PERIOD
            }
    assert _coverage(archive) == dict.fromkeys(DETAILS, 1)

    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    assert _rows(restored) == after
    monday = pd.Timestamp("2026-02-09T12:00:00Z")
    cutoff = monday + pd.Timedelta(seconds=1)
    corpus = load_corpus(restored)
    players = PlayerHistory.read(restored)
    rows = {row["match_id"]: row for row in corpus.view(cutoff, with_schedule=False)}
    assert set(expect) == {key.removeprefix("apif:") for key in rows if key.startswith("apif:")}
    row = rows["apif:9001"]
    assert row["home_stats"]["expected_goals"] == 1.2
    assert row["home_events"]["penalties"] == 1
    assert row["home_coach_id"] == 41
    assert row["technical_available_utc"] == monday
    assert players.first_player_observation == monday
    assert len(players._appearances(("apif:9001",), "home", row["kickoff_utc"], cutoff)) == 1
    for key in ("apif:9002", "apif:9003", "apif:9004"):
        skipped = rows[key]
        assert not skipped["home_stats"] and not skipped["home_events"]
        assert skipped["home_coach_id"] is None
        assert not players._appearances((key,), "home", skipped["kickoff_utc"], cutoff)
    assert all(
        row["technical_available_utc"] is None for row in corpus.view(monday, with_schedule=False)
    )
    assert not players._appearances(("apif:9001",), "home", row["kickoff_utc"], monday)

    uploads = release.uploads.copy()
    with responses.RequestsMock() as http:
        report = _collect(batch, "t180-relabel-repeat")
        assert report["requests"] == len(http.calls) == 0
    assert release.uploads == uploads
    assert _rows(database) == after


@pytest.mark.parametrize("indexed", [False, True])
def test_tail_requeries_standalone_after_current_before_history_under_same_cap(
    batch, tmp_path, indexed, without_halves
):
    database, archive, release, _ = batch
    legacy = [
        _fixture(9011, datetime(2026, 2, 2, 19, tzinfo=UTC)),
        _fixture(9012, datetime(2026, 2, 3, 19, tzinfo=UTC), status="AET"),
    ]
    _seed_legacy(batch, tmp_path, legacy, bundled=False)
    before = _rows(database)
    if indexed:
        _link_index(database, tmp_path / "later-index-originals", legacy[0])
    current = _fixture(9013, NOW - timedelta(days=4), season=2026)
    history = _fixture(9014, datetime(2026, 6, 10, 19, tzinfo=UTC))
    _register_matches(database, [current, history])
    export_feeds(database, archive, NOW.date(), "t180-requery-seed")

    with responses.RequestsMock() as http:
        _register_batch(http, current)
        report = _collect(batch, "t180-one-current", max_requests=1)
        assert report["requests"] == len(http.calls) == 1
        assert _requested_ids(http) == ["9013"]
    assert _coverage(archive) == dict.fromkeys(DETAILS, 2)

    with responses.RequestsMock() as http:
        _register_batch(http, *reversed(legacy))
        report = _collect(batch, "t180-one-period-requery", max_requests=1)
        assert report["requests"] == len(http.calls) == 1
        assert _requested_ids(http) == ["9012-9011"]
    assert _coverage(archive) == dict.fromkeys(DETAILS, 0)
    rows = _rows(database)
    for table in TABLES:
        old = before[table]
        refreshed = [row for row in rows[table] if row["provider_fixture_id"] in {"9011", "9012"}]
        assert [row for row in refreshed if row["version"] == 1] == old
        latest = [row for row in refreshed if row["version"] == 2]
        assert len(latest) == len(old)
        assert all("?fixture=" in row["raw_location"] for row in latest)
        assert all(
            ("+t139-direct:" in row["parser_version"])
            == (not indexed or row["provider_fixture_id"] != "9011")
            for row in latest
        )
        assert {(row["provider_fixture_id"], row["period_basis"]) for row in latest} == {
            ("9011", "90"),
            ("9012", "incl_extra_time"),
        }

    with responses.RequestsMock() as http:
        _register_batch(http, history)
        report = _collect(batch, "t180-one-history", max_requests=1)
        assert report["requests"] == len(http.calls) == 1
        assert _requested_ids(http) == ["9014"]
    uploads = release.uploads.copy()
    with responses.RequestsMock() as http:
        report = _collect(batch, "t180-requery-repeat")
        assert report["requests"] == len(http.calls) == 0
    assert release.uploads == uploads


def test_terminal_unknown_legacy_period_recheck_is_not_repeated_for_missing_xg(batch, tmp_path):
    database, archive, release, _ = batch
    member = _fixture(9015, datetime(2026, 2, 2, 19, tzinfo=UTC), status="ABD")
    for side in member["statistics"]:
        side["statistics"] = [
            stat for stat in side["statistics"] if stat["type"] != "expected_goals"
        ]
    _seed_legacy(batch, tmp_path, [member], bundled=False)
    before = _rows(database)

    with responses.RequestsMock() as http:
        _register_batch(http, member)
        report = _collect(batch, "t180-terminal-unknown")
        assert report["requests"] == len(http.calls) == 1
        assert _requested_ids(http) == ["9015"]
        assert report["status"] == "complete"
    assert _rows(database) == before
    assert _coverage(archive) == dict.fromkeys(DETAILS, 1)

    uploads = release.uploads.copy()
    with responses.RequestsMock() as http:
        daily = _collect(batch, "t180-terminal-unknown-daily", phase="recent")
        repeat = _collect(batch, "t180-terminal-unknown-tail-repeat")
        assert daily["requests"] == repeat["requests"] == len(http.calls) == 0
    assert release.uploads == uploads
    assert _coverage(archive) == dict.fromkeys(DETAILS, 1)
