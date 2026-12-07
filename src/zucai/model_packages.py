"""Immutable ZIP copies of frozen model files with a separate package index."""

import hashlib
import json
import os
import re
import stat
import zipfile
import zlib
from datetime import timedelta
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

from zucai.report.render import _timestamp
from zucai.sources.base import _atomic_write
from zucai.stats_release import descriptor, sha256, upload_verified, validate_name, validate_tag

INDEX = "models/packages.json"
_ENTRY_FIELDS = {
    "run_id",
    "tag",
    "name",
    "size",
    "sha256",
    "files",
    "packaged_at_utc",
    "packaged_run",
}
_BLOCK_SIZE = 1024 * 1024


def _relative_parts(relative):
    if not isinstance(relative, str):
        raise ValueError("模型包路径必须是字符串")
    parts = relative.split("/")
    if any(
        not part
        or part.endswith((".", " "))
        or re.search(r'[\\\x00-\x1f\x7f<>:"|?*]', part)
        or PureWindowsPath(part).is_reserved()
        for part in parts
    ):
        raise ValueError(f"模型包相对路径无效：{relative!r}")
    return parts


def _path(root, relative):
    path = root
    for part in _relative_parts(relative):
        if path.exists() and not path.is_dir():
            raise ValueError(f"模型包路径的父目录无效：{relative}")
        path /= part
        if path.is_symlink():
            raise ValueError(f"模型包路径不允许符号链接：{relative}")
    return path


def _check_hash(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("模型包 SHA256 无效")


def _check_files(files):
    if not isinstance(files, dict) or not files:
        raise ValueError("模型包文件清单为空或无效")
    for name, digest in files.items():
        parts = _relative_parts(name)
        if any("/".join(parts[:i]) in files for i in range(1, len(parts))):
            raise ValueError(f"模型包路径同时作为文件和目录：{name}")
        _check_hash(digest)


def _check_provenance(packaged_at, packaged_run):
    if _timestamp(packaged_at).utcoffset() != timedelta(0):
        raise ValueError("模型包打包时间必须是 UTC")
    validate_name(packaged_run)


def _check_tag(tag):
    validate_tag(tag)
    if not tag.startswith("models-"):
        raise ValueError("模型包附件库 tag 无效")


def package_name(run):
    validate_name(run)
    return f"models-{run}.zip"


def _check_entry(run, entry):
    if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS or entry["run_id"] != run:
        raise ValueError(f"模型包索引运行号或字段无效：{run!r}")
    if entry["name"] != package_name(run):
        raise ValueError(f"模型包文件名与运行号不符：{run}")
    _check_tag(entry["tag"])
    if type(entry["size"]) is not int or entry["size"] < 1:
        raise ValueError(f"模型包大小无效：{run}")
    _check_hash(entry["sha256"])
    _check_files(entry["files"])
    _check_provenance(entry["packaged_at_utc"], entry["packaged_run"])


def model_file_groups(manifest):
    """Return the original file digests by run, excluding the live latest pointer."""
    groups = {}
    for name, digest in manifest["files"].items():
        if name == "models/latest.json" or not name.startswith("models/"):
            continue
        parts = _relative_parts(name)
        if len(parts) < 3 or parts[1] not in manifest["runs"]:
            raise ValueError(f"模型文件与预测运行号不符：{name}")
        run = parts[1]
        validate_name(run)
        groups.setdefault(run, {})["/".join(parts[2:])] = digest
    for files in groups.values():
        _check_files(files)
    return groups


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"模型包索引有重复键：{key!r}")
        result[key] = value
    return result


def load_packages(archive):
    path = _path(Path(archive), INDEX)
    if not path.exists():
        return {}
    try:
        index = json.loads(path.read_bytes(), object_pairs_hook=_unique_keys)
        if (
            not isinstance(index, dict)
            or set(index) != {"version", "packages"}
            or type(index["version"]) is not int
            or index["version"] != 1
            or not isinstance(index["packages"], dict)
        ):
            raise ValueError("不支持的模型包索引格式")
        packages = index["packages"]
        for run, entry in packages.items():
            _check_entry(run, entry)
        return packages
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法读取模型包索引：{path}，{exc}") from exc


def write_packages(archive, packages):
    """Atomically append entries while preserving every previous receipt."""
    archive = Path(archive)
    previous = load_packages(archive)
    if any(packages.get(run) != entry for run, entry in previous.items()):
        raise ValueError("模型包索引只允许追加，禁止更改或删除已有记录")
    for run, entry in packages.items():
        _check_entry(run, entry)
    if packages != previous:
        path = _path(archive, INDEX)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"version": 1, "packages": packages}, ensure_ascii=False, indent=2)
        _atomic_write(path, (data + "\n").encode())


def validate_packages(archive, manifest):
    """Check local receipts against the exact, unchanged forecast manifest."""
    packages = load_packages(archive)
    if packages:
        groups = model_file_groups(manifest)
        for run, entry in packages.items():
            if entry["files"] != groups.get(run):
                raise ValueError(f"模型包索引的文件列表或 SHA256 与预测清单不符：{run}")
    return packages


def _copy_and_hash(source, destination=None):
    digest = hashlib.sha256()
    while block := source.read(_BLOCK_SIZE):
        digest.update(block)
        if destination is not None:
            destination.write(block)
    return digest.hexdigest()


def make_package(archive, run, files, target):
    """Build a byte-reproducible ZIP from the manifest's local model files."""
    package_name(run)
    _check_files(files)
    root = _path(Path(archive), f"models/{run}")
    target = Path(target)
    if target.is_symlink() or target.resolve().is_relative_to(root.resolve()):
        raise ValueError("模型包输出路径无效")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="model-package-", dir=target.parent) as directory:
        temporary = Path(directory) / "package.zip"
        with zipfile.ZipFile(temporary, "w") as output:
            for name, digest in sorted(files.items()):
                source = _path(root, name)
                if not source.is_file():
                    raise ValueError(f"模型原件缺失：{run}/{name}")
                member = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                member.compress_type = zipfile.ZIP_DEFLATED
                member.create_system = 3
                member.external_attr = (stat.S_IFREG | 0o644) << 16
                member.file_size = source.stat().st_size
                with source.open("rb") as incoming, output.open(member, "w") as outgoing:
                    if _copy_and_hash(incoming, outgoing) != digest:
                        raise ValueError(f"模型原件 SHA256 不符：{run}/{name}")
        temporary.replace(target)
    return target


def _read_zip(zip_path, files, stage=None):
    try:
        with zipfile.ZipFile(zip_path) as package:
            members = package.infolist()
            if len(members) != len(files) or {item.filename for item in members} != set(files):
                raise ValueError("模型 ZIP 文件列表与预测清单不符")
            for member in members:
                name = member.filename
                mode = stat.S_IFMT(member.external_attr >> 16)
                if (
                    member.orig_filename != name
                    or member.is_dir()
                    or member.external_attr & 0x10
                    or (member.create_system == 3 and mode not in (0, stat.S_IFREG))
                ):
                    raise ValueError(f"模型 ZIP 只允许普通文件：{name}")
                with package.open(member) as incoming:
                    if stage is None:
                        digest = _copy_and_hash(incoming)
                    else:
                        path = _path(stage, name)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with path.open("xb") as outgoing:
                            digest = _copy_and_hash(incoming, outgoing)
                if digest != files[name]:
                    raise ValueError(f"模型 ZIP 文件 SHA256 不符：{name}")
    except (zipfile.BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
        raise ValueError(f"模型 ZIP 无法读取：{zip_path}") from exc


def _verify_zip_descriptor(entry, zip_path):
    _check_entry(entry["run_id"], entry)
    if not zip_path.is_file() or zip_path.is_symlink():
        raise ValueError(f"模型包下载文件缺失或无效：{entry['name']}")
    if zip_path.stat().st_size != entry["size"] or sha256(zip_path) != entry["sha256"]:
        raise ValueError(f"模型包大小或 SHA256 不符：{entry['name']}")


def download_package(entry, release, workspace):
    """Download a listed package and verify both the ZIP and every member."""
    _check_entry(entry["run_id"], entry)
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    target = _path(workspace, entry["name"])
    with TemporaryDirectory(prefix="model-download-", dir=workspace) as directory:
        path = Path(release.download(entry["tag"], entry["name"], Path(directory) / entry["name"]))
        _verify_zip_descriptor(entry, path)
        _read_zip(path, entry["files"])
        path.replace(target)
    return target


def upload_package(archive, release, tag, run, files, workspace, *, packaged_at, packaged_run):
    """Return a durable receipt only after a successful download and validation."""
    _check_tag(tag)
    name = package_name(run)
    _check_files(files)
    _check_provenance(packaged_at, packaged_run)
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="model-upload-", dir=workspace) as directory:
        directory = Path(directory)
        saved = None
        if not release.has_asset(tag, name):
            local = make_package(archive, run, files, directory / "local" / name)
            saved = upload_verified(release, tag, local)
        downloaded = Path(release.download(tag, name, directory / name))
        if downloaded.is_symlink() or not downloaded.is_file():
            raise ValueError(f"模型包下载文件缺失或无效：{name}")
        remote = descriptor(tag, downloaded)
        if saved is not None and remote != saved:
            raise ValueError(f"模型包下载大小或 SHA256 与上传回执不符：{name}")
        _read_zip(downloaded, files)
    entry = {
        **remote,
        "run_id": run,
        "files": dict(sorted(files.items())),
        "packaged_at_utc": packaged_at,
        "packaged_run": packaged_run,
    }
    _check_entry(run, entry)
    return entry


def unpack_package(entry, zip_path, destination):
    """Verify before restoring, preserving existing frozen bytes."""
    zip_path, destination = Path(zip_path), Path(destination)
    _verify_zip_descriptor(entry, zip_path)
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise ValueError(f"模型恢复目录无效：{destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="model-unpack-", dir=destination.parent) as directory:
        stage = Path(directory) / "run"
        _read_zip(zip_path, entry["files"], stage)
        if not destination.exists():
            stage.rename(destination)
            return
        missing = []
        for name, digest in entry["files"].items():
            target = _path(destination, name)
            if target.exists():
                if not target.is_file() or sha256(target) != digest:
                    raise ValueError(f"模型恢复与现有文件冲突：{name}")
            else:
                missing.append((stage / name, target))
        for source, target in missing:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(source, target)
