"""Append-only model/report archives, separate from the portable feed manifest."""

import json
import math
import re
import shutil
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest
from zucai.forecast_kickoff import check_attachment_kickoffs, validate_kickoffs
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model
from zucai.report.render import _timestamp, _validate_batch, load_batch
from zucai.sources.base import _atomic_write

MANIFEST = "forecast_manifest.json"
LATEST = "models/latest.json"
REPORT_FILES = ("forecast.json", "report.md", "report.csv", "manifest.json")
DIXON_COLES_REASONS = {
    "dixon_coles_failed",
    "dixon_coles_timeout",
    "dixon_coles_publication_failed",
}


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
    formal = frozen_formal_model(run).name
    if (
        (formal == DIXON_COLES and not run["leagues"])
        or (formal == GOAL_PRICING and run["leagues"])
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
        elif formal == GOAL_PRICING:
            raise ValueError("进球定价正式预测缺少同批附件")
        if "dixon_coles_path" in forecast:
            if formal != GOAL_PRICING or forecast["dixon_coles_path"] != (
                f"{directory}/dixon_coles.json"
            ):
                raise ValueError("旧模型后台附件路径或正式模型不符")
            files.add(forecast["dixon_coles_path"])
        if "goal_pricing_previous_path" in forecast:
            if (
                not run.get("previous_model_version")
                or forecast["goal_pricing_previous_path"]
                != f"{directory}/goal_pricing_previous.json"
            ):
                raise ValueError("上一任模型附件路径或版本不符")
            files.add(forecast["goal_pricing_previous_path"])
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


def _validate_formal_goal(document, batch, run):
    from zucai.predict.goal_pricing.daily import validate_attachment

    validate_kickoffs(batch)
    validate_attachment(document, batch, run["run_id"])
    version = run.get("formal_model_version")
    selected = document.get("absence_variant") if version != "t142-v1" else document
    models = batch["models"]
    if (
        document["status"] != "complete"
        or not isinstance(selected, dict)
        or selected.get("status") != "complete"
        or selected.get("model_version") != version
        or document["database_sha256"] != run["database_sha256"]
        or len(models) != 1
        or models[0].get("model_name") != GOAL_PRICING
        or models[0].get("model_version") != version
        or models[0].get("training_games") != document["training_matches"]
        or models[0].get("training_database_sha256") != document["database_sha256"]
        or models[0].get("params_sha256") != document["params_sha256"]
        or models[0].get("technical_manifest_sha256") != document.get("technical_manifest_sha256")
        or models[0].get("technical_training_matches") != document.get("technical_training_matches")
        or models[0].get("people_manifest_sha256") != document.get("people_manifest_sha256")
        or (
            "metric_profile" in batch
            and batch["metric_profile"]
            != (document.get("version_parameters") or {}).get("metric_profile")
        )
    ):
        raise ValueError("进球定价正式模型版本、状态或数据快照与附件不符")
    evidence = {row["match_id"]: row for row in selected["predictions"]}
    for prediction in batch["predictions"]:
        source = evidence[prediction["match_id"]]
        if (
            source["status"]
            != ("predicted" if prediction["status"] == "predicted" else "unavailable")
            or prediction.get("reason_code") != source["reason_code"]
            or prediction.get("model_training_matches") != source["training_matches"]
        ):
            raise ValueError("进球定价正式预测状态与附件不符")
        if prediction["status"] == "predicted" and (
            prediction.get("model_name") != GOAL_PRICING
            or prediction.get("model_version") != version
            or prediction["team_strengths"].get("home_expected_goals")
            != source["expected_home_goals"]
            or prediction["team_strengths"].get("away_expected_goals")
            != source["expected_away_goals"]
            or prediction["model_probabilities"] != source["probabilities"]["had"]
            or prediction["score_matrix"] != source["score_matrix"]
            or (prediction.get("half_full_time") or {}).get("probabilities")
            != source["probabilities"]["hafu"]
            or (version != "t142-v1" and prediction.get("absences") != source.get("absences"))
            or prediction.get("t164_inputs") != source.get("t164_inputs")
            or prediction.get("t170_inputs") != source.get("t170_inputs")
        ):
            raise ValueError("进球定价正式预测概率与附件不符")


def validate_dixon_coles(document, batch, run_id, *, allow_unknown_odds_time=False):
    """Check the frozen old model envelope and its normal forecast row contract."""
    from zucai.absences import batch_match_ids

    fields = {
        "schema_version",
        "run_id",
        "batch_id",
        "as_of_utc",
        "generated_utc",
        "status",
        "reason_code",
        "models",
        "predictions",
    }
    if not isinstance(document, dict) or document.keys() - {"train_predict_seconds"} != fields:
        raise ValueError("旧模型后台附件结构无效")
    timing = document.get("train_predict_seconds")
    if (
        type(document["schema_version"]) is not int
        or document["schema_version"] != 1
        or document["run_id"] != run_id
        or document["batch_id"] != batch["batch_id"]
        or _timestamp(document["as_of_utc"]) != _timestamp(batch["as_of_utc"])
        or _timestamp(document["generated_utc"]) < _timestamp(batch["generated_utc"])
        or (
            timing is not None
            and (type(timing) not in (int, float) or not math.isfinite(timing) or timing < 0)
        )
        or not isinstance(document["models"], list)
        or not isinstance(document["predictions"], list)
    ):
        raise ValueError("旧模型后台附件时间、批次或模型字段无效")
    if document["status"] == "unavailable":
        if (
            document["reason_code"] not in DIXON_COLES_REASONS
            or document["models"]
            or document["predictions"]
        ):
            raise ValueError("旧模型后台未生成时只允许原因，无模型或预测行")
        return document
    if document["status"] != "complete" or document["reason_code"] is not None:
        raise ValueError("旧模型后台附件状态或原因无效")
    legacy = {
        "schema_version": 2,
        "batch_id": document["batch_id"],
        "as_of_utc": document["as_of_utc"],
        "generated_utc": document["generated_utc"],
        "mode": batch["mode"],
        "probability_type": "P2",
        "validation_status": "league_gated",
        "bet_allowed": False,
        "input": batch["input"],
        "models": document["models"],
        "predictions": document["predictions"],
    }
    _validate_batch(legacy, allow_unknown_odds_time=allow_unknown_odds_time)
    check_attachment_kickoffs(batch, legacy["predictions"], dixon=True)
    ids = [row["match_id"] for row in legacy["predictions"]]
    if (
        len(ids) != len(set(ids))
        or set(ids) != batch_match_ids(batch)
        or any(model["model_name"] != DIXON_COLES for model in legacy["models"])
        or any(row.get("model_name") not in (None, DIXON_COLES) for row in legacy["predictions"])
    ):
        raise ValueError("旧模型后台附件的模型或比赛范围与批次不符")
    return document


def _check_dixon_publication_order(document, entry):
    if not entry.get("published_utc") or _timestamp(document["generated_utc"]) < _timestamp(
        entry["published_utc"]
    ):
        raise ValueError("旧模型后台附件不得早于正式预测发布回执")


def validate_previous_goal(document, batch, run_id):
    from zucai.predict.goal_pricing.daily import validate_attachment

    validate_attachment(document, batch, run_id)
    expected = batch.get("previous_model_version")
    selected = document if expected == "t142-v1" else document.get("absence_variant") or document
    if not expected or selected.get("model_version") != expected:
        raise ValueError("上一任模型附件与冻结的上一任版本不符")
    return document


def validate_forecast_manifest(manifest):
    """Validate the complete frozen layout without reading historical model bodies."""
    try:
        if manifest["version"] != 1 or manifest["algorithm"] != "sha256":
            raise ValueError("不支持的预测清单版本")
        expected = {LATEST}
        for run_id, run in manifest["runs"].items():
            expected.update(_run_files(run_id, run))
        if set(manifest["files"]) != expected:
            raise ValueError("预测清单文件列表不完整或有额外路径")
        if any(
            not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None
            for value in manifest["files"].values()
        ):
            raise ValueError("预测清单 SHA256 无效")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("预测清单结构不完整") from exc
    return manifest


def _verify_file(root, name, expected):
    path = _path(Path(root), name)
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"预测归档 SHA256 不符：{name}")


def _latest_model_runs(archive, manifest):
    try:
        known_models = {}
        for run in manifest["runs"].values():
            for league, result in run["leagues"].items():
                if result["status"] == "trained":
                    if manifest["files"][result["model_path"]] != result["sha256"]:
                        raise ValueError("模型元数据 SHA256 不符")
                    known_models[result["model_path"]] = (league, result)
        latest = _read(_path(archive, LATEST))
        runs = set()
        for league, result in latest["models"].items():
            if known_models.get(result["model_path"]) != (league, result):
                raise ValueError("最新模型索引指向未知模型")
            runs.add(result["model_path"].split("/")[1])
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("最新模型索引结构不完整") from exc
    return runs


def latest_model_runs(archive, manifest):
    """Check the live latest pointer and its retained run bytes, without reading old models."""
    from zucai.model_packages import model_file_groups

    archive = Path(archive)
    validate_forecast_manifest(manifest)
    _verify_file(archive, LATEST, manifest["files"][LATEST])
    runs = _latest_model_runs(archive, manifest)
    groups = model_file_groups(manifest)
    for run_id in runs:
        for relative, expected in groups[run_id].items():
            _verify_file(archive, f"models/{run_id}/{relative}", expected)
    return runs


def _verify_run_content(
    archive,
    manifest,
    run,
    *,
    allow_unknown_odds_time=False,
    require_web_facts_receipts=False,
    require_goal_pricing_receipts=False,
    require_dixon_coles_receipts=False,
    require_previous_goal_receipts=False,
    model_directory=None,
    missing_model_files=frozenset(),
):
    formal = frozen_formal_model(run)
    successes = {}
    for league, result in run["leagues"].items():
        if result["status"] == "trained":
            if manifest["files"][result["model_path"]] != result["sha256"]:
                raise ValueError("模型元数据 SHA256 不符")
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
        if frozen_formal_model(batch) != formal:
            raise ValueError("预测批次正式模型与运行清单不符")
        if formal.name == GOAL_PRICING:
            path = forecast["goal_pricing_path"]
            _validate_formal_goal(_read(_path(archive, path)), batch, run)
            if absence_path := forecast.get("absences_path"):
                from zucai.absences import validate_apif_document

                validate_apif_document(_read(_path(archive, absence_path)), batch, run["run_id"])
            if require_goal_pricing_receipts:
                from zucai.forecast_publication import _require_formal_goal_receipts

                _require_formal_goal_receipts(archive, forecast, manifest["files"])
        elif {m["league"]: m["model_version"] for m in batch["models"]} != successes:
            raise ValueError("预测模型与本次训练结果不符")
        if require_web_facts_receipts and "web_facts_path" in forecast:
            from zucai.forecast_publication import _validated_receipt

            path = forecast["web_facts_path"]
            if (
                _validated_receipt(archive, forecast, path, "web_facts_", manifest["files"][path])
                is None
            ):
                raise ValueError(f"联网记录清单缺少有效发布回执：{path}")
        if (
            require_goal_pricing_receipts
            and formal.name != GOAL_PRICING
            and "goal_pricing_path" in forecast
        ):
            from zucai.forecast_publication import _validated_receipt

            path = forecast["goal_pricing_path"]
            if (
                _validated_receipt(
                    archive, forecast, path, "goal_pricing_", manifest["files"][path]
                )
                is None
            ):
                raise ValueError(f"进球定价后台附件缺少有效发布回执：{path}")
        if "dixon_coles_path" in forecast:
            path = forecast["dixon_coles_path"]
            document = _read(_path(archive, path))
            validate_dixon_coles(
                document,
                batch,
                run["run_id"],
                allow_unknown_odds_time=allow_unknown_odds_time,
            )
            _check_dixon_publication_order(document, forecast)
            if require_dixon_coles_receipts:
                from zucai.forecast_publication import _validated_receipt

                if (
                    _validated_receipt(
                        archive, forecast, path, "dixon_coles_", manifest["files"][path]
                    )
                    is None
                ):
                    raise ValueError(f"旧模型后台附件缺少有效发布回执：{path}")
        if "goal_pricing_previous_path" in forecast:
            path = forecast["goal_pricing_previous_path"]
            document = _read(_path(archive, path))
            validate_previous_goal(document, batch, run["run_id"])
            _check_dixon_publication_order(document, forecast)
            if require_previous_goal_receipts:
                from zucai.forecast_publication import _validated_receipt

                if (
                    _validated_receipt(
                        archive,
                        forecast,
                        path,
                        "goal_pricing_previous_",
                        manifest["files"][path],
                    )
                    is None
                ):
                    raise ValueError(f"上一任模型附件缺少有效发布回执：{path}")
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
            model_directory=model_directory,
            missing_model_files=missing_model_files,
        )
    return run


def verify_forecast_run(
    archive,
    manifest,
    run_id,
    *,
    model_directory=None,
    allow_unknown_odds_time=False,
    require_web_facts_receipts=False,
    require_goal_pricing_receipts=False,
    require_dixon_coles_receipts=False,
    require_previous_goal_receipts=False,
):
    """Fully check one run using local models or an extracted package's run directory.

    Reports stay under ``archive``. When supplied, ``model_directory`` contains
    the package members relative to ``models/<run_id>/``. No package index can
    substitute for missing bytes in this full, offline audit.
    """
    archive = Path(archive)
    try:
        if manifest["version"] != 1 or manifest["algorithm"] != "sha256":
            raise ValueError("不支持的预测清单版本")
        run = manifest["runs"][run_id]
        if model_directory is not None and Path(model_directory).is_symlink():
            raise ValueError("模型恢复目录不接受符号链接")
        prefix = f"models/{run_id}/"
        for name in _run_files(run_id, run):
            if model_directory is not None and name.startswith(prefix):
                _verify_file(model_directory, name.removeprefix(prefix), manifest["files"][name])
            else:
                _verify_file(archive, name, manifest["files"][name])
        return _verify_run_content(
            archive,
            manifest,
            run,
            allow_unknown_odds_time=allow_unknown_odds_time,
            require_web_facts_receipts=require_web_facts_receipts,
            require_goal_pricing_receipts=require_goal_pricing_receipts,
            require_dixon_coles_receipts=require_dixon_coles_receipts,
            require_previous_goal_receipts=require_previous_goal_receipts,
            model_directory=model_directory,
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("预测运行清单结构不完整") from exc


def verify_forecasts(
    archive: Path,
    *,
    allow_unknown_odds_time: bool = False,
    require_web_facts_receipts: bool = False,
    require_goal_pricing_receipts: bool = False,
    require_dixon_coles_receipts: bool = False,
    require_previous_goal_receipts: bool = False,
) -> dict | None:
    """Verify local evidence and exact package-index coverage without network requests."""
    from zucai.model_packages import model_file_groups, validate_packages

    archive = Path(archive)
    manifest_path = _path(archive, MANIFEST)
    if not manifest_path.exists():
        if any((archive / name).exists() for name in ("models", "forecasts")):
            raise ValueError("预测归档缺少 forecast_manifest.json")
        return None
    manifest = validate_forecast_manifest(_read(manifest_path))
    try:
        packages = validate_packages(archive, manifest)
        groups = model_file_groups(manifest)
        model_files = {
            f"models/{run_id}/{name}": run_id for run_id, files in groups.items() for name in files
        }
        missing_model_files = set()
        for name, expected in manifest["files"].items():
            path = _path(archive, name)
            if path.exists():
                _verify_file(archive, name, expected)
            elif model_files.get(name) in packages:
                missing_model_files.add(name)
            else:
                raise ValueError(f"预测归档 SHA256 不符：{name}")
        retained = _latest_model_runs(archive, manifest)
        for name in sorted(missing_model_files):
            if model_files[name] in retained:
                raise ValueError(f"最新模型必须保留在数据分支：{name}")
        for run in manifest["runs"].values():
            _verify_run_content(
                archive,
                manifest,
                run,
                allow_unknown_odds_time=allow_unknown_odds_time,
                require_web_facts_receipts=require_web_facts_receipts,
                require_goal_pricing_receipts=require_goal_pricing_receipts,
                require_dixon_coles_receipts=require_dixon_coles_receipts,
                require_previous_goal_receipts=require_previous_goal_receipts,
                missing_model_files=missing_model_files,
            )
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


def attach_dixon_coles(archive: Path, document: dict, run_id: str, day: str) -> dict:
    """Record an independent legacy-model result after official goal pricing was published."""
    return _attach_forecast_file(
        archive, document, run_id, day, "dixon_coles", validate_dixon_coles
    )


def attach_previous_goal(archive: Path, document: dict, run_id: str, day: str) -> dict:
    return _attach_forecast_file(
        archive, document, run_id, day, "goal_pricing_previous", validate_previous_goal
    )


def _attach_forecast_file(archive, document, run_id, day, stem, validate):
    manifest = verify_forecasts(archive)
    run = manifest["runs"][run_id]
    entry = run["forecasts"][day]
    path_field = f"{stem}_path"
    if path_field in entry:
        return run
    if stem in {"dixon_coles", "goal_pricing_previous"}:
        from zucai.forecast_publication import _require_formal_goal_receipts

        if stem == "dixon_coles" and frozen_formal_model(run).name != GOAL_PRICING:
            raise ValueError("旧模型已是正式模型，本批不应另存旧模型后台附件")
        if frozen_formal_model(run).name == GOAL_PRICING:
            _require_formal_goal_receipts(archive, entry, manifest["files"])
        else:
            from zucai.forecast_publication import _validated_receipt

            name = f"{entry['path']}/forecast.json"
            if _validated_receipt(archive, entry, name, "", manifest["files"][name]) is None:
                raise ValueError("上一任模型后台计算需要正式预测发布回执")
    batch = load_batch(_path(archive, f"{entry['path']}/forecast.json"))
    validate(document, batch, run_id)
    if stem in {"dixon_coles", "goal_pricing_previous"}:
        _check_dixon_publication_order(document, entry)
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
        if "dixon_coles_path" in forecast or "goal_pricing_previous_path" in forecast:
            raise ValueError("旧模型后台附件只能在正式预测发布确认后生成")
        forecast["publication_required"] = True
    files = _run_files(run_id, run)
    if old and run_id in old["runs"]:
        raise ValueError(f"run ID 已存在：{run_id}")
    directories = [f["path"] for f in run["forecasts"].values()]
    if run["leagues"]:
        directories.insert(0, f"models/{run_id}")
    for name in directories:
        if _path(archive, name).exists():
            raise ValueError(f"归档目录已存在：{name}")
    for name in files:
        if not _path(stage, name).is_file():
            raise ValueError(f"待归档文件缺失：{name}")
    archive.mkdir(parents=True, exist_ok=True)
    (archive / "models").mkdir(exist_ok=True)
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
