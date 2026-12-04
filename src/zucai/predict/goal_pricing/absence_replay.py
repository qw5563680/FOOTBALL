"""Compare counts of confirmed absences on the frozen T142 offline windows."""

import argparse
import json
import logging
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from math import expm1, fsum, isfinite, log
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from zucai.injuries_storage import AUDIT_NAME
from zucai.predict import availability
from zucai.predict.base import utc
from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION
from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, _paired, actual_buckets
from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
from zucai.predict.goal_pricing.model import ABSENCE_ALPHAS, Parameters, fit_earned_goals, fit_pair
from zucai.predict.goal_pricing.replay import (
    AUDIT_SEED,
    AUDIT_SIZE,
    HOLDOUT_START,
    SELECTION_START,
    _digest,
    _folds,
    _json,
)
from zucai.predict.goal_pricing.selection import TOLERANCE

LOG = logging.getLogger(__name__)
ABSENCE_VERSION = "t148-v1"
BASELINE = Parameters(
    half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0
)
ACTUAL_FIELDS = ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
SIDES = ("home", "away")
EUROPE = {"欧冠": "欧冠", "欧罗巴": "欧联"}
SCOPES = ("all", "listed", "strict")
ARCHIVE_FILES = ("state/stats_rows_manifest.json", f"state/audit/{AUDIT_NAME}")


def _listed(target):
    return any(target.get(f"{side}_absence", {}).get("listed", False) for side in SIDES)


def _counts(target):
    return tuple(target.get(f"{side}_absence", {}).get("missing_n") for side in SIDES)


def _losses(prediction, realized):
    return {
        pool: -log(max(1e-15, probabilities[outcome]))
        for pool, outcome in realized.items()
        if (probabilities := prediction["probabilities"].get(pool)) is not None
    }


def select_alpha(folds, replay):
    totals = {alpha: defaultdict(float) for alpha in ABSENCE_ALPHAS}
    counts = defaultdict(int)
    for fold_number, (cutoff, fixtures) in enumerate(folds, start=1):
        rows, targets, earned = replay.prepared(cutoff, fixtures)
        targets = replay.corpus.target_absences(cutoff, targets, absence_mode="historical")
        _, candidates = fit_pair(
            rows, cutoff, BASELINE, absence_alphas=ABSENCE_ALPHAS, earned=earned
        )
        for fixture, target in zip(fixtures, targets, strict=True):
            realized = actual_buckets(fixture)
            losses = {
                alpha: _losses(candidates[alpha].predict(target), realized)
                for alpha in ABSENCE_ALPHAS
            }
            available = losses[ABSENCE_ALPHAS[0]].keys()
            if any(scores.keys() != available for scores in losses.values()):
                raise ValueError("正则候选须按玩法在完全相同的比赛上选参")
            for pool in available:
                counts[pool] += 1
                for alpha, scores in losses.items():
                    totals[alpha][pool] += scores[pool]
        LOG.info("T148 选参已完成 %d/%d 周折", fold_number, len(folds))
    if any(not counts[pool] for pool in BUCKETS):
        raise ValueError("四个玩法的选参窗口都须有可用赛果与预测")
    trials = []
    for alpha in ABSENCE_ALPHAS:
        markets = {pool: totals[alpha][pool] / counts[pool] for pool in BUCKETS}
        loss = fsum(markets.values()) / len(BUCKETS)
        if not isfinite(loss):
            raise ValueError("正则候选须有有限损失")
        trials.append(dict(alpha=alpha, markets=markets, log_loss=loss))
    best = min(trial["log_loss"] for trial in trials)
    winner = min(
        (trial for trial in trials if trial["log_loss"] - best < TOLERANCE),
        key=lambda trial: (abs(trial["alpha"] - 1.0), trial["log_loss"]),
    )
    for trial in trials:
        trial["selected"] = trial is winner
    return winner["alpha"], trials, dict(counts)


def _score(week, baseline, candidate, realized):
    left = _losses(baseline, realized)
    right = _losses(candidate, realized)
    return week, {
        pool: {"model": (right[pool],), "baseline": (left[pool],)}
        for pool in left.keys() & right.keys()
    }


def _summary(scores, *, intervals):
    markets = {}
    for pool in BUCKETS:
        observations = [(week, row[pool]) for week, row in scores if pool in row]
        pair = _paired(observations, "baseline", intervals=intervals)
        for name in ("baseline", "model"):
            losses = [row[name][0] for _, row in observations]
            pair[f"{name}_log_loss"] = fsum(losses) / len(losses) if losses else None
        markets[pool] = pair
    return dict(n=len(scores), markets=markets)


def summarize_predictions(path):
    """Score archived predictions using the kickoff week, including season-boundary folds."""
    groups = {group: [] for group in SCOPES}
    leagues = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["match_id"]
            if key in seen:
                raise ValueError(f"留出窗口比赛重复：{key}")
            seen.add(key)
            kickoff = utc(row["kickoff_utc"]).date()
            week = kickoff - timedelta(days=kickoff.weekday())
            realized = actual_buckets(row)
            league = row["league"]
            base = row["predictions"][MODEL_VERSION]
            candidate = row["predictions"][ABSENCE_VERSION]
            score = _score(week, base, candidate, realized)
            groups["all"].append(score)
            leagues.setdefault(league, [])
            if any(evidence.get("listed") for evidence in row["absences"]["historical"].values()):
                groups["listed"].append(score)
                leagues[league].append(score)
            if (strict := row["strict_prediction"]) is not None:
                groups["strict"].append(_score(week, base, strict, realized))
    for league in EUROPE:
        leagues.setdefault(league, [])
    return {
        "groups": {name: _summary(scores, intervals=True) for name, scores in groups.items()},
        "leagues": {
            name: _summary(scores, intervals=False) for name, scores in sorted(leagues.items())
        },
    }


def _prediction(fixture, target, base, candidate, strict, strict_prediction, cutoff):
    return dict(
        match_id=fixture["match_id"],
        league=fixture["league"],
        kickoff_utc=fixture["kickoff_utc"].isoformat(),
        cutoff_utc=cutoff.isoformat(),
        actual={field: fixture.get(field) for field in ACTUAL_FIELDS},
        member_ids=fixture.get("member_ids", (fixture["match_id"],)),
        home=target.get("home"),
        away=target.get("away"),
        model_name=MODEL_NAME,
        status="实验未验证",
        bet_allowed=False,
        model_versions=[MODEL_VERSION, ABSENCE_VERSION],
        predictions={MODEL_VERSION: base, ABSENCE_VERSION: candidate},
        absences={
            group: {
                side: {
                    field: value.isoformat() if hasattr(value, "isoformat") else value
                    for field, value in evidence.get(f"{side}_absence", {}).items()
                }
                for side in SIDES
            }
            for group, evidence in (("historical", target), ("strict", strict))
        },
        strict_prediction=strict_prediction,
    )


class AbsenceReplay:
    def __init__(self, corpus):
        self.corpus = corpus
        self.earned = {}
        self.used_after_cutoff = 0

    def prepared(self, cutoff, fixtures):
        rows = self.corpus.view(cutoff)
        self.used_after_cutoff += future_rows_used(rows, cutoff)
        targets = self.corpus.targets(cutoff, fixtures, history=rows)
        monthly = cutoff.normalize().replace(day=1)
        if monthly not in self.earned:
            monthly_rows = self.corpus.view(monthly, with_schedule=False)
            self.used_after_cutoff += future_rows_used(monthly_rows, monthly)
            self.earned[monthly] = fit_earned_goals(monthly_rows, cutoff=monthly)
        return rows, targets, self.earned[monthly]

    def _audit_week(self, cutoff, batch, targets, historical, checked, candidate, alpha, audit):
        independent = AbsenceReplay(self.corpus.truncated(cutoff))
        rows, rebuilt, earned = independent.prepared(cutoff, [batch[i] for i in checked])
        _, models = fit_pair(rows, cutoff, BASELINE, absence_alphas=(alpha,), earned=earned)
        rebuilt_historical = [
            dict(
                target,
                **{f"{side}_absence": historical[index][f"{side}_absence"] for side in SIDES},
            )
            for index, target in zip(checked, rebuilt, strict=True)
        ]
        cutoff_targets = self.corpus.target_absences(
            cutoff, [targets[i] for i in checked], absence_mode="cutoff"
        )
        rebuilt_cutoff = independent.corpus.target_absences(cutoff, rebuilt, absence_mode="cutoff")
        self.used_after_cutoff += independent.used_after_cutoff
        for index, frozen, present, cropped in zip(
            checked, rebuilt_historical, cutoff_targets, rebuilt_cutoff, strict=True
        ):
            key = batch[index]["match_id"]
            audit["sample"].append(key)
            if _json(candidate.predict(historical[index])) != _json(
                models[alpha].predict(frozen)
            ) or _json(candidate.predict(present)) != _json(models[alpha].predict(cropped)):
                audit["mismatches"].append(key)

    def holdout(self, folds, alpha, predictions_file):
        n = sum(len(fixtures) for _, fixtures in folds)
        rng = np.random.default_rng(AUDIT_SEED)
        sampled = set(rng.choice(n, size=min(AUDIT_SIZE, n), replace=False))
        audit = dict(sample=[], mismatches=[])
        weekly = {}
        example = None
        offset = 0
        with predictions_file.open("wb") as stream:
            for cutoff, batch in folds:
                rows, targets, earned = self.prepared(cutoff, batch)
                historical = self.corpus.target_absences(cutoff, targets, absence_mode="historical")
                strict = self.corpus.target_absences(cutoff, targets, absence_mode="strict")
                baseline, candidates = fit_pair(
                    rows, cutoff, BASELINE, absence_alphas=(alpha,), earned=earned
                )
                candidate = candidates[alpha]
                diagnostics = candidate.absence_diagnostics
                weekly[cutoff.isoformat()] = {
                    **diagnostics,
                    "goal_rate_change_pct": _goal_rate_change(candidate, diagnostics),
                }
                checked = [i for i in range(len(batch)) if offset + i in sampled]
                if checked:
                    self._audit_week(
                        cutoff, batch, targets, historical, checked, candidate, alpha, audit
                    )
                for fixture, target, strict_target in zip(batch, historical, strict, strict=True):
                    base = baseline.predict(target)
                    new = candidate.predict(target)
                    if example is None and _listed(target):
                        example = _example(candidate, target)
                    strict_prediction = None
                    if _listed(strict_target):
                        strict_prediction = (
                            new
                            if _counts(target) == _counts(strict_target)
                            else candidate.predict(strict_target)
                        )
                    stream.write(
                        _json(
                            _prediction(
                                fixture, target, base, new, strict_target, strict_prediction, cutoff
                            )
                        )
                    )
                offset += len(batch)
                LOG.info("T148 留出 %s，已评分 %d/%d 场", cutoff.isoformat(), offset, n)
        audit.update(
            checked=len(audit["sample"]),
            identical=not audit["mismatches"],
            used_after_cutoff=self.used_after_cutoff,
        )
        return dict(
            **summarize_predictions(predictions_file),
            audit=audit,
            weekly=weekly,
            example=example,
            bootstrap=BOOTSTRAP,
        )


def _goal_rate_change(candidate, diagnostics):
    return {
        side: 100 * expm1(candidate.dispersion * coefficient)
        for side, coefficient in diagnostics["log_change_per_player"].items()
    }


def _example(candidate, target):
    """Change only a centered missing count by one at one actual holdout fixture."""
    diagnostics = candidate.absence_diagnostics
    mean = diagnostics["mean_missing_n"]["own"]
    if mean is None:
        return None
    count = min(round(mean), 9)
    counts = {f"{side}_absence": {"listed": True, "missing_n": count} for side in SIDES}
    neutral = {**target, **counts}
    extra = {**neutral, "home_absence": {"listed": True, "missing_n": count + 1}}
    first, second = candidate.predict(neutral), candidate.predict(extra)
    rates = _goal_rate_change(candidate, diagnostics)
    return dict(
        match_id=target["match_id"],
        league=target["league"],
        home=target.get("home"),
        away=target.get("away"),
        average_absence=mean,
        count_before=count,
        count_after=count + 1,
        home_win_before=first["probabilities"]["had"]["h"],
        home_win_after=second["probabilities"]["had"]["h"],
        home_win_pp=100
        * (second["probabilities"]["had"]["h"] - first["probabilities"]["had"]["h"]),
        own_expected_goals_pct=rates["own"],
        opponent_expected_goals_pct=rates["opponent"],
    )


def _decision(summary, *, fixture):
    if fixture:
        return None
    audit = summary["audit"]
    if not audit["identical"] or audit["used_after_cutoff"] or audit["checked"] < AUDIT_SIZE:
        raise ValueError("正式回放的截点抽查不通过")
    intervals = [item["interval"] for item in summary["groups"]["listed"]["markets"].values()]
    if any(interval is None for interval in intervals):
        raise ValueError("已列名单组的四个玩法均须有足够赛果计算区间")
    return "不带" if any(interval[0] > 0 for interval in intervals) else "带上"


def _archive_hashes(root):
    return {name: _digest(path) for name in ARCHIVE_FILES if (path := root / name).is_file()}


def run(
    database,
    out,
    *,
    as_of,
    selection_start=SELECTION_START,
    holdout_start=HOLDOUT_START,
    fixture=False,
):
    """Freeze the selected alpha and its digest before evaluating a single holdout."""
    start, boundary, end = map(utc, (selection_start, holdout_start, as_of))
    if not start < boundary < end:
        raise ValueError("选参窗和留出窗须非空、按时间顺序且互不重叠")
    if not fixture:
        if not hasattr(availability, "restore_fd_counterpart_availability"):
            raise ValueError("正式回放须使用 T126 的赛果可知时间")
        if (start, boundary) != (utc(SELECTION_START), utc(HOLDOUT_START)):
            raise ValueError("正式回放须使用 T142 固定选参窗和留出窗")
    database = Path(database).resolve(strict=True)
    out = Path(out).resolve()
    if out.exists():
        raise FileExistsError("回放输出目录已存在，禁止覆盖")
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("须使用完整的静态 SQLite 数据库副本")
    source_sha = _digest(database)
    archive_sha = _archive_hashes(database.parent)
    if not fixture and set(archive_sha) != set(ARCHIVE_FILES):
        raise ValueError("正式回放须使用已保存的伤停采集回执和分片清单")
    LOG.info("T148 读取静态 SQLite 副本，SHA256 %s", source_sha)
    corpus = load_corpus(database, with_absences=True)
    replay = AbsenceReplay(corpus)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="goal-pricing-absence-", dir=out.parent) as temp:
        stage = Path(temp) / "complete"
        stage.mkdir()
        selection_file = stage / "selection.json"
        folds = _folds(corpus.matches(start, boundary))
        alpha, trials, counts = select_alpha(folds, replay)
        selection_file.write_bytes(
            _json(
                dict(
                    start_utc=start.isoformat(),
                    end_utc=boundary.isoformat(),
                    n=sum(len(rows) for _, rows in folds),
                    market_counts=counts,
                    objective="mean_of_four_paired_market_mean_log_losses",
                    tolerance=TOLERANCE,
                    parameters=replace(BASELINE, absence_alpha=alpha).as_dict(),
                    trials=trials,
                )
            )
        )
        selection_sha = _digest(selection_file)
        (stage / "selection.sha256").write_text(
            f"{selection_sha}  selection.json\n", encoding="utf-8", newline="\n"
        )
        LOG.info("T148 选参已冻结，正则=%s，SHA256 %s，开始留出", alpha, selection_sha)
        holdout = _folds(corpus.matches(boundary, end))
        if not holdout:
            raise ValueError("留出窗口没有可用的已知赛果")
        summary = replay.holdout(holdout, alpha, stage / "predictions.jsonl")
        if _digest(database) != source_sha or (wal.exists() and wal.stat().st_size):
            raise ValueError("回放期间 SQLite 副本发生变化")
        if _archive_hashes(database.parent) != archive_sha:
            raise ValueError("回放期间伤停采集回执或分片清单发生变化")
        if _digest(selection_file) != selection_sha:
            raise ValueError("留出评估期间选参文件发生变化")
        summary["decision"] = _decision(summary, fixture=fixture)
        summary["alpha"] = alpha
        (stage / "summary.json").write_bytes(_json(summary))
        manifest = dict(
            model_name=MODEL_NAME,
            model_versions=[MODEL_VERSION, ABSENCE_VERSION],
            status="合成样本验收" if fixture else "实验未验证",
            bet_allowed=False,
            database_sha256=source_sha,
            archive_sha256=archive_sha,
            selection_sha256=selection_sha,
            holdout_start_utc=boundary.isoformat(),
            as_of_utc=end.isoformat(),
            holdout_rows=summary["groups"]["all"]["n"],
            future_removal="independent corpus truncation, including effective absence clock",
        )
        (stage / "manifest.json").write_bytes(_json(manifest))
        from zucai.predict.goal_pricing.absence_report import render

        (stage / "report.md").write_text(render(summary, manifest), encoding="utf-8", newline="\n")
        (stage / "SHA256SUMS").write_text(
            "".join(f"{_digest(path)}  {path.name}\n" for path in sorted(stage.iterdir())),
            encoding="utf-8",
            newline="\n",
        )
        stage.rename(out)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--selection-start", default=SELECTION_START)
    parser.add_argument("--holdout-start", default=HOLDOUT_START)
    parser.add_argument("--fixture", action="store_true", help="只验证小型离线夹具，产出标记为合成")
    logging.basicConfig(level=logging.INFO)
    args = vars(parser.parse_args())
    run(args.pop("db"), args.pop("out"), **args)


if __name__ == "__main__":
    main()
