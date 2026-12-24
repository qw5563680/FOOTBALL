"""T217-1: retain Actions originals in public monthly releases, one verified UTC day at a time."""

import argparse
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, LargeZipFile
from zlib import error as ZlibError

from zucai.artifact_github import (
    RUN_SUFFIX,
    InsufficientLimit,
    OriginalsStore,
    Pause,
    data_snapshot,
    instant,
)
from zucai.artifact_packages import (
    COLLECTIONS,
    OUTPUTS,
    PACKAGE,
    WHOLE,
    collect,
    inspect_zip,
    packages,
    run_id,
)
from zucai.github_api import GitHubRateLimited
from zucai.stats_release import (
    RELEASE_ASSET_LIMIT,
    ReleaseRejectedError,
    sha256,
    upload_verified,
)

LOG = logging.getLogger(__name__)
# Leave the end of the 180-minute job for finishing an upload and writing the report.
SWEEP_SECONDS = 165 * 60
BAD_ARCHIVE = (
    BadZipFile,
    LargeZipFile,
    ZlibError,
    EOFError,
    OSError,
    ValueError,
    RuntimeError,
    KeyError,
    TypeError,
)


@dataclass
class Report:
    pending: dict | None = None
    moved: int = 0
    files: int = 0
    size: int = 0
    unknown: set = field(default_factory=set)
    errors: list = field(default_factory=list)
    stop: str = ""

    def finish(self, now):
        if self.pending is None:
            left = "未能清点剩余附件和最早过期时间"
        else:
            earliest = min(
                self.pending.values(), key=lambda a: instant(a["expires_at"]), default=None
            )
            first = instant(earliest["expires_at"]) if earliest else None
            when = f"{first.isoformat()}（附件 {earliest['id']}）" if first else "无"
            left = f"剩余 {len(self.pending)} 个，最早过期 {when}" if first else "剩余 0 个"
            if first and first <= now + timedelta(days=10):
                self.errors.append("仍有 10 天内过期的附件未搬完")
        lines = [
            f"原件搬家完成 {self.moved} 个附件，新增 {self.files} 份、{self.size} 字节。{left}。",
            *(f"新种类 {kind}" for kind in sorted(self.unknown)),
            *self.errors,
        ]
        if self.stop:
            lines.append(self.stop + "，本次收尾，下次继续。")
        for line in lines:
            LOG.info("%s", " ".join(line.splitlines()))
        if path := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(path).open("a", encoding="utf-8") as output:
                # Do not interpret an unfamiliar artifact name as Markdown or HTML.
                output.write("\n### 原件搬家（T217）\n\n")
                for line in lines:
                    output.write("    " + " ".join(line.splitlines()) + "\n")


@dataclass
class ArchivedDay:
    tag: str
    index: dict
    verified: set = field(default_factory=set)

    def complete(self):
        return len(self.verified) == self.index["parts"]


def _checksum(store, tag, dest, name, digest):
    checksum = "SHA256SUMS-raw-" + name.removeprefix("stats-raw-").removesuffix(".zip")
    store.public(tag, checksum, dest)
    if dest.read_bytes() != f"{digest}  {name}\n".encode():
        raise ValueError("公开校验文件与原件包不符")


def _scan(store, releases, directory, check_time):
    """Rebuild both the content set and completion proof from immutable public bytes."""
    known, days = set(), {}
    path = directory / "public.zip"
    for tag, assets in releases.items():
        for name, asset in assets.items():
            if not (name.startswith("stats-raw-") and name.endswith(".zip")):
                continue
            check_time()
            store.public(tag, name, path)
            digest = sha256(path)
            if path.stat().st_size != asset["size"] or (
                asset.get("digest") and asset["digest"] != "sha256:" + digest
            ):
                raise ValueError("长期原件包大小或 SHA256 不符")
            index, hashes = inspect_zip(path, name)
            known.update(hashes)
            if index is None:
                continue
            day = datetime.fromisoformat(index["date"]).date()
            record = days.setdefault(day, ArchivedDay(tag, index))
            if record.tag != tag or record.index != index:
                raise ValueError("同日分包的库或索引不一致")
            part = int(PACKAGE.fullmatch(name)[2] or 1)
            checksum = "SHA256SUMS-raw-" + run_id(day, part)
            if checksum in assets:
                _checksum(store, tag, directory / "checksum", name, digest)
                record.verified.add(part)
    for record in days.values():
        if record.complete() and any(
            item["sha256"] not in known for a in record.index["artifacts"] for item in a["files"]
        ):
            raise ValueError("已归档日期有原件在长期库中找不到")
    return known, days


def _one(store, row, root, known, runs, previous, *, busy):
    artifact = store.metadata(row)
    key = f"{artifact['run_id']}-{artifact['run_attempt']}"
    omit = artifact["kind"] in OUTPUTS and key in runs
    if previous:
        # On a multipart retry keep the original selection, even if other days
        # have since added the same hashes or the data branch moved forward.
        omit = previous["output_in_data"]
        known = {item["sha256"] for item in previous["files"] if item["part"] is None}
    files = []
    if not omit:
        if busy:
            raise Pause("每天的采集或补采正在运行或排队，未上传半天的原件")
        with TemporaryDirectory(dir=root.parent) as temporary:
            path = Path(temporary) / "action.zip"
            store.action(row, path)
            files = collect(path, root, artifact, known)
    return dict(
        **artifact,
        output_in_data=omit,
        selected=len(files),
        skipped=sum(f["part"] is None for f in files),
        files=files,
    )


def _publish(store, manifest, day, rows, root, prior, known, check_time):
    out = root.parent / "out"
    # No remote writes until the whole day has been downloaded and packed.
    month = datetime.now(UTC).strftime("stats-raw-%Y%m")
    index, assets = packages(day, rows, root, out, month)
    if prior and prior.index != index:
        raise ValueError("未完成的日包与本次重建的索引不同，不能覆盖")
    check_time()
    store.require(2 * len(assets))
    tag = prior.tag if prior else store.destination(month)
    used = store.asset_usage(tag)["used"]
    extra = sum(
        not store.has_asset(tag, item["name"])
        for asset in assets
        for item in (asset, asset["checksum_asset"])
    )
    if used + extra > RELEASE_ASSET_LIMIT:
        raise ValueError("月度库不足以保存完整的一天")
    store.protect(manifest, adding=(tag, used + extra))
    store.require(extra)
    # Publish part 1 last. No partial set, including one lacking a checksum,
    # can ever be taken as complete. ReleaseStore reconciles identical bytes.
    verified = set()
    for asset in reversed(assets):
        name = asset["name"]
        upload_verified(store, tag, out / name)
        upload_verified(store, tag, out / asset["checksum_asset"]["name"])
        readback = out / "readback.zip"
        store.public(tag, name, readback)
        if sha256(readback) != asset["sha256"]:
            raise ValueError("上传后公开下载的原件包 SHA256 不符")
        _checksum(store, tag, out / "sums", name, asset["sha256"])
        got, hashes = inspect_zip(readback, name)
        if got != index:
            raise ValueError("上传后的原件索引不符")
        verified.update(hashes)
    if any(
        f["sha256"] not in known and f["sha256"] not in verified
        for row in rows
        for f in row["files"]
    ):
        raise ValueError("上传后仍有原件在长期库中找不到")
    store.counts[tag] = store.asset_usage(tag)["used"]
    known.update(verified)


def _day(store, manifest, runs, known, prior, day, group, report, check_time):
    errors, busy = False, False
    previous = {row["id"]: row for row in prior.index["artifacts"]} if prior else {}
    records = []
    with TemporaryDirectory() as directory:
        root = Path(directory) / "originals"
        root.mkdir()
        for row in group:
            check_time()
            try:
                record = _one(store, row, root, known, runs, previous.get(row["id"]), busy=busy)
                records.append(record)
                if record["selected"] == record["skipped"]:
                    continue
            except GitHubRateLimited:
                raise
            except BAD_ARCHIVE as exc:
                report.errors.append(f"附件 {row['id']} 下载或解包失败（{type(exc).__name__}）")
                errors = True
            busy = store.busy()
        if not errors:
            try:
                _publish(store, manifest, day, records, root, prior, known, check_time)
            except GitHubRateLimited:
                raise
            except ReleaseRejectedError as exc:
                if store._api.denials:
                    raise Pause("上传时 GitHub 限流") from exc
                raise
            except BAD_ARCHIVE as exc:
                report.errors.append(f"{day} 打包、上传或回读校验失败（{type(exc).__name__}）")
            else:
                for row in records:
                    report.pending.pop(row["id"])
                    report.moved += 1
                    for item in row["files"]:
                        if item["part"] is not None:
                            report.files += 1
                            report.size += item["size"]
        if busy:
            raise Pause("每天的采集或补采正在运行或排队")


def sweep(store, *, snapshot=None, now=None):
    started = now or datetime.now(UTC)
    deadline = time.monotonic() + SWEEP_SECONDS
    report = Report()

    def check_time():
        if time.monotonic() >= deadline:
            raise Pause("到达搬家时限")

    try:
        store.begin()
        manifest, runs = (snapshot or data_snapshot)(store.repository)
        store.protect(manifest)
        if store.busy():
            raise Pause("每天的采集或补采正在运行或排队")
        artifacts = store.artifacts()
        releases = store.inventory(manifest)
        with TemporaryDirectory() as directory:
            known, days = _scan(store, releases, Path(directory), check_time)
        groups = defaultdict(list)
        report.pending = {}
        for row in artifacts:
            day = instant(row["created_at"]).date()
            prior = days.get(day)
            if prior and prior.complete():
                if any(a["id"] == row["id"] for a in prior.index["artifacts"]):
                    continue
                report.errors.append(f"附件 {row['id']} 未在已封存的 {day} 索引中，禁止覆盖")
            elif day <= started.date() - timedelta(days=2):
                groups[day].append(row)
            report.pending[row["id"]] = row
            kind = RUN_SUFFIX.sub("", row["name"])
            if kind not in COLLECTIONS | OUTPUTS | WHOLE:
                report.unknown.add(kind)
        for day in sorted(
            groups, key=lambda d: (min(instant(a["expires_at"]) for a in groups[d]), d)
        ):
            check_time()
            if store.busy():
                raise Pause("每天的采集或补采正在运行或排队")
            group = sorted(groups[day], key=lambda a: int(a["id"]))
            _day(store, manifest, runs, known, days.get(day), day, group, report, check_time)
    except InsufficientLimit as exc:
        report.errors.append(str(exc))
    except Pause as exc:
        report.stop = str(exc)
    except GitHubRateLimited:
        report.stop = "GitHub 余量不足或暂时限流"
    except BAD_ARCHIVE as exc:
        # Never put token-bearing redirect URLs into logs.
        report.errors.append(f"原件清点或校验失败（{type(exc).__name__}）")
    finally:
        report.finish(now or datetime.now(UTC))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["sweep"])
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    return int(bool(sweep(OriginalsStore()).errors))


if __name__ == "__main__":
    raise SystemExit(main())
