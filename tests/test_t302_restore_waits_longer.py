"""T302: wait out a GitHub outage without changing what counts as a valid restore."""

import logging
from types import SimpleNamespace

import pytest
import requests
import responses

from test_t188_streaming import archive as archive
from test_t263_transfers import write_transfers
from test_t283_download_ahead import API, PUBLIC, TAG, _assets, _public
from zucai import stats_release
from zucai.predict.goal_pricing import technical
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_release import (
    PublicAssets,
    ReleaseHttpError,
    ReleaseRejectedError,
    ReleaseStore,
    fetch,
)

DOWNLOAD = f"{API}/assets/7"
FOUR_ROUNDS = [2, 5, 10, 30, 2, 5, 10, 60, 2, 5, 10, 120, 2, 5, 10]


class Clock:
    now = 0

    def __init__(self):
        self.waits = []

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds

    def monotonic(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(stats_release, "time", clock)
    return clock


def _api(tag=TAG, name="0.gz"):
    responses.get(f"{API}/tags/{tag}", json={"id": 1, "tag_name": tag})
    responses.get(f"{API}/1/assets", json=[{"id": 7, "name": name}] if name else [])
    return ReleaseStore("owner/repo", "private")


def _outage_then(body):
    for _ in range(4):
        responses.get(DOWNLOAD, status=500)
    responses.get(DOWNLOAD, body=body)


@pytest.mark.parametrize("error", [500, 599, requests.ConnectionError, requests.ReadTimeout])
@responses.activate
def test_one_extra_round_recovers_the_file(tmp_path, clock, caplog, error):
    caplog.set_level(logging.INFO, logger=stats_release.__name__)
    store = _api()
    for _ in range(4):
        if isinstance(error, int):
            responses.get(DOWNLOAD, status=error, body="secret")
        else:
            responses.get(DOWNLOAD, body=error("secret"))
    responses.get(DOWNLOAD, body=b"public 0")
    [path] = fetch(store, _assets(tmp_path, 1))
    assert path.read_bytes() == b"public 0"
    assert clock.waits == [2, 5, 10, 30]
    why = f"ReleaseHttpError，HTTP {error}" if isinstance(error, int) else error.__name__
    assert f"{TAG}/0.gz 还是取不到（{why}），30 秒后再取，第 1 轮" in caplog.messages
    assert f"{TAG}/0.gz 取到了，多等了 1 轮，一共多等 30 秒" in caplog.messages
    assert "secret" not in caplog.text


@responses.activate
def test_recovery_log_includes_the_time_spent_trying_again(tmp_path, clock, caplog):
    caplog.set_level(logging.INFO, logger=stats_release.__name__)
    for _ in range(4):
        responses.get(DOWNLOAD, status=500)
    _outage_then(b"public 0")
    [path] = fetch(_api(), _assets(tmp_path, 1))
    assert path.read_bytes() == b"public 0"
    assert clock.waits == [2, 5, 10, 30, 2, 5, 10, 60]
    assert f"{TAG}/0.gz 取到了，多等了 2 轮，一共多等 107 秒" in caplog.messages


@responses.activate
def test_three_extra_rounds_then_the_last_http_error(tmp_path, clock, caplog):
    responses.get(DOWNLOAD, status=500)
    with pytest.raises(ReleaseHttpError) as error:
        list(fetch(_api(), _assets(tmp_path, 1)))
    assert error.value.status_code == 500
    assert clock.waits == FOUR_ROUNDS
    assert sum(c.request.url == DOWNLOAD for c in responses.calls) == 16
    assert f"{TAG}/0.gz 多等已到上限，放弃（ReleaseHttpError，HTTP 500）" in caplog.messages


@pytest.mark.parametrize("recovers", [True, False])
@responses.activate
def test_prediction_restore_looks_through_the_wrapper(archive, tmp_path, clock, recovers):
    source, block, local = archive
    [shard] = block["row_shards"]
    tag, name = shard["tag"], shard["name"]
    store = _api(tag, name)
    dest, manifest = tmp_path / "restored.db", tmp_path / ROWS_MANIFEST
    if recovers:
        _outage_then((local.root / tag / name).read_bytes())
        result = technical.restore_technical_database(source, dest, manifest, release=store)
        assert result.rows["match_stats"] == 3
        assert technical.read_technical_inputs(dest) == result
        assert clock.waits == [2, 5, 10, 30]
    else:
        responses.get(DOWNLOAD, status=500)
        with pytest.raises(technical.TechnicalRestoreError) as caught:
            technical.restore_technical_database(source, dest, manifest, release=store)
        assert caught.value.reason_code == "technical_restore_failed"
        assert str(caught.value) == f"无法取得清单所列的技术附件 {tag}/{name}"
        assert isinstance(caught.value.__cause__, ReleaseHttpError)
        assert not dest.exists()
        assert clock.waits == FOUR_ROUNDS


@responses.activate
def test_transfers_wait_and_validate_the_recovered_list(tmp_path, clock):
    shard = write_transfers(tmp_path)
    path = tmp_path / "state" / f"{shard['sha256']}.jsonl.zst"
    packed = path.read_bytes()
    path.unlink()
    _outage_then(packed)
    technical.stage_transfers(tmp_path, _api(shard["tag"], shard["name"]))
    assert path.read_bytes() == packed
    assert clock.waits == [2, 5, 10, 30]


@pytest.mark.parametrize(
    "error", [403, 404, 429, "missing", "size", "digest", "digest_after_outage"]
)
@responses.activate
def test_permanent_problems_never_start_another_round(archive, tmp_path, clock, error):
    source, block, _ = archive
    [shard] = block["row_shards"]
    store = _api(shard["tag"], None if error == "missing" else shard["name"])
    reason = "technical_restore_failed"
    if isinstance(error, int):
        responses.get(DOWNLOAD, status=error)
    elif error != "missing":
        reason = "technical_data_invalid"
        body = b"x" * (shard["size"] + (error == "size"))
        if error == "digest_after_outage":
            _outage_then(body)
        else:
            responses.get(DOWNLOAD, body=body)
    dest = tmp_path / "restored.db"
    with pytest.raises(technical.TechnicalRestoreError) as caught:
        technical.restore_technical_database(source, dest, tmp_path / ROWS_MANIFEST, release=store)
    assert caught.value.reason_code == reason and not dest.exists()
    assert clock.waits == ([2, 5, 10, 30] if error == "digest_after_outage" else [])
    assert len(responses.calls) == (2 if error == "missing" else 3 + len(clock.waits))


@pytest.mark.parametrize("failure", [ReleaseRejectedError(422, "rejected"), OSError("disk")])
def test_local_errors_and_rejections_pass_through(tmp_path, clock, failure):
    def download(*args):
        raise failure

    with pytest.raises(type(failure)) as caught:
        list(fetch(SimpleNamespace(download=download), _assets(tmp_path, 1)))
    assert caught.value is failure and not clock.waits


@responses.activate
def test_trial_stays_on_serial_public_download_after_read_ahead_fails(tmp_path, clock):
    attempts = []

    def answer(i):
        if i == 0:
            attempts.append(i)
            if len(attempts) <= 6:
                return 500, {}, ""
        return 200, {}, f"public {i}"

    _public(answer)
    paths = fetch(PublicAssets("owner/repo"), _assets(tmp_path, 8))
    assert [p.read_text() for p in paths] == [f"public {i}" for i in range(8)]
    assert clock.waits == [2, 2, 5, 10, 30]
    calls = [c.request for c in responses.calls]
    assert all(c.url.startswith(PUBLIC) for c in calls)
    assert [c.req_kwargs["timeout"] for c in calls if c.url.endswith("/0.gz")] == [30] * 2 + [
        120
    ] * 5


@responses.activate
def test_slow_timeouts_use_up_the_window_but_not_before_the_first_extra_round(
    tmp_path, clock, caplog
):
    def timeout(request):
        clock.now += request.req_kwargs["timeout"]
        raise requests.ReadTimeout("silent")

    responses.add_callback(responses.GET, DOWNLOAD, callback=timeout)
    with pytest.raises(requests.ReadTimeout):
        list(fetch(_api(), _assets(tmp_path, 1)))
    assert clock.waits == [2, 5, 10, 30, 2, 5, 10]
    assert clock.now == 1024
    assert f"{TAG}/0.gz 多等已到上限，放弃（ReadTimeout）" in caplog.messages


@pytest.mark.parametrize("gap, expected", [(239, [30, 30]), (240, [30]), (301, [30])])
def test_remaining_time_is_shared_but_normal_downloads_continue(tmp_path, clock, gap, expected):
    calls = []
    failure = requests.ConnectionError()

    def download(tag, name, dest):
        calls.append(name)
        if len(calls) == 1 or name == "2.gz":
            raise failure
        dest.write_text(name)

    files = fetch(SimpleNamespace(download=download), _assets(tmp_path, 3))
    assert next(files).read_text() == "0.gz"
    clock.now += gap
    assert next(files).read_text() == "1.gz"
    with pytest.raises(requests.ConnectionError) as caught:
        next(files)
    assert caught.value is failure
    assert calls == ["0.gz", "0.gz", "1.gz"] + ["2.gz"] * len(expected)
    assert clock.waits == expected


def test_do_not_start_a_download_if_sleep_overruns_the_deadline(tmp_path, clock, monkeypatch):
    attempts = []
    failure = requests.ReadTimeout()

    def download(*args):
        attempts.append(clock.now)
        raise failure

    monkeypatch.setattr(clock, "sleep", lambda seconds: setattr(clock, "now", 301))
    with pytest.raises(requests.ReadTimeout) as caught:
        list(fetch(SimpleNamespace(download=download), _assets(tmp_path, 1)))
    assert caught.value is failure and attempts == [0]
    assert clock.now == 301


def test_partial_shard_is_absent_during_each_wait_and_after_failure(
    archive, tmp_path, clock, monkeypatch
):
    source, _, _ = archive
    cache = tmp_path / "cache"
    sleep = clock.sleep

    def check_and_wait(seconds):
        assert not list(cache.iterdir())
        sleep(seconds)

    def download(tag, name, dest):
        dest.write_bytes(b"half")
        raise requests.exceptions.ChunkedEncodingError()

    monkeypatch.setattr(clock, "sleep", check_and_wait)
    with pytest.raises(technical.TechnicalRestoreError) as caught:
        technical.restore_technical_database(
            source,
            tmp_path / "restored.db",
            tmp_path / ROWS_MANIFEST,
            release=SimpleNamespace(download=download),
            shard_cache=cache,
        )
    assert isinstance(caught.value.__cause__, requests.exceptions.ChunkedEncodingError)
    assert not list(cache.iterdir())
    assert clock.waits == [30, 60, 120]
