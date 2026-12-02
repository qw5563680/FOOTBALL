"""Collect and freeze pre-match evidence before running the football model."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy.orm import Session

from zucai.db import get_engine
from zucai.predict.base import utc
from zucai.predict.dixon_coles import InsufficientHistory
from zucai.predict.pooled import POOL
from zucai.prematch.audit import historical_supplements, render_audit
from zucai.prematch.gaps import history_search_plan
from zucai.prematch.history import History
from zucai.prematch.inputs import assemble, model_inputs
from zucai.prematch.model import fit, model_version, time_holdout
from zucai.prematch.official import OfficialStatistics
from zucai.prematch.schema import (
    SCOPE_VERSION,
    SIDES,
    encoded,
    fixture,
    league_scope,
    physical,
    senior_club,
    sha,
    stamp,
)
from zucai.prematch.training import learning_rows, observations, remember
from zucai.prematch.web import Collector, SearchCache
from zucai.report.batch import _models
from zucai.report.command import _csv_ids
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import StatsClient


def _save(path, obj):
    path.write_bytes(encoded(obj))


def _targets(args, history, at):
    keys, expected = _csv_ids(args.matches) if args.matches else (args.match_id, {})
    if keys is None:
        day = args.date or at.astimezone(BEIJING).date()
        by_game = {}
        for m in history.matches.values():
            if instant(m["kickoff_utc"]).astimezone(BEIJING).date() == day:
                rank = (m["source"] != "jc", m["source"] != "c500", m["match_id"])
                key = physical(m)
                if key not in by_game or rank < by_game[key]:
                    by_game[key] = rank
        keys = [item[-1] for item in by_game.values()]
        keys.sort(key=lambda k: (history.matches[k]["kickoff_utc"], k))
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("赛前取数须有不重复的比赛清单")
    return keys, expected


def _eligible(m, at, replay, expected):
    if m is None:
        return "unknown_fixture"
    if any((stamp(v) != m[k] if k == "kickoff_utc" else v != m[k]) for k, v in expected.items()):
        return "fixture_identity_mismatch"
    if m["status"] == "cancelled" or (not replay and m["status"] != "scheduled"):
        return "not_scheduled"
    if at >= instant(m["kickoff_utc"]):
        return "kickoff_passed"
    if any(m[s].startswith(("apif:", "jc:", "fdorg:")) for s in SIDES):
        return "unresolved_team_identity"
    if league_scope(m["league"]) is None or not all(senior_club(m[s]) for s in SIDES):
        return "unverified_target_league"
    return None


def _report(batch):
    outcomes = {"h": "主胜", "d": "平局", "a": "客胜"}
    reasons = {
        "unknown_fixture": "无法确认场次",
        "fixture_identity_mismatch": "场次身份冲突",
        "unresolved_team_identity": "球队身份待核实",
        "unverified_target_league": "无法核实为项目已核准的一线队联赛场次",
        "not_scheduled": "当前赛程状态不适合赛前预测",
        "kickoff_passed": "已开赛",
        "no_compatible_team_model": "该来源或赛事缺少可用球队模型",
        "no_supported_training_features": "历史资料不足以学习这些指标的影响",
        "training_fit_failed": "该赛事与模型定义的历史拟合或留出检查失败，详见训练记录",
        "no_fitted_features_for_target": "本场可核实资料与已训练指标没有交集",
        "no_verified_web_input_for_model": "本场已训练的指标缺少可核实的联网资料",
        "kickoff_passed_during_collection": "取数结束时已开赛",
        "kickoff_passed_during_prediction": "计算结束时已开赛",
        "kickoff_passed_before_freeze": "报告冻结时已开赛",
    }
    mode = "历史回放" if batch["mode"] == "historical_replay" else "赛前采集"
    lines = [
        "# 赛前资料与球队模型预测",
        "",
        f"本批为{mode}。实验结果待验证。网页服务请求 {batch['provider_requests']} 次，"
        f"估算费用 {batch['estimated_usd']} 美元。"
        f"API-Football 请求 {batch.get('api_football_requests', 0)} 次。",
    ]
    for row in batch["predictions"]:
        target = row.get("target")
        label = f"{target['home']} vs {target['away']}" if target else row["match_id"]
        lines.extend(["", "## " + label, ""])
        if "input_file" in row:
            counts = row["history_counts"]
            cutoff = instant(row["cutoff_utc"]).astimezone(BEIJING)
            lines.append(
                f"资料截至北京时间 {cutoff:%Y-%m-%d %H:%M:%S}。"
                f"{target['league']}近十场有主队 {counts['home']}/10、"
                f"客队 {counts['away']}/10 场记录。"
                f"[逐场核对表]({row['audit_file']}) · [冻结输入]({row['input_file']})"
            )
            if min(counts.values()) < 10:
                lines.append("截止前可核实的同联赛已完赛资料不足，逐场表列出取数状态。")
        if supplements := row.get("historical_supplements"):
            api, web = supplements["apif"], supplements["web"]
            lines.append(
                f"历史缺项补充：官方接口 {api['added']} 项，实际入模 {api['used']} 项。"
                f"网页 {web['added']} 项，实际入模 {web['used']} 项。"
            )
        if row["status"] != "predicted":
            lines.extend(["", "未生成预测。" + reasons.get(row["reason"], row["reason"]) + "。"])
            continue
        values = "、".join(
            f"{label} {row['probabilities'][key]:.2%}" for key, label in outcomes.items()
        )
        h, a = row["score"]
        lines.extend(
            [
                "",
                f"{values}。模型首选{outcomes[row['outcome']]}，主比分 {h}–{a}。",
                f"历史拟合 {row['training_n']} 场，实际使用 {len(row['used_features'])} 个特征。"
                f"其中官方接口新增涉及 {len(row.get('apif_input_features', []))} 个，"
                f"网页新增涉及 {len(row['web_input_features'])} 个。详见 forecast.json。",
            ]
        )
    return "\n".join(lines) + "\n"


def _run(args, history, collector, stage, clock, started, cutoff, replay, official):
    keys, expected = _targets(args, history, cutoff)
    registry = _models(
        [Path(p) for p in args.model_file or ["models/dixon-coles.pkl"]],
        utc(cutoff),
        args.params_file,
        sfc_only=True,
    )
    archive = Path(args.forecast_archive) if args.forecast_archive else None
    leagues = {
        history.matches[k]["league"]
        for k in keys
        if _eligible(history.matches.get(k), cutoff, replay, expected.get(k, {})) is None
    }
    training, excluded = learning_rows(history, collector, archive, cutoff, leagues)
    fitted = {}
    for (_, league), (_, meta, _) in registry.items():
        definition = meta["model_definition_id"]
        scope = (league, definition)
        if league in leagues and scope not in fitted:
            rows = [r for r in training if r["definition"] == definition and r["league"] == league]
            try:
                adjustment = fit(rows)
                validation = time_holdout(rows)
                reason = "no_supported_training_features" if adjustment is None else None
            except ValueError as exc:
                adjustment = None
                reason = "training_fit_failed"
                validation = dict(status="fit_failed", paired_matches=0, detail=str(exc))
            fitted[scope] = adjustment, reason
            _save(
                stage / ("training-" + sha(scope)[:18] + ".json"),
                dict(
                    league=league,
                    definition=definition,
                    as_of_utc=stamp(cutoff),
                    exclusions=excluded,
                    validation=validation,
                    rows=[{k: v for k, v in r.items() if k not in ("pair", "grid")} for r in rows],
                    model=adjustment.document() if adjustment else None,
                ),
            )
    out = []
    pending = []
    for key in keys:
        at = cutoff if replay else clock()
        m = history.matches.get(key)
        reason = _eligible(m, at, replay, expected.get(key, {}))
        result = {"match_id": key, "status": "not_generated", "reason": reason}
        out.append(result)
        if reason:
            continue
        result.update(target=fixture(m))
        candidate = registry.get((m["source"], m["league"]))
        plan = None
        if args.trained_history_only or official is not None:
            archive_packet = assemble(history, collector, m, at)
            adjustment = None
            if candidate and not candidate[2]:
                definition = candidate[1]["model_definition_id"]
                adjustment, _ = fitted.get((m["league"], definition), (None, None))
            plan = history_search_plan(
                archive_packet,
                adjustment.names if adjustment else [],
                archive_only=official is not None,
            )
        if not replay:
            assemble(history, collector, m, at, live=True, history_plan=plan, official=official)
        frozen = cutoff if replay else clock()
        if frozen >= instant(m["kickoff_utc"]):
            result["reason"] = "kickoff_passed_during_collection"
            continue
        packet = assemble(history, collector, m, frozen, history_plan=plan, official=official)
        input_file = "input-" + sha(key)[:24] + ".json"
        _save(stage / input_file, packet)
        # Consume the exact serialized packet that the reviewer will receive.
        frozen_packet = json.loads((stage / input_file).read_bytes())
        evidence = model_inputs(frozen_packet, with_evidence=True)
        pair = [{k: v["value"] for k, v in side.items()} for side in evidence]
        result.update(
            input_file=input_file,
            input_sha256=sha(frozen_packet),
            cutoff_utc=stamp(frozen),
            search_statuses=sorted({s["status"] for s in packet["searches"].values()}),
            history_counts={side: len(packet["recent"][side]) for side in SIDES},
            historical_supplements=historical_supplements(frozen_packet, {}),
        )
        if candidate is None or candidate[2]:
            result["reason"] = candidate[2] if candidate else "no_compatible_team_model"
            continue
        model, meta, _ = candidate
        prediction_cutoff = {"as_of": frozen} if model.pooled and model.league != POOL else {}
        try:
            base = model.predict_score_matrix(
                {**fixture(m), "source": m["source"], "sfc_only": m["source"] == "c500"},
                **prediction_cutoff,
            )
        except InsufficientHistory as exc:
            result["reason"] = str(exc)
            continue
        computed = clock()
        if not replay and computed >= instant(m["kickoff_utc"]):
            result["reason"] = "kickoff_passed_during_prediction"
            continue
        definition = meta["model_definition_id"]
        sample = dict(
            scope_version=SCOPE_VERSION,
            target=fixture(m),
            at=stamp(frozen),
            grid=base.tolist(),
            pair=pair,
            input_sha256=result["input_sha256"],
            definition=definition,
            source=input_file,
            source_sha256=meta["artifact_sha256"],
        )
        pending.append(sample)
        adjustment, reason = fitted.get(
            (m["league"], definition), (None, "no_fitted_features_for_target")
        )
        if adjustment is None:
            result["reason"] = reason
            continue
        predicted = adjustment.forecast(base, pair)
        if predicted is None:
            result["reason"] = "no_fitted_features_for_target"
            continue
        web_features = sorted(
            k
            for k in predicted["used_features"]
            if any(side.get(k, {}).get("web_n") for side in evidence)
        )
        result["web_input_features"] = web_features
        apif_features = sorted(
            k
            for k in predicted["used_features"]
            if any(side.get(k, {}).get("apif_n") for side in evidence)
        )
        result["apif_input_features"] = apif_features
        if not replay and not (web_features or apif_features):
            result["reason"] = "no_verified_web_input_for_model"
            continue
        result.update(
            **predicted,
            status="predicted",
            reason=None,
            model_name="dixon-coles-prematch-facts-v1",
            model_version=model_version(meta["artifact_sha256"], adjustment),
            base_model_sha256=meta["artifact_sha256"],
            training_n=len(adjustment.training_ids),
            historical_supplements=historical_supplements(
                frozen_packet, predicted["feature_contributions"]
            ),
        )
    return dict(
        schema=1,
        mode="historical_replay" if replay else "prematch",
        validation_status="experimental_unvalidated",
        bet_allowed=False,
        started_utc=stamp(started),
        predictions=out,
        provider_requests=collector.budget.requests if collector.budget else 0,
        api_football_requests=official.requests if official is not None else 0,
        estimated_usd=str(collector.budget.charged) if collector.budget else "0",
    ), pending


def run(args, *, clock=lambda: datetime.now(UTC), provider=None):
    started = clock()
    if bool(args.replay) != bool(args.as_of):
        raise ValueError("历史回放须同时指定 --replay 和 --as-of")
    cutoff = instant(args.as_of) if args.replay else started
    if cutoff > started or args.market_weight != 0:
        raise ValueError("截点不能晚于现在；赛前球队模型仅接受非市场事实")
    if not args.replay and args.max_web_cost is None:
        raise ValueError("实时联网须显式设置 --max-web-cost 美元估算上限")
    if args.apif_statistics_requests and (args.replay or len(args.match_id or []) != 1):
        raise ValueError("官方统计实时请求只允许非回放的一场明确比赛")
    database = Path(args.db or os.environ.get("ZUCAI_DB", "data/zucai.db")).resolve()
    if not database.is_file():
        raise ValueError("须先恢复已有赛程、赛果与可用技术数据")
    output = Path(args.out or Path("reports") / ("prematch-" + uuid4().hex)).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise ValueError("输出目录已存在；保留已冻结预测")
    cache_path = Path(args.fact_store or database.with_name("prematch-facts.db")).resolve()
    if cache_path == database:
        raise ValueError("事实缓存与输入数据库不能相同")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    official = None
    if args.apif_statistics_raw or args.apif_statistics_requests:
        client = (
            StatsClient(
                max_requests=args.apif_statistics_requests,
                quota_path=database.parent / "state/api_football_quota.json",
                store=RawStore(cache_path.with_name(cache_path.name + ".apif")),
                now=clock,
            )
            if args.apif_statistics_requests
            else None
        )
        official = OfficialStatistics(args.apif_statistics_raw, clock=clock, client=client)
    cache = SearchCache(cache_path)
    engine = get_engine(database)
    try:
        observations(cache)
        collector = Collector(cache, clock=clock, limit=args.max_web_cost, provider=provider)
        with TemporaryDirectory(dir=output.parent, prefix=".prematch-") as tmp:
            stage = Path(tmp) / "batch"
            stage.mkdir()
            with engine.connect() as conn:
                conn.exec_driver_sql("PRAGMA query_only=ON")
                conn.exec_driver_sql("BEGIN")
                with Session(bind=conn) as session:
                    batch, pending = _run(
                        args,
                        History(session),
                        collector,
                        stage,
                        clock,
                        started,
                        cutoff,
                        args.replay,
                        official,
                    )
            end = clock()
            if not args.replay:
                for row in batch["predictions"]:
                    if (
                        row["status"] == "predicted"
                        and instant(row["target"]["kickoff_utc"]) <= end
                    ):
                        keep = {
                            k: row[k]
                            for k in (
                                "match_id",
                                "target",
                                "input_file",
                                "input_sha256",
                                "cutoff_utc",
                                "history_counts",
                            )
                        }
                        row.clear()
                        row.update(
                            **keep, status="not_generated", reason="kickoff_passed_before_freeze"
                        )
            batch["generated_utc"] = stamp(end)
            for row in batch["predictions"]:
                if "input_file" not in row:
                    continue
                packet = json.loads((stage / row["input_file"]).read_bytes())
                audit_file = "audit-" + sha(row["match_id"])[:24] + ".md"
                (stage / audit_file).write_text(
                    render_audit(packet, row.get("feature_contributions")), encoding="utf-8"
                )
                row["audit_file"] = audit_file
            _save(stage / "forecast.json", batch)
            (stage / "report.md").write_text(_report(batch), encoding="utf-8")
            if output.exists():
                raise ValueError("输出目录已存在；保留已冻结预测")
            stage.rename(output)
            if not args.replay:
                for sample in pending:
                    if instant(sample["target"]["kickoff_utc"]) > end:
                        remember(cache, sample)
            return batch
    finally:
        engine.dispose()
        cache.close()
