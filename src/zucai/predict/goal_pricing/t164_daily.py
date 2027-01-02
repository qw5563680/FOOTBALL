"""Frozen T164 daily envelopes around the same inference functions used by replay."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import pandas as pd
from sqlalchemy.orm import Session

from zucai.absences import validate_apif_document
from zucai.predict.base import utc
from zucai.predict.goal_pricing import daily, manual_lists
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.t164_context import DailySchedule, prepare_fold
from zucai.predict.goal_pricing.t263_halves import HalfHistory
from zucai.predict.goal_pricing.t263_referees import RefereeHistory
from zucai.predict.goal_pricing.version_parameters import (
    VersionParameters,
    read_version_parameters,
    validate_version_parameters,
)

_LOG = logging.getLogger(__name__)
_EVIDENCE = {"t164_inputs", "t164_fit"}


def _absences(target, without, with_absences, *, full_profile=False):
    sides = {}
    for side in ("home", "away"):
        old = target.get(f"{side}_absence") or {}
        listed = (
            with_absences["t164_inputs"]["absence"][side]["known"]
            if full_profile
            else old.get("listed") is True
        )
        count = old.get("missing_n") if listed else None
        captured = old.get("captured_utc") if count is not None else None
        if full_profile and captured is not None:
            captured = utc(captured).isoformat()
        sides[side] = dict(
            missing_n=count,
            effective_missing_n=min(count, 10) if count is not None else None,
            source="captured" if count is not None else None,
            captured_utc=captured,
            expected_goals_delta=with_absences[f"expected_{side}_goals"]
            - without[f"expected_{side}_goals"],
        )
    return dict(
        reason=None
        if any(side["missing_n"] is not None for side in sides.values())
        else daily._NO_LIST,
        **sides,
    )


def _rows(context, batch, trial, version, frozen, exclusions, *, targets_out=None):
    rows, _ = daily._prediction_rows(
        context.corpus,
        batch,
        context.cutoff,
        context.history,
        context.counts,
        context.baseline,
        exclusions=exclusions,
    )
    usable = [row for row in rows if row["status"] == "predicted"]
    identities = [
        route_national_target(context.corpus.fixture(row["match_id"]), context.corpus._fixtures)[0]
        for row in usable
    ]
    targets = context.targets(identities, frozen_absences=frozen)
    if targets_out is not None:
        targets_out.extend(targets)
    without = context.fold.predict(trial, targets, use_absences=False) if targets else []
    with_absences = context.fold.predict(trial, targets, use_absences=True) if targets else []
    by_id = {
        row["match_id"]: (target, base, actual)
        for row, target, base, actual in zip(usable, targets, without, with_absences, strict=True)
    }
    actual_rows = []
    for row in rows:
        row.update(model_version=version, t164_inputs=None, t164_fit=None)
        if row["status"] == "predicted":
            target, base, actual = by_id[row["match_id"]]
            for forecast in (base, actual):
                forecast["half_share_reason_code"] = (
                    None
                    if forecast["half_share"] is not None
                    else "no_usable_half_time_training_sample"
                )
            fields = set(daily._FORECAST_VALUES) | {
                "half_share",
                "half_share_reason_code",
                *_EVIDENCE,
            }
            row.update({key: base.get(key) for key in fields})
            variant = dict(row, **{key: actual.get(key) for key in fields})
            variant["absences"] = _absences(
                target, row, variant, full_profile=context.neutral_venues is not None
            )
        else:
            variant = dict(row, absences=None)
        actual_rows.append(variant)
    return rows, actual_rows


def _check_hand_lists(report):
    """Validate the four groups and return the actual issues in report order."""
    invalid = "手写名单与积分榜的结构或条数无效"
    groups = {"adjustments", "conferences", "venues", "league_tables"}
    if not isinstance(report, dict) or report.keys() != groups | {"problems", "problem_counts"}:
        raise ValueError(invalid)
    counts = report["problem_counts"]
    if (
        not daily._count(report["problems"])
        or not isinstance(counts, dict)
        or counts.keys() != groups
        or not all(map(daily._count, counts.values()))
        or sum(counts.values()) != report["problems"]
    ):
        raise ValueError(invalid)
    for key, totals, rows in (
        ("conferences", {"seasons"}, {"items"}),
        ("venues", {"editions", "fixtures"}, {"items"}),
        ("league_tables", {"seasons"}, {"stops", "never_formed"}),
    ):
        section = report[key]
        if (
            not isinstance(section, dict)
            or section.keys() != totals | rows
            or not all(daily._count(section[name]) for name in totals)
            or not all(isinstance(section[name], list) for name in rows)
        ):
            raise ValueError(invalid)
    issues = []
    for key in ("adjustments", "conferences", "venues"):
        items = report[key] if key == "adjustments" else report[key]["items"]
        if not isinstance(items, list):
            raise ValueError(invalid)
        start = len(issues)
        for row in items:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("outcome"), str)
                or row["outcome"] not in manual_lists.OUTCOMES
                or row.get("status") != manual_lists.OUTCOMES[row["outcome"]][0]
            ):
                raise ValueError(invalid)
            if row["status"] == manual_lists.PROBLEM:
                issues.append(row)
        if len(issues) - start != counts[key]:
            raise ValueError(invalid)
    tables = report["league_tables"]
    halted = tables["stops"] + tables["never_formed"]
    if len(halted) != counts["league_tables"] or any(
        not isinstance(row, dict) or not {"league", "season", "reason"} <= row.keys()
        for row in halted
    ):
        raise ValueError(invalid)
    return issues + halted


def _hand_lists(context, targets, zones, checks, batch_id):
    cutoff = context.cutoff
    try:
        if cutoff not in checks:
            # The inference tables lack the independent census used by health section 9.
            venues = context.neutral_venues
            if venues is None:
                venues = NeutralVenues.read()
            # Grouped rounds are rebuilt on access. Reuse the fold's map across batches.
            rounds = context.fold.schedule.rounds
            census = manual_lists.TableCensus(context.fold.official, zones, rounds, cutoff=cutoff)
            checks[cutoff] = census, venues, rounds
        if isinstance(checks[cutoff], str):
            raise ValueError(checks[cutoff])
        census, venues, rounds = checks[cutoff]
        report = manual_lists.inspect_hand_lists(
            context.history, targets, zones, rounds, venues, cutoff, census=census
        )
        issues = _check_hand_lists(report)
        # A non-JSON value must fail here, not when the whole attachment is published.
        json.dumps(report, allow_nan=False)
        if issues:
            details = [
                dict(row, reason=manual_lists.OUTCOMES[row["outcome"]][1])
                if "outcome" in row
                else row
                for row in issues[:5]
            ]
            _LOG.warning(
                "%s 手写名单与积分榜有 %d 条要处理，前 5 条 %s", batch_id, len(issues), details
            )
        return report
    except Exception as exc:
        reason = str(exc).strip() or type(exc).__name__
        # Share setup failures only. A failure inspecting one batch must not mask the next.
        checks.setdefault(cutoff, reason)
        _LOG.warning("%s 手写名单与积分榜未生成，%s", batch_id, reason)
        return dict(status="unavailable", reason=reason)


def build_attachments(
    database,
    batches,
    run_id,
    *,
    code_sha,
    formal_seconds,
    technical,
    requested_version,
    params_path=None,
    version_parameters=None,
    measure=True,
    generated_utc=None,
    technical_restore_seconds=None,
    absences=None,
    on_fitted=None,
    exclusions=None,
):
    # Loaded here, not at the top: replay needs the optional model engine, while jobs
    # without it load this file to check a published full-version attachment.
    from zucai.predict.goal_pricing.replay import _read_session
    from zucai.predict.goal_pricing.t164_model import Trial

    config = (
        VersionParameters(
            validate_version_parameters(version_parameters["document"], requested_version),
            version_parameters["sha256"],
        )
        if version_parameters is not None
        else read_version_parameters(requested_version, path=params_path)
    )
    trial = Trial(**config.trial)
    started = perf_counter()
    full = config.metric_profile == FULL_METRIC_PROFILE
    corpus = load_corpus(Path(database), with_absences=True, date_late=full, new_teams=True)
    zones = read_league_zones()
    engine = _read_session(Path(database).resolve())
    try:
        with Session(engine) as session:
            rounds = read_schedule_rounds(session)
    finally:
        engine.dispose()
    read_seconds = perf_counter() - started if measure else None
    contexts, documents, cache = {}, {}, {}
    referees = RefereeHistory.for_day(database) if "referee" in trial.extras else None
    halves = HalfHistory.for_day(database) if "halves" in trial.extras else None
    checks = {}
    for batch in batches:
        cutoff = utc(batch["as_of_utc"])
        if cutoff not in contexts:
            started = perf_counter()
            context = prepare_fold(
                corpus,
                cutoff,
                parameters=config.parameters,
                schedule=DailySchedule(
                    corpus._fixtures,
                    zones,
                    rounds,
                    cutoff=cutoff,
                    full_profile=full,
                ),
                zones=zones,
                database=database,
                component_cache=cache,
                metric_profile=config.metric_profile,
            )
            if referees is not None:
                # The frozen pages are common to all batches. Each fold resolves names anew.
                context.personnel.players.referees = referees
            if halves is not None:
                context.personnel.players.halves = halves
            if on_fitted is not None:
                on_fitted(cutoff, context.history, context.baseline)
            contexts[cutoff] = context, perf_counter() - started if measure else None
        context, fit_seconds = contexts[cutoff]
        frozen = (absences or {}).get(batch["batch_id"])
        frozen = (
            validate_apif_document(
                frozen, batch, run_id, allow_at_cutoff=config.metric_profile == FULL_METRIC_PROFILE
            )["matches"]
            if frozen
            else None
        )
        started = perf_counter()
        # Batches at one cutoff share their fit but publish separate evidence.
        if trial.personnel_mode == "expected" and context.personnel.expected is not None:
            context.personnel.expected.used.clear()
        targets = []
        rows, actual = _rows(
            context,
            batch,
            trial,
            config.version,
            frozen,
            (exclusions or {}).get(batch["batch_id"]),
            targets_out=targets,
        )
        document = dict(
            schema_version=4,
            batch_id=batch["batch_id"],
            run_id=run_id,
            as_of_utc=cutoff.isoformat(),
            generated_utc=utc(
                generated_utc or (datetime.now(UTC) if measure else batch["generated_utc"])
            ).isoformat(),
            model_name="goal-pricing",
            model_version=config.version,
            status="complete",
            reason_code=None,
            training_matches=len(context.history),
            params_sha256=config.sha256,
            version_parameters=config.document,
            database_sha256=technical.database_sha256,
            technical_manifest_sha256=technical.manifest_sha256,
            technical_rows=technical.rows,
            technical_training_matches=context.technical_training_matches,
            code_sha=code_sha,
            timings_seconds=dict(
                restore_technical=technical_restore_seconds,
                read=read_seconds,
                fit=fit_seconds,
                predict=perf_counter() - started if measure else None,
                formal_train_predict=formal_seconds,
            ),
            predictions=rows,
            absence_variant=dict(
                model_version=config.version,
                status="complete",
                reason_code=None,
                training_absence_rows=sum(
                    bool(row.get(f"{side}_absence", {}).get("listed"))
                    for row in context.history
                    for side in ("home", "away")
                ),
                predictions=actual,
            ),
        )
        if trial.personnel_mode == "expected" and any(row["status"] == "predicted" for row in rows):
            document["expected_lineup_models"] = context.personnel.receipts(trial.extras)
        document["hand_lists"] = _hand_lists(context, targets, zones, checks, batch["batch_id"])
        documents[batch["batch_id"]] = validate_attachment(document, batch, run_id)
    return documents


def validate_attachment(document, batch, run_id):
    """Reuse the established distribution, identity, injury and clock validation."""
    if not isinstance(document, dict) or document.get("schema_version") != 4:
        raise ValueError("完整版进球定价附件格式无效")
    version = document.get("model_version")
    legacy = {key: value for key, value in document.items() if key != "version_parameters"}
    if document.get("status") != "unavailable":
        validate_version_parameters(document.get("version_parameters"), version)
        report = legacy.pop("hand_lists", None)
        if isinstance(report, dict) and report.get("status") == "unavailable":
            if (
                report.keys() != {"status", "reason"}
                or not isinstance(report["reason"], str)
                or not report["reason"].strip()
            ):
                raise ValueError("手写名单与积分榜未生成须写明原因")
        else:
            _check_hand_lists(report)
    if (
        document.get("status") != "unavailable"
        and document["version_parameters"]["selected_configuration"]["personnel_mode"] == "expected"
    ):
        from zucai.predict.goal_pricing.t164_expected_lineup import validate_models

        trial = document["version_parameters"]["selected_configuration"]
        validate_models(
            legacy.pop("expected_lineup_models", None),
            document["predictions"],
            utc(document["as_of_utc"]),
            roster="roster" in trial.get("extras", ()),
        )
    legacy.update(schema_version=2, model_version=daily.MODEL_VERSION)
    variant = document.get("absence_variant")
    if not isinstance(variant, dict) or variant.get("model_version") != version:
        raise ValueError("完整版带伤停版本无效")
    for rows in (document.get("predictions"), variant.get("predictions")):
        if not isinstance(rows, list):
            raise ValueError("完整版逐场记录无效")
        for row in rows:
            if row.get("model_version") != version or not _EVIDENCE <= row.keys():
                raise ValueError("完整版逐场版本或当时输入缺失")
            if row.get("status") == "unavailable" and any(
                row[key] is not None for key in _EVIDENCE
            ):
                raise ValueError("未生成的场次不得保留完整版预测输入")
            if row.get("status") == "predicted" and not isinstance(row["t164_inputs"], dict):
                raise ValueError("完整版预测须冻结当时输入")
    legacy["predictions"] = [
        {
            **{key: value for key, value in row.items() if key not in _EVIDENCE},
            "model_version": daily.MODEL_VERSION,
        }
        for row in document["predictions"]
    ]
    actual = dict(
        variant,
        model_version=daily.ABSENCE_VERSION,
        predictions=[
            {
                **{key: value for key, value in row.items() if key not in _EVIDENCE},
                "model_version": daily.ABSENCE_VERSION,
            }
            for row in variant["predictions"]
        ],
    )
    legacy.pop("absence_variant", None)
    daily.validate_attachment(legacy, batch, run_id)
    if document["status"] == "unavailable":
        if (
            actual["status"] != "unavailable"
            or actual["reason_code"] != document["reason_code"]
            or actual["predictions"]
            or actual["training_absence_rows"] is not None
        ):
            raise ValueError("完整版未生成时不可保留部分预测")
        return document
    cutoff = utc(document["as_of_utc"])
    full_profile = (document.get("version_parameters") or {}).get(
        "metric_profile"
    ) == FULL_METRIC_PROFILE
    absence_cutoff = cutoff + pd.Timedelta(nanoseconds=1) if full_profile else cutoff
    if (
        actual.keys() != daily._VARIANT_FIELDS
        or actual["status"] != "complete"
        or actual["reason_code"] is not None
        or not daily._count(actual["training_absence_rows"])
        or len(actual["predictions"]) != len(legacy["predictions"])
    ):
        raise ValueError("完整版伤停输入与逐场范围无效")
    common = daily._ROW_FIELDS - daily._FORECAST_VALUES - {"model_version"}
    for row, base in zip(actual["predictions"], legacy["predictions"], strict=True):
        if (
            not daily._valid_row(row, cutoff, variant=True)
            or any(row[key] != base[key] for key in common)
            or (
                row["status"] == "predicted"
                and not daily._valid_absence_effect(row, base, absence_cutoff)
            )
        ):
            raise ValueError("完整版伤停逐场记录与不带伤停结果不符")
    return document


def unavailable_attachment(batch, run_id, *, version, **kwargs):
    """Keep the existing failure envelope, identifying the failed frozen version."""
    document = daily.unavailable_attachment(batch, run_id, with_absences=False, **kwargs)
    document.update(schema_version=4, model_version=version, version_parameters=None)
    document["absence_variant"] = dict(
        model_version=version,
        status="unavailable",
        reason_code=document["reason_code"],
        training_absence_rows=None,
        predictions=[],
    )
    return validate_attachment(document, batch, run_id)
