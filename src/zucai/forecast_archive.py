"""Append-only model/report archives, separate from the portable feed manifest."""

import json
import re
import shutil
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest
from zucai.report.render import load_batch
from zucai.sources.base import _atomic_write

MANIFEST = "forecast_manifest.json"
LATEST = "models/latest.json"
REPORT_FILES = ("forecast.json", "report.md", "report.csv", "manifest.json")


def _component(value: str) -> str:
    if not isinstance(value, str) or not value or value in {".", ".."}:
        raise ValueError("无效归档路径")
    if any(c in value for c in "/\\\x00\n\r"):
        raise ValueError("无效归档路径")
    return value


def _path(root: Path, relative: str) -> Path:
    parts = relative.split("/")
    for part in parts:
        _component(part)
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"归档不允许符号链接：{relative}")
    return path


def _read(path: Path) -> dict:
    try:
        result = json.loads(path.read_bytes())
        if not isinstance(result, dict):
            raise ValueError("清单必须是对象")
        return result
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法读取归档 JSON：{path}") from exc


def _write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _run_files(run_id: str, run: dict) -> set[str]:
    from zucai.source_version_archive import source_version_files

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", run_id) or run["run_id"] != run_id:
        raise ValueError("无效 run ID")
    files = set()
    extra = run.get("sfc_extra_dates", [])
    jc_extra = run.get("jc_extra_dates", [])
    dates = sorted(run["forecasts"])
    if (
        not run["leagues"]
        or not isinstance(extra, list)
        or len(dates) < 2
        or not isinstance(jc_extra, list)
        or extra != sorted(set(extra))
        or jc_extra != sorted(set(jc_extra))
        or sorted(extra + jc_extra) != dates[2:]
        or (date.fromisoformat(dates[1]) - date.fromisoformat(dates[0])).days != 1
    ):
        raise ValueError("归档必须包含联赛训练结果和两个北京日")
    for league, result in run["leagues"].items():
        _component(league)
        train_path = f"models/{run_id}/{league}.train.json"
        if result["training_json_path"] != train_path:
            raise ValueError("训练 JSON 路径与 run ID 不符")
        files.add(train_path)
        if result["status"] == "trained":
            model_path = f"models/{run_id}/{league}.pkl"
            if result["model_path"] != model_path:
                raise ValueError("模型路径与 run ID 不符")
            if result["training_database_sha256"] != run["database_sha256"]:
                raise ValueError("模型与本次训练库不符")
            files.add(model_path)
        elif result["status"] != "failed":
            raise ValueError("无效联赛训练状态")
    for day, forecast in run["forecasts"].items():
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("无效北京日")
        directory = f"forecasts/{day}/{run_id}"
        if forecast["path"] != directory:
            raise ValueError("预测目录与北京日 / run ID 不符")
        files.update(f"{directory}/{name}" for name in REPORT_FILES)
        if "experimental_path" in forecast:
            if forecast["experimental_path"] != f"{directory}/experimental.json":
                raise ValueError("实验预测路径与北京日 / run ID 不符")
            files.add(forecast["experimental_path"])
        if "absences_path" in forecast:
            if forecast["absences_path"] != f"{directory}/absences.json":
                raise ValueError("赛前缺阵路径与北京日 / run ID 不符")
            files.add(forecast["absences_path"])
        if "web_facts_path" in forecast:
            if forecast["web_facts_path"] != f"{directory}/web_facts.json":
                raise ValueError("联网记录清单路径与北京日 / run ID 不符")
            files.add(forecast["web_facts_path"])
        if "goal_pricing_path" in forecast:
            if forecast["goal_pricing_path"] != f"{directory}/goal_pricing.json":
                raise ValueError("进球定价后台附件路径与北京日 / run ID 不符")
            files.add(forecast["goal_pricing_path"])
        if "parlay_path" in forecast:
            if forecast["parlay_path"] != f"{directory}/parlay_sd.json":
                raise ValueError("复式预测路径与北京日 / run ID 不符")
            files.add(forecast["parlay_path"])
            versions = forecast.get("parlay_versions", [])
            if not versions or len(versions) != len(set(versions)):
                raise ValueError("复式历史版本清单无效")
            for name in versions:
                if not re.fullmatch(re.escape(directory) + r"/parlay_sd-[0-9a-f]{64}\.json", name):
                    raise ValueError("复式历史版本路径无效")
                files.add(name)
    if "coverage_path" in run:
        coverage = f"forecasts/{dates[0]}/{run_id}/coverage.json"
        if run["coverage_path"] != coverage:
            raise ValueError("覆盖清单路径与预测 run 不符")
        files.add(coverage)
    files.update(source_version_files(run_id, run))
    return files


def verify_forecasts(
    archive: Path,
    *,
    allow_unknown_odds_time: bool = False,
    require_web_facts_receipts: bool = False,
    require_goal_pricing_receipts: bool = False,
) -> dict | None:
    """Verify frozen evidence. Published-archive audits can additionally require receipts."""
    manifest_path = _path(archive, MANIFEST)
    if not manifest_path.exists():
        if any((archive / name).exists() for name in ("models", "forecasts")):
            raise ValueError("预测归档缺少 forecast_manifest.json")
        return None
    manifest = _read(manifest_path)
    try:
        if manifest["version"] != 1 or manifest["algorithm"] != "sha256":
            raise ValueError("不支持的预测清单版本")
        expected = {LATEST}
        for run_id, run in manifest["runs"].items():
            expected.update(_run_files(run_id, run))
        if set(manifest["files"]) != expected:
            raise ValueError("预测清单文件列表不完整或有额外路径")
        for name, sha in manifest["files"].items():
            path = _path(archive, name)
            if not path.is_file() or digest(path) != sha:
                raise ValueError(f"预测归档 SHA256 不符：{name}")
        known_models = {}
        for run in manifest["runs"].values():
            successes = {}
            for league, result in run["leagues"].items():
                if result["status"] == "trained":
                    if manifest["files"][result["model_path"]] != result["sha256"]:
                        raise ValueError("模型元数据 SHA256 不符")
                    known_models[result["model_path"]] = (league, result)
                    successes[league] = result["sha256"]
            for forecast in run["forecasts"].values():
                batch = load_batch(
                    archive / forecast["path"] / "forecast.json",
                    allow_unknown_odds_time=allow_unknown_odds_time,
                )
                if (batch["batch_id"], batch["generated_utc"]) != (
                    forecast["batch_id"],
                    forecast["generated_utc"],
                ):
                    raise ValueError("预测批次与清单不符")
                if {m["league"]: m["model_version"] for m in batch["models"]} != successes:
                    raise ValueError("预测模型与本次训练结果不符")
                if require_web_facts_receipts and "web_facts_path" in forecast:
                    from zucai.forecast_publication import _validated_receipt

                    path = forecast["web_facts_path"]
                    if (
                        _validated_receipt(
                            archive, forecast, path, "web_facts_", manifest["files"][path]
                        )
                        is None
                    ):
                        raise ValueError(f"联网记录清单缺少有效发布回执：{path}")
                if require_goal_pricing_receipts and "goal_pricing_path" in forecast:
                    from zucai.forecast_publication import _validated_receipt

                    path = forecast["goal_pricing_path"]
                    if (
                        _validated_receipt(
                            archive, forecast, path, "goal_pricing_", manifest["files"][path]
                        )
                        is None
                    ):
                        raise ValueError(f"进球定价后台附件缺少有效发布回执：{path}")
            if "coverage_path" in run:
                from zucai.forecast_coverage import read_coverage

                read_coverage(archive, run)
            if "source_versions" in run:
                from zucai.source_version_archive import verify_source_versions

                verify_source_versions(
                    archive,
                    manifest,
                    run,
                    allow_unknown_odds_time=allow_unknown_odds_time,
                )
        latest = _read(archive / LATEST)
        for league, result in latest["models"].items():
            if known_models.get(result["model_path"]) != (league, result):
                raise ValueError("最新模型索引指向未知模型")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("预测清单结构不完整") from exc
    return manifest


def attach_experiments(archive: Path, documents: dict, run_id: str, *, release=None, clock=None):
    """Add independent experiment evidence after production is safely frozen."""
    from zucai.predict.experiments.parallel import raw_json

    manifest = verify_forecasts(archive)
    before = (archive / MANIFEST).read_bytes()
    run = manifest["runs"][run_id]
    created = []
    try:
        for day, doc in documents.items():
            forecast = run["forecasts"][day]
            name = forecast["path"] + "/experimental.json"
            path = _path(archive, name)
            if path.exists() or "experimental_path" in forecast:
                raise ValueError("实验预测已冻结，不允许覆盖")
            with path.open("xb") as stream:
                created.append(path)
                stream.write(raw_json(doc))
            forecast["experimental_path"] = name
            manifest["files"][name] = digest(path)
        for day, doc in documents.items():
            run["forecasts"][day]["experimental_published_utc"] = (
                clock().isoformat() if clock else doc["generated_utc"]
            )
        if release:
            run["experimental_release"] = release
        _write(archive / MANIFEST, manifest)
        verify_forecasts(archive)
    except BaseException:
        (archive / MANIFEST).write_bytes(before)
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return run


def attach_absences(archive: Path, document: dict, run_id: str, day: str) -> dict:
    """Register one optional attachment without changing the parent forecast files."""
    from zucai.absences import validate_apif_document

    return _attach_forecast_file(archive, document, run_id, day, "absences", validate_apif_document)


def attach_web_facts(archive: Path, document: dict, run_id: str, day: str) -> dict:
    """Freeze pointers to the web evidence visible at the batch cutoff."""
    from zucai.absences import validate_web_facts_attachment

    return _attach_forecast_file(
        archive, document, run_id, day, "web_facts", validate_web_facts_attachment
    )


def attach_goal_pricing(archive: Path, document: dict, run_id: str, day: str) -> dict:
    """Freeze the independent goal-pricing output alongside the original batch."""
    from zucai.predict.goal_pricing.daily import validate_attachment

    return _attach_forecast_file(
        archive, document, run_id, day, "goal_pricing", validate_attachment
    )


def _attach_forecast_file(archive, document, run_id, day, stem, validate):
    manifest = verify_forecasts(archive)
    run = manifest["runs"][run_id]
    entry = run["forecasts"][day]
    path_field = f"{stem}_path"
    if path_field in entry:
        return run
    batch = load_batch(_path(archive, f"{entry['path']}/forecast.json"))
    validate(document, batch, run_id)
    name = f"{entry['path']}/{stem}.json"
    path = _path(archive, name)
    index = archive / MANIFEST
    before = index.read_bytes()
    with TemporaryDirectory(prefix=f".{stem}-", dir=path.parent) as temporary:
        staged = Path(temporary) / path.name
        _write(staged, document)
        entry[path_field] = name
        manifest["files"][name] = digest(staged)
        staged_index = Path(temporary) / MANIFEST
        _write(staged_index, manifest)
        path.hardlink_to(staged)  # Publish complete bytes and fail if an attachment already exists.
        try:
            _atomic_write(index, staged_index.read_bytes())
        except BaseException:
            path.unlink()
            if index.read_bytes() != before:
                _atomic_write(index, before)
            raise
    return run


def publish_forecasts(archive: Path, stage: Path, run: dict, *, before_commit=None) -> dict:
    """Copy a new immutable run, then replace indexes; undo only this run on error."""
    old = verify_forecasts(archive)
    run_id = run["run_id"]
    for forecast in run["forecasts"].values():
        forecast["publication_required"] = True
    files = _run_files(run_id, run)
    if old and run_id in old["runs"]:
        raise ValueError(f"run ID 已存在：{run_id}")
    directories = [f"models/{run_id}", *(f["path"] for f in run["forecasts"].values())]
    for name in directories:
        if _path(archive, name).exists():
            raise ValueError(f"归档目录已存在：{name}")
    for name in files:
        if not _path(stage, name).is_file():
            raise ValueError(f"待归档文件缺失：{name}")
    archive.mkdir(parents=True, exist_ok=True)
    latest = _read(archive / LATEST) if old else {"models": {}}
    latest["generated_utc"] = run["generated_utc"]
    latest["models"].update(
        {
            league: result
            for league, result in run["leagues"].items()
            if result["status"] == "trained"
        }
    )
    manifest = {
        "version": 1,
        "algorithm": "sha256",
        "generated_utc": run["generated_utc"],
        "runs": {**(old["runs"] if old else {}), run_id: run},
        "files": dict(old["files"]) if old else {},
    }
    backups = {name: (archive / name).read_bytes() if old else None for name in (LATEST, MANIFEST)}
    created = []
    try:
        for directory in directories:
            destination = archive / directory
            destination.mkdir(parents=True)  # Refuse replacement even if a concurrent writer raced.
            created.append(destination)
            for name in sorted(files):
                if Path(name).parent.as_posix() == directory:
                    shutil.copyfile(stage / name, archive / name)
                    manifest["files"][name] = digest(archive / name)
        with TemporaryDirectory(prefix=".forecast-", dir=archive) as temporary:
            latest_tmp, manifest_tmp = Path(temporary) / "latest.json", Path(temporary) / MANIFEST
            _write(latest_tmp, latest)
            manifest["files"][LATEST] = digest(latest_tmp)
            _write(manifest_tmp, manifest)
            latest_tmp.replace(archive / LATEST)
            manifest_tmp.replace(archive / MANIFEST)
            verify_forecasts(archive)
            if before_commit:
                before_commit()
    except BaseException:
        for name, data in backups.items():
            if data is None:
                (archive / name).unlink(missing_ok=True)
            else:
                (archive / name).write_bytes(data)
        for directory in reversed(created):
            shutil.rmtree(directory)
        # Remove empty parent directories from a failed first publication as well.
        for directory in [
            *(archive / f"forecasts/{d}" for d in run["forecasts"]),
            archive / "forecasts",
            archive / "models",
        ]:
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        raise
    return manifest
