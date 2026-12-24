"""T217: classify untrusted Actions members and stage immutable UTC-day packages."""

import hashlib
import json
import os
import re
import shutil
import stat
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from zucai.stats_release import descriptor, publish_raw

COLLECTIONS = {"apis-source", "sporttery-source", "jc-catalogue", "stats-source", "stats-tail"}
OUTPUTS = {"forecasts", "daily", "scoreboard"}
WHOLE = {
    "sporttery-recovery",
    "web-research",
    "web-research-t70",
    "sfc-draws",
    "t48-publication",
    "football-api-coverage",
    "candidate-review",
    "okooo-public",
    "backup-sources",
    "prematch-data-first",
}
MAX_PACKAGE = 1_500_000_000
PACKAGE = re.compile(r"stats-raw-originals-([0-9]{8})(?:-p([1-9][0-9]*))?\.zip")


def is_original(path):
    """Only collection artifacts use this rule. Metadata stays beside the response."""
    parts = path.split("/")
    if "catalogue" in parts:
        return False
    if "raw" in parts[:3] or parts[0] == "tail-raw":
        return True
    if len(parts) >= 3 and parts[0] not in {"data", "state"} and len(parts[1]) == 10:
        try:
            return date.fromisoformat(parts[1]).isoformat() == parts[1]
        except ValueError:
            pass
    return False


def _safe_parts(name):
    parts = name.split("/")
    if "\\" in name or any(p in ("", ".", "..") or ":" in p for p in parts):
        raise ValueError("附件路径越界")
    return parts


def _members(zipped):
    seen = set()
    for info in sorted(zipped.infolist(), key=lambda x: x.filename):
        if info.orig_filename != info.filename or stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError("附件含有非法路径或符号链接")
        _safe_parts(info.filename.removesuffix("/"))
        if info.filename in seen:
            raise ValueError("附件含有重名成员")
        seen.add(info.filename)
        if not info.is_dir():
            yield info


def folder(artifact):
    name = artifact["name"]
    if len(_safe_parts(name)) != 1 or any(ord(c) < 32 for c in name):
        raise ValueError("附件名无效")
    return f"{int(artifact['id'])}-{name}"


def collect(path, root, artifact, known):
    """Read one archive at a time. Never let a ZIP choose an extraction root."""
    prefix = root / folder(artifact)
    files = []
    with ZipFile(path) as zipped:
        for info in _members(zipped):
            name = info.filename
            if artifact["kind"] in COLLECTIONS and not (
                is_original(name) or "publication-recovery" in name.split("/")[:-1]
            ):
                continue
            target = prefix / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(info) as incoming, target.open("xb") as output:
                shutil.copyfileobj(incoming, output, 1024 * 1024)
            with target.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            skipped = digest in known
            if skipped:
                target.unlink()
            files.append(
                dict(path=name, size=info.file_size, sha256=digest, part=None if skipped else 1)
            )
    return files


def _paths(artifacts):
    for artifact in artifacts:
        for item in artifact["files"]:
            yield folder(artifact) + "/" + item["path"], item


class _Stage:
    """Let publish_raw write the real bytes, with no upload until every part fits."""

    @staticmethod
    def upload(tag, path):
        return descriptor(tag, path)


def run_id(day, part):
    return f"originals-{day:%Y%m%d}" + (f"-p{part}" if part > 1 else "")


def packages(day, artifacts, root, out, tag):
    """Split by actual ZIP size, including the complete identical index in every part."""
    paths = dict(_paths(artifacts))
    groups = [[name for name, item in paths.items() if item["part"] is not None]]
    index = dict(date=day.isoformat(), artifacts=artifacts)
    while True:
        index["parts"] = len(groups)
        for number, group in enumerate(groups, 1):
            for name in group:
                paths[name]["part"] = number
        encoded = json.dumps(index, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        assets = []
        for number, group in enumerate(groups, 1):
            with TemporaryDirectory(dir=root.parent) as directory:
                staged = Path(directory)
                (staged / "index.json").write_bytes(encoded.encode())
                for name in group:
                    dest = staged / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.link(root / name, dest)
                asset = publish_raw(
                    staged, out, release=_Stage(), tag=tag, run_id=run_id(day, number)
                )
            if asset["size"] > MAX_PACKAGE:
                if len(group) <= 1:
                    raise ValueError("单份原件或索引已超过每日包上限")
                middle = len(group) // 2
                groups[number - 1 : number] = [group[:middle], group[middle:]]
                break
            assets.append(asset)
        else:
            return index, assets


def inspect_zip(path, package_name):
    """Verify every stored member against its source size and hash, not just the ZIP."""
    match = PACKAGE.fullmatch(package_name)
    with ZipFile(path) as zipped:
        contents = {}
        for info in _members(zipped):
            with zipped.open(info) as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            contents[info.filename] = (info.file_size, digest)
        if not match:
            return None, {digest for _, digest in contents.values()}
        number = int(match[2] or 1)
        index = json.loads(zipped.read("index.json"))
        contents.pop("index.json")
        if index["date"] != date.fromisoformat(match[1]).isoformat() or not (
            1 <= number <= index["parts"]
        ):
            raise ValueError("原件包日期或分包编号不符")
        expected = {}
        for name, item in _paths(index["artifacts"]):
            if item["part"] is not None and not 1 <= item["part"] <= index["parts"]:
                raise ValueError("原件索引分包编号无效")
            if item["part"] == number:
                expected[name] = item["size"], item["sha256"]
        if expected != contents:
            raise ValueError("原件包成员、大小或 SHA256 与索引不符")
        return index, {digest for _, digest in contents.values()}
