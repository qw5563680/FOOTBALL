"""Run trusted trained models against an explicit, frozen pre-match input set."""

import hashlib
import json
import logging
import math
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from zucai.market_reference import MARKET_OPERATOR, MARKET_REFERENCE_VERSION, MARKET_SUPPLIER
from zucai.models import Match, Odds, Prediction, Team
from zucai.predict.base import allows_fixture_source, model_sources, report_fixture_sources, utc
from zucai.predict.derive import had, hafu
from zucai.predict.dixon_coles import DixonColes, InsufficientHistory
from zucai.predict.model_definitions import (
    DEFINITION_FIELDS,
    FROZEN_DEFINITION_FIELDS,
    T63_LEAGUES,
    entry_definition_metadata,
)
from zucai.predict.national_teams import NATIONAL_TRAINING
from zucai.predict.parameters import model_readiness, read_parameters
from zucai.predict.pooled import model_targets
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)

BACKUP_NO_MARKET = "500 网备用赛程没有官方报价"
JC_NOT_ON_SALE = "竞彩未开售，没有赔率"
HALF_SHARE_NOT_ESTIMABLE = "半场进球占比不可估计"
HALF_SHARE_NOT_SUPPLIED = "没有取到该模型的半场进球占比"


def _models(paths, as_of, params_file=None, *, allow_empty=False, sfc_only=False):
    registry = {}
    for path in paths:
        path = Path(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        model = DixonColes.load(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("模型文件在载入期间发生变化")
        sources = model_sources(model)
        keys = [
            (source, league)
            for source in report_fixture_sources(model, sfc_only=sfc_only)
            for league in model_targets(model)
        ]
        if any(key in registry for key in keys):
            raise ValueError("同一来源/联赛提供了多个模型，请明确选择一个版本")
        error = None
        if utc(model.as_of) > as_of:
            error = "模型训练截点晚于本次预测截点"
        elif utc(model.latest_available) >= utc(model.as_of):
            error = "模型使用了训练截点后才可知的结果"
        meta = {
            "model_name": "dixon-coles",
            "model_version": digest,
            "artifact_sha256": digest,
            "artifact_name": path.name,
            "sources": sources,
            "training_source_counts": getattr(model, "training_source_counts", None),
            "league": model.league,
            "model_as_of_utc": utc(model.as_of).isoformat(),
            "training_games": int(model.training_rows),
            "last_available_utc": utc(model.latest_available).isoformat(),
            "availability_basis": getattr(model, "availability_basis", "unknown"),
            "assumed_training_share": getattr(model, "assumed_training_share", None),
        }
        meta.update(model_readiness(model, as_of=as_of, params_file=params_file))
        if getattr(model, "pooled", False):
            meta.update(
                pooled=True,
                fitting_method=model.fitting_method,
                prediction_leagues=model_targets(model),
                training_leagues=model.training_leagues,
                training_league_scope=model.training_league_scope,
            )
        if national := getattr(model, NATIONAL_TRAINING, None):
            meta.update(
                national_team_training=national,
                national_training_scope_sha256=model.national_training_scope_sha256,
                model_label="国家队模型",
            )
        meta["parameter_provenance"] = dict(getattr(model, "parameter_provenance", {}))
        meta["parameter_provenance"].setdefault("params_path", meta["params_path"])
        meta["parameter_provenance"].update({key: meta[key] for key in DEFINITION_FIELDS})
        for key in keys:
            registry[key] = (model, meta, error)
    if not registry and not allow_empty:
        raise ValueError("请提供至少一个本项目训练的可信模型文件")
    return registry


def half_share_for(half_share_hints, model):
    """T131: the share belongs to the model that produced the forecast.

    A pool forecasts several competitions under its own name, so the fixture's
    competition is never the key.
    """
    return (half_share_hints or {}).get(model.league)


MARKET_SOURCE_QUOTE_TIME_MISSING = "来源未提供"
MARKET_OPENING_MISSING = "来源未提供初盘"


def _market(session, match, cutoff):
    """Versioned market reference (T71): one operator, one snapshot, three decimal odds.

    Returns ``(market, missing_reason)``; exactly one of the two is not None.
    The adopted snapshot is the LAST complete had snapshot whose project
    collection time is not later than the batch prediction cutoff. Duplicate
    collections collapse onto the same snapshot id and are never double-counted.
    """
    all_rows = session.scalars(
        select(Odds).where(
            Odds.match_id == match.match_id,
            Odds.pool == "had",
            Odds.line == 0,
            Odds.snapshot_utc < match.kickoff_utc,
        )
    )
    snapshots = defaultdict(dict)
    for row in all_rows:
        if row.selection in "hda" and len(row.selection) == 1:
            snapshots[row.snapshot_utc][row.selection] = row.price
    if not snapshots:
        return None, "没有采集到胜平负报价（未开售或未采集）"
    first_capture = min(snapshots)
    complete = {
        stamp: prices
        for stamp, prices in snapshots.items()
        if set(prices) == {"h", "d", "a"}
        and all(math.isfinite(p) and p > 1 for p in prices.values())
    }
    if not complete:
        return None, "报价不完整"
    eligible = session.scalars(
        select(Odds.snapshot_utc).where(
            Odds.match_id == match.match_id,
            Odds.pool == "had",
            Odds.line == 0,
            Odds.snapshot_utc < match.kickoff_utc,
            Odds.snapshot_utc <= cutoff,
        )
    )
    adopted = [stamp for stamp in eligible if stamp in complete]
    if not adopted:
        return None, "采集晚于截点"
    stamp = max(adopted)
    prices = complete[stamp]
    inverse = {key: 1 / prices[key] for key in "hda"}
    total = sum(inverse.values())
    return {
        "prices": prices,
        "snapshot_utc": stamp,
        "probabilities": {key: inverse[key] / total for key in "hda"},
        "type": "P3",
        "source": "stored_had_snapshot",
        "execution_verified": False,
        "method_version": MARKET_REFERENCE_VERSION,
        "operator": MARKET_OPERATOR,
        "supplier": MARKET_SUPPLIER,
        "source_quote_time": MARKET_SOURCE_QUOTE_TIME_MISSING,
        "collected_utc": stamp,
        "snapshot_id": stamp,
        "return_rate": 1 / total,
        "first_capture_utc": first_capture,
        "opening_odds": MARKET_OPENING_MISSING,
    }, None


def _save(session, match_id, name, version, probs, grid, batch):
    session.add(
        Prediction(
            match_id=match_id,
            model_name=name,
            model_version=version,
            p_home=probs["h"],
            p_draw=probs["d"],
            p_away=probs["a"],
            score_matrix=grid.tolist(),
            created_utc=batch["generated_utc"],
            batch_id=batch["batch_id"],
            mode=batch["mode"],
            as_of_utc=batch["as_of_utc"],
        )
    )


def predict_batch(
    session: Session,
    *,
    model_files: list[Path],
    as_of: datetime,
    generated: datetime,
    replay: bool = False,
    day: date | None = None,
    match_ids: list[str] | None = None,
    sfc_only_ids=(),
    market_weight: float = 0,
    expected_identities: dict | None = None,
    params_file=None,
    persist: bool = True,
    allow_empty: bool = False,
    prospective_evidence: dict | None = None,
    half_share_hints: dict | None = None,
    jc_backup: dict | None = None,
    jc_not_on_sale=(),
    include_market: bool = True,
) -> dict:
    """Freeze probabilities; scheduled jobs may opt into read-only or empty batches."""
    cutoff, created = utc(as_of), utc(generated)
    if cutoff > created:
        raise ValueError("预测截点不能晚于真实生成时间")
    if not replay and cutoff != created:
        raise ValueError("历史截点必须显式启用回放 --replay")
    if (day is None) == (match_ids is None):
        raise ValueError("按开球日期或比赛ID清单选择一种输入")
    if match_ids is not None and (
        (not match_ids and not allow_empty) or len(set(match_ids)) != len(match_ids)
    ):
        raise ValueError("比赛ID清单不能为空或重复")
    sfc_only = set(sfc_only_ids)
    if sfc_only and (match_ids is None or not sfc_only.issubset(match_ids)):
        raise ValueError("14 场补充范围须属于已请求的显式比赛ID")
    if not math.isfinite(market_weight) or not 0 <= market_weight <= 1:
        raise ValueError("市场实验权重必须在0至1之间")
    if sfc_only and market_weight:
        raise ValueError("14 场补充预测不能用于市场混合实验")
    registry = _models(
        model_files, cutoff, params_file, allow_empty=allow_empty, sfc_only=bool(sfc_only)
    )
    ordinary_registry = (
        {
            key: candidate
            for key, candidate in registry.items()
            if key[0] in report_fixture_sources(candidate[0])
        }
        if sfc_only
        else registry
    )
    entries = read_parameters(params_file)[0]["leagues"]
    if day is not None:
        start = datetime.combine(day, time(), BEIJING)
        keys = list(
            session.scalars(
                select(Match.match_id)
                .where(Match.kickoff_utc >= start, Match.kickoff_utc < start + timedelta(days=1))
                .order_by(Match.kickoff_utc, Match.match_id)
            )
        )
    else:
        keys = list(match_ids)
    if not keys and not allow_empty:
        raise ValueError("指定范围没有已核实的比赛")
    batch = {
        "schema_version": 2,
        "model_definition_schema": 1,
        "batch_id": uuid4().hex,
        "generated_utc": created.isoformat(),
        "as_of_utc": cutoff.isoformat(),
        "mode": "historical_replay" if replay else "prematch",
        "probability_type": "P2",
        "validation_status": "league_gated",
        "bet_allowed": False,
        "input": {
            "match_ids": keys,
            "kickoff_date_beijing": day.isoformat() if day else None,
            "market_weight": market_weight,
            "expected_identities": expected_identities or {},
        },
        "models": list({id(item[0]): item[1] for item in registry.values()}.values()),
        "predictions": [],
    }
    for key in keys:
        item = {"match_id": key, "status": "excluded", "reason": None}
        if key in sfc_only:
            item["sfc_only"] = True
        batch["predictions"].append(item)
        match = session.get(Match, key)
        if match is None:
            item["reason"] = "未找到已核实比赛ID"
            continue
        item.update(
            {
                "source": match.source,
                "league": match.league,
                "jc_num": match.jc_num,
                "home": session.get(Team, match.home_team_id).name,
                "away": session.get(Team, match.away_team_id).name,
                "kickoff_utc": match.kickoff_utc,
                "kickoff_beijing": utc(match.kickoff_utc).tz_convert(BEIJING).isoformat(),
            }
        )
        backup = (jc_backup or {}).get(key)
        if backup:
            item["jc_backup"] = backup
            market, market_missing_reason = None, BACKUP_NO_MARKET
        elif key in jc_not_on_sale:
            item["jc_sale_status"] = "not_yet_on_sale"
            market, market_missing_reason = None, JC_NOT_ON_SALE
        elif key in sfc_only:
            market, market_missing_reason = None, "14 场补充预测不读取市场报价"
        elif include_market:
            market, market_missing_reason = _market(session, match, cutoff)
        else:
            market, market_missing_reason = None, None
        item["market_reference"] = market
        item["market_missing_reason"] = market_missing_reason
        selected_registry = registry if key in sfc_only else ordinary_registry
        scope = selected_registry.get((match.source, match.league))
        compatible = {
            id(candidate[0]): candidate
            for candidate in selected_registry.values()
            if match.league in model_targets(candidate[0])
        }
        attributed = scope or (next(iter(compatible.values())) if len(compatible) == 1 else None)
        if (
            scope is None
            and key in sfc_only
            and attributed is not None
            and allows_fixture_source(attributed[0], match.source, sfc_only=True)
        ):
            scope = attributed
        if attributed is not None:
            provenance = attributed[1]
            item.update(
                {
                    key: provenance[key]
                    for key in (
                        "model_name",
                        "model_version",
                        "p2_ready",
                        "p2_label",
                        *FROZEN_DEFINITION_FIELDS,
                    )
                }
            )
        else:
            item.update(
                p2_ready=False,
                p2_label="实验" if match.league in T63_LEAGUES else "P2 实验",
                paper_eligible=False,
                model_version=None,
            )
            entry = entries.get(match.league, {})
            if entry.get("sources"):
                definition = entry_definition_metadata(match.league, entry)
                item.update(
                    **definition,
                    expected_definition=True,
                    model_name=definition["model_definition"]["model_family"],
                )
            else:
                item["definition_unavailable_reason"] = "未配置该联赛明确的训练来源与模型定义"
        expected = (expected_identities or {}).get(key, {})
        if any(
            (utc(value) != utc(item[field]) if field == "kickoff_utc" else value != item[field])
            for field, value in expected.items()
        ):
            item["reason"] = "输入清单与已核实的比赛身份、主客或时间不一致"
            continue
        if utc(match.kickoff_utc) <= cutoff:
            item["reason"] = "预测截点时已开赛"
            item["market_reference"] = None
            if not backup:
                item["market_missing_reason"] = "预测截点时已开赛"
            continue
        if match.status == "cancelled" or (match.status != "scheduled" and not replay):
            item["reason"] = "当前场次状态不适用于赛前预测"
            continue
        if scope is None:
            item["reason"] = "缺少同来源同联赛的模型"
            continue
        model, provenance, error = scope
        if error:
            item["reason"] = error
            continue
        try:
            grid, metadata = model.predict_with_metadata(item, as_of=cutoff)
            probs = had(grid)
        except (InsufficientHistory, ValueError) as exc:
            item["reason"] = str(exc)
            continue
        try:
            # Display only: a failure here must not cost the forecast itself.
            strengths = model.team_strengths(item["home"], item["away"], sfc_only=key in sfc_only)
        except (AttributeError, KeyError, ValueError):
            strengths = None
        market = item["market_reference"]
        market_missing_reason = item["market_missing_reason"]
        if market_weight and market is None:
            raise ValueError(f"{key} 缺少完整赛前SP，不能执行显式市场混合实验")
        item.update(
            {
                "status": "predicted",
                "reason": None,
                "probability_type": "P2",
                "model_name": "dixon-coles",
                "model_version": provenance["model_version"],
                "p2_ready": provenance["p2_ready"],
                "p2_label": provenance["p2_label"],
                "model_probabilities": probs,
                "score_matrix": grid.tolist(),
                "metadata": metadata,
                "team_strengths": strengths,
                "top_scores": [
                    {"score": f"{h}:{a}", "probability": float(grid[h, a])}
                    for h, a in sorted(
                        np.ndindex(grid.shape), key=lambda pair: (-grid[pair], pair)
                    )[:5]
                ],
                "market": market,
                "market_missing_reason": market_missing_reason,
                "ev": {key: probs[key] * market["prices"][key] - 1 for key in "hda"}
                if market
                else None,
                "experimental_blend": None,
            }
        )
        hint = half_share_for(half_share_hints, model)
        if hint is not None:
            item["half_full_time"] = {
                "status": "experimental",
                "probabilities": hafu(grid, hint["share"]),
                "share": hint["share"],
                "share_tier": hint["tier"],
                "share_ht_matches": hint["ht_matches"],
                "share_ht_goals": hint["ht_goals"],
                "share_full_goals": hint["full_goals"],
            }
        elif half_share_hints is not None:
            # Only the daily freeze supplies hints; other callers stay silent as before.
            missing = (
                HALF_SHARE_NOT_ESTIMABLE
                if model.league in half_share_hints
                else HALF_SHARE_NOT_SUPPLIED
            )
            item["half_full_time_missing"] = {"model": model.league, "reason": missing}
            LOG.warning("%s 没有半全场：模型 %s，%s", key, model.league, missing)
        if persist:
            _save(session, key, "dixon-coles", provenance["model_version"], probs, grid, batch)
        if market_weight and market:
            blend_version = hashlib.sha256(
                json.dumps(
                    {
                        "base_model_version": provenance["model_version"],
                        "market_weight": market_weight,
                        "market": market,
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            combined = {
                key: (1 - market_weight) * probs[key] + market_weight * market["probabilities"][key]
                for key in "hda"
            }
            # Preserve the model's conditional score distribution within each outcome.
            home, away = np.indices(grid.shape)
            blended = grid.copy()
            for outcome, mask in (("h", home > away), ("d", home == away), ("a", home < away)):
                if probs[outcome] <= 0:
                    raise ValueError("零概率赛果无法重标比分分布，未写入混合结果")
                blended[mask] *= combined[outcome] / probs[outcome]
            item["experimental_blend"] = {
                "model_name": "dixon-coles+market",
                "model_version": blend_version,
                "market_weight": market_weight,
                "market_dependent": True,
                "probabilities": combined,
                "score_distribution_method": "outcome_reweighted_model_conditionals",
            }
            if persist:
                _save(
                    session,
                    key,
                    "dixon-coles+market",
                    blend_version,
                    combined,
                    blended,
                    batch,
                )
    if persist:
        session.flush()
    from zucai.scoreboard.evidence import annotate_batch

    annotate_batch(batch, prospective_evidence)
    return batch
