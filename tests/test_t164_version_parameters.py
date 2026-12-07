import json
from copy import deepcopy

import pytest

from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    validate_version_parameters,
    write_version_parameters,
)


def selected_document():
    return dict(
        schema_version=1,
        algorithm_family="goal-pricing",
        model_version="t164-pre",
        selected_configuration=dict(
            variant="t164-b",
            shrinkage=10,
            opponent_adjusted=False,
            motivation=0,
            form_mode="both",
            personnel_mode="lineup",
            regularization=3,
            player_shrinkage_matches=5,
            player_half_life_days=180,
        ),
        weights={"selection_end_fit": {"attack": [0.1, 0.2], "defense": [0.2, 0.1]}},
        parameters=dict(
            half_life_days=730, mix=0.5, shrink=0.3, season_discount=1, coach_discount=1
        ),
        data_commit="a" * 40,
        source_pr="#367",
        selection_sha256="b" * 64,
    )


def test_selected_parameter_file_roundtrip_is_immutable(tmp_path):
    path = tmp_path / "goal_pricing_t164-pre.json"
    doc = selected_document()
    sha = write_version_parameters(path, doc)
    loaded = read_version_parameters("t164-pre", path=path)
    assert loaded.document == doc and loaded.sha256 == sha
    assert loaded.trial["variant"] == "t164-b" and loaded.parameters.half_life_days == 730
    with pytest.raises(FileExistsError):
        write_version_parameters(path, doc)


@pytest.mark.parametrize(
    "problem", ["version", "market", "bool", "nan", "extra", "missing", "hash"]
)
def test_invalid_selected_parameters_are_configuration_errors(problem):
    doc = deepcopy(selected_document())
    if problem == "version":
        doc["model_version"] = "future"
    elif problem == "market":
        doc["weights"]["market"] = 0.5
    elif problem == "bool":
        doc["parameters"]["half_life_days"] = True
    elif problem == "nan":
        doc["weights"]["attack"] = float("nan")
    elif problem == "extra":
        doc["selected_configuration"]["extra"] = 1
    elif problem == "missing":
        del doc["selected_configuration"]["personnel_mode"]
    else:
        doc["selection_sha256"] = "bad"
    with pytest.raises(ValueError):
        validate_version_parameters(doc)


def test_duplicate_parameter_keys_rejected(tmp_path):
    path = tmp_path / "params.json"
    raw = json.dumps(selected_document()).replace(
        '"schema_version": 1', '"schema_version": 1, "schema_version": 1'
    )
    path.write_text(raw)
    with pytest.raises(ValueError, match="重复"):
        read_version_parameters("t164-pre", path=path)


def test_pointer_reads_selected_bytes_once_and_freezes_previous(tmp_path):
    from zucai.formal_model import frozen_formal_model, load_formal_model

    params = tmp_path / "goal_pricing_t164-pre.json"
    sha = write_version_parameters(params, selected_document())
    pointer = tmp_path / "formal_model.json"
    pointer.write_text(
        json.dumps(
            dict(
                formal="goal-pricing",
                version="t164-pre",
                previous="t148-v1",
                changed_on="2026-12-06",
                reason="offline test only",
            )
        )
    )
    selected = load_formal_model(path=pointer)
    params.unlink()
    assert selected.configuration_error is None
    assert selected.parameter_documents["t164-pre"]["sha256"] == sha
    assert selected.previous_version == "t148-v1"
    assert frozen_formal_model(selected.fields()).version == "t164-pre"
    # A missing new version is still able to take the configured previous path.
    missing = load_formal_model(path=pointer)
    assert missing.version == "t164-pre" and missing.previous_version == "t148-v1"
    assert missing.configuration_error == "goal_pricing_parameters_missing"
    pointer.write_text(pointer.read_text().replace("t164-pre", "unrecognized"))
    unknown = load_formal_model(path=pointer)
    assert unknown.previous_version == "t148-v1"
    assert unknown.configuration_error == "goal_pricing_version_unavailable"
