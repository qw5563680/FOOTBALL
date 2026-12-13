"""Exercise the cutoff marker, disclosure, model scoring and independent eligibility."""

import json
from datetime import timedelta
from decimal import Decimal

from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_digest_review_regressions import install
from test_t94_coverage import _catalog
from test_t109_web_facts import Clock, Provider, archive_with_sales
from zucai import cloud_predict, web_facts, web_research_targets
from zucai.cloud_feeds import archive_info
from zucai.db import get_engine, session_scope
from zucai.digest_context import audit_rows, not_yet_on_sale
from zucai.digest_national import national_digest_lines
from zucai.digest_views import _goal_table, jc_sales_day_section
from zucai.forecast_coverage import read_coverage
from zucai.parlay.single_double import eligibility
from zucai.predict.goal_pricing.formal import attach_formal_market
from zucai.report.batch import predict_batch
from zucai.report.render import load_batch
from zucai.scoreboard.paper import paper_fixture_allowed
from zucai.scoreboard.score import score_forecasts
from zucai.scoreboard.weekly_metrics import read_odds


def test_first_pause_and_previous_sale_freeze_different_market_statuses(
    scheduled_archive, tmp_path, monkeypatch
):
    archive, params = scheduled_archive
    first, offered = _catalog("jc:t17-today", "jc:t17-tomorrow")
    paused = [
        dict(r, matchStatus="Selling", sellStatus="2", retained="0") for r in (first, offered)
    ]
    sale = dict(paused[1], sellStatus="1", retained="1")
    earlier = dict(sale, captured_utc=(NOW - timedelta(minutes=10)).isoformat())
    future = dict(
        sale, match_id=first["match_id"], captured_utc=(NOW + timedelta(days=1)).isoformat()
    )
    catalog = [earlier, *paused, future]
    assert not_yet_on_sale(catalog, NOW) == {first["match_id"]}
    install(archive, catalog)
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    run = cloud_predict.run(archive, params, "t190-freeze", sporttery_status="success")
    today, tomorrow = (run["forecasts"][day] for day in ("2026-11-03", "2026-11-04"))
    batch = load_batch(archive / today["path"] / "forecast.json")
    row = next(r for r in batch["predictions"] if r["match_id"] == first["match_id"])
    assert row["status"] == "predicted"
    assert row["jc_sale_status"] == "not_yet_on_sale"
    assert row["market"] is row["market_reference"] is row["ev"] is None
    assert not paper_fixture_allowed(row)
    candidate = json.loads((archive / today["source_versions_path"]).read_bytes())
    other = next(r for r in candidate["predictions"] if r["match_id"] == first["match_id"])
    assert other["jc_sale_status"] == "not_yet_on_sale" and other.get("market") is None
    (previous,) = load_batch(archive / tomorrow["path"] / "forecast.json")["predictions"]
    assert "jc_sale_status" not in previous
    assert previous["market"]["prices"] == {"h": 2.1, "d": 3.3, "a": 3.0}
    assert paper_fixture_allowed(previous)
    coverage = read_coverage(archive, run)
    assert coverage["jc"]["2026-11-03"][0]["jc_sale_status"] == "not_yet_on_sale"
    assert "jc_sale_status" not in coverage["jc"]["2026-11-03"][1]
    lines = _goal_table([row], {"formal_model_version": "test"}, {}, NOW)
    assert any("竞彩未开售，没有赔率" in line and "竞彩未开售 |" in line for line in lines)
    published = dict(
        row,
        generated_utc=NOW.isoformat(),
        published_utc=NOW.isoformat(),
        as_of_utc=NOW.isoformat(),
        mode="prematch",
        batch_id=batch["batch_id"],
    )
    section = jc_sales_day_section(
        paused[:1],
        [],
        {row["match_id"]: published},
        {},
        NOW.date() + timedelta(days=1),
        window={},
    )
    assert any("竞彩未开售" in line for line in section)
    database = tmp_path / "seed.db"
    assert not read_odds(database, [published])
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            attach_formal_market(session, batch)
            assert row["market_reference"] is row["market"] is None
            assert row["market_missing_reason"] == "竞彩未开售，没有赔率"
            options = dict(
                model_files=[archive / run["leagues"]["英超"]["model_path"]],
                as_of=NOW,
                generated=NOW,
                params_file=params,
                persist=False,
            )
            old = predict_batch(session, match_ids=[offered["match_id"]], **options)
            new = predict_batch(
                session,
                match_ids=[first["match_id"], offered["match_id"]],
                jc_not_on_sale={first["match_id"]},
                **options,
            )
            target = next(r for r in new["predictions"] if r["match_id"] == offered["match_id"])
            assert old["predictions"][0]["status"] == "predicted"
            assert json.dumps(old["predictions"][0]).encode() == json.dumps(target).encode()
    finally:
        engine.dispose()
    result = dict(
        row,
        status="finished",
        home_goals=1,
        away_goals=0,
        available_utc=(NOW + timedelta(days=1)).isoformat(),
        available_source="captured",
    )
    scores, _ = score_forecasts([published], {row["match_id"]: result}, [], NOW + timedelta(days=2))
    assert len(scores) == 1 and scores[0]["market"] is None
    assert scores[0]["model"]["probabilities"] == row["model_probabilities"]
    fixture = dict(row, match_id="jc:12345")
    identity = dict(fixture, home_team_id=1, away_team_id=2, status="scheduled")
    assert eligibility(fixture, identity, paused[0], NOW)["reasons"] == ["not_selling"]


def test_paused_web_facts_require_storage_and_obey_budget_and_t70(tmp_path):
    archive = archive_with_sales(tmp_path, [("日职", timedelta(hours=2), True)] * 22)
    clock = Clock()
    feed = archive_info(archive)
    catalog = audit_rows(archive, feed, "jc_catalog", clock(), all_shards=True)
    for row in catalog:
        row.update(sellStatus="2", retained="0")
    catalog[0].update(match_id="jc:999")
    install(archive, catalog)
    assert not web_research_targets.select(archive, clock())
    chosen = web_facts.select_candidates(archive, clock(), [], max_matches=20)
    assert len(chosen) == 20
    assert all(item.match_id != "jc:999" for item in chosen)
    provider = Provider(clock)
    assert web_facts.run(
        archive, "t190", manual=True, max_matches=3, max_cost="0.02", clock=clock, client=provider
    )
    assert len(provider.material) == 1
    batch = json.loads((archive / "scoreboard/web_facts/t190.json").read_bytes())["batch"]
    assert Decimal(batch["budget_used_usd"]) <= Decimal("0.02")


def test_national_digest_includes_paused_official_names():
    row = dict(
        _catalog("jc:t17-today")[0],
        matchStatus="Selling",
        sellStatus="2",
        league="欧国联",
        home="亚美尼亚",
        away="塞浦路斯",
    )
    lines, _ = national_digest_lines(None, {"files": {}}, [row], NOW)
    assert "亚美尼亚" in lines[0] and "塞浦路斯" in lines[0]
