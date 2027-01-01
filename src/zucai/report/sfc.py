"""SFC coverage calculations from a hash-verified T06 batch, never page odds."""

import copy
import csv
import hashlib
import io
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from zucai.db import get_engine, init_db, session_scope
from zucai.forecast_kickoff import CODES
from zucai.formal_model import GOAL_PRICING, frozen_formal_model, matches_formal_prediction
from zucai.frozen_models import load_frozen_batch
from zucai.identity_pending import (
    identity_pending,
    pending_footnote,
    pending_label,
    pending_sides,
)
from zucai.identity_pending import (
    load as load_pending_identities,
)
from zucai.models import Match, SfcIssue, Team
from zucai.pick_nine import (
    DEFAULT_PICK_NINE_MAX_LINES,
    DEFAULT_SFC_MAX_LINES,
    PICK_NINE_RULE_VERSION,
    optimize_match_coverage,
    optimize_pick_nine,
    validate_pick_nine_budget,
)
from zucai.predict.base import allows_fixture_source
from zucai.predict.model_definitions import (
    DEFINITION_FIELDS,
    EXPERIMENTAL_LEAGUES,
    FROZEN_DEFINITION_FIELDS,
    LEGACY_LEAGUES,
    legacy_definition_compatible,
    validate_definition_metadata,
)
from zucai.predict.pooled import POOL, POOL_FITTING_METHOD, model_targets
from zucai.prediction_disclosure import (
    prior_disclosure,
    prior_export_label,
    prior_footnote,
    prior_label,
    uses_unknown_team_prior,
)
from zucai.report.render import (
    _beijing,
    _csv_cell,
    _json_bytes,
    _md,
    _percent,
    _timestamp,
    _validate_batch,
)
from zucai.sfc_okooo_names import is_okooo
from zucai.sfc_publication import PUBLICATION_FIELDS, deadline_message, deadline_status
from zucai.sfc_sequence import known_official, verification_at
from zucai.simulate import hit_summary
from zucai.sources.sfc import carried_sources, refresh_snapshot

LOG = logging.getLogger(__name__)
OPTIONS = {"h": "3", "d": "1", "a": "0"}
PICK_NINE_OUTCOMES = {"h": "3 主胜", "d": "1 平", "a": "0 客胜"}


def _sfc_primary_context(batch):
    """The parallel candidate document cannot replace the ordinary forecast batch."""
    return (
        batch.get("source_variant") != "expanded"
        and ("paper_eligible" not in batch or batch["paper_eligible"] is True)
        and (
            "model_definition_schema" not in batch
            or (
                type(batch["model_definition_schema"]) is int
                and batch["model_definition_schema"] == 1
            )
        )
    )


def _sfc_definition_allowed(value, *, required=False):
    if "model_definition_schema" in value:
        if (
            type(value["model_definition_schema"]) is not int
            or value["model_definition_schema"] != 1
        ):
            return False
        required = True
    if not required and not any(key in value for key in FROZEN_DEFINITION_FIELDS):
        return True
    if (
        not all(key in value for key in FROZEN_DEFINITION_FIELDS)
        or type(value["paper_eligible"]) is not bool
    ):
        return False
    try:
        validate_definition_metadata(value)
    except (TypeError, ValueError):
        return False
    league = value["model_definition"]["league"]
    if league in LEGACY_LEAGUES:
        return (
            value["source_variant"] == "legacy"
            and value["paper_eligible"] is True
            and legacy_definition_compatible(value)
        )
    expected = "expanded" if league in EXPERIMENTAL_LEAGUES else "current"
    return value["source_variant"] == expected


def _sfc_definition_matches(predicted, model, batch):
    required = "model_definition_schema" in batch or any(
        key in value for value in (predicted, model) for key in FROZEN_DEFINITION_FIELDS
    )
    return (
        _sfc_definition_allowed(predicted, required=required)
        and _sfc_definition_allowed(model, required=required)
        and all(predicted.get(key) == model.get(key) for key in FROZEN_DEFINITION_FIELDS)
        and all(
            batch[key] == predicted.get(key)
            for key in ("source_variant", "paper_eligible")
            if key in batch
        )
    )


def _sfc_model(batch, predicted, goal_pricing):
    if goal_pricing:
        # _validate_batch checks this sole model's name, version, prediction_leagues
        # and training cutoff. Its sources describe training, not fixture routing.
        return batch["models"][0]
    return next(
        (
            model
            for model in reversed(batch["models"])
            if model["model_name"] == predicted["model_name"]
            and model["model_version"] == predicted["model_version"]
            and predicted["league"] in model_targets(model)
            and allows_fixture_source(
                model,
                predicted["source"],
                sfc_only=predicted.get("sfc_only") is True,
                for_report=True,
            )
        ),
        None,
    )


def _unmapped_reason(row, mapping_reason):
    """Describe mapping evidence only; missing a binding does not prove sale status."""
    evidence = row.get("mapping_evidence") or {}
    basis = evidence.get("basis")
    if basis == "conflicting_identity" or mapping_reason == "conflicting_identity":
        return "比赛身份依据冲突，待核实"
    if mapping_reason == "ambiguous":
        return "存在多个候选比赛，待核实"
    reasons = []
    unregistered = evidence.get("unregistered_league")
    if unregistered:
        reasons.append(f"名单上的赛事名『{unregistered}』还没有登记")
    pending = evidence.get("pending_short_names", ())
    for name in pending:
        label, provider_id = name["listed_name"], name["provider_team_id"]
        reasons.append(f"简称『{label}』（500 网编号 {provider_id}）还没有批准")
    if row.get("league") == "友谊赛":
        reasons.append("赛事不在采集范围（友谊赛）")
    if row.get("kickoff_basis") == "placeholder":
        reasons.append("开球时间为占位，待核实")
    if basis == "national_team_name_missing":
        reasons.append("队名对照表缺该队")
    if basis == "okooo_exact_names_and_kickoff" and evidence.get("missing_names"):
        reasons.append("澳客队名缺少可用的获批对应")
    gaps = evidence.get("own_fixture_team_gaps", {})
    candidate_sides = (
        {name["side"] for name in pending} if evidence.get("possible_fixture") else set()
    )
    for side, label in (("home", "主队"), ("away", "客队")):
        if gaps.get(side) == "team_missing" and side not in candidate_sides:
            reasons.append(f"{label}未对应到库内已有球队")
        elif gaps.get(side) == "league_history_missing" and not unregistered:
            reasons.append(f"{label}在库内没有该赛事比赛记录")
    bridge = evidence if basis == "provider_fixture_and_team_ids" else evidence.get("bridge")
    missing_target = (
        basis == "provider_fixture_and_team_ids"
        or evidence.get("bridge_fallback_reason") == "target_match_missing"
    )
    if missing_target and bridge and bridge.get("jc_id") and "team_missing" not in gaps.values():
        number = str(bridge["jc_id"]).removeprefix("jc:")
        reasons.append(
            f"500 网对照到竞彩编号 {number}，项目采到的竞彩名单里还没有这场，"
            "库里也没有别的来源的同一场"
        )
    if reasons:
        return "；".join(reasons)
    if basis == "national_team_ids_and_exact_kickoff":
        return "国家队编号与开球时间未找到唯一比赛，待核实"
    if basis in {"exact_team_names", "approved_club_short_names"}:
        return "队名都认得，库里没有这两队在这个开球时间的比赛"
    if basis == "okooo_exact_names_and_kickoff":
        return "澳客队名、联赛和开球时间未找到唯一比赛，待核实"
    if mapping_reason not in {"unmatched", "matched", None}:
        return mapping_reason
    return "尚无已核验的比赛对应关系"


def own_fixture_note(rows, *, batch=None):
    """One line naming the rows whose fixture is the lottery list's own (T78)."""
    seqs = [
        str(row["seq"])
        for row in rows
        if (row.get("mapping_evidence") or {}).get("basis") == "sfc_own_fixture"
    ]
    if not seqs:
        return ""
    model = (
        "本批次的进球定价模型"
        if (batch or {}).get("formal_model") == GOAL_PRICING
        else "该联赛的球队模型"
    )
    return (
        f"第 {'、'.join(seqs)} 场：对阵与开球时间取自期次来源本身（第三方）。"
        f"竞彩未售，其他来源也没有这场赛程；两队按库内已有的球队身份对上，概率来自{model}。"
    )


def _budget(max_lines):
    if type(max_lines) is not int or not 1 <= max_lines <= 3**14:
        raise ValueError("注数上限须为1至4782969的整数")


def optimize_cover(probabilities: list[dict], max_lines: int = DEFAULT_SFC_MAX_LINES) -> dict:
    """Exact optimum over rectangular 1/2/3-option tickets, under independence."""
    _budget(max_lines)
    if not 1 <= len(probabilities) <= 14:
        raise ValueError("须提供1至14场概率")
    rows = [{"seq": seq, "probabilities": p} for seq, p in enumerate(probabilities, 1)]
    plan = optimize_match_coverage(rows, len(rows), max_lines)
    return {
        **plan,
        "selections": [leg["outcomes"] for leg in plan["selections"]],
        "scope": "rectangular_full_cover",
        "covers": "all_14_results",
    }


def build_sfc_report(
    session,
    issue,
    batch,
    *,
    forecast_sha256,
    generated,
    max_lines=DEFAULT_SFC_MAX_LINES,
    allow_missing=False,
    pick_nine_max_lines=DEFAULT_PICK_NINE_MAX_LINES,
):
    _budget(max_lines)
    validate_pick_nine_budget(pick_nine_max_lines)
    _validate_batch(batch)
    goal_pricing = frozen_formal_model(batch).name == GOAL_PRICING
    if not issue.snapshot or len(issue.snapshot) != 14 or not issue.observed_utc:
        raise ValueError("期次缺少完整来源快照，请重新抓取")
    rows = sorted(
        refresh_snapshot(session, issue) if allow_missing else copy.deepcopy(issue.snapshot),
        key=lambda r: r["seq"],
    )
    keys = [r["match_id"] for r in rows if r["match_id"] is not None]
    if (
        [r["seq"] for r in rows] != list(range(1, 15))
        or len(set(keys)) != len(keys)
        or (not allow_missing and len(keys) != 14)
    ):
        raise ValueError("期次序号或比赛ID重复")
    if generated.utcoffset() is None or _timestamp(issue.observed_utc) > generated:
        raise ValueError("报告时间早于期次采集时间或没有时区")
    predictions = {p["match_id"]: p for p in batch["predictions"]}
    if len(predictions) != len(batch["predictions"]):
        raise ValueError("冻结批次包含重复比赛ID")
    as_of, forecast_time = _timestamp(batch["as_of_utc"]), _timestamp(batch["generated_utc"])
    pending_pairs = load_pending_identities()
    for row in rows:
        mapping_reason = row.get("reason") or row.get("mapping", "unmatched")
        row.update(probabilities=None, reason=None, top_outcome=None, selection=None)
        row.pop("identity_pending", None)
        predicted = predictions.get(row["match_id"])
        if predicted:
            row.update(
                {
                    key: copy.deepcopy(predicted[key])
                    for key in (*FROZEN_DEFINITION_FIELDS, "jc_sale_status")
                    if key in predicted
                }
            )
        match = session.get(Match, row["match_id"]) if row["match_id"] else None
        if not match:
            row["reason"] = "未映射：" + (
                "映射比赛不在数据库中" if row["match_id"] else _unmapped_reason(row, mapping_reason)
            )
            continue
        identity = row["matched_identity"]
        current = dict(
            home=session.get(Team, match.home_team_id).name,
            away=session.get(Team, match.away_team_id).name,
            source=match.source,
            league=match.league,
            kickoff_utc=match.kickoff_utc,
        )
        # Marked from the current identities, whatever the forecast state: the
        # frozen forecast itself is never changed.
        if pending := pending_sides(
            session, pending_pairs, match.league, current["home"], current["away"]
        ):
            row["identity_pending"] = pending
        if any(current[k] != identity[k] for k in ("home", "away", "source", "league")) or (
            _timestamp(current["kickoff_utc"]) != _timestamp(identity["kickoff_utc"])
        ):
            row["reason"] = "数据库身份与期次映射快照冲突，需重新核对"
        elif match.status == "cancelled":
            row["reason"] = "比赛已取消，不能按正常14场计算覆盖"
        elif predicted and predicted["status"] == "excluded" and predicted.get("reason") in CODES:
            row["reason"] = predicted["reason"]
        elif (
            match.league == "欧国联"
            and batch["mode"] == "prematch"
            and (
                row.get("source_ended")
                or match.status != "scheduled"
                or generated >= _timestamp(row["kickoff_utc"])
            )
        ):
            row["reason"] = "场次已结束、已开赛或状态变化，本次赛前预测已失效"
        elif not predicted:
            row["reason"] = (
                "进球定价未生成：该冻结批次没有此比赛"
                if goal_pricing
                else "该冻结批次没有此比赛的球队模型概率"
            )
        elif predicted["status"] != "predicted":
            reason = predicted.get("reason", "原批次排除")
            row["reason"] = f"进球定价未生成：{reason}" if goal_pricing else reason
        elif not _sfc_primary_context(batch) or (
            not goal_pricing
            and not _sfc_definition_allowed(predicted, required="model_definition_schema" in batch)
        ):
            row["reason"] = "该模型版本不是本赛事的SFC主版，不能用于14场诊断"
        elif any(predicted[k] != identity[k] for k in ("home", "away", "source", "league")) or (
            _timestamp(predicted["kickoff_utc"]) != _timestamp(identity["kickoff_utc"])
        ):
            row["reason"] = "冻结预测与期次身份或开球时间冲突"
        elif not matches_formal_prediction(predicted, batch):
            row["reason"] = "只接受独立球队模型，不能使用市场或混合模型"
        elif (
            as_of > forecast_time
            or forecast_time > generated
            or as_of >= _timestamp(row["kickoff_utc"])
        ):
            row["reason"] = "冻结批次时间不合法或预测截点已开赛"
        elif batch["mode"] == "prematch" and forecast_time >= _timestamp(row["kickoff_utc"]):
            row["reason"] = "该预测在开赛后生成，不能算赛前实录"
        else:
            model = _sfc_model(batch, predicted, goal_pricing)
            if (
                not model
                or _timestamp(model["model_as_of_utc"]) > as_of
                or (_timestamp(model["last_available_utc"]) >= _timestamp(model["model_as_of_utc"]))
            ):
                row["reason"] = "模型版本或训练可知时间依据缺失/冲突"
                continue
            if goal_pricing:
                # The goal model is experimental under the promotion protocol. Its
                # paper_eligible=False is valid for SFC. Legacy source variants aren't.
                if any(
                    key in value
                    for value in (batch, predicted, model)
                    for key in (*DEFINITION_FIELDS, "model_definition_schema")
                ):
                    row["reason"] = "该模型版本不是本赛事的SFC主版，不能用于14场诊断"
                    continue
                row["model_name"] = predicted["model_name"]
            elif not _sfc_definition_matches(predicted, model, batch):
                row["reason"] = "模型版本定义与冻结预测不一致，不能用于14场诊断"
                continue
            if "model_definition_schema" in batch or any(
                key in predicted for key in FROZEN_DEFINITION_FIELDS
            ):
                row.update(
                    {
                        key: copy.deepcopy(predicted[key])
                        for key in ("p2_label", "p2_ready")
                        if key in predicted
                    }
                )
            row["probabilities"] = copy.deepcopy(predicted["model_probabilities"])
            row["model_version"] = predicted["model_version"]
            row["top_outcome"] = max("hda", key=lambda k: row["probabilities"][k])
            row["prior_disclosure"] = prior_disclosure(predicted)
    combo = None
    if all(r["probabilities"] is not None for r in rows):
        combo = optimize_cover([r["probabilities"] for r in rows], max_lines)
        for row, selection in zip(rows, combo["selections"], strict=True):
            row["selection"] = selection
    missing = sum(r["probabilities"] is None for r in rows)
    minimum_lines = 3**missing
    if allow_missing and missing:
        for row in rows:
            if row["probabilities"] is None:
                row["selection"] = list("hda")
                if not row["reason"].startswith("未映射："):
                    row["reason"] = "无模型：" + (row["reason"] or "概率缺失")
        if minimum_lines <= max_lines:
            known = [r for r in rows if r["probabilities"] is not None]
            combo = optimize_cover([r["probabilities"] for r in known], max_lines // minimum_lines)
            for row, selection in zip(known, combo["selections"], strict=True):
                row["selection"] = selection
            combo.update(
                lines=combo["lines"] * minimum_lines,
                max_lines=max_lines,
                selections=[r["selection"] for r in rows],
                missing_forced_three=missing,
            )
    check = verification_at(getattr(issue, "official_verification", None), generated)
    official = known_official(check)
    deadline = official.get("sale_end_utc") or issue.sale_end_utc
    end = _timestamp(deadline) if deadline else None
    sale_state = (
        "deadline_unknown"
        if end is None
        else "past_reported_deadline"
        if end <= generated
        else "third_party_deadline_pending_verification"
    )
    return dict(
        schema_version=1,
        kind="sfc14",
        issue_no=issue.issue_no,
        generated_utc=generated.isoformat(),
        probability_type="P2",
        bet_allowed=False,
        execution_verified=False,
        mode=batch["mode"],
        sale_state=sale_state,
        source=dict(
            url=issue.source_url,
            observed_utc=issue.observed_utc,
            raw_sha256=issue.raw_sha256,
            date_basis=issue.date_basis,
            sale_end_utc=deadline,
            level="third_party",
            **(
                dict(
                    official_verification=copy.deepcopy(check),
                    provider_sale_end_utc=issue.sale_end_utc,
                    deadline_source=(
                        "last_known_official" if check.get("last_known_official") else "official"
                    )
                    if official.get("sale_end_utc")
                    else "third_party",
                )
                if check
                else {}
            ),
        ),
        forecast_sha256=forecast_sha256,
        forecast_batch=copy.deepcopy(batch),
        rows=rows,
        combo=combo,
        max_lines=max_lines,
        pick_nine_max_lines=pick_nine_max_lines,
        pick_nine_rule=PICK_NINE_RULE_VERSION,
        **(
            {"diagnostic": True, "missing_models": missing, "minimum_lines": minimum_lines}
            if allow_missing
            else {}
        ),
        confidence_order=[
            r["seq"]
            for r in sorted(
                (
                    r
                    for r in rows
                    if r["probabilities"]
                    and not uses_unknown_team_prior(r)
                    and not identity_pending(r)
                ),
                key=lambda r: -max(r["probabilities"].values()),
            )
        ],
    )


def disclosed_rows(report):
    """Read prior evidence from the original forecast without changing frozen SFC rows."""
    batch = report.get("forecast_batch", {})
    goal_pricing = frozen_formal_model(batch).name == GOAL_PRICING
    predictions = {
        (p.get("match_id"), p.get("model_version")): p for p in batch.get("predictions", [])
    }
    rows = []
    for row in report["rows"]:
        original = predictions.get((row.get("match_id"), row.get("model_version")))
        evidence = prior_disclosure(row)
        identity = row.get("matched_identity") or row
        same_prediction = (
            original is not None
            and row.get("probabilities") is not None
            and original.get("model_probabilities") == row["probabilities"]
            and all(
                original.get(key) == identity.get(key)
                for key in ("home", "away", "source", "league")
            )
            and original.get("kickoff_utc")
            and identity.get("kickoff_utc")
            and _timestamp(original["kickoff_utc"]) == _timestamp(identity["kickoff_utc"])
        )
        if (
            goal_pricing
            and row.get("probabilities") is not None
            and not (
                same_prediction
                and original["status"] == "predicted"
                and matches_formal_prediction(original, batch)
                and matches_formal_prediction(row, batch)
            )
        ):
            raise ValueError("14 场诊断与本批次冻结的正式预测不符")
        if same_prediction:
            source = prior_disclosure(original)
            # A conflicting derived record must not clear affirmative prior use.
            if evidence["used"] is not True or source["used"] is True:
                evidence = source
        rows.append({**row, "prior_disclosure": evidence})
    return rows


def _prior_diagnostics(rows, *, explain=True):
    affected = [row for row in rows if uses_unknown_team_prior(row)]
    if not affected:
        return []
    lines = ["### 默认实力诊断", ""]
    for row in affected:
        lines.append(f"- 第 {row['seq']} 场：{_md(prior_label(row))}。")
    if explain:
        lines.extend(["", _md(prior_footnote(affected))])
    return lines + [""]


def _row_reason(row, default, *, export=False):
    reason = row.get("reason") or default
    note = prior_export_label(row) if export else prior_label(row)
    return "；".join(part for part in (reason, note, pending_label(row)) if part)


def _model_label(row, batch):
    """When the old model steps in, say what the daily digest says (see its _pool_label)."""
    label = row.get("p2_label") or "P2 实验"
    if batch.get("formal_model") in (None, GOAL_PRICING):
        return label
    definition = row.get("model_definition") or {}
    cup_pool = (
        definition.get("fitting_method") == POOL_FITTING_METHOD and definition.get("league") != POOL
    )
    return label if cup_pool and label == "P2 实验" else "正式预测"


def unconfirmed_mapping_status(row):
    """Keep a disclosed mapping gap visible without exposing unpublished probabilities."""
    reason = row.get("reason") or ""
    evidence = row.get("mapping_evidence") or {}
    if (
        not reason.startswith("未映射：")
        and row.get("match_id") is None
        and (evidence.get("unregistered_league") or evidence.get("pending_short_names"))
    ):
        reason = "未映射：" + _unmapped_reason(row, reason or row.get("mapping"))
    status = "无冻结概率" + ("；" + reason if reason.startswith("未映射：") else "")
    if row.get("jc_sale_status") == "not_yet_on_sale":
        status += "；竞彩未开售"
    return status


def fixture_lineup(rows, *, include_state=True):
    def clock(row):
        value = row.get("source_kickoff_utc") or row.get("kickoff_utc")
        try:
            return _timestamp(value) if value else None
        except (TypeError, ValueError):
            return None

    return sorted(
        (
            row["seq"],
            row.get("fixture_id"),
            row.get("league"),
            row["home"],
            row["away"],
            row.get("provider_home_id"),
            row.get("provider_away_id"),
            clock(row),
            bool(row.get("source_ended")) if include_state else None,
        )
        for row in rows
    )


def requires_frozen_lineup(issue, check, end, now):
    return bool(
        is_okooo(issue.get("source_url"))
        or check
        or (
            end
            and _timestamp(end) > now
            and any(r["league"] == "欧国联" for r in issue["snapshot"])
        )
    )


def _pick_nine_eligible(rows, published_utc):
    return [
        row
        for row in rows
        if row.get("probabilities")
        and not uses_unknown_team_prior(row)
        and not identity_pending(row)
        and row.get("kickoff_basis") != "placeholder"
        and _timestamp(published_utc) < _timestamp(row["kickoff_utc"])
    ]


def pick_nine_diagnostics(report, *, prior_explained=False):
    """Keep the prior and identity disclosures that precede the pick-nine cover."""
    rows = disclosed_rows(report) if report else []
    lines = _prior_diagnostics(rows, explain=not prior_explained)
    if waiting := [row for row in rows if identity_pending(row)]:
        lines += ["### 身份待核", ""]
        lines += [f"- 第 {row['seq']} 场：{_md(pending_label(row))}。" for row in waiting]
        lines += ["", _md(pending_footnote(waiting)), ""]
    return lines


def _pick_nine_multi_candidates(report):
    source = (report or {}).get("source") or {}
    check = source.get("official_verification") or {}
    if any(
        row.get("status") == "conflict" and row.get("field") in {"seq", "home", "away"}
        for row in check.get("differences", ())
    ):
        provider = "澳客" if is_okooo(source.get("url")) else " 500 网"
        return [], f"官方公告和{provider}的场序或主客队不一致，本期不展示任九复式。"
    published = (report or {}).get("published_utc")
    if (
        not report
        or report.get("sale_state") != "published_before_deadline"
        or deadline_status(source.get("sale_end_utc"), published) != "published_before_deadline"
        or deadline_status(report.get("sale_end_utc"), published) != "published_before_deadline"
    ):
        return [], "未确认报告在截止前发布，本期不展示任九复式。"
    if report.get("mode") != "prematch":
        return [], "没有赛前冻结预测，本期不展示任九复式。"
    if "pick_nine_max_lines" not in report:
        return [], "这版冻结报告未记录任九复式注数上限。"
    eligible = _pick_nine_eligible(disclosed_rows(report), published)
    if len(eligible) < 9:
        return [], f"只有 {len(eligible)} 场有可用赛前概率，不足 9 场。"
    return eligible, None


def pick_nine_multi_plan(report):
    """Derive the ticket from the same frozen probabilities and publication as the display."""
    eligible, reason = _pick_nine_multi_candidates(report)
    return (
        None
        if reason
        else optimize_pick_nine(
            eligible, report["pick_nine_max_lines"], rule_version=report.get("pick_nine_rule", 1)
        )
    )


def pick_nine_multi_lines(report, *, unavailable_reason=None):
    lines = ["### 任九 · 模型复式", ""]
    if unavailable_reason is not None:
        return lines + [unavailable_reason, ""]
    eligible, reason = _pick_nine_multi_candidates(report)
    if reason:
        return lines + [reason, ""]
    rule_version = report.get("pick_nine_rule", 1)
    plan = optimize_pick_nine(eligible, report["pick_nine_max_lines"], rule_version=rule_version)
    by_seq = {row["seq"]: row for row in eligible}
    lines += ["| 原场号 | 对阵 | 复式选项 | 本场覆盖概率 |", "|---|---|---|---|"]
    for selection in plan["selections"]:
        row = by_seq[selection["seq"]]
        options = " + ".join(PICK_NINE_OUTCOMES[key] for key in selection["outcomes"])
        lines.append(
            f"| {row['seq']} | {_md(row['home'])} VS {_md(row['away'])} | "
            f"{options} | {_percent(selection['probability'])} |"
        )
    lines += [
        "",
        f"合计 {plan['lines']} 注（上限 {plan['max_lines']} 注），按每注 2 元为 "
        f"{2 * plan['lines']} 元。",
        f"按各场相互独立估算，复式九场全中概率 {_percent(plan['coverage_probability'])}。",
    ]
    if rule_version == PICK_NINE_RULE_VERSION:
        lines.append(
            "概率取六位小数。全中概率和注数相同时，全包优先放在最没把握的场次上，"
            "双选同理，仍并列时按原场号。"
        )
    return lines + [""]


def hit_line(rows, report, label, all_label):
    """One line: how many of these single picks come in, over 10,000 simulated rounds."""
    summary = hit_summary(
        [row["probabilities"] for row in rows],
        report.get("issue_no"),
        report.get("forecast_sha256"),
        label,
    )
    shares = summary["simulated"]
    count = summary["matches"]
    parts = [f"{all_label} {_percent(shares[count])}"]
    parts += [
        f"错 {missed} 场 {_percent(shares[count - missed])}" for missed in (1, 2) if count >= missed
    ]
    if count >= 3:
        parts.append(f"错 3 场及以上 {_percent(sum(shares[: count - 2]))}")
    return (
        f"模拟 {summary['runs']:,} 次（各场相互独立，按模型概率抽样）：" + "，".join(parts) + "。"
    )


def _model_notice(report):
    batch = report.get("forecast_batch", {})
    if batch.get("formal_model") == GOAL_PRICING:
        version = _md(batch["formal_model_version"])
        return f"**本批次正式预测：进球定价（实验，版本 {version}），BET 禁用。**"
    if batch.get("model_definition_schema") == 1:
        return "**球队模型，BET 禁用；各版本状态见逐场记录，不构成购买建议。**"
    return "**P2 未验证模型，BET 禁用；不构成购买建议。**"


def bridge_decisions(collected, at):
    if not collected.get("bridge_error"):
        return {}
    if collected.get("observed_utc") and _timestamp(collected["observed_utc"]) > at:
        return {}
    return collected.get("bridge_fallback", {})


def bridge_notice(decision):
    if decision == "kept":
        return "比赛编号对照页这一班没读到。照名单认出的场数没有增加，保留原记录。"
    return "比赛编号对照页这一班没读到，本期照名单认，只关联库内已有的比赛。"


def _carried_note(rows):
    observations = carried_sources(rows)
    if not observations:
        return []
    stamp = _beijing(observations[0])
    return [f"其中 {len(observations)} 场沿用 500 网于 {stamp}（北京时间）读取的对应。"]


def _markdown(report):
    if report.get("publication_schema") and report["sale_state"] != "published_before_deadline":
        return _unconfirmed_markdown(report)
    source, batch = report["source"], report["forecast_batch"]
    rows = disclosed_rows(report)
    title = "诊断" if report.get("diagnostic") else "实验参考"
    deadline_label = {
        "official": "冻结时官方公告停售",
        "last_known_official": "上次官方公告停售",
    }.get(source.get("deadline_source"), "来源所报截止")
    deadline = _beijing(source["sale_end_utc"]) if source["sale_end_utc"] else "未知"
    lines = [
        f"# 第{report['issue_no']}期 · 14场胜负彩{title}",
        "",
        _model_notice(report),
        "",
        f"报告生成：{_beijing(report['generated_utc'])}（北京时间）。",
        *(
            [
                deadline_message(report) + "。",
                f"存好时间：{_beijing(report['published_utc'])}（北京时间）；"
                f"发布提交：`{report['publication_commit']}`。",
            ]
            if report.get("publication_schema")
            else []
        ),
        f"原预测生成：{_beijing(batch['generated_utc'])}；数据截点：{_beijing(batch['as_of_utc'])}。",
        f"模式：{_md(report['mode'])}；historical_replay 为事后重建，不能当作未见验证。",
        "",
        f"期次来源：{_md(source['url'])}（第三方）；读取：{_beijing(source['observed_utc'])}。",
        *([bridge_notice(source["bridge_fallback"])] if "bridge_fallback" in source else []),
        *_carried_note(rows),
        f"{deadline_label}：{deadline}；"
        f"状态：{_md(report['sale_state'])}。官方资格、网点出票窗口均未核实。",
        f"日期依据：{_md(source['date_basis'])}；issue_year_assumed 表示使用期号年份解释短日期。",
        "",
        "普通胜负彩：3=主胜、1=平、0=客胜；90分钟及伤停补时。",
        "",
        "|序号|赛事/对阵|北京时间|匹配|主胜|平|客胜|最高项|复式覆盖项|状态/缺口|",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        p = r["probabilities"] or {}
        columns = [
            r["seq"],
            f"{r['league']} {r['home']}—{r['away']}",
            _beijing(r["kickoff_utc"])
            + ("（占位开球时间，待核实）" if r.get("kickoff_basis") == "placeholder" else ""),
            r["mapping"],
            *[_percent(p.get(k)) for k in "hda"],
            OPTIONS.get(r["top_outcome"], "—"),
            "+".join(OPTIONS[k] for k in r["selection"]) if r["selection"] else "—",
            _row_reason(r, _model_label(r, batch)),
        ]
        lines.append("|" + "|".join(_md(c) for c in columns) + "|")
    if note := prior_footnote(rows):
        lines.extend(["", _md(note)])
    if note := own_fixture_note(rows, batch=batch):
        lines.extend(["", _md(note)])
    eligible_sequences = {
        r["seq"] for r in rows if not uses_unknown_team_prior(r) and not identity_pending(r)
    }
    confidence_order = [seq for seq in report["confidence_order"] if seq in eligible_sequences]
    lines += [
        "",
        "单场最高项置信度顺序（仅数值排序）："
        + ("、".join(map(str, confidence_order)) or "无可用概率")
        + "。",
        "",
    ]
    lines += pick_nine_diagnostics(report, prior_explained=True)
    lines += pick_nine_multi_lines(report)
    combo = report["combo"]
    if combo:
        lines += [
            f"在不超过 {report['max_lines']} 注的完整复式范围内，最大覆盖方案为 "
            f"{combo['lines']} 注；14/14赛果覆盖概率 {_percent(combo['coverage_probability'])}。",
            "使用跨场独立近似，动态规划精确比较注数可行状态；不是10万次模拟。",
            "这是全部14场赛果落在所选项内的概率，不是含13场奖的中奖概率、净盈利概率或正EV。",
            "共同模型误差、选择偏差及比赛间依赖未获验证；奖金、税费和真实可购买价值未计算。",
        ]
    else:
        if report.get("diagnostic"):
            lines += [
                f"无模型场次按三选处理，至少 {report['minimum_lines']} 注，超过 "
                f"{report['max_lines']} 注上限；无法生成可行的完整复式，覆盖概率未生成。"
            ]
        else:
            lines += ["**14场模型输入不完整或存在冲突：无法可靠计算整期覆盖，不生成复式方案。**"]
    if report.get("diagnostic"):
        lines += [
            f"无模型 {report['missing_models']} 场保留空概率并按三选处理；"
            "全包＝无预测；有模型场次才有单选首项。",
            "本报告仅作诊断，不设虚拟资金、不估算奖金。"
            "forecast_batch 是当日冻结批次的引用合并视图，",
            "不是新预测；原件路径、哈希与完整批次保存在 forecast_sources，不改写任何原预测。",
        ]
    lines += [
        "",
        "冻结预测完整依据保存在 sfc.json 的 forecast_batch，原精度保留。",
        f"原预测 SHA256：`{report['forecast_sha256']}`；"
        f"期次原件 SHA256：`{source['raw_sha256']}`。",
        "后续报价、赛果、队名映射或模型更新不会改写本报告。",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def _unconfirmed_markdown(report):
    """Keep evidence in JSON while exposing only fixtures for an ineligible issue."""
    source = report["source"]
    rows = disclosed_rows(report)
    published = _beijing(report["published_utc"]) if report["published_utc"] else "未知"
    deadline = _beijing(report["sale_end_utc"]) if report["sale_end_utc"] else "未知"
    lines = [
        f"# 第{report['issue_no']}期 · 14场胜负彩诊断",
        "",
        _model_notice(report),
        "",
        deadline_message(report) + "。",
        f"算完时间：{_beijing(report['generated_utc'])}；存好时间：{published}；"
        f"停售时间：{deadline}（北京时间）。",
        f"发布提交：{report['publication_commit'] or '未知'}；状态：{report['sale_state']}。",
        f"期次来源：{_md(source['url'])}（第三方）；读取：{_beijing(source['observed_utc'])}。",
        *([bridge_notice(source["bridge_fallback"])] if "bridge_fallback" in source else []),
        *_carried_note(rows),
        "",
        "|序号|赛事/对阵|北京时间|状态|",
        "|---|---|---|---|",
    ]
    for row in rows:
        kickoff = _beijing(row["kickoff_utc"])
        if row.get("kickoff_basis") == "placeholder":
            kickoff += "（占位开球时间，待核实）"
        values = [
            row["seq"],
            f"{row['league']} {row['home']}—{row['away']}",
            kickoff,
            _row_reason({**row, "reason": unconfirmed_mapping_status(row)}, ""),
        ]
        lines.append("|" + "|".join(_md(value) for value in values) + "|")
    if note := prior_footnote(rows):
        lines.extend(["", _md(note)])
    lines += [
        "",
        "原始计算与引用预测证据保存在 sfc.json；未确认停售前存好，不作冻结概率展示。",
        f"原预测 SHA256：`{report['forecast_sha256']}`；"
        f"期次原件 SHA256：`{source['raw_sha256']}`。",
        "",
    ]
    lines += pick_nine_multi_lines(report)
    return "\n".join(lines).encode("utf-8")


def _csv(report):
    if report.get("publication_schema") and report["sale_state"] != "published_before_deadline":
        return _unconfirmed_csv(report)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "issue",
            "seq",
            "match_id",
            "league",
            "home",
            "away",
            "kickoff_beijing",
            "mapping",
            "p_home",
            "p_draw",
            "p_away",
            "top_outcome",
            "selection",
            "reason",
            "model_version",
            "mode",
            "probability_type",
            "bet_allowed",
            "execution_verified",
            "forecast_batch_id",
            "forecast_generated_utc",
            "forecast_as_of_utc",
            "report_generated_utc",
            "sale_state",
            "sale_end_utc",
            "source_observed_utc",
            "date_basis",
            *(["published_utc", "publication_commit"] if report.get("publication_schema") else []),
        ]
    )
    for r in disclosed_rows(report):
        p = r["probabilities"] or {}
        reference = r.get("forecast_reference") or report["forecast_batch"]
        writer.writerow(
            [
                _csv_cell(v)
                for v in [
                    report["issue_no"],
                    r["seq"],
                    r["match_id"],
                    r["league"],
                    r["home"],
                    r["away"],
                    _beijing(r["kickoff_utc"]),
                    r["mapping"],
                    *[p.get(k) for k in "hda"],
                    OPTIONS.get(r["top_outcome"]),
                    "+".join(OPTIONS[k] for k in r["selection"]) if r["selection"] else None,
                    _row_reason(r, "", export=True) or None,
                    r.get("model_version"),
                    report["mode"],
                    report["probability_type"],
                    report["bet_allowed"],
                    report["execution_verified"],
                    reference["batch_id"],
                    reference["generated_utc"],
                    reference["as_of_utc"],
                    report["generated_utc"],
                    report["sale_state"],
                    report["source"]["sale_end_utc"],
                    report["source"]["observed_utc"],
                    report["source"]["date_basis"],
                    *(
                        [report["published_utc"], report["publication_commit"]]
                        if report.get("publication_schema")
                        else []
                    ),
                ]
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


def _unconfirmed_csv(report):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "issue",
            "seq",
            "league",
            "home",
            "away",
            "kickoff_beijing",
            "status",
            "generated_utc",
            "published_utc",
            "sale_end_utc",
            "sale_state",
            "publication_commit",
        ]
    )
    for row in disclosed_rows(report):
        writer.writerow(
            [
                _csv_cell(value)
                for value in [
                    report["issue_no"],
                    row["seq"],
                    row["league"],
                    row["home"],
                    row["away"],
                    _beijing(row["kickoff_utc"]),
                    _row_reason(
                        {**row, "reason": unconfirmed_mapping_status(row)}, "", export=True
                    ),
                    report["generated_utc"],
                    report["published_utc"],
                    report["sale_end_utc"],
                    report["sale_state"],
                    report["publication_commit"],
                ]
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


def write_sfc_report(report, output: Path):
    frozen = _json_bytes(report)
    # Render the exact frozen value, not mutable caller state.
    frozen_report = json.loads(frozen)
    contents = {
        "sfc.json": frozen,
        "report.md": _markdown(frozen_report),
        "report.csv": _csv(frozen_report),
    }
    contents["manifest.json"] = _json_bytes(
        dict(
            schema_version=1,
            algorithm="sha256",
            files={name: hashlib.sha256(data).hexdigest() for name, data in contents.items()},
            **(
                {key: frozen_report[key] for key in PUBLICATION_FIELDS}
                if frozen_report.get("publication_schema")
                else {}
            ),
        )
    )
    output.mkdir(parents=True, exist_ok=False)
    written = []
    try:
        for name, data in contents.items():
            file = output / name
            with file.open("xb"):
                written.append(file)
            file.write_bytes(data)
    except BaseException:
        for file in written:
            file.unlink(missing_ok=True)
        if not any(output.iterdir()):
            output.rmdir()
        raise
    return output / "sfc.json"


def run_sfc_report(args):
    path = Path(args.batch)
    if path.name != "forecast.json":
        raise ValueError("批次文件必须为 forecast.json")
    before = path.read_bytes()
    batch = load_frozen_batch(path.parent, path.name)
    if path.read_bytes() != before or json.loads(before) != batch:
        raise ValueError("冻结预测在读取期间发生变化，请重试")
    digest = hashlib.sha256(before).hexdigest()
    engine = get_engine(args.db)
    try:
        init_db(engine)
        with session_scope(engine) as session:
            if args.issue:
                issue = session.get(SfcIssue, args.issue)
            else:
                issues = list(session.scalars(select(SfcIssue)))
                if len(issues) != 1:
                    raise ValueError("数据库无期次或有多个期次，请明确 --issue")
                issue = issues[0]
            if not issue:
                raise ValueError("未找到期次，请先 fetch sfc --issue")
            report = build_sfc_report(
                session,
                issue,
                batch,
                forecast_sha256=digest,
                generated=datetime.now(UTC),
                max_lines=args.max_lines,
            )
        write_sfc_report(report, Path(args.out))
        LOG.info(
            "已冻结第%s期14场报告 %s；有模型概率%d/14",
            report["issue_no"],
            args.out,
            sum(r["probabilities"] is not None for r in report["rows"]),
        )
        return report
    finally:
        engine.dispose()
