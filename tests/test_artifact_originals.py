"""T217: real packaging, quota guard and ReleaseStore against offline Actions ZIPs."""

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse
from zipfile import ZipFile

import pytest
import requests

from zucai import artifact_github as github
from zucai import artifact_originals as originals
from zucai import artifact_packages as packages

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data/fixtures/t217"
NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
TAG = NOW.strftime("stats-raw-%Y%m")
MONDAY = "stats-raw-originals-20261221.zip"
SUMS = "SHA256SUMS-raw-originals-20261221"
LEGACY = "stats-raw-123-1.zip"
MANIFEST = {"row_shards": [{"tag": TAG}], "injury_receipts": [{"tag": TAG}]}
QUEUE_PATHS = [
    "/repos/offline/football/actions/workflows/football-feeds.yml/runs",
    "/repos/offline/football/actions/workflows/football-stats-tail.yml/runs",
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def artifact(key, kind="apis-source", day=21, *, expires="2027-02-01", run=80):
    return dict(
        id=key,
        name=f"{kind}-{run}-1",
        workflow_run=dict(id=run, head_branch="main"),
        created_at=f"2026-12-{day:02d}T23:59:59Z",
        expires_at=f"{expires}T10:00:00Z",
    )


class Service:
    """An in-memory, append-only GitHub. No calls fall through to the network."""

    def __init__(self, *rows):
        self.rows = rows
        self.sources = {a["id"]: (FIXTURES / "collection.zip").read_bytes() for a in rows}
        self.assets = {LEGACY: (FIXTURES / "known.zip").read_bytes()}
        self.uploads, self.downloads, self.calls, self.public = [], [], [], []
        self.runs = {"80-1"}
        self.limit = self.remaining = 5000
        self.busy_after = None
        self.workflow_runs = []
        self.block = self.corrupt = self.quota_at = None

    def snapshot(self, repo):
        assert repo == "offline/football"
        return MANIFEST, self.runs

    def sweep(self):
        self.store = github.OriginalsStore(
            repository="offline/football", token="test", session=self
        )
        return originals.sweep(self.store, snapshot=self.snapshot, now=NOW)

    def request(self, method, url, *, headers, params=None, data=None, **kwargs):
        host, path = urlparse(url).netloc, urlparse(url).path
        self.calls.append(path)
        response = requests.Response()
        response.status_code = 200
        response._content_consumed = True
        if host == "github.com":
            assert not headers.get("Authorization")
            assert headers["Accept"] == "application/octet-stream"
            name = path.split("/")[-1]
            assert path == f"/offline/football/releases/download/{TAG}/{name}"
            self.public.append(name)
            response._content = b"corrupt" if name == self.corrupt else self.assets[name]
            return response
        assert host in {"api.github.com", "uploads.github.com"}
        assert headers["Authorization"] == "Bearer test"
        if path != "/rate_limit":
            self.remaining -= 1
            assert self.remaining >= 0
        if path == "/rate_limit":
            body = dict(resources=dict(core=dict(limit=self.limit, remaining=self.remaining)))
        elif path in QUEUE_PATHS:
            assert method == "GET" and params == {"per_page": 100}
            workflow = path.split("/")[-2]
            runs = [
                run for run in self.workflow_runs if run["path"] == f".github/workflows/{workflow}"
            ]
            if (
                workflow == "football-stats-tail.yml"
                and self.busy_after is not None
                and len(self.downloads) >= self.busy_after
            ):
                runs.insert(0, dict(name="Football technical data tail", status="in_progress"))
            body = {"workflow_runs": runs[:100]}
        elif path.endswith("/actions/artifacts"):
            assert params["per_page"] == 100
            start = (params["page"] - 1) * 100
            body = {
                "total_count": len(self.rows),
                "artifacts": [
                    dict(
                        a,
                        size_in_bytes=len(self.sources[a["id"]]),
                        digest="sha256:" + digest(self.sources[a["id"]]),
                    )
                    for a in self.rows[start : start + 100]
                ],
            }
        elif path.endswith("/actions/runs/80"):
            body = {"run_attempt": 2, "run_started_at": "2026-12-22T00:00:00Z"}
        elif path.endswith("/zip"):
            key = int(path.split("/")[-2])
            self.downloads.append(key)
            if headers.get("Accept") in {"application/vnd.github+json", "application/json"}:
                body = self.sources[key]
            else:
                response.status_code = 415
                body = {"message": "Must accept 'application/json'."}
            if self.quota_at == key:
                self.remaining = 8
        elif path.endswith("/releases"):
            body = [dict(id=44, tag_name=TAG, upload_url="https://uploads.github.com/example")]
        elif path.endswith("/releases/44/assets"):
            start = (params["page"] - 1) * 100
            body = [
                dict(name=k, size=len(data), digest="sha256:" + digest(data))
                for k, data in list(self.assets.items())[start : start + 100]
            ]
        elif method == "POST" and path == "/example":
            name = params["name"]
            assert name not in self.assets
            if name == self.block:
                response.status_code = 502
                body = b"offline failure"
            else:
                self.uploads.append(name)
                self.assets[name] = data.read()
                body = dict(
                    name=name,
                    size=len(self.assets[name]),
                    digest="sha256:" + digest(self.assets[name]),
                )
        else:
            raise AssertionError((method, url))
        response.headers["x-ratelimit-remaining"] = str(self.remaining)
        response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
        return response

    @property
    def queue_calls(self):
        return [path for path in self.calls if path in QUEUE_PATHS]

    def index(self, name=MONDAY):
        with ZipFile(BytesIO(self.assets[name])) as z:
            return json.loads(z.read("index.json"))


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return NOW

    monkeypatch.setattr(originals, "datetime", Clock)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("ZUCAI_GITHUB_RESERVE", "0")
    monkeypatch.delenv("ZUCAI_GITHUB_USAGE_FILE", raising=False)


@pytest.mark.parametrize(
    "path,expected",
    [
        ("raw/football-data-org/2026-11-02/matches.json", True),
        ("raw/fdorg/cup-aliases-22-1.json", True),
        ("data/raw/apif/cup-aliases-22-1.json", True),
        ("data/raw/fixture-batch-evidence/2.sample.json", True),
        ("root/data/raw/api-football/fixtures.json", True),
        ("tail-raw/2026/page", True),
        ("sporttery/2026-12-10/sfc.json", True),
        ("sporttery/2026-12-10/sfc.meta.json", True),
        ("state/catalogue/2026-11-11/raw/f.json", False),
        ("raw/x/catalogue/a", False),
        ("state/2026-10-11/data.json", False),
        ("data/2026-10-11/data.json", False),
        ("log/2026-02-31/n", False),
        ("one/two/three/raw/a", False),
        ("state/audit.csv", False),
    ],
)
def test_path(path, expected):
    assert packages.is_original(path) is expected


def example():
    service = Service(artifact(12, "daily"), artifact(11), artifact(13, "ci-test-shard-1"))
    report = service.sweep()
    assert not report.errors and not report.stop
    assert (report.moved, report.files, report.size) == (2, 2, 32)
    return service


def test_actions_zip_accepts_json_and_release_download_keeps_octet_stream(tmp_path):
    service = Service(artifact(7))
    store = github.OriginalsStore(repository="offline/football", token="test", session=service)
    [row] = store.artifacts()
    dest = tmp_path / "artifact.zip"
    store.action(row, dest)
    assert dest.read_bytes() == service.sources[7]
    assert store.public(TAG, LEGACY, tmp_path / LEGACY).read_bytes() == service.assets[LEGACY]


def test_determinism_and_readback():
    service = example()
    assert service.assets == example().assets
    assert service.downloads == [11]
    assert service.public == [LEGACY, MONDAY, SUMS]
    assert service.assets[SUMS] == f"{digest(service.assets[MONDAY])}  {MONDAY}\n".encode()
    with ZipFile(BytesIO(service.assets[MONDAY])) as z:
        assert z.namelist() == [
            "11-apis-source-80-1/data/raw/api-football/2026-10-29/fixtures_1.meta.json",
            "11-apis-source-80-1/publication-recovery/unpublished.bundle",
            "index.json",
        ]
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in z.infolist())
        with ZipFile(FIXTURES / "collection.zip") as src:
            one, two = service.index()["artifacts"]
            assert (one["id"], one["selected"], one["skipped"], two["selected"]) == (11, 3, 1, 0)
            for f in one["files"]:
                data = src.read(f["path"])
                assert (f["size"], f["sha256"]) == (len(data), digest(data))
                if f["part"]:
                    assert z.read("11-apis-source-80-1/" + f["path"]) == data
    again = service.sweep()
    assert not again.errors and not again.pending and not again.moved
    assert service.downloads == [11] and service.uploads == [MONDAY, SUMS]


def test_whole_new_and_missing_output_and_duplicate_names(tmp_path):
    service = Service(
        artifact(1, "new-kind"),
        artifact(2, "forecasts", run=8),
        artifact(3, "scoreboard"),
        artifact(4, "sporttery-recovery"),
        artifact(5, "sporttery-recovery"),
    )
    service.sources[2] = (FIXTURES / "output.zip").read_bytes()
    report = service.sweep()
    assert not report.errors and report.unknown == {"new-kind"}
    assert "新种类 new-kind" in (tmp_path / "summary").read_text()
    assert service.downloads == [1, 2, 4, 5]
    assert [r["selected"] for r in service.index()["artifacts"]] == [5, 1, 0, 5, 5]
    with ZipFile(BytesIO(service.assets[MONDAY])) as z:
        assert z.read("2-forecasts-8-1/result.txt") == b"fake report\n"
        for i in [4, 5]:
            assert f"{i}-sporttery-recovery-80-1/data/state/audit.log" in z.namelist()


def test_expiry_order_pagination_resume_and_index_only():
    service = Service(
        *(artifact(i, "ci-test-shard-1") for i in range(100)),
        artifact(102, day=20),
        artifact(101, expires="2027-01-25"),
        artifact(103, day=22),
    )
    report = service.sweep()
    assert not report.errors and set(report.pending) == {103}
    assert service.downloads == [101, 102]
    name = "stats-raw-originals-20261220.zip"
    assert service.index(name)["artifacts"][0]["skipped"] == 3
    with ZipFile(BytesIO(service.assets[name])) as z:
        assert z.namelist() == ["index.json"]
    assert service.calls.count("/repos/offline/football/actions/artifacts") == 2


@pytest.mark.parametrize("bad", [MONDAY, SUMS])
def test_public_mismatch_fails(bad):
    service = Service(artifact(7))
    service.corrupt = bad
    report = service.sweep()
    assert report.errors and report.moved == 0 and 7 in report.pending


@pytest.mark.parametrize("body", [b"broken", (FIXTURES / "unsafe.zip").read_bytes()])
def test_bad_zip_records_id_keeps_going_and_no_partial_day(body):
    service = Service(artifact(73), artifact(75), artifact(78, day=20))
    service.sources[73] = body
    report = service.sweep()
    assert any("附件 73" in line for line in report.errors)
    assert service.downloads == [78, 73, 75]
    assert MONDAY not in service.assets and set(report.pending) == {73, 75}
    assert report.moved == 1


def test_old_no_suffix_uses_attempt_at_creation():
    service = Service(dict(artifact(7), name="football-api-coverage"))
    assert not service.sweep().errors
    assert service.index()["artifacts"][0]["run_attempt"] == 1


@pytest.mark.parametrize("after", [0, 1, 2])
def test_yield_to_queue_and_retry_whole_days(after):
    service = Service(artifact(2), artifact(3), artifact(4, day=20, expires="2027-02-10"))
    service.busy_after = after
    report = service.sweep()
    assert not report.errors and report.stop
    assert len(service.downloads) == after and report.moved == (2 if after == 2 else 0)
    service.busy_after = None
    report = service.sweep()
    assert not report.errors and not report.pending
    assert service.uploads.count(MONDAY) == service.uploads.count(SUMS) == 1
    assert [r["id"] for r in service.index()["artifacts"]] == [2, 3]


def test_quota_initial_and_mid_day_and_total(caplog):
    caplog.set_level(logging.INFO)
    service = Service(artifact(7), artifact(8))
    service.remaining = 3
    report = service.sweep()
    assert report.stop and not report.errors and service.calls == ["/rate_limit"]
    assert "总数 5000，剩余 3" in caplog.text
    service.remaining = service.limit = 5
    report = service.sweep()
    assert report.errors and "所有者" in report.errors[0] and not service.downloads
    service.remaining = service.limit = 5000
    service.quota_at = 7
    report = service.sweep()
    assert report.stop and not report.errors and not service.uploads and service.remaining == 8
    service.remaining = 5000
    service.quota_at = None
    assert service.sweep().moved == 2 and service.downloads == [7, 7, 8]


def test_reserve_only_restored_assets_and_full_pages():
    man = {
        "row_shards": [{"tag": TAG}] * 316,
        "injury_receipts": [{"tag": TAG + "-2"}] * 610,
        "raw_archives": [{"tag": TAG + "-3"}],
    }
    assert github.restore_reserve(man, {TAG: 700, TAG + "-2": 129}) == 2 * (316 + 610 + 2 + 8 + 2)


def test_incomplete_upload_resumes_without_overwrite(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    service = Service(artifact(9))
    service.block = SUMS
    assert service.sweep().errors and service.uploads == [MONDAY]
    service.block = None
    report = service.sweep()
    assert not report.errors and report.moved == 1 and service.uploads == [MONDAY, SUMS]
    assert service.downloads == [9, 9]


def test_multipart_resume(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    service = Service(artifact(5, "web-research"), artifact(6, "candidate-review"))
    monkeypatch.setattr(packages, "MAX_PACKAGE", 1250)
    service.block = MONDAY
    assert service.sweep().errors and MONDAY not in service.assets
    assert "stats-raw-originals-20261221-p2.zip" in service.uploads
    service.block = None
    report = service.sweep()
    assert not report.errors and report.moved == 2
    index = service.index()
    assert len(service.uploads) == index["parts"] * 2 == len(set(service.uploads))
    for name in service.uploads:
        if name.endswith(".zip"):
            assert len(service.assets[name]) <= 1250 and service.index(name) == index
    assert service.sweep().moved == 0


def test_expiry_and_deadline(monkeypatch):
    service = Service(artifact(1, day=22, expires="2026-12-26"))
    assert any("10 天" in error for error in service.sweep().errors)
    monkeypatch.setattr(originals, "SWEEP_SECONDS", 0)
    service = Service(artifact(3))
    report = service.sweep()
    assert report.stop and not report.errors and not service.downloads


def test_workflow_is_independent():
    text = (ROOT / ".github/workflows/football-originals.yml").read_text()
    assert "workflow_dispatch:" in text and "workflow_run:" in text
    assert "workflows: [Football technical data tail]" in text and "types: [completed]" in text
    assert "schedule:" not in text and "write-football-feed-data" not in text
    assert "group: football-originals" in text and "cancel-in-progress: false" in text
    assert "contents: write" in text and "actions: read" in text
    assert "persist-credentials: false" in text and "timeout-minutes: 180" in text
    assert "python -m zucai.artifact_originals sweep" in text


def test_snapshot_reads_only_one_blob_and_whole_run_segments(monkeypatch, tmp_path):
    import subprocess

    # Use a local file transport even for the lazy fetch of the manifest blob.
    repo = tmp_path / "feed"

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    repo.mkdir()
    git("init", "--initial-branch=data/football-feeds")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    for name in ("daily/80-1/x", "state/prefix-81-1/x", "forecasts/82-1.json"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"never needed")
    (repo / "state/stats_rows_manifest.json").write_text(json.dumps(MANIFEST))
    git("add", ".")
    git("-c", "user.name=fixture", "-c", "user.email=test@example.org", "commit", "-m", "sample")

    commands = []
    original = subprocess.check_output

    def local(command, **kwargs):
        commands.append(command)
        if command[1] == "remote":
            command[-1] = repo.as_uri()
        return original(command, **kwargs)

    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setattr(github.subprocess, "check_output", local)
    assert github.data_snapshot("offline/football") == (MANIFEST, {"80-1"})
    fetch = next(c for c in commands if c[1] == "fetch")
    assert {"--depth=1", "--filter=blob:none"} <= set(fetch)
    assert [c for c in commands if c[1] == "show"] == [
        ["git", "show", "FETCH_HEAD:state/stats_rows_manifest.json"]
    ]


def test_second_queue_request_respects_restore_reserve():
    service = Service(artifact(1))
    reserve = github.restore_reserve(MANIFEST, {})
    service.remaining = reserve + 1
    report = service.sweep()
    assert report.stop and not report.errors and not service.downloads
    assert service.calls == ["/rate_limit", QUEUE_PATHS[0]]
    assert service.remaining == reserve


def test_no_false_owner_alarm_before_listing_or_partial_upload():
    service = Service(artifact(7))
    service.remaining = service.limit = 20
    report = service.sweep()
    assert not report.errors and report.stop and not service.downloads
    # Enough to open the day, then one call short of publishing both assets.
    service.remaining = service.limit = 5000
    service.quota_at = 7
    original = service.request

    def shorten(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/zip"):
            service.remaining = 8 + len(QUEUE_PATHS) + 1 + 1
            response.headers["x-ratelimit-remaining"] = str(service.remaining)
        return response

    service.request = shorten
    report = service.sweep()
    assert report.stop and not report.errors and not service.uploads and service.remaining == 9


def test_growth_costs_another_page_before_upload():
    service = Service(artifact(1))
    for i in range(98):
        service.assets[f"technical-{i}"] = b"dummy"
    report = service.sweep()
    assert not report.errors and service.store._api.reserve == 10


def test_hash_and_not_only_zip_size(tmp_path):
    service = example()
    index = service.index()
    index["artifacts"][0]["files"][1]["sha256"] = "a" * 64
    target = tmp_path / "test.zip"
    with ZipFile(BytesIO(service.assets[MONDAY])) as src, ZipFile(target, "w") as dst:
        for name in src.namelist():
            dst.writestr(
                name, json.dumps(index).encode() if name == "index.json" else src.read(name)
            )
    with pytest.raises(ValueError, match="SHA256"):
        packages.inspect_zip(target, MONDAY)


def test_cli_bad_public_copy_exits_red(monkeypatch):
    service = Service(artifact(9))
    service.corrupt = MONDAY
    store = github.OriginalsStore(repository="offline/football", token="test", session=service)
    monkeypatch.setattr(originals, "OriginalsStore", lambda: store)
    monkeypatch.setattr(originals, "data_snapshot", service.snapshot)

    assert originals.main(["sweep"]) == 1
    assert service.uploads == [MONDAY, SUMS]


@pytest.fixture(autouse=True)
def listing_waits(monkeypatch):
    waits = []
    monkeypatch.setattr(github, "time", SimpleNamespace(sleep=waits.append))
    return waits


def relist(service, *passes):
    """Serve one (total, visible ids) pair per listing pass."""
    original, left, current = service.request, list(passes), []

    def request(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/actions/artifacts"):
            if kwargs["params"]["page"] == 1:
                current[:] = left.pop(0)
            total, ids = current
            rows = [a for a in response.json()["artifacts"] if a["id"] in ids]
            response._content = json.dumps(dict(total_count=total, artifacts=rows)).encode()
        return response

    service.request = request
    return left


@pytest.mark.parametrize(
    "passes",
    [
        [(0, {1, 2, 3})] * 3,  # fewer than listed
        [(103, {1, 2, 3})] * 3,  # at least one page is missing
        [(3, {2, 3}), (3, {1, 3}), (3, {1, 2})],  # no two passes agree
    ],
)
def test_incomplete_actions_listing_never_seals_a_day(passes):
    service = Service(artifact(1), artifact(2), artifact(3))
    left = relist(service, *passes)
    report = service.sweep()
    assert report.errors and not service.downloads and not service.uploads
    assert not left


def test_expired_artifacts_still_in_the_total_do_not_stop_the_sweep(caplog):
    service = Service(artifact(1), artifact(2))
    left = relist(service, (5, {1, 2}), (4, {1, 2}))
    report = service.sweep()
    assert not report.errors and report.moved == 2 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
    assert "附件总数比列出来的多 2 个" in caplog.text


def test_total_on_its_way_down_is_waited_out(listing_waits):
    # Each page takes a second, and so does each expired artifact leaving the total.
    service = Service(*(artifact(i, "ci-test-shard-1") for i in range(100)), artifact(101))
    original, pages = service.request, []

    def request(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/actions/artifacts"):
            doc = response.json()
            doc["total_count"] += max(0, 20 - len(pages) - sum(listing_waits))
            pages.append(kwargs["params"]["page"])
            response._content = json.dumps(doc).encode()
        return response

    service.request = request
    report = service.sweep()
    assert not report.errors and report.moved == 1
    assert pages == [1, 2, 1, 2] and listing_waits == [30]


def test_first_and_third_listings_agree_with_a_surplus_of_99(caplog):
    service = Service(artifact(1), artifact(2))
    left = relist(service, (101, {1, 2}), (100, {1}), (101, {1, 2}))
    report = service.sweep()
    assert not report.errors and report.moved == 2 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
    assert "附件总数比列出来的多 99 个，两遍列出来的一样，照搬" in caplog.text


def test_short_page_in_the_middle_does_not_hide_the_older_pages():
    shards = [dict(artifact(1000 - n), name=f"ci-test-shard-{n}") for n in range(105)]
    service = Service(*shards, artifact(1))
    left = relist(service, *[(106, {a["id"] for a in service.rows} - {1000})] * 2)
    assert service.sweep().moved == 1 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1]


def test_row_skipped_while_paging_is_not_lost():
    service = Service(artifact(1), artifact(2))
    left = relist(service, (3, {1}), (3, {1, 2}), (3, {1, 2}))
    assert service.sweep().moved == 2 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]


@pytest.mark.parametrize("status", github.ACTIVE)
def test_cloud_feeds_takes_priority_even_on_another_ref(status):
    service = Service(artifact(1))
    service.workflow_runs = [
        dict(
            name="Football cloud feeds",
            path=".github/workflows/football-feeds.yml",
            head_branch="other",
            status=status,
        )
    ]
    report = service.sweep()
    assert report.stop and not report.errors and not service.downloads


@pytest.mark.parametrize(
    ("file", "title", "status"),
    [
        ("football-feeds.yml", "Football feed early scheduled chain", "in_progress"),
        (
            "football-stats-tail.yml",
            "Football technical data tail / source 123 / attempt 2",
            "queued",
        ),
    ],
    ids=["early-chain", "manual-tail"],
)
def test_busy_recognizes_workflow_path_despite_run_name(file, title, status):
    service = Service(artifact(1))
    service.workflow_runs = [
        dict(name=title, display_title=title, path=f".github/workflows/{file}", status=status)
    ]
    report = service.sweep()
    assert report.stop and not report.errors and not service.downloads
    assert service.calls == ["/rate_limit", *QUEUE_PATHS]


@pytest.mark.parametrize("file", ["football-feeds.yml", "football-stats-tail.yml"])
def test_busy_yields_to_active_run_beyond_latest_100_repository_runs(file):
    service = Service(artifact(1))
    # The active run is 102nd repository-wide, but the newest for its workflow.
    service.workflow_runs = [
        dict(id=i, path=".github/workflows/ci.yml", status="completed") for i in range(102, 1, -1)
    ]
    service.workflow_runs.append(dict(id=1, path=f".github/workflows/{file}", status="in_progress"))
    report = service.sweep()
    assert report.stop and not report.errors
    assert not service.downloads and not service.uploads
    assert service.calls == ["/rate_limit", *QUEUE_PATHS]


def test_read_only_gate_completed_run_and_similarly_named_workflow_do_not_block():
    service = Service(artifact(1))
    service.workflow_runs = [
        dict(
            name="Football cloud feeds",
            display_title="Football feed deadline gate",
            path=".github/workflows/football-feeds.yml",
            status="in_progress",
        ),
        dict(
            name="Football technical data tail",
            path=".github/workflows/football-stats-tail.yml",
            status="completed",
        ),
        dict(name="Football cloud feeds", path=".github/workflows/unrelated.yml", status="queued"),
    ]
    report = service.sweep()
    assert not report.errors and not report.stop and report.moved == 1
    assert service.queue_calls == QUEUE_PATHS * 3


def test_quota_when_upload_is_rate_limited():
    service = Service(artifact(7))
    original = service.request

    def limited(method, url, **kwargs):
        if method == "POST":
            response = requests.Response()
            response.status_code = 429
            response._content = b"rate limit exceeded"
            response._content_consumed = True
            return response
        return original(method, url, **kwargs)

    service.request = limited
    report = service.sweep()
    assert report.stop and not report.errors and not service.uploads
    assert 7 in report.pending


def test_realistic_manifest_scales_without_a_fixed_reserve():
    tags = [TAG] + [f"{TAG}-{n}" for n in range(2, 9)]
    manifest = {
        "row_shards": [{"tag": tags[n % 8]} for n in range(320)],
        "injury_receipts": [{"tag": tags[n % 8]} for n in range(620)],
    }
    counts = dict.fromkeys(tags, 705)
    counts[TAG] = 905
    counts[tags[1]] = 805
    assert github.restore_reserve(manifest, counts) == 2 * (320 + 620 + 8 + 67) == 2030
    manifest["injury_receipts"].append({"tag": TAG})
    assert github.restore_reserve(manifest, counts) == 2032


@pytest.mark.parametrize("issue", ["duplicate", "added", "expired"])
def test_restart_unstable_listing_without_publishing_partial_days(issue):
    service = Service(*(artifact(i, "ci-test-shard-1") for i in range(100)), artifact(101))
    original = service.request
    pages = []

    def listing(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/actions/artifacts"):
            pages.append(kwargs["params"]["page"])
            if len(pages) in (2, 4):
                assert not service.downloads and not service.uploads
                doc = response.json()
                if issue == "duplicate":
                    doc["artifacts"][0]["id"] = 1
                else:
                    doc["total_count"] += 1 if issue == "added" else -1
                response._content = json.dumps(doc).encode()
        return response

    service.request = listing
    assert service.sweep().moved == 1
    assert pages == [1, 2] * 3
    assert service.downloads == [101] and service.uploads == [MONDAY, SUMS]


@pytest.mark.parametrize("path", ["/actions/artifacts", "/zip", "/" + LEGACY])
def test_retry_transient_reads_only(path, monkeypatch):
    service = Service(artifact(1))
    original = service.request
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)

    def unstable(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith(path) and len(waits) < 2:
            response.status_code = 503
        return response

    service.request = unstable
    assert service.sweep().moved == 1
    assert waits == [2, 5]
    assert service.remaining == service.store.remaining


@pytest.mark.parametrize(
    "status,method,attempts",
    [(502, "GET", 4), (503, "GET", 4), (403, "GET", 1), (502, "POST", 4), (422, "POST", 1)],
)
def test_bounded_retry_rechecks_uploads_and_counts_each_read_once(
    status, method, attempts, monkeypatch
):
    service = Service(artifact(1))
    original = service.request
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)
    service.block = MONDAY

    def failed(verb, url, **kwargs):
        response = original(verb, url, **kwargs)
        if (method == "GET" and url.endswith("/zip")) or method == verb == "POST":
            response.status_code = status
        return response

    service.request = failed
    assert service.sweep().errors
    # T303: an upload outage gets three more rounds.
    again = (30, 60, 120) if (status, method) == (502, "POST") else ()
    expected = [2, 5, 10][: attempts - 1]
    for wait in again:
        expected += [wait, 2, 5, 10]
    assert waits == expected
    attempts *= 1 + len(again)
    assert (
        sum(p.endswith("/zip" if method == "GET" else "/example") for p in service.calls)
        == attempts
    )
    if method == "POST":
        assert sum(p.endswith("/releases/44/assets") for p in service.calls) == attempts + 1
    assert not service.uploads


def test_one_read_per_workflow_per_transfer_and_none_for_published_outputs():
    service = Service(
        artifact(1, "daily"), artifact(2), artifact(3, "scoreboard"), artifact(4, "forecasts")
    )
    service.busy_after = 1
    report = service.sweep()
    assert report.stop and not report.errors and report.moved == 4
    assert service.queue_calls == QUEUE_PATHS * 3  # start, day, one download
    assert service.downloads == [2] and service.uploads == [MONDAY, SUMS]


def test_retry_honors_reserve(monkeypatch):
    service = Service(artifact(1))
    original = service.request
    service.quota_at = 1
    monkeypatch.setattr(time, "sleep", lambda seconds: None)

    def limited(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/zip"):
            response.status_code = 503
        return response

    service.request = limited
    report = service.sweep()
    assert report.stop and not report.errors and service.remaining == 8
    assert service.downloads == [1] and not service.uploads


def test_persistent_duplicate_never_seals_a_day():
    service = Service(artifact(1), artifact(1))
    report = service.sweep()
    assert service.calls.count("/repos/offline/football/actions/artifacts") == 3
    assert report.errors and not service.downloads and not service.uploads


def test_no_originals_after_filtering_keeps_index_without_extra_queue_check():
    service = Service(artifact(4))
    service.sources[4] = (FIXTURES / "output.zip").read_bytes()
    report = service.sweep()
    assert not report.errors and not report.stop and report.moved == 1
    assert service.downloads == [4] and service.index()["artifacts"][0]["selected"] == 0
    assert service.queue_calls == QUEUE_PATHS * 2


def test_bad_archive_still_yields_to_a_waiting_run():
    service = Service(artifact(7), artifact(8))
    service.sources[7] = (FIXTURES / "unsafe.zip").read_bytes()
    service.busy_after = 1
    report = service.sweep()
    assert report.errors and report.stop
    assert service.downloads == [7] and not service.uploads


def test_fully_deduplicated_day_keeps_index_without_extra_queue_check():
    service = Service(artifact(1), artifact(2, day=20, expires="2027-02-02"))
    report = service.sweep()
    assert not report.errors and report.moved == 2
    item = service.index("stats-raw-originals-20261220.zip")["artifacts"][0]
    assert item["selected"] == item["skipped"] == 3
    assert service.queue_calls == QUEUE_PATHS * 4


def test_readme_checksum_template_retrieves_the_published_checksum():
    service = example()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    quick_start = readme.split("## 快速开始", 1)[1].split("## ", 1)[0]
    template = next(s for s in quick_start.split("`") if s.startswith("SHA256SUMS-raw-"))
    checksum = service.assets[template.replace("YYYYMMDD", "20261221")]
    assert checksum == f"{digest(service.assets[MONDAY])}  {MONDAY}\n".encode()
