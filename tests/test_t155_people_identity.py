"""Read the same personnel Release files around three offline identity operations."""

import ast
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from test_apif_reconcile import seed as ordinary_seed  # noqa: F401
from test_stats_rows import LocalRelease
from test_t68_identity_archive_entry import archive as frozen_archive  # noqa: F401
from test_t68_identity_archive_entry import table
from test_t68_same_club_apply import _rows, approved_link
from test_t68_same_club_apply import linking as canonical_seed  # noqa: F401
from test_t68_scoped_reconcile import invoke, scoped_db  # noqa: F401
from zucai import identity_canonical
from zucai.db import get_engine, session_scope
from zucai.models import (
    ApifFixtureIndex,
    CoachTenure,
    Match,
    PlayerTransfer,
    Team,
    TeamSquadSnapshot,
)
from zucai.sources.apif_reconcile import reconcile
from zucai.sources.apif_reconcile import write_audit as write_merge_audit
from zucai.sources.apif_stats import instant
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_people_identity import APPROVAL_SNAPSHOT, ORDINARY_AUDIT, PeopleIdentity
from zucai.stats_people_queue import TeamScope, _explicitly_unsupported, _history, people_teams
from zucai.stats_people_report import compare
from zucai.stats_people_rows import (
    PEOPLE_MANIFEST,
    publish_people_rows,
    restore_people_rows,
)
from zucai.stats_people_store import PEOPLE_COLUMNS, migrate_people, people_as_of
from zucai.stats_storage import read_audit, write_audit

CAPTURE = "2026-12-05T01:00:00Z"
CUTOFF = "2026-12-05T04:00:00Z"
APPROVAL = {
    "status": "approved",
    "approved_by": "qw5563680",
    "approved_utc": "2026-11-24T00:00:00Z",
    "approval_pr": "https://github.com/qw5563680/FOOTBALL/pull/349",
}


def _save(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def _people(database, *, provider, old, second, second_local, league):
    engine = get_engine(database)
    migrate_people(engine)
    common = dict(
        provider="apif",
        captured_utc=CAPTURE,
        available_utc=CAPTURE,
        availability_basis="captured",
        raw_sha256="a" * 64,
    )
    with session_scope(engine) as session:
        session.add_all(
            [
                PlayerTransfer(
                    **common,
                    record_key="transfer",
                    player_id=501,
                    transfer_date="2026-11-30",
                    from_provider_team_id=provider,
                    from_team_id=old,
                    to_provider_team_id=second,
                    to_team_id=second_local,
                    suspicious_date=False,
                    last_captured_utc=CAPTURE,
                    raw_location="transfers.json",
                ),
                TeamSquadSnapshot(
                    **common,
                    record_key="player:501",
                    provider_team_id=provider,
                    team_id=old,
                    player_id=501,
                    row_kind="player",
                    content_sha256="b" * 64,
                    raw_location="squads.json",
                ),
                CoachTenure(
                    **common,
                    record_key="coach",
                    provider_team_id=provider,
                    team_id=old,
                    coach_id=101,
                    start_date="2026-11-01",
                    last_captured_utc=CAPTURE,
                    raw_location="coachs.json",
                ),
            ]
        )
    engine.dispose()
    audit = database.parent / "state/audit/stats_ingest_audit.csv"
    write_audit(
        audit,
        [
            dict(
                endpoint=endpoint,
                record_key=f"team:{provider}:capture:{CAPTURE}",
                outcome="ok",
                captured_utc=CAPTURE,
                league=league,
                detail={"national": False},
            )
            for endpoint in ("coachs", "transfers")
        ],
    )
    return audit


def _base_rows(document):
    return {
        table: [{field: row[field] for field in PEOPLE_COLUMNS[table]} for row in rows]
        for table, rows in document.items()
    }


def _snapshot(database, audit, aliases=None):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            assert not any(people_as_of(session, CAPTURE, aliases_path=aliases).values())
            return (
                people_as_of(session, CUTOFF, aliases_path=aliases),
                compare(session, read_audit(audit), CUTOFF, aliases_path=aliases),
            )
    finally:
        engine.dispose()


def _teams(document):
    transfer = document["player_transfers"][0]
    return (
        transfer["current_from_team_id"],
        transfer["current_to_team_id"],
        document["team_squad_snapshots"][0]["current_team_id"],
        document["coach_tenures"][0]["current_team_id"],
    )


def _start_ordinary(seed):
    database, path = seed
    aliases = json.loads(path.read_bytes())
    for league in ("英超", "欧罗巴", "欧协联"):
        entries = aliases[league]
        entries["9101"] = dict(APPROVAL, canonical="合成甲")
        entries["9102"] = dict(APPROVAL, canonical="合成乙")
    _save(path, aliases)
    return database, path, reconcile, 9101, 10, 1, 9102, 11, 2, "欧罗巴"


def _start_scoped(seed):
    database, path = seed
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE matches SET away_team_id=2 WHERE match_id='apif:10'")
        db.execute("UPDATE teams SET aliases=? WHERE id=2", (json.dumps(["apif:沙职:team:200"]),))
    return database, path, lambda *_: invoke(seed), 100, 3, 1, 200, 2, 2, "沙职"


def _start_canonical(seed, tmp_path, monkeypatch):
    archive, database, _ = seed
    game = dict(
        match_id="apif:5011",
        league="英联赛杯",
        source="apif",
        home_team_id=535,
        away_team_id=2,
        kickoff_utc="2026-11-09T12:00:00Z",
        status="scheduled",
    )
    table(archive, "matches", [*_rows(archive, "matches"), game])
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(Match(**game))
        jc = session.get(Match, "jc:2042404")
        session.add(
            ApifFixtureIndex(
                provider_fixture_id="2042404",
                match_id=jc.match_id,
                league=jc.league,
                provider_league_id=48,
                season=2026,
                kickoff_utc=jc.kickoff_utc,
                home_team_id=jc.home_team_id,
                away_team_id=jc.away_team_id,
                home_provider_id=159,
                away_provider_id=160,
                captured_utc=CAPTURE,
                raw_sha256="d" * 64,
                raw_location="fixture.json",
                parser_version="fixture",
                evidence={},
            )
        )
    engine.dispose()
    original = identity_canonical._existing_team_verdict

    def witnessed(*args, **kwargs):
        result = original(*args, **kwargs)
        if not result.get("witness"):
            return result
        result["witness"]["witnesses"][0] = dict(
            match_id="jc:2042404",
            provider_match_id=game["match_id"],
            kickoff_utc=game["kickoff_utc"],
            side="home",
        )
        return result

    monkeypatch.setattr(identity_canonical, "_existing_team_verdict", witnessed)
    decisions_path, _ = approved_link(archive)
    approval_path = _save(
        tmp_path / "apif.json",
        {
            "英联赛杯": {
                "159": dict(APPROVAL, canonical="English club"),
                "160": dict(APPROVAL, canonical="切尔西"),
            }
        },
    )
    return (
        database,
        approval_path,
        lambda *_: identity_canonical.apply_approvals(database, archive, decisions_path),
        159,
        1,
        535,
        160,
        2,
        2,
        "英联赛杯",
    )


@pytest.mark.parametrize("mode", ["ordinary", "scoped", "canonical"])
def test_people_reads_move_only_current_ids(request, mode, tmp_path, monkeypatch):
    if mode == "ordinary":
        case = _start_ordinary(request.getfixturevalue("ordinary_seed"))
    elif mode == "scoped":
        case = _start_scoped(request.getfixturevalue("scoped_db"))
    else:
        case = _start_canonical(request.getfixturevalue("canonical_seed"), tmp_path, monkeypatch)
    database, aliases, change, provider, old, new, other, other_old, other_new, league = case
    audit = _people(
        database, provider=provider, old=old, second=other, second_local=other_old, league=league
    )

    release = LocalRelease(tmp_path / "release")
    output = tmp_path / "assets"
    kwargs = {"release": release, "tag": "stats-raw-202612", "run_id": "t155"}
    manifest = publish_people_rows(database, output, **kwargs)
    frozen = (database.parent / PEOPLE_MANIFEST).read_bytes()
    files = {path.name: path.read_bytes() for path in output.iterdir() if path.is_file()}
    before, before_counts = _snapshot(database, audit, aliases)
    assert _teams(before) == (old, other_old, old, old)

    change(database, "t155")
    assert not any(restore_people_rows(database, release=release).values())
    after, after_counts = _snapshot(database, audit, aliases)
    assert _teams(after) == (new, other_new, new, new)
    assert _base_rows(before) == _base_rows(after)
    assert before_counts == after_counts
    assert after_counts["coaches_without_lineup"]["one_active"] == 1
    assert after_counts["clubs_with_transfer_receipt"] == 1

    counts = dict.fromkeys(manifest["shards"], 1)
    with closing(sqlite3.connect(database)) as db, db:
        for name in counts:
            db.execute(f"DROP TABLE {name}")
    assert restore_people_rows(database, release=release) == counts
    assert _snapshot(database, audit, aliases) == (after, after_counts)
    assert publish_people_rows(database, output, **kwargs) == manifest
    assert (database.parent / PEOPLE_MANIFEST).read_bytes() == frozen
    assert {path.name: path.read_bytes() for path in output.iterdir() if path.is_file()} == files


@pytest.mark.parametrize(
    "scenario,expected",
    [
        ("missing", "missing_provider_team_id"),
        ("outside", "outside_binding_scope"),
        ("time_scope", "outside_binding_scope"),
        ("several", "ambiguous_team_owner"),
        ("marker_collision", "ambiguous_team_owner"),
        ("pending", "no_approved_binding"),
        ("missing_audit", "missing_merge_evidence"),
        ("bad_audit", "invalid_identity_evidence"),
    ],
)
def test_ownership_withholds_unproved_current_id(scenario, expected, request):
    seed = request.getfixturevalue("scoped_db")
    database, aliases = seed
    path = database.parent / APPROVAL_SNAPSHOT
    approved = json.loads(aliases.read_bytes())
    if scenario == "outside":
        approved["别的赛事"] = {
            "100": dict(
                APPROVAL,
                canonical="阿尔法",
                binding_scope={
                    "leagues": ["别的赛事"],
                    "category": "club/men/senior/first",
                },
            ),
        }
        del approved["沙职"]["100"]
    elif scenario == "time_scope":
        approved["沙职"]["100"]["binding_scope"].update(
            start_utc="2026-01-01T00:00:00Z", end_utc="2026-10-31T00:00:00Z"
        )
    elif scenario == "several":
        approved["另一赛事"] = {"100": dict(APPROVAL, canonical="另一球队")}
    elif scenario == "marker_collision":
        with closing(sqlite3.connect(database)) as db, db:
            db.execute(
                "UPDATE teams SET aliases=? WHERE id IN (1,3)",
                (json.dumps(["apif:沙职:team:100"]),),
            )
    elif scenario == "pending":
        approved["沙职"]["100"]["status"] = "proposed"
    elif scenario == "missing_audit":
        invoke(seed)
        (database.parent / SCOPED_AUDIT).unlink()
    elif scenario == "bad_audit":
        path = database.parent / ORDINARY_AUDIT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("bad audit", encoding="utf-8")
        path = database.parent / APPROVAL_SNAPSHOT
    _save(path, approved)
    _pin(database, (APPROVAL_SNAPSHOT, SCOPED_AUDIT, ORDINARY_AUDIT))
    provider = None if scenario == "missing" else 100
    audit = _people(
        database, provider=provider or 100, old=3, second=200, second_local=4, league="沙职"
    )
    if provider is None:
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE player_transfers SET from_provider_team_id=NULL")
    before = database.read_bytes()
    people, report = _snapshot(database, audit)
    transfer = people["player_transfers"][0]
    assert transfer["from_team_id"] == 3
    assert transfer["raw_sha256"] == "a" * 64 and transfer["record_key"] == "transfer"
    assert (
        transfer["current_from_team_id"] is None
        and transfer["from_team_resolution_code"] == expected
    )
    assert transfer["from_team_resolution_reason"]
    group = report["unresolved_current_team_ids"]
    assert group["records"] == (1 if scenario == "missing" else 3)
    assert group["by_reason"][expected]["count"] == group["records"]
    assert database.read_bytes() == before


def _pin(database, keys):
    root = database.parent
    return _save(
        root / "feed_manifest.json",
        {
            "files": {
                key: hashlib.sha256((root / key).read_bytes()).hexdigest()
                for key in keys
                if (root / key).is_file()
            },
        },
    )


def test_scoped_merge_uses_archived_league_with_two_approved_origins(request):
    seed = request.getfixturevalue("scoped_db")
    database, aliases = seed
    with closing(sqlite3.connect(database)) as db, db:
        kickoff = instant(
            db.execute("SELECT kickoff_utc FROM matches WHERE match_id='apif:10'").fetchone()[0]
        )
        db.execute("DELETE FROM results WHERE match_id='apif:11'")
        db.execute("DELETE FROM matches WHERE match_id='apif:11'")
    first = json.loads(aliases.read_bytes())
    archived_scope = first["沙职"]["100"]["binding_scope"]
    archived_scope.update(
        start_utc=(kickoff - timedelta(days=1)).isoformat(),
        end_utc=(kickoff + timedelta(days=1)).isoformat(),
    )
    _save(aliases, first)
    assert invoke(seed)["rekeyed_matches"] == 1

    other = "另一赛事"
    updated = json.loads(aliases.read_bytes())
    entry = updated["沙职"]["100"]
    entry["binding_scope"] = dict(leagues=["沙职"], category=archived_scope["category"])
    another = dict(entry, binding_scope=dict(entry["binding_scope"], leagues=[other, "沙职"]))
    _save(aliases, {other: {"100": another}, **updated})
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            identity = PeopleIdentity(session, aliases_path=aliases)
            assert identity.project(
                "apif", 100, 3, low=kickoff.isoformat(), high=kickoff.isoformat()
            ) == (1, None)
            outside = (kickoff + timedelta(days=2)).isoformat()
            assert identity.project("apif", 100, 3, low=outside, high=outside) == (
                None,
                "missing_merge_evidence",
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "condition", ["pinned", "approval_not_listed", "tampered", "audit_not_listed"]
)
def test_snapshot_does_not_accept_unpinned_identity_evidence(condition, request, monkeypatch):
    from zucai import stats_people_identity

    seed = request.getfixturevalue("scoped_db")
    database, aliases = seed
    success = invoke(seed)
    assert success["rekeyed_matches"] == 1
    audit = _people(database, provider=100, old=3, second=200, second_local=4, league="沙职")
    reviewed = json.loads(aliases.read_bytes())
    bundled = _save(database.parent / APPROVAL_SNAPSHOT, reviewed)
    fallback = _save(database.parent / "current-checked-in.json", {})
    monkeypatch.setattr(stats_people_identity, "ALIASES", fallback)
    keys = {
        "pinned": (APPROVAL_SNAPSHOT, SCOPED_AUDIT),
        "approval_not_listed": (SCOPED_AUDIT,),
        "tampered": (APPROVAL_SNAPSHOT, SCOPED_AUDIT),
        "audit_not_listed": (APPROVAL_SNAPSHOT,),
    }[condition]
    _pin(database, keys)
    if condition == "tampered":
        bundled.write_bytes(bundled.read_bytes() + b"\n")
    rows, report = _snapshot(database, audit)
    record = rows["team_squad_snapshots"][0]
    expected_id, reason = {
        "pinned": (1, None),
        "approval_not_listed": (None, "no_approved_binding"),
        "tampered": (None, "invalid_identity_evidence"),
        "audit_not_listed": (None, "missing_merge_evidence"),
    }[condition]
    assert (record["current_team_id"], record["team_resolution_code"]) == (expected_id, reason)
    assert record["team_id"] == 3 and record["raw_sha256"] == "a" * 64
    if condition == "pinned":
        assert report["identity_approvals"] == {
            "origin": "database_snapshot",
            "sha256": hashlib.sha256(bundled.read_bytes()).hexdigest(),
        }
    if condition == "approval_not_listed":
        assert report["identity_approvals"]["origin"] == "checked_out_config"


def test_only_explicit_provider_denials_use_week_long_cooldown():
    endpoint = "players/squads"
    body = {"get": endpoint, "parameters": {"team": "47"}}
    scope = (
        "This endpoint is not included in your plan",
        "Your subscription doesn't have access to this endpoint",
    )
    for message in scope:
        pages = [{"raw": json.dumps({**body, "errors": {"plan": message}}).encode()}]
        assert _explicitly_unsupported(pages, endpoint, 47, 200)
        assert not _explicitly_unsupported(pages, endpoint, 48, 200)
    rate_error = {
        "raw": json.dumps({**body, "errors": {"requests": "You have reached your limit"}}).encode()
    }
    assert not _explicitly_unsupported([rate_error], endpoint, 47, 503)
    assert _explicitly_unsupported([], endpoint, 47, 501)


def test_previous_apif_target_can_keep_its_row_when_jc_later_renames_it(
    request, tmp_path, monkeypatch
):
    case = _start_canonical(request.getfixturevalue("canonical_seed"), tmp_path, monkeypatch)
    database, aliases, change, provider, _, current, *_ = case
    change(database, "t155")
    # The old APIF observation predates a second, separately approved operation
    # that changed the surviving canonical label but kept the numbered row.
    league, original = "英联赛杯", 789
    approved = json.loads(aliases.read_bytes())[league][str(provider)]
    write_merge_audit(
        database.parent / ORDINARY_AUDIT,
        [
            dict(
                run_id="earlier",
                league=league,
                team_id=provider,
                provisional_team_row_id=original,
                canonical="English club",
                matches_rekeyed=1,
                alias_status="approved",
                reason="merged",
                alias_source=json.dumps(
                    dict(
                        kind="same_provider_id",
                        provider="apif",
                        league=league,
                        team_id=str(provider),
                        source_entries={league: approved},
                    )
                ),
            )
        ],
    )
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            mapped, reason = PeopleIdentity(session, aliases_path=aliases).project(
                "apif",
                provider,
                original,
                low=CAPTURE,
                high=CAPTURE,
            )
        assert (mapped, reason) == (current, None)
    finally:
        engine.dispose()


def test_short_retry_increases_only_consecutive_failures(tmp_path):
    audit = tmp_path / "retry.csv"
    now = datetime(2026, 12, 5, 5, tzinfo=UTC)
    team = TeamScope(47, False, now, False)
    national = TeamScope(47, True, now, False)

    def add(first, endpoint, outcome, reason=""):
        write_audit(
            audit,
            [
                {
                    "endpoint": endpoint,
                    "record_key": f"team:47:capture:{first.isoformat()}",
                    "captured_utc": first.isoformat(),
                    "reason": reason,
                    "outcome": outcome,
                    "detail": {"national": False},
                }
            ],
        )

    add(now, "coachs", "error", "NETWORK_FAILED")
    _, recent, _ = _history(audit, now)
    attempt = recent[47, "coachs"]
    assert not attempt.due(now + timedelta(hours=23), team, "coachs")
    assert attempt.due(now + timedelta(days=1), team, "coachs")
    for day, outcome, reason in (
        (1, "deferred", "RATE_LIMITED"),
        (3, "error", ""),
        (7, "error", ""),
        (14, "error", ""),
        (21, "ok", ""),
    ):
        stamp = now + timedelta(days=day)
        add(stamp, "coachs", outcome, reason)
        _, recent, _ = _history(audit, stamp)
        attempt = recent[47, "coachs"]
        cooldown = {1: 2, 3: 4, 7: 7, 14: 7, 21: 7}[day]
        assert not attempt.due(stamp + timedelta(days=cooldown, microseconds=-1), team, "coachs")
        assert attempt.due(stamp + timedelta(days=cooldown), team, "coachs")
    add(now, "players/squads", "unsupported")
    add(now, "transfers", "empty")
    _, recent, seen = _history(audit, now)
    assert recent[47, "players/squads"].due(now + timedelta(days=7), team, "players/squads")
    assert not recent[47, "players/squads"].due(now + timedelta(days=6), team, "players/squads")
    assert not recent[47, "transfers"].due(now + timedelta(days=29), national, "transfers")
    assert recent[47, "transfers"].due(now + timedelta(days=30), national, "transfers")
    assert (47, "players/squads") not in seen


def test_natural_year_uses_first_half_fixtures_in_people_queue(request):
    database, _ = request.getfixturevalue("scoped_db")
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all(Team(name=f"apif:team:{pid}") for pid in (901, 902, 903, 904, 905, 906))
        session.flush()
        names = {team.name: team.id for team in session.query(Team)}
        for competition, local, season_date in (
            ("瑞超", (901, 902), "2026-02-01"),
            ("英超", (903, 904), "2026-02-02"),
            ("瑞超", (905, 906), "2025-12-10"),
        ):
            session.add(
                Match(
                    match_id=f"apif:{local[0]}",
                    source="apif",
                    league=competition,
                    kickoff_utc=season_date + "T10:00:00Z",
                    status="finished",
                    home_team_id=names[f"apif:team:{local[0]}"],
                    away_team_id=names[f"apif:team:{local[1]}"],
                )
            )
        session.flush()
        scope, _ = people_teams(session, instant("2026-12-05T00:00:00Z"), aliases={})
        assert {row.provider_id for row in scope} & set(range(901, 907)) == {901, 902}
    engine.dispose()


def test_predictions_do_not_read_people_projections():
    source = Path(__file__).resolve().parents[1] / "src/zucai"
    paths = [source / "cloud_predict.py", source / "experimental_archive.py"]
    paths.extend(
        path
        for name in ("predict", "prematch", "features")
        for path in source.joinpath(name).rglob("*.py")
    )
    banned = re.compile(
        r"\b(?:people_as_of|restore_people_rows|PlayerTransfer|TeamSquadSnapshot|CoachTenure|"
        r"PeopleBase|player_transfers|team_squad_snapshots|coach_tenures|stats_people_\w+|"
        r"players/squads|coachs)\b"
    )
    allowed = {
        "predict/goal_pricing/t170_transfers.py": {
            "people_as_of",
            "stats_people_store",
            "stats_people_identity",
            "stats_people_queue",
        },
        "predict/goal_pricing/t170_snapshot.py": {
            "restore_people_rows",
            "stats_people_rows",
            "stats_people_identity",
            "player_transfers",
        },
    }
    violations = {
        path.relative_to(source).as_posix(): forbidden
        for path in paths
        if (
            forbidden := set(banned.findall(path.read_text(encoding="utf-8")))
            - allowed.get(path.relative_to(source).as_posix(), set())
        )
    }
    assert paths and not violations


def test_t170_uses_only_the_transfer_projection():
    source = Path(__file__).resolve().parents[1] / "src/zucai/predict/goal_pricing"
    allowed_imports = {
        "t170_transfers.py": {
            "zucai.stats_people_store": {"people_as_of"},
            "zucai.stats_people_identity": {"PeopleIdentity"},
            "zucai.stats_people_queue": {"people_teams"},
        },
        "t170_snapshot.py": {
            "zucai.stats_people_identity": {
                "APPROVAL_SNAPSHOT",
                "ORDINARY_AUDIT",
                "RECEIPTS",
                "SCOPED_AUDIT",
            },
            "zucai.stats_people_rows": {
                "PEOPLE_MANIFEST",
                "PeopleCaptureCutoffError",
                "read_people_manifest",
                "restore_people_rows",
            },
        },
    }
    for path, allowed in allowed_imports.items():
        tree = ast.parse((source / path).read_text(encoding="utf-8"))
        seen = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all("stats_people_" not in alias.name for alias in node.names)
            if isinstance(node, ast.ImportFrom) and node.module and "stats_people_" in node.module:
                assert all(alias.asname is None for alias in node.names)
                seen.setdefault(node.module, set()).update(alias.name for alias in node.names)
        assert seen == allowed
    text = (source / "t170_transfers.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(?:TeamSquadSnapshot|CoachTenure|players/squads|coachs)\b", text)
    calls = [
        node
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "people_as_of"
    ]
    assert len(calls) == 1
    assert [
        keyword.value.value
        for keyword in calls[0].keywords
        if keyword.arg == "endpoint" and isinstance(keyword.value, ast.Constant)
    ] == ["transfers"]
