"""Strict, immutable configuration selected before T164 holdout evaluation."""

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    METRIC_PROFILES,
    read_parameters,
)

DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
VERSION = re.compile(r"t164-(?:pre|v[1-9][0-9]*)")
OWNER_PERSONNEL_MODE = "expected"
# Inputs added by T263, always written in this order.
EXTRAS = ("roster", "on_pitch", "shape", "video", "absent_minutes", "transfers", "referee")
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
SWITCH_FIELDS = {"extra_nations", "extra_clubs"}
LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd", *SWITCH_FIELDS}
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


def validate_version_parameters(document, expected_version=None):
    """Validate only the preselected choices/provenance; never choose parameters."""
    if (
        not isinstance(document, dict)
        or document.keys() - {"metric_profile"} != FIELDS
        or not _safe(document)
    ):
        raise ValueError("版本参数字段无效或含市场输入")
    if document.get("metric_profile", LEGACY_METRIC_PROFILE) not in METRIC_PROFILES:
        raise ValueError("未知的版本指标清单")
    trial, params = document["selected_configuration"], document["parameters"]
    parameter_fields = [PARAMETER_FIELDS]
    if document.get("metric_profile") == FULL_METRIC_PROFILE:
        parameter_fields.append(PARAMETER_FIELDS | LEVEL_FIELDS)
    if (
        type(document["schema_version"]) is not int
        or document["schema_version"] != 1
        or document["algorithm_family"] != "goal-pricing"
        or not isinstance(document["model_version"], str)
        or VERSION.fullmatch(document["model_version"]) is None
        or (expected_version is not None and document["model_version"] != expected_version)
        or not isinstance(trial, dict)
        or trial.keys() - {"use_absence_counts", "widen", "draws", "extras"} != TRIAL_FIELDS
        or type(trial.get("widen", True)) is not bool
        or type(trial.get("draws", False)) is not bool
        or not isinstance(trial.get("extras", []), list)
        or trial.get("extras", []) != [item for item in EXTRAS if item in trial.get("extras", [])]
        or (trial.get("extras") and trial["personnel_mode"] != "expected")
        or (
            "use_absence_counts" in trial
            and (
                trial["use_absence_counts"] is not False
                or trial["personnel_mode"] not in ("weighted", "expected")
            )
        )
        or trial["variant"] not in ("t164-a", "t164-b")
        or type(trial["shrinkage"]) is not int
        or trial["shrinkage"] not in (3, 6, 10)
        or type(trial["opponent_adjusted"]) is not bool
        or type(trial["motivation"]) is not int
        or trial["motivation"] not in range(4)
        or trial["form_mode"] not in ("goals", "earned", "both")
        or trial["personnel_mode"] not in ("count", "weighted", "lineup", "expected")
        or (
            trial["personnel_mode"] == "expected"
            and (
                trial.get("use_absence_counts") is not False
                or document.get("metric_profile") != FULL_METRIC_PROFILE
            )
        )
        or type(trial["regularization"]) not in (int, float)
        or trial["regularization"] not in (1, 3, 10)
        or type(trial["player_shrinkage_matches"]) is not int
        or trial["player_shrinkage_matches"] not in (3, 5, 10)
        or type(trial["player_half_life_days"]) is not int
        or trial["player_half_life_days"] not in (90, 180, 365)
        or not isinstance(document["weights"], dict)
        or not isinstance(params, dict)
        or params.keys() not in parameter_fields
        or any(
            type(value) not in ((bool,) if field in SWITCH_FIELDS else (int, float))
            for field, value in params.items()
        )
        or not isinstance(document["data_commit"], str)
        or re.fullmatch(r"[0-9a-f]{40}", document["data_commit"]) is None
        or not isinstance(document["source_pr"], str)
        or not document["source_pr"].strip()
        or not isinstance(document["selection_sha256"], str)
        or re.fullmatch(r"[0-9a-f]{64}", document["selection_sha256"]) is None
    ):
        raise ValueError("版本参数的版本、选定配置或出处无效")
    read_parameters(params)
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
        return read_parameters(self.document["parameters"])

    @property
    def metric_profile(self):
        return self.document.get("metric_profile", LEGACY_METRIC_PROFILE)

    @property
    def weights(self):
        return self.document["weights"]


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
