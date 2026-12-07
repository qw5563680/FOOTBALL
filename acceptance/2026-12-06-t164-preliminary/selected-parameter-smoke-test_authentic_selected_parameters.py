"""Constructed training fixture with the genuine already-selected parameter bytes."""
import copy
import os
from pathlib import Path
import test_t164_daily as suite
from test_t147_goal_pricing_daily import daily_database, technical_case
from test_train_output_t16 import training_db
from zucai.predict.goal_pricing.version_parameters import read_version_parameters

def test_authentic_selected_configuration_on_constructed_training(daily_database, tmp_path, monkeypatch):
    config = read_version_parameters("t164-pre", path=Path(os.environ["T164_SMOKE_PARAMETER_PATH"]))
    monkeypatch.setattr(suite, "selected_document", lambda: copy.deepcopy(config.document))
    suite.test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs(daily_database, tmp_path)
