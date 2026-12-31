"""T283: a restore reads its many small files several at a time, or exactly as it did before."""

import gzip
import hashlib
import json
import re
import sqlite3
import threading
from collections import Counter
from contextlib import closing

import pytest
import requests
import responses
import zstandard

from test_stats_rows import LocalRelease, publish, rows, seed
from test_t188_streaming import _split
from test_t188_streaming import archive as archive
from zucai.injuries_archive import prepare_receipts
from zucai.predict.goal_pricing import technical
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_direct import DirectArchiveIdentity, direct_parser_version
from zucai.stats_release import DOWNLOAD_WORKERS, PublicAssets, ReleaseStore, fetch, sha256
from zucai.stats_rows import restore_rows

TAG = "stats-raw-202612"
API = "https://api.github.com/repos/owner/repo/releases"
PUBLIC = "https://github.com/owner/repo/releases/download"
TOKEN = "github-private-test-token"


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr("zucai.stats_release.time.sleep", lambda seconds: None)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    return ReleaseStore("owner/repo")


def _assets(folder, count, text="public {}"):
    return [
        (TAG, f"{i}.gz", folder / f"{i}.gz", hashlib.sha256(text.format(i).encode()).hexdigest())
        for i in range(count)
    ]


def _public(answer):
    def callback(request):
        assert request.headers.get("Authorization") is None
        return answer(int(re.search(r"/(\d+)\.gz$", request.url)[1]))

    responses.add_callback(responses.GET, re.compile(re.escape(PUBLIC)), callback=callback)


def _api(count):
    responses.get(f"{API}/tags/{TAG}", json={"id": 1, "tag_name": TAG})
    responses.get(f"{API}/1/assets", json=[{"id": i, "name": f"{i}.gz"} for i in range(count)])
    for i in range(count):
        responses.get(f"{API}/assets/{i}", body=f"api {i}")


def _hosts():
    return [call.request.url.split("/")[2] for call in responses.calls]


@responses.activate
def test_many_files_are_open_at_once_and_arrive_in_order_without_credentials(store, tmp_path):
    together = threading.Barrier(DOWNLOAD_WORKERS, timeout=20)

    def answer(number):
        if number < DOWNLOAD_WORKERS:
            together.wait()  # Passes only when this many requests are open at the same time.
        return 200, {}, f"public {number}"

    _public(answer)
    assets, seen = _assets(tmp_path, 20), []
    for dest in fetch(store, assets):
        assert dest.read_text() == f"public {len(seen)}"
        seen.append(dest)
    assert seen == [dest for _, _, dest, _ in assets]
    assert _hosts() == ["github.com"] * 20
    assert PublicAssets(store.repository).token == ""


@responses.activate
def test_a_handful_of_files_still_uses_the_ordinary_route(store, tmp_path):
    _api(DOWNLOAD_WORKERS)
    files = fetch(store, _assets(tmp_path, DOWNLOAD_WORKERS))
    assert [dest.read_text() for dest in files] == [f"api {i}" for i in range(DOWNLOAD_WORKERS)]
    assert set(_hosts()) == {"api.github.com"}


@pytest.mark.parametrize("broken", [0, 9])
@pytest.mark.parametrize("failure", [302, 404, 503, "connection", "content"])
@responses.activate
def test_first_unreadable_public_file_sends_the_rest_through_the_api(
    store, tmp_path, caplog, broken, failure
):
    asked, earlier = set(), threading.Event()

    def answer(number):
        asked.add(number)
        if asked.issuperset(range(broken)):
            earlier.set()
        if number != broken:
            return 200, {}, f"public {number}"
        assert earlier.wait(20)  # An earlier file still in line would take the API too.
        if failure == "connection":
            raise requests.ConnectionError("refused")
        if failure == "content":
            return 200, {}, "another file"
        return failure, {}, "no"  # The redirect does not say where to.

    _public(answer)
    _api(40)
    read = [dest.read_text() for dest in fetch(store, _assets(tmp_path, 40))]
    late = broken + 2 * DOWNLOAD_WORKERS
    assert read[:broken] == [f"public {i}" for i in range(broken)]
    assert read[broken] == f"api {broken}"
    assert read[late:] == [f"api {i}" for i in range(late, 40)]
    assert [text.split()[1] for text in read] == [str(i) for i in range(40)]
    assert "公开地址取附件失败" in caplog.text
    assert TOKEN not in caplog.text and "https://" not in caplog.text


@responses.activate
def test_no_public_access_costs_one_round_of_retries_then_reads_as_before(store, tmp_path):
    _api(60)
    read = [dest.read_text() for dest in fetch(store, _assets(tmp_path, 60))]
    assert read == [f"api {i}" for i in range(60)]
    assert _hosts().count("github.com") <= 4 * DOWNLOAD_WORKERS
    assert _hosts().count("api.github.com") == 62


@pytest.mark.parametrize("cut", [False, True])
@responses.activate
def test_a_dead_public_address_is_left_early_while_the_api_keeps_its_patience(
    store, tmp_path, monkeypatch, cut
):
    waits, original = [], requests.Response.iter_content

    def content(response, *args, **kwargs):
        if response.url.startswith(PUBLIC):
            yield b"half a"
            raise requests.ConnectionError("silent")
        yield from original(response, *args, **kwargs)

    if cut:
        monkeypatch.setattr(requests.Response, "iter_content", content)
    monkeypatch.setattr("zucai.stats_release.time.sleep", waits.append)
    _public(lambda number: (200 if cut else 503, {}, "public"))
    for _ in range(3):
        responses.get(f"{API}/assets/0", status=503)
    _api(20)
    read = [dest.read_text() for dest in fetch(store, _assets(tmp_path, 20))]
    assert read == [f"api {i}" for i in range(20)]
    calls = [call.request for call in responses.calls]
    public = [call for call in calls if call.url.startswith(PUBLIC)]
    assert {call.req_kwargs["timeout"] for call in public} == {30}
    assert {call.req_kwargs["timeout"] for call in calls if call not in public} == {120}
    assert set(Counter(call.url for call in public).values()) == {2}
    assert sorted(waits) == [2] * (len(public) // 2 + 1) + [5, 10]


@responses.activate
def test_a_trial_has_no_other_route_and_keeps_asking(tmp_path, monkeypatch):
    waits, first = [], []

    def answer(number):
        if number == 0:
            first.append(number)
            if len(first) < 6:
                return 503, {}, ""
        return 200, {}, f"public {number}"

    monkeypatch.setattr("zucai.stats_release.time.sleep", waits.append)
    _public(answer)
    read = [d.read_text() for d in fetch(PublicAssets("owner/repo"), _assets(tmp_path, 20))]
    assert read == [f"public {i}" for i in range(20)] and waits == [2, 2, 5, 10]
    asked = [call.request for call in responses.calls if call.request.url.endswith("/0.gz")]
    assert [call.req_kwargs["timeout"] for call in asked] == [30] * 2 + [120] * 4


@responses.activate
def test_only_a_few_files_are_read_ahead_of_the_one_in_use(store, tmp_path):
    _public(lambda number: (200, {}, "public"))
    files = fetch(store, _assets(tmp_path, 100, "public"))
    next(files)
    for _ in range(50):
        if len(responses.calls) > 2 * DOWNLOAD_WORKERS:
            break
        threading.Event().wait(0.01)
    assert len(responses.calls) == 2 * DOWNLOAD_WORKERS
    files.close()


@responses.activate
def test_stopping_early_drops_the_queue_and_ends_the_threads(store, tmp_path):
    stopped = threading.Event()

    def answer(number):
        if number > 1:
            stopped.wait(20)
        return 200, {}, "public"

    _public(answer)
    before = threading.active_count()
    files = fetch(store, _assets(tmp_path, 100, "public"))
    next(files)
    next(files)
    timer = threading.Timer(0.3, stopped.set)
    timer.start()
    files.close()
    timer.join()
    assert threading.active_count() == before
    assert len(responses.calls) <= 2 + DOWNLOAD_WORKERS


def test_a_failed_public_copy_leaves_no_half_file_in_the_cache(store, tmp_path, monkeypatch):
    def download(self, tag, name, dest):
        dest.write_text("half" if name == "5.gz" else "whole")
        if name == "5.gz":
            raise requests.ConnectionError("cut off")

    monkeypatch.setattr(PublicAssets, "download", download)
    files = fetch(store, _assets(tmp_path, 20, "whole"))
    next(files)
    files.close()
    assert not (tmp_path / "5.gz").exists()
    assert {path.read_text() for path in tmp_path.iterdir()} == {"whole"}


@responses.activate
def test_technical_reader_still_names_the_file_that_neither_route_has(store, tmp_path):
    _public(lambda number: (404, {}, "") if number == 7 else (200, {}, "public"))
    _api(7)
    reader = technical._ReleaseReader(store, "a" * 64)
    with pytest.raises(technical.TechnicalRestoreError, match=f"{TAG}/7.gz") as caught:
        list(fetch(reader, _assets(tmp_path, 8, "public")))
    assert caught.value.reason_code == "technical_restore_failed"


@pytest.mark.parametrize("damage", ["", "public", "public and api"])
@responses.activate
def test_restore_from_public_files_equals_the_local_one_and_still_checks_hashes(
    archive, store, tmp_path, monkeypatch, damage
):
    database, block, local = archive
    _split(database, block, local)
    monkeypatch.setattr("zucai.stats_release.DOWNLOAD_WORKERS", 2)
    shards = block["row_shards"]
    responses.get(f"{API}/tags/{shards[0]['tag']}", json={"id": 1})
    responses.get(
        f"{API}/1/assets", json=[{"id": i, "name": shard["name"]} for i, shard in enumerate(shards)]
    )
    for number, shard in enumerate(shards):
        body = (local.root / shard["tag"] / shard["name"]).read_bytes()
        broken = b"x" + body[1:] if number == 2 else body
        responses.get(
            f"{PUBLIC}/{shard['tag']}/{shard['name']}", body=broken if "public" in damage else body
        )
        responses.get(f"{API}/assets/{number}", body=broken if "api" in damage else body)
    before = sha256(database)
    if "api" in damage:
        with pytest.raises(ValueError, match="SHA256"):
            restore_rows(database, release=store)
        assert sha256(database) == before
        return
    assert restore_rows(database, release=store)["match_stats"] == 3
    public = rows(database)
    # A copy that is not the listed file costs a trip to the API, never the restore.
    assert len(public) == 3 and ("api.github.com" in _hosts()) == bool(damage)
    # A second pass compares every stored value with the same files read locally.
    assert restore_rows(database, release=local)["match_stats"] == 0
    assert rows(database) == public


@pytest.mark.parametrize("wrong", ["file", "row", "publish"])
@responses.activate
def test_an_error_ends_the_downloads_before_their_folder_goes(store, tmp_path, monkeypatch, wrong):
    database, local = tmp_path / "input.db", LocalRelease(tmp_path / "local")
    seed(database, versions=9)
    block = publish(database, tmp_path / "published", local)
    _split(database, block, local)
    bad, late = block["row_shards"][1], threading.Event()
    if wrong == "row":
        data = zstandard.ZstdCompressor().compress(b"not a JSON line\n")
        (local.root / bad["tag"] / bad["name"]).write_bytes(data)
        bad.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
    if wrong == "file":
        bad["sha256"] = "0" * 64
    (tmp_path / ROWS_MANIFEST).write_text(json.dumps(block))
    with closing(sqlite3.connect(database)) as db, db:
        if wrong == "publish":
            db.execute("UPDATE match_stats SET captured_utc='2026-12-30T00:00:00Z' WHERE id=2")
        else:
            db.execute("DELETE FROM match_stats")

    def answer(request):
        name = request.url.rsplit("/", 1)[1]
        if name > bad["name"]:
            late.wait(20)
        return 200, {}, (local.root / bad["tag"] / name).read_bytes()

    responses.add_callback(responses.GET, re.compile(re.escape(PUBLIC)), callback=answer)
    monkeypatch.setattr(ReleaseStore, "download", lambda self, *file: local.download(*file))
    monkeypatch.setattr("zucai.stats_release.DOWNLOAD_WORKERS", 3)
    before, timer = threading.active_count(), threading.Timer(0.3, late.set)
    timer.start()
    # Left alone, a late file makes the folder again or hides this error behind its own.
    with pytest.raises(ValueError) as caught:
        if wrong == "publish":
            publish(database, tmp_path / "published", store, run_id="two", previous=block)
        else:
            restore_rows(database, release=store)
    timer.join()
    assert threading.active_count() <= before  # Checked while the error is still held.
    assert {"file": "SHA256", "row": "JSON 校验", "publish": "ID 冲突"}[wrong] in str(caught.value)
    assert not [*tmp_path.rglob("stats-restore-*"), *tmp_path.rglob("stats-publish-*")]


def test_a_library_without_shards_is_still_an_error(archive, store):
    database, _, _ = archive
    with pytest.raises(ValueError, match="技术数据清单没有 Release"):
        restore_rows(database, release=store, tag="stats-raw-209901")


@pytest.mark.parametrize("damaged", [False, True])
@responses.activate
def test_absence_receipts_are_read_together_and_kept_ones_are_not_read_again(
    store, tmp_path, monkeypatch, damaged
):
    receipts, late = [], threading.Event()
    for number in range(9):
        doc = {"receipt_version": "t38-injury-capture-v3", "number": number}
        data = gzip.compress(json.dumps(doc).encode(), mtime=0)
        digest = hashlib.sha256(data).hexdigest()
        asset = dict(tag=TAG, name=f"{digest}.json.gz", sha256=digest, size=len(data))
        asset["relative_path"] = f"state/injuries_captures/{asset['name']}"
        receipts.append((asset, data))
        if number == 4:
            kept = tmp_path / "data" / asset["relative_path"]
            kept.parent.mkdir(parents=True)
            kept.write_bytes(data)

    def answer(request):
        number = [asset["name"] for asset, _ in receipts].index(request.url.rsplit("/", 1)[1])
        if damaged and number > 1:
            late.wait(20)
        return 200, {}, b"x" if damaged and number == 1 else receipts[number][1]

    responses.add_callback(responses.GET, re.compile(re.escape(PUBLIC)), callback=answer)
    block = {"injury_receipts": [asset for asset, _ in receipts]}
    if damaged:
        monkeypatch.setattr(ReleaseStore, "download", lambda self, *file: file[2].write_text("x"))
        before, timer = threading.active_count(), threading.Timer(0.3, late.set)
        timer.start()
        with pytest.raises(ValueError) as caught:
            prepare_receipts(tmp_path / "data", block, tmp_path / "stage", store)
        timer.join()
        assert threading.active_count() <= before  # Checked while the error is still held.
        assert "回执哈希" in str(caught.value)
        return
    prepared = prepare_receipts(tmp_path / "data", block, tmp_path / "stage", store)
    assert [(path.name, staged.read_bytes()) for path, staged in prepared] == [
        (asset["name"], data) for i, (asset, data) in enumerate(receipts) if i != 4
    ]
    assert _hosts() == ["github.com"] * 8


def test_each_match_looks_up_its_own_two_provider_numbers_once():
    def row(fixture, side, team, number):
        return dict(
            provider="apif",
            provider_fixture_id=fixture,
            match_id=f"apif:{fixture}",
            side=side,
            team_id=team,
            provider_team_id=number,
            parser_version=direct_parser_version({"league": {"season": 2026}}, "test-v1"),
            period_basis="90",
            eligible_90=True,
            extra_time_included=False,
            raw_sha256="a" * 64,
        )

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE teams (id, name, aliases)")
        db.execute(
            "CREATE TABLE matches "
            "(match_id, source, league, home_team_id, away_team_id, kickoff_utc, status)"
        )
        db.execute(
            "CREATE TABLE apif_fixture_index (provider_fixture_id, league, season, "
            "home_provider_id, away_provider_id, kickoff_utc)"
        )
        db.executemany(
            "INSERT INTO teams VALUES (?,?,?)",
            [(i, f"team {i}", json.dumps([f"apif:英超:team:{i * 10}"])) for i in range(1, 5)],
        )
        db.executemany(
            "INSERT INTO matches VALUES (?,'apif','英超',?,?,'2026-12-01T20:00:00Z','finished')",
            [("apif:71", 1, 2), ("apif:72", 3, 4)],
        )
        identity = DirectArchiveIdentity(db)
        look, asked = identity.teams.sides, []
        identity.teams.sides = lambda *teams: asked.append(teams) or look(*teams)
        for _ in range(3):
            identity.validate(row("71", "home", 1, 10))
            identity.validate(row("72", "home", 3, 30))
            identity.validate(row("71", "away", 2, 20))
            identity.validate(row("72", "away", 4, 40))
        assert asked == [(1, 2, "英超"), (3, 4, "英超")]
        with pytest.raises(ValueError, match="主客身份"):
            identity.validate(row("72", "away", 4, 20))


def test_the_api_takes_over_only_after_the_public_readers_stop(store, tmp_path, monkeypatch):
    reading, replaced = threading.Event(), threading.Event()

    def public(self, tag, name, dest):
        if name == "1.gz":
            reading.set()
            # A late public failure could overwrite and then delete the API's good copy.
            replaced.wait(0.5)
            dest.write_text("half")
        else:
            reading.wait(20)  # Keep the second file in flight when the first fails.
        raise requests.ConnectionError("cut off")

    def api(tag, name, dest):
        dest.write_text(f"api {name}")
        if name == "1.gz":
            replaced.set()

    monkeypatch.setattr(PublicAssets, "download", public)
    monkeypatch.setattr(store, "download", api)
    files = list(fetch(store, _assets(tmp_path, 20)))
    assert reading.is_set() and replaced.is_set()
    assert [dest.read_text() for dest in files] == [f"api {i}.gz" for i in range(20)]


def test_a_failed_api_copy_leaves_no_half_file_either(store, tmp_path, monkeypatch):
    def api(tag, name, dest):
        dest.write_text("half")
        raise requests.ConnectionError("cut off")

    monkeypatch.setattr(store, "download", api)
    with pytest.raises(requests.ConnectionError, match="cut off"):
        list(fetch(store, _assets(tmp_path, 3)))
    assert list(tmp_path.iterdir()) == []
