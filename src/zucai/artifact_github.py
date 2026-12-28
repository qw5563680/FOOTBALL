"""Read-only Git and quota-aware Actions/Release access for T217."""

import json
import logging
import os
import re
import subprocess
import time
from datetime import UTC, datetime
from tempfile import TemporaryDirectory

from zucai.github_api import GitHubApi
from zucai.stats_release import (
    MIN_RELEASE_HEADROOM,
    RELEASE_ASSET_LIMIT,
    TAG,
    ReleaseStore,
    sha256,
    validate_name,
    validate_tag,
)
from zucai.stats_tail import WORKFLOWS
from zucai.watchdog import ACTIVE, GATE_RUN_TITLE

LOG = logging.getLogger(__name__)
RUN_SUFFIX = re.compile(r"-(\d+)-(\d+)$")
# GitHub takes a batch of expired artifacts off its total one by one, about one a second.
LISTING_WAIT = 30


def data_snapshot(repository):
    """Pin the path list and the one required blob to the same public Git commit."""
    with TemporaryDirectory() as directory:

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=directory, timeout=180)

        git("init", "--bare", "--quiet")
        git("remote", "add", "origin", f"https://github.com/{repository}.git")
        git("config", "remote.origin.promisor", "true")
        git(
            "fetch",
            "--no-tags",
            "--depth=1",
            "--filter=blob:none",
            "origin",
            "refs/heads/data/football-feeds",
        )
        tree = git("ls-tree", "-r", "-z", "--name-only", "FETCH_HEAD")
        runs = {
            part.decode("ascii")
            for path in tree.split(b"\0")
            for part in path.split(b"/")
            if re.fullmatch(rb"[0-9]+-[0-9]+", part)
        }
        manifest = json.loads(git("show", "FETCH_HEAD:state/stats_rows_manifest.json"))
        return manifest, runs


def restore_reserve(manifest, counts):
    """Two cold restores. _assets reads a final empty page on exact multiples of 100."""
    shards = manifest["row_shards"]
    receipts = manifest["injury_receipts"]
    if not isinstance(shards, list) or not isinstance(receipts, list) or not shards:
        raise ValueError("技术清单缺少分片或伤停回执列表")
    tags = {row["tag"] for row in shards + receipts}
    for tag in tags:
        validate_tag(tag)
    # A release not yet listed can cost at most eleven pages (1,000 assets).
    pages = sum(counts.get(tag, RELEASE_ASSET_LIMIT) // 100 + 1 for tag in tags)
    return 2 * (len(shards) + len(receipts) + len(tags) + pages)


class Pause(Exception):
    """Keep the last complete day and resume in the next invocation."""


class InsufficientLimit(Exception):
    """Even a fresh hourly allowance could not pay for the reserve."""


class _Budget(GitHubApi):
    def _note(self, resource, diagnostic=None):
        # A lost connection or a missing rate header cannot grant extra calls.
        remaining, _ = self.quota.get(resource, (None, None))
        super()._note(resource, diagnostic)
        if remaining is not None and (
            diagnostic is None or "x-ratelimit-remaining" not in diagnostic.rate_limit
        ):
            self.quota[resource] = max(0, remaining - 1), None


def instant(iso):
    value = datetime.fromisoformat(iso)
    if value.tzinfo is None:
        raise ValueError("附件时刻缺少时区")
    return value.astimezone(UTC)


class OriginalsStore(ReleaseStore):
    def __init__(self, **kwargs):
        # The anonymous Release listing has its own quota. Do not even load
        # the authenticated job's usage file in the parent constructor.
        budget = _Budget(wait_for_quota=False, share_usage=kwargs.get("token") != "")
        super().__init__(api=budget, **kwargs)
        self._api.reserve = 0
        self.counts = {}
        self._selected = None

    def _request(self, method, url, **kwargs):
        # The Actions ZIP endpoint requires JSON Accept even though it serves a download.
        if method == "GET" and re.fullmatch(
            rf"{re.escape(self.base)}/actions/artifacts/[0-9]+/zip", url
        ):
            kwargs["headers"] = {
                **kwargs.get("headers", {}),
                "Accept": "application/vnd.github+json",
            }
        return super()._request(method, url, **kwargs)

    def _json(self, url, **params):
        with self._request("GET", url, params=params) as response:
            self._raise_for_status(response)
            return response.json()

    def begin(self):
        core = self._json("https://api.github.com/rate_limit")["resources"]["core"]
        self.limit, remaining = core["limit"], core["remaining"]
        if not (
            type(self.limit) is int and type(remaining) is int and 0 <= remaining <= self.limit
        ):
            raise ValueError("GitHub 次数响应无效")
        self._api.quota["core"] = remaining, None
        LOG.info("GitHub 每小时总数 %d，剩余 %d", self.limit, remaining)

    @property
    def remaining(self):
        return self._api.quota["core"][0]

    def protect(self, manifest, *, adding=None):
        counts = self.counts.copy()
        if adding:
            tag, size = adding
            counts[tag] = size
        floor = restore_reserve(manifest, counts)
        self._api.reserve = floor
        os.environ["ZUCAI_GITHUB_RESERVE"] = str(floor)
        LOG.info(
            "GitHub 总数 %d，剩余 %d，两次技术还原预留 %d%s",
            self.limit,
            self.remaining,
            floor,
            "（列库前按页数上限）" if not counts else "",
        )
        # Before listing assets, only a proven shortage warrants intervention.
        # A pessimistic page estimate must not by itself turn a pause into a failure.
        minimum = floor
        if not self.counts:
            minimum = restore_reserve(
                manifest,
                {r["tag"]: 0 for k in ("row_shards", "injury_receipts") for r in manifest[k]},
            )
        if self.limit <= minimum:
            raise InsufficientLimit(
                f"GitHub 每小时总数 {self.limit}，两次技术还原至少要留 {minimum} 次，"
                "没有可搬的余量，请所有者定"
            )
        self.require(1)

    def require(self, calls):
        if self.remaining < self._api.reserve + calls:
            raise Pause(f"GitHub 剩余 {self.remaining} 次，预留 {self._api.reserve} 次后不足")

    def _pages(self, endpoint):
        page = 1
        while True:
            rows = self._json(f"{self.base}/{endpoint}", per_page=100, page=page)
            if not isinstance(rows, list):
                raise ValueError("GitHub 列表格式无效")
            yield from rows
            if len(rows) < 100:
                return
            page += 1

    def busy(self):
        # Keep a separate window for each workflow so unrelated runs cannot crowd it out.
        busy = False
        for workflow in WORKFLOWS:
            url = f"{self.base}/actions/workflows/{workflow}/runs"
            runs = self._json(url, per_page=100)["workflow_runs"]
            if not isinstance(runs, list):
                raise ValueError("GitHub 运行列表格式无效")
            for run in runs:
                if workflow == "football-feeds.yml" and run.get("display_title") == GATE_RUN_TITLE:
                    continue
                if run["status"] in ACTIVE:
                    busy = True
                    break
        return busy

    def _artifact_listing(self):
        # Include ignored CI artifacts in the completeness check. Never expose
        # a partial page set to the day packer, even if the first page was good.
        rows = {}
        expected = None
        page = 1
        while True:
            doc = self._json(f"{self.base}/actions/artifacts", per_page=100, page=page)
            batch = doc["artifacts"]
            if page == 1:
                expected = doc["total_count"]
            if not isinstance(batch, list) or type(expected) is not int or expected < 0:
                raise ValueError("GitHub 附件列表格式无效")
            if doc["total_count"] != expected:
                return None
            for row in batch:
                key = int(row["id"])
                if key in rows:
                    return None
                rows[key] = row
            # The total can be too high, so a short page alone does not prove the end.
            if not batch or len(rows) >= expected:
                surplus = expected - len(rows)
                return (rows, surplus) if 0 <= surplus < 100 else None
            page += 1

    def artifacts(self):
        # Expired artifacts leave the pages at once, but GitHub's total can lag by
        # about 20 minutes. Trust a short listing only if a second pass repeats it.
        seen = set()
        for attempt in range(3):
            if attempt:
                time.sleep(LISTING_WAIT)
            listing = self._artifact_listing()
            if listing is not None:
                rows, surplus = listing
                ids = frozenset(rows)
                if not surplus or ids in seen:
                    if surplus:
                        LOG.warning("附件总数比列出来的多 %d 个，两遍列出来的一样，照搬", surplus)
                    return [r for r in rows.values() if not r["name"].startswith("ci-test-shard-")]
                seen.add(ids)
            LOG.warning("第 %d 次清点 Actions 附件时分页不一致", attempt + 1)
        raise ValueError("Actions 附件列表连续三次不一致，不能封存日期")

    def metadata(self, row):
        run = row["workflow_run"]
        run_id = int(run["id"])
        suffix = RUN_SUFFIX.search(row["name"])
        attempt = run.get("run_attempt")
        if suffix and int(suffix[1]) == run_id:
            attempt = int(suffix[2])
        if not attempt:
            # Historical names may lack both numbers. A later rerun must not
            # claim a file created before that attempt started.
            url = f"{self.base}/actions/runs/{run_id}"
            latest = self._json(url)
            attempt = int(latest["run_attempt"])
            while attempt > 1 and instant(latest["run_started_at"]) > instant(row["created_at"]):
                attempt -= 1
                if attempt > 1:
                    latest = self._json(f"{url}/attempts/{attempt}")
        return dict(
            id=int(row["id"]),
            name=row["name"],
            kind=RUN_SUFFIX.sub("", row["name"]),
            run_id=run_id,
            run_attempt=int(attempt),
            branch=run["head_branch"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
        )

    def inventory(self, manifest):
        result = {}
        for release in self._pages("releases"):
            tag = release["tag_name"]
            if not tag.startswith("stats-raw-") or not re.fullmatch(TAG, tag):
                continue
            self._releases[tag] = release
            assets = self._assets(release)
            self.counts[tag] = len(assets)
            result[tag] = assets
        tags = {row["tag"] for key in ("row_shards", "injury_receipts") for row in manifest[key]}
        if not tags <= result.keys():
            raise ValueError("技术清单引用的月度库缺失")
        self.protect(manifest)
        return result

    def destination(self, month):
        # Reuse one T166 selection until the month changes or a fresh batch
        # would lack headroom. Re-listing every full release per day is costly.
        if (
            self._selected is None
            or not self._selected.startswith(month)
            or self.asset_usage(self._selected)["used"] > RELEASE_ASSET_LIMIT - MIN_RELEASE_HEADROOM
        ):
            self._selected = self.select_monthly_release(month).tag
        return self._selected

    def _asset_url(self, asset):
        # Also covers ReleaseStore's readback when GitHub omits an upload digest.
        if isinstance(asset, str):
            return asset
        url = asset["browser_download_url"]
        if not url.startswith(f"https://github.com/{self.repository}/releases/download/"):
            raise ValueError("长期附件的公开地址无效")
        return url

    def public(self, tag, name, dest):
        validate_tag(tag)
        validate_name(name)
        url = f"https://github.com/{self.repository}/releases/download/{tag}/{name}"
        return self._download_asset(url, dest)

    def action(self, row, dest):
        url = f"{self.base}/actions/artifacts/{int(row['id'])}/zip"
        self._download_asset(url, dest)
        if dest.stat().st_size != row["size_in_bytes"] or (
            row.get("digest") and row["digest"] != "sha256:" + sha256(dest)
        ):
            raise ValueError("Actions 附件大小或 SHA256 不符")
