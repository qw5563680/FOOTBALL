"""T130 paired weekly backtest against the domestic production fitter, run offline."""

import argparse
import json
import logging
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.predict.backtest import read_archive_evidence, read_history
from zucai.predict.base import utc
from zucai.predict.command import parse_cutoff
from zucai.predict.derive import had
from zucai.predict.dixon_coles import DixonColes, InsufficientHistory
from zucai.predict.experiments.command import serializable, sha256
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.experiments.parallel import SOT_LEAGUES
from zucai.predict.experiments.shots_data import CONSERVATIVE, THREE_HOURS, ShotHistory
from zucai.predict.experiments.shots_evaluate import additional_log_loss, evaluate_shots
from zucai.predict.experiments.shots_fit import fit_hybrid
from zucai.predict.parameters import PARAMS_PATH, read_parameters
from zucai.predict.pooled import evaluation_history
from zucai.predict.seasons import season_bounds, season_for

LOG = logging.getLogger(__name__)
START = utc("2023-07-01T00:00Z")
END = utc("2026-07-01T00:00Z")
POLICIES = (CONSERVATIVE, THREE_HOURS)
MODEL_NAME = "dixon-coles-shots-hybrid"
MODEL_VERSION = "t130-v2"
SCHEMA_VERSION = 2


def _season_parameters(entry, league, season):
    # Use the same historical window eligibility and fallback as predict.command.train.
    start, _ = season_bounds(season, league)
    selected = None
    for window in entry.get("evaluation_windows", ()):
        if window["validation_season"] == season and utc(window["selection_as_of_utc"]) <= start:
            selected = window
    if selected is None:
        return dict(half_life_days=90.0, draw_calibration=False, parameter_window=None)
    return dict(
        half_life_days=float(selected["half_life_days"]),
        draw_calibration=selected.get("draw_calibration", False),
        parameter_window=selected["selection_as_of_utc"],
    )


def _probabilities(grid):
    values = had(grid)
    return [values[key] for key in "hda"]


def _fit_baseline(history, cutoff, *, half_life_days, draw_calibration):
    try:
        return DixonColes(
            half_life_days, unknown_team_prior=True, draw_calibration=draw_calibration
        ).fit(history, as_of=cutoff), None
    except InsufficientHistory as exc:
        LOG.warning("%s 正式基线训练样本不足 %s", cutoff, exc)
        return None, "warmup"
    except ValueError as exc:
        LOG.warning("%s 正式基线拟合失败 %s", cutoff, exc)
        return None, "baseline_fit_failed"


def _fold_templates(fixtures, shots, baseline, fit_reason, cutoff, end, parameters):
    prepared = []
    for row in fixtures.to_dict("records"):
        baseline_grid = None
        record = dict(
            match_id=row["match_id"],
            league=row["league"],
            season=row["season"],
            kickoff_utc=row["kickoff_utc"].isoformat(),
            cutoff_utc=cutoff.isoformat(),
            has_sot=shots.pair(row) is not None,
            reason=fit_reason,
            actual=None,
            home_goals=None,
            away_goals=None,
            baseline=None,
            baseline_score_matrix=None,
            training_rows=baseline.training_rows if baseline is not None else None,
            **parameters,
        )
        if not row["kickoff_utc"] < row["available_utc"] < end:
            record["reason"] = "unavailable_result_label"
        else:
            home, away = int(row["home_goals"]), int(row["away_goals"])
            record.update(actual=0 if home > away else 1 if home == away else 2)
            record.update(home_goals=home, away_goals=away)
            if baseline is not None:
                try:
                    baseline_grid = baseline.predict_with_metadata(row)[0]
                    record.update(
                        baseline=_probabilities(baseline_grid),
                        baseline_score_matrix=baseline_grid.tolist(),
                    )
                except InsufficientHistory:
                    record["reason"] = "baseline_unknown_team"
                except ValueError:
                    record["reason"] = "baseline_invalid_grid"
        prepared.append((row, record, baseline_grid))
    return prepared


def _policy_rows(prepared, history, shots, cutoff, policy, options):
    hybrid = None
    if any(template["baseline"] is not None for _, template, _ in prepared):
        try:
            hybrid = fit_hybrid(history, shots=shots, as_of=cutoff, policy=policy, **options)
        except (InsufficientHistory, ValueError) as exc:
            LOG.warning("%s %s 折算进球拟合失败 %s", cutoff, policy, exc)
    for row, template, baseline_grid in prepared:
        record = dict(
            **template,
            policy=policy,
            model_name=MODEL_NAME,
            model_version=MODEL_VERSION,
            hybrid=None,
            candidate=None,
            candidate_score_matrix=None,
            ratio=hybrid.shot_conversion_ratio if hybrid is not None else None,
            training_shots=hybrid.shot_training_rows if hybrid is not None else None,
        )
        if record["baseline"] is not None:
            if hybrid is None:
                record["reason"] = "hybrid_fit_failed"
            else:
                try:
                    hybrid_grid = hybrid.predict_with_metadata(row)[0]
                    candidate_grid = (baseline_grid + hybrid_grid) / 2
                    record.update(
                        hybrid=_probabilities(hybrid_grid),
                        candidate=_probabilities(candidate_grid),
                        candidate_score_matrix=candidate_grid.tolist(),
                    )
                except (InsufficientHistory, ValueError):
                    record["reason"] = "hybrid_invalid_grid"
        record["status"] = "实验未验证" if record["candidate"] is not None else "未生成"
        record["additional_log_loss"] = additional_log_loss(record)
        yield record


def _replay_league(history, shots, league, entry, start, end):
    labels = evaluation_history(history, end)
    period = labels.loc[(labels.kickoff_utc >= start) & (labels.kickoff_utc < end)].copy()
    period["season"] = [season_for(stamp, league) for stamp in period.kickoff_utc]
    period["cutoff"] = [fold_cutoff(stamp, "weekly") for stamp in period.kickoff_utc]
    for (season, cutoff), fixtures in period.groupby(["season", "cutoff"], sort=True):
        parameters = _season_parameters(entry, league, season)
        options = {key: parameters[key] for key in ("half_life_days", "draw_calibration")}
        if ((fixtures.available_utc < end) & (fixtures.available_utc > fixtures.kickoff_utc)).any():
            baseline, reason = _fit_baseline(history, cutoff, **options)
        else:
            baseline, reason = None, None
        LOG.info("T130 %s %s 截点 %s，评估 %d 场", league, season, cutoff, len(fixtures))
        templates = _fold_templates(fixtures, shots, baseline, reason, cutoff, end, parameters)
        for policy in POLICIES:
            yield from _policy_rows(templates, history, shots, cutoff, policy, options)


def _read_replay(database, selected, entries, start, end):
    uri = database.as_uri() + "?mode=ro&immutable=1"
    engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    rows, missing = [], {}
    try:
        with Session(engine) as session:
            session.connection().exec_driver_sql("PRAGMA query_only=ON")
            archive_evidence = read_archive_evidence(session)
            shots = ShotHistory(session, leagues=selected)
            for league in selected:
                entry = entries[league]
                source = ",".join(entry["sources"])
                try:
                    history = read_history(
                        session, league, source, archive_evidence=archive_evidence
                    )
                except InsufficientHistory as exc:
                    missing[league] = str(exc)
                    continue
                rows.extend(_replay_league(history, shots, league, entry, start, end))
    finally:
        engine.dispose()
    return rows, missing


def _write_output(destination, rows, summary, manifest):
    with (destination / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    for name, contents in (("summary.json", summary), ("manifest.json", manifest)):
        (destination / name).write_bytes(
            (
                json.dumps(serializable(contents), ensure_ascii=False, indent=2, allow_nan=False)
                + "\n"
            ).encode()
        )
    (destination / "SHA256SUMS").write_bytes(
        "".join(f"{sha256(path)}  {path.name}\n" for path in sorted(destination.iterdir())).encode()
    )


def run(database, out, *, since, as_of, leagues=None, params_file=None):
    """Replay a static SQLite copy and atomically publish a new local output directory."""
    database, out = Path(database).resolve(strict=True), Path(out).resolve()
    if not database.is_file():
        raise ValueError("请输入完整的 SQLite 静态数据库文件")
    start, end = parse_cutoff(since), parse_cutoff(as_of)
    if start >= end:
        raise ValueError("回放起点必须早于结束截点")
    if start < START or end > END:
        raise ValueError("T130 只评估 2023/24–2025/26，排除 2026/27 及其他赛季")
    if out.exists():
        raise FileExistsError("回放输出已存在，禁止覆盖")
    requested = tuple(SOT_LEAGUES if leagues is None else leagues)
    if (
        not requested
        or len(set(requested)) != len(requested)
        or not set(requested) <= set(SOT_LEAGUES)
    ):
        raise ValueError("联赛必须选自九个射正联赛且不得重复")
    selected = tuple(league for league in SOT_LEAGUES if league in requested)
    config, params_sha = read_parameters(params_file)
    official_parameters = PARAMS_PATH.is_file() and params_sha == sha256(PARAMS_PATH)
    entries = config["leagues"]
    if any(not entries.get(league, {}).get("sources") for league in selected):
        raise ValueError("参数文件缺少所选联赛的正式数据来源")
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("请先用 SQLite 备份生成完整的静态数据库副本")
    database_sha = sha256(database)
    rows, missing = _read_replay(database, selected, entries, start, end)
    if sha256(database) != database_sha or (wal.exists() and wal.stat().st_size):
        raise ValueError("数据库在回放期间发生变化，请使用静态副本")
    summary = evaluate_shots(
        rows, leagues=selected, full_span=official_parameters and (start, end) == (START, END)
    )
    summary["schema_version"] = SCHEMA_VERSION
    manifest = dict(
        schema_version=SCHEMA_VERSION,
        database_sha256=database_sha,
        params_sha256=params_sha,
        official_parameters=official_parameters,
        leagues=selected,
        since_utc=start.isoformat(),
        as_of_utc=end.isoformat(),
        policies=POLICIES,
        missing_history=missing,
        records=len(rows),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".t130-", dir=out.parent) as temporary:
        destination = Path(temporary)
        _write_output(destination, rows, summary, manifest)
        if out.exists():
            raise FileExistsError("回放输出已存在，禁止覆盖")
        destination.rename(out)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="T130 射正混合目标离线逐周回放")
    parser.add_argument("--db", required=True, type=Path, help="完整的 SQLite 静态副本")
    parser.add_argument("--out", required=True, type=Path, help="新建本地输出目录")
    parser.add_argument("--since", required=True, help="评估开始 UTC 日期，含当日")
    parser.add_argument("--as-of", required=True, help="评估结束 UTC 日期，排除当日")
    parser.add_argument("--leagues", help="逗号分隔的中文联赛名，默认九个")
    parser.add_argument("--params-file", type=Path, help="正式参数文件，默认项目 params.json")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    run(
        args.db,
        args.out,
        since=args.since,
        as_of=args.as_of,
        leagues=None
        if args.leagues is None
        else [name.strip() for name in args.leagues.split(",")],
        params_file=args.params_file,
    )


if __name__ == "__main__":
    main()
