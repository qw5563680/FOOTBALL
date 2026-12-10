"""Selection evidence and the prerequisites attached to the final T164 replay."""

from dataclasses import dataclass, field

from zucai.predict.base import utc
from zucai.predict.goal_pricing.evaluation import BUCKETS, actual_buckets
from zucai.predict.goal_pricing.selection import TOLERANCE
from zucai.predict.goal_pricing.t157_replay import _measure
from zucai.predict.goal_pricing.t164_selection import HOLDOUT_START, SELECTION_START

DETAILS = dict(statistics="球队统计", events="事件", lineups="首发", players="球员")
CONFIRMATIONS = {
    "technical_fallback": "此前连续两班无新回填请求且技术表行数不变",
    "t181_merged": "T181 已合并",
    "t181_technical": "T181 在售比赛的技术数据补齐",
    "t181_injuries": "T181 库内已有比赛的伤停挂接完成",
    "t182_merged": "T182 已合并",
    "neutral_approved": "中立场条目获所有者批准并提交，或所有者批准留空",
}


@dataclass
class _Pair:
    n: int = 0
    use_loss: float = 0
    without_loss: float = 0
    use_hits: int = 0
    without_hits: int = 0

    def add(self, use, without):
        self.n += 1
        self.use_loss += use[0]
        self.without_loss += without[0]
        self.use_hits += use[1]
        self.without_hits += without[1]

    def summary(self):
        return dict(
            n=self.n,
            use=self.use_loss / self.n if self.n else None,
            without=self.without_loss / self.n if self.n else None,
            difference=(self.use_loss - self.without_loss) / self.n if self.n else None,
            use_accuracy=self.use_hits / self.n if self.n else None,
            without_accuracy=self.without_hits / self.n if self.n else None,
        )


class RosterCoverage:
    def __init__(self):
        self.counts = {key: dict(players=0, imputed=0) for key in ("absence", "lineup")}
        self.seen = False

    def add(self, roster):
        for scope, count in self.counts.items():
            field = f"{scope}_imputed_players_n"
            self.seen |= field in roster
            players, imputed = roster.get(f"{scope}_players_n"), roster.get(field)
            if type(players) is not int or type(imputed) is not int:
                continue
            if not 0 <= imputed <= players:
                raise ValueError("T182 球员填补人数大于名单人数或小于零")
            count["players"] += players
            count["imputed"] += imputed

    def summary(self):
        if not self.seen:
            return None
        return {
            key: dict(
                count, share=count["imputed"] / count["players"] if count["players"] else None
            )
            for key, count in self.counts.items()
        }


@dataclass
class _Feature:
    label: str
    enabled: bool
    covered: int = 0
    pairs: dict = field(default_factory=lambda: {pool: _Pair() for pool in BUCKETS})
    missing: set = field(default_factory=set)

    def add(self, item, outcomes):
        self.covered += item["covered"]
        if not item["covered"] and item.get("missing"):
            self.missing.add(item["missing"])
        use, without = item.get("use") or {}, item.get("without") or {}
        if set(use).difference(BUCKETS) or set(without).difference(BUCKETS):
            raise ValueError("T182 功能对照仅接受四种玩法的球队概率")
        for pool, actual in outcomes.items():
            if use.get(pool) is not None and without.get(pool) is not None:
                self.pairs[pool].add(
                    _measure(use[pool], pool, actual), _measure(without[pool], pool, actual)
                )

    def summary(self, total):
        pools = {pool: pair.summary() for pool, pair in self.pairs.items()}
        difference = pools["crs"]["difference"]
        if self.covered == 0:
            conclusion = "没数据"
            reason = "、".join(sorted(self.missing)) or "选参窗口没有可用的该项数据"
        elif difference is None:
            conclusion, reason = "没数据", "比分缺少同场配对计分"
        elif difference > -TOLERANCE:
            conclusion, reason = "数据说没用", "比分配对改善未达既定选参容差"
        elif self.enabled:
            conclusion, reason = "用上了", ""
        else:
            conclusion, reason = "数据说没用", "选定配置未启用"
        return dict(
            label=self.label,
            enabled=self.enabled,
            covered=self.covered,
            share=self.covered / total,
            conclusion=conclusion,
            reason=reason,
            pools=pools,
        )


def summarize_selection(rows):
    """Score same-match use/without predictions exclusively on the selection window."""
    seen, features = set(), {}
    imputation = RosterCoverage()
    for row in rows:
        name, kickoff = row["match_id"], utc(row["kickoff_utc"])
        if name in seen or not SELECTION_START <= kickoff < HOLDOUT_START:
            raise ValueError("T182 功能对照含重复比赛或超出选参窗口")
        seen.add(name)
        imputation.add(row.get("imputation") or {})
        outcomes = actual_buckets(row)
        for key, item in row["comparisons"].items():
            label, enabled = item["label"], item["enabled"]
            if (
                not isinstance(label, str)
                or not label
                or type(enabled) is not bool
                or type(item["covered"]) is not bool
                or (item.get("missing") and not isinstance(item["missing"], str))
            ):
                raise ValueError("T182 功能覆盖或选用标记无效")
            if key not in features:
                features[key] = _Feature(label, enabled)
            feature = features[key]
            if (label, enabled) != (feature.label, feature.enabled):
                raise ValueError("T182 同一对照项须使用相同名称和选用标记")
            feature.add(item, outcomes)
    return dict(
        n=len(seen),
        features={key: item.summary(len(seen)) for key, item in features.items()},
        **({"roster_coverage": counts} if (counts := imputation.summary()) else {}),
    )


def _reported_count(values, key):
    number = values.get(key) if isinstance(values, dict) else None
    return number if type(number) is int and number >= 0 else None


def _progress_counts(report):
    if not isinstance(report, dict) or report.get("pending_unit") != "fixture":
        return None
    current = _reported_count(report.get("current"), "pending")
    history = _reported_count(report.get("history"), "pending")
    if current is None or history is None:
        return None
    return current, history


def _latest_progress(coverage, collection):
    archived = coverage.get("fixture_progress")
    if _progress_counts(archived) is not None:
        return archived, "state/stats_coverage.json"
    candidates = []
    for item in collection.values():
        report = item.get("stats_progress") if isinstance(item, dict) else None
        if _progress_counts(report) is None:
            continue
        try:
            candidates.append((utc(report["observed_utc"]), report))
        except (KeyError, TypeError, ValueError):
            continue
    if candidates:
        return max(candidates, key=lambda item: item[0])[1], "feed_manifest.json"
    return None, ""


def _check(label, satisfied, evidence):
    status = {True: "满足", False: "未满足", None: "待核"}[satisfied]
    return dict(label=label, status=status, evidence=evidence)


def _confirmation(confirmations, key):
    item = confirmations.get(key)
    if item is None:
        return _check(CONFIRMATIONS[key], None, "缺少该数据提交的核对证据")
    return _check(CONFIRMATIONS[key], item["satisfied"], item["evidence"])


def _unavailable(report):
    groups = ("current", "history")
    observed = []
    for group, label in zip(groups, ("本赛季", "往年"), strict=True):
        unavailable = report[group].get("unavailable")
        counts = [
            f"{name} {count} 场"
            for key, name in DETAILS.items()
            if (count := _reported_count(unavailable, key))
        ]
        if counts:
            observed.append(f"{label}接口不给（{'、'.join(counts)}）")
    return "。".join(observed)


def data_prerequisites(coverage, collection, *, confirmations=None, neutral_empty):
    """Combine checked archive counters with explicit attestations scoped to the replay."""
    confirmations = {} if confirmations is None else confirmations
    if (
        not isinstance(confirmations, dict)
        or set(confirmations).difference(CONFIRMATIONS)
        or any(
            not isinstance(item, dict)
            or item.keys() != {"satisfied", "evidence"}
            or type(item["satisfied"]) is not bool
            or not isinstance(item["evidence"], str)
            or not item["evidence"].strip()
            for item in confirmations.values()
        )
    ):
        raise ValueError("最终回放数据前提须提供明确的核对结论及证据")
    report, source = _latest_progress(coverage, collection)
    if (pending := _progress_counts(report)) is not None:
        current, history = pending
        evidence = f"`{source}` 本赛季待补 {current} 场、往年待补 {history} 场"
        if unavailable := _unavailable(report):
            evidence += f"。{unavailable}"
        technical = _check(
            "技术数据补采完成",
            current == history == 0,
            evidence,
        )
    elif "technical_fallback" in confirmations:
        technical = _confirmation(confirmations, "technical_fallback")
    else:
        technical = _check("技术数据补采完成", None, "缺少当前及历史场次的待补证据")
    period_values = coverage.get("direct_unknown_period")
    period = {key: _reported_count(period_values, key) for key in DETAILS}
    evidence = "、".join(
        f"{label} {period[key] if period[key] is not None else '待核'}"
        for key, label in DETAILS.items()
    )
    if any(count is None for count in period.values()):
        period_done = False if any(period.values()) else None
    else:
        period_done = all(count == 0 for count in period.values())
    neutral = _confirmation(confirmations, "neutral_approved")
    table = "中立场表是空的" if neutral_empty else "固定输入含中立场条目"
    neutral["evidence"] = f"{table}。{neutral['evidence']}"
    return dict(
        technical_backfill=technical,
        t180_periods=_check("T180 结束方式补齐", period_done, evidence),
        t181_merged=_confirmation(confirmations, "t181_merged"),
        t181_technical=_confirmation(confirmations, "t181_technical"),
        t181_injuries=_confirmation(confirmations, "t181_injuries"),
        t182_merged=_confirmation(confirmations, "t182_merged"),
        neutral_approved=neutral,
    )
