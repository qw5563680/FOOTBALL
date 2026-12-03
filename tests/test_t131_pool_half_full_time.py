"""T131: a forecast reads the half-time goal share of the model that produced it."""

import json
import logging
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from test_t69_hafu_integration import DAY, NOW, hafu_environment  # noqa: F401
from test_t116_cup_routing_replay import ADDED_POOL_FIXTURES, CUPS, ROOT, _replay, _seed_archive
from zucai import cloud_predict
from zucai.db import get_engine, session_scope
from zucai.predict import hafu_share
from zucai.predict.derive import hafu
from zucai.predict.pooled import configured_targets
from zucai.report import batch as freeze
from zucai.report.render import _markdown, load_batch, write_report

MISSING_LINE = "场没有半全场"


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    """The whole daily freeze, every configured model, on the T116 synthetic archive."""
    tmp = tmp_path_factory.mktemp("t131-replay")
    config = json.loads((ROOT / "data/model/params.json").read_bytes())
    cup_pools = CUPS.keys() | ADDED_POOL_FIXTURES.keys()
    legacy = {key: entry for key, entry in config["leagues"].items() if key not in cup_pools}
    seed = _seed_archive(tmp, legacy)
    supplied = []

    def recording(*args, **kwargs):
        supplied.append(kwargs["half_share_hints"])
        return freeze.predict_batch(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        # Each synthetic league holds 28 matches. Only the sample threshold is lowered,
        # so that every model stands on its own share and the tiers can be told apart.
        patch.setattr(hafu_share, "MIN_HT_MATCHES", 20)
        patch.setattr(cloud_predict, "predict_batch", recording)
        archive, run, batch = _replay(tmp / "run", seed, tmp / "params.json", config, patch)
    assert supplied and all(hints is supplied[0] for hints in supplied)
    registry = freeze._models(
        [archive / result["model_path"] for result in run["leagues"].values()],
        datetime.fromisoformat(batch["as_of_utc"]),
        tmp / "params.json",
    )
    return SimpleNamespace(
        config=config, archive=archive, run=run, batch=batch, hints=supplied[0], registry=registry
    )


def _predicted(batch):
    return [row for row in batch["predictions"] if row["status"] == "predicted"]


def _expected_block(row, hint):
    return {
        "status": "experimental",
        "probabilities": hafu(np.asarray(row["score_matrix"]), hint["share"]),
        "share": hint["share"],
        "share_tier": hint["tier"],
        "share_ht_matches": hint["ht_matches"],
        "share_ht_goals": hint["ht_goals"],
        "share_full_goals": hint["full_goals"],
    }


def test_pool_fixtures_carry_the_share_of_their_pool(replay):
    routes = configured_targets(replay.config["leagues"])
    # 欧战 and 英格兰杯赛 are pool names that no fixture is ever labelled with.
    assert routes["欧冠"] == "欧战" and routes["英联赛杯"] == "英格兰杯赛"
    rows = {row["league"]: row for row in _predicted(replay.batch)}
    for target in ("欧冠", "英联赛杯", "西国王杯", "德国杯", "意大利杯", "亚冠精英"):
        pool = routes[target]
        record = replay.run["leagues"][pool]
        training = json.loads((replay.archive / record["training_json_path"]).read_bytes())
        own = training["half_share_training"]
        half = rows[target]["half_full_time"]
        assert half["share_tier"] == "pool", target
        assert half["share"] == own["share"], target
        assert half["share_ht_matches"] == own["ht_matches"], target
        assert half["share_ht_goals"] == own["ht_goals"], target
        assert half["share_full_goals"] == own["full_goals"], target
        assert half == _expected_block(rows[target], record["half_share"]), target
        assert "half_full_time_missing" not in rows[target]


def test_league_fixtures_are_written_exactly_as_before(replay):
    routes = configured_targets(replay.config["leagues"])
    checked = 0
    for row in _predicted(replay.batch):
        if routes[row["league"]] != row["league"]:
            continue
        # Before T131 the freeze looked the share up under the fixture's competition.
        # For a fixture named like its model both lookups reach the very same record.
        earlier = replay.hints[row["league"]]
        assert earlier is replay.run["leagues"][row["league"]]["half_share"]
        assert row["half_full_time"] == _expected_block(row, earlier), row["league"]
        assert "half_full_time_missing" not in row
        checked += 1
    assert checked >= 22
    for info in replay.run["forecasts"].values():
        assert MISSING_LINE not in (replay.archive / info["path"] / "report.md").read_text()


def _assert_every_target_reaches_a_share(routes, registry, hints):
    """Scope 3: each competition a configured model forecasts gets that model's share."""
    for target, name in routes.items():
        models = {id(m): m for (_, league), (m, _, _) in registry.items() if league == target}
        assert models, f"{target}：模型 {name} 没有登记这个赛事"
        for model in models.values():
            assert model.league in hints, f"{target}：取不到模型 {model.league} 的半场进球占比"
            share = freeze.half_share_for(hints, model)
            assert share is not None, f"{target}：模型 {model.league} 的半场进球占比不可估计"


def test_every_target_of_every_configured_model_reaches_a_share(replay):
    routes = configured_targets(replay.config["leagues"])
    assert set(replay.run["leagues"]) == set(replay.config["leagues"])
    assert len(routes) > len(replay.config["leagues"])
    _assert_every_target_reaches_a_share(routes, replay.registry, replay.hints)

    # The fault T131 repairs: the share is stored under a name the model does not carry.
    renamed = {("欧冠" if name == "欧战" else name): hint for name, hint in replay.hints.items()}
    with pytest.raises(AssertionError, match="欧冠：取不到模型 欧战"):
        _assert_every_target_reaches_a_share(routes, replay.registry, renamed)
    # A newly configured model that the hints do not cover fails as well.
    stray = SimpleNamespace(league="新杯赛池")
    registry = {**replay.registry, ("jc", "新杯赛"): (stray, {}, None)}
    extended = {**routes, "新杯赛": "新杯赛池"}
    with pytest.raises(AssertionError, match="新杯赛：取不到模型 新杯赛池"):
        _assert_every_target_reaches_a_share(extended, registry, replay.hints)
    with pytest.raises(AssertionError, match="新杯赛：模型 新杯赛池 的半场进球占比不可估计"):
        _assert_every_target_reaches_a_share(extended, registry, {**replay.hints, "新杯赛池": None})
    with pytest.raises(AssertionError, match="新杯赛：模型 新杯赛池 没有登记"):
        _assert_every_target_reaches_a_share(extended, replay.registry, replay.hints)


def _freeze(session, model_path, params, hints):
    return freeze.predict_batch(
        session,
        model_files=[model_path],
        as_of=NOW,
        generated=NOW,
        day=DAY,
        params_file=params,
        persist=False,
        half_share_hints=hints,
    )


@pytest.mark.parametrize(
    ("hints", "reason"),
    [
        ({"英超": None}, freeze.HALF_SHARE_NOT_ESTIMABLE),
        ({"别的模型": None}, freeze.HALF_SHARE_NOT_SUPPLIED),
    ],
)
def test_missing_share_is_logged_marked_and_listed_in_the_report(
    hafu_environment,  # noqa: F811
    tmp_path,
    caplog,
    hints,
    reason,
):
    database, model_path, params, training_share = hafu_environment
    own = {"英超": dict(tier="league", **training_share)}
    engine = get_engine(database)
    with session_scope(engine) as session, caplog.at_level(logging.WARNING, "zucai.report.batch"):
        without = _freeze(session, model_path, params, hints)
        logged = [record.getMessage() for record in caplog.records]
        caplog.clear()
        with_share = _freeze(session, model_path, params, own)
        silent = _freeze(session, model_path, params, None)
        assert not caplog.records
    engine.dispose()
    row = without["predictions"][0]
    assert row["status"] == "predicted" and "half_full_time" not in row
    assert row["half_full_time_missing"] == {"model": "英超", "reason": reason}
    assert logged == [f"fd:999001 没有半全场：模型 英超，{reason}"]
    # The forecast itself does not depend on the derived quantity.
    for key in ("model_probabilities", "score_matrix", "model_version"):
        assert row[key] == with_share["predictions"][0][key] == silent["predictions"][0][key]
    text = _markdown(without)
    assert "半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：" in text
    assert f"- 另有 1 场没有半全场：A vs C（fd:999001，模型 英超：{reason}）。" in text
    assert "half_full_time_missing" not in with_share["predictions"][0]
    assert MISSING_LINE not in _markdown(with_share)
    # A caller that supplies no shares at all keeps the earlier output: no field, no line.
    assert "half_full_time_missing" not in silent["predictions"][0]
    assert "half_full_time" not in silent["predictions"][0]
    assert MISSING_LINE not in _markdown(silent)
    write_report(without, tmp_path / "out")
    reloaded = load_batch(tmp_path / "out" / "forecast.json")
    assert reloaded["predictions"][0]["half_full_time_missing"]["reason"] == reason
    assert MISSING_LINE in (tmp_path / "out" / "report.md").read_text()


def test_marker_cannot_sit_beside_half_full_time(hafu_environment, tmp_path):  # noqa: F811
    database, model_path, params, training_share = hafu_environment
    engine = get_engine(database)
    own = {"英超": dict(tier="league", **training_share)}
    with session_scope(engine) as session:
        batch = _freeze(session, model_path, params, own)
    engine.dispose()
    batch["predictions"][0]["half_full_time_missing"] = {"model": "英超", "reason": "x"}
    with pytest.raises(ValueError, match="half_full_time_missing"):
        write_report(batch, tmp_path / "bad")
