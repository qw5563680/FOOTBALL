"""Steps that install the app without the ``model`` extra must run without penaltyblog."""
# ruff: noqa: F401, F811

import json
import subprocess
import sys

from sqlalchemy import create_engine

from test_t147_goal_pricing_daily import CODE_SHA, CUT, RUN, daily_database, technical_case
from test_t149_goal_pricing_formal import _shell
from test_t164_version_parameters import selected_document
from test_train_output_t16 import training_db
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, technical
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)

# Modules the workflows start after a plain ``pip install -e ./app`` (no ``[model]``).
# The scoreboard and digest load the weekly scorecard and its lineup helpers.
# Archive checks also load the full-version checker for published attachments.
LIGHT_INSTALL_MODULES = (
    "zucai.cli",
    "zucai.cloud_backup_source_probe",
    "zucai.cloud_candidate_review",
    "zucai.cloud_feeds",
    "zucai.cloud_stats",
    "zucai.daily_digest",
    "zucai.digest_notify",
    "zucai.github_api",
    "zucai.model_package_command",
    "zucai.okooo_probe",
    "zucai.run_resources",
    "zucai.scoreboard.command",
    "zucai.sfc_draws_probe",
    "zucai.web_facts",
    "zucai.web_research",
    "zucai.scoreboard.weekly",
    "zucai.predict.goal_pricing.t150_lineup_report",
    "zucai.predict.goal_pricing.t164_daily",
    "zucai.predict.goal_pricing.t164_expected_lineup",
)

# ``None`` in ``sys.modules`` fails the import the same way as a job that did not install it.
_IMPORTS = """
import importlib, sys, traceback

sys.modules["penaltyblog"] = None
failed = []
for name in sys.argv[1:]:
    try:
        importlib.import_module(name)
    except Exception:
        failed.append(name)
        print(f"== {name}")
        traceback.print_exc(file=sys.stdout)
# Catch eager replay imports even if the engine itself is loaded lazily.
assert "zucai.predict.goal_pricing.replay" not in sys.modules
print("FAILED: " + ", ".join(failed) if failed else "OK")
raise SystemExit(1 if failed else 0)
"""

_CHECK = """
import json, sys

sys.modules["penaltyblog"] = None
from zucai.predict.goal_pricing.daily import validate_attachment

document, batch, run_id = json.loads(open(sys.argv[1], encoding="utf-8").read())
assert document["schema_version"] == 4
validate_attachment(document, batch, run_id)
assert "zucai.predict.goal_pricing.replay" not in sys.modules
"""


def _run(script, *arguments):
    result = subprocess.run(
        [sys.executable, "-c", script, *arguments], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]


def test_light_install_steps_start_without_the_model_engine():
    _run(_IMPORTS, *LIGHT_INSTALL_MODULES)


def test_full_version_attachment_is_checked_without_the_model_engine(daily_database, tmp_path):
    version = "t164-pre"
    path = tmp_path / f"goal_pricing_{version}.json"
    write_version_parameters(path, dict(selected_document(), model_version=version))
    config = read_version_parameters(version, path=path)
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    batches, documents = formal.build_formal_batches(
        daily_database,
        [shell],
        RUN,
        technical=technical.read_technical_inputs(daily_database),
        code_sha=CODE_SHA,
        requested_version=version,
        version_parameters=dict(document=config.document, sha256=config.sha256),
        generated_utc=utc(CUT),
        absences={},
    )
    # The scoreboard and the daily digest read both files back from the archive as JSON.
    frozen = tmp_path / "frozen.json"
    frozen.write_text(
        json.dumps([documents[shell["batch_id"]], batches[shell["batch_id"]], RUN]),
        encoding="utf-8",
    )
    _run(_CHECK, str(frozen))
