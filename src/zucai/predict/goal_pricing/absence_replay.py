"""Compare counts of confirmed absences on the frozen T142 offline windows."""

import argparse
import json
import logging
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import asdict
from datetime import timedelta
from math import expm1, fsum, log
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from zucai.injuries_storage import AUDIT_NAME
from zucai.predict import availability
from zucai.predict.base import utc
from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION
from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, _paired, actual_buckets
from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
from zucai.predict.goal_pricing.model import Parameters, fit_earned_goals, fit_pair
from zucai.predict.goal_pricing.replay import (
    AUDIT_SEED,
    AUDIT_SIZE,
    HOLDOUT_START,
    _digest,
    _folds,
    _json,
)

LOG = logging.getLogger(__name__)
ABSENCE_VERSION = "t148-v1"
BASELINE = Parameters(
    half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0
)
ACTUAL_FIELDS = ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
SIDES = ("home", "away")
EUROPE = {"欧冠": "欧冠", "欧罗巴": "欧联"}
STRICT_LABEL = "严格赛前名单"
REFERENCE_LABEL = "参考，偏乐观"
MIN_STRICT_WEEKS = 12
BASELINE_FILE = Path(__file__).resolve().parents[4] / "data/model/goal_pricing.json"
ARCHIVE_FILES = ("state/stats_rows_manifest.json", f"state/audit/{AUDIT_NAME}")


def _listed(target):
    return any(target.get(f"{side}_absence", {}).get("listed", False) for side in SIDES)


def _losses(prediction, realized):
    return {
        pool: -log(max(1e-15, probabilities[outcome]))
        for pool, outcome in realized.items()
        if (probabilities := prediction["probabilities"].get(pool)) is not None
    }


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
    return dict(n=len(scores), utc_weeks=len({week for week, _ in scores}), markets=markets)


def _score_predictions(path, *, reference=False):
    all_scores = []
    listed_scores = []
    leagues = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["match_id"]
            if key in seen:
                raise ValueError(f"留出窗口比赛重复：{key}")
            seen.add(key)
            cutoff = utc(row["kickoff_utc"])
            scope = REFERENCE_LABEL if reference else STRICT_LABEL
            if row["roster_scope"] != scope:
                raise ValueError(f"{key} 的名单口径与评分文件不一致")
            evidence = row["absences"].values()
            if not reference and any(
                cell.get("listed")
                and (
                    cell.get("source") != "captured"
                    or not cell.get("captured_utc")
                    or utc(cell["captured_utc"]) >= cutoff
                )
                for cell in evidence
            ):
                raise ValueError(f"{key} 的严格名单缺少开球前的采集证明")
            kickoff = cutoff.date()
            week = kickoff - timedelta(days=kickoff.weekday())
            realized = actual_buckets(row)
            league = row["league"]
            base = row["predictions"][MODEL_VERSION]
            candidate = row["predictions"][ABSENCE_VERSION]
            score = _score(week, base, candidate, realized)
            all_scores.append(score)
            leagues.setdefault(league, [])
            if any(cell.get("listed") for cell in evidence):
                listed_scores.append(score)
                leagues[league].append(score)
            elif reference:
                raise ValueError("参考表只保存至少一侧有名单的比赛")
    return all_scores, listed_scores, leagues


def summarize_predictions(path, reference_path=None):
    """Score strict predictions and the optional reference as independent tables."""
    all_scores, strict, leagues = _score_predictions(path)
    groups = {
        name: _summary(scores, intervals=True)
        for name, scores in (("all", all_scores), ("strict", strict))
    }
    groups["strict"]["weeks_warning"] = (
        "周数不够，区间不可靠" if groups["strict"]["utc_weeks"] < MIN_STRICT_WEEKS else None
    )
    reference_leagues = None
    if reference_path is not None:
        _, listed, reference_leagues = _score_predictions(reference_path, reference=True)
        groups["reference"] = dict(_summary(listed, intervals=True), label=REFERENCE_LABEL)
    league_names = set(leagues) | set(EUROPE)
    if reference_leagues is not None:
        league_names.update(reference_leagues)
    league_scores = {}
    for league in sorted(league_names):
        league_scores[league] = {"strict": _summary(leagues.get(league, ()), intervals=False)}
        if reference_leagues is not None:
            league_scores[league]["reference"] = dict(
                _summary(reference_leagues.get(league, ()), intervals=False),
                label=REFERENCE_LABEL,
            )
    return {"groups": groups, "leagues": league_scores}


def _absence_evidence(target):
    return {
        side: {
            field: value.isoformat() if hasattr(value, "isoformat") else value
            for field, value in target.get(f"{side}_absence", {}).items()
        }
        for side in SIDES
    }


def _prediction(fixture, target, base, candidate, cutoff, *, reference=False):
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
        absences=_absence_evidence(target),
        roster_scope=REFERENCE_LABEL if reference else STRICT_LABEL,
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

    def _audit_week(self, cutoff, batch, strict_targets, checked, candidate, audit):
        independent = AbsenceReplay(self.corpus.truncated(cutoff))
        rows, rebuilt, earned = independent.prepared(cutoff, [batch[i] for i in checked])
        _, independent_model = fit_pair(rows, cutoff, BASELINE, earned=earned)
        self.used_after_cutoff += independent.used_after_cutoff
        for index, target in zip(checked, rebuilt, strict=True):
            key = batch[index]["match_id"]
            kickoff = target["kickoff_utc"]
            cropped = self.corpus.truncated_absence_receipts(kickoff)
            (independent_target,) = cropped.target_absences(kickoff, [target])
            strict = strict_targets[index]
            audit["sample"].append(key)
            audit["listed_checked"] += _listed(strict)
            if _absence_evidence(strict) != _absence_evidence(independent_target) or _json(
                candidate.predict(strict)
            ) != _json(independent_model.predict(independent_target)):
                audit["mismatches"].append(key)

    def holdout(self, folds, predictions_file, *, reference_file=None):
        n = sum(len(fixtures) for _, fixtures in folds)
        rng = np.random.default_rng(AUDIT_SEED)
        sampled = set(rng.choice(n, size=min(AUDIT_SIZE, n), replace=False))
        audit = dict(sample=[], mismatches=[], listed_checked=0)
        weekly = {}
        example = None
        offset = 0
        reference_context = (
            reference_file.open("wb") if reference_file is not None else nullcontext()
        )
        with predictions_file.open("wb") as stream, reference_context as reference_stream:
            for cutoff, batch in folds:
                rows, targets, earned = self.prepared(cutoff, batch)
                strict = self.corpus.target_absences(cutoff, targets)
                reference = (
                    self.corpus.optimistic_reference_absences(cutoff, targets)
                    if reference_stream is not None
                    else ()
                )
                baseline, candidate = fit_pair(rows, cutoff, BASELINE, earned=earned)
                diagnostics = candidate.absence_diagnostics
                weekly[cutoff.isoformat()] = {
                    **diagnostics,
                    "goal_rate_change_pct": _goal_rate_change(candidate, diagnostics),
                }
                checked = [i for i in range(len(batch)) if offset + i in sampled]
                if checked:
                    self._audit_week(cutoff, batch, strict, checked, candidate, audit)
                for index, (fixture, target) in enumerate(zip(batch, strict, strict=True)):
                    base = baseline.predict(target)
                    new = candidate.predict(target)
                    if example is None and _listed(target):
                        example = _example(candidate, target)
                    stream.write(_json(_prediction(fixture, target, base, new, cutoff)))
                    if reference_stream is not None and _listed(reference[index]):
                        alternate = reference[index]
                        reference_stream.write(
                            _json(
                                _prediction(
                                    fixture,
                                    alternate,
                                    base,
                                    candidate.predict(alternate),
                                    cutoff,
                                    reference=True,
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
            **summarize_predictions(predictions_file, reference_file),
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
    intervals = [item["interval"] for item in summary["groups"]["strict"]["markets"].values()]
    if any(interval is None for interval in intervals):
        raise ValueError("严格表四个玩法均须有足够赛果计算区间")
    return "不带" if any(interval[0] > 0 for interval in intervals) else "带上"


def _archive_hashes(root):
    return {name: _digest(path) for name in ARCHIVE_FILES if (path := root / name).is_file()}


def _fixed_parameters(config_file):
    document = asdict(BASELINE)
    if config_file.is_file():
        saved = json.loads(config_file.read_bytes())
        if saved.get("model_version") != MODEL_VERSION or saved.get("parameters") != document:
            raise ValueError("T148 固定参数与 data/model/goal_pricing.json 不一致")
    return dict(
        baseline_version=MODEL_VERSION,
        parameters=document,
        absence_regularization=1,
    )


def run(
    database,
    out,
    *,
    as_of,
    holdout_start=HOLDOUT_START,
    fixture=False,
    reference=False,
):
    """Freeze the fixed parameters before evaluating a single strict holdout."""
    boundary, end = map(utc, (holdout_start, as_of))
    if not boundary < end:
        raise ValueError("留出窗起点必须早于截止时间")
    if not fixture:
        if not hasattr(availability, "restore_fd_counterpart_availability"):
            raise ValueError("正式回放须使用 T126 的赛果可知时间")
        if boundary != utc(HOLDOUT_START):
            raise ValueError("正式回放须使用 T142 固定留出窗")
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
        fixed_file = stage / "fixed-parameters.json"
        fixed_file.write_bytes(_json(_fixed_parameters(BASELINE_FILE)))
        fixed_sha = _digest(fixed_file)
        (stage / "fixed-parameters.sha256").write_text(
            f"{fixed_sha}  fixed-parameters.json\n", encoding="utf-8", newline="\n"
        )
        LOG.info("T148 固定缺阵正则为 1，参数 SHA256 %s，开始严格留出", fixed_sha)
        reference_file = stage / "reference-optimistic.jsonl" if reference else None
        holdout = _folds(corpus.matches(boundary, end))
        if not holdout:
            raise ValueError("留出窗口没有可用的已知赛果")
        summary = replay.holdout(
            holdout, stage / "predictions.jsonl", reference_file=reference_file
        )
        if _digest(database) != source_sha or (wal.exists() and wal.stat().st_size):
            raise ValueError("回放期间 SQLite 副本发生变化")
        if _archive_hashes(database.parent) != archive_sha:
            raise ValueError("回放期间伤停采集回执或分片清单发生变化")
        if _digest(fixed_file) != fixed_sha:
            raise ValueError("留出评估期间固定参数文件发生变化")
        summary["decision"] = _decision(summary, fixture=fixture)
        (stage / "summary.json").write_bytes(_json(summary))
        manifest = dict(
            model_name=MODEL_NAME,
            model_versions=[MODEL_VERSION, ABSENCE_VERSION],
            status="合成样本验收" if fixture else "实验未验证",
            bet_allowed=False,
            database_sha256=source_sha,
            archive_sha256=archive_sha,
            fixed_parameters_sha256=fixed_sha,
            reference=REFERENCE_LABEL if reference else None,
            holdout_start_utc=boundary.isoformat(),
            as_of_utc=end.isoformat(),
            holdout_rows=summary["groups"]["all"]["n"],
            future_removal="independent training cutoff and pre-kickoff target receipt truncation",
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
    parser.add_argument("--holdout-start", default=HOLDOUT_START)
    parser.add_argument("--reference", action="store_true", help=f"另出{REFERENCE_LABEL}表")
    parser.add_argument("--fixture", action="store_true", help="只验证小型离线夹具，产出标记为合成")
    logging.basicConfig(level=logging.INFO)
    args = vars(parser.parse_args())
    run(args.pop("db"), args.pop("out"), **args)


if __name__ == "__main__":
    main()
