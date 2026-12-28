"""Validate the formal model pointer and route from a frozen run's recorded choice."""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DIXON_COLES = "dixon-coles"
GOAL_PRICING = "goal-pricing"
GOAL_PRICING_VERSIONS = ("t142-v1", "t148-v1")
FORMAL_MODEL_PATH = Path(__file__).resolve().parents[2] / "data/model/formal_model.json"


@dataclass(frozen=True)
class FormalModel:
    name: str
    version: str | None
    configuration_error: str | None = None
    # Naming or dropping a standby does not make this another model.
    previous_version: str | None = field(default=None, compare=False)
    parameter_documents: dict | None = None

    def fields(self):
        fields = {"formal_model": self.name, "formal_model_version": self.version}
        if self.previous_version is not None:
            fields["previous_model_version"] = self.previous_version
        return fields


def _selection(name, version):
    if (name == DIXON_COLES and version is None) or (
        name == GOAL_PRICING
        and (
            version in GOAL_PRICING_VERSIONS
            or isinstance(version, str)
            and re.fullmatch(r"t164-(?:pre|v[1-9][0-9]*)", version)
        )
    ):
        return FormalModel(name, version)
    raise ValueError("正式模型名称或版本无效")


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("正式模型指针中的字段重复")
    return result


def load_formal_model(*, override=None, path=None):
    """Read the configured pointer once, or use an explicit offline override."""
    if override is not None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            raise ValueError("GitHub Actions 只能从仓库读取正式模型指针")
        name, separator, version = override.partition(":")
        selected = _selection(name, version if separator else None)
        return _with_parameters(selected)
    try:
        document = json.loads(
            Path(FORMAL_MODEL_PATH if path is None else path).read_bytes(),
            object_pairs_hook=_unique_object,
        )
        if not isinstance(document, dict) or document.keys() - {"previous"} != {
            "formal",
            "version",
            "changed_on",
            "reason",
        }:
            raise ValueError("正式模型指针字段无效")
        changed_on, reason = document["changed_on"], document["reason"]
        if (
            not isinstance(changed_on, str)
            or date.fromisoformat(changed_on).isoformat() != changed_on
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise ValueError("正式模型指针缺少有效的日期或依据")
        previous = document.get("previous")
        if previous is not None:
            if document["formal"] != GOAL_PRICING or not isinstance(previous, str):
                raise ValueError("上一任模型须为进球定价版本")
            _selection(GOAL_PRICING, previous)
        try:
            selected = _selection(document["formal"], document["version"])
        except ValueError:
            if previous is None:
                raise
            return FormalModel(
                GOAL_PRICING, document["version"], "goal_pricing_version_unavailable", previous
            )
        selected = FormalModel(selected.name, selected.version, previous_version=previous)
        return _with_parameters(selected, directory=Path(path).parent if path is not None else None)
    except FileNotFoundError:
        return FormalModel(DIXON_COLES, None, "formal_model_pointer_missing")
    except (OSError, ValueError):
        return FormalModel(DIXON_COLES, None, "formal_model_pointer_invalid")


def _with_parameters(selected, *, directory=None):
    """Read selected bytes once; historical frozen readers never call this function."""
    if all(
        version is None or version in GOAL_PRICING_VERSIONS
        for version in (selected.version, selected.previous_version)
    ):
        return selected
    from zucai.predict.goal_pricing.version_parameters import read_version_parameters

    documents = {}
    error = None
    for version in (selected.version, selected.previous_version):
        if version is None or version in GOAL_PRICING_VERSIONS:
            continue
        try:
            config = read_version_parameters(
                version,
                path=directory / f"goal_pricing_{version}.json" if directory is not None else None,
            )
            documents[version] = {"document": config.document, "sha256": config.sha256}
        except FileNotFoundError:
            if version == selected.version:
                error = "goal_pricing_parameters_missing"
        except (OSError, TypeError, ValueError):
            if version == selected.version:
                error = "goal_pricing_parameters_invalid"
    if error is not None and selected.previous_version is None:
        return FormalModel(DIXON_COLES, None, error)
    return FormalModel(
        selected.name, selected.version, error, selected.previous_version, documents or None
    )


def frozen_formal_model(document):
    if "formal_model" not in document and "formal_model_version" not in document:
        return FormalModel(DIXON_COLES, None)
    if "formal_model" not in document or "formal_model_version" not in document:
        raise ValueError("冻结记录缺少正式模型名称或版本")
    selected = _selection(document["formal_model"], document["formal_model_version"])
    previous = document.get("previous_model_version")
    if previous is not None:
        _selection(GOAL_PRICING, previous)
    return FormalModel(selected.name, selected.version, previous_version=previous)


def formal_row_context(batch):
    """Carry the batch choice into a row view without changing ordinary legacy records."""
    model = frozen_formal_model(batch)
    if model.name == GOAL_PRICING:
        return model.fields()
    if reason := batch.get("formal_fallback_reason"):
        return {"formal_fallback_reason": reason}
    return {}


def model_uses_absences(formal):
    return formal.name == GOAL_PRICING and (
        formal.version == "t148-v1"
        or isinstance(formal.version, str)
        and re.fullmatch(r"t164-(?:pre|v[1-9][0-9]*)", formal.version) is not None
    )


def matches_formal_prediction(row, batch):
    model = frozen_formal_model(batch)
    return row.get("model_name") == model.name and (
        model.name == DIXON_COLES or row.get("model_version") == model.version
    )


def formal_predictions(batch):
    """Keep exclusions and the formal model's predicted rows from the primary file."""
    return [
        row
        for row in batch["predictions"]
        if row["status"] != "predicted" or matches_formal_prediction(row, batch)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--previous", action="store_true")
    args = parser.parse_args()
    try:
        manifest = json.loads((args.archive / "forecast_manifest.json").read_bytes())
        effective = frozen_formal_model(manifest["runs"][args.run_id])
    except (OSError, KeyError, TypeError, ValueError):
        parser.error("无法从预测归档确认本班的正式模型")
    sys.stdout.write(
        f"{effective.previous_version or ''}\n" if args.previous else f"{effective.name}\n"
    )


if __name__ == "__main__":
    main()
