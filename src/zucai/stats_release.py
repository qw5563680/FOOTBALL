"""Immutable monthly GitHub Release assets for source originals and row snapshots."""

import hashlib
import json
import logging
import os
import re
import shutil
import time
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, local
from urllib.parse import quote, urlparse

import requests

from zucai.github_api import GitHubApi, GitHubRateLimited
from zucai.sources.base import _atomic_write

MONTH_TAG = r"(?:stats-raw|experiments|models)-[0-9]{4}(?:0[1-9]|1[0-2])"
TAG = MONTH_TAG + r"(?:-(?:[2-9]|[1-9][0-9]))?"
LINEUP_TAG = r"pregame-lineups-[0-9]{8}"
RELEASE_ASSET_LIMIT = 1000
MIN_RELEASE_HEADROOM = 300
MAX_RELEASE_NUMBER = 99
# Seconds between attempts after transport errors or HTTP 5xx.
# The separate GitHub rate handler repeats only an explicit rejection.
RETRY_WAITS = (2, 5, 10)
# GitHub may be down for longer than that. A whole restore is worth a few minutes more.
OUTAGE_WAITS = (30, 60, 120)
OUTAGE_SECONDS = 5 * 60
IDLE_RECONNECT = 60
# A restore reads over a thousand small files. Six connections took a fifth of the time of one.
DOWNLOAD_WORKERS = 6
NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
GITHUB_HOSTS = {"api.github.com", "uploads.github.com"}
LOG = logging.getLogger(__name__)


def validate_tag(tag):
    if not isinstance(tag, str) or not re.fullmatch(TAG, tag):
        raise ValueError(
            "Release tag 须为 stats-raw、experiments 或 models 的月度库，可接 -2 至 -99"
        )


def _asset_tag(tag):
    # Daily lineup ZIPs are valid generic assets, never technical row shards.
    if not isinstance(tag, str) or not re.fullmatch(LINEUP_TAG, tag):
        validate_tag(tag)


def write_release_summary(usage):
    if usage is not None and (summary := os.environ.get("GITHUB_STEP_SUMMARY")):
        try:
            with Path(summary).open("a", encoding="utf-8") as output:
                output.write(
                    f"\n附件库：`{usage['tag']}` 已用 {usage['used']} / {RELEASE_ASSET_LIMIT}。\n"
                )
        except OSError:
            LOG.warning("Release 附件用量摘要写入失败")


def validate_name(name):
    if not isinstance(name, str) or not re.fullmatch(NAME, name):
        raise ValueError("Release asset 文件名无效")


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def descriptor(tag, path):
    path = Path(path)
    _asset_tag(tag)
    validate_name(path.name)
    return dict(tag=tag, name=path.name, sha256=sha256(path), size=path.stat().st_size)


def upload_verified(release, tag, path):
    want = descriptor(tag, path)
    got = release.upload(tag, Path(path))
    if any(got.get(key) != value for key, value in want.items()):
        raise ValueError("Release 上传回执哈希、大小或文件名不符")
    return want


def keep_uploaded(shard_cache, asset, path):
    """Leave a just-uploaded shard where the next checkpoint looks before downloading."""
    if shard_cache is None:
        return
    kept = Path(shard_cache) / f"{asset['sha256']}.jsonl.zst"
    if kept.exists():
        return
    kept.parent.mkdir(parents=True, exist_ok=True)
    try:
        kept.hardlink_to(path)
    except FileExistsError:
        return
    except OSError:
        # Across filesystems (or without hard links), publish only the complete copy.
        with TemporaryDirectory(dir=kept.parent) as staging:
            copied = Path(staging) / kept.name
            shutil.copyfile(path, copied)
            if not kept.exists():
                copied.replace(kept)


def upload_checksums(release, tag, out, run_id, assets, *, kind="rows"):
    validate_tag(tag)
    validate_name(run_id)
    if not assets:
        return None
    path = Path(out) / (f"SHA256SUMS-raw-{run_id}" if kind == "raw" else f"SHA256SUMS-{run_id}")
    _atomic_write(path, "".join(f"{a['sha256']}  {a['name']}\n" for a in assets).encode())
    return upload_verified(release, tag, path)


class ReleaseHttpError(requests.HTTPError):
    """Bounded Release diagnostic without request headers, URLs or credentials."""

    def __init__(self, status_code, body, *, token=None):
        if token:
            # Redact before truncation, including tokens crossing the 200-character boundary.
            for secret in {token, quote(token, safe=""), json.dumps(token)[1:-1]}:
                body = body.replace(secret, "[REDACTED]")
        excerpt = body[:200].replace("\r", "\\r").replace("\n", "\\n")
        self.status_code = status_code
        self.summary = f"Release HTTP {status_code}: {excerpt}"
        super().__init__(self.summary)


class ReleaseRejectedError(ReleaseHttpError):
    """GitHub refused a write with a terminal HTTP 4xx response."""


@dataclass(frozen=True)
class ReleaseSelection:
    """A single publishing batch's tag and its latest verified asset inventory."""

    tag: str
    _store: "ReleaseStore"
    _release_id: int
    _opening_assets: dict

    def usage(self):
        # Reconciliation after an interrupted transfer may replace the cached inventory.
        current = self._store._asset_index.get(self._release_id, self._opening_assets)
        return {"tag": self.tag, "used": len(current)}


class _UploadInterrupted(Exception):
    """A failed upload whose actual outcome must be checked before resending."""


class _DownloadInterrupted(Exception):
    """The response started but its body could not be read completely."""


@dataclass
class _ReleaseAction:
    """Report the innermost failed action once, without exception text or signed URLs."""

    action: str
    subject: str
    attempts: int = 1
    detail: str = ""

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if error is None or getattr(error, "_release_reported", False):
            return
        error._release_reported = True
        status = error.status_code if isinstance(error, ReleaseHttpError) else None
        if self.action == "读库" and status == 404:
            return
        if isinstance(error, GitHubRateLimited):
            status = error.status
        http = f"，HTTP {status}" if status is not None else ""
        LOG.warning(
            "长期库%s失败：%s，%s%s，共试 %d 次%s",
            self.action,
            self.subject,
            kind.__name__,
            http,
            max(self.attempts, getattr(error, "_release_attempts", 1)),
            self.detail,
        )


class ReleaseStore:
    """Only github.com repositories and GitHub's API/upload hosts receive credentials."""

    quick = False  # Give up early where another route can take over.

    def __init__(self, repository=None, token=None, session=None, *, api=None):
        repository = repository or os.environ.get("GITHUB_REPOSITORY", "")
        if repository.startswith("https://"):
            parsed = urlparse(repository)
            if (
                parsed.netloc != "github.com"
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("Release repository 须为 github.com owner/repo")
            repository = parsed.path.removeprefix("/").removesuffix("/")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", repository):
            raise ValueError("Release repository 须为 github.com owner/repo")
        self.repository = repository
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        self.session = session or requests.Session()
        self._last_request = {}
        self.base = f"https://api.github.com/repos/{repository}"
        self._api = api if api is not None else GitHubApi()
        self._releases = {}
        self._asset_index = {}
        self._upload_until = None  # One outage budget until an upload gets through.

    def _patience(self):
        """Seconds to wait for an answer, and between attempts."""
        return (30, RETRY_WAITS[:1]) if self.quick else (120, RETRY_WAITS)

    def _request(self, method, url, *, before_retry=None, **kwargs):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.username or parsed.password:
            raise ValueError("Release URL 无效")
        headers = {"Accept": "application/vnd.github+json", **kwargs.pop("headers", {})}
        api_host = parsed.hostname in GITHUB_HOSTS
        if api_host and self.token:
            headers["Authorization"] = "Bearer " + self.token
        else:
            headers.pop("Authorization", None)
        # Request-level auth/header overrides also suppress a caller-supplied session token.
        headers.setdefault("Authorization", None)
        timeout, waits = self._patience()

        def send():
            # Some runners drop an idle connection without a reset. Reusing it hangs until timeout.
            last = self._last_request.get(parsed.hostname)
            idle = 0 if last is None else time.monotonic() - last
            if idle > IDLE_RECONNECT:
                LOG.info("GitHub 连接闲置 %d 秒，换新连接", idle)
                self.session.close()
            try:
                return self.session.request(
                    method,
                    url,
                    headers=headers,
                    auth=(),
                    allow_redirects=False,
                    timeout=timeout,
                    **kwargs,
                )
            finally:
                self._last_request[parsed.hostname] = time.monotonic()

        # Each GET hop (including a signed redirect) has one shared retry budget.
        # A POST may already have succeeded. Only the caller can reconcile it.
        if method != "GET":
            waits = ()
        for attempt, wait in enumerate((*waits, None), 1):
            try:
                response = (
                    self._api.request(send, before_retry=before_retry, reserve=True)
                    if api_host
                    else send()
                )
            except requests.RequestException as exc:
                if wait is None:
                    error = type(exc)("Release 网络请求失败")
                    error._release_attempts = attempt
                    raise error from None
                if not self.quick:  # Parallel downloads log only once on falling back.
                    LOG.warning("GitHub 读取遇到 %s，%d 秒后重试", type(exc).__name__, wait)
            else:
                if wait is None or not 500 <= response.status_code < 600:
                    if attempt > 1:
                        response._release_attempts = attempt
                    return response
                response.close()
                if not self.quick:
                    LOG.warning("GitHub 读取遇到 HTTP %d，%d 秒后重试", response.status_code, wait)
            time.sleep(wait)

    def _raise_for_status(self, response, *, redact_body=False, upload=False):
        status = response.status_code
        if 400 <= status < 600:
            body = "[REDACTED]" if redact_body else response.text
            error = ReleaseRejectedError if upload and status < 500 else ReleaseHttpError
            failure = error(status, body, token=self.token)
            failure._release_attempts = getattr(response, "_release_attempts", 1)
            raise failure

    def _release(self, tag, *, create=False):
        _asset_tag(tag)
        if tag in self._releases:
            return self._releases[tag]
        release = self._read_release(tag, missing_ok=create)
        if release is None:
            release = self._create_release(tag)
        self._releases[tag] = release
        return release

    def _read_release(self, tag, *, missing_ok):
        with _ReleaseAction("读库", tag):
            response = self._request("GET", f"{self.base}/releases/tags/{quote(tag, safe='')}")
            if missing_ok and response.status_code == 404:
                response.close()
                return None
            self._raise_for_status(response)
            release = response.json()
            if not isinstance(release, dict):
                raise ValueError("Release 库信息须为对象")
            return release

    def _create_release(self, tag):
        with _ReleaseAction("建库", tag) as action:
            for attempt, wait in enumerate((*RETRY_WAITS, None), 1):
                action.attempts = attempt
                response = self._request(
                    "POST", f"{self.base}/releases", json={"tag_name": tag, "name": tag}
                )
                if response.status_code == 422:  # Concurrent creation: one last lookup.
                    response.close()
                    return self._read_release(tag, missing_ok=False)
                if wait is None or not 500 <= response.status_code < 600:
                    self._raise_for_status(response, upload=True)
                    return response.json()
                response.close()
                LOG.warning("GitHub 建库遇到 HTTP %d，%d 秒后重查", response.status_code, wait)
                time.sleep(wait)
                release = self._read_release(tag, missing_ok=True)
                if release is not None:
                    return release
        raise AssertionError("unreachable")

    def select_monthly_release(self, base_tag: str) -> ReleaseSelection:
        """Select once before publishing, counting every asset through the GitHub API."""
        if not isinstance(base_tag, str) or not re.fullmatch(MONTH_TAG, base_tag):
            raise ValueError("Release 选库需要不带序号的月度库名")
        for number in range(1, MAX_RELEASE_NUMBER + 1):
            tag = base_tag if number == 1 else f"{base_tag}-{number}"
            release = self._release(tag, create=True)
            assets = self._assets(release, refresh=True)
            if RELEASE_ASSET_LIMIT - len(assets) >= MIN_RELEASE_HEADROOM:
                return ReleaseSelection(tag, self, int(release["id"]), assets)
        raise RuntimeError(
            f"Release 选库失败：{base_tag} 的 {MAX_RELEASE_NUMBER} 个库"
            f"均不足 {MIN_RELEASE_HEADROOM} 个名额"
        )

    def has_asset(self, tag, name):
        validate_name(name)
        return name in self._assets(self._release(tag))

    def asset_usage(self, tag):
        assets = self._assets(self._release(tag))
        return {"tag": tag, "used": len(assets)}

    def lineup_days(self):
        """List only the independent pregame tags, including any missed feed runs."""
        with _ReleaseAction("列清单", "pregame-lineups-*"):
            return self._lineup_days()

    def _lineup_days(self):
        prefix = "refs/tags/"
        response = self._request("GET", f"{self.base}/git/matching-refs/tags/pregame-lineups-")
        self._raise_for_status(response)
        tags = [item["ref"].removeprefix(prefix) for item in response.json()]
        return sorted(tag for tag in tags if re.fullmatch(LINEUP_TAG, tag))

    def lineup_assets(self, tag):
        if not re.fullmatch(LINEUP_TAG, tag):
            raise ValueError("赛前首发附件库名无效")
        return self._assets(self._release(tag))

    def model_package_locations(self, names):
        """Locate every requested package in all model releases without creating one."""
        wanted = set(names)
        if not wanted:
            return {}
        for name in wanted:
            validate_name(name)
        with _ReleaseAction("列清单", "models-*"):
            return self._model_package_locations(wanted)

    def _model_package_locations(self, wanted):
        found, checked = {}, set()
        page = 1
        while True:
            response = self._request(
                "GET", f"{self.base}/releases", params={"per_page": 100, "page": page}
            )
            self._raise_for_status(response)
            batch = response.json()
            if not isinstance(batch, list):
                raise ValueError("Release 库清单页须为数组")
            for release in batch:
                tag = release.get("tag_name") if isinstance(release, dict) else None
                if not isinstance(tag, str):
                    raise ValueError("Release 库清单缺少标签")
                if not tag.startswith("models-") or not re.fullmatch(TAG, tag) or tag in checked:
                    continue
                checked.add(tag)
                self._releases[tag] = release
                for name in wanted.intersection(self._assets(release)):
                    found.setdefault(name, []).append(tag)
            if len(batch) < 100:
                break
            page += 1
        return {name: tuple(sorted(tags)) for name, tags in found.items()}

    def _assets(self, release, *, refresh=False):
        release_id = int(release["id"])
        if not refresh and release_id in self._asset_index:
            return self._asset_index[release_id]
        tag = release.get("tag_name") or next(
            (key for key, row in self._releases.items() if row is release), str(release_id)
        )
        with _ReleaseAction("列清单", tag):
            return self._list_assets(release_id)

    def _list_assets(self, release_id):
        assets, page = {}, 1
        while True:
            response = self._request(
                "GET",
                f"{self.base}/releases/{release_id}/assets",
                params={"per_page": 100, "page": page},
            )
            self._raise_for_status(response)
            batch = response.json()
            if not isinstance(batch, list):
                raise ValueError("Release 附件页须为数组")
            for asset in batch:
                assets.setdefault(asset["name"], asset)
            if len(batch) < 100:
                self._asset_index[release_id] = assets
                return assets
            page += 1

    def _download_asset(self, asset, dest):
        # A transfer cut off half-way starts again from the asset's own address; the caller
        # still verifies the hash of whatever arrives.
        for attempt, wait in enumerate((*self._patience()[1], None), 1):
            try:
                return self._download_once(asset, dest)
            except _DownloadInterrupted as interrupted:
                if wait is None:
                    error = type(interrupted.__cause__)("Release 网络请求失败")
                    error._release_attempts = attempt
                    raise error from None
                time.sleep(wait)
        raise AssertionError("unreachable")

    def _asset_url(self, asset):
        return f"{self.base}/releases/assets/{int(asset['id'])}"

    def _download_once(self, asset, dest):
        url = self._asset_url(asset)
        for _ in range(6):
            response = self._request(
                "GET",
                url,
                headers={"Accept": "application/octet-stream"},
                stream=True,
            )
            with response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    url = response.headers["Location"]
                    continue
                self._raise_for_status(
                    response, redact_body=urlparse(url).hostname not in GITHUB_HOSTS
                )
                dest = Path(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("wb") as output:
                    try:
                        for block in response.iter_content(1024 * 1024):
                            output.write(block)
                    except requests.RequestException as exc:
                        raise _DownloadInterrupted from exc
            return dest
        raise ValueError("Release 下载重定向过多")

    def upload(self, tag: str, path: Path) -> dict:
        """Reconcile an ambiguous upload before deciding whether to resend it."""
        path = Path(path)
        _asset_tag(tag)
        validate_name(path.name)
        started = None
        for number, wait in enumerate((*OUTAGE_WAITS, None), 1):
            try:
                saved = self._upload_round(tag, path)
                break
            except Exception as exc:
                outage = _outage(exc)
                if outage is None:
                    raise
                now = time.monotonic()
                if started is None:
                    started = now
                if self._upload_until is None:
                    self._upload_until = now + OUTAGE_SECONDS
                if wait is not None and now + wait < self._upload_until:
                    LOG.warning(
                        "%s/%s 还是传不上（%s），%d 秒后重查清单再传，第 %d 轮",
                        tag,
                        path.name,
                        outage,
                        wait,
                        number,
                    )
                    time.sleep(wait)
                    if time.monotonic() < self._upload_until:
                        # The listing may predate a file that did arrive.
                        release = self._releases.get(tag)
                        if release is not None:
                            self._asset_index.pop(int(release["id"]), None)
                        continue
                LOG.warning("%s/%s 多等已到上限，放弃（%s）", tag, path.name, outage)
                raise
        self._upload_until = None  # Any file getting through ends the outage.
        if started is not None:
            LOG.info(
                "%s/%s 传上去了，多等了 %d 轮，一共多等 %.0f 秒",
                tag,
                path.name,
                number - 1,
                time.monotonic() - started,
            )
        return saved

    def _upload_round(self, tag: str, path: Path) -> dict:
        with _ReleaseAction("传附件", f"{tag}/{path.name}") as action:
            for attempt, wait in enumerate((*RETRY_WAITS, None), 1):
                action.attempts = attempt
                try:
                    return self._upload_once(tag, path, action)
                except _UploadInterrupted as interrupted:
                    cause = interrupted.__cause__
                    if wait is None:
                        raise cause from None
                    reason = (
                        f"HTTP {cause.status_code}"
                        if isinstance(cause, ReleaseHttpError)
                        else type(cause).__name__
                    )
                    LOG.warning("GitHub 传附件遇到 %s，%d 秒后重查清单", reason, wait)
                    time.sleep(wait)
        raise AssertionError("unreachable")

    def _upload_once(self, tag: str, path: Path, action) -> dict:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Release 上传需要普通文件")
        want = descriptor(tag, path)
        release = self._release(tag, create=True)
        assets = self._assets(release)
        existing = assets.get(path.name)
        if existing is not None:
            digest = existing.get("digest")
            if digest is None and existing.get("size") == want["size"]:
                with TemporaryDirectory(prefix="stats-release-") as temporary:
                    digest = "sha256:" + sha256(
                        self._download_asset(existing, Path(temporary) / "asset")
                    )
            if digest != "sha256:" + want["sha256"] or existing.get("size") != want["size"]:
                action.detail = (
                    f"，同名文件哈希冲突，编号 {existing.get('id', '未知')}，"
                    f"大小 {existing.get('size', '未知')}，state {existing.get('state', '未知')}"
                )
                raise ValueError("Release asset collision：同名文件哈希冲突，禁止覆盖")
            assets[path.name] = {**existing, "digest": digest}
            return want
        url = release["upload_url"].split("{", 1)[0]
        if urlparse(url).netloc != "uploads.github.com" or not url.startswith("https://"):
            raise ValueError("Release 上传地址无效")
        with path.open("rb") as stream:
            try:
                response = self._request(
                    "POST",
                    url,
                    params={"name": path.name},
                    data=stream,
                    headers={"Content-Type": "application/octet-stream"},
                    before_retry=lambda: stream.seek(0),
                )
                self._raise_for_status(response, upload=True)
            except ReleaseRejectedError:
                raise
            except GitHubRateLimited as exc:
                if exc.status is None:
                    raise
                raise ReleaseRejectedError(exc.status, str(exc), token=self.token) from None
            except requests.RequestException as exc:
                self._asset_index.pop(int(release["id"]), None)
                raise _UploadInterrupted from exc
        asset = response.json()
        if asset.get("name") != want["name"] or asset.get("size") != want["size"]:
            raise ValueError("Release 上传大小或文件名不符")
        if asset.get("digest") is not None:
            if asset["digest"] != "sha256:" + want["sha256"]:
                raise ValueError("Release 上传哈希不符")
        else:
            with TemporaryDirectory(prefix="stats-upload-verify-") as temporary:
                if sha256(self._download_asset(asset, Path(temporary) / "asset")) != want["sha256"]:
                    raise ValueError("Release 上传哈希不符")
        assets[path.name] = {**asset, "digest": "sha256:" + want["sha256"]}
        return want

    def download(self, tag: str, name: str, dest: Path) -> Path:
        _asset_tag(tag)
        validate_name(name)
        release = self._release(tag)
        assets = self._assets(release)
        with _ReleaseAction("取附件", f"{tag}/{name}") as action:
            if name not in assets:
                action.detail = f"，附件缺失，清单共 {len(assets)} 份"
                raise ValueError(f"Release asset 缺失：{tag}/{name}")
            return self._download_asset(assets[name], dest)

    def public_ahead(self, assets):
        """Save public copies in order, a few at a time. Yield False where the API is still needed.

        These addresses take no credentials and spend no hourly quota. The first file that cannot
        be read, or is not the listed one, turns them off. The caller fetches the rest as before.
        """
        threads, off = local(), Event()
        sessions = deque()

        def save(tag, name, dest, digest):
            if off.is_set():
                return False
            try:
                if not hasattr(threads, "store"):
                    threads.store = PublicAssets(self.repository)
                    threads.store.quick = True
                    sessions.append(threads.store.session)
                threads.store.download(tag, name, dest)
                if sha256(dest) != digest:
                    raise ValueError("公开地址的内容和清单不符")
            except Exception as exc:  # Whatever went wrong here, the API copy still decides.
                off.set()
                Path(dest).unlink(missing_ok=True)  # A shard cache must never keep half a file.
                LOG.warning("公开地址取附件失败（%s），余下的改走接口逐个取", type(exc).__name__)
                return False
            return True

        waiting = deque()
        pool = ThreadPoolExecutor(DOWNLOAD_WORKERS)
        try:
            for asset in assets:
                waiting.append(pool.submit(save, *asset))
                if len(waiting) == 2 * DOWNLOAD_WORKERS:
                    yield waiting.popleft().result()
            while waiting:
                yield waiting.popleft().result()
        finally:
            off.set()
            pool.shutdown(wait=True, cancel_futures=True)
            for session in sessions:
                session.close()


class PublicAssets(ReleaseStore):
    """Read a public repository's assets by address, without credentials or the REST quota."""

    def __init__(self, repository=None):
        super().__init__(repository, token="")
        self.session.trust_env = False

    def _asset_url(self, asset):
        tag, name = asset
        validate_tag(tag)
        validate_name(name)
        return f"https://github.com/{self.repository}/releases/download/{tag}/{name}"

    def download(self, tag, name, dest):
        return self._download_asset((tag, name), dest)


def fetch(release, assets):
    """Yield each (tag, name, destination, sha256) once its file is there, in the given order.

    Close it before removing the destination folder: it may still be reading ahead.
    """
    store = getattr(release, "release", release)  # The technical reader wraps a store.
    if len(assets) > DOWNLOAD_WORKERS and isinstance(store, ReleaseStore):
        with closing(store.public_ahead(assets)) as saved:
            for index, done in enumerate(saved):
                if not done:
                    # Stop the writers before retrying even files already read ahead.
                    assets = assets[index:]
                    break
                yield assets[index][2]
            else:
                return
    # All files share the deadline, but each gets its normal download even after it expires.
    until = None
    for tag, name, dest, _ in assets:
        started = None
        for number, wait in enumerate((*OUTAGE_WAITS, None), 1):
            try:
                release.download(tag, name, dest)
                break
            except Exception as exc:
                Path(dest).unlink(missing_ok=True)
                outage = _outage(exc)
                if outage is None:
                    raise
                now = time.monotonic()
                if started is None:
                    started = now
                if until is None:
                    until = now + OUTAGE_SECONDS
                if wait is not None and now + wait < until:
                    LOG.warning(
                        "%s/%s 还是取不到（%s），%d 秒后再取，第 %d 轮",
                        tag,
                        name,
                        outage,
                        wait,
                        number,
                    )
                    time.sleep(wait)
                    if time.monotonic() < until:
                        continue
                LOG.warning("%s/%s 多等已到上限，放弃（%s）", tag, name, outage)
                raise
        if started is not None:
            LOG.info(
                "%s/%s 取到了，多等了 %d 轮，一共多等 %.0f 秒",
                tag,
                name,
                number - 1,
                time.monotonic() - started,
            )
        yield dest


def _outage(error):
    """Report just the transient cause, even when wrapped by the technical reader."""
    for cause in (error, error.__cause__):
        if isinstance(cause, ReleaseRejectedError):
            return None
        if isinstance(cause, ReleaseHttpError):
            if 500 <= cause.status_code < 600:
                return f"{type(cause).__name__}，HTTP {cause.status_code}"
            return None
        if isinstance(cause, requests.RequestException):
            return type(cause).__name__
    return None


def publish_raw(raw_root, out, *, release, tag, run_id):
    """ZIP originals and sidecars; an empty source produces no archive or checksum."""
    validate_tag(tag)
    validate_name(run_id)
    root, out = Path(raw_root), Path(out)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("原件目录无效")
    if out.resolve().is_relative_to(root.resolve()):
        raise ValueError("归档输出路径不能位于原件目录内")
    files = []
    for source in sorted(root.rglob("*")):
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
            raise ValueError("原件不允许符号链接或越界路径")
        if source.is_file():
            relative = source.relative_to(root).as_posix()
            if "\\" in relative:
                raise ValueError("原件路径不允许反斜杠")
            files.append((source, relative))
    if not files:
        return None
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"stats-raw-{run_id}.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for source, relative in files:
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            with source.open("rb") as incoming, archive.open(info, "w") as outgoing:
                while block := incoming.read(1024 * 1024):
                    outgoing.write(block)
    asset = upload_verified(release, tag, path)
    asset["checksum_asset"] = upload_checksums(release, tag, out, run_id, [asset], kind="raw")
    return asset
