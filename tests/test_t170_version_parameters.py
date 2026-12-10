"""T170 parameter bytes are isolated from existing T164 choices and pointers."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from test_t164_version_parameters import selected_document
from zucai.formal_model import (
    FormalModel,
    frozen_formal_model,
    load_formal_model,
    model_uses_absences,
)
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.goal_pricing.t170_selection import tune_turnover
from zucai.predict.goal_pricing.version_parameters import (
    is_turnover_version,
    read_version_parameters,
    validate_version_parameters,
    write_version_parameters,
)

COEFFICIENTS = {
    "loss_own_attack": 0.1,
    "loss_other_defense": 0.2,
    "gain_own_attack": 0.3,
    "gain_other_defense": 0.4,
}
PLAYER_FIELDS = ("regularization", "player_shrinkage_matches", "player_half_life_days")


def turnover_document(mode="none", *, personnel="count", version="t170-v1"):
    doc = selected_document()
    doc["model_version"] = version
    doc["selected_configuration"]["personnel_mode"] = personnel
    choice, _, rounds = tune_turnover(
        doc["selected_configuration"],
        lambda candidates: (0.1 if trial.mode == mode else 1.0 for trial in candidates),
    )
    block = {
        "mode": choice.mode,
        "threshold": choice.threshold,
        "discount": choice.discount,
        "coefficients": {"league": COEFFICIENTS.copy()} if mode in {"b", "ab"} else {},
        "selection_losses": rounds,
    }
    if personnel == "count" and mode != "none":
        selected = choice.receipt()["player_parameters"]
        fields = ("player_half_life_days",) if mode == "a" else PLAYER_FIELDS
        block["player_parameters"] = {field: selected[field] for field in fields}
    doc["turnover"] = block
    return doc


@pytest.mark.parametrize("mode", ["none", "a", "b", "ab"])
@pytest.mark.parametrize("personnel", ["count", "weighted", "lineup"])
def test_all_selected_turnover_shapes_roundtrip_without_mutating_t164_fields(
    tmp_path, mode, personnel
):
    doc = turnover_document(mode, personnel=personnel)
    original = deepcopy(doc)
    path = tmp_path / "goal_pricing_t170-v1.json"
    digest = write_version_parameters(path, doc)
    result = read_version_parameters("t170-v1", path=path)
    assert result.document == doc == original
    assert result.sha256 == digest == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result.turnover == doc["turnover"]
    assert result.metric_profile == LEGACY_METRIC_PROFILE
    assert result.trial == doc["selected_configuration"]
    assert result.parameters.__dict__ == doc["parameters"]
    assert "turnover_discount" not in doc["parameters"]
    with pytest.raises(FileExistsError):
        write_version_parameters(path, doc)


def test_turnover_parameters_accept_the_base_full_metric_profile(tmp_path):
    document = dict(turnover_document("ab"), metric_profile=FULL_METRIC_PROFILE)
    path = tmp_path / "goal_pricing_t170-v1.json"
    digest = write_version_parameters(path, document)
    config = read_version_parameters("t170-v1", path=path)
    assert config.document == document
    assert config.sha256 == digest
    assert config.metric_profile == FULL_METRIC_PROFILE
    assert config.turnover == document["turnover"]
    with pytest.raises(ValueError, match="未知的版本指标清单"):
        validate_version_parameters(dict(document, metric_profile="future"))


@pytest.mark.parametrize(
    "name,valid",
    [
        ("t170-v1", True),
        ("t170-v12", True),
        ("t170-pre", False),
        ("t170-v0", False),
        ("t170-v01", False),
        ("t170-v1-extra", False),
        ("t170-v1\n", False),
        ("t164-v1", False),
        (None, False),
        (True, False),
    ],
)
def test_turnover_version_recognition_is_anchored(name, valid):
    assert is_turnover_version(name) is valid


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "extra",
        "mode",
        "threshold",
        "discount",
        "bool",
        "nan",
        "coefficient_sign",
        "coefficient_fields",
        "coefficient_scope",
        "player_fields",
        "player_options",
        "player_bool",
        "selection_missing",
        "selection_stage",
        "selection_candidates",
        "selection_selected",
        "selection_loss",
        "market",
        "nested_market",
    ],
)
def test_bad_turnover_blocks_are_configuration_errors(problem):
    doc = turnover_document("ab")
    block = doc["turnover"]
    if problem == "missing":
        del block["discount"]
    elif problem == "extra":
        block["extra"] = 0
    elif problem == "mode":
        block["mode"] = ["ab"]
    elif problem == "threshold":
        block["threshold"] = 0.2
    elif problem == "discount":
        block["discount"] = 1
    elif problem == "bool":
        block["threshold"] = True
    elif problem == "nan":
        block["coefficients"]["league"]["gain_own_attack"] = float("nan")
    elif problem == "coefficient_sign":
        block["coefficients"]["league"]["gain_own_attack"] = -0.1
    elif problem == "coefficient_fields":
        block["coefficients"]["league"]["market_free_extra"] = 0.1
    elif problem == "coefficient_scope":
        block["coefficients"]["unknown"] = block["coefficients"].pop("league")
    elif problem == "player_fields":
        del block["player_parameters"]["regularization"]
    elif problem == "player_options":
        block["player_parameters"]["player_half_life_days"] = 200
    elif problem == "player_bool":
        block["player_parameters"]["regularization"] = True
    elif problem == "selection_missing":
        block["selection_losses"] = []
    elif problem == "selection_stage":
        block["selection_losses"][0]["stage"] = "holdout"
    elif problem == "selection_candidates":
        block["selection_losses"][0]["trials"].pop()
    elif problem == "selection_selected":
        block["selection_losses"][0]["trials"][0]["selected"] = "true"
    elif problem == "selection_loss":
        block["selection_losses"][0]["trials"][0]["log_loss"] = float("inf")
    elif problem == "market":
        block["market"] = 0.5
    else:
        block["selection_losses"][0]["trials"][0]["config"]["ODDS"] = [2.0]
    with pytest.raises(ValueError):
        validate_version_parameters(doc)


def test_new_block_cannot_change_legacy_schema_or_general_parameter_fields():
    legacy = selected_document()
    frozen = deepcopy(legacy)
    assert validate_version_parameters(legacy) is legacy
    assert legacy == frozen
    legacy["turnover"] = turnover_document()["turnover"]
    with pytest.raises(ValueError):
        validate_version_parameters(legacy)
    new = turnover_document()
    new["parameters"]["turnover_discount"] = 0.5
    with pytest.raises(ValueError):
        validate_version_parameters(new)


def test_committed_legacy_parameter_bytes_and_provenance_are_unchanged():
    root = Path(__file__).parents[1] / "data/model"
    before = {
        name: (root / name).read_bytes()
        for name in (
            "goal_pricing.json",
            "goal_pricing_t164-pre.json",
        )
    }
    config = read_version_parameters("t164-pre", path=root / "goal_pricing_t164-pre.json")
    assert config.sha256 == hashlib.sha256(before["goal_pricing_t164-pre.json"]).hexdigest()
    assert config.turnover is None
    assert (
        config.document["selection_sha256"]
        == json.loads(before["goal_pricing_t164-pre.json"])["selection_sha256"]
    )
    assert {name: (root / name).read_bytes() for name in before} == before


def test_formal_pointer_freezes_t170_and_t164_parameters_and_uses_absences(tmp_path):
    t170 = turnover_document("a")
    t164 = selected_document()
    new_sha = write_version_parameters(tmp_path / "goal_pricing_t170-v1.json", t170)
    old_sha = write_version_parameters(tmp_path / "goal_pricing_t164-pre.json", t164)
    pointer = tmp_path / "formal_model.json"
    pointer.write_text(
        json.dumps(
            dict(
                formal="goal-pricing",
                version="t170-v1",
                previous="t164-pre",
                changed_on="2026-12-08",
                reason="offline fixture only",
            )
        )
    )
    selected = load_formal_model(path=pointer)
    assert selected.configuration_error is None
    assert selected.parameter_documents["t170-v1"]["sha256"] == new_sha
    assert selected.parameter_documents["t164-pre"]["sha256"] == old_sha
    assert selected.previous_version == "t164-pre"
    assert frozen_formal_model(selected.fields()).version == "t170-v1"
    assert model_uses_absences(selected)
    assert model_uses_absences(FormalModel("goal-pricing", "t170-v23"))
    (tmp_path / "goal_pricing_t170-v1.json").unlink()
    missing = load_formal_model(path=pointer)
    assert missing.configuration_error == "goal_pricing_parameters_missing"
    assert missing.name == "goal-pricing" and missing.previous_version == "t164-pre"
    assert missing.parameter_documents["t164-pre"]["sha256"] == old_sha
    assert frozen_formal_model(selected.fields()).version == "t170-v1"
