"""Train configured leagues and freeze two Beijing days from an offline feed snapshot."""

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from zucai import job_technical, run_resources
from zucai.archive_originals import scan as scan_originals
from zucai.archive_originals import write_summary as write_originals_summary
from zucai.cloud_feeds import archive_info, digest, restore_feeds
from zucai.db import get_engine
from zucai.digest_context import audit_rows, jc_coverage, not_yet_on_sale
from zucai.forecast_archive import _component, publish_forecasts, verify_forecasts
from zucai.forecast_coverage import (
    build_coverage,
    coverage_summary,
    published_baselines,
    read_coverage,
    with_backup_catalog,
)
from zucai.forecast_kickoff import DURING, FREEZE, OfflineClock, retain_exclusions, withdraw
from zucai.forecast_kickoff import started as started_matches
from zucai.forecast_publication import publication_times
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, FormalModel, load_formal_model
from zucai.market_blend import freeze_blends, prepare_blends
from zucai.models import Match, SfcIssue
from zucai.nations import LEAGUE as NATIONS_LEAGUE
from zucai.predict.command import train
from zucai.predict.dixon_coles import DixonColes
from zucai.predict.experiments.global_rating_contract import RATING_RUN_KEY, RATING_VERSION
from zucai.predict.model_definitions import LEGACY_LEAGUES, T63_LEAGUES, entry_definition_metadata
from zucai.predict.parameters import (
    model_readiness,
    parameters_path,
    read_parameters,
    resolve_parameters,
    training_profile,
)
from zucai.predict.pooled import SOURCES, configuration, configured_targets, model_targets
from zucai.predict.training_sources import apif_history_sources
from zucai.report.batch import predict_batch
from zucai.report.render import load_batch, write_report
from zucai.scoreboard.evidence import read_evidence
from zucai.scoreboard.score import load_forecasts
from zucai.sfc_sequence import period_windows, sequence
from zucai.sources.base import _atomic_write
from zucai.sources.sfc import refresh_snapshot
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)
DISCLAIMER = "非购买建议 · BET 禁用 · P2 标签含义见 README"
EXPERIMENT_UNAVAILABLE_REASONS = (
    "experiment_timeout",
    "experiment_memory",
    "experiment_cancelled",
    "experiment_failed",
    "experiment_publication_failed",
)
GOAL_PRICING_UNAVAILABLE_REASONS = ("timeout", "memory", "failed", "publication_failed")
# The 130-minute job reserves 2 minutes for setup and at least 10 for publication.
FORMAL_TIMEOUT_SECONDS = 110 * 60
DIXON_FALLBACK_RESERVE_SECONDS = 30 * 60
MODEL_SECONDS = 45 * 60
PREVIOUS_SECONDS = 10 * 60


class _FormalGoalFailed(RuntimeError):
    def __init__(self, reason_code, *, database_sha=None, feed_sha=None):
        self.reason_code = reason_code
        self.database_sha = database_sha
        self.feed_sha = feed_sha
        super().__init__(reason_code)


def _now():
    return datetime.now(UTC)


def _json(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def _summary(archive, run):
    lines = [DISCLAIMER, "", f"### 定时预测：{run['run_id']} · {run['status']}", ""]
    if coverage := read_coverage(archive, run):
        lines += [coverage_summary(coverage), ""]
    if run["sporttery_stale"]:
        lines += [
            "竞彩数据非今日：本次竞彩 job 未成功、赛程阶段未完整成功或归档水位不是今日；"
            "按现有快照预测。",
            "",
        ]
    from zucai.digest_views import formal_fallback_lines, prediction_source_lines

    lines += formal_fallback_lines(run)
    if (attempt := run.get("formal_primary_attempt_seconds")) is not None:
        lines += [
            f"接班前累计 {attempt:.3f} 秒，"
            f"接班模型训练加出预测 {run['formal_train_predict_seconds']:.3f} 秒。",
            "",
        ]
    if error := run.get("formal_configuration_error"):
        lines += [f"正式模型指针无效（{error}），本班依旧由旧模型出正式预测。", ""]
    lines += prediction_source_lines(run)
    if run.get("formal_model") == GOAL_PRICING:
        lines += [
            f"进球定价正式版：{run['formal_model_version']}，计算用时（还原单列）"
            f"{run['formal_train_predict_seconds']:.3f} 秒。",
            "",
        ]
    lines += [
        "56 天回测仅作冒烟检查，不是 P2 证据；P2 标签由已发布策略和模型共同判定。",
        "",
        "| 联赛 | 训练状态 | 训练场数 | 训练截点（北京） | 半衰期 / 来源 | P2 标签 | 本批预测 |",
        "| --- | --- | ---: | --- | --- | --- | ---: |",
    ]
    for league, result in run["leagues"].items():
        cutoff = datetime.fromisoformat(result["training_cutoff_utc"]).astimezone(BEIJING)
        reason = result.get("reason", "成功").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {league} | {reason} | {result.get('training_rows', '—')} | {cutoff.isoformat()} | "
            f"{result['half_life_days']:g} 天 / {result['parameter_source']} | "
            f"{result['p2_label']} | {result['predicted']} |"
        )
    for league, result in run["leagues"].items():
        if result.get("training_leagues"):
            lines.append(
                f"\n{league}训练语料："
                + "、".join(f"{name} {n} 场" for name, n in result["training_leagues"].items())
                + "。\n"
            )
    if candidates := run.get("source_versions", {}).get("leagues"):
        lines += ["", "七个旧规联赛的新来源候选独立冻结，标实验，不供纸面账户或14场报告使用。", ""]
        for league, result in candidates.items():
            lines.append(f"- {league}：{result['status']}，预测 {result['predicted']} 场，实验。")
    for day, forecast in run["forecasts"].items():
        lines += [
            "",
            f"### {day}（北京开球日）",
            "",
            f"预测 {forecast['predicted']} 场；排除 {forecast['excluded']} 场；"
            f"原因：{json.dumps(forecast['reasons'], ensure_ascii=False)}。",
            "",
        ]
        report = (archive / forecast["path"] / "report.md").read_text(encoding="utf-8")
        # Reuse the actual T06 table, including its EV and exclusion rendering rules.
        lines.append(report.split("## 纯模型与市场对照\n", 1)[1].split("## 比分前五与快照", 1)[0])
        if forecast["predicted"]:
            scores = report.split("## 比分前五与快照\n", 1)[1].split("\n## ", 1)[0]
            lines.append("## 比分前五与快照\n" + scores)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")


def open_national_fixtures(session, now, schedule=None):
    """Unstarted, mapped lottery fixtures, whether or not JC sells them.

    The 14-match forecast does not depend on the JC list (owner's rule, 2026-11-19): every
    mapped fixture of the period whose turn it is becomes a forecast target on its own
    Beijing kick-off day, in every run until the period closes. Nations League rows keep
    their earlier scope (every issue still open). A period listed ahead of its turn adds
    nothing.
    """
    by_day = {}
    issues = list(session.scalars(select(SfcIssue).where(SfcIssue.observed_utc <= now)))
    known = [
        dict(
            issue_no=issue.issue_no,
            sale_end_utc=issue.sale_end_utc,
            official_verification=issue.official_verification,
        )
        for issue in issues
    ]
    windows = period_windows(known, schedule or {}, now)
    state = sequence(windows.values(), now)
    in_line = set(state["in_line"])
    on_sale = in_line.union(state["ahead"])
    for issue in issues:
        if not issue.snapshot or issue.issue_no not in on_sale:
            continue
        for row in refresh_snapshot(session, issue):
            if (
                row.get("source_ended")
                or row.get("mapping") != "matched"
                or not row.get("match_id")
                or row.get("kickoff_basis") == "placeholder"
                or not row.get("kickoff_utc")
            ):
                continue
            if row["league"] != NATIONS_LEAGUE and issue.issue_no not in in_line:
                continue
            kickoff = datetime.fromisoformat(row["kickoff_utc"])
            if kickoff > now:
                by_day.setdefault(kickoff.astimezone(BEIJING).date(), set()).add(row["match_id"])
    return by_day


def _train_dixon_coles(database, stage, run_id, config, params, cutoff):
    database_sha = digest(database)
    models = stage / "models" / run_id
    models.mkdir(parents=True)
    outcomes, fitted = {}, {}
    own_shares, reference_shares = {}, {}
    training_seconds = 0.0
    for league, entry in config["leagues"].items():
        entry = training_profile(league, entry, params)
        selected = resolve_parameters(league, as_of=cutoff, params_file=params)
        model_path = f"models/{run_id}/{league}.pkl"
        train_path = f"models/{run_id}/{league}.train.json"
        result = {
            **entry_definition_metadata(league, entry),
            "training_json_path": train_path,
            "training_cutoff_utc": cutoff.isoformat(),
            "training_database_sha256": database_sha,
            "sources": sorted(entry["sources"]),
            "half_life_days": selected["half_life_days"],
            "parameter_source": selected["source"],
            "predicted": 0,
            "p2_ready": False,
            "p2_label": "实验" if league in T63_LEAGUES else "P2 实验",
            "paper_eligible": False,
        }
        try:
            started = perf_counter()
            try:
                training = train(
                    db=database,
                    league=league,
                    source=",".join(entry["sources"]),
                    since=cutoff - timedelta(days=56),
                    as_of=cutoff,
                    output=stage / model_path,
                    params_file=params,
                )
            finally:
                training_seconds += perf_counter() - started
            model = DixonColes.load(stage / model_path)
            training["model_path"] = model_path
            training["smoke_backtest_since_utc"] = (cutoff - timedelta(days=56)).isoformat()
            training["smoke_backtest_is_p2_evidence"] = False
            _json(stage / train_path, training)
            fitted[league] = model
            own_shares[league] = training.get("half_share_training")
            if "half_share_training_reference" in training:
                reference_shares[league] = training["half_share_training_reference"]
            result.update(
                status="trained",
                model_path=model_path,
                sha256=digest(stage / model_path),
                training_rows=training["training_rows"],
            )
            if exclusions := training.get("placeholder_overlap_exclusions"):
                result["placeholder_overlap_exclusions"] = exclusions
            if cup_selection := training.get("cup_training_selection"):
                result["cup_training_selection"] = cup_selection
            if getattr(model, "pooled", False):
                result["training_leagues"] = model.training_leagues
            LOG.info("%s 训练成功：%s 场", league, training["training_rows"])
        except Exception as exc:
            # One league must not prevent independently fitted leagues from being published.
            LOG.exception("%s 训练失败，继续其他联赛", league)
            (stage / model_path).unlink(missing_ok=True)
            result.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
            _json(stage / train_path, result)
        outcomes[league] = result
    return outcomes, fitted, own_shares, reference_shares, training_seconds


def _dixon_half_shares(fitted, outcomes, own_shares, reference_shares):
    from zucai.predict.hafu_share import combine_shares, tiered_share

    combined = combine_shares(list((own_shares | reference_shares).values()))
    national_combined = combine_shares(list(own_shares.values())) if reference_shares else combined
    half_share_hints = {}
    for league, model in fitted.items():
        hints = tiered_share(
            own_shares.get(league),
            national_combined if league in reference_shares else combined,
            pooled=getattr(model, "pooled", False),
        )
        # T131: keyed by the model's own name, which is what the freeze
        # reads for every competition that model forecasts.
        half_share_hints[model.league] = hints
        outcomes[league]["half_share"] = hints
        if hints is None:
            LOG.warning("%s 半场进球占比不可估计，其比赛不带半全场", league)
    return half_share_hints


def _validate_goal_files(batch, result, goal, absences):
    from zucai.absences import validate_apif_document
    from zucai.forecast_archive import _validate_formal_goal

    _validate_formal_goal(goal, batch, result)
    if absences is not None:
        validate_apif_document(absences, batch, result["run_id"])


def _goal_files(stage, entry):
    goal = json.loads((stage / entry["goal_pricing_path"]).read_bytes())
    path = entry.get("absences_path")
    return goal, json.loads((stage / path).read_bytes()) if path else None


def _write_formal_batch(
    batch, stage, result, completed, *, goal=None, absences=None, revising=False
):
    day = batch["input"]["kickoff_date_beijing"]
    directory = f"forecasts/{day}/{result['run_id']}"
    if ids := started_matches(batch, completed):
        if goal is not None:
            # Never hide disagreement between the original documents by erasing both rows.
            _validate_goal_files(batch, result, goal, absences)
        withdraw(
            batch, ids, FREEZE if revising else DURING, completed, goal=goal, absences=absences
        )
    elif revising:
        return
    else:
        batch["generated_utc"] = completed.isoformat()
    if revising:
        # write_report deliberately refuses existing destinations. Replace only
        # our private four files, never a directory in the published archive.
        with TemporaryDirectory(dir=stage) as temporary:
            path = Path(temporary) / "revision"
            write_report(batch, path)
            for item in path.iterdir():
                item.replace(stage / directory / item.name)
    else:
        write_report(batch, stage / directory)
    reasons = Counter(row["reason"] for row in batch["predictions"] if row["status"] == "excluded")
    entry = result["forecasts"][day] = {
        "path": directory,
        "batch_id": batch["batch_id"],
        "generated_utc": batch["generated_utc"],
        "predicted": sum(row["status"] == "predicted" for row in batch["predictions"]),
        "excluded": sum(reasons.values()),
        "reasons": dict(reasons),
    }
    for name, document in (("goal_pricing", goal), ("absences", absences)):
        if document is not None:
            relative = f"{directory}/{name}.json"
            _json(stage / relative, document)
            entry[f"{name}_path"] = relative


class _KickoffAtCommit(Exception):
    """publish_forecasts restores the previous archive before this reaches the caller."""


@run_resources.measure("写入预测批次", limit=run_resources.PARENT_LIMIT)
def _publish_daily(
    archive, stage, result, batches, *, clock, outcome_keys, check_snapshot, coverage
):
    def check_commit():
        check_snapshot()
        checked = clock.commit if clock else _now()
        if any(started_matches(batch, checked) for batch in batches):
            raise _KickoffAtCommit(checked)

    coverage(clock.preflight if clock else _now())
    check_snapshot()
    checked = clock.preflight if clock else _now()
    while True:
        changed = False
        try:
            for batch in batches:
                if not started_matches(batch, checked):
                    continue
                entry = result["forecasts"][batch["input"]["kickoff_date_beijing"]]
                goal, absences = (
                    _goal_files(stage, entry)
                    if result["formal_model"] == GOAL_PRICING
                    else (None, None)
                )
                _write_formal_batch(
                    batch, stage, result, checked, goal=goal, absences=absences, revising=True
                )
                changed = True
            if result["formal_model"] == GOAL_PRICING:
                for batch in batches:
                    entry = result["forecasts"][batch["input"]["kickoff_date_beijing"]]
                    _validate_goal_files(batch, result, *_goal_files(stage, entry))
        except (KeyError, OSError, TypeError, ValueError) as exc:
            if result["formal_model"] != GOAL_PRICING:
                raise
            raise _FormalGoalFailed(
                "goal_pricing_failed",
                database_sha=result["database_sha256"],
                feed_sha=result["feed_manifest_sha256"],
            ) from exc
        if changed:
            coverage(checked if clock else _now())
        counts = Counter(
            outcome_keys[row["league"]]
            for batch in batches
            for row in batch["predictions"]
            if row["status"] == "predicted" and row["league"] in outcome_keys
        )
        for key, outcome in result["leagues"].items():
            outcome["predicted"] = counts[key]
        result["generated_utc"] = (checked if clock else _now()).isoformat()
        try:
            publish_forecasts(archive, stage, result, before_commit=check_commit)
            return
        except _KickoffAtCommit as exc:
            # Only a still-predicted row can trigger a rollback. Each retry
            # permanently removes at least one and never recomputes a model.
            checked = exc.args[0]


def _goal_worker(directory, request, timeout):
    request_path, output_path = directory / "request.json", directory / "result.json"
    _json(request_path, request)
    run_resources.supervise(
        [
            sys.executable,
            "-m",
            "zucai.predict.goal_pricing.formal",
            "--request",
            str(request_path),
            "--out",
            str(output_path),
        ],
        request["stage"],
        limit=request["memory_limit"],
        timeout=timeout,
        env={
            **os.environ,
            "PYTHONHASHSEED": "0",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        },
    )
    return json.loads(output_path.read_bytes())


def _stage_formal_goal_pricing(
    session,
    stage,
    database,
    batches,
    result,
    version,
    *,
    budget,
    memory_limit,
    job_root,
    clock=None,
    version_parameters=None,
):
    from zucai.predict.goal_pricing.formal import attach_formal_market
    from zucai.predict.goal_pricing.technical import TechnicalRestoreError
    from zucai.publication_history import git_read

    directory = stage / "goal-pricing"
    directory.mkdir()
    database_sha, feed_sha = result["database_sha256"], result["feed_manifest_sha256"]
    try:
        job_technical.require_ready(job_root, result)
        code_sha = os.environ.get("GITHUB_SHA")
        if not code_sha:
            code_sha = (
                git_read(Path(__file__).resolve().parents[2], "rev-parse", "HEAD").decode().strip()
            )
        request = {
            "database": str(database),
            "job_root": str(job_root),
            "feed_manifest_sha256": feed_sha,
            "stage": ("上一任接班" if result.get("formal_requested_version") else "正式计算")
            + " "
            + version,
            "memory_limit": memory_limit,
            "database_sha256": result["database_sha256"],
            "batches": batches,
            "run_id": result["run_id"],
            "code_sha": code_sha,
            "requested_version": version,
        }
        if clock is not None:
            request["generated_utc"] = clock.write.isoformat()
        if version_parameters is not None:
            request["version_parameters"] = version_parameters
        computed = _goal_worker(directory, request, budget)
        if reason := computed.get("reason_code"):
            from zucai.predict.goal_pricing.technical import TECHNICAL_RESTORE_REASONS

            if reason not in (
                TECHNICAL_RESTORE_REASONS
                | {
                    "goal_pricing_version_unavailable",
                    "goal_pricing_parameters_missing",
                    "goal_pricing_parameters_invalid",
                    "goal_pricing_transfers_missing",
                }
            ):
                reason = "goal_pricing_failed"
            raise _FormalGoalFailed(reason)
        adapted = []
        for shell in batches:
            batch_id = shell["batch_id"]
            batch = computed["formal_batches"][batch_id]
            attach_formal_market(session, batch)
            _write_formal_batch(
                batch,
                stage,
                result,
                clock.write if clock else _now(),
                goal=computed["goal_pricing_documents"][batch_id],
                absences=computed.get("absences_documents", {}).get(batch_id),
            )
            adapted.append(batch)
        return adapted
    except TechnicalRestoreError as exc:
        raise _FormalGoalFailed(
            exc.reason_code, database_sha=database_sha, feed_sha=feed_sha
        ) from exc
    except run_resources.MemoryExceeded as exc:
        raise _FormalGoalFailed(
            "goal_pricing_memory", database_sha=database_sha, feed_sha=feed_sha
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise _FormalGoalFailed(
            "goal_pricing_timeout", database_sha=database_sha, feed_sha=feed_sha
        ) from exc
    except _FormalGoalFailed as exc:
        exc.database_sha, exc.feed_sha = database_sha, feed_sha
        raise
    except Exception as exc:
        raise _FormalGoalFailed(
            "goal_pricing_failed", database_sha=database_sha, feed_sha=feed_sha
        ) from exc


def run(archive, params, run_id, *, formal_model=None, **options):
    """Read the pointer once and freeze only the effective formal stream."""
    selected = load_formal_model(override=formal_model)
    return _run_selected(archive, params, run_id, selected, **options)


def _run_selected(archive, params, run_id, selected, *, production_state=None, **options):
    with (
        TemporaryDirectory(prefix="zucai-job-") as tmp,
        run_resources.local_summary(tmp, production_state),
        run_resources.measure("正式阶段父进程", limit=run_resources.PARENT_LIMIT),
    ):
        return _attempts(
            archive,
            params,
            run_id,
            selected,
            production_state=production_state,
            job_root=Path(production_state or tmp).resolve() / "technical",
            **options,
        )


def _attempts(
    archive,
    params,
    run_id,
    selected,
    *,
    job_root,
    production_state,
    sporttery_status="unknown",
    sporttery_publish_status=None,
    feed_commit=None,
    technical_cache=None,
    formal_timeout=None,
    offline_clock=None,
    restore_timeout=None,
    memory_limit_mb=None,
    previous_memory_limit_mb=None,
):
    from zucai.publication_history import PublicationHistoryError, git_read

    overrides = (
        technical_cache,
        formal_timeout,
        offline_clock,
        restore_timeout,
        memory_limit_mb,
        previous_memory_limit_mb,
    )
    if os.environ.get("GITHUB_ACTIONS") == "true" and any(v is not None for v in overrides):
        raise ValueError("技术缓存、时限、内存上限覆盖和拨钟仅用于离线演练")
    if restore_timeout is None:
        restore_timeout = run_resources.RESTORE_SECONDS
    if not 0 < restore_timeout <= run_resources.RESTORE_SECONDS:
        raise ValueError("技术统计还原时限无效")
    for mb in (memory_limit_mb, previous_memory_limit_mb):
        if mb is not None and not 0 < mb * 10**6 <= run_resources.CHILD_LIMIT:
            raise ValueError("内存上限无效")
    clock = OfflineClock.parse(offline_clock) if offline_clock is not None else None
    cutoff = clock.training if clock else _now()
    if formal_timeout is not None and not 0 < formal_timeout <= 60 * 60:
        raise ValueError("新模型正式计算超时须在允许的范围内")
    archive = Path(archive).resolve()
    if feed_commit is None and (
        selected.name == GOAL_PRICING or technical_cache is not None or job_technical.daily_job()
    ):
        try:
            feed_commit = git_read(archive, "rev-parse", "HEAD").decode().strip()
        except PublicationHistoryError:
            LOG.warning("缺少可核实的采集提交，仍可尝试旧模型")
    started = perf_counter()
    has_previous = selected.previous_version is not None
    primary = MODEL_SECONDS - PREVIOUS_SECONDS if has_previous else MODEL_SECONDS
    if formal_timeout is not None:
        primary = formal_timeout / 2 if has_previous else formal_timeout
    arguments = {
        "job_root": job_root,
        "restore_timeout": restore_timeout,
        "memory_limit": memory_limit_mb * 10**6 if memory_limit_mb else run_resources.CHILD_LIMIT,
        "budget_start": started,
        "sporttery_status": sporttery_status,
        "sporttery_publish_status": sporttery_publish_status,
        "feed_commit": feed_commit,
        "production_state": production_state,
        "technical_cache": Path(technical_cache).resolve() if technical_cache is not None else None,
        "formal_deadline": started + primary,
        "cutoff": cutoff,
        "clock": clock,
    }
    try:
        if selected.name == GOAL_PRICING and selected.configuration_error:
            raise _FormalGoalFailed(selected.configuration_error)
        return _run_formal(archive, params, run_id, formal=selected, **arguments)
    except _FormalGoalFailed as exc:
        if selected.name != GOAL_PRICING:
            raise
        LOG.warning("新模型本班未生成（%s），尝试配置的顶班模型", exc.reason_code, exc_info=True)
        failure = exc
        from zucai.predict.goal_pricing.technical import TECHNICAL_RESTORE_REASONS

        restore_failed = exc.reason_code in TECHNICAL_RESTORE_REASONS - {"technical_training_empty"}
        if has_previous and not restore_failed:
            arguments["formal_deadline"] = started + (formal_timeout or MODEL_SECONDS)
            arguments["budget_start"] = started + primary
            if previous_memory_limit_mb is not None:
                arguments["memory_limit"] = previous_memory_limit_mb * 10**6
            arguments["requested_version"] = selected.version
            previous = FormalModel(
                GOAL_PRICING,
                selected.previous_version,
                previous_version=selected.previous_version,
                parameter_documents=selected.parameter_documents,
            )
            try:
                return _run_formal(
                    archive,
                    params,
                    run_id,
                    formal=previous,
                    fallback_reason=exc.reason_code,
                    frozen_database_sha=exc.database_sha,
                    expected_feed_sha=exc.feed_sha,
                    failed_goal_seconds=round(perf_counter() - started, 6),
                    **arguments,
                )
            except _FormalGoalFailed as previous_exc:
                failure = previous_exc
                arguments["fallback_previous_reason"] = previous_exc.reason_code
        return _run_formal(
            archive,
            params,
            run_id,
            formal=FormalModel(DIXON_COLES, None, previous_version=selected.previous_version),
            fallback_reason=exc.reason_code,
            frozen_database_sha=failure.database_sha,
            expected_feed_sha=failure.feed_sha,
            failed_goal_seconds=round(perf_counter() - started, 6),
            **arguments,
        )


def _run_formal(
    archive: Path,
    params: Path | None,
    run_id: str,
    *,
    sporttery_status="unknown",
    sporttery_publish_status=None,
    feed_commit=None,
    production_state: Path | None = None,
    formal,
    fallback_reason=None,
    technical_cache=None,
    formal_deadline,
    budget_start,
    job_root,
    restore_timeout,
    memory_limit,
    cutoff,
    clock=None,
    expected_feed_sha=None,
    frozen_database_sha=None,
    failed_goal_seconds=None,
    requested_version=None,
    fallback_previous_reason=None,
) -> dict:
    """Freeze production, optionally retaining its exact database for later experiments."""
    from zucai.absences import web_enable_time
    from zucai.jc_fixture_backup import officially_excluded, visible_at
    from zucai.jc_fixture_backup import read_state as read_backup_state

    archive, params = Path(archive).resolve(), parameters_path(params)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", run_id):
        raise ValueError("无效 run ID")
    old = verify_forecasts(archive)
    if old and run_id in old["runs"]:
        raise ValueError(f"run ID 已存在：{run_id}")
    if not params.is_file():
        raise ValueError(f"参数文件不存在：{params}")
    config, params_sha = read_parameters(params)
    if not config["leagues"]:
        raise ValueError("参数文件没有联赛条目")
    apif_domestic = apif_history_sources()
    for league, entry in config["leagues"].items():
        _component(league)
        pool = configuration(league, entry)
        allowed = set(SOURCES) if pool else {"jc", "fd"}
        if not pool and league == NATIONS_LEAGUE:
            allowed = {"jc", "apif"}
        if not pool and league in apif_domestic:
            allowed = apif_domestic[league]
        if not entry.get("sources") or not set(entry["sources"]) <= allowed:
            raise ValueError(f"{league} 的训练来源必须显式配置且仅限 {' / '.join(sorted(allowed))}")
        if pool and "jc" not in entry["sources"]:
            raise ValueError(f"{league}每日预测的训练来源须包含 jc，才能注册竞彩目标赛事")
        if league in LEGACY_LEAGUES and set(entry["sources"]) != {"fd", "jc"}:
            raise ValueError("七个旧规联赛的主模型须保留 fd,jc；新来源走独立候选冻结")
    if production_state is not None:
        production_state = Path(production_state).resolve()
        if frozen_database_sha is None:
            production_state.mkdir(parents=True)
    feed_sha = digest(archive / "feed_manifest.json")
    if expected_feed_sha is not None and feed_sha != expected_feed_sha:
        raise ValueError("正式阶段的采集快照已变化，拒绝重算")
    with TemporaryDirectory(prefix="zucai-forecast-") as temporary:
        stage = Path(temporary)
        database = (production_state or stage / "work/data") / "zucai.db"
        with run_resources.measure("读取冻结数据", limit=run_resources.PARENT_LIMIT):
            feed = (
                archive_info(archive)
                if production_state is not None and frozen_database_sha is not None
                else restore_feeds(archive, database)
            )
        write_originals_summary(scan_originals(archive), os.environ.get("GITHUB_STEP_SUMMARY"))
        backup_state = read_backup_state(database.parent)
        jc_backup = backup_state["active"]
        database_sha = digest(database)
        if frozen_database_sha is not None and database_sha != frozen_database_sha:
            raise ValueError("回退时的训练库与原正式阶段冻结记录不符")
        if formal.name == "goal-pricing":
            outcomes, fitted, own_shares, reference_shares, formal_seconds = {}, {}, {}, {}, 0.0
        else:
            with run_resources.measure("Dixon–Coles 训练", limit=run_resources.PARENT_LIMIT):
                outcomes, fitted, own_shares, reference_shares, formal_seconds = _train_dixon_coles(
                    database, stage, run_id, config, params, cutoff
                )
        prediction_time = clock.prediction if clock else _now()
        active_backup = {
            key: evidence
            for key, evidence in jc_backup.items()
            if visible_at(evidence, prediction_time)
        }
        unavailable_backup = jc_backup.keys() - active_backup.keys()
        prospective_evidence = read_evidence(archive, prediction_time)
        for league, model in fitted.items():
            outcomes[league].update(
                model_readiness(model, as_of=prediction_time, params_file=params)
            )
        outcome_keys = {
            target: name for name, model in fitted.items() for target in model_targets(model)
        }
        day = prediction_time.astimezone(BEIJING).date()
        configured_leagues = set(configured_targets(config["leagues"]))
        publications = publication_times(archive, old, require_legacy_history=False) if old else {}
        previous_rows = (
            load_forecasts(archive, prediction_time, publications=publications) if old else ()
        )
        previous_baselines = published_baselines(archive, old, publications, prediction_time)
        blend_deployment = (
            prepare_blends(prediction_time, archive=archive) if formal.name == DIXON_COLES else None
        )
        result = {
            "run_id": run_id,
            **formal.fields(),
            "event_name": os.environ.get("GITHUB_EVENT_NAME") or "local",
            "operation": os.environ.get("ZUCAI_OPERATION") or None,
            "experimental_protocol": "t34a-strict-v1",
            RATING_RUN_KEY: RATING_VERSION,
            "training_cutoff_utc": cutoff.isoformat(),
            "database_sha256": database_sha,
            "params_sha256": params_sha,
            "feed_manifest_sha256": feed_sha,
            "sporttery_publish_status": sporttery_publish_status,
            "feed_snapshot": {
                "commit": feed_commit,
                "run_id": feed.get("run"),
                "created_utc": feed.get("created_utc"),
                "schedule_updated_utc": feed.get("collection", {})
                .get("jc", {})
                .get("schedule_updated_utc"),
                "results_updated_utc": feed.get("collection", {})
                .get("jc", {})
                .get("results_updated_utc"),
            },
            "sporttery_stale": sporttery_publish_status == "failure"
            or sporttery_status != "success"
            or feed["through_beijing"] != day.isoformat()
            or feed.get("collection", {}).get("jc", {}).get("schedule_status", "complete")
            != "complete",
            "status": "complete" if len(fitted) == len(outcomes) else "partial",
            "leagues": outcomes,
            "forecasts": {},
        }
        if formal.name == GOAL_PRICING:
            result["dixon_coles_training_leagues"] = sorted(config["leagues"])
        if fallback_reason:
            result["formal_fallback_reason"] = fallback_reason
            result["formal_primary_attempt_seconds"] = failed_goal_seconds
        if requested_version is not None:
            result["formal_requested_version"] = requested_version
        if fallback_previous_reason is not None:
            result["formal_previous_fallback_reason"] = fallback_previous_reason
        if formal.configuration_error:
            result["formal_configuration_error"] = formal.configuration_error
        batches = []
        engine = get_engine(database)
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql("PRAGMA query_only=ON")
                connection.exec_driver_sql("BEGIN")
                with Session(bind=connection) as session:
                    half_share_hints = _dixon_half_shares(
                        fitted, outcomes, own_shares, reference_shares
                    )
                    catalog = audit_rows(
                        archive, feed, "jc_catalog", prediction_time, all_shards=True
                    )
                    official_clock = (
                        feed.get("collection", {}).get("jc", {}).get("schedule_updated_utc")
                    )
                    unavailable_backup |= officially_excluded(
                        backup_state, catalog, official_clock, prediction_time, session=session
                    )
                    paused = not_yet_on_sale(catalog, prediction_time)
                    catalog = with_backup_catalog(catalog, active_backup, (), prediction_time)
                    coverage = jc_coverage(prediction_time, catalog)
                    result["jc_extra_dates"] = sorted(
                        d.isoformat() for d, ids in coverage.items() if ids is not None
                    )
                    schedule = feed.get("collection", {}).get("sfc", {}).get("official_schedule")
                    national = open_national_fixtures(session, prediction_time, schedule)
                    result["sfc_extra_dates"] = sorted(
                        d.isoformat() for d in national.keys() - coverage.keys()
                    )
                    for forecast_day in sorted(coverage.keys() | national.keys()):
                        start = datetime.combine(forecast_day, time(), BEIJING)
                        keys = list(
                            session.scalars(
                                select(Match.match_id)
                                .where(
                                    Match.source == "jc",
                                    Match.kickoff_utc >= start,
                                    Match.kickoff_utc < start + timedelta(days=1),
                                )
                                .order_by(Match.kickoff_utc, Match.match_id)
                            )
                        )
                        if forecast_day not in coverage:
                            keys = []
                        elif coverage[forecast_day] is not None:
                            keys = [key for key in keys if key in coverage[forecast_day]]
                        sfc_only = national.get(forecast_day, set()).difference(keys)
                        keys.extend(sorted(sfc_only))
                        if unavailable_backup:
                            keys = [key for key in keys if key not in unavailable_backup]
                            sfc_only -= unavailable_backup
                        started = perf_counter()
                        batch = predict_batch(
                            session,
                            model_files=[stage / outcomes[k]["model_path"] for k in fitted],
                            as_of=prediction_time,
                            generated=prediction_time,
                            match_ids=keys,
                            sfc_only_ids=sfc_only,
                            params_file=params,
                            market_weight=0,
                            persist=False,
                            allow_empty=True,
                            **({"include_market": False} if formal.name == "goal-pricing" else {}),
                            prospective_evidence=prospective_evidence,
                            half_share_hints=half_share_hints,
                            **({"jc_backup": active_backup} if active_backup else {}),
                            **({"jc_not_on_sale": paused} if paused else {}),
                        )
                        if forecast_day not in coverage:
                            batch["input"]["scope"] = "sfc_only"
                        elif coverage[forecast_day] is not None:
                            batch["input"]["scope"] = "jc_spillover"
                            batch["input"]["jc_scope_match_ids"] = sorted(coverage[forecast_day])
                        batch["input"]["kickoff_date_beijing"] = forecast_day.isoformat()
                        batch["batch_id"] = f"{run_id}-{forecast_day}"
                        batch.update(formal.fields())
                        if fallback_reason:
                            batch["formal_fallback_reason"] = fallback_reason
                        if formal.name != "goal-pricing":
                            freeze_blends(batch, deployment=blend_deployment)
                        formal_seconds += perf_counter() - started
                        batches.append(batch)
                        if formal.name != "goal-pricing":
                            _write_formal_batch(
                                batch, stage, result, clock.write if clock else _now()
                            )
                    # Native legacy runs still need the same database for the optional stages.
                    if formal.name == GOAL_PRICING or (
                        production_state is not None
                        and (technical_cache is not None or job_technical.daily_job())
                        and feed.get("technical_data", {}).get("version") in (2, 3)
                    ):
                        job_technical.prepare(
                            job_root,
                            archive,
                            database,
                            result,
                            cache=technical_cache,
                            timeout=restore_timeout,
                            limit=run_resources.CHILD_LIMIT,
                        )
                    if formal.name == "goal-pricing":
                        started = perf_counter()
                        batches = _stage_formal_goal_pricing(
                            session,
                            stage,
                            database,
                            batches,
                            result,
                            formal.version,
                            budget=formal_deadline - budget_start,
                            memory_limit=memory_limit,
                            job_root=job_root,
                            clock=clock,
                            **(
                                {"version_parameters": formal.parameter_documents[formal.version]}
                                if formal.parameter_documents
                                and formal.version in formal.parameter_documents
                                else {}
                            ),
                        )
                        formal_seconds += perf_counter() - started
                    backup_info = feed.get("collection", {}).get("jc_backup", {})
                    backup_gaps = [
                        {
                            **gap,
                            "observed_utc": gap.get("observed_utc")
                            or backup_info.get("observed_utc"),
                        }
                        for gap in backup_info.get("gaps", ())
                    ]

                    def write_coverage(generated):
                        coverage_document = build_coverage(
                            session,
                            run_id=run_id,
                            as_of=prediction_time,
                            generated=generated,
                            catalog=with_backup_catalog(catalog, {}, backup_gaps, prediction_time),
                            skipped=audit_rows(
                                archive, feed, "jc_skipped", prediction_time, all_shards=True
                            ),
                            schedule=schedule,
                            batches=batches,
                            configured_leagues=configured_leagues,
                            previous_rows=previous_rows,
                            previous_baselines=previous_baselines,
                        )
                        result["coverage_path"] = f"forecasts/{day}/{run_id}/coverage.json"
                        _json(stage / result["coverage_path"], coverage_document)

                    def check_snapshot():
                        if (
                            digest(database) != database_sha
                            or digest(params) != params_sha
                            or digest(archive / "feed_manifest.json") != feed_sha
                        ):
                            raise ValueError("训练库或参数文件在运行期间发生变化，拒绝发布")

                    result["formal_train_predict_seconds"] = round(formal_seconds, 6)
                    enabled_at = web_enable_time()
                    result["web_facts_enabled_at_utc"] = (
                        enabled_at.isoformat() if enabled_at else None
                    )
                    _publish_daily(
                        archive,
                        stage,
                        result,
                        batches,
                        clock=clock,
                        outcome_keys=outcome_keys,
                        check_snapshot=check_snapshot,
                        coverage=write_coverage,
                    )
        finally:
            engine.dispose()
        if production_state is None and formal.name == DIXON_COLES:
            result = _freeze_additions(
                archive,
                stage,
                database,
                feed,
                batches,
                result,
                config,
                clock=(lambda: clock.commit) if clock else _now,
            )
    _summary(archive, result)
    LOG.info(
        "预测归档 %s：%s；%d/%d 个联赛训练成功",
        run_id,
        result["status"],
        len(fitted),
        len(outcomes),
    )
    return result


def _freeze_additions(
    archive,
    stage,
    database,
    feed,
    batches,
    result,
    config,
    *,
    state=None,
    old_batches=None,
    offline_experiments=False,
    unavailable_batches=(),
    clock=None,
):
    old_batches = batches if old_batches is None else old_batches
    run_id = result["run_id"]
    clock = clock or _now
    cutoff = datetime.fromisoformat(result["training_cutoff_utc"])
    # The approved legacy stream is already immutable. Source candidates use
    # the identical training/prediction cutoffs and never replace that stream.
    candidate_stage = "training"
    try:
        from zucai.source_version_archive import (
            attach_source_versions,
            record_source_version_failure,
        )
        from zucai.source_version_training import predict_candidates, train_candidates

        candidates = {}
        if not unavailable_batches:
            candidates, candidate_models, candidate_params = train_candidates(
                database, stage, run_id, cutoff, config, trainer=train
            )
        if candidates:
            candidate_stage = "prediction"
            candidate_engine = get_engine(database)
            try:
                with candidate_engine.connect() as connection:
                    connection.exec_driver_sql("PRAGMA query_only=ON")
                    connection.exec_driver_sql("BEGIN")
                    with Session(bind=connection) as session:
                        documents = {
                            batch["input"]["kickoff_date_beijing"]: predict_candidates(
                                session,
                                primary=batch,
                                outcomes=candidates,
                                fitted=candidate_models,
                                params_path=candidate_params,
                                clock=clock,
                            )
                            for batch in old_batches
                        }
            finally:
                candidate_engine.dispose()
            candidate_stage = "freeze"
            if result.get("formal_model") == GOAL_PRICING:
                (archive / "models" / run_id).mkdir(parents=True, exist_ok=True)
            result = attach_source_versions(
                archive, stage, run_id, candidates, documents, clock=clock
            )
    except Exception as exc:
        LOG.exception("新来源候选冻结失败；已冻结旧版与原实验联赛结果保持原样")
        try:
            result = record_source_version_failure(
                archive, run_id, candidate_stage, exc, clock=clock
            )
        except Exception:
            LOG.exception("新来源候选失败状态写入失败；已冻结主运行保持原样")

    from zucai.experimental_archive import OfflineExperimentRelease, freeze_parallel
    from zucai.parlay.archive import capture_injury_views
    from zucai.predict.experiments.parallel import raw_json, sha

    captured_injuries, catalogue_injuries = {}, {}

    def on_restored(working):
        captured, catalogue = capture_injury_views(working, batches, catalogue_scope=True)
        captured_injuries.update(captured)
        catalogue_injuries.update(catalogue)
        if state is not None:
            staged = {
                "run_id": run_id,
                "batches": {
                    batch["batch_id"]: {
                        "as_of_utc": batch["as_of_utc"],
                        "matches": captured_injuries[batch["batch_id"]],
                    }
                    for batch in batches
                },
            }
            for batch_id, matches in catalogue_injuries.items():
                staged["batches"][batch_id]["catalogue_matches"] = matches
            _atomic_write(
                state / "parlay-injuries.json", raw_json(dict(payload=staged, sha256=sha(staged)))
            )

    options = {}
    if unavailable_batches:
        options["unavailable_batches"] = unavailable_batches
    if offline_experiments:
        options["release_factory"] = lambda: OfflineExperimentRelease(state)
    try:
        result = freeze_parallel(
            archive,
            database,
            feed,
            old_batches,
            result,
            clock=clock,
            on_restored=on_restored,
            **options,
        )
    except Exception:
        if state is not None:
            raise  # The workflow discards this worktree and records the failure independently.
        LOG.exception("实验归档失败，已冻结的正式预测不受影响")
    return _freeze_injury_attachments(
        archive,
        database,
        result,
        batches,
        captured_injuries,
        catalogue_injuries=catalogue_injuries,
        clock=clock,
    )


def _freeze_injury_attachments(
    archive, database, run, batches, captured_injuries, *, catalogue_injuries=None, clock=None
):
    from zucai.absences import make_apif_document
    from zucai.forecast_archive import attach_absences
    from zucai.parlay.archive import freeze

    clock = clock or _now

    run_id = run["run_id"]
    try:
        run = freeze(archive, database, run_id, captured_injuries=captured_injuries, clock=clock)
    except Exception:
        LOG.exception("纸面复式归档失败，已冻结的正式与实验预测不受影响")
    for batch in batches:
        day = batch["input"]["kickoff_date_beijing"]
        if "absences_path" in run["forecasts"][day]:
            continue
        try:
            batch_id = batch["batch_id"]
            matches = captured_injuries.get(batch_id, {}) | (catalogue_injuries or {}).get(
                batch_id, {}
            )
            document = make_apif_document(
                batch,
                run_id,
                matches,
                generated_utc=clock().isoformat(),
            )
            run = attach_absences(archive, document, run_id, day)
        except Exception:
            LOG.exception("赛前缺阵归档失败（%s），其他预测归档已保留", day)
    return _freeze_web_facts_attachments(archive, run, batches, clock=clock)


def _freeze_web_facts_attachments(archive, run, batches, *, clock=None):
    from zucai.absences import make_web_facts_attachment
    from zucai.forecast_archive import attach_web_facts

    clock = clock or _now
    if "web_facts_enabled_at_utc" not in run:
        return run
    run_id = run["run_id"]
    enabled_at = run["web_facts_enabled_at_utc"]
    for batch in batches:
        if batch["input"].get("scope") == "sfc_only":
            continue
        day = batch["input"]["kickoff_date_beijing"]
        if "web_facts_path" in run["forecasts"][day]:
            continue
        try:
            document = make_web_facts_attachment(
                archive, batch, run_id, generated_utc=clock(), enabled_at=enabled_at
            )
            run = attach_web_facts(archive, document, run_id, day)
        except Exception:
            LOG.exception("联网记录清单归档失败（%s），其他预测归档已保留", day)
    return run


def _read_staged_injuries(state, run_id, batches):
    from zucai.absences import batch_match_ids
    from zucai.predict.experiments.parallel import sha

    path = state / "parlay-injuries.json"
    if not path.is_file():
        return {}, {}
    try:
        record = json.loads(path.read_bytes())
        staged = record["payload"]
        if staged["run_id"] != run_id or sha(staged) != record["sha256"]:
            raise ValueError("赛前缺阵暂存与运行号或哈希不符")
        captured, catalogue = {}, {}
        for batch in batches:
            batch_id = batch["batch_id"]
            evidence = staged["batches"][batch_id]
            matches = evidence["matches"]
            expanded = evidence.get("catalogue_matches", {})
            if (
                evidence["as_of_utc"] != batch["as_of_utc"]
                or not isinstance(matches, dict)
                or not matches.keys() <= batch_match_ids(batch)
                or not isinstance(expanded, dict)
                or not expanded.keys() <= matches.keys()
            ):
                raise ValueError("赛前缺阵暂存与预测批次不符")
            captured[batch_id] = matches
            if expanded:
                catalogue[batch_id] = expanded
        return captured, catalogue
    except (OSError, KeyError, TypeError, ValueError):
        LOG.exception("赛前缺阵暂存不可用；缺口保持未知")
        return {}, {}


def _read_frozen_run(archive, run_id, *, require_publication=False):
    manifest = verify_forecasts(archive)
    if not manifest or run_id not in manifest["runs"]:
        raise ValueError("找不到本次已冻结的正式预测")
    run = manifest["runs"][run_id]
    batches = []
    for forecast in sorted(run["forecasts"].values(), key=lambda item: item["path"]):
        name = f"{forecast['path']}/forecast.json"
        if require_publication:
            from zucai.forecast_publication import _validated_receipt

            if _validated_receipt(archive, forecast, name, "", manifest["files"][name]) is None:
                raise ValueError(f"正式预测缺少有效发布回执：{name}")
        batches.append(load_batch(archive / name))
    return run, batches, manifest["files"]


def _read_frozen_absences(archive, run, batches, files):
    """Return the verified API rosters published for these exact forecast batches."""
    from zucai.absences import validate_apif_document
    from zucai.forecast_publication import _validated_receipt

    documents = {}
    now = _now()
    for batch in batches:
        day = batch["input"]["kickoff_date_beijing"]
        entry = run["forecasts"][day]
        if not (name := entry.get("absences_path")):
            continue
        try:
            expected = files[name]
            receipt = _validated_receipt(archive, entry, name, "absences_", expected)
            if receipt is None:
                raise ValueError("赛前缺阵文件缺少有效发布回执")
            if datetime.fromisoformat(receipt["published_utc"]) > now:
                raise ValueError("赛前缺阵文件回执时间晚于本次后台读取")
            content = (archive / name).read_bytes()
            if sha256(content).hexdigest() != expected:
                raise ValueError("赛前缺阵文件哈希不符")
            documents[batch["batch_id"]] = validate_apif_document(
                json.loads(content), batch, run["run_id"]
            )
        except (KeyError, OSError, TypeError, ValueError) as exc:
            LOG.warning("进球定价后台沿用未知名单（%s）：%s", day, exc)
    return documents


def _resume_run(archive, run_id, production_state):
    run, batches, _ = _read_frozen_run(archive, run_id)
    database = production_state / "zucai.db"
    if not database.is_file() or digest(database) != run["database_sha256"]:
        raise ValueError("实验阶段的训练库与正式冻结记录不符")
    if digest(archive / "feed_manifest.json") != run["feed_manifest_sha256"]:
        raise ValueError("实验阶段的采集快照与正式冻结记录不符")
    return run, database, batches


def _legacy_experiment_inputs(archive, run, batches):
    from zucai.frozen_models import load_old_batch

    if run.get("formal_model") != GOAL_PRICING:
        return batches, []
    available, unavailable = [], []
    for batch in batches:
        entry = run["forecasts"][batch["input"]["kickoff_date_beijing"]]
        old, reason = load_old_batch(
            archive, entry, run_id=run["run_id"], formal_batch=batch, require_publication=True
        )
        if old is None:
            unavailable.append((batch, reason))
        else:
            available.append(old)
    return available, unavailable


def run_dixon_coles(archive, run_id, production_state, *, params=None, reason=None):
    """Use the original cutoff and fixture IDs only after the new formal output is published."""
    from zucai.forecast_archive import attach_dixon_coles
    from zucai.forecast_publication import _require_formal_goal_receipts
    from zucai.jc_fixture_backup import read_state as read_backup_state
    from zucai.jc_fixture_backup import visible_at

    archive, state = Path(archive).resolve(), Path(production_state).resolve()
    run, batches, files = _read_frozen_run(archive, run_id, require_publication=True)
    if run.get("formal_model") != GOAL_PRICING:
        raise ValueError("仅在进球定价是本班正式模型时运行旧模型后台")
    if reason is not None and reason not in GOAL_PRICING_UNAVAILABLE_REASONS:
        raise ValueError("未知旧模型后台未生成原因")
    for entry in run["forecasts"].values():
        _require_formal_goal_receipts(archive, entry, files)
    missing = [
        batch
        for batch in batches
        if "dixon_coles_path" not in run["forecasts"][batch["input"]["kickoff_date_beijing"]]
    ]
    if not missing:
        return run
    calculated = {}
    elapsed = None
    if reason is None:
        run, database, _ = _resume_run(archive, run_id, state)
        params = parameters_path(params)
        config, params_sha = read_parameters(params)
        if params_sha != run["params_sha256"]:
            raise ValueError("旧模型后台的参数与正式冻结记录不符")
        cutoff = datetime.fromisoformat(run["training_cutoff_utc"])
        jc_backup = read_backup_state(database.parent)["active"]
        started = perf_counter()
        with TemporaryDirectory(prefix="zucai-dixon-coles-") as temporary:
            stage = Path(temporary)
            outcomes, fitted, own_shares, reference_shares, _ = _train_dixon_coles(
                database, stage, run_id, config, params, cutoff
            )
            if not fitted:
                raise ValueError("旧模型后台没有训练成功的联赛")
            hints = _dixon_half_shares(fitted, outcomes, own_shares, reference_shares)
            engine = get_engine(database)
            try:
                with engine.connect() as connection:
                    connection.exec_driver_sql("PRAGMA query_only=ON")
                    connection.exec_driver_sql("BEGIN")
                    with Session(bind=connection) as session:
                        for formal in missing:
                            as_of = datetime.fromisoformat(formal["as_of_utc"])
                            backup = {k: v for k, v in jc_backup.items() if visible_at(v, as_of)}
                            paused = {
                                r["match_id"]
                                for r in formal["predictions"]
                                if r.get("jc_sale_status") == "not_yet_on_sale"
                            }
                            legacy = predict_batch(
                                session,
                                model_files=[stage / outcomes[k]["model_path"] for k in fitted],
                                as_of=as_of,
                                generated=as_of,
                                match_ids=formal["input"]["match_ids"],
                                sfc_only_ids=[
                                    r["match_id"]
                                    for r in formal["predictions"]
                                    if r.get("sfc_only")
                                ],
                                params_file=params,
                                market_weight=0,
                                persist=False,
                                allow_empty=True,
                                prospective_evidence=read_evidence(archive, as_of),
                                half_share_hints=hints,
                                **({"jc_backup": backup} if backup else {}),
                                **({"jc_not_on_sale": paused} if paused else {}),
                            )
                            retain_exclusions(formal, legacy)
                            freeze_blends(legacy, deployment=prepare_blends(as_of, archive=archive))
                            calculated[formal["batch_id"]] = legacy
            finally:
                engine.dispose()
        if digest(database) != run["database_sha256"] or digest(params) != params_sha:
            raise ValueError("旧模型后台运行期间输入变化")
        elapsed = round(perf_counter() - started, 6)
    for batch in missing:
        legacy = calculated.get(batch["batch_id"], {})
        document = {
            "schema_version": 1,
            "run_id": run_id,
            "batch_id": batch["batch_id"],
            "as_of_utc": batch["as_of_utc"],
            "generated_utc": _now().isoformat(),
            "status": "complete" if reason is None else "unavailable",
            "reason_code": f"dixon_coles_{reason}" if reason else None,
            "models": legacy.get("models", []),
            "predictions": legacy.get("predictions", []),
            "train_predict_seconds": elapsed,
        }
        run = attach_dixon_coles(archive, document, run_id, batch["input"]["kickoff_date_beijing"])
    if elapsed is not None and (summary := os.environ.get("GITHUB_STEP_SUMMARY")):
        with Path(summary).open("a", encoding="utf-8") as output:
            output.write(f"\n旧模型后台训练 + 出预测：{elapsed:.3f} 秒。\n")
    return run


def run_experiments(archive, params, run_id, production_state, *, offline_experiments=False):
    """Continue the same frozen run in the separately publishable experiment worktree."""
    archive, state = Path(archive).resolve(), Path(production_state).resolve()
    if offline_experiments:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            raise ValueError("本地保存实验附件仅用于离线演练")
        if not (state / "technical" / "receipt.json").is_file():
            raise ValueError("离线实验需要本班的技术统计还原记录")
    run, database, batches = _resume_run(archive, run_id, state)
    config, params_sha = read_parameters(parameters_path(params))
    if params_sha != run["params_sha256"]:
        raise ValueError("实验阶段的参数与正式冻结记录不符")
    feed = archive_info(archive)
    old_batches, unavailable = _legacy_experiment_inputs(archive, run, batches)
    with TemporaryDirectory(prefix="zucai-forecast-extras-") as temporary:
        return _freeze_additions(
            archive,
            Path(temporary),
            database,
            feed,
            batches,
            run,
            config,
            state=state,
            old_batches=old_batches,
            offline_experiments=offline_experiments,
            unavailable_batches=unavailable,
        )


def record_experiment_unavailable(archive, run_id, production_state, *, reason):
    """Keep missing evidence for this run without replacing any frozen probabilities."""
    from zucai.experimental_archive import freeze_unavailable

    if reason not in EXPERIMENT_UNAVAILABLE_REASONS:
        raise ValueError("无效实验未生成原因")
    archive, state = Path(archive).resolve(), Path(production_state).resolve()
    run, database, batches = _resume_run(archive, run_id, state)
    missing = [
        batch
        for batch in batches
        if "experimental_path" not in run["forecasts"][batch["input"]["kickoff_date_beijing"]]
    ]
    if missing:
        old_batches, unavailable = _legacy_experiment_inputs(archive, run, missing)
        run = freeze_unavailable(
            archive,
            old_batches,
            run,
            reason=reason,
            clock=_now,
            **({"unavailable_batches": unavailable} if unavailable else {}),
        )
    captured_injuries, catalogue_injuries = _read_staged_injuries(state, run_id, batches)
    return _freeze_injury_attachments(
        archive, database, run, batches, captured_injuries, catalogue_injuries=catalogue_injuries
    )


def _goal_pricing_technical_source(archive, run, directory, *, restore):
    from zucai.predict.goal_pricing.new_teams import PROVIDERS, SCORES
    from zucai.predict.goal_pricing.t263_halves import HALF_FILE
    from zucai.predict.goal_pricing.t263_transfers import MANIFEST as TRANSFERS_MANIFEST
    from zucai.predict.goal_pricing.technical import TechnicalRestoreError
    from zucai.publication_history import git_read
    from zucai.referees import FILES as REFEREES
    from zucai.stats_archive import ROWS_MANIFEST
    from zucai.stats_audit import is_audit_file
    from zucai.stats_failures import SCOPED_AUDIT
    from zucai.stats_scope import copy_directory

    commit = run.get("feed_snapshot", {}).get("commit")
    manifest_sha = None
    try:
        if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit):
            raise ValueError("正式冻结记录缺少采集提交")
        git_read(archive, "merge-base", "--is-ancestor", commit, "HEAD")
        feed_raw = git_read(archive, "show", f"{commit}:feed_manifest.json")
        if sha256(feed_raw).hexdigest() != run["feed_manifest_sha256"]:
            raise ValueError("正式冻结的采集清单哈希不符")
        files = json.loads(feed_raw)["files"]
        manifest_sha = files[ROWS_MANIFEST]
        if not isinstance(manifest_sha, str) or not re.fullmatch(r"[a-f0-9]{64}", manifest_sha):
            manifest_sha = None
            raise ValueError("正式冻结的技术数据清单哈希无效")

        def frozen_file(key):
            raw = git_read(archive, "show", f"{commit}:{key}")
            if sha256(raw).hexdigest() != files[key]:
                raise ValueError(f"正式冻结的技术数据文件哈希不符：{key}")
            return raw

        if restore:
            for key in (
                ROWS_MANIFEST,
                *(key for key in sorted(files) if is_audit_file(key)),
                "state/audit/injuries_ingest_audit.csv",
                SCOPED_AUDIT,
                *map(SCORES.format, PROVIDERS),
            ):
                if key in files:
                    destination = directory / key
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(frozen_file(key))
            copy_directory(directory, frozen_file)
            # The optional list must not invalidate the technical rows or their proofs.
            if TRANSFERS_MANIFEST in files:
                try:
                    _atomic_write(directory / TRANSFERS_MANIFEST, frozen_file(TRANSFERS_MANIFEST))
                except (OSError, ValueError) as exc:
                    LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)
            # All of them or none: half a record would change what a man or a side is like.
            for names, missing in (
                (
                    [key for name in REFEREES if (key := f"state/audit/{name}") in files],
                    "裁判的名字没有还原，要用它的版本这一班都当普通裁判：%s",
                ),
                (
                    [key for key in sorted(files) if HALF_FILE.fullmatch(key)],
                    "上下半场的数没有还原，要用它的版本这一班都当没有：%s",
                ),
            ):
                written = []
                try:
                    if not names:
                        raise ValueError("采集清单里没有")
                    (directory / names[0]).parent.mkdir(parents=True, exist_ok=True)
                    for key, raw in {key: frozen_file(key) for key in names}.items():
                        _atomic_write(directory / key, raw)
                        written.append(directory / key)
                except (OSError, ValueError) as exc:
                    for path in written:
                        path.unlink(missing_ok=True)
                    LOG.warning(missing, exc)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise TechnicalRestoreError(
            "technical_data_invalid", str(exc), manifest_sha256=manifest_sha
        ) from exc
    return directory / ROWS_MANIFEST, manifest_sha


def run_goal_pricing(archive, run_id, production_state, *, code_sha, reason=None, release=None):
    """Add isolated goal-pricing evidence to a disposable worktree after formal publication."""
    from zucai.forecast_archive import attach_goal_pricing
    from zucai.predict.goal_pricing.daily import (
        DEFAULT_PARAMS,
        build_attachments,
        frozen_exclusions,
        unavailable_attachment,
    )
    from zucai.predict.goal_pricing.technical import (
        TechnicalRestoreError,
    )

    archive = Path(archive).resolve()
    if reason is not None and reason not in GOAL_PRICING_UNAVAILABLE_REASONS:
        raise ValueError("无效进球定价后台未生成原因")
    run, batches, files = _read_frozen_run(archive, run_id, require_publication=True)
    missing = [
        batch
        for batch in batches
        if "goal_pricing_path" not in run["forecasts"][batch["input"]["kickoff_date_beijing"]]
    ]
    if not missing:
        return run
    formal_seconds = run.get("formal_train_predict_seconds")
    technical_restore_seconds = manifest_sha = technical_rows = None
    with TemporaryDirectory(prefix="zucai-goal-pricing-") as temporary:
        started = perf_counter()
        try:
            directory = Path(temporary)
            database, technical, technical_restore_seconds, manifest_sha = job_technical.background(
                archive, run, production_state, directory, reason=reason, release=release
            )
            if reason is None:
                technical_rows = technical.rows
                documents = build_attachments(
                    database,
                    missing,
                    run_id,
                    code_sha=code_sha,
                    formal_seconds=formal_seconds,
                    technical=technical,
                    technical_restore_seconds=technical_restore_seconds,
                    absences=_read_frozen_absences(archive, run, missing, files),
                    exclusions={b["batch_id"]: frozen_exclusions(b) for b in missing},
                )
        except TechnicalRestoreError as exc:
            if reason is None:
                reason = exc.reason_code
                if technical_restore_seconds is None:
                    technical_restore_seconds = perf_counter() - started
                LOG.warning("进球定价后台技术数据不可用（%s）：%s", reason, exc)
            manifest_sha = manifest_sha or exc.manifest_sha256
    if reason is not None:
        params_sha = digest(DEFAULT_PARAMS) if DEFAULT_PARAMS.is_file() else None
        documents = {
            batch["batch_id"]: unavailable_attachment(
                batch,
                run_id,
                reason=reason,
                code_sha=code_sha,
                database_sha256=run["database_sha256"],
                formal_seconds=formal_seconds,
                params_sha256=params_sha,
                technical_manifest_sha256=manifest_sha,
                technical_rows=technical_rows,
                technical_restore_seconds=technical_restore_seconds,
                with_absences=True,
            )
            for batch in missing
        }
    for batch in missing:
        run = attach_goal_pricing(
            archive,
            documents[batch["batch_id"]],
            run_id,
            batch["input"]["kickoff_date_beijing"],
        )
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        if reason is None:
            timings = [doc["timings_seconds"] for doc in documents.values()]
            restore = timings[0]["restore_technical"]
            read = timings[0]["read"]
            fit_by_cutoff = {
                doc["as_of_utc"]: doc["timings_seconds"]["fit"] for doc in documents.values()
            }
            fit = sum(fit_by_cutoff.values())
            predict = sum(batch["predict"] for batch in timings)
            duration = (
                f"{read + fit + predict:.3f} 秒"
                f"（本班取回技术行 {restore:.3f} 秒另计，读数 {read:.3f}、"
                f"拟合 {fit:.3f}、出预测 {predict:.3f} 秒）"
            )
        else:
            duration = f"后台未生成（{reason}），分段用时不可用"
            if technical_restore_seconds is not None:
                duration += f"，已耗技术行取回时间 {technical_restore_seconds:.3f} 秒"
        formal_duration = f"{formal_seconds:.3f} 秒" if formal_seconds is not None else "未记录"
        with Path(summary).open("a", encoding="utf-8") as output:
            output.write(
                f"\n进球定价后台计算：{duration}；正式模型训练 + 出预测：{formal_duration}。\n"
            )
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "run",
            "experiments",
            "experiment-unavailable",
            "goal-pricing",
            "dixon-coles",
            "previous-goal-pricing",
        ],
    )
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--params", type=Path, help="默认遵循 ZUCAI_PARAMS / T16 定位规则")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--sporttery-status", default="unknown")
    parser.add_argument(
        "--sporttery-publish-status", default=os.environ.get("SPORTTERY_PUBLISH_STATUS") or None
    )
    parser.add_argument("--feed-commit")
    parser.add_argument("--production-state", type=Path)
    parser.add_argument(
        "--reason", choices=EXPERIMENT_UNAVAILABLE_REASONS + GOAL_PRICING_UNAVAILABLE_REASONS
    )
    parser.add_argument("--code-sha")
    parser.add_argument("--formal-model", help="仅离线：dixon-coles 或 goal-pricing:<版本>")
    parser.add_argument("--technical-cache", type=Path, help="离线演练使用的技术统计附件目录")
    parser.add_argument(
        "--offline-experiments", action="store_true", help="仅离线：实验附件存入本班临时目录"
    )
    parser.add_argument("--formal-timeout", type=float, help="仅离线：进球定价尝试的总秒数")
    parser.add_argument("--restore-timeout", type=float, help="仅离线：技术统计还原秒数")
    parser.add_argument("--memory-limit-mb", type=int, help="仅离线：正式计算进程树内存上限")
    parser.add_argument("--previous-memory-limit-mb", type=int, help="仅离线：上一任接班内存上限")
    parser.add_argument(
        "--offline-clock",
        nargs=5,
        metavar=("TRAIN", "AS_OF", "WRITE", "CHECK", "COMMIT"),
        help="仅离线演练：训练、预测、写批、发布前、发布时五个带时区时间",
    )
    args = parser.parse_args()
    if args.offline_experiments and args.command != "experiments":
        parser.error("--offline-experiments 仅支持 experiments")
    if args.command != "run" and any(
        value is not None
        for value in (
            args.offline_clock,
            args.restore_timeout,
            args.formal_timeout,
            args.technical_cache,
            args.memory_limit_mb,
            args.previous_memory_limit_mb,
            args.formal_model,
        )
    ):
        parser.error("--offline-clock 等离线覆盖仅支持 run")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command != "run" and args.production_state is None:
        parser.error("独立实验阶段需要 --production-state")
    if args.command == "experiments":
        result = run_experiments(
            args.archive,
            args.params,
            args.run_id,
            args.production_state,
            offline_experiments=args.offline_experiments,
        )
        if "experimental_release" not in result and (
            summary := os.environ.get("GITHUB_STEP_SUMMARY")
        ):
            with Path(summary).open("a", encoding="utf-8") as output:
                output.write("\n实验未生成。缺席原因见本班实验归档和计算日志。\n")
        return
    if args.command == "experiment-unavailable":
        if args.reason is None:
            parser.error("实验未生成需要 --reason")
        record_experiment_unavailable(
            args.archive, args.run_id, args.production_state, reason=args.reason
        )
        return
    if args.command == "dixon-coles":
        run_dixon_coles(
            args.archive, args.run_id, args.production_state, params=args.params, reason=args.reason
        )
        return
    if args.command == "previous-goal-pricing":
        from zucai.previous_goal_pricing import run as run_previous

        code_sha = args.code_sha or os.environ.get("GITHUB_SHA")
        if code_sha is None:
            parser.error("上一任模型后台需要 --code-sha")
        run_previous(
            args.archive,
            args.run_id,
            args.production_state,
            code_sha=code_sha,
            reason=args.reason,
        )
        return
    if args.command == "goal-pricing":
        if args.code_sha is None:
            parser.error("进球定价后台需要 --code-sha")
        run_goal_pricing(
            args.archive,
            args.run_id,
            args.production_state,
            code_sha=args.code_sha,
            reason=args.reason,
        )
        return
    run(
        args.archive,
        args.params,
        args.run_id,
        sporttery_status=args.sporttery_status,
        sporttery_publish_status=args.sporttery_publish_status,
        feed_commit=args.feed_commit,
        production_state=args.production_state,
        formal_model=args.formal_model,
        technical_cache=args.technical_cache,
        formal_timeout=args.formal_timeout,
        restore_timeout=args.restore_timeout,
        memory_limit_mb=args.memory_limit_mb,
        previous_memory_limit_mb=args.previous_memory_limit_mb,
        offline_clock=args.offline_clock,
    )


if __name__ == "__main__":
    main()
