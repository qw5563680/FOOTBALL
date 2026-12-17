"""Adapt the shared goal-pricing calculation for a frozen formal prediction batch."""

import argparse
import inspect
import json
import logging
from collections import Counter
from datetime import UTC, datetime, timedelta
from math import exp, fsum
from pathlib import Path
from time import perf_counter

from sqlalchemy import inspect as inspect_sqlite

from zucai.absences import record_formal_usage
from zucai.forecast_kickoff import REASONS
from zucai.models import Match, Odds
from zucai.predict.base import utc
from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION, daily
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t170_snapshot import PeopleSnapshotError, restore_people_snapshot
from zucai.predict.goal_pricing.technical import (
    TechnicalRestoreError,
    _LocalRelease,
    restore_technical_database,
)
from zucai.predict.model_definitions import FROZEN_DEFINITION_FIELDS
from zucai.report.batch import BACKUP_NO_MARKET, HALF_SHARE_NOT_ESTIMABLE, JC_NOT_ON_SALE, _market
from zucai.sources.base import _atomic_write
from zucai.stats_release import ReleaseStore

LOG = logging.getLogger(__name__)
ABSENCE_VERSION = "t148-v1"
FORMAL_TRAINING_KEY = MODEL_NAME
_INELIGIBLE = {
    "输入清单与已核实的比赛身份、主客或时间不一致": "fixture_identity_mismatch",
    "当前场次状态不适用于赛前预测": "fixture_not_eligible",
}
_REASONS = {
    "missing_identity": "未找到已核实比赛ID",
    "not_before_kickoff": "预测截点时已开赛",
    **REASONS,
    "competition_not_in_training": "本赛事没有截点前的训练比赛",
    **{code: detail for detail, code in _INELIGIBLE.items()},
}
_EXPERIMENT = {"p2_ready": False, "p2_label": "实验", "paper_eligible": False}


class FormalGoalPricingError(ValueError):
    def __init__(self, reason_code, message):
        super().__init__(message)
        self.reason_code = reason_code


def _supports_absences():
    return "absences" in inspect.signature(daily.build_attachments).parameters


def _require_version(version, version_parameters=None):
    from zucai.predict.goal_pricing.version_parameters import (
        VERSION,
        read_version_parameters,
        validate_version_parameters,
    )

    if isinstance(version, str) and VERSION.fullmatch(version):
        try:
            if version_parameters is None:
                document = read_version_parameters(version).document
            else:
                document = validate_version_parameters(version_parameters["document"], version)
        except FileNotFoundError as exc:
            raise FormalGoalPricingError(
                "goal_pricing_parameters_missing", "新版本参数文件缺失"
            ) from exc
        except (OSError, KeyError, ValueError, TypeError) as exc:
            raise FormalGoalPricingError(
                "goal_pricing_parameters_invalid", "新版本参数文件校验失败"
            ) from exc
        return document.get("metric_profile")
    if version != MODEL_VERSION and (version != ABSENCE_VERSION or not _supports_absences()):
        raise FormalGoalPricingError(
            "goal_pricing_version_unavailable", f"尚无可用的进球定价版本 {version}"
        )


def _selected_model(document, requested_version):
    choice = document if requested_version == MODEL_VERSION else document.get("absence_variant")
    if (
        not choice
        or choice.get("model_version") != requested_version
        or choice["status"] != "complete"
    ):
        raise FormalGoalPricingError(
            "goal_pricing_version_unavailable", f"本班没有完成进球定价版本 {requested_version}"
        )
    return choice


def _model_metadata(document, history, model, version):
    sources = Counter(row["source"] for row in history)
    availability = Counter(row["available_source"] for row in history)
    metadata = {
        "model_name": MODEL_NAME,
        "model_version": version,
        "league": FORMAL_TRAINING_KEY,
        "sources": sorted(sources),
        "training_source_counts": dict(sources),
        "prediction_leagues": sorted(model.league_index),
        "model_as_of_utc": document["as_of_utc"],
        "training_games": document["training_matches"],
        "last_available_utc": max(row["available_utc"] for row in history).isoformat(),
        "availability_basis": next(iter(availability)) if len(availability) == 1 else "mixed",
        "assumed_training_share": availability["assumed"] / len(history),
        "params_sha256": document["params_sha256"],
        "training_database_sha256": document["database_sha256"],
        "technical_manifest_sha256": document["technical_manifest_sha256"],
        "technical_training_matches": document["technical_training_matches"],
        **_EXPERIMENT,
    }
    if "people_manifest_sha256" in document:
        metadata["people_manifest_sha256"] = document["people_manifest_sha256"]
    return metadata


def _team_strengths(row, model, mean_attack, mean_defense):
    fields = {
        "method": "goal_pricing_relative_to_fitted_average",
        "fitted_teams": len(model.team_index),
    }
    for side in ("home", "away"):
        index = model.team_index.get(row[f"{side}_id"])
        attack = float(model.attack[index]) if index is not None else 0.0
        defense = float(model.defense[index]) if index is not None else 0.0
        fields[f"{side}_attack_index"] = 100 * exp(attack - mean_attack)
        fields[f"{side}_defence_index"] = 100 * exp(mean_defense - defense)
        fields[f"{side}_expected_goals"] = row[f"expected_{side}_goals"]
        fields[f"{side}_default_strength"] = index is None
    return fields


def _formal_row(base, row, model, means, version):
    # Do not carry the empty Dixon-Coles shell's model definition into the new model.
    remove = {
        *FROZEN_DEFINITION_FIELDS,
        "expected_definition",
        "definition_unavailable_reason",
        "market_reference",
        "market_missing_reason",
    }
    result = {key: value for key, value in base.items() if key not in remove}
    reason = row["reason_code"]
    result.update(
        **_EXPERIMENT,
        model_name=MODEL_NAME,
        model_version=version,
        model_training_matches=row["training_matches"],
        status="excluded" if reason else "predicted",
        reason=_REASONS[reason] if reason else None,
        reason_code=reason,
    )
    if "absences" in row:
        result["absences"] = row["absences"]
    for key in ("t164_inputs", "t164_fit", "t170_inputs"):
        if key in row:
            result[key] = row[key]
    if reason:
        return result
    grid = row["score_matrix"]
    scores = sorted(
        ((h, a) for h, home in enumerate(grid) for a in range(len(home))),
        key=lambda pair: (-grid[pair[0]][pair[1]], *pair),
    )[:5]
    prior = row["uses_league_prior"]
    result.update(
        probability_type="P2",
        model_probabilities=row["probabilities"]["had"],
        score_matrix=grid,
        team_strengths=_team_strengths(row, model, *means),
        top_scores=[{"score": f"{h}:{a}", "probability": grid[h][a]} for h, a in scores],
        metadata={
            "unknown_team_prior": any(prior.values()),
            "home_unknown_team": prior["home"],
            "away_unknown_team": prior["away"],
            "prior_method": "goal_pricing_league_average",
        },
        market=None,
        ev=None,
        experimental_blend=None,
    )
    if share := row["half_share"]:
        result["half_full_time"] = {
            "status": "experimental",
            "probabilities": row["probabilities"]["hafu"],
            "share": share["share"],
            "share_tier": share["tier"],
            "share_ht_matches": share["ht_matches"],
            "share_ht_goals": share["ht_goals"],
            "share_full_goals": share["full_goals"],
        }
    else:
        result["half_full_time_missing"] = {"model": MODEL_NAME, "reason": HALF_SHARE_NOT_ESTIMABLE}
    return result


def build_formal_batches(
    database,
    batches,
    run_id,
    *,
    technical,
    code_sha,
    requested_version,
    technical_restore_seconds=None,
    generated_utc=None,
    absences=None,
    version_parameters=None,
    people_snapshot=None,
):
    """Calculate an attachment once, then build the formal projection of one available version."""
    _require_version(requested_version, version_parameters)
    fitted_models = {}

    def fitted(cutoff, history, model):
        fitted_models[cutoff] = (history, model)

    exclusions = {
        batch["batch_id"]: daily.frozen_exclusions(batch)
        | {
            row["match_id"]: _INELIGIBLE[row["reason"]]
            for row in batch["predictions"]
            if row.get("reason") in _INELIGIBLE
        }
        for batch in batches
    }
    builder, extra = daily.build_attachments, {}
    if requested_version not in (MODEL_VERSION, ABSENCE_VERSION):
        from zucai.predict.goal_pricing import t164_daily

        builder = t164_daily.build_attachments
        extra = dict(requested_version=requested_version, version_parameters=version_parameters)
        if people_snapshot is not None:
            extra["people_snapshot"] = people_snapshot
    documents = builder(
        database,
        batches,
        run_id,
        code_sha=code_sha,
        formal_seconds=None,
        technical=technical,
        technical_restore_seconds=technical_restore_seconds,
        generated_utc=generated_utc,
        on_fitted=fitted,
        exclusions=exclusions,
        **({"absences": absences} if _supports_absences() else {}),
        **extra,
    )
    formal = {}
    for batch in batches:
        batch_id = batch["batch_id"]
        document = documents[batch_id]
        selected = _selected_model(document, requested_version)
        history, model = fitted_models[utc(batch["as_of_utc"])]
        means = tuple(fsum(values) / len(values) for values in (model.attack, model.defense))
        by_id = {row["match_id"]: row for row in selected["predictions"]}
        frozen = dict(batch)
        frozen.pop("model_definition_schema", None)
        frozen.pop("metric_profile", None)
        frozen["formal_model"], frozen["formal_model_version"] = MODEL_NAME, requested_version
        metric_profile = (document.get("version_parameters") or {}).get("metric_profile")
        if metric_profile == FULL_METRIC_PROFILE:
            frozen["metric_profile"] = metric_profile
        frozen["models"] = [_model_metadata(document, history, model, requested_version)]
        frozen["predictions"] = [
            _formal_row(row, by_id[row["match_id"]], model, means, requested_version)
            for row in batch["predictions"]
        ]
        formal[batch_id] = frozen
    return formal, documents


def attach_formal_market(session, batch):
    """Add the existing frozen market reference after the goal calculation is complete."""
    cutoff = utc(batch["as_of_utc"])
    has_odds = inspect_sqlite(session.connection()).has_table(Odds.__tablename__)
    for row in batch["predictions"]:
        match = session.get(Match, row["match_id"])
        if match is None:
            continue
        market = None
        if row.get("reason_code") in REASONS:
            missing = REASONS[row["reason_code"]]
        elif row.get("jc_backup"):
            missing = BACKUP_NO_MARKET
        elif row.get("jc_sale_status") == "not_yet_on_sale":
            missing = JC_NOT_ON_SALE
        elif utc(match.kickoff_utc) <= cutoff:
            missing = "预测截点时已开赛"
        elif row.get("sfc_only"):
            missing = "14 场补充预测不读取市场报价"
        elif not has_odds:
            missing = "没有采集到胜平负报价（未开售或未采集）"
        else:
            market, missing = _market(session, match, cutoff)
        row["market_reference"], row["market_missing_reason"] = market, missing
        if row["status"] == "predicted":
            row["market"] = market


def _capture_absences(database, batches, run_id, *, generated_utc=None, allow_at_cutoff=False):
    from zucai.absences import make_apif_document
    from zucai.parlay import archive as parlay_archive

    # The common reader is exclusive on microsecond archive timestamps. Read
    # through the fit timestamp in FULL, then validate against the actual batch.
    lookup = (
        [
            dict(batch, as_of_utc=(utc(batch["as_of_utc"]) + timedelta(microseconds=1)).isoformat())
            for batch in batches
        ]
        if allow_at_cutoff
        else batches
    )
    if capture_views := getattr(parlay_archive, "capture_injury_views", None):
        captures, catalogue = capture_views(database, lookup, catalogue_scope=True)
    else:
        captures, catalogue = parlay_archive.capture_injuries(database, lookup), {}
    completed = generated_utc or datetime.now(UTC)
    return {
        batch["batch_id"]: make_apif_document(
            batch,
            run_id,
            captures.get(batch["batch_id"], {}) | catalogue.get(batch["batch_id"], {}),
            generated_utc=completed,
            **({"allow_at_cutoff": True} if allow_at_cutoff else {}),
        )
        for batch in batches
    }


def compute_request(request, *, release=None):
    """Run in a private directory so the caller can bound all download and fit work."""
    from zucai.predict.goal_pricing.version_parameters import is_turnover_version

    started = perf_counter()
    version = request["requested_version"]
    metric_profile = _require_version(version, request.get("version_parameters"))
    if release is None and (cache := request.get("shard_cache")) is not None:
        release = _LocalRelease(Path(cache))
    database = Path(request["restored_database"])
    technical = restore_technical_database(
        request["database"],
        database,
        request["technical_manifest"],
        expected_database_sha256=request["database_sha256"],
        expected_manifest_sha256=request["technical_manifest_sha256"],
        release=release,
        shard_cache=request.get("shard_cache"),
    )
    restore_seconds = perf_counter() - started
    batches, run_id = request["batches"], request["run_id"]
    details = {}
    if is_turnover_version(version):
        details["people_snapshot"] = restore_people_snapshot(
            database,
            Path(request["technical_manifest"]).parent.parent,
            release=release if release is not None else ReleaseStore(),
            shard_cache=request.get("shard_cache"),
            expected_feed_sha256=request["feed_manifest_sha256"],
            daily_cutoff=min(utc(batch["as_of_utc"]) for batch in batches),
        )
    absences = request.get("absences")
    if _supports_absences() and absences is None:
        absences = _capture_absences(
            database,
            batches,
            run_id,
            generated_utc=request.get("generated_utc"),
            **({"allow_at_cutoff": True} if metric_profile == FULL_METRIC_PROFILE else {}),
        )
    formal, documents = build_formal_batches(
        database,
        batches,
        run_id,
        technical=technical,
        code_sha=request["code_sha"],
        requested_version=version,
        technical_restore_seconds=restore_seconds,
        generated_utc=request.get("generated_utc"),
        absences=absences,
        **(
            {"version_parameters": request["version_parameters"]}
            if "version_parameters" in request
            else {}
        ),
        **details,
    )
    return {
        "formal_batches": formal,
        "goal_pricing_documents": documents,
        "absences_documents": {
            batch_id: record_formal_usage(absences[batch_id], batch)
            for batch_id, batch in formal.items()
            if batch_id in (absences or {})
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.out.exists() or args.out.is_symlink():
        raise FileExistsError(args.out)
    try:
        result = compute_request(json.loads(args.request.read_bytes()))
    except (TechnicalRestoreError, PeopleSnapshotError, FormalGoalPricingError) as exc:
        LOG.warning("进球定价正式计算未完成（%s）：%s", exc.reason_code, exc)
        result = {"reason_code": exc.reason_code}
    _atomic_write(
        args.out, (json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n").encode()
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
