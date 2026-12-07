import json
import os
import shutil
import stat
import zipfile

import pytest

from zucai.model_packages import (
    INDEX,
    download_package,
    load_packages,
    make_package,
    model_file_groups,
    package_name,
    unpack_package,
    upload_package,
    validate_packages,
    write_packages,
)
from zucai.stats_release import descriptor, sha256

RUN = "47512992994-1"
TAG = "models-202612-2"
PACKAGED = {"packaged_at": "2026-12-07T21:22:33Z", "packaged_run": "47513000000-2"}
SOURCES = {
    "英超.pkl": b"frozen model " * 300,
    "英超.train.json": b'{"status":"trained"}',
    "candidate/params.json": b'{"version":1}',
}


class FakeRelease:
    def __init__(self, root):
        self.root = root
        self.root.mkdir()
        self.uploads = []
        self.downloads = []
        self.interrupt = False
        self.corrupt_download = False

    def has_asset(self, tag, name):
        return (self.root / tag / name).exists()

    def upload(self, tag, path):
        self.uploads.append((tag, path.name))
        remote = self.root / tag / path.name
        remote.parent.mkdir(parents=True, exist_ok=True)
        assert not remote.exists()
        shutil.copyfile(path, remote)
        if self.interrupt:
            raise OSError("interrupted after remote accepted the upload")
        return descriptor(tag, remote)

    def download(self, tag, name, destination):
        self.downloads.append((tag, name))
        shutil.copyfile(self.root / tag / name, destination)
        if self.corrupt_download:
            with destination.open("r+b") as output:
                output.truncate(destination.stat().st_size - 25)
        return destination


@pytest.fixture
def frozen(tmp_path):
    archive = tmp_path / "archive"
    run_dir = archive / "models" / RUN
    files = {}
    for name, content in SOURCES.items():
        path = run_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        files[name] = sha256(path)
    (run_dir / "not-listed.txt").write_bytes(b"not part of the manifest")
    manifest = {
        "runs": {RUN: {"run_id": RUN}},
        "files": {
            **{f"models/{RUN}/{name}": digest for name, digest in files.items()},
            "models/latest.json": "0" * 64,
            f"forecasts/2026-12-07/{RUN}/forecast.json": "1" * 64,
        },
    }
    (archive / "forecast_manifest.json").write_text(json.dumps(manifest))
    return archive, manifest, files


def package_receipt(path, files, *, run=RUN):
    return {
        **descriptor(TAG, path),
        "run_id": run,
        "files": files,
        "packaged_at_utc": PACKAGED["packaged_at"],
        "packaged_run": PACKAGED["packaged_run"],
    }


def test_models_zip_is_reproducible_and_round_trips(tmp_path, frozen):
    archive, manifest, files = frozen
    assert model_file_groups(manifest) == {RUN: files}
    original_manifest = (archive / "forecast_manifest.json").read_bytes()

    first = make_package(archive, RUN, files, tmp_path / "first.zip")
    for name in SOURCES:
        path = archive / "models" / RUN / name
        path.chmod(0o600)
        os.utime(path, (1_700_000_000, 1_700_000_000))
    second = make_package(archive, RUN, dict(reversed(files.items())), tmp_path / "second.zip")
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(second) as package:
        assert package.namelist() == sorted(files)
        assert {info.date_time for info in package.infolist()} == {(1980, 1, 1, 0, 0, 0)}
        assert {info.external_attr >> 16 for info in package.infolist()} == {stat.S_IFREG | 0o644}
        assert {info.filename: package.read(info) for info in package.infolist()} == SOURCES

    release = FakeRelease(tmp_path / "release")
    entry = upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert entry["sha256"] == sha256(first)
    assert release.uploads == release.downloads == [(TAG, package_name(RUN))]
    assert load_packages(archive) == {}
    write_packages(archive, {RUN: entry})
    assert validate_packages(archive, manifest) == {RUN: entry}
    verified = download_package(entry, release, tmp_path / "download")
    restored = tmp_path / "restored" / RUN
    unpack_package(entry, verified, restored)
    unpack_package(entry, verified, restored)
    assert {
        path.relative_to(restored).as_posix() for path in restored.rglob("*") if path.is_file()
    } == set(files)
    assert {name: (restored / name).read_bytes() for name in files} == SOURCES
    assert (archive / "forecast_manifest.json").read_bytes() == original_manifest


def test_models_zip_may_reuse_other_encoding_but_not_other_contents(tmp_path, frozen):
    archive, _, files = frozen
    release = FakeRelease(tmp_path / "release")
    remote = release.root / TAG / package_name(RUN)
    remote.parent.mkdir()
    with zipfile.ZipFile(remote, "w", compression=zipfile.ZIP_STORED) as package:
        for name, content in SOURCES.items():
            package.writestr(name, content)
    previous = remote.read_bytes()

    entry = upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert entry == package_receipt(remote, files)
    assert release.uploads == []
    assert release.downloads == [(TAG, remote.name)]
    assert remote.read_bytes() == previous

    with zipfile.ZipFile(remote, "w") as package:
        for name, content in SOURCES.items():
            package.writestr(name, b"changed" if name.endswith(".pkl") else content)
    changed = remote.read_bytes()
    with pytest.raises(ValueError, match="模型 ZIP 文件 SHA256 不符"):
        upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert remote.read_bytes() == changed
    assert release.uploads == []


def test_models_zip_retry_after_interrupted_upload_and_after_failed_verification(tmp_path, frozen):
    archive, manifest, files = frozen
    release = FakeRelease(tmp_path / "release")
    release.interrupt = True

    with pytest.raises(OSError, match="interrupted"):
        upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert not (archive / INDEX).exists()
    release.interrupt = False
    release.corrupt_download = True
    with pytest.raises(ValueError, match="模型 ZIP"):
        upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert not (archive / INDEX).exists()

    release.corrupt_download = False
    entry = upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    write_packages(archive, {RUN: entry})
    assert release.uploads == [(TAG, package_name(RUN))]
    assert validate_packages(archive, manifest) == {RUN: entry}
    assert {name: (archive / "models" / RUN / name).read_bytes() for name in files} == SOURCES


def test_models_zip_fresh_upload_requires_verified_download(tmp_path, frozen):
    archive, _, files = frozen
    release = FakeRelease(tmp_path / "release")
    release.corrupt_download = True
    with pytest.raises(ValueError, match="下载大小或 SHA256 与上传回执不符"):
        upload_package(archive, release, TAG, RUN, files, tmp_path / "upload", **PACKAGED)
    assert release.uploads == release.downloads == [(TAG, package_name(RUN))]
    assert load_packages(archive) == {}


@pytest.mark.parametrize(
    "rewrite", ["wrong-size", "wrong-sha", "extra", "missing", "symlink", "traversal"]
)
def test_models_zip_rejects_envelope_or_member_mismatches(tmp_path, frozen, rewrite):
    archive, _, files = frozen
    release = FakeRelease(tmp_path / "release")
    remote = release.root / TAG / package_name(RUN)
    remote.parent.mkdir()
    make_package(archive, RUN, files, remote)
    entry = package_receipt(remote, files)
    if rewrite == "wrong-size":
        entry["size"] += 1
    elif rewrite == "wrong-sha":
        entry["sha256"] = "0" * 64
    else:
        names = dict(SOURCES)
        if rewrite == "extra":
            names["additional.txt"] = b"extra"
        if rewrite == "missing":
            names.pop("英超.pkl")
        if rewrite == "traversal":
            names["../escape"] = names.pop("英超.pkl")
        with zipfile.ZipFile(remote, "w") as package:
            for name, content in names.items():
                if rewrite == "symlink" and name == "英超.pkl":
                    member = zipfile.ZipInfo(name)
                    member.create_system = 3
                    member.external_attr = (stat.S_IFLNK | 0o777) << 16
                    package.writestr(member, content)
                else:
                    package.writestr(name, content)
        entry = package_receipt(remote, files)

    with pytest.raises(ValueError, match="模型包大小或 SHA256|模型 ZIP"):
        download_package(entry, release, tmp_path / "download")
    with pytest.raises(ValueError, match="模型包大小或 SHA256|模型 ZIP"):
        unpack_package(entry, remote, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert not (tmp_path / "escape").exists()
    assert not (tmp_path / "download" / remote.name).exists()


def test_models_index_is_append_only_and_matches_the_forecast_manifest(tmp_path, frozen):
    archive, manifest, files = frozen
    path = make_package(archive, RUN, files, tmp_path / package_name(RUN))
    entry = package_receipt(path, files)
    write_packages(archive, {RUN: entry})
    previous = (archive / INDEX).read_bytes()
    write_packages(archive, {RUN: entry})
    assert (archive / INDEX).read_bytes() == previous

    with pytest.raises(ValueError, match="只允许追加"):
        write_packages(archive, {})
    with pytest.raises(ValueError, match="只允许追加"):
        write_packages(archive, {RUN: {**entry, "size": 1}})
    assert (archive / INDEX).read_bytes() == previous

    next_run = "47512992994-2"
    next_entry = {**entry, "run_id": next_run, "name": package_name(next_run)}
    write_packages(archive, {RUN: entry, next_run: next_entry})
    assert load_packages(archive) == {RUN: entry, next_run: next_entry}
    with pytest.raises(ValueError, match="与预测清单不符"):
        validate_packages(archive, manifest)


@pytest.mark.parametrize("alteration", ["missing", "digest", "extra"])
def test_models_index_rejects_changes_to_any_frozen_model_file(tmp_path, frozen, alteration):
    archive, manifest, files = frozen
    path = make_package(archive, RUN, files, tmp_path / package_name(RUN))
    write_packages(archive, {RUN: package_receipt(path, files)})
    name = f"models/{RUN}/英超.pkl"
    if alteration == "missing":
        manifest["files"].pop(name)
    elif alteration == "digest":
        manifest["files"][name] = "0" * 64
    else:
        manifest["files"][f"models/{RUN}/extra.json"] = "0" * 64
    with pytest.raises(ValueError, match="与预测清单不符"):
        validate_packages(archive, manifest)


def test_models_package_rejects_unsafe_or_changed_source_files(tmp_path, frozen):
    archive, _, files = frozen
    target = tmp_path / package_name(RUN)
    for name in ("../outside", ".. /outside", "C:/outside", "aux.txt"):
        with pytest.raises(ValueError, match="相对路径无效"):
            make_package(archive, RUN, {name: "0" * 64}, target)
    with pytest.raises(ValueError, match="文件名无效"):
        make_package(archive, "../../run", files, target)

    source = archive / "models" / RUN / "英超.pkl"
    source.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="原件 SHA256 不符"):
        make_package(archive, RUN, files, target)
    source.unlink()
    source.symlink_to("/dev/null")
    with pytest.raises(ValueError, match="不允许符号链接"):
        make_package(archive, RUN, files, target)
    assert not target.exists()


def test_models_restore_preserves_local_frozen_files_on_conflict(tmp_path, frozen):
    archive, _, files = frozen
    path = make_package(archive, RUN, files, tmp_path / package_name(RUN))
    destination = tmp_path / "restored"
    destination.mkdir()
    local = destination / "英超.pkl"
    local.write_bytes(b"frozen but different version")
    entry = package_receipt(path, files)
    with pytest.raises(ValueError, match="与现有文件冲突"):
        unpack_package(entry, path, destination)
    assert list(destination.iterdir()) == [local]
    assert local.read_bytes() == b"frozen but different version"

    local.write_bytes(SOURCES["英超.pkl"])
    unpack_package(entry, path, destination)
    assert {name: (destination / name).read_bytes() for name in files} == SOURCES
