"""Strict, immutable configuration selected before T164 holdout evaluation."""

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from zucai.predict.goal_pricing.model import (
    LEGACY_METRIC_PROFILE,
    METRIC_PROFILES,
    Parameters,
)

DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
VERSION = re.compile(r"(?:t164-(?:pre|v[1-9][0-9]*)|t170-v[1-9][0-9]*)")
TURNOVER_VERSION = re.compile(r"t170-v[1-9][0-9]*")
TRIAL_FIELDS = {
    "variant",
    "shrinkage",
    "opponent_adjusted",
    "motivation",
    "form_mode",
    "personnel_mode",
    "regularization",
    "player_shrinkage_matches",
    "player_half_life_days",
}
PARAMETER_FIELDS = {"half_life_days", "mix", "shrink", "season_discount", "coach_discount"}
FIELDS = {
    "schema_version",
    "algorithm_family",
    "model_version",
    "selected_configuration",
    "weights",
    "parameters",
    "data_commit",
    "source_pr",
    "selection_sha256",
}
_MARKET = {"market", "odds", "prices", "closing_odds", "market_reference", "sp", "ev"}
TURNOVER_FIELDS = {"mode", "threshold", "discount", "coefficients", "selection_losses"}
_TURNOVER_MODES = {"none", "a", "b", "ab"}
_PLAYER_OPTIONS = {
    "regularization": (10, 3, 1),
    "player_shrinkage_matches": (5, 10, 3),
    "player_half_life_days": (180, 90, 365),
}
_TURNOVER_COEFFICIENTS = {
    "loss_own_attack",
    "loss_other_defense",
    "gain_own_attack",
    "gain_other_defense",
}


def is_turnover_version(version):
    return isinstance(version, str) and TURNOVER_VERSION.fullmatch(version) is not None


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("版本参数含重复字段")
    return result


def _safe(value):
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and key.lower() not in _MARKET and _safe(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return all(_safe(item) for item in value)
    return (
        value is None
        or type(value) in (str, bool, int)
        or (type(value) is float and math.isfinite(value))
    )


def _player_parameters(value, fields):
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError("转会球员参数字段无效")
    for name, item in value.items():
        numeric = type(item) in (int, float) if name == "regularization" else type(item) is int
        if not numeric or item not in _PLAYER_OPTIONS[name]:
            raise ValueError("转会球员参数不在获批候选中")


def _turnover_choice(value):
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("mode"), str)
        or value.get("mode") not in _TURNOVER_MODES
        or type(value.get("threshold")) not in (int, float)
        or value["threshold"] not in (0.15, 0.25, 0.35)
        or type(value.get("discount")) not in (int, float)
        or value["discount"] not in (0.7, 0.5, 0.3)
    ):
        raise ValueError("转会用法、门槛或折扣无效")


def _validate_turnover(value, trial):
    if not isinstance(value, dict) or value.keys() - {"player_parameters"} != TURNOVER_FIELDS:
        raise ValueError("转会参数字段无效")
    _turnover_choice(value)
    supplement = value.get("player_parameters")
    if trial["personnel_mode"] != "count" or value["mode"] == "none":
        if "player_parameters" in value:
            raise ValueError("转会未补选球员参数时不得覆盖原选定值")
    else:
        required = {"player_half_life_days"} if value["mode"] == "a" else _PLAYER_OPTIONS.keys()
        _player_parameters(supplement, required)
    coefficients = value["coefficients"]
    if (
        not isinstance(coefficients, dict)
        or coefficients.keys() - {"league", "nonleague"}
        or (value["mode"] not in {"b", "ab"} and coefficients)
    ):
        raise ValueError("转会实力系数诊断无效")
    for fields in coefficients.values():
        if (
            not isinstance(fields, dict)
            or fields.keys() != _TURNOVER_COEFFICIENTS
            or any(
                type(number) not in (int, float) or not math.isfinite(number) or number < 0
                for number in fields.values()
            )
        ):
            raise ValueError("转会实力系数须为有限非负数")
    losses = value["selection_losses"]
    if not isinstance(losses, list) or not losses:
        raise ValueError("转会选参诊断缺失")
    extra = (
        (["player_half_life_days"] if value["mode"] == "a" else list(_PLAYER_OPTIONS))
        if trial["personnel_mode"] == "count" and value["mode"] != "none"
        else []
    )
    expected_stages = ["threshold_discount", "mode", *extra]
    if len(losses) != len(expected_stages):
        raise ValueError("转会选参诊断阶段不完整")
    stages = set()
    for position, step in enumerate(losses):
        if (
            not isinstance(step, dict)
            or step.keys() != {"stage", "trials"}
            or not isinstance(step["stage"], str)
            or step["stage"] not in {"threshold_discount", "mode", *_PLAYER_OPTIONS}
            or step["stage"] != expected_stages[position]
            or step["stage"] in stages
            or not isinstance(step["trials"], list)
            or not step["trials"]
        ):
            raise ValueError("转会选参诊断阶段无效")
        stages.add(step["stage"])
        expected_count = (
            9 if step["stage"] == "threshold_discount" else 4 if step["stage"] == "mode" else 3
        )
        if len(step["trials"]) != expected_count:
            raise ValueError("转会选参候选诊断不完整")
        for candidate in step["trials"]:
            if (
                not isinstance(candidate, dict)
                or candidate.keys() != {"config", "log_loss", "selected"}
                or type(candidate["selected"]) is not bool
                or type(candidate["log_loss"]) not in (int, float)
                or not math.isfinite(candidate["log_loss"])
                or candidate["log_loss"] < 0
                or not isinstance(candidate["config"], dict)
                or candidate["config"].keys()
                != {"mode", "threshold", "discount", "player_parameters"}
            ):
                raise ValueError("转会选参候选诊断无效")
            _turnover_choice(candidate["config"])
            _player_parameters(candidate["config"]["player_parameters"], _PLAYER_OPTIONS.keys())
        if sum(candidate["selected"] for candidate in step["trials"]) != 1:
            raise ValueError("转会选参每阶段须选定一个候选")


def validate_version_parameters(document, expected_version=None):
    """Validate only the preselected choices/provenance; never choose parameters."""
    fields = (
        FIELDS | {"turnover"}
        if isinstance(document, dict) and is_turnover_version(document.get("model_version"))
        else FIELDS
    )
    if (
        not isinstance(document, dict)
        or document.keys() - {"metric_profile"} != fields
        or not _safe(document)
    ):
        raise ValueError("版本参数字段无效或含市场输入")
    if document.get("metric_profile", LEGACY_METRIC_PROFILE) not in METRIC_PROFILES:
        raise ValueError("未知的版本指标清单")
    trial, params = document["selected_configuration"], document["parameters"]
    if (
        type(document["schema_version"]) is not int
        or document["schema_version"] != 1
        or document["algorithm_family"] != "goal-pricing"
        or not isinstance(document["model_version"], str)
        or VERSION.fullmatch(document["model_version"]) is None
        or (expected_version is not None and document["model_version"] != expected_version)
        or not isinstance(trial, dict)
        or trial.keys() != TRIAL_FIELDS
        or trial["variant"] not in ("t164-a", "t164-b")
        or type(trial["shrinkage"]) is not int
        or trial["shrinkage"] not in (3, 6, 10)
        or type(trial["opponent_adjusted"]) is not bool
        or type(trial["motivation"]) is not int
        or trial["motivation"] not in range(4)
        or trial["form_mode"] not in ("goals", "earned", "both")
        or trial["personnel_mode"] not in ("count", "weighted", "lineup")
        or type(trial["regularization"]) not in (int, float)
        or trial["regularization"] not in (1, 3, 10)
        or type(trial["player_shrinkage_matches"]) is not int
        or trial["player_shrinkage_matches"] not in (3, 5, 10)
        or type(trial["player_half_life_days"]) is not int
        or trial["player_half_life_days"] not in (90, 180, 365)
        or not isinstance(document["weights"], dict)
        or not isinstance(params, dict)
        or params.keys() != PARAMETER_FIELDS
        or any(type(value) not in (int, float) for value in params.values())
        or not isinstance(document["data_commit"], str)
        or re.fullmatch(r"[0-9a-f]{40}", document["data_commit"]) is None
        or not isinstance(document["source_pr"], str)
        or not document["source_pr"].strip()
        or not isinstance(document["selection_sha256"], str)
        or re.fullmatch(r"[0-9a-f]{64}", document["selection_sha256"]) is None
    ):
        raise ValueError("版本参数的版本、选定配置或出处无效")
    Parameters(**params)
    if is_turnover_version(document["model_version"]):
        _validate_turnover(document["turnover"], trial)
    return document


@dataclass(frozen=True)
class VersionParameters:
    document: dict
    sha256: str

    @property
    def version(self):
        return self.document["model_version"]

    @property
    def trial(self):
        return self.document["selected_configuration"]

    @property
    def parameters(self):
        return Parameters(**self.document["parameters"])

    @property
    def metric_profile(self):
        return self.document.get("metric_profile", LEGACY_METRIC_PROFILE)

    @property
    def weights(self):
        return self.document["weights"]

    @property
    def turnover(self):
        return self.document.get("turnover")


def read_version_parameters(version, *, path=None):
    if not isinstance(version, str) or VERSION.fullmatch(version) is None:
        raise ValueError("未知的版本参数名称")
    source = Path(path) if path is not None else DIRECTORY / f"goal_pricing_{version}.json"
    raw = source.read_bytes()
    document = json.loads(raw, object_pairs_hook=_unique)
    validate_version_parameters(document, version)
    return VersionParameters(document, hashlib.sha256(raw).hexdigest())


def write_version_parameters(path, document):
    validate_version_parameters(document)
    raw = (
        json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
    return hashlib.sha256(raw).hexdigest()
