"""Weekly offline T157 selection and paired holdout against the frozen T148 model."""

import json
import logging
from collections import defaultdict
from copy import copy
from dataclasses import asdict, replace
from datetime import timedelta
from math import fsum, isclose, isfinite, log
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from sqlalchemy.orm import Session

from zucai.predict import availability
from zucai.predict.base import utc
from zucai.predict.goal_pricing import MODEL_NAME
from zucai.predict.goal_pricing.absence_replay import (
    ABSENCE_VERSION,
    ARCHIVE_FILES,
    BASELINE,
    BASELINE_FILE,
    AbsenceReplay,
    _archive_hashes,
    _fixed_parameters,
)
from zucai.predict.goal_pricing.evaluation import (
    BOOTSTRAP,
    BUCKETS,
    Comparisons,
    _paired,
    actual_buckets,
)
from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
from zucai.predict.goal_pricing.model import fit_pair
from zucai.predict.goal_pricing.replay import (
    AUDIT_SIZE,
    HOLDOUT_START,
    SELECTION_START,
    _digest,
    _folds,
    _json,
    _read_session,
)
from zucai.predict.goal_pricing.selection import TOLERANCE

LOG = logging.getLogger(__name__)
VARIANTS = ("t157-a", "t157-b")
MARKET_NAMES = {"had": "胜平负", "crs": "比分", "ttg": "总进球", "hafu": "半全场"}
COMPARATORS = (ABSENCE_VERSION, "blind", "market")
COMPARATOR_NAMES = {ABSENCE_VERSION: ABSENCE_VERSION, "blind": "闭眼基线", "market": "竞彩赔率"}
STAGES = ("同级别近况", "加下一场", "再加积分形势", "再加杯赛与欧战状态")
ACTUAL_FIELDS = ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
STATUS = "实验未验证"
SHANGHAI = "Asia/Shanghai"


def trials():
    from zucai.predict.goal_pricing.t157_model import Trial

    return tuple(
        Trial(variant, shrinkage, adjusted, stage)
        for variant in VARIANTS
        for stage in range(len(STAGES))
        for adjusted in (False, True)
        for shrinkage in (10, 6, 3)
    )


def selection(losses):
    """Choose within the frozen tolerance, preferring fewer inputs and stronger shrinkage."""
    if set(losses) != set(trials()) or any(not isfinite(loss) for loss in losses.values()):
        raise ValueError("T157 选参须完整评估两个候选的 24 种配置")
    selected = {}
    for variant in VARIANTS:
        group = {trial: loss for trial, loss in losses.items() if trial.variant == variant}
        minimum = min(group.values())
        selected[variant] = min(
            (trial for trial, loss in group.items() if loss - minimum < TOLERANCE),
            key=lambda t: (t.motivation, t.opponent_adjusted, -t.shrinkage, group[t]),
        )
    a, b = VARIANTS
    primary = a if losses[selected[a]] - losses[selected[b]] < TOLERANCE else b
    return selected, primary


def _ordered_targets(corpus, cutoff, batch, history):
    targets = corpus.targets(cutoff, batch, history=history)
    if [row["match_id"] for row in targets] != [row["match_id"] for row in batch]:
        raise ValueError("T157 目标比赛无法按唯一编号逐场配对")
    return corpus.target_absences(cutoff, targets, absence_mode="cutoff")


def _target_future_use(targets, cutoff):
    return sum(
        any(
            utc(value) >= cutoff
            for side in ("home", "away")
            for key in ("available_utc", "captured_utc")
            if (value := target.get(f"{side}_absence", {}).get(key)) is not None
        )
        for target in targets
    )


def _changed_truth(corpus, cutoff):
    """Change held-out outcomes in a separate corpus, leaving schedules and clocks in place."""
    changed = copy(corpus)
    changed._results = corpus._results.copy(deep=True)
    after = changed._results["kickoff_utc"] >= cutoff
    for field, value in zip(ACTUAL_FIELDS, (7, 6, 4, 3), strict=True):
        changed._results.loc[after, field] = value
    return changed


class Replay:
    def __init__(self, corpus, schedule, zones):
        self.corpus = corpus
        self.schedule = schedule
        self.zones = zones
        self.baseline = AbsenceReplay(corpus)
        self.used_after_cutoff = 0
        self.feature_cache = {}

    def prepare(self, cutoff, batch):
        from zucai.predict.goal_pricing.t157_model import CandidateFold

        rows, _, earned = self.baseline.prepared(cutoff, batch)
        targets = _ordered_targets(self.corpus, cutoff, batch, rows)
        self.used_after_cutoff += _target_future_use(targets, cutoff)
        _, baseline = fit_pair(rows, cutoff, BASELINE, earned=earned)
        fold = CandidateFold(
            rows,
            baseline,
            cutoff,
            self.schedule,
            self.zones,
            feature_cache=self.feature_cache,
            official=self.corpus.official_results(cutoff, rows),
        )
        return fold, baseline, targets

    def losses(self, folds):
        configs = trials()
        totals = dict.fromkeys(configs, 0.0)
        count = 0
        for number, (cutoff, batch) in enumerate(folds, start=1):
            fold, _, targets = self.prepare(cutoff, batch)
            fold.prepare_motivation(len(STAGES) - 1)
            actuals = [actual_buckets(row)["crs"] for row in batch]
            for config in configs:
                # Selection reads only score-bin probabilities on earlier folds.
                probabilities = fold.score_probabilities(config, targets)
                totals[config] += fsum(
                    _measure(p, "crs", actual)[0]
                    for p, actual in zip(probabilities, actuals, strict=True)
                )
            count += len(batch)
            LOG.info("T157 选参第 %d/%d 周，累计 %d 场", number, len(folds), count)
        if not count:
            raise ValueError("T157 选参窗没有可用的已知赛果")
        return {config: loss / count for config, loss in totals.items()}

    def _audit_week(self, cutoff, batch, indices, configs, predictions, baseline, base, audit):
        from zucai.predict.goal_pricing.t157_model import CandidateFold

        chosen = [batch[i] for i in indices]
        cropped = Replay(self.corpus.truncated(cutoff), self.schedule.truncated(cutoff), self.zones)
        other, other_base, targets = cropped.prepare(cutoff, chosen)
        self.used_after_cutoff += cropped.used_after_cutoff + cropped.baseline.used_after_cutoff

        changed = _changed_truth(self.corpus, cutoff)
        changed_rows = changed.view(cutoff)
        changed_batch = [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in chosen]
        changed_targets = _ordered_targets(changed, cutoff, changed_batch, changed_rows)
        changed_fold = CandidateFold(
            changed_rows,
            baseline,
            cutoff,
            self.schedule,
            self.zones,
            official=changed.official_results(cutoff, changed_rows),
        )
        self.used_after_cutoff += future_rows_used(changed_rows, cutoff)
        self.used_after_cutoff += _target_future_use(changed_targets, cutoff)

        rebuilt = {name: other.predict(trial, targets) for name, trial in configs.items()}
        changed_inputs = {
            name: changed_fold.inputs(trial, changed_targets) for name, trial in configs.items()
        }
        for i, offset in enumerate(indices):
            key = batch[offset]["match_id"]
            audit["sample"].append(key)
            if _json(other_base.predict(targets[i])) != _json(base[offset]) or any(
                _json(rebuilt[name][i]) != _json(predictions[name][offset]) for name in configs
            ):
                audit["truncation_mismatches"].append(key)
            if any(
                _json(changed_inputs[name][i]) != _json(predictions[name][offset]["t157_inputs"])
                for name in configs
            ):
                audit["outcome_mismatches"].append(key)

    def holdout(self, folds, configs, predictions_file, comparisons):
        fixtures = [row for _, batch in folds for row in batch]
        markets = comparisons.markets(fixtures)
        rng = np.random.default_rng(157)
        sampled = set(rng.choice(len(fixtures), size=min(AUDIT_SIZE, len(fixtures)), replace=False))
        audit = dict(sample=[], truncation_mismatches=[], outcome_mismatches=[])
        offset = 0
        with predictions_file.open("xb") as stream:
            for cutoff, batch in folds:
                fold, baseline, targets = self.prepare(cutoff, batch)
                fold.prepare_motivation(len(STAGES) - 1)
                base = [baseline.predict(target) for target in targets]
                predictions = {
                    variant: fold.predict(trial, targets) for variant, trial in configs.items()
                }
                stages = {
                    variant: {
                        stage: [row["probabilities"] for row in predictions[variant]]
                        if stage == trial.motivation
                        else fold.probabilities(replace(trial, motivation=stage), targets)
                        for stage in range(len(STAGES))
                    }
                    for variant, trial in configs.items()
                }
                checked = [i for i in range(len(batch)) if offset + i in sampled]
                if checked:
                    self._audit_week(
                        cutoff, batch, checked, configs, predictions, baseline, base, audit
                    )
                blind = comparisons.blind(cutoff)
                for i, fixture in enumerate(batch):
                    models = {variant: values[i] for variant, values in predictions.items()}
                    if (
                        len(
                            {
                                (model["form_scope"], model["level_change"])
                                for model in models.values()
                            }
                        )
                        != 1
                    ):
                        raise ValueError("T157 候选对同一场比赛的范围标记不同")
                    identity = models[VARIANTS[0]]
                    key = fixture["match_id"]
                    stream.write(
                        _json(
                            dict(
                                match_id=key,
                                league=fixture["league"],
                                kickoff_utc=fixture["kickoff_utc"].isoformat(),
                                cutoff_utc=cutoff.isoformat(),
                                actual={field: fixture.get(field) for field in ACTUAL_FIELDS},
                                member_ids=fixture["member_ids"],
                                model_name=MODEL_NAME,
                                model_versions=[*VARIANTS, ABSENCE_VERSION],
                                status=STATUS,
                                bet_allowed=False,
                                form_scope=identity["form_scope"],
                                level_change=identity["level_change"],
                                predictions={**models, ABSENCE_VERSION: base[i]},
                                comparisons=dict(blind=blind, market=markets.get(key)),
                                stages={
                                    variant: {stage: items[i] for stage, items in variants.items()}
                                    for variant, variants in stages.items()
                                },
                            )
                        )
                    )
                offset += len(batch)
                LOG.info("T157 留出 %s，已评分 %d/%d 场", cutoff.isoformat(), offset, len(fixtures))
        audit.update(
            checked=len(audit["sample"]),
            identical=not audit["truncation_mismatches"],
            outcome_identical=not audit["outcome_mismatches"],
            used_after_cutoff=self.used_after_cutoff + self.baseline.used_after_cutoff,
        )
        return audit


def _measure(probabilities, pool, actual):
    choices = BUCKETS[pool]
    if (
        set(probabilities) != set(choices)
        or any(not isfinite(p) or not 0 <= p <= 1 for p in probabilities.values())
        or not isclose(fsum(probabilities.values()), 1, abs_tol=1e-8)
    ):
        raise ValueError(f"{pool} 不是完整的归一化概率")
    return -log(max(1e-15, probabilities[actual])), max(
        choices, key=probabilities.__getitem__
    ) == actual


def _score_rows(path):
    seen = set()
    scored = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["match_id"]
            if key in seen:
                raise ValueError(f"T157 留出窗口重复比赛：{key}")
            seen.add(key)
            stamp = utc(row["kickoff_utc"]).date()
            week = stamp - timedelta(days=stamp.weekday())
            probabilities = {
                **row["comparisons"],
                **{name: item["probabilities"] for name, item in row["predictions"].items()},
                **{
                    f"{name}/{stage}": item
                    for name, stages in row["stages"].items()
                    for stage, item in stages.items()
                },
            }
            marks = {
                pool: {
                    name: _measure(p[pool], pool, actual)
                    for name, p in probabilities.items()
                    if p and p.get(pool) is not None
                }
                for pool, actual in actual_buckets(row).items()
            }
            scored.append(
                (week, row["league"], row["form_scope"], bool(row["level_change"]), marks)
            )
    return scored


def _metrics(scores):
    n = len(scores)
    if not n:
        return dict(n=0, log_loss=None, top_accuracy=None)
    return dict(
        n=n,
        log_loss=fsum(loss for loss, _ in scores) / n,
        top_accuracy=sum(hit for _, hit in scores) / n,
    )


def _comparison(observations, left, right, *, intervals):
    paired = [
        (week, {"model": scores[left], "reference": scores[right]})
        for week, scores in observations
        if left in scores and right in scores
    ]
    pair = _paired(paired, "reference", intervals=intervals)
    pair["left"] = _metrics([scores["model"] for _, scores in paired])
    pair["right"] = _metrics([scores["reference"] for _, scores in paired])
    return pair


def _markets(scored, selected, references, *, intervals):
    result = {}
    for pool in BUCKETS:
        observations = [(week, marks[pool]) for week, _, _, _, marks in scored if pool in marks]
        result[pool] = dict(
            eligible=len(observations),
            models={
                name: _metrics([scores[name] for _, scores in observations if name in scores])
                for name in (selected, *references)
            },
            paired={
                name: _comparison(observations, selected, name, intervals=intervals)
                for name in references
            },
            missing_comparison={
                name: sum(selected in scores and name not in scores for _, scores in observations)
                for name in references
            },
        )
    return result


def _gates(markets, audit, *, fixture):
    checks = {}
    for name in (ABSENCE_VERSION, "blind"):
        for pool, result in markets.items():
            comparison = result["paired"][name]
            upper = comparison["interval"][1] if comparison["interval"] is not None else None
            threshold = 0.003 if name == ABSENCE_VERSION and pool in ("ttg", "hafu") else 0
            within = upper is not None and (upper <= threshold if threshold else upper < 0)
            checks[f"{name}/{pool}"] = dict(
                passed=within,
                threshold=threshold,
                strict=not threshold,
                n=comparison["n"],
                interval_upper=upper,
            )
    checks["leakage"] = dict(
        **audit,
        passed=(
            audit["checked"] >= AUDIT_SIZE
            and audit["identical"]
            and audit["outcome_identical"]
            and audit["conditional_schedule_safe"]
            and audit["used_after_cutoff"] == 0
        ),
    )
    return dict(
        checks=checks, passed=not fixture and all(cell["passed"] for cell in checks.values())
    )


def summarize(path, *, primary, audit, fixture):
    scored = _score_rows(path)
    groups = defaultdict(list, league=[], nonleague=[], level_change=[])
    leagues = defaultdict(list)
    for item in scored:
        _, league, scope, level_change, _ = item
        groups[scope].append(item)
        leagues[league].append(item)
        if level_change:
            groups["level_change"].append(item)
    full = {}
    for variant in VARIANTS:
        full[variant] = dict(
            markets=_markets(scored, variant, COMPARATORS, intervals=True),
            by_scope={
                name: dict(
                    n=len(rows), markets=_markets(rows, variant, COMPARATORS, intervals=False)
                )
                for name, rows in groups.items()
            },
            by_league={
                name: dict(
                    n=len(rows), markets=_markets(rows, variant, COMPARATORS, intervals=False)
                )
                for name, rows in sorted(leagues.items())
            },
            motivation=[
                _markets(
                    scored,
                    f"{variant}/{stage}",
                    (f"{variant}/{stage - 1}",) if stage else (ABSENCE_VERSION,),
                    intervals=False,
                )
                for stage in range(len(STAGES))
            ],
        )
    secondary = next(name for name in VARIANTS if name != primary)
    decision = _gates(full[primary]["markets"], audit, fixture=fixture)
    return dict(
        n=len(scored),
        coverage=dict(
            scope={name: len(items) for name, items in groups.items()}, leagues=len(leagues)
        ),
        eligible={pool: sum(pool in row[-1] for row in scored) for pool in BUCKETS},
        bootstrap=dict(BOOTSTRAP),
        variants=full,
        main=primary,
        candidate_comparison=_markets(scored, secondary, (primary,), intervals=True),
        **decision,
    )


def _value(number):
    return "—" if number is None else f"{number:.6f}"


def _delta(pair):
    return f"{_value(pair['difference'])}（配对 {pair['n']} 场）"


def render(summary, manifest):
    main = summary["main"]
    lines = ["# T157 同级别近况与战意轮换回放", ""]
    for pool, label in MARKET_NAMES.items():
        pair = summary["variants"][main]["markets"][pool]["paired"][ABSENCE_VERSION]
        interval = pair["interval"]
        improved = interval is not None and interval[1] < 0 and not manifest["fixture"]
        added = "同场 Log Loss 下降" if improved else "尚未证实比现行模型更准，同场 Log Loss 差为"
        number = -pair["difference"] if improved else pair["difference"]
        lines.append(f"- {label} {added} {_value(number)}，配对 {pair['n']} 场。")
    result = "合成样本验收" if manifest["fixture"] else "过关" if summary["passed"] else "未过关"
    boot = summary["bootstrap"]
    lines.extend(
        (
            "",
            f"选参先定主候选 `{main}`。留出结果为{result}。",
            f"选参文件 SHA256 `{manifest['selection_sha256']}`。各玩法以较低的 Log Loss 为佳。",
            "适用赛果按同场编号配对。"
            f"按开球的 UTC 周整块重抽样 {boot['replicates']} 次，种子 {boot['seed']}。",
            "赔率为 T142 的最后完整赛前报价去抽水，只作独立对照。",
            "",
            "## 四个玩法的同场对照",
            "",
            "| 候选 | 玩法 | 对照 | 场数 | 候选 Log Loss | 对照 Log Loss | "
            "首选命中率（候选 / 对照） | 差 | 95% 区间 |",
            "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- |",
        )
    )
    for variant, table in summary["variants"].items():
        for pool, scores in table["markets"].items():
            for name, pair in scores["paired"].items():
                left, right = pair["left"], pair["right"]
                low_high = pair["interval"]
                interval = (
                    "—" if low_high is None else f"[{_value(low_high[0])}, {_value(low_high[1])}]"
                )
                hit = "/".join(_value(side["top_accuracy"]) for side in (left, right))
                lines.append(
                    f"| {variant} | {MARKET_NAMES[pool]} | {COMPARATOR_NAMES[name]} | "
                    f"{pair['n']} | {_value(left['log_loss'])} | {_value(right['log_loss'])} | "
                    f"{hit} | {_value(pair['difference'])} | {interval} |"
                )
    lines.extend(("", "## 过关条件", ""))
    for key, item in summary["checks"].items():
        passed = "通过" if item["passed"] else "未通过"
        if key == "leakage":
            n = item["checked"]
            truncation = len(item["truncation_mismatches"])
            outcome = len(item["outcome_mismatches"])
            conditional = "通过" if item["conditional_schedule_safe"] else "未通过"
            lines.append(
                f"- 截点抽查 {n} 场，删除截点后材料重算差异 {truncation} 场。"
                f"改赛果后的输入差异 {outcome} 场。"
                f"条件赛程用例{conditional}，超时输入 {item['used_after_cutoff']} 行。{passed}。"
            )
            continue
        ref, pool = key.split("/")
        op = "小于" if item["strict"] else "不大于"
        lines.append(
            f"- 对{COMPARATOR_NAMES[ref]}的{MARKET_NAMES[pool]}，区间上界须{op} "
            f"{item['threshold']}。实得 {_value(item['interval_upper'])}，"
            f"配对 {item['n']} 场。{passed}。"
        )
    lines.extend(("", "## 分组和战意轮换档位", ""))
    headings = "|".join(MARKET_NAMES.values())
    for variant, table in summary["variants"].items():
        lines.extend(
            (
                f"### {variant}",
                "",
                f"| 范围 | 目标赛事场数 | {headings} |",
                "| --- | ---: | --- | --- | --- | --- |",
            )
        )
        scopes = {"league": "联赛", "nonleague": "欧战、杯赛、国家队等", "level_change": "升降级"}
        entries = [(scopes[name], group) for name, group in table["by_scope"].items()]
        entries.extend(table["by_league"].items())
        for name, group in entries:
            cells = " | ".join(
                _delta(group["markets"][pool]["paired"][ABSENCE_VERSION]) for pool in MARKET_NAMES
            )
            lines.append(f"| {name} | {group['n']} | {cells} |")
        lines.extend(
            (
                "",
                "分组是候选减正式模型。第一档减正式模型，以后各档减上一档。各档沿用该候选冻住的收缩和对手修正选项。",
                "",
                f"| 档位 | {headings} |",
                "| --- | --- | --- | --- | --- |",
            )
        )
        for name, stage in zip(STAGES, table["motivation"], strict=True):
            cells = " | ".join(
                _delta(next(iter(stage[pool]["paired"].values()))) for pool in MARKET_NAMES
            )
            lines.append(f"| {name} | {cells} |")
        lines.append("")
    secondary = next(name for name in VARIANTS if name != main)
    cells = "、".join(
        f"{label} {_delta(summary['candidate_comparison'][pool]['paired'][main])}"
        for pool, label in MARKET_NAMES.items()
    )
    lines.extend(
        (f"另一个候选 `{secondary}` 相对主候选的留出差值为{cells}。主候选由选参窗固定。", "")
    )
    return "\n".join(lines)


def _clock_limits(selection_start, selection_end, holdout_start, as_of, *, fixture):
    start, choice_end, boundary, end = map(
        utc, (selection_start, selection_end, holdout_start, as_of)
    )
    if not start < choice_end <= boundary < end:
        raise ValueError("T157 选参窗和留出窗须非空、按顺序且不重叠")
    local_end = end.tz_convert(SHANGHAI)
    last_day = (local_end - timedelta(days=1)).date()
    if not fixture and (
        start != utc(SELECTION_START)
        or choice_end != utc(HOLDOUT_START)
        or boundary != choice_end
        or local_end != local_end.normalize()
        or last_day.weekday() != 0
    ):
        raise ValueError("T157 须沿用 T142 固定窗口，留出末日为北京周一（截点为随后周二零时）")
    return start, choice_end, boundary, end, last_day


def _snapshot_inputs(database):
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("须使用完整的静态 SQLite 数据库副本")
    return dict(database_sha256=_digest(database), archive_sha256=_archive_hashes(database.parent))


def run(
    database,
    out,
    *,
    as_of,
    selection_start=SELECTION_START,
    selection_end=HOLDOUT_START,
    holdout_start=HOLDOUT_START,
    fixture=False,
):
    """Keep both candidates on identical cutoffs and make selection immutable before holdout."""
    from zucai.predict.goal_pricing.awarded_results import PATH as AWARDED_PATH
    from zucai.predict.goal_pricing.known_schedule import (
        MotivationSchedule,
        conditional_schedule_audit,
        read_schedule_rounds,
    )
    from zucai.predict.goal_pricing.league_standings import (
        ADJUSTMENTS_PATH,
        ZONES_PATH,
        read_league_zones,
    )

    start, choice_end, boundary, end, last_day = _clock_limits(
        selection_start, selection_end, holdout_start, as_of, fixture=fixture
    )
    if not fixture and not hasattr(availability, "restore_fd_counterpart_availability"):
        raise ValueError("T157 完整回放须使用 T126 的赛果可知时间")
    database = Path(database).resolve(strict=True)
    out = Path(out).resolve()
    if out.exists():
        raise FileExistsError("回放输出目录已存在，禁止覆盖")
    source = _snapshot_inputs(database)
    if not fixture and set(source["archive_sha256"]) != set(ARCHIVE_FILES):
        raise ValueError("T157 完整回放须使用已保存的伤停采集回执和技术分片清单")
    zones_sha = _digest(ZONES_PATH)
    adjustments_sha = _digest(ADJUSTMENTS_PATH)
    awarded_sha = _digest(AWARDED_PATH)
    baseline = _fixed_parameters(BASELINE_FILE)
    zones = read_league_zones()
    corpus = load_corpus(database, with_absences=True)
    folds = _folds(corpus.matches(start, choice_end))
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            schedule = MotivationSchedule(corpus._fixtures, zones, read_schedule_rounds(session))
        worker = Replay(corpus, schedule, zones)
        losses = worker.losses(folds)
        configs, primary = selection(losses)
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="goal-pricing-t157-", dir=out.parent) as temporary:
            stage = Path(temporary) / "complete"
            stage.mkdir()
            frozen = stage / "selection.json"
            frozen.write_bytes(
                _json(
                    dict(
                        selection_start_utc=start.isoformat(),
                        selection_end_utc=choice_end.isoformat(),
                        matches=sum(len(batch) for _, batch in folds),
                        folds=len(folds),
                        baseline=baseline,
                        scored_market="crs",
                        tolerance=TOLERANCE,
                        trials=[dict(config=asdict(t), log_loss=losses[t]) for t in trials()],
                        selected={name: asdict(config) for name, config in configs.items()},
                        primary=primary,
                    )
                )
            )
            selection_sha = _digest(frozen)
            (stage / "selection.sha256").write_text(
                f"{selection_sha}  selection.json\n", encoding="utf-8", newline="\n"
            )
            LOG.info("T157 选参已冻结，SHA256 %s，主候选 %s，开始留出", selection_sha, primary)
            holdout = _folds(corpus.matches(boundary, end))
            if not holdout:
                raise ValueError("T157 留出窗没有可用的已知赛果")
            predictions_file = stage / "predictions.jsonl"
            with Session(engine) as session:
                audit = worker.holdout(holdout, configs, predictions_file, Comparisons(session))
            audit["conditional_schedule_safe"] = conditional_schedule_audit()
            summary = summarize(predictions_file, primary=primary, audit=audit, fixture=fixture)
            manifest = dict(
                **source,
                fixture=fixture,
                model_name=MODEL_NAME,
                model_versions=[*VARIANTS, ABSENCE_VERSION],
                bet_allowed=False,
                status="合成样本验收" if fixture else STATUS,
                reference_model=ABSENCE_VERSION,
                selection_sha256=selection_sha,
                league_zones_sha256=zones_sha,
                league_adjustments_sha256=adjustments_sha,
                awarded_results_sha256=awarded_sha,
                holdout_start_utc=boundary.isoformat(),
                as_of_utc=end.isoformat(),
                last_beijing_day=last_day.isoformat(),
                holdout_rows=summary["n"],
                market="T142 最后完整开球前报价去抽水。仅用于留出对照。",
                target_absences="三模型共用严格早于 UTC 周截点的真实赛前名单",
                schedule="赛果按可知时间裁剪。截点时已确定的未来赛程可保留。",
            )
            (stage / "manifest.json").write_bytes(_json(manifest))
            (stage / "summary.json").write_bytes(_json(summary))
            (stage / "report.md").write_text(
                render(summary, manifest), encoding="utf-8", newline="\n"
            )
            (stage / "SHA256SUMS").write_text(
                "".join(f"{_digest(path)}  {path.name}\n" for path in sorted(stage.iterdir())),
                encoding="utf-8",
                newline="\n",
            )
            if _digest(frozen) != selection_sha:
                raise ValueError("留出评估期间 T157 选参文件发生变化")
            if (
                _snapshot_inputs(database) != source
                or _digest(ZONES_PATH) != zones_sha
                or _digest(ADJUSTMENTS_PATH) != adjustments_sha
                or _digest(AWARDED_PATH) != awarded_sha
            ):
                raise ValueError("T157 离线回放期间的输入发生变化")
            stage.rename(out)
    finally:
        engine.dispose()
    return summary
