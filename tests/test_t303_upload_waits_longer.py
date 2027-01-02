"""T303: wait out a GitHub outage before giving up on a Release upload."""

import hashlib
import json
import logging
import shutil
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import responses

from test_stats_batch import batch as batch
from test_stats_batch import register
from test_stats_rows import LocalRelease, seed
from test_t75_2_tail import tail
from test_t227_release_retry import (
    ASSET,
    ASSETS,
    BODY,
    BY_TAG,
    DOWNLOAD,
    NAME,
    RELEASE,
    ROOT,
    SIGNED,
    TAG,
    TOKEN,
    UPLOAD,
)
from test_t302_restore_waits_longer import FOUR_ROUNDS, Clock
from zucai import stats_release
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_release import ReleaseHttpError, ReleaseRejectedError, ReleaseStore
from zucai.stats_rows import publish_rows


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(stats_release, "time", clock)
    return clock


@pytest.fixture
def store():
    return ReleaseStore("owner/repo", TOKEN)


@pytest.fixture
def file(tmp_path):
    path = tmp_path / NAME
    path.write_bytes(BODY)
    return path


def _start(listing=()):
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=list(listing))


def _posts():
    return [c for c in responses.calls if c.request.method == "POST"]


@pytest.mark.parametrize("error", [500, 599, requests.ConnectionError, requests.ReadTimeout])
@responses.activate
def test_one_extra_round_sends_the_file(error, store, file, clock, caplog):
    caplog.set_level(logging.INFO, logger="zucai.stats_release")
    _start()
    for _ in range(4):
        if isinstance(error, int):
            responses.post(UPLOAD, status=error, body=TOKEN + SIGNED)
        else:
            responses.post(UPLOAD, body=error(TOKEN + SIGNED))
    responses.post(UPLOAD, status=201, json=ASSET)
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 5
    assert all(c.request.body == BODY for c in _posts())
    reason = f"ReleaseHttpError，HTTP {error}" if isinstance(error, int) else error.__name__
    assert f"{TAG}/{NAME} 还是传不上（{reason}），30 秒后重查清单再传，第 1 轮" in caplog.text
    assert f"{TAG}/{NAME} 传上去了，多等了 1 轮，一共多等 30 秒" in caplog.text
    assert TOKEN not in caplog.text and "https://" not in caplog.text


@responses.activate
def test_a_file_that_arrived_during_the_wait_is_not_sent_again(store, file, clock):
    _start()
    for _ in range(4):
        responses.post(UPLOAD, status=502)
    for _ in range(3):
        responses.get(ASSETS, json=[])
    responses.get(ASSETS, json=[ASSET])
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 4


@responses.activate
def test_three_extra_rounds_then_the_last_http_error(store, file, clock, caplog):
    _start()
    responses.post(UPLOAD, status=503, body=TOKEN + SIGNED)
    with pytest.raises(ReleaseHttpError) as caught:
        store.upload(TAG, file)
    assert type(caught.value) is ReleaseHttpError and caught.value.status_code == 503
    assert clock.waits == FOUR_ROUNDS and len(_posts()) == 16
    assert caplog.text.count("还是传不上") == 3
    assert caplog.text.count(f"{TAG}/{NAME} 多等已到上限，放弃（ReleaseHttpError，HTTP 503）") == 1
    assert TOKEN not in caplog.text and "https://" not in caplog.text
    assert not any(c.request.method == "DELETE" for c in responses.calls)


@responses.activate
def test_a_failing_listing_also_waits(store, file, clock):
    responses.get(BY_TAG, json=RELEASE)
    for _ in range(4):
        responses.get(ASSETS, status=500)
    responses.get(ASSETS, json=[])
    responses.post(UPLOAD, status=201, json=ASSET)
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 1


@responses.activate
def test_an_unverified_arrival_is_listed_again_not_sent_again(store, file, clock):
    bare = {key: value for key, value in ASSET.items() if key != "digest"}
    _start()
    responses.post(UPLOAD, status=201, json=bare)
    for _ in range(4):
        responses.get(DOWNLOAD, status=500)
    responses.get(ASSETS, json=[bare])
    responses.get(DOWNLOAD, body=BODY)
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 1


@pytest.mark.parametrize("status", [400, 403, 404, 422])
@responses.activate
def test_a_refusal_never_starts_another_round(status, store, file, clock):
    _start()
    responses.post(UPLOAD, status=status)
    with pytest.raises(ReleaseRejectedError):
        store.upload(TAG, file)
    assert clock.waits == [] and len(_posts()) == 1


@pytest.mark.parametrize(
    "left", [dict(size=0, digest=None, state="starter"), dict(size=1, state="uploaded")]
)
@responses.activate
def test_a_half_arrived_file_stays_a_refusal(left, store, file, clock):
    _start()
    responses.post(UPLOAD, status=502)
    responses.get(ASSETS, json=[ASSET | left])
    with pytest.raises(ValueError, match="同名文件哈希冲突"):
        store.upload(TAG, file)
    assert clock.waits == [2] and len(_posts()) == 1
    assert not any(c.request.method == "DELETE" for c in responses.calls)


@responses.activate
def test_the_window_is_shared_until_an_upload_gets_through(store, tmp_path, clock):
    _start()
    responses.post(UPLOAD, status=503)
    first, second = tmp_path / "a.zst", tmp_path / "b.zst"
    first.write_bytes(BODY)
    second.write_bytes(BODY)
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, first)
    assert clock.waits == FOUR_ROUNDS
    clock.waits.clear()
    clock.now += 300
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, second)
    assert clock.waits == [2, 5, 10]


@responses.activate
def test_a_recovery_gives_the_next_outage_a_fresh_window(store, tmp_path, clock):
    _start()
    for _ in range(4):
        responses.post(UPLOAD, status=503)
    responses.post(UPLOAD, status=201, json=ASSET | {"name": "a.zst"})
    first, second = tmp_path / "a.zst", tmp_path / "b.zst"
    first.write_bytes(BODY)
    second.write_bytes(BODY)
    assert store.upload(TAG, first)["name"] == "a.zst"
    clock.waits.clear()
    clock.now += 3600
    for _ in range(4):
        responses.post(UPLOAD, status=503)
    responses.post(UPLOAD, status=201, json=ASSET | {"name": "b.zst"})
    assert store.upload(TAG, second)["name"] == "b.zst"
    assert clock.waits == [2, 5, 10, 30]


@responses.activate
def test_any_upload_getting_through_ends_the_window(store, tmp_path, clock):
    _start()
    for _ in range(16):
        responses.post(UPLOAD, status=503)
    responses.post(UPLOAD, status=201, json=ASSET | {"name": "b.zst"})
    for _ in range(4):
        responses.post(UPLOAD, status=503)
    responses.post(UPLOAD, status=201, json=ASSET | {"name": "c.zst"})
    first, second, third = (tmp_path / name for name in ("a.zst", "b.zst", "c.zst"))
    for path in (first, second, third):
        path.write_bytes(BODY)
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, first)
    assert clock.waits == FOUR_ROUNDS
    clock.waits.clear()
    # A file that goes straight through also ends the outage.
    assert store.upload(TAG, second)["name"] == "b.zst"
    assert clock.waits == []
    clock.now += 3600
    assert store.upload(TAG, third)["name"] == "c.zst"
    assert clock.waits == [2, 5, 10, 30]


@responses.activate
def test_slow_timeouts_use_up_the_window(store, file, clock):
    _start()

    def slow(request):
        clock.now += 120
        raise requests.ReadTimeout("slow")

    responses.add_callback(responses.POST, UPLOAD, callback=slow)
    with pytest.raises(requests.ReadTimeout):
        store.upload(TAG, file)
    # One extra round always starts; the second would overrun the five minutes.
    assert clock.waits == [2, 5, 10, 30, 2, 5, 10] and len(_posts()) == 8


@responses.activate
def test_do_not_send_again_if_the_sleep_overruns_the_window(store, file, clock, monkeypatch):
    _start()
    responses.post(UPLOAD, status=503)
    plain = clock.sleep

    def oversleep(seconds):
        plain(seconds)
        if seconds == 30:
            clock.now += 300

    monkeypatch.setattr(clock, "sleep", oversleep)
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, file)
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 4


@responses.activate
def test_missing_release_is_checked_again_after_create_disconnect(store, file, clock):
    responses.get(BY_TAG, status=404)
    responses.post(ROOT, body=requests.ConnectionError("lost reply"))
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[])
    responses.post(UPLOAD, status=201, json=ASSET)
    assert store.upload(TAG, file)["name"] == NAME
    # POST does not have GET's short retries. Recheck by tag before creating again.
    assert clock.waits == [30]
    assert [call.request.url.split("?")[0] for call in responses.calls] == [
        BY_TAG,
        ROOT,
        BY_TAG,
        ASSETS,
        UPLOAD,
    ]


@responses.activate
def test_a_truncated_receipt_is_reconciled_without_another_post(store, file, clock):
    _start()
    responses.post(UPLOAD, status=201, body='{"id":')
    responses.get(ASSETS, json=[ASSET])
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert clock.waits == [30] and len(_posts()) == 1


@responses.activate
def test_publish_rows_keeps_the_same_manifest_and_files(tmp_path, store, clock):
    source = tmp_path / "clean" / "feeds.db"
    source.parent.mkdir()
    seed(source, versions=3)
    copy = tmp_path / "feeds.db"
    shutil.copyfile(source, copy)
    local = LocalRelease(tmp_path / "local")
    expected = publish_rows(source, tmp_path / "out", release=local, tag=TAG, run_id="one")
    uploaded = {}

    def save(request):
        name = parse_qs(urlsplit(request.url).query)["name"][0]
        uploaded[name] = request.body
        digest = "sha256:" + hashlib.sha256(request.body).hexdigest()
        receipt = dict(name=name, size=len(request.body), digest=digest)
        return 201, {}, json.dumps(receipt)

    _start()
    for _ in range(4):
        responses.post(UPLOAD, status=503)
    responses.add_callback(responses.POST, UPLOAD, callback=save)
    actual = publish_rows(copy, tmp_path / "retry", release=store, tag=TAG, run_id="one")
    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 4 + len(uploaded)
    assert actual == expected
    manifest = (source.parent / ROWS_MANIFEST).read_bytes()
    assert (copy.parent / ROWS_MANIFEST).read_bytes() == manifest
    assert uploaded == {p.name: p.read_bytes() for p in (local.root / TAG).iterdir()}


def test_tail_still_reports_archive_upload_failed(batch, store, clock, monkeypatch):
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", 1)

    def publish(*args):
        pytest.fail("A failed upload must not publish the checkpoint")

    database, archive, _, client = batch
    before = database.read_bytes()
    with responses.RequestsMock() as http:
        register(http, 103)
        http.get(f"{ROOT}/tags/stats-raw-202611", json=RELEASE | {"tag_name": "stats-raw-202611"})
        http.get(ASSETS, json=[])
        http.post(UPLOAD, status=503)
        result = tail((database, archive, store, client), "outage", publish=publish, people=False)
        posts = [c for c in http.calls if c.request.method == "POST"]
    assert result["archive_failed"] and result["tail_stop"] == "archive_failed"
    assert result["reason_codes"] == ["ARCHIVE_UPLOAD_FAILED"]
    assert result["checkpoints_committed"] == result["saved_requests"] == 0
    assert result["inserted"] == 0 and database.read_bytes() == before
    assert clock.waits == FOUR_ROUNDS and len(posts) == 16


@responses.activate
def test_no_wait_that_would_reach_the_deadline(store, file, clock):
    _start()
    # The first file used 261 extra seconds. The next file still gets the short retries.
    responses.post(UPLOAD, status=503)
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, file)
    assert clock.waits == FOUR_ROUNDS
    clock.waits.clear()
    with pytest.raises(ReleaseHttpError):
        store.upload(TAG, file)
    # 261 + 17 + 30 would cross the shared deadline.
    assert clock.waits == [2, 5, 10]
