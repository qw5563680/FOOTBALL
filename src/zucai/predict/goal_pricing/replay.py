"""Run the frozen T142 offline selection and holdout on a static SQLite copy."""

import argparse
import hashlib
import json
import logging
import math
import sqlite3
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.predict import availability
from zucai.predict.base import utc
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION
from zucai.predict.goal_pricing.history import (
    CONSERVATIVE,
    THREE_HOURS,
    future_rows_used,
    load_corpus,
)
from zucai.predict.goal_pricing.model import fit, fit_earned_goals, prepare
from zucai.predict.goal_pricing.selection import select_parameters

LOG = logging.getLogger(__name__)
# Task sheet dates are Beijing days. Model fits still use UTC week cutoffs.
SELECTION_START = "2025-08-01T00:00+08:00"
HOLDOUT_START = "2026-07-01T00:00+08:00"
AUDIT_SEED = 142
AUDIT_SIZE = 200
SCORE_LABELS = tuple(crs([[1.0]]))
PREDICTION_FIELDS = dict(
    model_name=MODEL_NAME,
    model_version=MODEL_VERSION,
    status="实验未验证",
    bet_allowed=False,
)


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _folds(rows):
    batches = defaultdict(list)
    for row in rows:
        batches[fold_cutoff(row["kickoff_utc"], "weekly")].append(row)
    return sorted(batches.items())


def _score_label(home, away):
    value = f"{home}:{away}"
    if value in SCORE_LABELS:
        return value
    return "胜其他" if home > away else "负其他" if home < away else "平其他"


def _market_probs(grid, half_share):
    if grid is None:
        return None
    return dict(
        had=had(grid),
        crs=crs(grid),
        ttg=ttg(grid),
        hafu=hafu(grid, half_share["share"]) if half_share is not None else None,
    )


class Replay:
    def __init__(self, corpus):
        self.corpus = corpus
        self.earned = {}
        self.selection_inputs = {}
        self.used_after_cutoff = 0

    def prepared(self, cutoff, fixtures, *, policy=CONSERVATIVE):
        raw = self.corpus.view(cutoff, policy=policy)
        self.used_after_cutoff += future_rows_used(raw, cutoff)
        targets = self.corpus.targets(cutoff, fixtures, policy=policy, history=raw)
        monthly = cutoff.normalize().replace(day=1)
        key = (monthly, policy)
        if key not in self.earned:
            known = self.corpus.view(monthly, policy=policy, with_schedule=False)
            self.used_after_cutoff += future_rows_used(known, monthly)
            self.earned[key] = fit_earned_goals(known, cutoff=monthly)
        return prepare(raw, cutoff, earned=self.earned[key]), targets, self.earned[key]

    def losses(self, folds, candidates):
        totals = np.zeros(len(candidates))
        count = 0
        for fold_number, (cutoff, fixtures) in enumerate(folds, start=1):
            if cutoff not in self.selection_inputs:
                data, targets, _ = self.prepared(cutoff, fixtures)
                self.selection_inputs[cutoff] = (data, targets)
            else:
                data, targets = self.selection_inputs[cutoff]
            if len(targets) != len(fixtures):
                raise ValueError("选参窗口的比赛身份无法逐场配对")
            observed = [_score_label(row["home_goals"], row["away_goals"]) for row in fixtures]
            for index, param in enumerate(candidates):
                model = fit(data, cutoff, param)
                totals[index] -= math.fsum(
                    math.log(max(1e-15, crs(model.predict_score_matrix(row))[actual]))
                    for row, actual in zip(targets, observed, strict=True)
                )
            count += len(targets)
            if fold_number % 5 == 0 or fold_number == len(folds):
                LOG.info("T142 本轮选参已完成 %d/%d 周折", fold_number, len(folds))
        if not count:
            raise ValueError("选参窗口没有可用的已知赛果")
        return totals / count

    def holdout(self, folds, parameters, comparators, comparisons):
        from zucai.predict.goal_pricing.evaluation import evaluate

        fixtures = [item for _, batch in folds for item in batch]
        markets = comparisons.markets(fixtures)
        rows, coefficients = [], {}
        rng = np.random.default_rng(AUDIT_SEED)
        sampled = set(rng.choice(len(fixtures), size=min(AUDIT_SIZE, len(fixtures)), replace=False))
        audit = dict(checked=0, identical=True, used_after_cutoff=0, mismatches=[], sample=[])
        offset = 0
        for cutoff, batch in folds:
            data, targets, earned = self.prepared(cutoff, batch)
            three_hours, alternate_targets, _ = self.prepared(cutoff, batch, policy=THREE_HOURS)
            if len(targets) != len(batch) or len(alternate_targets) != len(batch):
                raise ValueError("留出窗口的比赛身份无法逐场配对")
            model = fit(data, cutoff, parameters)
            score_only = (
                fit(data, cutoff, replace(parameters, mix=0.0)) if parameters.mix else model
            )
            alternate = fit(three_hours, cutoff, parameters)
            references = comparators.grids(cutoff, targets)
            blind = comparisons.blind(cutoff)
            coefficients[cutoff.isoformat()] = earned.coefficients
            checked = [i for i in range(len(batch)) if offset + i in sampled]
            audit_model, audit_targets = None, {}
            if checked:
                independent = Replay(self.corpus.truncated(cutoff))
                audit_data, subset, _ = independent.prepared(cutoff, [batch[i] for i in checked])
                audit_model = fit(audit_data, cutoff, parameters)
                audit_targets = {target["match_id"]: target for target in subset}
                self.used_after_cutoff += independent.used_after_cutoff
            for index, (fixture, target, alternate_target) in enumerate(
                zip(batch, targets, alternate_targets, strict=True)
            ):
                key = fixture["match_id"]
                prediction = model.predict(target)
                if index in checked:
                    audit["checked"] += 1
                    audit["sample"].append(key)
                    other = audit_targets.get(key)
                    if other is None or _json(audit_model.predict(other)) != _json(prediction):
                        audit["identical"] = False
                        audit["mismatches"].append(key)
                compared = references.get(key, {})
                rows.append(
                    {
                        "match_id": key,
                        "league": fixture["league"],
                        "kickoff_utc": fixture["kickoff_utc"].isoformat(),
                        "cutoff_utc": cutoff.isoformat(),
                        "stat_tier": fixture["stat_tier"],
                        "actual": {
                            field: fixture.get(field)
                            for field in (
                                "home_goals",
                                "away_goals",
                                "ht_home_goals",
                                "ht_away_goals",
                            )
                        },
                        "score_matrix": prediction["score_matrix"],
                        "expected_home_goals": prediction["expected_home_goals"],
                        "expected_away_goals": prediction["expected_away_goals"],
                        "probabilities": {
                            "model": prediction["probabilities"],
                            "team": _market_probs(
                                compared.get("team"), compared.get("team_half_share")
                            ),
                            "shots": _market_probs(compared.get("shots"), prediction["half_share"]),
                            "blind": blind,
                            "market": markets.get(key),
                            "score_only": score_only.predict(target)["probabilities"],
                            "three_hours": alternate.predict(alternate_target)["probabilities"],
                        },
                        "missing_comparison": {
                            name: compared.get(f"{name}_reason")
                            for name in ("team", "shots")
                            if compared.get(name) is None
                        },
                    }
                )
            offset += len(batch)
            LOG.info("T142 留出 %s，已评分 %d/%d 场", cutoff.isoformat(), offset, len(fixtures))
        audit["used_after_cutoff"] = self.used_after_cutoff
        return rows, evaluate(rows, leakage=audit), coefficients


def _read_session(database):
    uri = database.as_uri() + "?mode=ro&immutable=1"
    return create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))


def run(
    database,
    out,
    *,
    as_of,
    selection_start=SELECTION_START,
    selection_end=HOLDOUT_START,
    holdout_start=HOLDOUT_START,
    params_file=None,
    fixture=False,
):
    """Write the selection digest before evaluating one disjoint holdout window."""
    if not fixture and not hasattr(availability, "restore_fd_counterpart_availability"):
        raise ValueError("正式回放须等待 T126 合并；当前只支持 --fixture 离线样本验证")
    database = Path(database).resolve(strict=True)
    out = Path(out).resolve()
    start, choice_end, test_start, end = map(
        utc, (selection_start, selection_end, holdout_start, as_of)
    )
    if not start < choice_end <= test_start < end:
        raise ValueError("选参窗和留出窗须非空、按时间顺序且互不重叠")
    if out.exists():
        raise FileExistsError("回放输出目录已存在，禁止覆盖")
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("须使用完整的静态 SQLite 数据库副本")
    source_sha = _digest(database)
    LOG.info("T142 读取静态 SQLite 副本，SHA256 %s", source_sha)
    corpus = load_corpus(database)
    replay = Replay(corpus)
    selection = _folds(corpus.matches(start, choice_end))
    params, trials = select_parameters(lambda candidates: replay.losses(selection, candidates))
    replay.selection_inputs.clear()
    out.parent.mkdir(parents=True, exist_ok=True)
    engine = _read_session(database)
    try:
        with TemporaryDirectory(prefix="goal-pricing-", dir=out.parent) as temporary:
            stage = Path(temporary) / "complete"
            stage.mkdir()
            selection_file = stage / "selection.json"
            selection_file.write_bytes(
                _json(
                    dict(
                        start_utc=start.isoformat(),
                        end_utc=choice_end.isoformat(),
                        n=sum(len(fixtures) for _, fixtures in selection),
                        parameters=asdict(params),
                        trials=trials,
                    )
                )
            )
            selection_sha = _digest(selection_file)
            holdout = _folds(corpus.matches(test_start, end))
            if not holdout:
                raise ValueError("留出窗口没有可用的已知赛果")
            from zucai.predict.goal_pricing.comparators import Comparators
            from zucai.predict.goal_pricing.evaluation import Comparisons

            with Session(engine) as session:
                comparators = Comparators(
                    session, database, end, test_start, params_file=params_file
                )
                rows, summary, coefficients = replay.holdout(
                    holdout, params, comparators, Comparisons(session)
                )
            if _digest(database) != source_sha or (wal.exists() and wal.stat().st_size):
                raise ValueError("回放期间 SQLite 副本发生变化")
            if _digest(selection_file) != selection_sha:
                raise ValueError("留出评估期间选参文件发生变化")
            with (stage / "predictions.jsonl").open("wb") as file:
                for row in rows:
                    file.write(_json({**row, **PREDICTION_FIELDS}))
            unavailable = defaultdict(Counter)
            for row in rows:
                for model, reason in row["missing_comparison"].items():
                    unavailable[row["league"]][f"{model}:{reason or 'not_available'}"] += 1
            summary.update(
                earned_coefficients=coefficients,
                selected_parameters=asdict(params),
                unavailable_comparators=dict(unavailable),
            )
            (stage / "summary.json").write_bytes(_json(summary))
            manifest = {
                **PREDICTION_FIELDS,
                "status": "合成样本验收" if fixture else PREDICTION_FIELDS["status"],
                "database_sha256": source_sha,
                "selection_sha256": selection_sha,
                "holdout_start_utc": test_start.isoformat(),
                "as_of_utc": end.isoformat(),
                "holdout_rows": len(rows),
                "comparators": comparators.metadata,
                "future_removal": "independent corpus truncation by effective observation clock",
            }
            (stage / "manifest.json").write_bytes(_json(manifest))
            from zucai.predict.goal_pricing.report import render

            (stage / "report.md").write_text(
                render(summary, manifest), encoding="utf-8", newline="\n"
            )
            (stage / "SHA256SUMS").write_text(
                "".join(f"{_digest(path)}  {path.name}\n" for path in sorted(stage.iterdir())),
                encoding="utf-8",
                newline="\n",
            )
            stage.rename(out)
    finally:
        engine.dispose()
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--selection-start", default=SELECTION_START)
    parser.add_argument("--selection-end", default=HOLDOUT_START)
    parser.add_argument("--holdout-start", default=HOLDOUT_START)
    parser.add_argument("--params-file", type=Path)
    parser.add_argument("--candidate", choices=("t157",), help="离线比较 T157 两个候选")
    parser.add_argument("--fixture", action="store_true", help="只验证小型离线夹具，产出标记为合成")
    args = vars(parser.parse_args())
    logging.basicConfig(level=logging.INFO)
    database = args.pop("db")
    out = args.pop("out")
    if args.pop("candidate") == "t157":
        from zucai.predict.goal_pricing.t157_replay import run as run_t157

        if args.pop("params_file") is not None:
            parser.error("T157 沿用正式模型已冻结参数，不接受 --params-file")
        run_t157(database, out, **args)
    else:
        run(database, out, **args)


if __name__ == "__main__":
    main()
