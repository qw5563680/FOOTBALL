"""Immutable, database-independent exports of a versioned prediction batch."""

import csv
import hashlib
import html
import io
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from zucai.forecast_kickoff import validate_kickoffs
from zucai.market_blend import MODEL_NAME as BLEND_MODEL_NAME
from zucai.market_blend import validate_frozen_blend
from zucai.predict.base import allows_fixture_source, model_sources, report_fixture_sources
from zucai.predict.goal_pricing import MODEL_NAME as GOAL_PRICING_MODEL
from zucai.predict.hafu_share import HAFU_LABELS, HAFU_SELECTIONS, HAFU_TIER_LABELS
from zucai.predict.model_definitions import (
    FROZEN_DEFINITION_FIELDS,
    T63_LEAGUES,
    legacy_definition_compatible,
    validate_definition_metadata,
)
from zucai.predict.pooled import model_targets
from zucai.prediction_disclosure import (
    prior_disclosure,
    prior_export_label,
    prior_footnote,
    prior_label,
    uses_unknown_team_prior,
)

BEIJING = timezone(timedelta(hours=8))
EXPORT_FILES = ("forecast.json", "report.md", "report.csv")
OUTCOMES = ("h", "d", "a")


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("时间必须为带时区的 ISO8601 字符串")
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("时间必须为带时区的 ISO8601 字符串") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("时间必须包含时区")
    return result


def _text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 必须是非空字符串")


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _triplet(value: object, field: str, *, probabilities: bool = False) -> None:
    if not isinstance(value, dict) or set(value) != set(OUTCOMES):
        raise ValueError(f"{field} 必须包含 h/d/a")
    if not all(_number(value[key]) for key in OUTCOMES):
        raise ValueError(f"{field} 必须是有限数值")
    if probabilities and (
        any(not 0 <= value[key] <= 1 for key in OUTCOMES)
        or not math.isclose(sum(value.values()), 1.0, abs_tol=1e-6)
    ):
        raise ValueError(f"{field} 概率必须在 [0,1] 且合计为 1")


def _has_definition(row):
    return any(key in row for key in FROZEN_DEFINITION_FIELDS)


def _validate_backup_fixture(row, as_of):
    if "jc_backup" not in row:
        return
    evidence = row["jc_backup"]
    if (
        not isinstance(evidence, dict)
        or row.get("source") != "jc"
        or not re.fullmatch(r"jc:[0-9]+", row["match_id"])
        or evidence.get("url") != "https://trade.500.com/jczq/"
        or not re.fullmatch(r"[a-f0-9]{64}", str(evidence.get("raw_sha256")))
        or _timestamp(evidence.get("observed_utc")) > _timestamp(as_of)
        or _timestamp(evidence.get("observed_utc")) >= _timestamp(row.get("kickoff_utc"))
        or _timestamp(evidence.get("kickoff_utc")) != _timestamp(row.get("kickoff_utc"))
        or evidence.get("jc_num") != row.get("jc_num")
        or any(row.get(key) is not None for key in ("market", "market_reference", "ev"))
    ):
        raise ValueError("竞彩备用赛程冻结证据无效或含市场报价")
    _text(row.get("market_missing_reason"), "竞彩备用赛程缺少市场报价原因")


def _validate_frozen_definition(row):
    if not all(key in row for key in FROZEN_DEFINITION_FIELDS):
        raise ValueError("冻结模型定义及纸面资格标记必须完整")
    validate_definition_metadata(row)
    if type(row["paper_eligible"]) is not bool:
        raise ValueError("纸面资格必须为布尔值")
    definition = row["model_definition"]
    if definition["league"] in T63_LEAGUES:
        ready = row.get("p2_ready")
        if (
            type(ready) is not bool
            or row.get("p2_label") != ("可用（旧规，考核中）" if ready else "实验")
            or row["paper_eligible"] is not ready
            or (row["source_variant"] != "legacy" and ready)
            or (ready and not legacy_definition_compatible(row))
        ):
            raise ValueError("T63 扩展来源必须为实验且不可进入纸面账户")


def _validate_prediction_definition(prediction, models, *, definition_schema=None):
    sfc_only = prediction.get("sfc_only") is True
    matching = [
        model
        for model in models
        if model["model_version"] == prediction.get("model_version")
        and prediction.get("league") in model_targets(model)
        and (
            prediction.get("status") == "excluded"
            or allows_fixture_source(model, prediction.get("source"), sfc_only=sfc_only)
        )
    ]
    compatible = [
        model
        for model in models
        if prediction.get("league") in model_targets(model)
        and report_fixture_sources(model, sfc_only=sfc_only)
    ]
    if "definition_unavailable_reason" in prediction:
        _text(prediction["definition_unavailable_reason"], "模型定义缺失原因")
        if (
            compatible
            or prediction.get("status") != "excluded"
            or prediction.get("paper_eligible") is not False
            or prediction.get("model_version") is not None
            or prediction.get("expected_definition") is not None
            or any(key in prediction for key in FROZEN_DEFINITION_FIELDS[:-1])
        ):
            raise ValueError("缺少模型定义只能明确排除且不可用于纸面账户")
        return
    if "expected_definition" in prediction:
        _validate_frozen_definition(prediction)
        if (
            prediction["expected_definition"] is not True
            or compatible
            or prediction.get("status") != "excluded"
            or "model_version" not in prediction
            or prediction["model_version"] is not None
            or prediction.get("paper_eligible") is not False
            or prediction.get("p2_ready") is not False
            or prediction.get("league") != prediction["model_definition"]["league"]
            or prediction.get("model_name") != prediction["model_definition"]["model_family"]
        ):
            raise ValueError("预期模型定义必须明确无拟合产物且不得替代已有模型")
        return
    if not _has_definition(prediction):
        if (
            (definition_schema == 1 and prediction.get("league"))
            or any(_has_definition(model) for model in matching)
            or (len(compatible) == 1 and _has_definition(compatible[0]))
        ):
            raise ValueError("冻结预测缺少模型定义及纸面资格")
        return
    _validate_frozen_definition(prediction)
    if (
        len(matching) != 1
        or not _has_definition(matching[0])
        or prediction.get("model_name") != matching[0]["model_name"]
        or any(prediction[key] != matching[0][key] for key in FROZEN_DEFINITION_FIELDS)
    ):
        raise ValueError("逐场定义、来源版本及纸面资格须与冻结模型一致")


def _validate_goal_model(model, batch):
    leagues = model.get("prediction_leagues")
    if (
        model["model_name"] != GOAL_PRICING_MODEL
        or model["model_version"] != batch.get("formal_model_version")
        or model.get("p2_ready") is not False
        or model.get("p2_label") != "实验"
        or model.get("paper_eligible") is not False
        or not isinstance(leagues, list)
        or not leagues
        or any(not isinstance(item, str) or not item.strip() for item in leagues)
        or sorted(set(leagues)) != leagues
        or _timestamp(model["model_as_of_utc"]) != _timestamp(batch["as_of_utc"])
        or _timestamp(model["last_available_utc"]) >= _timestamp(model["model_as_of_utc"])
        or type(model.get("technical_training_matches")) is not int
        or not 0 < model["technical_training_matches"] <= model["training_games"]
        or any(
            re.fullmatch(r"[a-f0-9]{64}", str(model.get(key))) is None
            for key in ("params_sha256", "training_database_sha256", "technical_manifest_sha256")
        )
    ):
        raise ValueError("进球定价正式模型的版本、训练依据或纸面资格无效")


def _validate_goal_row(row, model):
    counts = row.get("model_training_matches")
    if (
        row.get("model_name") != model["model_name"]
        or row.get("model_version") != model["model_version"]
        or row.get("p2_ready") is not False
        or row.get("p2_label") != "实验"
        or row.get("paper_eligible") is not False
        or not isinstance(counts, dict)
        or set(counts) != {"home", "away"}
        or any(type(n) is not int or not 0 <= n <= model["training_games"] for n in counts.values())
    ):
        raise ValueError("进球定价逐场归属、训练场数或纸面资格无效")
    if row.get("status") == "predicted" and (
        row.get("league") not in model["prediction_leagues"]
        or not isinstance(row.get("team_strengths"), dict)
        or row.get("reason_code") is not None
    ):
        raise ValueError("进球定价预测的赛事、球队强度或状态无效")


def _validate_batch(batch: object, *, allow_unknown_odds_time: bool = False) -> None:
    """Check the interchange contract without loading a model or consulting a DB."""
    if not isinstance(batch, dict) or type(batch.get("schema_version")) is not int:
        raise ValueError("schema_version 必须为 1 或 2")
    if batch["schema_version"] not in (1, 2):
        raise ValueError("不支持的 schema_version，必须为 1 或 2")
    _text(batch.get("batch_id"), "batch_id")
    for key in ("generated_utc", "as_of_utc"):
        _timestamp(batch.get(key))
    if batch.get("mode") not in ("prematch", "historical_replay"):
        raise ValueError("mode 必须是 prematch 或 historical_replay")
    if (
        batch.get("probability_type") != "P2"
        or batch.get("validation_status") not in ("experimental_unadopted", "league_gated")
        or batch.get("bet_allowed") is not False
    ):
        raise ValueError("报告仅支持 P2、experimental_unadopted/league_gated 和 BET 禁用")
    if not isinstance(batch.get("input"), dict):
        raise ValueError("input 必须为对象")
    if not isinstance(batch.get("models"), list) or not isinstance(batch.get("predictions"), list):
        raise ValueError("models 和 predictions 必须为列表")
    validate_kickoffs(batch)
    goal_formal = batch.get("formal_model") == GOAL_PRICING_MODEL
    if goal_formal and (len(batch["models"]) != 1 or batch["input"].get("market_weight", 0)):
        raise ValueError("进球定价正式批次须仅含一个球队模型且不使用市场权重")
    definition_schema = batch.get("model_definition_schema")
    if "model_definition_schema" in batch and (
        type(definition_schema) is not int or definition_schema != 1
    ):
        raise ValueError("模型定义格式标记必须为 1")
    if "source_variant" in batch or "paper_eligible" in batch:
        if definition_schema != 1:
            raise ValueError("批次来源版本与纸面资格必须声明模型定义格式")
        if "source_variant" in batch and batch["source_variant"] not in {
            "legacy",
            "expanded",
            "current",
        }:
            raise ValueError("批次来源版本无效")
        if "paper_eligible" in batch and type(batch["paper_eligible"]) is not bool:
            raise ValueError("批次纸面资格必须为布尔值")
        for row in [*batch["models"], *batch["predictions"]]:
            if not isinstance(row, dict):
                raise ValueError("冻结模型与预测必须为对象")
            for key in ("source_variant", "paper_eligible"):
                if key in batch and key in row and row[key] != batch[key]:
                    raise ValueError("批次来源版本或纸面资格与冻结模型、逐场记录不一致")
    for model in batch["models"]:
        if not isinstance(model, dict):
            raise ValueError("models 项必须为对象")
        for key in ("model_name", "model_version", "league", "availability_basis"):
            _text(model.get(key), key)
        if not goal_formal:
            model_targets(model)
        if batch["schema_version"] == 1:
            _text(model.get("source"), "source")
        else:
            if not isinstance(model.get("sources"), list) or not model["sources"]:
                raise ValueError("schema_version 2 模型必须包含非空 sources 来源列表")
            model_sources(model)
        for key in ("model_as_of_utc", "last_available_utc"):
            _timestamp(model.get(key))
        if type(model.get("training_games")) is not int or model["training_games"] < 0:
            raise ValueError("training_games 必须为非负整数")
        share = model.get("assumed_training_share")
        if share is not None and (not _number(share) or not 0 <= share <= 1):
            raise ValueError("assumed_training_share 必须在 [0,1] 或为 null")
        if goal_formal:
            _validate_goal_model(model, batch)
        elif definition_schema == 1 or _has_definition(model):
            _validate_frozen_definition(model)
            definition = model["model_definition"]
            if (
                definition["league"] != model["league"]
                or definition["model_family"] != model["model_name"]
                or definition["training_sources"] != model_sources(model)
                or (
                    "fitting_method" in model
                    and definition["fitting_method"] != model["fitting_method"]
                )
            ):
                raise ValueError("模型定义与冻结模型训练范围或方法不符")
    for prediction in batch["predictions"]:
        if not isinstance(prediction, dict):
            raise ValueError("predictions 项必须为对象")
        _text(prediction.get("match_id"), "match_id")
        if "sfc_only" in prediction and type(prediction["sfc_only"]) is not bool:
            raise ValueError("14 场补充范围标记必须为布尔值")
        _validate_backup_fixture(prediction, batch["as_of_utc"])
        if goal_formal:
            _validate_goal_row(prediction, batch["models"][0])
        else:
            _validate_prediction_definition(
                prediction, batch["models"], definition_schema=definition_schema
            )
        blend = prediction.get("experimental_blend")
        t72 = isinstance(blend, dict) and blend.get("model_name") == BLEND_MODEL_NAME
        if t72:
            if batch["mode"] != "prematch" or batch["input"].get("market_weight", 0) != 0:
                raise ValueError("融合实验须来自纯球队模型赛前批次")
            validate_frozen_blend(prediction, batch["as_of_utc"])
        if prediction.get("status") == "excluded":
            _text(prediction.get("reason"), "排除原因")
            if any(
                prediction.get(key) is not None for key in ("model_probabilities", "score_matrix")
            ):
                raise ValueError("排除场次不得填写模型概率或比分矩阵")
            continue
        if prediction.get("status") != "predicted":
            raise ValueError("比赛状态必须是 predicted 或 excluded")
        for key in ("home", "away", "source", "league", "model_name", "model_version"):
            _text(prediction.get(key), key)
        if batch["validation_status"] == "league_gated" and not goal_formal:
            matched = [
                m
                for m in batch["models"]
                if m["model_version"] == prediction["model_version"]
                and prediction["league"] in model_targets(m)
                and allows_fixture_source(
                    m,
                    prediction["source"],
                    sfc_only=prediction.get("sfc_only") is True,
                    for_report=True,
                )
            ]
            if (
                len(matched) != 1
                or type(prediction.get("p2_ready")) is not bool
                or prediction["p2_ready"] is not matched[0].get("p2_ready")
                or prediction.get("p2_label")
                != (
                    matched[0].get("p2_label")
                    if _has_definition(matched[0])
                    else "P2 可用"
                    if prediction["p2_ready"]
                    else "P2 实验"
                )
            ):
                raise ValueError("P2门槛须与冻结模型证据一致")
        _timestamp(prediction.get("kickoff_utc"))
        if "prospective_verified" in prediction and (
            type(prediction["prospective_verified"]) is not bool
            or type(prediction.get("prospective_n")) is not int
            or prediction["prospective_n"] < 0
            or (prediction["prospective_verified"] and prediction["prospective_n"] < 200)
        ):
            raise ValueError("前瞻证据必须含有效场数与布尔标记")
        _triplet(prediction.get("model_probabilities"), "model_probabilities", probabilities=True)
        matrix = prediction.get("score_matrix")
        if (
            not isinstance(matrix, list)
            or not matrix
            or any(not isinstance(row, list) or len(row) != len(matrix) for row in matrix)
            or any(not _number(cell) or cell < 0 for row in matrix for cell in row)
            or not math.isclose(sum(sum(row) for row in matrix), 1.0, abs_tol=1e-6)
        ):
            raise ValueError("score_matrix 必须是非负且合计为 1 的方阵")
        scores = prediction.get("top_scores")
        if not isinstance(scores, list):
            raise ValueError("top_scores 必须为列表")
        for score in scores:
            if not isinstance(score, dict):
                raise ValueError("比分项必须为对象")
            _text(score.get("score"), "score")
            probability = score.get("probability")
            if not _number(probability) or not 0 <= probability <= 1:
                raise ValueError("比分概率必须在 [0,1]")
        market = prediction.get("market")
        if market is not None:
            if not isinstance(market, dict):
                raise ValueError("market 必须为对象或 null")
            _triplet(market.get("prices"), "market.prices")
            if any(price <= 1 for price in market["prices"].values()):
                raise ValueError("市场 SP 必须大于 1")
            _triplet(market.get("probabilities"), "market.probabilities", probabilities=True)
            # Read-only digest compatibility; scoring/publishing retain strict validation.
            if not allow_unknown_odds_time:
                _timestamp(market.get("snapshot_utc"))
        ev = prediction.get("ev")
        if ev is not None:
            if market is None:
                raise ValueError("没有市场快照时 EV 必须为空")
            _triplet(ev, "ev")
        if blend is not None and not t72:
            if not isinstance(blend, dict) or market is None:
                raise ValueError("实验混合必须为含市场快照的对象")
            _triplet(blend.get("probabilities"), "experimental_blend", probabilities=True)
        half = prediction.get("half_full_time")
        if half is not None:
            if not isinstance(half, dict) or half.get("status") != "experimental":
                raise ValueError("half_full_time 必须为标记实验的对象")
            probabilities = half.get("probabilities")
            if not isinstance(probabilities, dict) or set(probabilities) != {
                h + f for h in "hda" for f in "hda"
            }:
                raise ValueError("半全场概率必须是九个赛果的映射")
            if any(not _number(value) or not 0 <= value <= 1 for value in probabilities.values()):
                raise ValueError("半全场概率必须在 [0,1]")
            if not math.isclose(sum(probabilities.values()), 1, abs_tol=1e-6):
                raise ValueError("半全场概率之和必须为 1")
            if not _number(half.get("share")) or not 0 < half["share"] < 1:
                raise ValueError("半场进球占比必须在 (0,1)")
            if half.get("share_tier") not in {"league", "pool", "all"}:
                raise ValueError("半场进球占比层级必须为 league/pool/all")
            for key in ("share_ht_matches", "share_ht_goals", "share_full_goals"):
                if type(half.get(key)) is not int or half[key] < 0:
                    raise ValueError("半场占比样本计数必须为非负整数")
        missing_half = prediction.get("half_full_time_missing")
        if missing_half is not None:
            if half is not None or not isinstance(missing_half, dict):
                raise ValueError("half_full_time_missing 只能出现在没有半全场的预测上")
            _text(missing_half.get("model"), "half_full_time_missing.model")
            _text(missing_half.get("reason"), "half_full_time_missing.reason")


def _json_bytes(value: object) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode("utf-8")


def _md(value: object) -> str:
    if value is None:
        return "—"
    result = html.escape(str(value), quote=False)
    result = re.sub(r"([\\`*_{}\[\]()#+.!|])", r"\\\1", result)
    return result.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def _beijing(value: str | None) -> str:
    if value is None:
        return "—"
    return _timestamp(value).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def _percent(value: float | None, *, highlight: bool = False) -> str:
    if value is None:
        return "—"
    text = f"{value:.2%}"
    return f"**{text}**" if highlight and value > 0.05 else text


def _markdown(batch: dict) -> str:
    gated = batch["validation_status"] == "league_gated"
    goal_formal = batch.get("formal_model") == GOAL_PRICING_MODEL
    dual_databases = any("evaluation_database_sha256" in model for model in batch["models"])
    lines = [
        "# P2 预测报告" if gated else "# P2 实验预测报告",
        "",
        "> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**"
        if gated
        else "> **非购买建议 · BET 禁用 · experimental_unadopted（未采用、未验证的实验）**",
        "",
        "常规 90 分钟含补时。进球定价由球队历史比分和技术统计拟合；市场 SP 和去水概率单独对照。"
        if goal_formal
        else "常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。",
        "进球定价预测标为实验，纸面账户资格未开启。"
        if goal_formal
        else "EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。",
        "",
    ]
    if batch["mode"] == "historical_replay":
        lines.extend(
            [
                "> **历史回放（historical_replay）：非当时冻结，不是赛前实录或未见验证。**",
                "",
            ]
        )
    lines.extend(
        [
            f"批次：{_md(batch['batch_id'])}；模式：{_md(batch['mode'])}。",
            f"生成时间（北京时间）：{_beijing(batch['generated_utc'])}；"
            f"数据截止（北京时间）：{_beijing(batch['as_of_utc'])}。",
            "",
            "## 模型与训练范围",
            "",
            ("版本为进球定价模型标识。" if goal_formal else "版本为模型文件 SHA256；")
            + "所有展示时间均为北京时间。assumed 占比表示"
            "使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。",
            "",
            (
                "| 模型 | 版本 | 来源 | 联赛 | 模型截点 | 训练场数 | "
                if goal_formal
                else "| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | "
            )
            + "最近赛果可知时间 | 可知依据 | assumed 占比 |"
            + (" 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |" if dual_databases else ""),
            "|" + " --- |" * (12 if dual_databases else 9),
        ]
    )
    for model in batch["models"]:
        values = [
            _md(model["model_name"]),
            _md(model["model_version"]),
            _md(",".join(model_sources(model))),
            _md(model["league"]),
            _beijing(model["model_as_of_utc"]),
            str(model["training_games"]),
            _beijing(model["last_available_utc"]),
            _md(model["availability_basis"]),
            _percent(model.get("assumed_training_share")),
        ]
        if dual_databases:
            training = model.get("training_database_sha256")
            evaluation = model.get("evaluation_database_sha256")
            values.extend(
                [
                    _md(training),
                    _md(evaluation),
                    "评估库 ≠ 训练库"
                    if training and evaluation and training != evaluation
                    else "—",
                ]
            )
        lines.append("| " + " | ".join(values) + " |")
    if batch["schema_version"] >= 2:
        lines.extend(
            [
                "",
                "来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数"
                "见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。",
            ]
        )
    lines.extend(
        [
            "",
            "## 纯模型与市场对照",
            "",
            "| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | "
            "模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | "
            "SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |",
            "|" + " --- |" * 16,
        ]
    )
    for prediction in batch["predictions"]:
        market = prediction.get("market") or {}
        model_p = prediction.get("model_probabilities") or {}
        market_p, prices, ev = (
            market.get("probabilities", {}),
            market.get("prices", {}),
            prediction.get("ev") or {},
        )
        values = [
            f"{_md(prediction['match_id'])} / {_md(prediction.get('jc_num'))}",
            f"{_md(prediction.get('league'))} / "
            f"{_md(prediction.get('home'))} vs {_md(prediction.get('away'))}",
            _beijing(prediction.get("kickoff_utc")),
            ("已预测 · " + prediction["p2_label"] if gated else "已预测")
            if prediction["status"] == "predicted"
            else "排除：" + _md(prediction["reason"]),
            *[_percent(model_p.get(key)) for key in OUTCOMES],
            *[_percent(market_p.get(key)) for key in OUTCOMES],
            *[str(prices[key]) if key in prices else "—" for key in OUTCOMES],
            *[_percent(ev.get(key), highlight=True) for key in OUTCOMES],
        ]
        if prediction["status"] == "predicted" and "prospective_verified" in prediction:
            values[3] += " · " + (
                "前瞻已验证" if prediction["prospective_verified"] else "仅历史证据"
            )
        metadata = prediction.get("metadata") or {}
        if prediction["status"] == "predicted" and uses_unknown_team_prior(prediction):
            values[3] += " · " + _md(prior_label(prediction))
        if prediction["status"] == "predicted" and metadata.get("rho_clipped") is True:
            values[3] += (
                " · 低比分修正受限（rho "
                f"{metadata['rho_before']:.17g} → {metadata['rho_after']:.17g}）"
            )
        lines.append("| " + " | ".join(values) + " |")
    if note := prior_footnote(batch["predictions"]):
        lines.extend(["", _md(note)])
    lines.extend(["", "## 比分前五与快照", ""])
    for prediction in batch["predictions"]:
        if prediction["status"] != "predicted":
            continue
        scores = (
            "、".join(
                f"{_md(item['score'])}（{_percent(item['probability'])}）"
                for item in prediction["top_scores"][:5]
            )
            or "—"
        )
        market = prediction.get("market")
        snapshot = _beijing(market["snapshot_utc"]) if market else "无完整赛前快照"
        lines.append(
            f"- {_md(prediction['match_id'])}：{scores}；市场快照（北京时间）：{snapshot}；"
            f"模型：{_md(prediction['model_name'])} / {_md(prediction['model_version'])}。"
        )
    half = [p for p in batch["predictions"] if p.get("half_full_time")]
    if half:
        lines.extend(
            [
                "",
                "半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：",
                "",
            ]
        )
        for prediction in half:
            half_full = prediction["half_full_time"]
            probs = "；".join(
                f"{HAFU_LABELS[key]} {_percent(half_full['probabilities'][key])}"
                for key in HAFU_SELECTIONS
            )
            tier = HAFU_TIER_LABELS.get(half_full["share_tier"], half_full["share_tier"])
            lines.append(
                f"- {_md(prediction['home'])} vs {_md(prediction['away'])}"
                f"（{_md(prediction['match_id'])}）：{probs}；半场进球占比 "
                f"{half_full['share']:.6g}（{tier}，{half_full['share_ht_matches']} 场）。"
            )
    without_half = [p for p in batch["predictions"] if p.get("half_full_time_missing")]
    if without_half:
        if not half:
            lines.extend(["", "半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：", ""])
        details = "；".join(
            f"{_md(p['home'])} vs {_md(p['away'])}（{_md(p['match_id'])}，"
            f"模型 {_md(p['half_full_time_missing']['model'])}："
            f"{_md(p['half_full_time_missing']['reason'])}）"
            for p in without_half
        )
        lines.append(f"- 另有 {len(without_half)} 场没有半全场：{details}。")
    blends = [
        p
        for p in batch["predictions"]
        if p.get("experimental_blend")
        and p["experimental_blend"].get("model_name") != BLEND_MODEL_NAME
    ]
    if blends:
        lines.extend(
            [
                "",
                "## 实验混合（市场相关，仅单列）",
                "",
                "experimental_blend 不替代上表纯模型概率或比分矩阵，仍为 P2 实验，BET 禁用。",
                "",
                "| 比赛 ID | 实验模型 | 主胜 | 平局 | 客胜 | 市场权重 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for prediction in blends:
            blend = prediction["experimental_blend"]
            values = [
                _md(prediction["match_id"]),
                _md(blend.get("model_name")),
                *[_percent(blend["probabilities"][key]) for key in OUTCOMES],
                _percent(blend.get("market_weight")),
            ]
            lines.append("| " + " | ".join(values) + " |")
    experimental = [
        (row["match_id"], blend)
        for row in batch["predictions"]
        if (blend := row.get("experimental_blend")) and blend.get("model_name") == BLEND_MODEL_NAME
    ]
    if experimental:
        lines.extend(["", "## 球队＋市场（实验）", ""])
        for match_id, blend in experimental:
            if blend["status"] == "generated":
                values = " / ".join(_percent(blend["probabilities"][key]) for key in OUTCOMES)
                detail = f"{values}，市场权重 {_percent(blend['market_weight'])}"
            else:
                detail = f"未生成（{_md(blend['reason'])}）"
            lines.append(f"- {_md(match_id)}：{detail}。")
    return "\n".join(lines) + "\n"


def _csv_cell(value: object) -> object:
    # Only text is protected: negative EV and probabilities stay numeric.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value


def _csv_bytes(batch: dict) -> bytes:
    stream = io.StringIO(newline="")
    columns = [
        "batch_id",
        "generated_utc",
        "as_of_utc",
        "mode",
        "probability_type",
        "validation_status",
        "bet_allowed",
        "match_id",
        "jc_num",
        "source",
        "league",
        "home",
        "away",
        "kickoff_utc",
        "kickoff_beijing",
        "status",
        "reason",
        "model_name",
        "model_version",
        "model_h",
        "model_d",
        "model_a",
        "market_h",
        "market_d",
        "market_a",
        "sp_h",
        "sp_d",
        "sp_a",
        "ev_h",
        "ev_d",
        "ev_a",
        "market_snapshot_utc",
        "top_scores",
        "experimental_blend_model",
        "experimental_blend_h",
        "experimental_blend_d",
        "experimental_blend_a",
        "experimental_blend_market_weight",
    ]
    if batch["validation_status"] == "league_gated":
        columns.extend(["p2_ready", "p2_label", "unknown_team_prior"])
    has_definitions = batch.get("model_definition_schema") == 1 or any(
        _has_definition(row) for row in [*batch["models"], *batch["predictions"]]
    )
    if has_definitions:
        columns.extend(["model_definition_id", "source_variant", "paper_eligible"])
    if "prospective_evidence" in batch:
        columns.extend(["prospective_verified", "prospective_n"])
    disclose_prior = any(uses_unknown_team_prior(row) for row in batch["predictions"])
    if disclose_prior:
        columns.extend(
            ["home_unknown_team", "away_unknown_team", "prior_method", "prior_disclosure"]
        )
    if any(prediction.get("half_full_time") for prediction in batch["predictions"]):
        columns.extend(
            [
                "hafu_hh",
                "hafu_hd",
                "hafu_ha",
                "hafu_dh",
                "hafu_dd",
                "hafu_da",
                "hafu_ah",
                "hafu_ad",
                "hafu_aa",
                "hafu_share",
                "hafu_share_tier",
                "hafu_share_ht_matches",
            ]
        )
    if any(
        (prediction.get("experimental_blend") or {}).get("model_name") == BLEND_MODEL_NAME
        for prediction in batch["predictions"]
    ):
        columns.extend(["experimental_blend_status", "experimental_blend_reason"])
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    for prediction in batch["predictions"]:
        row = {key: batch[key] for key in columns[:7]}
        row.update({key: prediction.get(key) for key in columns[7:19]})
        row["kickoff_beijing"] = (
            _timestamp(prediction["kickoff_utc"]).astimezone(BEIJING).isoformat()
            if prediction.get("kickoff_utc")
            else None
        )
        market = prediction.get("market") or {}
        blend = prediction.get("experimental_blend") or {}
        for prefix, values in (
            ("model", prediction.get("model_probabilities")),
            ("market", market.get("probabilities")),
            ("sp", market.get("prices")),
            ("ev", prediction.get("ev")),
            ("experimental_blend", blend.get("probabilities")),
        ):
            row.update({f"{prefix}_{key}": (values or {}).get(key) for key in OUTCOMES})
        row.update(
            {
                "market_snapshot_utc": market.get("snapshot_utc"),
                "top_scores": json.dumps(prediction.get("top_scores", [])[:5], ensure_ascii=False),
                "experimental_blend_model": blend.get("model_name"),
                "experimental_blend_market_weight": blend.get("market_weight"),
            }
        )
        if blend.get("model_name") == BLEND_MODEL_NAME:
            row.update(
                experimental_blend_status=blend["status"],
                experimental_blend_reason=blend["reason"],
            )
        if batch["validation_status"] == "league_gated":
            row.update(
                p2_ready=prediction.get("p2_ready"),
                p2_label=prediction.get("p2_label"),
                unknown_team_prior=prediction.get("metadata", {}).get("unknown_team_prior"),
            )
        if has_definitions:
            row.update(
                {
                    key: prediction.get(key)
                    for key in ("model_definition_id", "source_variant", "paper_eligible")
                }
            )
        if "prospective_evidence" in batch:
            row.update(
                {key: prediction.get(key) for key in ("prospective_verified", "prospective_n")}
            )
        if disclose_prior:
            detail = prior_disclosure(prediction)
            row.update(
                home_unknown_team=detail["home"],
                away_unknown_team=detail["away"],
                prior_method=detail["method"],
                prior_disclosure=prior_export_label(prediction),
            )
        half = prediction.get("half_full_time")
        if "hafu_hh" in columns:
            if half is not None:
                row.update({f"hafu_{key}": value for key, value in half["probabilities"].items()})
                row.update(
                    {
                        "hafu_share": half["share"],
                        "hafu_share_tier": half["share_tier"],
                        "hafu_share_ht_matches": half["share_ht_matches"],
                    }
                )
            else:
                row.update(
                    {
                        "hafu_share": None,
                        "hafu_share_tier": None,
                        "hafu_share_ht_matches": None,
                    }
                )
        writer.writerow({key: _csv_cell(value) for key, value in row.items()})
    return stream.getvalue().encode("utf-8-sig")


def write_report(batch: dict, output: Path) -> Path:
    """Write four exclusive files into a new directory; return its forecast JSON.

    On failure only fixed files successfully opened by this invocation are removed.
    No existing output directory is accepted, even if empty.
    """
    _validate_batch(batch)
    output = Path(output)
    forecast = _json_bytes(batch)
    frozen = json.loads(forecast)
    exports = {
        "forecast.json": forecast,
        "report.md": _markdown(frozen).encode("utf-8"),
        "report.csv": _csv_bytes(frozen),
    }
    manifest = {
        "schema_version": 1,
        "algorithm": "sha256",
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in exports.items()},
    }
    exports["manifest.json"] = _json_bytes(manifest)
    output.mkdir(parents=True, exist_ok=False)
    created = []
    try:
        for name, content in exports.items():
            path = output / name
            with path.open("xb") as stream:
                created.append(path)
                stream.write(content)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        try:
            output.rmdir()
        except OSError:
            pass  # A file not owned by this invocation must survive cleanup.
        raise
    return output / "forecast.json"


def load_batch(path: Path, *, allow_unknown_odds_time: bool = False) -> dict:
    """Read a frozen batch only after verifying its sibling manifest hashes."""
    path = Path(path)
    if path.name != "forecast.json":
        raise ValueError("批次文件必须为 forecast.json")
    manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
        or manifest.get("algorithm") != "sha256"
    ):
        raise ValueError("无效的 SHA256 manifest schema_version 或 algorithm")
    files = manifest.get("files")
    if (
        not isinstance(files, dict)
        or "forecast.json" not in files
        or not set(files) <= set(EXPORT_FILES)
    ):
        raise ValueError("manifest 必须包含 forecast.json 且只能引用固定导出文件")
    contents = {}
    for name, digest in files.items():
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("无效的 SHA256 校验值")
        target = path.parent / name
        if target.is_symlink():
            raise ValueError("冻结文件不能是符号链接")
        content = target.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"SHA256 校验失败：{name}")
        contents[name] = content
    batch = json.loads(contents["forecast.json"])
    _validate_batch(batch, allow_unknown_odds_time=allow_unknown_odds_time)
    return batch
