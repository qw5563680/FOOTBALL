"""Validate the formal model pointer and route from a frozen run's recorded choice."""

import argparse
import json
import os
import sys
from dataclasses import dataclass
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

    def fields(self):
        return {"formal_model": self.name, "formal_model_version": self.version}


def _selection(name, version):
    if (name == DIXON_COLES and version is None) or (
        name == GOAL_PRICING and version in GOAL_PRICING_VERSIONS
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
        return _selection(name, version if separator else None)
    try:
        document = json.loads(
            Path(FORMAL_MODEL_PATH if path is None else path).read_bytes(),
            object_pairs_hook=_unique_object,
        )
        if not isinstance(document, dict) or document.keys() != {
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
        return _selection(document["formal"], document["version"])
    except FileNotFoundError:
        return FormalModel(DIXON_COLES, None, "formal_model_pointer_missing")
    except (OSError, ValueError):
        return FormalModel(DIXON_COLES, None, "formal_model_pointer_invalid")


def frozen_formal_model(document):
    if "formal_model" not in document and "formal_model_version" not in document:
        return FormalModel(DIXON_COLES, None)
    if "formal_model" not in document or "formal_model_version" not in document:
        raise ValueError("冻结记录缺少正式模型名称或版本")
    return _selection(document["formal_model"], document["formal_model_version"])


def formal_row_context(batch):
    """Carry the batch choice into a row view without changing ordinary legacy records."""
    model = frozen_formal_model(batch)
    if model.name == GOAL_PRICING:
        return model.fields()
    if reason := batch.get("formal_fallback_reason"):
        return {"formal_fallback_reason": reason}
    return {}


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
    args = parser.parse_args()
    try:
        manifest = json.loads((args.archive / "forecast_manifest.json").read_bytes())
        effective = frozen_formal_model(manifest["runs"][args.run_id])
    except (OSError, KeyError, TypeError, ValueError):
        parser.error("无法从预测归档确认本班的正式模型")
    sys.stdout.write(f"{effective.name}\n")


if __name__ == "__main__":
    main()
