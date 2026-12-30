"""T139 acceptance with real batch entry points and offline original pages only."""

import json
from copy import deepcopy
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import responses

from test_stats_batch import FIX, NOW, register
from test_stats_batch import batch as batch
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, Odds, Result
from zucai.sources.api_football import API
from zucai.stats_audit import audit_files
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import load_cursor
from zucai.stats_schedule import plan
from zucai.stats_scope import DETAILS
from zucai.stats_storage import read_audit
from zucai.stats_tail import TailBudget


def _accepted_fixtures(database, archive):
    competitions = {2: "欧冠", 39: "英超", 78: "德甲"}
    old = [(992000 + n, (2, 39, 78)[n % 3], NOW - timedelta(days=4, minutes=n)) for n in range(500)]
    recent = [(991000, 39, NOW - timedelta(days=1)), (991001, 78, NOW - timedelta(hours=25))]
    pregame = (990000, 39, NOW + timedelta(minutes=45))
    engine = get_engine(database)
    with session_scope(engine) as session:
        original = session.get(ApifFixtureIndex, "102")
        template = {item.name: getattr(original, item.name) for item in original.__table__.columns}
        matches, indexes = [], []
        for key, league, kickoff in [pregame, *recent, *old]:
            match_id = f"jc:t139:{key}"
            is_pregame = key == pregame[0]
            status = "scheduled" if is_pregame else "finished"
            matches.append(
                Match(
                    match_id=match_id,
                    source="jc",
                    league=competitions[league],
                    home_team_id=original.home_team_id,
                    away_team_id=original.away_team_id,
                    kickoff_utc=kickoff,
                    status=status,
                )
            )
            evidence = deepcopy(original.evidence)
            evidence["fixture"]["fixture"].update(
                id=key,
                date=kickoff.isoformat(),
                timestamp=int(kickoff.timestamp()),
                status={"short": "NS" if is_pregame else "FT"},
            )
            evidence["fixture"]["league"] = {"id": league, "season": 2026}
            indexes.append(
                ApifFixtureIndex(
                    **dict(
                        template,
                        provider_fixture_id=str(key),
                        match_id=match_id,
                        league=competitions[league],
                        provider_league_id=league,
                        season=2026,
                        kickoff_utc=kickoff,
                        evidence=evidence,
                    )
                )
            )
        session.add_all(matches)
        session.flush()
        session.add_all(
            Result(match_id=match.match_id, home_goals=1, away_goals=0)
            for match in matches
            if match.status == "finished"
        )
        session.add_all(indexes)
        session.add(
            Odds(
                match_id=f"jc:t139:{pregame[0]}",
                pool="had",
                line=0,
                selection="h",
                price=2.0,
                snapshot_utc=NOW - timedelta(minutes=1),
            )
        )
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "t139-order-fixtures")
    return pregame[0], [item[0] for item in recent], [item[0] for item in old[:2]]


def _register(http, requests):
    for endpoint, fixture_id in requests:
        example = json.loads((FIX / "t30" / f"{endpoint}.json").read_bytes())
        example["parameters"] = {"fixture": str(fixture_id)}
        http.get(f"{API}/fixtures/{endpoint}?fixture={fixture_id}", json=example)


def _observed(http):
    result = []
    for call in http.calls:
        url = urlparse(call.request.url)
        result.append((url.path.rsplit("/", 1)[1], int(parse_qs(url.query)["fixture"][0])))
    return result


def test_recent_collects_nine_and_tail_starts_with_two_complete_old_fixtures(batch):
    database, archive, release, client = batch
    pregame, recent, older = _accepted_fixtures(database, archive)
    selection = plan("2,39,78", "2026", ",".join(DETAILS), NOW)
    expected_recent = [("lineups", pregame)] + [
        (endpoint, fixture) for fixture in recent for endpoint in DETAILS
    ]
    expected_tail = [(endpoint, fixture) for fixture in older for endpoint in DETAILS]

    with responses.RequestsMock() as http:
        _register(http, expected_recent)
        first = collect_batch(
            database,
            archive,
            selection,
            release=release,
            run_id="t139-recent-order",
            now=NOW,
            daily=True,
            phase="recent",
            max_requests=12,
            client_factory=client,
        )
        assert not first.get("archive_failed"), first
        assert first["requests"] == 9 and _observed(http) == expected_recent
    daily_report = archive_info(archive)["collection"]["stats"]
    with responses.RequestsMock() as http:
        _register(http, expected_tail)
        second = collect_batch(
            database,
            archive,
            selection,
            release=release,
            run_id="t139-tail-order",
            now=NOW,
            daily=True,
            phase="tail",
            max_requests=8,
            tail_budget=TailBudget(NOW, lambda: False),
            client_factory=client,
        )
        assert not second.get("archive_failed"), second
        assert second["requests"] == 8 and _observed(http) == expected_tail
    collection = archive_info(archive)["collection"]
    assert collection["stats"] == {**daily_report, "release_usage": second["release_usage"]}
    assert collection["stats_tail"]["release_usage"] == second["release_usage"]
    assert first["release_usage"] == {"tag": "stats-raw-202611", "used": 5}
    assert second["release_usage"] == {"tag": "stats-raw-202611", "used": 10}


def test_empty_circuit_persists_one_audit_receipt_and_skips_the_next_fixture(batch, without_halves):
    database, archive, release, client = batch
    _accepted_fixtures(database, archive)
    selection = plan("2", "2026", "statistics", NOW)
    keys = [992000 + 3 * index for index in range(21)]

    def collect(run_id):
        return collect_batch(
            database,
            archive,
            selection,
            release=release,
            run_id=run_id,
            now=NOW,
            daily=True,
            phase="tail",
            tail_budget=TailBudget(NOW, lambda: False),
            client_factory=client,
        )

    with responses.RequestsMock() as http:
        for index, key in enumerate(keys[:20]):
            register(http, key, empty=index != 9)
        report = collect("t139-circuit-open")
        assert not report.get("archive_failed"), report
        assert report["requests"] == 20
        assert [key for _, key in _observed(http)] == keys[:20]
    cursor_file = archive / "state/stats_backfill_cursor.json"
    cursor = load_cursor(cursor_file)
    circuit = cursor["empty_circuits"]["2:2026:statistics"]
    assert circuit["fixture_ids"] == [str(key) for key in keys[10:20]]
    skipped = cursor["records"][f"apif:2:2026:statistics:{keys[20]}:history"]
    assert skipped["attempts"] == 0 and skipped["reason"] == "实测为空"
    audit_file = archive / "state/audit/stats_ingest_audit.csv"
    receipts = [row for row in read_audit(audit_file) if row["outcome"] == "circuit_open"]
    assert [(row["provider_fixture_id"], row["reason"]) for row in receipts] == [
        (str(keys[19]), "实测为空")
    ]
    (part,) = audit_files(audit_file)
    old_audit = part.read_bytes()
    with responses.RequestsMock() as http:
        report = collect("t139-circuit-resume")
        assert not report.get("archive_failed"), report
        assert report["requests"] == len(http.calls) == 0
    assert audit_files(audit_file) == (part,)
    assert part.read_bytes() == old_audit
