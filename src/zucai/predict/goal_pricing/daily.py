"""Produce and reproduce frozen T142 background predictions from a static database."""

import argparse
import hashlib
import json
import logging
import math
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from zucai.absences import LISTED, batch_match_ids, validate_apif_document
from zucai.forecast_kickoff import CODES, REASONS, check_attachment_kickoffs
from zucai.predict.base import utc
from zucai.predict.derive import crs
from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import (
    AbsenceFitError,
    Parameters,
    _side_features,
    fit,
    fit_earned_goals,
    fit_pair,
    prepare,
)
from zucai.predict.goal_pricing.national_targets import (
    ROUTE,
    route_national_target,
    valid_national_route,
)
from zucai.predict.goal_pricing.new_teams import FIELD as NEW_TEAM
from zucai.predict.goal_pricing.new_teams import valid_evidence
from zucai.predict.goal_pricing.technical import (
    TECHNICAL_RESTORE_REASONS,
    TechnicalRestoreError,
    read_technical_inputs,
)
from zucai.stats_archive import ROW_TABLES

LOG = logging.getLogger(__name__)
DEFAULT_PARAMS = Path(__file__).resolve().parents[4] / "data/model/goal_pricing.json"
EXPERIMENT_STATUS = "实验未验证"
ABSENCE_VERSION = "t148-v1"
_MODEL = {"model_name": MODEL_NAME, "model_version": MODEL_VERSION}
_FORMAL_EXCLUSION_REASONS = {"fixture_identity_mismatch", "fixture_not_eligible", *REASONS}
_ROW_REASONS = {
    "missing_identity",
    "not_before_kickoff",
    "competition_not_in_training",
    *_FORMAL_EXCLUSION_REASONS,
}
_STAGE_REASONS = {"timeout", "memory", "failed", "publication_failed"}
_LEGACY_TIMING_FIELDS = {"read", "fit", "predict", "formal_train_predict"}
_TECHNICAL_FIELDS = {"technical_manifest_sha256", "technical_rows", "technical_training_matches"}
_PARAMETER_FIELDS = {"half_life_days", "mix", "shrink", "season_discount", "coach_discount"}
_PROBABILITY_KEYS = {
    "had": set("hda"),
    "crs": set(crs([[1.0]])),
    "ttg": set("0123456") | {"7+"},
    "hafu": {half + full for half in "hda" for full in "hda"},
}
_DOCUMENT_FIELDS = {
    "schema_version",
    "batch_id",
    "run_id",
    "as_of_utc",
    "generated_utc",
    "status",
    "reason_code",
    "training_matches",
    "params_sha256",
    "database_sha256",
    "code_sha",
    "timings_seconds",
    "predictions",
    *_MODEL,
}
_ROW_FIELDS = {
    "match_id",
    "league",
    "home",
    "away",
    "home_id",
    "away_id",
    "kickoff_utc",
    "as_of_utc",
    "status",
    "reason_code",
    "validation_status",
    "bet_allowed",
    "training_matches",
    "uses_league_prior",
    "score_matrix",
    "expected_home_goals",
    "expected_away_goals",
    "probabilities",
    "half_share",
    "half_share_reason_code",
    *_MODEL,
}
_VARIANT_FIELDS = {"model_version", "status", "reason_code", "training_absence_rows", "predictions"}
_ABSENCE_SIDE_FIELDS = {
    "missing_n",
    "effective_missing_n",
    "source",
    "captured_utc",
    "expected_goals_delta",
}
_FORECAST_VALUES = {"score_matrix", "expected_home_goals", "expected_away_goals", "probabilities"}
_NO_LIST = "没查到名单，未调整"


def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{size}}}", value) is not None


def frozen_exclusions(batch):
    result = {}
    for row in batch["predictions"]:
        reason = row.get("reason_code") or CODES.get(row.get("reason"))
        if reason in _FORMAL_EXCLUSION_REASONS:
            result[row["match_id"]] = reason
    return result


def _matches(batch):
    # The frozen file supplies membership and a display fallback for a missing database ID.
    # Team IDs and all usable model identity come only from the same frozen database.
    result = {}
    for field in ("exclusions", "predictions"):
        for row in batch.get(field, ()):
            if row.get("match_id"):
                result[row["match_id"]] = row
    return result


def _load_parameters(path):
    content = Path(path).read_bytes()
    config = json.loads(content)
    if (
        config.get("model_version") != MODEL_VERSION
        or not _hex(config.get("selection_sha256"), 64)
        or config.get("selection_source") != "reports/t142-goal-pricing/"
        or config["parameters"].keys() != _PARAMETER_FIELDS
    ):
        raise ValueError("进球定价参数版本或选参出处无效")
    return Parameters(**config["parameters"]), hashlib.sha256(content).hexdigest()


def _cutoff_model(corpus, cutoff, parameters, earned, technical, *, with_absences):
    history = corpus.view(cutoff)
    counts = Counter(row[f"{side}_id"] for row in history for side in ("home", "away"))
    monthly = cutoff.normalize().replace(day=1)
    if monthly not in earned:
        month_history = corpus.view(monthly, with_schedule=False)
        earned[monthly] = fit_earned_goals(month_history, cutoff=monthly)
    monthly_fit = earned[monthly]
    technical_matches = sum(
        any(
            (evidence := _side_features(row, side)) is not None
            and evidence[0] in monthly_fit.regressions
            for side in ("home", "away")
        )
        for row in history
    )
    if not technical_matches:
        raise TechnicalRestoreError(
            "technical_training_empty",
            "截点前训练没有可用于应得进球回归的球队统计",
            manifest_sha256=technical.manifest_sha256,
        )
    prepared = prepare(history, cutoff, earned=monthly_fit)
    candidate, absence_reason = None, None
    if with_absences and prepared.absence_roster_rows:
        try:
            model, candidate = fit_pair(prepared, cutoff, parameters)
        except AbsenceFitError as exc:
            LOG.warning("进球定价伤缺版未生成（%s）：%s", cutoff, exc.__cause__)
            model, absence_reason = exc.baseline, "absence_fit_failed"
    else:
        model = fit(prepared, cutoff, parameters)
        if with_absences:
            absence_reason = "absence_training_empty"
    return (
        history,
        counts,
        model,
        technical_matches,
        (candidate, absence_reason, prepared.absence_roster_rows),
    )


def _reason(fixture, kickoff, cutoff, model):
    if any(fixture.get(f"{side}_id") is None for side in ("home", "away")):
        return "missing_identity"
    if kickoff <= cutoff:
        return "not_before_kickoff"
    if fixture["league"] not in model.league_index:
        return "competition_not_in_training"
    return None


def _target_absences(target, frozen):
    page = frozen.get("page") or {}
    capture = page.get("collected_utc")
    if capture is None or utc(capture) >= target["kickoff_utc"]:
        return target
    return {
        **target,
        **{
            f"{side}_absence": {
                "listed": True,
                "missing_n": frozen[side]["missing_n"],
                "source": "captured",
                "captured_utc": capture,
            }
            for side in ("home", "away")
            if frozen[side]["status"] == LISTED
        },
    }


def _prediction_rows(
    corpus, batch, cutoff, history, counts, model, *, candidate=None, frozen=None, exclusions=None
):
    predictions, targets = [], []
    for match_id, frozen_match in sorted(_matches(batch).items()):
        fixture = corpus.fixture(match_id)
        target, national_route = route_national_target(fixture, corpus._fixtures)
        kickoff_value = (fixture or frozen_match).get("kickoff_utc")
        kickoff = utc(kickoff_value) if kickoff_value is not None else None
        reason = (exclusions or {}).get(match_id) or _reason(target or {}, kickoff, cutoff, model)
        identity = fixture or frozen_match
        home_id, away_id = (fixture or {}).get("home_id"), (fixture or {}).get("away_id")
        team_counts = {"home": counts[home_id], "away": counts[away_id]}
        row = {
            "match_id": match_id,
            "league": identity.get("league"),
            "home": identity.get("home"),
            "away": identity.get("away"),
            "home_id": home_id,
            "away_id": away_id,
            "kickoff_utc": kickoff.isoformat() if kickoff is not None else None,
            "as_of_utc": cutoff.isoformat(),
            **_MODEL,
            "status": "predicted" if reason is None else "unavailable",
            "reason_code": reason,
            "validation_status": EXPERIMENT_STATUS,
            "bet_allowed": False,
            "training_matches": team_counts,
            "uses_league_prior": {
                side: reason is None and count == 0 for side, count in team_counts.items()
            },
            "score_matrix": None,
            "expected_home_goals": None,
            "expected_away_goals": None,
            "probabilities": None,
            "half_share": None,
            "half_share_reason_code": None,
        }
        if national_route is not None:
            row[ROUTE] = national_route
        if match_id in corpus.new_team_matches:
            row[NEW_TEAM] = corpus.new_team_matches[match_id]
        predictions.append(row)
        if reason is None:
            targets.append((row, target))
    prepared = corpus.targets(cutoff, [fixture for _, fixture in targets], history=history)
    with_absences = {}
    for (row, _), target in zip(targets, prepared, strict=True):
        row.update(model.predict(target))
        if row["half_share"] is None:
            row["half_share_reason_code"] = "no_usable_half_time_training_sample"
        if candidate is not None:
            target = _target_absences(target, (frozen or {}).get(row["match_id"], {}))
            forecast = candidate.predict(target)
            with_absences[row["match_id"]] = {
                **row,
                **forecast,
                "model_version": ABSENCE_VERSION,
                "absences": candidate.absence_impact(target, baseline=row, candidate=forecast),
            }
    candidate_rows = (
        [
            with_absences.get(
                row["match_id"], dict(row, model_version=ABSENCE_VERSION, absences=None)
            )
            for row in predictions
        ]
        if candidate is not None
        else []
    )
    return predictions, candidate_rows


def _absence_variant(rows, training_rows, reason):
    return {
        "model_version": ABSENCE_VERSION,
        "status": "complete" if reason is None else "unavailable",
        "reason_code": reason,
        "training_absence_rows": training_rows,
        "predictions": rows,
    }


def _document(
    batch,
    run_id,
    *,
    code_sha,
    database_sha256,
    technical_manifest_sha256,
    technical_rows,
    technical_training_matches,
    params_sha256,
    generated_utc,
    timings,
    training_matches,
    predictions,
    absence_variant=None,
    reason=None,
):
    document = {
        "schema_version": 2 if absence_variant is None else 3,
        "batch_id": batch["batch_id"],
        "run_id": run_id,
        "as_of_utc": utc(batch["as_of_utc"]).isoformat(),
        "generated_utc": utc(generated_utc).isoformat(),
        **_MODEL,
        "status": "complete" if reason is None else "unavailable",
        "reason_code": reason,
        "training_matches": training_matches,
        "params_sha256": params_sha256,
        "database_sha256": database_sha256,
        "technical_manifest_sha256": technical_manifest_sha256,
        "technical_rows": technical_rows,
        "technical_training_matches": technical_training_matches,
        "code_sha": code_sha,
        "timings_seconds": timings,
        "predictions": predictions,
    }
    if absence_variant is not None:
        document["absence_variant"] = absence_variant
    return validate_attachment(document, batch, run_id)


def unavailable_attachment(
    batch,
    run_id,
    *,
    reason,
    code_sha,
    database_sha256,
    formal_seconds,
    params_sha256=None,
    generated_utc=None,
    technical_manifest_sha256=None,
    technical_restore_seconds=None,
    technical_rows=None,
    with_absences=False,
):
    """Record an isolated stage failure without leaving partial prediction rows."""
    return _document(
        batch,
        run_id,
        code_sha=code_sha,
        database_sha256=database_sha256,
        technical_manifest_sha256=technical_manifest_sha256,
        technical_rows=technical_rows,
        technical_training_matches=0 if reason == "technical_training_empty" else None,
        params_sha256=params_sha256,
        generated_utc=generated_utc or datetime.now(UTC),
        timings=dict(
            restore_technical=technical_restore_seconds,
            read=None,
            fit=None,
            predict=None,
            formal_train_predict=formal_seconds,
        ),
        training_matches=None,
        predictions=[],
        absence_variant=_absence_variant([], None, reason) if with_absences else None,
        reason=reason,
    )


def build_attachments(
    database,
    batches,
    run_id,
    *,
    code_sha,
    formal_seconds,
    technical,
    params_path=DEFAULT_PARAMS,
    measure=True,
    generated_utc=None,
    technical_restore_seconds=None,
    absences=None,
    on_fitted=None,
    exclusions=None,
):
    """Use one restored corpus and reuse the model for every batch sharing its cutoff."""
    started = perf_counter()
    database = Path(database).resolve(strict=True)
    parameters, params_sha256 = _load_parameters(params_path)
    with_absences = absences is not None
    history_unavailable = False
    try:
        corpus = load_corpus(database, with_absences=with_absences, new_teams=True)
    except (OSError, KeyError, ValueError) as exc:
        if not with_absences:
            raise
        LOG.warning("进球定价训练伤缺证据不可用：%s", exc)
        corpus = load_corpus(database, new_teams=True)
        history_unavailable = True
    read = perf_counter() - started if measure else None
    fitted, earned, documents = {}, {}, {}
    for batch in batches:
        cutoff = utc(batch["as_of_utc"])
        if cutoff not in fitted:
            started = perf_counter()
            fit_inputs = _cutoff_model(
                corpus,
                cutoff,
                parameters,
                earned,
                technical,
                with_absences=with_absences and not history_unavailable,
            )
            if on_fitted is not None:
                on_fitted(cutoff, fit_inputs[0], fit_inputs[2])
            fitted[cutoff] = (*fit_inputs, perf_counter() - started if measure else None)
        history, counts, model, technical_training_matches, variant_fit, fit_seconds = fitted[
            cutoff
        ]
        candidate, absence_reason, absence_training_rows = variant_fit
        started = perf_counter()
        frozen = (absences or {}).get(batch["batch_id"])
        if frozen is not None:
            frozen = validate_apif_document(frozen, batch, run_id)["matches"]
        predictions, candidate_rows = _prediction_rows(
            corpus,
            batch,
            cutoff,
            history,
            counts,
            model,
            candidate=candidate,
            frozen=frozen,
            exclusions=(exclusions or {}).get(batch["batch_id"]),
        )
        absence_variant = None
        if history_unavailable:
            absence_variant = _absence_variant([], None, "absence_history_unavailable")
        elif with_absences:
            absence_variant = _absence_variant(
                candidate_rows, absence_training_rows, absence_reason
            )
        timings = dict(
            restore_technical=technical_restore_seconds,
            read=read,
            fit=fit_seconds,
            predict=perf_counter() - started if measure else None,
            formal_train_predict=formal_seconds,
        )
        completed = datetime.now(UTC) if measure else batch.get("generated_utc", batch["as_of_utc"])
        document = _document(
            batch,
            run_id,
            code_sha=code_sha,
            database_sha256=technical.database_sha256,
            technical_manifest_sha256=technical.manifest_sha256,
            technical_rows=technical.rows,
            technical_training_matches=technical_training_matches,
            params_sha256=params_sha256,
            generated_utc=generated_utc or completed,
            timings=timings,
            training_matches=len(history),
            predictions=predictions,
            absence_variant=absence_variant,
        )
        if document["batch_id"] in documents:
            raise ValueError("进球定价批次编号重复")
        documents[document["batch_id"]] = document
    return documents


def _nonnegative(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _count(value):
    return type(value) is int and value >= 0


def _distribution(values):
    return all(_nonnegative(value) for value in values) and math.isclose(
        math.fsum(values), 1.0, rel_tol=0, abs_tol=1e-8
    )


def _valid_probabilities(row):
    grid = row["score_matrix"]
    if (
        len(grid) != 10
        or any(len(line) != 10 for line in grid)
        or not _distribution([cell for line in grid for cell in line])
        or not _nonnegative(row["expected_home_goals"])
        or not _nonnegative(row["expected_away_goals"])
    ):
        return False
    probs, share = row["probabilities"], row["half_share"]
    if probs.keys() != _PROBABILITY_KEYS.keys():
        return False
    for kind, keys in _PROBABILITY_KEYS.items():
        values = probs[kind]
        if kind == "hafu" and share is None:
            if values is not None:
                return False
        elif values.keys() != keys or not _distribution(list(values.values())):
            return False
    if share is None:
        return row["half_share_reason_code"] == "no_usable_half_time_training_sample"
    return (
        share.keys() == {"tier", "share", "ht_matches", "ht_goals", "full_goals"}
        and share["tier"] in {"league", "all"}
        and all(_count(share[key]) for key in ("ht_matches", "ht_goals", "full_goals"))
        and _nonnegative(share["share"])
        and 0 < share["ht_goals"] < share["full_goals"]
        and share["ht_matches"] > 0
        and share["share"] == share["ht_goals"] / share["full_goals"]
        and row["half_share_reason_code"] is None
    )


def _valid_row(row, cutoff, *, variant=False):
    fields = _ROW_FIELDS | {"absences"} if variant else _ROW_FIELDS
    version = ABSENCE_VERSION if variant else MODEL_VERSION
    if (
        row.keys() - {ROUTE, NEW_TEAM} != fields
        or not isinstance(row["match_id"], str)
        or not row["match_id"]
        or utc(row["as_of_utc"]) != cutoff
        or row["model_name"] != MODEL_NAME
        or row["model_version"] != version
        or row["validation_status"] != EXPERIMENT_STATUS
        or row["bet_allowed"] is not False
        or row["training_matches"].keys() != {"home", "away"}
        or row["uses_league_prior"].keys() != {"home", "away"}
        or (ROUTE in row and not valid_national_route(row["match_id"], row["league"], row[ROUTE]))
        or (NEW_TEAM in row and not valid_evidence(row[NEW_TEAM], row))
    ):
        return False
    for side, count in row["training_matches"].items():
        if not _count(count) or row["uses_league_prior"][side] is not (
            row["status"] == "predicted" and count == 0
        ):
            return False
    if row["status"] == "predicted":
        return (
            row["reason_code"] is None
            and all(isinstance(row[key], str) and row[key] for key in ("league", "home", "away"))
            and type(row["home_id"]) is int
            and type(row["away_id"]) is int
            and row["home_id"] != row["away_id"]
            and utc(row["kickoff_utc"]) > cutoff
            and _valid_probabilities(row)
        )
    return (
        row["status"] == "unavailable"
        and row["reason_code"] in _ROW_REASONS
        and (row["reason_code"] not in REASONS or utc(row["kickoff_utc"]) > cutoff)
        and (not variant or row["absences"] is None)
        and all(
            row[key] is None
            for key in (
                "score_matrix",
                "expected_home_goals",
                "expected_away_goals",
                "probabilities",
                "half_share",
                "half_share_reason_code",
            )
        )
    )


def _valid_absence_effect(row, baseline, cutoff):
    evidence = row["absences"]
    if evidence.keys() != {"reason", "home", "away"}:
        return False
    listed = False
    for side in ("home", "away"):
        value = evidence[side]
        goal = f"expected_{side}_goals"
        delta = value["expected_goals_delta"]
        if value.keys() != _ABSENCE_SIDE_FIELDS or (
            type(delta) not in (int, float)
            or not math.isfinite(delta)
            or delta != row[goal] - baseline[goal]
        ):
            return False
        raw = value["missing_n"]
        if raw is None:
            if any(
                value[key] is not None for key in ("effective_missing_n", "source", "captured_utc")
            ):
                return False
        else:
            listed = True
            if (
                not _count(raw)
                or not _count(value["effective_missing_n"])
                or value["effective_missing_n"] != min(raw, 10)
                or value["source"] != "captured"
                or not isinstance(value["captured_utc"], str)
                or not utc(value["captured_utc"]) < cutoff
            ):
                return False
    if listed:
        return evidence["reason"] is None
    return evidence["reason"] == _NO_LIST and all(
        row[key] == baseline[key] for key in _FORECAST_VALUES
    )


def _valid_variant(document, cutoff):
    variant = document["absence_variant"]
    if variant.keys() != _VARIANT_FIELDS or variant["model_version"] != ABSENCE_VERSION:
        return False
    status, reason, n, rows = (
        variant["status"],
        variant["reason_code"],
        variant["training_absence_rows"],
        variant["predictions"],
    )
    if not isinstance(rows, list):
        return False
    if document["status"] == "unavailable":
        return (
            status == "unavailable" and reason == document["reason_code"] and n is None and not rows
        )
    if reason == "absence_history_unavailable":
        return status == "unavailable" and n is None and not rows
    if not _count(n) or n > document["technical_rows"]["match_injuries"]:
        return False
    if status == "unavailable":
        return not rows and (
            (reason == "absence_training_empty" and n == 0)
            or (reason == "absence_fit_failed" and n > 0)
        )
    baseline = document["predictions"]
    if status != "complete" or reason is not None or not n or len(rows) != len(baseline):
        return False
    common = _ROW_FIELDS - _FORECAST_VALUES - {"model_version"}
    return all(
        _valid_row(row, cutoff, variant=True)
        and all(row[key] == base[key] for key in common)
        and all(row.get(key) == base.get(key) for key in (ROUTE, NEW_TEAM))
        and (row["status"] != "predicted" or _valid_absence_effect(row, base, cutoff))
        for row, base in zip(rows, baseline, strict=True)
    )


def _valid_technical_fields(document):
    digest = document["technical_manifest_sha256"]
    rows = document["technical_rows"]
    used = document["technical_training_matches"]
    restored = (
        isinstance(rows, dict)
        and rows.keys() == set(ROW_TABLES)
        and all(_count(count) for count in rows.values())
        and rows["match_stats"] > 0
    )
    if document["status"] == "unavailable":
        return (
            (digest is None or _hex(digest, 64))
            and (rows is None or restored and _hex(digest, 64))
            and (
                type(used) is int and used == 0
                if document["reason_code"] == "technical_training_empty"
                else used is None
            )
        )
    return (
        _hex(digest, 64) and restored and _count(used) and 0 < used <= document["training_matches"]
    )


def _valid_document(document, batch, run_id):
    cutoff, times = utc(batch["as_of_utc"]), document["timings_seconds"]
    version = document["schema_version"]
    has_technical = version in (2, 3)
    fields = _DOCUMENT_FIELDS | _TECHNICAL_FIELDS if has_technical else _DOCUMENT_FIELDS
    if version == 3:
        fields |= {"absence_variant"}
    timing_fields = (
        _LEGACY_TIMING_FIELDS | {"restore_technical"} if has_technical else _LEGACY_TIMING_FIELDS
    )
    if (
        document.keys() != fields
        or type(version) is not int
        or version not in (1, 2, 3)
        or document["batch_id"] != batch["batch_id"]
        or document["run_id"] != run_id
        or utc(document["as_of_utc"]) != cutoff
        or utc(document["generated_utc"]) < cutoff
        or any(document[key] != value for key, value in _MODEL.items())
        or not _hex(document["code_sha"], 40)
        or not _hex(document["database_sha256"], 64)
        or times.keys() != timing_fields
        or not all(time is None or _nonnegative(time) for time in times.values())
        or not isinstance(document["predictions"], list)
        or (has_technical and not _valid_technical_fields(document))
        or (version == 3 and not _valid_variant(document, cutoff))
    ):
        return False
    if document["status"] == "unavailable":
        return (
            document["reason_code"]
            in (_STAGE_REASONS | TECHNICAL_RESTORE_REASONS if has_technical else _STAGE_REASONS)
            and document["training_matches"] is None
            and not document["predictions"]
            and all(times[key] is None for key in ("read", "fit", "predict"))
            and (document["params_sha256"] is None or _hex(document["params_sha256"], 64))
        )
    return (
        document["status"] == "complete"
        and document["reason_code"] is None
        and _count(document["training_matches"])
        and _hex(document["params_sha256"], 64)
        and [row["match_id"] for row in document["predictions"]] == sorted(batch_match_ids(batch))
        and all(_valid_row(row, cutoff) for row in document["predictions"])
    )


def validate_attachment(document, batch, run_id):
    """Reject out-of-batch rows, malformed distributions and unrecognized fields."""
    if isinstance(document, dict) and document.get("schema_version") == 4:
        from zucai.predict.goal_pricing.t164_daily import validate_attachment as validate_full

        return validate_full(document, batch, run_id)
    try:
        valid = _valid_document(document, batch, run_id)
        if valid and batch.get("formal_model") and document["status"] == "complete":
            check_attachment_kickoffs(batch, document["predictions"])
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("后台进球定价附件结构或归属批次不符")
    return document


def _read_batch(args):
    if args.batch is not None:
        from zucai.report.render import load_batch

        return load_batch(args.batch / "forecast.json" if args.batch.is_dir() else args.batch)
    matches = json.loads(args.matches.read_bytes())
    if not isinstance(matches, list) or any(
        not isinstance(match_id, str) or not match_id for match_id in matches
    ):
        raise ValueError("比赛清单须为比赛编号的 JSON 数组")
    return {
        "batch_id": args.batch_id,
        "as_of_utc": args.as_of,
        "predictions": [{"match_id": match_id} for match_id in matches],
    }


def _apply_reference(document, reference, batch, run_id):
    validate_attachment(reference, batch, run_id)
    fields = (
        "schema_version",
        "params_sha256",
        "database_sha256",
        "technical_manifest_sha256",
        "technical_rows",
        "code_sha",
    )
    if reference["status"] != "complete" or any(
        reference.get(key) != document[key] for key in fields
    ):
        raise ValueError("复算的数据库、技术行清单或行数、参数或代码与参考附件不符")
    # Only copy telemetry. The predictions and training counts are recomputed.
    document["generated_utc"] = reference["generated_utc"]
    document["timings_seconds"] = reference["timings_seconds"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", "--db", required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--batch", type=Path, help="冻结批次目录或它的 forecast.json")
    source.add_argument("--matches", type=Path, help="比赛编号的 JSON 数组")
    parser.add_argument("--as-of", help="比赛清单模式的带时区赛前截点")
    parser.add_argument("--batch-id", help="比赛清单模式的批次编号")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--code-sha", required=True, help="当前代码的完整 Git 提交号")
    parser.add_argument("--params", type=Path, default=DEFAULT_PARAMS)
    parser.add_argument("--absences", type=Path, help="同一冻结批次的 absences.json")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--reference", type=Path, help="读取同一官方附件的计时和生成时间以逐字节比较"
    )
    args = parser.parse_args(argv)
    if args.matches is not None and (args.as_of is None or args.batch_id is None):
        parser.error("--matches 须同时指定 --as-of 和 --batch-id")
    if args.batch is not None and (args.as_of is not None or args.batch_id is not None):
        parser.error("--batch 从冻结文件读取截点及批次编号")
    batch = _read_batch(args)
    exclusions = (
        {batch["batch_id"]: frozen_exclusions(batch)} if batch.get("formal_model") else None
    )
    reference = json.loads(args.reference.read_bytes()) if args.reference is not None else None
    absences_path = args.absences
    if (
        absences_path is None
        and args.batch is not None
        and (reference is None or reference["schema_version"] == 3)
    ):
        directory = args.batch if args.batch.is_dir() else args.batch.parent
        sibling = directory / "absences.json"
        if sibling.is_file():
            absences_path = sibling
    absences = None
    if absences_path is not None:
        absences = {batch["batch_id"]: json.loads(absences_path.read_bytes())}
    elif reference is not None and reference["schema_version"] == 3:
        absences = {}
    documents = build_attachments(
        args.database,
        [batch],
        args.run_id,
        code_sha=args.code_sha,
        formal_seconds=None,
        technical=read_technical_inputs(args.database),
        params_path=args.params,
        measure=False,
        exclusions=exclusions,
        absences=absences,
    )
    document = documents[batch["batch_id"]]
    if reference is not None:
        _apply_reference(document, reference, batch, args.run_id)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".goal-pricing-", dir=args.out.parent) as temporary:
        staged = Path(temporary) / "goal_pricing.json"
        staged.write_text(
            json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        args.out.hardlink_to(staged)
    LOG.info("复算 %d 场进球定价：%s", len(document["predictions"]), args.out)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
