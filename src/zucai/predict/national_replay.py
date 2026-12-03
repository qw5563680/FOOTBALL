"""Read-only, paired UEFA Nations League replay for T129."""

import argparse
import hashlib
import json
import logging
import sqlite3
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from math import log
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.predict.backtest import read_history
from zucai.predict.base import utc
from zucai.predict.derive import had
from zucai.predict.dixon_coles import DixonColes

LOG = logging.getLogger(__name__)
BEIJING = ZoneInfo("Asia/Shanghai")
OUTCOMES = "hda"
HALF_LIFE_DAYS = 730
RESAMPLES = 2000
SEED = 3301
GATE_WINDOW = date(2022, 6, 1), date(2026, 11, 30)


def _metrics(row, probabilities):
    actual = row["actual"]
    return {
        "log_loss": -log(max(probabilities[actual], 1e-15)),
        "brier": sum((probabilities[key] - (key == actual)) ** 2 for key in OUTCOMES),
        "top_accuracy": int(max(OUTCOMES, key=probabilities.__getitem__) == actual),
    }


def compare(rows):
    """Resample whole calendar months and score exactly the same matches for both models."""
    blocks = defaultdict(list)
    scores = {"old": [], "new": []}
    for row in rows:
        old, new = (row[key]["probabilities"] for key in scores)
        if old is None or new is None:
            continue
        for key, probabilities in (("old", old), ("new", new)):
            scores[key].append(_metrics(row, probabilities))
        blocks[row["date_beijing"][:7]].append(
            scores["new"][-1]["log_loss"] - scores["old"][-1]["log_loss"]
        )
    months = sorted(blocks)
    n = len(scores["old"])
    interval = None
    if len(months) >= 2:
        counts = np.array([len(blocks[month]) for month in months])
        totals = np.array([sum(blocks[month]) for month in months])
        picks = np.random.default_rng(SEED).integers(0, len(months), size=(RESAMPLES, len(months)))
        samples = totals[picks].sum(axis=1) / counts[picks].sum(axis=1)
        interval = np.quantile(samples, [0.025, 0.975]).tolist()
    return {
        "n": n,
        "months": len(months),
        "block_unit": "beijing_calendar_month",
        "seed": SEED,
        "resamples": RESAMPLES,
        "top_tie_order": OUTCOMES,
        **{
            key: {metric: fmean(row[metric] for row in records) for metric in records[0]}
            if records
            else None
            for key, records in scores.items()
        },
        "difference": fmean(delta for month in months for delta in blocks[month]) if n else None,
        "interval": interval,
    }


def _fit(history, cutoff, *, pooled):
    try:
        model = DixonColes(
            HALF_LIFE_DAYS, pooled=pooled, unknown_team_prior=False, draw_calibration=False
        ).fit(history, as_of=cutoff)
    except ValueError as exc:
        return None, {"reason": str(exc), "training_rows": None, "last_available_utc": None}
    return model, {
        "reason": None,
        "training_rows": model.training_rows,
        "last_available_utc": model.latest_available.isoformat(),
        "availability_basis": model.availability_basis,
        "assumed_training_share": model.assumed_training_share,
        "fitting_method": getattr(model, "fitting_method", "penaltyblog_slsqp"),
        "training_leagues": getattr(model, "training_leagues", {model.league: model.training_rows}),
        **(
            {"national_training_selection": model.national_training_selection}
            if hasattr(model, "national_training_selection")
            else {}
        ),
    }


def _predict(model, fit, row):
    if model is None:
        return {"probabilities": None, "reason": fit["reason"]}
    try:
        return {"probabilities": had(model.predict_score_matrix(row)), "reason": None}
    except ValueError as exc:
        return {"probabilities": None, "reason": str(exc)}


def _replay(legacy, national, since, through):
    # Keep APIF fixture IDs as the evaluation denominator, as in the pre-registered
    # national team replay. JC remains an eligible source for the legacy fit.
    targets = legacy.loc[legacy.source.eq("apif")].copy()
    targets["date_beijing"] = targets.kickoff_utc.dt.tz_convert(BEIJING).dt.date
    targets = targets.loc[targets.date_beijing.between(since, through)]
    rows, folds = [], []
    for day, fixtures in targets.groupby("date_beijing", sort=True):
        # Even a kickoff exactly at Beijing midnight requires a strictly prior model.
        cutoff = utc(datetime.combine(day, time.min, BEIJING) - timedelta(microseconds=1))
        old_model, old_fit = _fit(legacy, cutoff, pooled=False)
        new_model, new_fit = _fit(national, cutoff, pooled=True)
        folds.append(
            {
                "date_beijing": day.isoformat(),
                "cutoff_utc": cutoff.isoformat(),
                "targets": len(fixtures),
                "old": old_fit,
                "new": new_fit,
            }
        )
        for row in fixtures.sort_values(["kickoff_utc", "match_id"]).to_dict("records"):
            home, away = row["home_goals"], row["away_goals"]
            rows.append(
                {
                    "match_id": row["match_id"],
                    "kickoff_utc": row["kickoff_utc"].isoformat(),
                    "date_beijing": day.isoformat(),
                    "cutoff_utc": cutoff.isoformat(),
                    "home": row["home"],
                    "away": row["away"],
                    "score_90": [home, away],
                    "actual": "h" if home > away else "a" if home < away else "d",
                    "result_available_utc": (
                        row["available_utc"].isoformat() if pd.notna(row["available_utc"]) else None
                    ),
                    "old": _predict(old_model, old_fit, row),
                    "new": _predict(new_model, new_fit, row),
                }
            )
    return rows, folds


def _fingerprints(database):
    result = {}
    for role, path in (("db", database), ("wal", database.with_name(database.name + "-wal"))):
        if path.is_file():
            with path.open("rb") as stream:
                result[role] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def run(database, since, through, out):
    from zucai.predict.national_teams import NATIONS, read_national_history

    database, out = (
        Path(database).expanduser().resolve(strict=True),
        Path(out).expanduser().resolve(),
    )
    if not database.is_file():
        raise ValueError("输入必须是静态 SQLite 数据库文件")
    if since > through:
        raise ValueError("回放开始日期不能晚于截止日期")
    if out.exists():
        raise FileExistsError("回放输出已存在，请选用新目录")
    before = _fingerprints(database)
    engine = create_engine(
        "sqlite+pysqlite://",
        creator=lambda: sqlite3.connect(database.as_uri() + "?mode=ro", uri=True),
    )
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA query_only=ON")
            connection.exec_driver_sql("BEGIN")
            with Session(bind=connection) as session:
                legacy = read_history(session, NATIONS, "apif,jc")
                national = read_national_history(session)
    finally:
        engine.dispose()
    rows, folds = _replay(legacy, national, since, through)
    if _fingerprints(database) != before:
        raise ValueError("数据库在回放期间发生变化，请使用静态副本")
    comparison = compare(rows)
    interval = comparison["interval"]
    if (since, through) != GATE_WINDOW:
        gate_reason = "outside_preregistered_window"
    elif comparison["n"] != len(rows):
        gate_reason = "incomplete_fixture_pairs"
    else:
        gate_reason = "insufficient_month_blocks" if interval is None else None
    summary = {
        "schema_version": 1,
        "protocol": "T129",
        "league": NATIONS,
        "since_beijing": since.isoformat(),
        "through_beijing": through.isoformat(),
        "database_sha256": before["db"],
        "database_wal_sha256": before.get("wal"),
        "half_life_days": HALF_LIFE_DAYS,
        "targets": len(rows),
        "paired": comparison["n"],
        "old_available": sum(row["old"]["probabilities"] is not None for row in rows),
        "new_available": sum(row["new"]["probabilities"] is not None for row in rows),
        "comparison": comparison,
        "gate_passed": interval[1] < 0 if gate_reason is None else None,
        "gate_reason": gate_reason,
        "gate_preregistered_window": [day.isoformat() for day in GATE_WINDOW],
        "folds": folds,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".t129-", dir=out.parent) as temporary:
        stage = Path(temporary) / "out"
        stage.mkdir()
        with (stage / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
            for record in rows:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        (stage / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        stage.rename(out)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="T129 断网回放欧国联新旧模型及配对差")
    parser.add_argument("--db", type=Path, required=True, help="恢复并按获批身份重连的静态数据库")
    parser.add_argument(
        "--since", type=date.fromisoformat, required=True, help="北京时间起日，含当日"
    )
    parser.add_argument(
        "--through", type=date.fromisoformat, required=True, help="北京时间止日，含当日"
    )
    parser.add_argument("--out", type=Path, required=True, help="新建目录，保存逐场预测和摘要")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    result = run(args.db, args.since, args.through, args.out)
    LOG.info("已回放 %d 场欧国联比赛，配对 %d 场", result["targets"], result["paired"])


if __name__ == "__main__":
    main()
