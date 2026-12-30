"""T164-5 durability across a killed process, using offline HTTP and local Git."""

import hashlib
import json
import multiprocessing
import os
import shutil
import signal
import sqlite3
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import pytest
import responses

from test_forecast_archive import staged_run
from test_publish_script import git
from test_stats_batch import NOW, Release
from test_stats_batch import batch as batch
from test_t141_people_tail import people_response
from test_t164_batch_backfill import CONSTRUCTED
from zucai import stats_people_queue
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.forecast_archive import publish_forecasts
from zucai.models import ApifFixtureIndex, Match
from zucai.sources.api_football import API
from zucai.stats_audit import AUDIT_FIELDS, audit_files
from zucai.stats_batch import collect_batch, save_json
from zucai.stats_cursor import cursor_files, load_cursor
from zucai.stats_people_queue import AUDIT, TeamScope
from zucai.stats_people_rows import PEOPLE_MANIFEST
from zucai.stats_release import ReleaseHttpError
from zucai.stats_rows import restore_rows
from zucai.stats_schedule import empty_cursor, plan, record, unit
from zucai.stats_scope import DETAILS
from zucai.stats_storage import read_audit
from zucai.stats_tail import CHECKPOINT_INTERVAL, TailBudget, publish_feed_checkpoint

PROVIDER_ORDER = ("103", "102")
BRANCH = "data/football-feeds"
SCRIPT = Path(__file__).parents[1] / "scripts/publish-football-feeds.sh"
ROW_TABLES = ("match_stats", "match_events", "match_lineups")
CURSOR = "state/stats_backfill_cursor.json"
COVERAGE = "state/stats_coverage.json"
QUOTA = "state/api_football_quota.json"


def _seed_remote(tmp_path, archive):
    stage, run = staged_run(tmp_path / "frozen-stage", "existing-daily")
    publish_forecasts(archive, stage, run)
    (archive / ".gitattributes").write_text(
        "models/** -text\nforecasts/** -text whitespace=cr-at-eol\nforecast_manifest.json -text\n"
    )
    remote = tmp_path / "archive.git"
    git(tmp_path, "init", "--bare", str(remote))
    git(archive, "init", "-b", BRANCH)
    git(archive, "config", "user.name", "Offline Test")
    git(archive, "config", "user.email", "test@example.invalid")
    git(archive, "add", ".")
    git(archive, "commit", "-m", "frozen predictions and technical seed")
    git(archive, "remote", "add", "origin", str(remote))
    git(archive, "push", "-u", "origin", "HEAD")
    return remote, git(remote, "rev-parse", BRANCH)


def _clone(remote, destination):
    git(destination.parent, "clone", "--branch", BRANCH, str(remote), str(destination))
    return destination


def _register(http, fixture_ids, *, log=None, before_response=None, league_overrides=None):
    sample = json.loads(CONSTRUCTED.read_bytes())
    members = {str(row["fixture"]["id"]): row for row in sample["response"]}

    def answer(fixture_id, body):
        def callback(_request):
            if log is not None:
                with log.open("a") as stream:
                    stream.write(fixture_id + "\n")
            if before_response is not None:
                before_response(fixture_id)
            return 200, {"Content-Type": "application/json"}, body

        return callback

    for fixture_id in fixture_ids:
        member = members[fixture_id]
        if (league_overrides or {}).get(fixture_id) is not None:
            member = dict(member, league=dict(member["league"], id=league_overrides[fixture_id]))
        payload = dict(sample, parameters={"ids": fixture_id}, results=1, response=[member])
        http.add_callback(
            responses.GET,
            f"{API}/fixtures?ids={fixture_id}",
            callback=answer(fixture_id, json.dumps(payload, ensure_ascii=False)),
        )


def _collect(batch, run_id, waiting, publisher=None, *, include_people=False, leagues="2"):
    database, archive, release, client = batch
    return collect_batch(
        database,
        archive,
        plan(leagues, "2024", ",".join(DETAILS), NOW),
        release=release,
        run_id=run_id,
        now=NOW,
        daily=True,
        phase="tail",
        tail_budget=TailBudget(NOW, waiting),
        fixture_batch_charge=1,
        include_people=include_people,
        client_factory=client,
        **({"publish_checkpoint": publisher} if publisher is not None else {}),
    )


def _publish(archive, receipt, *, pause_push=None):
    env = {
        "GITHUB_RUN_ID": "offline-t164-5",
        "GITHUB_RUN_ATTEMPT": "1",
        "T164_TEST_PAUSE_PUSH": str(pause_push or ""),
    }
    with patch.dict(os.environ, env):
        publish_feed_checkpoint(archive, receipt, publisher=SCRIPT)


def _assert_snapshot(archive, release, database, fixtures, *, league_overrides=None):
    manifest = archive_info(archive)
    cursor_parts = cursor_files(archive / CURSOR)
    assert cursor_parts and not (archive / CURSOR).exists()
    for path in (*cursor_parts, *audit_files(archive / AUDIT)):
        assert (
            manifest["files"][path.relative_to(archive).as_posix()]
            == hashlib.sha256(path.read_bytes()).hexdigest()
        )
    cursor = load_cursor(archive / CURSOR)["records"]
    for fixture in fixtures:
        league = (league_overrides or {}).get(fixture, 2)
        for endpoint in DETAILS:
            entry = cursor[f"apif:{league}:2024:{endpoint}:{fixture}:history"]
            assert entry["attempts"] == entry["batch_attempts"] == 1
            assert entry["outcome"] in {"ok", "empty"}
    assert {row["unit"]["fixture_id"] for row in cursor.values() if row["attempts"]} == set(
        fixtures
    )
    assert COVERAGE in manifest["files"]
    quota = json.loads((archive / QUOTA).read_bytes())
    assert quota["used"] == len(fixtures)
    tail = manifest["collection"]["stats_tail"]
    assert sum(tail["requests_by_beijing_day"].values()) == len(fixtures)
    assert sum(tail["fixtures_by_beijing_day"].values()) == len(fixtures)
    raw_archives = manifest["technical_data"]["raw_archives"]
    assert len(raw_archives) == len(fixtures)
    for asset in raw_archives:
        original = (release.root / asset["tag"] / asset["name"]).read_bytes()
        assert hashlib.sha256(original).hexdigest() == asset["sha256"]
    restore_feeds(archive, database)
    restore_rows(database, archive, release=release)
    rows = _rows_at(database, release)
    assert all(rows.values())
    return rows


def _rows_at(database, release):
    """Compare complete SQL rows while independently checking provider provenance."""
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        normalized = {}
        for table_name in ROW_TABLES:
            rows = []
            for entry in db.execute(f"SELECT * FROM {table_name} ORDER BY id"):
                row = dict(entry)
                bundle, locator = row["raw_location"].removeprefix("release:").split("#", 1)
                member, pointer = locator.split("?fixture=", 1)
                assert pointer == f"{row['provider_fixture_id']}/{row['endpoint']}"
                with ZipFile(release.root / bundle) as source:
                    raw = source.read(member)
                    metadata = json.loads(source.read(member + ".meta.json"))
                assert hashlib.sha256(raw).hexdigest() == row["raw_sha256"] == metadata["sha256"]
                assert json.loads(raw)["parameters"]["ids"] == row["provider_fixture_id"]
                row["raw_location"] = pointer
                rows.append(row)
            normalized[table_name] = rows
    return normalized


@pytest.fixture
def checkpoint_run(batch, tmp_path, monkeypatch):
    database, archive, release, client = batch
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 1)
    monkeypatch.setattr("zucai.stats_batch.MAX_FIXTURES", 1)
    legacy_cursor = empty_cursor()
    record(legacy_cursor, unit("fd", "E0", 2024, league="英超"), "pending", NOW)
    save_json(database.parent / CURSOR, legacy_cursor)
    legacy_audit = database.parent / AUDIT
    legacy_audit.parent.mkdir(parents=True, exist_ok=True)
    original_audit = (",".join(AUDIT_FIELDS) + "\n").encode()
    legacy_audit.write_bytes(original_audit)
    initial = archive_info(archive)
    export_feeds(database, archive, NOW.date(), "legacy-seed", collection=initial["collection"])
    original_cursor = (archive / CURSOR).read_bytes()
    control_db = tmp_path / "control/data/feeds.db"
    shutil.copytree(database.parent, control_db.parent)
    control_archive = tmp_path / "control/archive"
    shutil.copytree(archive, control_archive)
    control = (control_db, control_archive, Release(tmp_path / "control/release"), client)
    remote, base = _seed_remote(tmp_path, archive)
    return SimpleNamespace(
        batch=batch,
        control=control,
        remote=remote,
        base=base,
        path=tmp_path,
        original_cursor=original_cursor,
        original_audit=original_audit,
    )


def _hold(marker):
    marker.touch()
    time.sleep(60)
    raise AssertionError("The parent should kill this collector at the marked boundary")


def _interrupt(run, boundary):
    root = run.path
    ready, calls, errors = (root / name for name in ("ready", "calls.txt", "child-errors.txt"))
    if boundary in {"during-first-push", "during-push"}:
        hook = run.remote / "hooks/pre-receive"
        hook.write_text(
            '#!/bin/sh\nif [ -n "$T164_TEST_PAUSE_PUSH" ]; then\n'
            '  : > "$T164_TEST_PAUSE_PUSH"\n  exec sleep 60\nfi\n'
        )
        hook.chmod(0o755)

    def child():
        os.setsid()

        def before_response(fixture_id):
            if fixture_id == PROVIDER_ORDER[1] and boundary == "during-collection":
                _hold(ready)

        def publisher(archive, receipt):
            second = receipt["requests"] > 0 and receipt["checkpoint"] == 2
            before_migration = receipt["checkpoint"] == 1 and boundary == "during-first-push"
            if second and boundary == "after-upload":
                _hold(ready)
            _publish(
                archive,
                receipt,
                pause_push=ready
                if before_migration or (second and boundary == "during-push")
                else None,
            )
            if second and boundary == "after-push":
                _hold(ready)

        try:
            with responses.RequestsMock() as http:
                _register(http, PROVIDER_ORDER, log=calls, before_response=before_response)
                report = _collect(run.batch, "interrupted", lambda: False, publisher)
                raise AssertionError(f"Collector passed the selected failure boundary: {report}")
        except BaseException:
            errors.write_text(traceback.format_exc())
            raise

    process = multiprocessing.get_context("fork").Process(target=child)
    process.start()
    try:
        deadline = time.monotonic() + 20
        while not ready.exists() and process.is_alive() and time.monotonic() < deadline:
            time.sleep(0.025)
        assert ready.exists(), errors.read_text() if errors.exists() else "Boundary not reached"
        assert os.getpgid(process.pid) == process.pid
    finally:
        if process.is_alive():
            if os.getpgid(process.pid) == process.pid:
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        process.join(10)
    assert process.exitcode == -signal.SIGKILL
    assert calls.read_text().splitlines() == list(
        PROVIDER_ORDER[:1] if boundary == "during-first-push" else PROVIDER_ORDER
    )


@pytest.mark.skipif("fork" not in multiprocessing.get_all_start_methods(), reason="needs SIGKILL")
@pytest.mark.parametrize(
    ("boundary", "saved"),
    [
        ("during-first-push", 0),
        ("during-collection", 1),
        ("after-upload", 1),
        ("during-push", 1),
        ("after-push", 2),
    ],
)
def test_killed_collector_leaves_only_complete_checkpoints_and_resumes(
    checkpoint_run, boundary, saved, without_halves
):
    run = checkpoint_run
    _, _, release, client = run.batch
    _interrupt(run, boundary)
    assert int(git(run.remote, "rev-list", "--count", f"{run.base}..{BRANCH}")) == saved
    assert (
        git(
            run.remote,
            "diff",
            "--name-only",
            run.base,
            BRANCH,
            "--",
            "models",
            "forecasts",
            "forecast_manifest.json",
        )
        == ""
    )

    remote = _clone(run.remote, run.path / "fresh")
    visible_db = run.path / "visible/feeds.db"
    assert (remote / AUDIT).read_bytes() == run.original_audit
    if saved:
        _assert_snapshot(remote, release, visible_db, PROVIDER_ORDER[:saved])
    else:
        assert cursor_files(remote / CURSOR) == (remote / CURSOR,)
        assert (remote / CURSOR).read_bytes() == run.original_cursor
        assert audit_files(remote / AUDIT) == (remote / AUDIT,)

    resume_db = run.path / "resume/feeds.db"
    restore_feeds(remote, resume_db)
    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER[saved:])
        report = _collect((resume_db, remote, release, client), "resumed", lambda: False, _publish)
        assert not report.get("archive_failed"), report
        assert [call.request.url.rsplit("=", 1)[-1] for call in http.calls] == list(
            PROVIDER_ORDER[saved:]
        )
    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER)
        control = _collect(run.control, "continuous", lambda: False)
        assert not control.get("archive_failed") and control["requests"] == len(PROVIDER_ORDER)
    final = _clone(run.remote, run.path / "completed")
    final_db = run.path / "final/feeds.db"
    assert _assert_snapshot(final, release, final_db, PROVIDER_ORDER) == _rows_at(
        run.control[0], run.control[2]
    )
    assert (final / AUDIT).read_bytes() == run.original_audit

    def logical_receipt(row):
        location = row.get("raw_location", "")
        return {**row, "raw_location": location.rsplit("?fixture=", 1)[-1]}

    assert [logical_receipt(row) for row in read_audit(final / AUDIT)] == [
        logical_receipt(row) for row in read_audit(run.control[1] / AUDIT)
    ]
    assert {
        key: logical_receipt(row) for key, row in load_cursor(final / CURSOR)["records"].items()
    } == {
        key: logical_receipt(row)
        for key, row in load_cursor(run.control[1] / CURSOR)["records"].items()
    }


def test_checks_queue_once_per_checkpoint_and_stops_after_publication(checkpoint_run):
    run = checkpoint_run
    _, archive, release, _ = run.batch
    events = []
    receipt_metrics = []

    def waiting():
        events.append("queue")
        return events.count("queue") == 2

    def publisher(path, receipt):
        before = git(run.remote, "rev-parse", BRANCH)
        _publish(path, receipt)
        after = git(run.remote, "rev-parse", BRANCH)
        growth = int(git(run.remote, "rev-list", "--disk-usage", "--objects", f"{before}..{after}"))
        receipt_metrics.append((dict(receipt), time.monotonic() - receipt["started_at"], growth))
        if receipt["requests"]:
            assert receipt["changed_bytes"] > 0
            assert receipt["fixtures"] == 1
            events.append("published")

    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER[:1], before_response=lambda _: events.append("request"))
        report = _collect(run.batch, "queue-stop", waiting, publisher)
        assert report["requests"] == len(http.calls) == 1, report
    assert events == ["queue", "request", "published", "queue"]
    assert report["tail_stop"] == "queued"
    assert archive_info(archive)["collection"]["stats_tail"]["tail_stop"] == "queued"
    _assert_snapshot(archive, release, run.path / "queued/feeds.db", PROVIDER_ORDER[:1])
    for receipt, elapsed, growth in receipt_metrics:
        print(
            f"Checkpoint {receipt['checkpoint']}: {elapsed:.3f}s including Release, "
            f"{receipt['changed_bytes']} changed file bytes, {growth} Git object bytes"
        )


def test_elapsed_checkpoint_starts_another_batch_below_the_request_limit(
    checkpoint_run, monkeypatch
):
    run = checkpoint_run
    _, archive, release, client = run.batch
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 50)
    events = []

    def waiting():
        events.append("queue")
        return False

    def before_response(fixture_id):
        events.append(fixture_id)
        if fixture_id == PROVIDER_ORDER[0]:
            client.clock[0] = NOW + CHECKPOINT_INTERVAL

    def publisher(path, receipt):
        _publish(path, receipt)
        events.append((receipt["checkpoint"], receipt["requests"], receipt["final"]))

    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER, before_response=before_response)
        report = _collect(run.batch, "elapsed-checkpoint", waiting, publisher)
        assert report["requests"] == len(http.calls) == 2, report
    assert events == ["queue", "103", (1, 1, False), "queue", "102", (2, 1, True)]
    assert report["checkpoints_committed"] == 2
    _assert_snapshot(archive, release, run.path / "elapsed/feeds.db", PROVIDER_ORDER)


@pytest.mark.parametrize(
    "selection_error",
    [None, ReleaseHttpError(403, "synthetic Release listing denied"), KeyError("id")],
    ids=["rollover", "denied", "invalid-response"],
)
def test_each_checkpoint_selects_before_collecting_and_keeps_old_release_assets(
    batch,
    tmp_path,
    monkeypatch,
    selection_error,
):
    database, archive, release, _ = batch
    cannot_select_second = selection_error is not None
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 1)
    monkeypatch.setattr("zucai.stats_batch.MAX_FIXTURES", 1)
    # The two synthetic fixtures belong to different leagues so the second
    # checkpoint keeps the first unchanged shard and restores across both tags.
    league_overrides = {PROVIDER_ORDER[0]: 61}
    engine = get_engine(database)
    with session_scope(engine) as session:
        index = session.get(ApifFixtureIndex, PROVIDER_ORDER[0])
        index.league, index.provider_league_id = "法甲", 61
        fixture = dict(index.evidence["fixture"], league={"id": 61, "season": 2024})
        index.evidence = dict(index.evidence, fixture=fixture)
        session.get(Match, index.match_id).league = "法甲"
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "separate-checkpoint-scopes")
    remote, base_commit = _seed_remote(tmp_path, archive)

    base_tag = "stats-raw-" + NOW.strftime("%Y%m")
    rollover = base_tag + "-2"
    month = release.root / base_tag
    month.mkdir(parents=True)
    for number in range(700):
        (month / f"retained-{number}").touch()
    observed, published, upload_calls, receipts = [], [], [], []
    original_assets = {}
    select, upload = release.select_monthly_release, release.upload

    def select_for_checkpoint(base):
        assert base == base_tag
        if published and selection_error is not None:
            observed.append(("denied", base))
            raise selection_error
        selected = select(base)
        observed.append(("select", selected.tag, selected.usage()["used"]))
        return selected

    def upload_asset(tag, path):
        upload_calls.append((tag, path.name))
        return upload(tag, path)

    def publisher(directory, receipt):
        _publish(directory, receipt)
        receipts.append((receipt["checkpoint"], receipt["requests"], receipt["final"]))
        if not receipt["requests"]:
            return
        expected_tag = base_tag if receipt["checkpoint"] == 1 else rollover
        checkpoint = archive_info(directory)
        for namespace in ("stats", "stats_tail"):
            assert checkpoint["collection"][namespace]["release_usage"] == {
                "tag": expected_tag,
                "used": len(list((release.root / expected_tag).iterdir())),
            }
        published.append(checkpoint)
        observed.append(("publish", receipt["checkpoint"]))
        if receipt["checkpoint"] == 1:
            assert len(list(month.iterdir())) > 700
            for tag, name in upload_calls:
                original_assets[tag, name] = (release.root / tag / name).read_bytes()

    monkeypatch.setattr(release, "select_monthly_release", select_for_checkpoint)
    monkeypatch.setattr(release, "upload", upload_asset)
    ids = PROVIDER_ORDER[:1] if cannot_select_second else PROVIDER_ORDER
    with responses.RequestsMock() as http:
        _register(
            http,
            ids,
            before_response=lambda fixture: observed.append(("request", fixture)),
            league_overrides=league_overrides,
        )
        result = _collect(batch, "rollover-checkpoints", lambda: False, publisher, leagues="2,61")
        assert result["requests"] == len(http.calls) == len(ids), result

    prefix = [("select", base_tag, 700), ("request", PROVIDER_ORDER[0]), ("publish", 1)]
    if cannot_select_second:
        assert observed == [*prefix, ("denied", base_tag)]
        assert result["archive_failed"] and result["saved_requests"] == 1
        assert result["reason_codes"] == ["ARCHIVE_UPLOAD_FAILED"]
        assert receipts == [(1, 1, False)]
    else:
        assert not result.get("archive_failed") and result["saved_requests"] == 2
        assert receipts == [(1, 1, False), (2, 1, False), (3, 0, True)]
        assert observed == [
            *prefix,
            ("select", rollover, 0),
            ("request", PROVIDER_ORDER[1]),
            ("publish", 2),
        ]
    assert release.selections == ([base_tag] if cannot_select_second else [base_tag, rollover])
    assert original_assets and all(tag == base_tag for tag, _ in original_assets)
    assert all(
        (release.root / tag / name).read_bytes() == original
        for (tag, name), original in original_assets.items()
    )
    assert {tag for tag, name in upload_calls if (tag, name) not in original_assets} == (
        set() if cannot_select_second else {rollover}
    )

    archived = _clone(remote, tmp_path / "published-rollover")
    manifest = archive_info(archived)
    if cannot_select_second:
        assert git(remote, "rev-list", "--count", f"{base_commit}..{BRANCH}") == "1"
        assert manifest == published[0]
    last_tag = release.selections[-1]
    for namespace in ("stats", "stats_tail"):
        assert manifest["collection"][namespace]["release_usage"] == {
            "tag": last_tag,
            "used": len(list((release.root / last_tag).iterdir())),
        }
    first = published[0]["technical_data"]
    final = manifest["technical_data"]
    assert all(shard in final["row_shards"] for shard in first["row_shards"])
    assert final["raw_archives"][:1] == first["raw_archives"]
    assert {shard["tag"] for shard in final["row_shards"]} == set(release.selections)
    for raw in final["raw_archives"]:
        assert raw["checksum_asset"]["tag"] == raw["tag"]
    assert final["checksum_asset"]["tag"] == release.selections[-1]
    restored = tmp_path / "rollover-restored" / "feeds.db"
    _assert_snapshot(archived, release, restored, ids, league_overrides=league_overrides)
    for fixture, tag in zip(ids, release.selections, strict=True):
        with sqlite3.connect(restored) as db:
            for table in ROW_TABLES:
                paths = db.execute(
                    f"SELECT DISTINCT raw_location FROM {table} WHERE provider_fixture_id=?",
                    (fixture,),
                ).fetchall()
                assert paths and all(path.startswith(f"release:{tag}/") for (path,) in paths)


def test_failed_release_integrity_check_keeps_last_published_checkpoint(
    checkpoint_run, monkeypatch
):
    run = checkpoint_run
    _, _, release, _ = run.batch
    upload = release.upload
    published = []

    def upload_with_corruption(tag, path):
        descriptor = upload(tag, path)
        if path.name == "stats-raw-bad-release-cp-002.zip":
            invalid = b"not the checked archive"
            (release.root / tag / path.name).write_bytes(invalid)
            return {**descriptor, "sha256": hashlib.sha256(invalid).hexdigest()}
        return descriptor

    def publisher(archive, receipt):
        _publish(archive, receipt)
        published.append(receipt["checkpoint"])

    monkeypatch.setattr(release, "upload", upload_with_corruption)
    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER)
        report = _collect(run.batch, "bad-release", lambda: False, publisher)
        assert report["requests"] == len(http.calls) == 2, report
    assert report["archive_failed"] and report["saved_requests"] == 1
    assert published == [1]
    assert git(run.remote, "rev-list", "--count", f"{run.base}..{BRANCH}") == "1"
    published_archive = _clone(run.remote, run.path / "valid")
    _assert_snapshot(published_archive, release, run.path / "verified/feeds.db", PROVIDER_ORDER[:1])


def test_checkpoint_waits_until_all_pages_of_a_team_endpoint_are_saved(checkpoint_run, monkeypatch):
    run = checkpoint_run
    _, archive, release, _ = run.batch
    monkeypatch.setattr(
        stats_people_queue, "people_teams", lambda *_: ([TeamScope(47, False, NOW, True)], {})
    )
    queue = iter([False, True])
    committed = []

    def publisher(path, receipt):
        _publish(path, receipt)
        if receipt["requests"]:
            committed.append(receipt["requests"])

    with responses.RequestsMock() as http:
        for page in (1, 2):
            query = "team=47" if page == 1 else "team=47&page=2"
            http.get(
                f"{API}/coachs?{query}", json=people_response("coachs", 47, page=page, total=2)
            )
        report = _collect(
            run.batch, "team-pages", lambda: next(queue), publisher, include_people=True
        )
        assert report["requests"] == len(http.calls) == 2, report
    assert committed == [2]
    assert report["saved_requests"] == 2 and report["tail_stop"] == "queued"
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]
    assert json.loads((archive / QUOTA).read_bytes())["used"] == 2
    people = [row for row in read_audit(archive / AUDIT) if row["endpoint"] == "coachs"]
    assert {row["outcome"] for row in people} == {"empty", "page"}
    for row in people:
        bundle, member = row["raw_location"].removeprefix("release:").split("#", 1)
        with ZipFile(release.root / bundle) as source:
            raw = source.read(member)
        assert hashlib.sha256(raw).hexdigest() == row["raw_sha256"]


def _people_pages(http, monkeypatch, teams, *, on_response=None):
    """One synthetic single-page answer per endpoint, even at the real batch size."""
    monkeypatch.setattr(
        stats_people_queue,
        "people_teams",
        lambda *_: ([TeamScope(t, False, NOW, True) for t in teams], {}),
    )

    def answer(request):
        endpoint, team = request.url.removeprefix(API + "/").split("?team=")
        if on_response:
            on_response()
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(people_response(endpoint, team)),
        )

    for endpoint in stats_people_queue.PEOPLE_ENDPOINTS:
        http.add_callback(responses.GET, f"{API}/{endpoint}", callback=answer)


def test_t238_full_batch_waits_for_request_600_and_keeps_polling(batch, monkeypatch):
    polls, saves = [], []
    with responses.RequestsMock() as http:
        _people_pages(http, monkeypatch, range(1, 201))
        report = _collect(
            batch,
            "full-size",
            lambda: polls.append(len(http.calls)),
            lambda _, r: saves.append((len(http.calls), r["requests"], r["final"])),
            include_people=True,
            leagues="39",
        )
    assert report["requests"] == 600 and not report.get("archive_failed"), report
    assert saves == [(600, 600, False), (600, 0, True)]
    assert polls == list(range(0, 600, 50))


def test_t238_first_batch_clock_excludes_initial_recheck(batch, monkeypatch):
    from zucai import stats_batch

    client = batch[-1]
    recheck = stats_batch.retry_fixture_links
    saves = []

    def slow_recheck(*args, **kwargs):
        result = recheck(*args, **kwargs)
        client.clock[0] += CHECKPOINT_INTERVAL
        return result

    monkeypatch.setattr(stats_batch, "retry_fixture_links", slow_recheck)
    monkeypatch.setattr(stats_batch, "MAX_FIXTURES", 1)
    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER)
        report = _collect(
            batch,
            "slow-setup",
            lambda: False,
            lambda _, r: saves.append((r["requests"], r["final"])),
        )
    assert report["requests"] == 2, report
    assert saves == [(2, True)]


def test_t238_queue_after_100_saves_same_pages_as_uninterrupted_prefix(checkpoint_run, monkeypatch):
    run = checkpoint_run

    def collect(sample, stop):
        client = sample[-1]
        client.clock[0] = NOW
        polls, saves = [], []

        def waiting():
            polls.append(len(http.calls))
            return stop and len(http.calls) == 101

        def publish(path, receipt):
            pages = [
                (row["record_key"], row["outcome"], row["raw_sha256"])
                for row in read_audit(path / AUDIT)
            ]
            saves.append((receipt["requests"], pages, (path / COVERAGE).read_bytes()))

        def finish_first_batch():
            # Start batch two at 1, so the next checks must be at 51 and 101.
            client.clock[0] = NOW + CHECKPOINT_INTERVAL

        with responses.RequestsMock() as http:
            _people_pages(http, monkeypatch, range(1, 36), on_response=finish_first_batch)
            report = _collect(sample, "prefix", waiting, publish, include_people=True, leagues="39")
        assert not report.get("archive_failed"), report
        return report, polls, saves

    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 600)
    report, polls, saved = collect(run.batch, True)
    assert polls == [0, 1, 51, 101]
    assert report["tail_stop"] == "queued" and report["saved_requests"] == 101
    assert [count for count, _, _ in saved] == [1, 100]
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 100)
    control, _, uninterrupted = collect(run.control, False)
    assert control["saved_requests"] == 105
    assert saved == uninterrupted[:2]


def test_t238_recheck_is_not_republished_and_idle_stop_only_updates_manifest(
    checkpoint_run, monkeypatch, caplog
):
    from zucai import stats_batch

    run = checkpoint_run
    database, archive, _, _ = run.batch
    recheck = stats_batch.retry_fixture_links

    def update_context(*args, **kwargs):
        return dict(recheck(*args, **kwargs), index_updates=4)

    monkeypatch.setattr(stats_batch, "retry_fixture_links", update_context)
    prior = {"stats_tail": {"requests_by_beijing_day": {"2026-11-04": 17}}}
    export_feeds(database, archive, NOW.date(), "earlier", collection=prior)
    snapshots, calls = [], []
    caplog.set_level("INFO", logger="zucai.stats_batch")

    def publish(path, receipt):
        snapshots.append(
            {
                p.relative_to(path).as_posix(): p.read_bytes()
                for p in path.rglob("*")
                if p.is_file() and ".git" not in p.parts
            }
        )
        calls.append((rows.call_count, people.call_count, export.call_count))

    with (
        patch.object(stats_batch, "publish_rows", wraps=stats_batch.publish_rows) as rows,
        patch.object(
            stats_batch, "publish_people_rows", wraps=stats_batch.publish_people_rows
        ) as people,
        patch.object(stats_batch, "export_feeds", wraps=stats_batch.export_feeds) as export,
        responses.RequestsMock() as http,
    ):
        _people_pages(http, monkeypatch, [47, 772])
        report = _collect(
            run.batch,
            "recheck",
            lambda: len(http.calls) == 3,
            publish,
            include_people=True,
            leagues="39",
        )

    assert report["tail_stop"] == "queued" and report["context_updates"] == 4, report
    assert calls == [(1, 1, 1), (1, 2, 2), (1, 3, 3), (1, 3, 3)]
    before, after = snapshots[-2:]
    assert {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)} == {
        "feed_manifest.json"
    }
    tail = archive_info(archive)["collection"]["stats_tail"]
    assert tail["tail_stop"] == "queued" and tail["saved_requests"] == 3
    assert tail["requests_by_beijing_day"] == {"2026-11-04": 20}
    assert len(archive_info(archive)["technical_data"]["raw_archives"]) == 1
    assert len(json.loads(after[PEOPLE_MANIFEST])["raw_archives"]) == 3
    for name, count in (
        ("算进度", 3),
        ("传原件", 3),
        ("publish_rows", 1),
        ("publish_people_rows", 3),
        ("export_feeds", 3),
        ("发布脚本", 4),
    ):
        lines = [line for line in caplog.messages if line.startswith(f"补采存档 {name} ")]
        assert len(lines) == count
        for line in lines:
            _, _, seconds, unit = line.split()
            assert float(seconds) >= 0 and unit == "秒"


def test_t238_pending_fixture_before_queue_stop_still_updates_coverage(checkpoint_run):
    run = checkpoint_run
    _, archive, _, _ = run.batch
    with responses.RequestsMock() as http:
        _register(http, PROVIDER_ORDER[:1])
        report = _collect(run.batch, "new-pending", lambda: bool(http.calls), lambda *_: None)
    assert report["tail_stop"] == "queued" and report["saved_requests"] == 1
    # Preparing the next fixture registered pending work even though no request went out.
    records = load_cursor(archive / CURSOR)["records"]
    for endpoint in DETAILS:
        entry = records[f"apif:2:2024:{endpoint}:{PROVIDER_ORDER[1]}:history"]
        assert entry["outcome"] == "pending" and not entry["attempts"]
    rows = report["coverage"]["rows"]
    assert {
        row["endpoint"]: row["expected"] for row in rows if row["endpoint"] in DETAILS
    } == dict.fromkeys(DETAILS, 2)
    assert json.loads((archive / COVERAGE).read_bytes()) == report["coverage"]
