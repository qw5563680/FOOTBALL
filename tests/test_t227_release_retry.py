"""T227: exercise Release request, transfer and reconciliation boundaries offline."""

import hashlib

import pytest
import requests
import responses

from zucai.cloud_apis import failure_reason
from zucai.stats_release import RETRY_WAITS, ReleaseHttpError, ReleaseRejectedError, ReleaseStore

ROOT = "https://api.github.com/repos/owner/repo/releases"
TAG = "stats-raw-202612"
BY_TAG = f"{ROOT}/tags/{TAG}"
ASSETS = f"{ROOT}/1/assets"
DOWNLOAD = f"{ROOT}/assets/7"
SIGNED = "https://release-assets.githubusercontent.com/data?signature=cdn-secret"
UPLOAD = "https://uploads.github.com/repos/owner/repo/releases/1/assets"
RELEASE = {"id": 1, "tag_name": TAG, "upload_url": UPLOAD}
NAME = "rows.zst"
BODY = b"whole file"
ASSET = dict(id=7, name=NAME, size=len(BODY), digest="sha256:" + hashlib.sha256(BODY).hexdigest())
TOKEN = "github-private-test-token"


@pytest.fixture
def waits(monkeypatch):
    delays = []
    monkeypatch.setattr("zucai.stats_release.time.sleep", delays.append)
    return delays


@pytest.fixture
def store():
    return ReleaseStore("owner/repo", TOKEN)


def failures(caplog):
    assert all(value not in caplog.text for value in (TOKEN, "https://", "cdn-secret"))
    return [r.message for r in caplog.records if r.message.startswith("长期库")]


@pytest.mark.parametrize("endpoint", [BY_TAG, ASSETS, DOWNLOAD, SIGNED])
@pytest.mark.parametrize("times", [1, 2, 3])
@responses.activate
def test_read_retries_only_the_failing_page_or_hop(endpoint, times, store, tmp_path, waits, caplog):
    def errors(url):
        if endpoint == url:
            for _ in range(times):
                responses.get(url, status=503, body=TOKEN + SIGNED)

    errors(BY_TAG)
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[{"name": f"other-{i}"} for i in range(100)])
    errors(ASSETS)
    responses.get(ASSETS, json=[ASSET])
    errors(DOWNLOAD)
    responses.get(DOWNLOAD, status=302, headers={"Location": SIGNED})
    errors(SIGNED)
    responses.get(SIGNED, body=BODY)
    assert store.download(TAG, NAME, tmp_path / NAME).read_bytes() == BODY
    assert len(responses.calls) == 5 + times
    assert waits == list(RETRY_WAITS[:times])
    assert not failures(caplog)
    assert [r.message for r in caplog.records if "秒后重试" in r.message] == [
        f"GitHub 读取遇到 HTTP 503，{delay} 秒后重试" for delay in waits
    ]
    pages = [
        c.request.url.split("page=")[-1]
        for c in responses.calls
        if c.request.url.startswith(ASSETS)
    ]
    assert pages == ["1"] + ["2"] * (1 + (times if endpoint == ASSETS else 0))
    for call in responses.calls:
        if call.request.url == SIGNED:
            assert "Authorization" not in call.request.headers


@pytest.mark.parametrize("status", [500, 502, 503, 504, 599, 403, 404, 422])
@responses.activate
def test_final_read_failure_is_logged_once(status, store, tmp_path, waits, caplog):
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[ASSET])
    responses.get(DOWNLOAD, status=status, body=f"busy {TOKEN}")
    with pytest.raises(ReleaseHttpError) as caught:
        store.download(TAG, NAME, tmp_path / NAME)
    assert failure_reason(caught.value) == f"Release HTTP {status}: busy [REDACTED]"
    expected = 4 if status >= 500 else 1
    assert len(responses.calls) == 2 + expected
    assert waits == list(RETRY_WAITS[: expected - 1])
    assert failures(caplog) == [
        f"长期库取附件失败：{TAG}/{NAME}，ReleaseHttpError，HTTP {status}，共试 {expected} 次"
    ]


@pytest.mark.parametrize("endpoint", [BY_TAG, ASSETS, SIGNED])
@responses.activate
def test_one_read_budget_for_connections_and_status(endpoint, store, tmp_path, waits, caplog):
    for url, answer in [
        (BY_TAG, dict(json=RELEASE)),
        (ASSETS, dict(json=[ASSET])),
        (DOWNLOAD, dict(status=302, headers={"Location": SIGNED})),
        (SIGNED, dict(body=BODY)),
    ]:
        if url == endpoint:
            responses.get(url, body=requests.ConnectionError(SIGNED))
            responses.get(url, status=503)
        responses.get(url, **answer)
    assert store.download(TAG, NAME, tmp_path / NAME).read_bytes() == BODY
    assert len(responses.calls) == 6 and waits == [2, 5]
    assert not failures(caplog)


@responses.activate
def test_last_connection_error_does_not_restart_the_download(store, tmp_path, waits, caplog):
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[ASSET])
    responses.get(DOWNLOAD, status=302, headers={"Location": SIGNED})
    responses.get(SIGNED, status=502)
    responses.get(SIGNED, body=requests.ReadTimeout(SIGNED))
    with pytest.raises(requests.ReadTimeout) as caught:
        store.download(TAG, NAME, tmp_path / NAME)
    assert SIGNED not in str(caught.value)
    assert waits == [2, 5, 10] and len(responses.calls) == 7
    assert failures(caplog) == [f"长期库取附件失败：{TAG}/{NAME}，ReadTimeout，共试 4 次"]


@pytest.mark.parametrize("endpoint,action", [(BY_TAG, "读库"), (ASSETS, "列清单")])
@responses.activate
def test_nested_failure_logged_at_source_only(endpoint, action, store, tmp_path, waits, caplog):
    if endpoint == ASSETS:
        responses.get(BY_TAG, json=RELEASE)
    responses.get(endpoint, status=503)
    with pytest.raises(ReleaseHttpError):
        store.download(TAG, NAME, tmp_path / NAME)
    assert failures(caplog) == [f"长期库{action}失败：{TAG}，ReleaseHttpError，HTTP 503，共试 4 次"]


@responses.activate
def test_404_for_tag_is_normal_but_missing_file_lists_inventory_size(
    store, tmp_path, waits, caplog
):
    responses.get(BY_TAG, status=404)
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[{"name": "one"}, {"name": "two"}])
    with pytest.raises(ReleaseHttpError):
        store.download(TAG, NAME, tmp_path / NAME)
    assert not failures(caplog)
    with pytest.raises(ValueError, match="缺失"):
        store.download(TAG, NAME, tmp_path / NAME)
    [line] = failures(caplog)
    assert f"{TAG}/{NAME}" in line and "清单" in line and "2 份" in line
    assert len(responses.calls) == 3 and not waits


@pytest.fixture
def file(tmp_path):
    path = tmp_path / NAME
    path.write_bytes(BODY)
    return path


def start_upload(status):
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[])
    responses.post(UPLOAD, status=status, body=f"busy {TOKEN}")


@pytest.mark.parametrize("arrived", [True, False])
@responses.activate
def test_recheck_before_resending(arrived, store, file, waits, caplog):
    start_upload(503)
    responses.get(ASSETS, json=[ASSET] if arrived else [])
    if not arrived:
        responses.post(UPLOAD, status=201, json=ASSET)
    assert store.upload(TAG, file)["size"] == len(BODY)
    assert waits == [2] and not failures(caplog)
    assert [c.request.method for c in responses.calls] == ["GET", "GET", "POST", "GET"] + (
        [] if arrived else ["POST"]
    )
    assert all(c.request.body == BODY for c in responses.calls if c.request.method == "POST")


@pytest.mark.parametrize(
    "status,changed",
    [
        (502, dict(size=0, digest=None, state="starter")),
        (503, dict(size=1, state="uploaded")),
        (503, dict(digest="sha256:" + "a" * 64, state="uploaded")),
    ],
)
@responses.activate
def test_no_overwrite_or_delete_after_incomplete_upload(
    status, changed, store, file, waits, caplog
):
    start_upload(status)
    existing = ASSET | changed
    responses.get(ASSETS, json=[existing])
    with pytest.raises(ValueError, match="同名文件哈希冲突"):
        store.upload(TAG, file)
    assert [c.request.method for c in responses.calls] == [
        "GET",
        "GET",
        "POST",
        "GET",
    ] and waits == [2]
    [line] = failures(caplog)
    assert f"传附件失败：{TAG}/{NAME}" in line and "同名文件哈希冲突" in line
    assert (
        "编号 7" in line
        and f"大小 {existing['size']}" in line
        and f"state {existing['state']}" in line
    )


@pytest.mark.parametrize("status", [400, 422, 503])
@responses.activate
def test_upload_failure_keeps_final_http_error(status, store, file, waits, caplog):
    start_upload(status)
    attempts = 4 if status == 503 else 1
    if attempts > 1:
        for i in range(2, 5):
            responses.post(UPLOAD, status=503, body=f"busy {i}")
    with pytest.raises(ReleaseHttpError if status == 503 else ReleaseRejectedError) as caught:
        store.upload(TAG, file)
    if status == 503:
        assert type(caught.value) is ReleaseHttpError
        assert failure_reason(caught.value) == "Release HTTP 503: busy 4"
    # T303: an outage gets three more rounds, each listing again before sending.
    rounds = 4 if status == 503 else 1
    expected = [*RETRY_WAITS, 30, *RETRY_WAITS, 60, *RETRY_WAITS, 120, *RETRY_WAITS]
    assert waits == (expected if status == 503 else [])
    assert len(responses.calls) == 1 + 2 * attempts * rounds
    lines = failures(caplog)
    assert len(lines) == rounds
    assert all(
        f"传附件失败：{TAG}/{NAME}" in line and f"HTTP {status}，共试 {attempts} 次" in line
        for line in lines
    )


@pytest.mark.parametrize("result", ["found", "absent", "race", "failure", "rejected"])
@responses.activate
def test_reconcile_release_creation(result, store, waits, caplog):
    responses.get(BY_TAG, status=404)
    responses.post(ROOT, status=400 if result == "rejected" else 503, body=TOKEN)
    if result in ("failure", "rejected"):
        with pytest.raises(ReleaseHttpError if result == "failure" else ReleaseRejectedError):
            store._release(TAG, create=True)
        attempts = 4 if result == "failure" else 1
        assert waits == list(RETRY_WAITS[: attempts - 1])
        assert [c.request.method for c in responses.calls] == ["GET", "POST"] * attempts
        [line] = failures(caplog)
        assert f"建库失败：{TAG}" in line and f"共试 {attempts} 次" in line
        return
    expected = ["GET", "POST", "GET"]
    if result == "found":
        responses.get(BY_TAG, json=RELEASE)
    elif result == "absent":
        responses.post(ROOT, status=201, json=RELEASE)
        expected.append("POST")
    else:
        responses.get(BY_TAG, status=404)
        responses.post(ROOT, status=422)
        responses.get(BY_TAG, json=RELEASE)
        expected += ["POST", "GET"]
    assert store._release(TAG, create=True) == RELEASE
    assert waits == [2] and not failures(caplog)
    assert [c.request.method for c in responses.calls] == expected


@responses.activate
def test_partial_body_restarts_at_asset_url_with_fresh_read_budget(
    store, tmp_path, waits, caplog, monkeypatch
):
    responses.get(BY_TAG, json=RELEASE)
    responses.get(ASSETS, json=[ASSET])
    responses.get(DOWNLOAD, status=503)
    responses.get(DOWNLOAD, status=302, headers={"Location": SIGNED})
    responses.get(DOWNLOAD, status=503)
    responses.get(DOWNLOAD, status=302, headers={"Location": SIGNED})
    responses.get(SIGNED, body=BODY)
    parts = []
    original = requests.Response.iter_content

    def interrupted(response, *args, **kwargs):
        if response.url == SIGNED and not parts:
            parts.append("first")
            yield b"unfinished response with a longer payload"
            raise requests.exceptions.ChunkedEncodingError(SIGNED)
        yield from original(response, *args, **kwargs)

    monkeypatch.setattr(requests.Response, "iter_content", interrupted)
    assert store.download(TAG, NAME, tmp_path / NAME).read_bytes() == BODY
    assert waits == [2, 2, 2] and not failures(caplog)
    assert [call.request.url for call in responses.calls[2:]] == [DOWNLOAD, DOWNLOAD, SIGNED] * 2
