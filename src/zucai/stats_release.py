"""Immutable monthly GitHub Release assets for source originals and row snapshots."""

import hashlib
import json
import logging
import os
import re
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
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
# Waits (seconds) before repeating a call that failed at connection level (reset, timeout).
# The separate GitHub rate handler repeats only an explicit rejection.
RETRY_WAITS = (2, 5, 10)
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
        self.summary = f"Release HTTP {status_code}: {excerpt}"
        super().__init__(self.summary)


class ReleaseRejectedError(ReleaseHttpError):
    """GitHub refused an actual upload with a terminal HTTP 4xx response."""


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
    """The connection failed while an upload body was being sent (cause: the request error)."""


class ReleaseStore:
    """Only github.com repositories and GitHub's API/upload hosts receive credentials."""

    def __init__(self, repository=None, token=None, session=None):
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
        self.base = f"https://api.github.com/repos/{repository}"
        self._api = GitHubApi()
        self._releases = {}
        self._asset_index = {}

    def _request(self, method, url, *, retry=True, before_retry=None, **kwargs):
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

        def send():
            return self.session.request(
                method,
                url,
                headers=headers,
                auth=(),
                allow_redirects=False,
                timeout=120,
                **kwargs,
            )

        # Only a read is repeated here: it changes nothing, so asking again is safe. An
        # upload body is a consumed stream; upload() repeats its whole checked procedure.
        waits = RETRY_WAITS if method == "GET" and retry else ()
        for wait in (*waits, None):
            try:
                if api_host:
                    return self._api.request(send, before_retry=before_retry, reserve=True)
                return send()
            except requests.RequestException as exc:
                if wait is None:
                    raise type(exc)("Release 网络请求失败") from None
                time.sleep(wait)

    def _raise_for_status(self, response, *, redact_body=False, upload=False):
        status = response.status_code
        if 400 <= status < 600:
            body = "[REDACTED]" if redact_body else response.text
            error = ReleaseRejectedError if upload and status < 500 else ReleaseHttpError
            raise error(status, body, token=self.token)

    def _release(self, tag, *, create=False):
        _asset_tag(tag)
        if tag in self._releases:
            return self._releases[tag]
        response = self._request("GET", f"{self.base}/releases/tags/{quote(tag, safe='')}")
        if response.status_code == 404 and create:
            response = self._request(
                "POST", f"{self.base}/releases", json={"tag_name": tag, "name": tag}
            )
            if response.status_code == 422:  # Another writer may have created the month.
                response = self._request("GET", f"{self.base}/releases/tags/{tag}")
        self._raise_for_status(response)
        release = response.json()
        self._releases[tag] = release
        return release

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
        for wait in (*RETRY_WAITS, None):
            try:
                return self._download_once(asset, dest)
            except ReleaseHttpError:
                raise
            except requests.RequestException as exc:
                if wait is None:
                    raise type(exc)("Release 网络请求失败") from None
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
                retry=False,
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
                    for block in response.iter_content(1024 * 1024):
                        output.write(block)
            return dest
        raise ValueError("Release 下载重定向过多")

    def upload(self, tag: str, path: Path) -> dict:
        """Upload one immutable asset; a connection-level failure repeats the whole procedure.

        Only an interrupted upload invalidates its Release inventory. Reconciling an
        ambiguous upload before resending keeps an asset that arrived from being sent twice.
        A same-name asset with another hash still refuses the upload.
        """
        for wait in (*RETRY_WAITS, None):
            try:
                return self._upload_once(tag, path)
            except _UploadInterrupted as interrupted:
                if wait is None:
                    raise interrupted.__cause__ from None
                time.sleep(wait)
        raise AssertionError("unreachable")

    def _upload_once(self, tag: str, path: Path) -> dict:
        path = Path(path)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Release 上传需要普通文件")
        want = descriptor(tag, path)
        release = self._release(tag, create=True)
        assets = self._assets(release)
        existing = assets.get(path.name)
        if existing is not None:
            digest = existing.get("digest")
            if digest is None:
                with TemporaryDirectory(prefix="stats-release-") as temporary:
                    digest = "sha256:" + sha256(
                        self._download_asset(existing, Path(temporary) / "asset")
                    )
            if digest != "sha256:" + want["sha256"] or existing.get("size") != want["size"]:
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
            except GitHubRateLimited as exc:
                if exc.status is None:
                    raise
                raise ReleaseRejectedError(exc.status, str(exc), token=self.token) from None
            except requests.RequestException as exc:
                self._asset_index.pop(int(release["id"]), None)
                raise _UploadInterrupted from exc
        self._raise_for_status(response, upload=True)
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
        asset = self._assets(release).get(name)
        if asset is None:
            raise ValueError(f"Release asset 缺失：{tag}/{name}")
        return self._download_asset(asset, dest)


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
