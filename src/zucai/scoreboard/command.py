"""Restore an archive read-only, then publish only the independent scoreboard files."""

import argparse
import hashlib
import json
import logging
import os
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest, restore_feeds
from zucai.daily_picks import update as update_daily_picks
from zucai.forecast_archive import _path, verify_forecasts
from zucai.forecast_publication import publication_times
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model
from zucai.market_blend import prepare_blends
from zucai.parlay import paper as parlay_paper
from zucai.parlay.archive import load_documents
from zucai.predict.experiments.global_rating_contract import RATING_RUN_KEY, RATING_VERSION
from zucai.publication_history import publication_updates
from zucai.scoreboard import baselines, monthly, monthly_review, team_market_blend
from zucai.scoreboard import paper as paper_accounts
from zucai.scoreboard.experimental import (
    load_experiments,
    render_experiments,
    score_old_baseline,
    summarize_experiments,
)
from zucai.scoreboard.markets import (
    BlindMarketBaseline,
    new_market_scores,
    summarize_formal_markets,
)
from zucai.scoreboard.paper import (
    account_statistics,
    advance_ledger,
    profit_evidence,
)
from zucai.scoreboard.render import render_scoreboard
from zucai.scoreboard.score import (
    formal_history,
    formal_model_periods,
    has_goal_periods,
    instant,
    load_forecasts,
    prematch_rows,
    read_results,
    record_key,
    score_forecasts,
    score_matches_forecast,
    summarize_formal_scores,
)
from zucai.scoreboard.sfc import read_settled, render_diagnostics, settle

LOG = logging.getLogger(__name__)
MARKETS_FILE = "markets.jsonl"
FILES = ("scored.jsonl", "ledger.jsonl", "scoreboard.md", MARKETS_FILE, "summary.json")


def _json(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()


def _jsonl(rows):
    return b"".join(
        (json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
        for row in rows
    )


def read_state(archive):
    paths = {name: _path(archive, "scoreboard/" + name) for name in FILES}
    if not paths["summary.json"].exists():
        if any(p.exists() for p in paths.values()):
            raise ValueError("记分板文件不完整，缺少 summary.json")
        return [], [], None, b""
    summary = json.loads(paths["summary.json"].read_bytes())
    required = set(FILES[:-1])
    if "market_scores" not in summary:
        required.remove(MARKETS_FILE)
    if (
        summary.get("schema_version") != 1
        or set(summary.get("files", {})) != required
        or (MARKETS_FILE not in required and paths[MARKETS_FILE].exists())
    ):
        raise ValueError("记分板清单格式无效")
    for name, sha in summary["files"].items():
        if not paths[name].is_file() or digest(paths[name]) != sha:
            raise ValueError(f"记分板 SHA256 不符：{name}")
    scored_raw = paths["scored.jsonl"].read_bytes()
    if scored_raw and not scored_raw.endswith(b"\n"):
        raise ValueError("评分 JSONL 缺少行终止符")
    scored = [json.loads(line) for line in scored_raw.splitlines()]
    ledger = [json.loads(line) for line in paths["ledger.jsonl"].read_bytes().splitlines()]
    return scored, ledger, summary, scored_raw


def _read_markets(archive, summary):
    if not summary or "market_scores" not in summary:
        return [], b""
    raw = _path(archive, f"scoreboard/{MARKETS_FILE}").read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise ValueError("玩法评分 JSONL 缺少行终止符")
    rows = [json.loads(line) for line in raw.splitlines()]
    if len({row["record_id"] for row in rows}) != len(rows):
        raise ValueError("已存玩法评分含重复比赛/批次")
    return rows, raw


def _publish(
    archive,
    contents,
    *,
    sfc_raw=None,
    parlay_raw=None,
    baseline_raw=None,
    blend_raw=None,
    history=None,
):
    root = _path(archive, "scoreboard")
    # Publish the sidecar before its manifest, with the same rollback as the other scores.
    paths = {name: _path(root, name) for name in FILES}
    if parlay_raw is not None:
        contents = {**contents, "parlay-ledger": parlay_raw}
        paths["parlay-ledger"] = _path(archive, parlay_paper.LEDGER)
    if sfc_raw is not None:
        contents = {**contents, "sfc-settled": sfc_raw}
        paths["sfc-settled"] = _path(archive, "sfc/settled.jsonl")
    if baseline_raw is not None:
        contents = {**contents, "baseline-scored": baseline_raw}
        paths["baseline-scored"] = _path(archive, baselines.SCORES)
    if blend_raw is not None:
        contents = {**contents, "blend-scored": blend_raw}
        paths["blend-scored"] = _path(archive, team_market_blend.SCORES)
    for index, (path, raw) in enumerate((history or {}).items()):
        key = f"publication-{index}"
        contents = {**contents, key: raw}
        paths[key] = path
    backups = {name: path.read_bytes() if path.exists() else None for name, path in paths.items()}
    try:
        with TemporaryDirectory(prefix=".scoreboard-", dir=archive) as temporary:
            stage = Path(temporary)
            for name, raw in contents.items():
                (stage / name).write_bytes(raw)
            root.mkdir(exist_ok=True)
            for name, path in paths.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                (stage / name).replace(path)
    except BaseException:
        for name, raw in backups.items():
            if raw is None:
                paths[name].unlink(missing_ok=True)
            else:
                paths[name].write_bytes(raw)
        if root.is_dir() and not any(root.iterdir()):
            root.rmdir()
        raise


def run(archive: Path, *, as_of=None, replay_days=None):
    archive = Path(archive).resolve()
    generated = datetime.now(UTC)
    at = instant(as_of) if as_of is not None else generated
    if at > generated:
        raise ValueError("记分板截点不能晚于实际运行时间")
    if replay_days is not None and not 1 <= replay_days <= 366:
        raise ValueError("--replay-days 必须在 1–366 之间")
    existing, ledger, previous, scored_raw = read_state(archive)
    market_existing, market_raw = _read_markets(archive, previous)
    settled, settled_raw = read_settled(archive, previous)
    baseline_existing, baseline_raw = baselines.read_scored(archive, previous)
    if previous and instant(previous["as_of_utc"]) > at:
        raise ValueError("不能倒退已有记分板的截点，请用独立归档副本回放")
    forecast_manifest = verify_forecasts(archive)
    runs = (forecast_manifest or {}).get("runs", {}).values()
    has_baselines = "coverage_baseline" in (previous or {}) or any(
        run_info.get("coverage_path") for run_info in runs
    )
    pending_history = {}
    publications = publication_times(archive, forecast_manifest, pending=pending_history)
    periods, changes = formal_history(runs, publications, at)
    split = has_goal_periods(periods)
    visible_runs = [run for run in runs if instant(run["generated_utc"]) <= at]
    latest_run = max(
        visible_runs, key=lambda r: (instant(r["generated_utc"]), r["run_id"]), default={}
    )
    orders_paused = paper_accounts.paper_orders_paused(latest_run)
    parlay_documents = load_documents(archive, forecast_manifest, at, publications=publications)
    parlay_ledger = parlay_paper.read_ledger(archive, previous)
    has_parlays = bool(parlay_documents) or "parlay_sd" in (previous or {})
    forecasts = load_forecasts(archive, at, publications=publications)
    switched_model = any(frozen_formal_model(run).name == GOAL_PRICING for run in visible_runs)
    previous_blend = (previous or {}).get("team_market_blend")
    current_blend_weight, _ = prepare_blends(at)
    experimental, experiment_file_audit = load_experiments(
        archive, forecast_manifest, at, publications=publications
    )
    production_existing = [
        r for r in existing if r.get("validation_status") != "experimental_unadopted"
    ]
    experiment_existing = [
        r for r in existing if r.get("validation_status") == "experimental_unadopted"
    ]
    inputs = {
        name: digest(archive / name)
        for name in ("feed_manifest.json", "forecast_manifest.json")
        if (archive / name).exists()
    }
    selected = (
        forecasts
        if replay_days is None
        else [
            r for r in forecasts if instant(r["generated_utc"]) >= at - timedelta(days=replay_days)
        ]
    )
    with TemporaryDirectory(prefix="zucai-scoreboard-") as temporary:
        database = Path(temporary) / "data/zucai.db"
        feed = restore_feeds(archive, database)
        before = digest(database)
        results = read_results(database)
        baseline_summary = None
        if has_baselines:
            baseline_added, baseline_summary = baselines.score(
                archive,
                forecast_manifest,
                publications,
                results,
                baseline_existing,
                at,
                replay_days=replay_days,
            )
            baseline_raw += _jsonl(baseline_added)
            baseline_summary["scored_sha256"] = hashlib.sha256(baseline_raw).hexdigest()
        scored, audit = score_forecasts(selected, results, production_existing, at)
        old_forecasts, old_scored, old_audit = forecasts, scored, audit
        if switched_model:
            old_forecasts, old_scored, old_audit = score_old_baseline(
                archive,
                results,
                at,
                publications=publications,
                replay_days=replay_days,
                existing=production_existing,
            )
        market_added, missing_matrix = new_market_scores(
            scored, forecasts, BlindMarketBaseline(database), market_existing
        )
        experiment_selected = experimental
        if replay_days is not None:
            experiment_selected = [
                r
                for r in experiment_selected
                if instant(r["generated_utc"]) >= at - timedelta(days=replay_days)
            ]
        experiment_scored, experiment_audit = score_forecasts(
            experiment_selected, results, experiment_existing, at, experimental=True
        )
        experiment_audit["invalid_files"] = experiment_file_audit
        ledger = advance_ledger(selected, results, ledger, at, orders_paused=orders_paused)
        account_ledger, paper_publication_audit = paper_accounts.publication_view(
            forecasts, results, ledger, at
        )
        parlay_selected = [
            d
            for d in parlay_documents
            if replay_days is None
            or instant(d["generated_utc"]) >= at - timedelta(days=replay_days)
        ]
        parlay_ledger = parlay_paper.advance_ledger(
            parlay_selected, results, parlay_ledger, at, orders_paused=orders_paused
        )
        parlay_view, parlay_publication_audit = parlay_paper.publication_view(
            parlay_documents, results, parlay_ledger, at
        )
        blend_raw, blend_summary = None, None
        if (
            current_blend_weight is not None
            or previous_blend is not None
            or (archive / team_market_blend.SCORES).exists()
            or any(team_market_blend.marker(row) for row in old_forecasts)
        ):
            try:
                blend_existing, before_blend = team_market_blend.read_scored(archive, previous)
                added, score_summary = team_market_blend.score(
                    old_forecasts,
                    results,
                    database,
                    previous_blend,
                    blend_existing,
                    at,
                    replay_days=replay_days,
                    current_weight=current_blend_weight,
                )
                blend_raw = before_blend + _jsonl(added)
                blend_summary = dict(
                    score_summary,
                    status="complete",
                    scored_sha256=hashlib.sha256(blend_raw).hexdigest(),
                )
            except Exception:
                LOG.exception("独立融合计分失败，保留已归档评分证据")
                blend_raw = None
                blend_summary = dict(previous_blend or {}, status="unavailable")
        review_quotes = (
            monthly_review.quotes(database, scored)
            if as_of is None and replay_days is None
            else None
        )
        try:
            from zucai import sfc_draws_half

            sfc_draws_half.fill(archive, database, now=generated)
        except Exception:
            LOG.exception("胜负游戏往期开奖补半场比分失败，继续生成记分板")
        if digest(database) != before:
            raise ValueError("记分板计算改变了恢复库")
    latest = {r["match_id"]: r for r in prematch_rows(forecasts, at)}
    saved = {row["record_id"]: row for row in scored}
    active_keys = []
    for row in latest.values():
        key = record_key(row["match_id"], row["batch_id"])
        if key not in saved or score_matches_forecast(saved[key], row):
            active_keys.append(key)
    audit["active_keys"] = active_keys
    probability = summarize_formal_scores(
        scored, at, active_keys=active_keys, forecast_rows=forecasts, periods=periods, runs=runs
    )
    visible_scores = [
        saved[key]
        for key in active_keys
        if key in saved and instant(saved[key]["available_utc"]) <= at
    ]
    market_summary = summarize_formal_markets(
        (*market_existing, *market_added),
        visible_scores,
        periods,
        missing_matrix=missing_matrix,
    )
    starts = [
        instant(r["training_cutoff_utc"])
        for r in runs
        if r.get("experimental_protocol") == "t34a-strict-v1"
    ]
    rating_runs = [
        r
        for r in runs
        if r.get(RATING_RUN_KEY) == RATING_VERSION and instant(r["generated_utc"]) <= at
    ]
    experiments = summarize_experiments(
        experimental,
        experiment_scored,
        old_scored,
        old_audit["active_keys"],
        at,
        activated=min(starts) if starts else None,
        rating_batches={
            forecast["batch_id"] for r in rating_runs for forecast in r["forecasts"].values()
        }
        if rating_runs
        else None,
    )
    probability_groups = probability.get("by_formal_model", {DIXON_COLES: probability})
    accounts = account_statistics(account_ledger, at)
    audit["paper_publication"] = paper_publication_audit
    sfc_added, sfc_summary = settle(archive, results, settled, at, feed=feed, model_periods=periods)
    sfc_raw = settled_raw + _jsonl(sfc_added)
    sfc_summary["settled_sha256"] = hashlib.sha256(sfc_raw).hexdigest()
    audit["paper_skips"] = dict(Counter(r["reason"] for r in ledger if r["record_type"] == "skip"))
    audit["late_batches"] = sum(
        r["record_type"] == "batch" and r["reason"] == "late_batch_ignored" for r in ledger
    )
    audit["settlement_corrections"] = sorted(
        {
            e["match_id"]
            for r in ledger
            if r["record_type"] == "ticket" and r["settlement"]
            for e in r["settlement"]["results"]
            if e["match_id"] in results
            and any(e[k] != results[e["match_id"]][k] for k in ("home_goals", "away_goals"))
        }
    )
    history_updates = publication_updates(archive, pending_history)
    final_inputs = dict(inputs)
    if archive / "feed_manifest.json" in history_updates:
        final_inputs["feed_manifest.json"] = hashlib.sha256(
            history_updates[archive / "feed_manifest.json"]
        ).hexdigest()
    summary = {
        "schema_version": 1,
        "generated_utc": generated.isoformat(),
        "as_of_utc": at.isoformat(),
        "bet_allowed": False,
        "default_threshold": "1.05",
        "edge_rule": "model_probability * frozen_sp > threshold",
        "replay_days": replay_days,
        "input_manifests": final_inputs,
        "probability": probability,
        "market_scores": market_summary,
        **({"formal_model_periods": periods} if split else {}),
        "accounts": accounts,
        "sfc": sfc_summary,
        "audit": audit,
        "experiments": experiments,
        "experimental_audit": experiment_audit,
        "gates": {
            "prospective_verified": any(
                v["prospective_verified"]
                for group in probability_groups.values()
                for v in group["leagues"].values()
            ),
            "simulated_profit_evidence": profit_evidence(accounts["1.05"]["A"]),
        },
    }
    parlay_raw = _jsonl(parlay_ledger) if has_parlays else None
    if baseline_summary is not None:
        summary["coverage_baseline"] = baseline_summary
    if blend_summary is not None:
        summary["team_market_blend"] = blend_summary
    if has_parlays:
        summary["parlay_sd"] = parlay_paper.summarize(parlay_view, results, at)
        summary["parlay_sd"]["publication_audit"] = parlay_publication_audit
        summary["parlay_sd"]["ledger_sha256"] = hashlib.sha256(parlay_raw).hexdigest()
    display_summary = (
        dict(
            summary,
            formal_model_periods=formal_model_periods(runs, publications, at, with_times=True),
        )
        if DIXON_COLES in periods and split
        else summary
    )
    markdown = (
        render_scoreboard(display_summary)
        + render_diagnostics(display_summary)
        + baselines.render(baseline_summary)
        + team_market_blend.render(blend_summary)
        + render_experiments(experiments, include_comparison=True)
        + parlay_paper.render(summary.get("parlay_sd"))
    )
    contents = {
        "scored.jsonl": scored_raw
        + _jsonl(scored[len(production_existing) :])
        + _jsonl(experiment_scored[len(experiment_existing) :]),
        "ledger.jsonl": _jsonl(ledger),
        "scoreboard.md": markdown.encode(),
        MARKETS_FILE: market_raw + _jsonl(market_added),
    }
    summary["files"] = {name: hashlib.sha256(raw).hexdigest() for name, raw in contents.items()}
    contents["summary.json"] = _json(summary)
    if any(digest(archive / name) != sha for name, sha in inputs.items()):
        raise ValueError("输入归档在计算期间发生变化")
    _publish(
        archive,
        contents,
        sfc_raw=sfc_raw,
        parlay_raw=parlay_raw,
        baseline_raw=baseline_raw if has_baselines else None,
        blend_raw=blend_raw,
        history=history_updates,
    )
    update_daily_picks(
        archive,
        feed,
        forecasts,
        results,
        at,
        pick=as_of is None and replay_days is None,
        latest_run=latest_run,
    )
    if as_of is None and replay_days is None:
        current = next((key for key, period in periods.items() if period.get("current")), None)
        monthly.update(archive, forecasts, at, current_version=current)
        monthly_review.update(archive, forecasts, at, review_quotes, changes=changes)
    try:
        from zucai.web_research_score import update as update_web_research

        update_web_research(archive, results, at)
    except ImportError:
        LOG.warning("联网研究独立计分不可用，保留已有评分证据")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write("\n".join(markdown.splitlines()[:60]) + "\n")
    prospective = (
        "、".join(
            f"{name} 前瞻 {value['total']['n']} 场" for name, value in probability_groups.items()
        )
        if split
        else f"前瞻 {probability['total']['n']} 场"
    )
    LOG.info(
        "记分板：%s，本次新增 %d；默认 A 账户 %d 注、回报率 %s",
        prospective,
        audit["newly_scored"],
        accounts["1.05"]["A"]["bets"],
        accounts["1.05"]["A"]["roi"],
    )
    return summary


def _weekly_card(archive, day, *, reissue=False):
    from zucai.scoreboard import weekly

    path = weekly.run(archive, day, reissue=reissue)
    if output := os.environ.get("GITHUB_OUTPUT"):
        relative = path.relative_to(archive.resolve()).as_posix()
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"weekly_scorecard={relative}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "weekly"])
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument(
        "--as-of", type=instant, help="可选历史截点；只能在独立副本回看，不能倒退已发布记分板"
    )
    parser.add_argument(
        "--replay-days", type=int, help="只对最近 N 天已冻结批次补记；不生成或伪造旧预测"
    )
    weekly_date = parser.add_mutually_exclusive_group()
    weekly_date.add_argument("--period-end", help="每周成绩单的北京时间周五日期")
    weekly_date.add_argument("--scheduled", action="store_true", help="到点还没出的那一期才出")
    parser.add_argument("--reissue", action="store_true", help="保留旧版，另存带序号的成绩单")
    parser.add_argument("--dispatch-options", help=argparse.SUPPRESS)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    from zucai.scoreboard import weekly

    day, reissue = None, False
    if args.command == "run":
        if args.period_end or args.scheduled or args.reissue:
            parser.error("--period-end / --scheduled / --reissue 仅用于 weekly")
        if args.dispatch_options is not None:
            try:
                day, reissue = weekly.dispatch_options(args.dispatch_options)
            except (ValueError, TypeError) as exc:
                parser.error(str(exc))
        if day is None:
            run(args.archive, as_of=args.as_of, replay_days=args.replay_days)
            if args.as_of is None and args.replay_days is None:
                # The scores are stored by now. A card that fails is left to the next run.
                try:
                    if day := weekly.due(args.archive):
                        _weekly_card(args.archive, day)
                except Exception as exc:
                    LOG.error("每周成绩单没出成，记分不受影响，下一次记分再出（%r）", exc)
            return
    else:
        if args.dispatch_options is not None or not (args.period_end or args.scheduled):
            parser.error("weekly 须指定 --period-end 或 --scheduled")
        if args.scheduled:
            if args.reissue:
                parser.error("--reissue 须指定 --period-end")
            day = weekly.due(args.archive)
            if day is None:
                return
        else:
            try:
                day = weekly.parse_day(args.period_end)
            except (ValueError, TypeError) as exc:
                parser.error(str(exc))
        reissue = args.reissue
    if args.as_of is not None or args.replay_days is not None:
        parser.error("weekly 使用现有记分截点，不接受 --as-of / --replay-days")
    _weekly_card(args.archive, day, reissue=reissue)
