"""Exercise the real manual identity operations and publication boundary offline."""

import errno
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import responses

from test_apif_reconcile import approve_fixture_cups
from test_apif_reconcile import seed as ordinary_seed  # noqa: F401
from test_stats_rows import FIXTURE as STATS_FIXTURE
from test_stats_rows import LocalRelease, publish
from test_t68_canonical_approval import _seed_provider_original, _strip_unknown_catalogue_files
from test_t68_identity_archive_entry import archive as frozen_archive  # noqa: F401
from test_t68_same_club_apply import approved_link
from test_t68_same_club_apply import linking as canonical_seed  # noqa: F401
from zucai import cloud_feeds, identity_canonical, identity_trial
from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, Match, MatchStat, Team
from zucai.sources import apif_scoped_reconcile
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_rows import restore_rows

SCOPED_FIXTURES = Path(__file__).parents[1] / "data/fixtures/t153"
FAILURE = "并队以后技术数据存档恢复不了，本次没有生效"
MODES = {
    "reconcile": ("ordinary_seed", "apif:90001", 10, 1),
    "scoped-reconcile": ("scoped_seed", "apif:1630372", 2677, 7079),
    "canonical-apply": ("canonical_seed", "jc:2042404", 1, 535),
}


def _insert(db, table, columns, row):
    db.execute(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
        row,
    )


@pytest.fixture
def scoped_seed(tmp_path):
    path = tmp_path / "scoped" / "feeds.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    identities = json.loads((SCOPED_FIXTURES / "identity.json").read_bytes())
    teams, matches = identities["teams"], identities["matches"]
    fixture = next(row.copy() for row in matches["rows"] if row[0] == "apif:1630372")
    with closing(sqlite3.connect(path)) as db, db:
        for row in teams["rows"]:
            if row[0] in (fixture[3], fixture[4]):
                _insert(db, "teams", teams["columns"], row)
        db.execute("INSERT INTO teams VALUES (2677,'apif:team:2769','[]')")
        fixture[3] = 2677
        _insert(db, "matches", matches["columns"], fixture)
        db.execute(
            "INSERT INTO results VALUES (?,1,2,1,1,'2026-10-15T15:15:00.000000Z','assumed')",
            (fixture[0],),
        )
    return (path,)


def _seed_technical_row(database, mode, *, affected):
    sample = json.loads(STATS_FIXTURE.read_bytes())
    if mode == "scoped-reconcile" and affected:
        with closing(sqlite3.connect(database)) as db, db:
            for line in (SCOPED_FIXTURES / "afc2.jsonl").read_bytes().splitlines():
                row = json.loads(line)
                _insert(db, row["table"], row["columns"], row["row"])
        return 3

    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            row = dict(sample["stat"])
            if not affected:
                # Still require a complete Release download on the no-impact path.
                for team, team_id in zip(sample["teams"], (901, 902), strict=True):
                    session.add(Team(**dict(team, id=team_id)))
                session.flush()
                session.add(Match(**dict(sample["matches"][0], home_team_id=901, away_team_id=902)))
                row.update(team_id=901)
            else:
                _, match_id, local_id, _ = MODES[mode]
                match = session.get(Match, match_id)
                row.update(
                    provider="apif",
                    endpoint="statistics",
                    match_id=match_id,
                    team_id=local_id,
                )
                if mode == "reconcile":
                    row.update(
                        provider_fixture_id="90001",
                        provider_team_id=9101,
                        period_basis="unknown",
                        eligible_90=False,
                        parser_version="t31.1+t139-direct:2024",
                    )
                else:
                    row.update(provider_fixture_id="2042404", provider_team_id=159)
                    session.add(
                        ApifFixtureIndex(
                            provider_fixture_id="2042404",
                            provider_league_id=40,
                            season=2026,
                            match_id=match_id,
                            league=match.league,
                            kickoff_utc=match.kickoff_utc,
                            home_provider_id=159,
                            away_provider_id=49,
                            home_team_id=match.home_team_id,
                            away_team_id=match.away_team_id,
                            raw_location=row["raw_location"],
                            raw_sha256=row["raw_sha256"],
                            captured_utc=row["captured_utc"],
                            parser_version=row["parser_version"],
                            evidence={},
                        )
                    )
            session.flush()
            session.add(MatchStat(**row))
    finally:
        engine.dispose()
    return 1


def _archive(request, mode, tmp_path, monkeypatch, *, affected):
    fixture_name = MODES[mode][0]
    fixture = request.getfixturevalue(fixture_name)
    if mode == "reconcile":
        approve_fixture_cups(fixture[1])
    database = fixture[1] if mode == "canonical-apply" else fixture[0]
    count = _seed_technical_row(database, mode, affected=affected)
    release = LocalRelease(tmp_path / "release")
    technical = publish(database, tmp_path / "shards", release)
    archive = tmp_path / "feed"
    cloud_feeds.export_feeds(database, archive, date(2026, 12, 5), "t154-seed")
    if mode == "canonical-apply":
        _strip_unknown_catalogue_files(archive)
        _seed_provider_original(database.parent, archive)
        path, _ = approved_link(archive)
        monkeypatch.setattr(cloud_feeds, "CANONICAL_APPROVALS_PATH", path)
    release.downloads.clear()
    return archive, release, technical, count


def _files(directory):
    return {
        path.relative_to(directory): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file()
    }


def _run_cli(monkeypatch, work, archive, mode):
    work.mkdir()
    summary = work / "summary.md"
    extra = ("--leagues", "18") if mode == "scoped-reconcile" else ()
    with monkeypatch.context() as cli:
        cli.chdir(work)
        cli.setenv("GITHUB_ACTIONS", "true")
        cli.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
        cli.setenv("ZUCAI_OPERATION", "reconcile")
        cli.setenv("GITHUB_STEP_SUMMARY", str(summary))
        cli.setattr(
            sys,
            "argv",
            ["cloud_feeds", mode, "--archive", str(archive), "--run-id", "t154", *extra],
        )
        with responses.RequestsMock() as requests:
            try:
                cloud_feeds.main()
            finally:
                assert len(requests.calls) == 0
    return summary


def _assert_local_merge(database, mode):
    _, match, old, new = MODES[mode]
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(
            "SELECT home_team_id FROM matches WHERE match_id=?", (match,)
        ).fetchone() == (new,)
        assert db.execute("SELECT 1 FROM teams WHERE id=?", (old,)).fetchone() is None
        assert db.execute("SELECT count(*) FROM match_stats").fetchone() == (0,)


@pytest.mark.parametrize("mode", MODES)
def test_trial_blocks_stale_technical_rows_without_publishing(request, tmp_path, monkeypatch, mode):
    archive, release, technical, count = _archive(
        request, mode, tmp_path, monkeypatch, affected=True
    )
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    if mode == "scoped-reconcile":
        # Loss of the newly written audit must not let the valid merge publish stale rows.
        actual = apif_scoped_reconcile.reconcile_scoped

        def no_receipt(database, *args, **kwargs):
            result = actual(database, *args, **kwargs)
            (database.parent / SCOPED_AUDIT).unlink()
            return result

        monkeypatch.setattr(apif_scoped_reconcile, "reconcile_scoped", no_receipt)
    archive_before, release_before = _files(archive), _files(release.root)
    work = tmp_path / "work"
    with pytest.raises((SystemExit, ValueError), match=FAILURE):
        _run_cli(monkeypatch, work, archive, mode)
    assert _files(archive) == archive_before
    assert _files(release.root) == release_before
    _assert_local_merge(work / "data/zucai.db", mode)
    assert release.downloads == [(row["tag"], row["name"]) for row in technical["row_shards"]]
    summary = (work / "summary.md").read_text()
    assert FAILURE in summary
    shard = technical["row_shards"][0]
    _, _, old, new = MODES[mode]
    assert f"| `{shard['tag']}/{shard['name']}` | {old} | {new} | {count} |" in summary


@pytest.mark.parametrize("mode", MODES)
def test_trial_no_impact_matches_previous_publication(request, tmp_path, monkeypatch, mode):
    archive, release, technical, _ = _archive(request, mode, tmp_path, monkeypatch, affected=False)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    baseline = tmp_path / "baseline"
    shutil.copytree(archive, baseline)
    now = datetime.now(UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz is not None else now.replace(tzinfo=None)

    for module in (cloud_feeds, apif_scoped_reconcile, identity_canonical):
        monkeypatch.setattr(module, "datetime", FrozenDateTime)

    with monkeypatch.context() as before:
        before.setattr(identity_trial, "verify_merge_restore", lambda *_: None)
        _run_cli(monkeypatch, tmp_path / "before", baseline, mode)
        assert not release.downloads
    work = tmp_path / "work"
    _run_cli(monkeypatch, work, archive, mode)
    assert release.downloads == [(row["tag"], row["name"]) for row in technical["row_shards"]]
    assert _files(archive) == _files(baseline)
    _assert_local_merge(work / "data/zucai.db", mode)


def test_trial_reuses_t153_with_audit_from_current_scoped_merge(request, tmp_path, monkeypatch):
    mode = "scoped-reconcile"
    archive, release, technical, _ = _archive(request, mode, tmp_path, monkeypatch, affected=True)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    assert not (archive / SCOPED_AUDIT).exists()
    frozen_technical = (archive / ROWS_MANIFEST).read_bytes()
    work = tmp_path / "work"
    _run_cli(monkeypatch, work, archive, mode)
    _assert_local_merge(work / "data/zucai.db", mode)
    assert (archive / SCOPED_AUDIT).is_file()
    assert (archive / ROWS_MANIFEST).read_bytes() == frozen_technical
    assert release.downloads == [(row["tag"], row["name"]) for row in technical["row_shards"]]
    reader = tmp_path / "published" / "data/zucai.db"
    cloud_feeds.restore_feeds(archive, reader)
    inserted = restore_rows(reader, archive, release=release)
    with closing(sqlite3.connect(reader)) as db:
        for table in ("match_stats", "match_events", "match_lineups"):
            assert inserted[table] == 1
            assert db.execute(f"SELECT team_id FROM {table}").fetchall() == [(7079,)]


def test_t186_no_space_during_trial_never_publishes_a_partial_merge(request, tmp_path, monkeypatch):
    archive, release, _, _ = _archive(request, "reconcile", tmp_path, monkeypatch, affected=True)
    before = _files(archive), _files(release.root)
    work = tmp_path / "work"

    def no_space(*args, **kwargs):
        raise OSError(errno.ENOSPC, "offline trial disk full")

    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    monkeypatch.setattr(identity_trial, "restore_rows", no_space)
    with pytest.raises((SystemExit, ValueError), match=FAILURE):
        _run_cli(monkeypatch, work, archive, "reconcile")
    assert "OSError" in (work / "summary.md").read_text()
    assert (_files(archive), _files(release.root)) == before
