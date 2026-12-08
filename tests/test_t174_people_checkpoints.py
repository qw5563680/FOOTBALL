"""Exercise complete, paused and resumed personnel checkpoints on local archives."""

import json
import shutil
import sqlite3
from datetime import timedelta
from hashlib import sha256
from zipfile import ZipFile

import pytest
import responses

from test_stats_batch import NOW
from test_t141_people_store import content
from test_t141_people_tail import calls, people_response
from test_t164_tail_checkpoints import QUOTA
from test_t164_tail_checkpoints import batch as batch
from test_t164_tail_checkpoints import checkpoint_run as checkpoint_run
from zucai import stats_people_queue
from zucai.cloud_feeds import archive_info, restore_feeds
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_people_queue import AUDIT, PEOPLE_ENDPOINTS, TeamScope
from zucai.stats_people_rows import PEOPLE_MANIFEST, read_people_manifest, restore_people_rows
from zucai.stats_release import sha256 as file_sha256
from zucai.stats_schedule import plan
from zucai.stats_scope import DETAILS
from zucai.stats_storage import read_audit
from zucai.stats_tail import TailBudget

TABLES = {
    "coachs": "coach_tenures",
    "transfers": "player_transfers",
    "players/squads": "team_squad_snapshots",
}
SAMPLES = {
    (47, "coachs"): "coachs-47",
    (47, "transfers"): "transfers-47",
    (47, "players/squads"): "squads-47",
    (772, "transfers"): "transfers-772",
}
ROWS = {"coachs": 3, "transfers": 17, "players/squads": 3}


def teams(monkeypatch, providers):
    monkeypatch.setattr(
        stats_people_queue,
        "people_teams",
        lambda *_: ([TeamScope(team, team == 772, NOW, True) for team in providers], {}),
    )


def page_bodies(team, endpoint, *, pages=1):
    sample = SAMPLES.get((team, endpoint))
    if sample is None:
        return [json.dumps(people_response(endpoint, team)).encode()]
    raw = content(sample)
    if pages == 1:
        return [raw]
    document = json.loads(raw)
    rows = document["response"]
    return [
        json.dumps(
            {
                **document,
                "parameters": {"team": str(team), **({"page": str(page)} if page > 1 else {})},
                "results": len(retained),
                "paging": {"current": page, "total": 2},
                "response": retained,
            }
        ).encode()
        for page, retained in zip((1, 2), (rows[:1], rows[1:]), strict=True)
    ]


def fixtures(providers, *, paginated=None):
    return [
        (team, endpoint, page, raw)
        for team in providers
        for endpoint in PEOPLE_ENDPOINTS
        for page, raw in enumerate(
            page_bodies(team, endpoint, pages=2 if (team, endpoint) == paginated else 1), 1
        )
    ]


def request_keys(documents):
    return [
        (endpoint, {"team": [str(team)], **({"page": [str(page)]} if page > 1 else {})})
        for team, endpoint, page, _ in documents
    ]


def register(http, documents):
    for team, endpoint, page, raw in documents:
        extra = f"&page={page}" if page > 1 else ""
        http.get(f"{API}/{endpoint}?team={team}{extra}", body=raw, content_type="application/json")


class Publications:
    def __init__(self, root):
        self.root = root
        self.snapshots = []

    def __call__(self, archive, receipt):
        path = self.root / str(len(self.snapshots))
        shutil.copytree(archive, path)
        self.snapshots.append((path, receipt))

    @property
    def requests(self):
        return [receipt["requests"] for _, receipt in self.snapshots]


def _run(batch, run_id, publications, *, at=NOW, waiting=lambda: False):
    database, archive, release, client = batch
    client.clock[0] = at
    return collect_batch(
        database,
        archive,
        plan("39", "2024", ",".join(DETAILS), at),
        release=release,
        run_id=run_id,
        now=at,
        daily=True,
        phase="tail",
        tail_budget=TailBudget(at, waiting),
        fixture_batch_charge=1,
        include_people=True,
        client_factory=client,
        publish_checkpoint=publications,
    )


def _check_snapshot(archive, release, dest, documents, completed):
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]
    restore_feeds(archive, dest)
    count = restore_people_rows(dest, archive, release=release)
    expected = {
        table: ROWS[endpoint] if (47, endpoint) in completed else 0
        for endpoint, table in TABLES.items()
    }
    # The empty squad endpoint records one explicit, non-player snapshot.
    empty_squads = int((772, "players/squads") in completed)
    expected["team_squad_snapshots"] += empty_squads
    assert count == expected
    shards = read_people_manifest(archive)
    assert {key: shard["rows"] for key, shard in shards["shards"].items()} == {
        key: rows for key, rows in expected.items() if rows
    }

    raw_archives = {}
    for asset in shards["raw_archives"]:
        asset_key = f"{asset['tag']}/{asset['name']}"
        path = release.root / asset_key
        assert path.stat().st_size == asset["size"] and file_sha256(path) == asset["sha256"]
        raw_archives[asset_key] = path
    audits = [row for row in read_audit(archive / AUDIT) if row["endpoint"] in PEOPLE_ENDPOINTS]
    final = [row for row in audits if row["outcome"] in {"ok", "empty"}]
    assert [(int(row["record_key"].split(":")[1]), row["endpoint"]) for row in final] == list(
        completed
    )
    assert len({(row["endpoint"], row["record_key"]) for row in audits}) == len(audits)
    expected_originals = [
        (endpoint, str(team), str(page), sha256(raw).hexdigest())
        for team, endpoint, page, raw in documents
    ]
    actual_originals = []
    for row in audits:
        bundle, member = row["raw_location"].removeprefix("release:").split("#", 1)
        with ZipFile(raw_archives[bundle]) as archive_zip:
            raw = archive_zip.read(member)
        assert sha256(raw).hexdigest() == row["raw_sha256"]
        payload = json.loads(raw)
        actual_originals.append(
            (
                payload["get"],
                payload["parameters"]["team"],
                str(payload["paging"]["current"]),
                row["raw_sha256"],
            )
        )
    assert actual_originals == expected_originals

    with sqlite3.connect(dest) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM team_squad_snapshots WHERE row_kind = 'empty'"
        ).fetchone() == (empty_squads,)
        for endpoint, table in TABLES.items():
            archived = {
                (row["raw_location"], row["raw_sha256"])
                for row in audits
                if row["endpoint"] == endpoint and row["outcome"] in {"ok", "empty", "page"}
            }
            restored = set(conn.execute(f"SELECT raw_location, raw_sha256 FROM {table}"))
            assert restored <= archived
    return audits


@pytest.mark.parametrize("providers", [(47,), (47, 772)])
def test_people_continue_writing_and_finish_without_duplicate_rows(
    checkpoint_run, monkeypatch, providers
):
    run = checkpoint_run
    _, _, release, _ = run.batch
    teams(monkeypatch, providers)
    documents = fixtures(providers, paginated=(47, "coachs") if len(providers) > 1 else None)
    completed = list(dict.fromkeys((team, endpoint) for team, endpoint, _, _ in documents))
    published = Publications(run.path / "published")

    with responses.RequestsMock() as http:
        register(http, documents)
        outcome = _run(run.batch, "all-people", published)
        assert outcome["requests"] == len(documents) and calls(http) == request_keys(documents)
    assert not outcome.get("archive_failed"), outcome
    assert not outcome.get("tail_stop")
    assert outcome["people"]["ok"] == 3 and outcome["people"].get("empty", 0) == (
        3 if len(providers) > 1 else 0
    )
    assert outcome["checkpoints_committed"] == len(completed)
    expected_requests = [2 if len(providers) > 1 else 1, *([1] * (len(completed) - 1)), 0]
    assert published.requests == expected_requests
    assert published.snapshots[-1][1]["final"]

    offset = 0
    for index, (archive, receipt) in enumerate(published.snapshots):
        offset += receipt["requests"]
        _check_snapshot(
            archive,
            release,
            run.path / f"restore/{index}/feeds.db",
            documents[:offset],
            completed[: index + 1],
        )

    last_checkpoint, final = (path for path, _ in published.snapshots[-2:])
    for name in (PEOPLE_MANIFEST, AUDIT):
        assert (last_checkpoint / name).read_bytes() == (final / name).read_bytes()


@pytest.mark.parametrize("reason", ["queued", "reserve"])
def test_people_stop_after_checkpoint_then_resume_without_repeating_completed_endpoint(
    checkpoint_run, monkeypatch, reason
):
    run = checkpoint_run
    database, archive, release, client = run.batch
    teams(monkeypatch, (47,))
    if reason == "reserve":
        path = database.parent / QUOTA
        path.write_text(json.dumps(dict(json.loads(path.read_bytes()), remaining=1001)))
    pages = fixtures((47,), paginated=(47, "transfers") if reason == "reserve" else None)
    before_pause = pages[:2] if reason == "reserve" else pages[:1]
    published = Publications(run.path / "paused")
    with responses.RequestsMock() as http:
        register(http, before_pause)
        paused = _run(
            run.batch,
            "paused",
            published,
            waiting=lambda: reason == "queued" and bool(published.snapshots),
        )
        assert calls(http) == request_keys(before_pause)
    assert paused["tail_stop"] == reason and not paused.get("archive_failed")
    assert paused["requests"] == len(before_pause)

    first, *_, final = (path for path, _ in published.snapshots)
    completed = [(47, "coachs")]
    _check_snapshot(first, release, run.path / "first-copy/feeds.db", pages[:1], completed)
    resumed_database = run.path / "resumed-work/feeds.db"
    audits = _check_snapshot(final, release, resumed_database, before_pause, completed)
    deferred = [row for row in audits if row["outcome"] == "deferred"]
    if reason == "reserve":
        assert published.requests == [1, 1]
        assert len(deferred) == 1
        assert deferred[0]["endpoint"] == "transfers"
        assert deferred[0]["reason"] == "补采停止，分页待续"
        assert json.loads(deferred[0]["detail"])["pages"] == 1
    else:
        assert published.requests == [1, 0] and deferred == []

    resumed_published = Publications(run.path / "resumed")
    with responses.RequestsMock() as http:
        register(http, pages[1:])
        result = _run(
            (resumed_database, archive, release, client),
            "resumed",
            resumed_published,
            at=NOW + timedelta(days=1),
        )
        assert calls(http) == request_keys(pages[1:])
    assert not result.get("archive_failed"), result
    assert not result.get("tail_stop") and result["requests"] == len(pages) - 1
    result_path, _ = resumed_published.snapshots[-1]
    _check_snapshot(
        result_path,
        release,
        run.path / "last-copy/feeds.db",
        [*before_pause, *pages[1:]],
        [(47, endpoint) for endpoint in PEOPLE_ENDPOINTS],
    )


@pytest.mark.parametrize(
    ("supplier_errors", "expected"),
    [
        ({"team": "unexpected response"}, "error"),
        ({"plan": "endpoint not included"}, "unsupported"),
    ],
)
def test_people_rejected_response_keeps_provenance_and_continues_after_checkpoint(
    checkpoint_run, monkeypatch, supplier_errors, expected
):
    run = checkpoint_run
    _, _, release, _ = run.batch
    teams(monkeypatch, (47,))
    documents = fixtures((47,))
    team, endpoint, page, raw = documents[1]
    rejected = {**json.loads(raw), "errors": supplier_errors}
    documents[1] = (team, endpoint, page, json.dumps(rejected).encode())
    published = Publications(run.path / "rejected")

    with responses.RequestsMock() as http:
        register(http, documents)
        outcome = _run(run.batch, "rejected", published)
        assert calls(http) == request_keys(documents)
    assert not outcome.get("archive_failed"), outcome
    assert not outcome.get("tail_stop")
    assert outcome["people"][expected] == 1
    assert published.requests == [1, 1, 1, 0]
    audit = _check_snapshot(
        published.snapshots[-1][0],
        release,
        run.path / "rejected-restore/feeds.db",
        documents,
        [(47, "coachs"), (47, "players/squads")],
    )
    assert [row["outcome"] for row in audit] == ["ok", expected, "ok"]
