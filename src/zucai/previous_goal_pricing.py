"""Optional prior-model calculation, allowed only after the official publication."""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest
from zucai.forecast_archive import attach_previous_goal
from zucai.predict.goal_pricing import daily
from zucai.predict.goal_pricing.technical import TechnicalRestoreError

LOG = logging.getLogger(__name__)


def run(archive, run_id, production_state, *, code_sha, reason=None, release=None):
    from zucai import cloud_predict, job_technical

    archive = Path(archive).resolve()
    if reason is not None and reason not in cloud_predict.GOAL_PRICING_UNAVAILABLE_REASONS:
        raise ValueError("上一任模型未生成原因无效")
    current, batches, files = cloud_predict._read_frozen_run(
        archive, run_id, require_publication=True
    )
    previous = current.get("previous_model_version")
    if previous is None:
        return current
    if current.get("formal_model") == "goal-pricing":
        from zucai.forecast_publication import _require_formal_goal_receipts

        for entry in current["forecasts"].values():
            _require_formal_goal_receipts(archive, entry, files)
    batches = [
        batch
        for batch in batches
        if "goal_pricing_previous_path"
        not in current["forecasts"][batch["input"]["kickoff_date_beijing"]]
    ]
    if not batches:
        return current
    restore_seconds = manifest_sha = technical_rows = None
    try:
        with TemporaryDirectory(prefix="zucai-previous-goal-") as temporary:
            root = Path(temporary)
            database, technical, restore_seconds, manifest_sha = job_technical.background(
                archive, current, production_state, root, reason=reason, release=release
            )
            if reason is None:
                technical_rows = technical.rows
                builder, extra = daily.build_attachments, {}
                if previous not in (daily.MODEL_VERSION, daily.ABSENCE_VERSION):
                    from zucai.predict.goal_pricing import t164_daily

                    builder, extra = t164_daily.build_attachments, {"requested_version": previous}
                documents = builder(
                    database,
                    batches,
                    run_id,
                    code_sha=code_sha,
                    formal_seconds=current.get("formal_train_predict_seconds"),
                    technical=technical,
                    technical_restore_seconds=restore_seconds,
                    generated_utc=cloud_predict._now(),
                    exclusions={b["batch_id"]: daily.frozen_exclusions(b) for b in batches},
                    absences=cloud_predict._read_frozen_absences(archive, current, batches, files),
                    **extra,
                )
    except TechnicalRestoreError as exc:
        reason, manifest_sha = reason or exc.reason_code, manifest_sha or exc.manifest_sha256
        LOG.warning("上一任模型技术数据未生成（%s）", reason, exc_info=True)
    except Exception:
        reason = reason or "failed"
        LOG.exception("上一任模型后台未生成；正式预测保留")
    if reason is not None:
        documents = {}
        for batch in batches:
            builder, extra = (
                daily.unavailable_attachment,
                {"with_absences": previous == daily.ABSENCE_VERSION},
            )
            if previous not in (daily.MODEL_VERSION, daily.ABSENCE_VERSION):
                from zucai.predict.goal_pricing import t164_daily

                builder, extra = t164_daily.unavailable_attachment, {"version": previous}
            documents[batch["batch_id"]] = builder(
                batch,
                run_id,
                reason=reason,
                code_sha=code_sha,
                database_sha256=current["database_sha256"],
                formal_seconds=current.get("formal_train_predict_seconds"),
                params_sha256=digest(daily.DEFAULT_PARAMS)
                if daily.DEFAULT_PARAMS.is_file()
                and previous in (daily.MODEL_VERSION, daily.ABSENCE_VERSION)
                else None,
                technical_manifest_sha256=manifest_sha,
                technical_rows=technical_rows,
                technical_restore_seconds=restore_seconds,
                generated_utc=cloud_predict._now(),
                **extra,
            )
    for batch in batches:
        current = attach_previous_goal(
            archive, documents[batch["batch_id"]], run_id, batch["input"]["kickoff_date_beijing"]
        )
    return current
