"""Show the non-European pool label without changing the old coverage display."""

import pytest

from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_t94_coverage import _catalog
from zucai.db import get_engine, session_scope
from zucai.digest_coverage import sections
from zucai.forecast_coverage import build_coverage
from zucai.predict.pooled import POOL, POOL_FITTING_METHOD


@pytest.mark.parametrize(
    ("name", "method", "pooled", "has_label"),
    [
        ("德国杯", POOL_FITTING_METHOD, True, True),
        ("德国杯", "penaltyblog_slsqp", True, True),
        (POOL, POOL_FITTING_METHOD, True, False),
        ("英超", "penaltyblog_slsqp", False, False),
    ],
)
def test_experimental_pool_status_is_kept_in_coverage(
    scheduled_archive, tmp_path, name, method, pooled, has_label
):
    catalog = _catalog("jc:t17-today")
    candidate = dict(
        catalog[0],
        status="predicted",
        source="jc",
        model_name="dixon-coles",
        p2_label="P2 实验",
        model_definition={"league": name, "fitting_method": method},
        metadata={"pooled": pooled},
        model_probabilities={"h": 0.6, "d": 0.25, "a": 0.15},
    )
    batch = dict(
        mode="prematch",
        generated_utc=NOW.isoformat(),
        as_of_utc=NOW.isoformat(),
        predictions=[candidate],
    )
    engine = get_engine(tmp_path / "seed.db")
    try:
        with session_scope(engine) as session:
            doc = build_coverage(
                session,
                run_id="t116-label",
                as_of=NOW,
                generated=NOW,
                catalog=catalog,
                skipped=(),
                schedule={},
                batches=[batch],
                configured_leagues={"英超"},
            )
    finally:
        engine.dispose()
    row = doc["jc"]["2026-11-03"][0]
    assert row["formal"] and row["baseline"] is None
    assert row.get("p2_label") == ("P2 实验" if has_label else None)
    _, lines = sections(doc, None)
    status = "P2 实验" if has_label else "正式预测"
    assert any(f"| {status} |" in line and "周二001" in line for line in lines)
