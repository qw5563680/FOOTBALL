"""Naming or dropping the standby in the pointer is not a change of the formal model."""

from datetime import timedelta

import pytest

from test_t190_schedule import AT
from zucai import forecast_archive
from zucai.digest_context import formal_report_context
from zucai.formal_model import formal_row_context, frozen_formal_model

NEW = {"formal_model": "goal-pricing", "formal_model_version": "t164-v1"}
STANDBY = {"previous_model_version": "t148-v1", "formal_fallback_reason": "goal_pricing_failed"}


def test_only_the_name_and_version_make_a_switch():
    batches, receipts = [], {}
    for day, standby in enumerate((None, "t148-v1", None)):
        stamp = (AT + timedelta(days=day)).isoformat()
        batch = dict(NEW, mode="prematch", generated_utc=stamp)
        if standby:
            batch["previous_model_version"] = standby
        batches.append((str(day), batch))
        receipts[str(day)] = {"published_utc": stamp}
    current, (released, model) = formal_report_context(batches, receipts, AT + timedelta(days=9))
    assert current is batches[-1][1]
    assert released == AT and model.version == "t164-v1"
    kept = frozen_formal_model(batches[1][1])
    assert kept == model and kept.fields()["previous_model_version"] == "t148-v1"


@pytest.mark.parametrize(
    "stand_in, earlier",
    [
        (dict(NEW, formal_model_version="t148-v1"), dict(NEW, formal_model_version="t148-v1")),
        ({"formal_model": "dixon-coles", "formal_model_version": None}, {}),
    ],
    ids=["previous", "original"],
)
def test_a_stand_in_knows_the_rows_it_sent_out_before(stand_in, earlier):
    batch = {**stand_in, **STANDBY}
    # Rows sent out before a standby was named, and by an earlier stand-in run.
    for row in (earlier, formal_row_context(batch)):
        assert frozen_formal_model(row) == frozen_formal_model(batch)


def test_the_archive_still_compares_the_standby(monkeypatch, tmp_path):
    entry = {"batch_id": "one", "generated_utc": AT.isoformat()}
    run = {**NEW, "previous_model_version": "t148-v1", "leagues": {}}
    run["forecasts"] = {"2026-11-06": dict(entry, path="one")}
    monkeypatch.setattr(forecast_archive, "load_batch", lambda *a, **k: {**entry, **NEW})
    with pytest.raises(ValueError, match="正式模型与运行清单不符"):
        forecast_archive._verify_run_content(tmp_path, {}, run)
