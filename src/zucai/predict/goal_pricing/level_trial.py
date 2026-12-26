"""Offline T236 league-level measurement. Only the selection block chooses the width."""

import argparse
import gzip
import logging
import math
import multiprocessing
import sqlite3
import subprocess
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import timedelta
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from zucai.predict.base import utc
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.goal_pricing import evaluation
from zucai.predict.goal_pricing.daily import DEFAULT_PARAMS, _load_parameters
from zucai.predict.goal_pricing.history import _FIXTURE_FIELDS, load_corpus
from zucai.predict.goal_pricing.model import fit
from zucai.predict.goal_pricing.replay import (
    HOLDOUT_START,
    SELECTION_START,
    Replay,
    _digest,
    _folds,
    _json,
    _market_probs,
)
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.selection import TOLERANCE
from zucai.predict.seasons import season_for

LOG = logging.getLogger(__name__)
WIDTHS = (0.0, 0.15, 0.3, 0.5, 0.9)
REFERENCE_START = "2022-08-01T00:00+08:00"
WINDOWS = {"selection": "选参窗口", "holdout": "留出窗口", "reference": "参考块"}
POOLS = {"had": "胜平负", "crs": "比分", "ttg": "总进球", "hafu": "半全场"}
BIG_FIVE = {"英超", "德甲", "意甲", "西甲", "法甲"}
LOWER = {
    "英超": "英冠",
    "英冠": "英甲",
    "德甲": "德乙",
    "德乙": "德丙",
    "法甲": "法乙",
    "荷甲": "荷乙",
    "葡超": "葡甲",
    "日职": "日乙",
    "韩职": "韩职K2",
    "挪超": "挪甲",
    "瑞超": "瑞典超甲",
}
HIGHER = {low: high for high, low in LOWER.items()}
TEAM_GROUPS = ("升上来的队", "降下来的队", "升上英超的队", "英超别的队")
PREDICTIONS = "predictions.jsonl.gz"


def _choose(losses):
    if len(losses) != len(WIDTHS) or not all(map(math.isfinite, losses)):
        raise ValueError("五档选参损失必须齐全且有限")
    best = min(losses)
    return next(w for w, loss in zip(WIDTHS, losses, strict=True) if loss - best < TOLERANCE)


def _history(database):
    """Separate reporting index, never passed into a fit. Include games outside scoring folds."""
    dates = defaultdict(list)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        jc = {r[0] for r in db.execute("SELECT DISTINCT league FROM matches WHERE source='jc'")}
        for league, home, away, kickoff in db.execute(
            "SELECT league,home_team_id,away_team_id,kickoff_utc FROM matches "
            "WHERE status='finished' ORDER BY kickoff_utc"
        ):
            if league in LOWER or league in HIGHER:
                stamp = utc(kickoff)
                for team in (home, away):
                    dates[league, team].append(stamp)
    return jc, dates


def _moved(dates, league, team, kickoff):
    games = dates.get((league, team), ())
    i = bisect_left(games, kickoff)
    return i > 0 and games[i - 1] >= kickoff - timedelta(days=365)


def _jobs(corpus, window, start, end):
    fields = (*_FIXTURE_FIELDS, "home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
    rows = [{k: row[k] for k in fields if k in row} for row in corpus.matches(start, end)]
    if not rows:
        raise ValueError(f"{WINDOWS[window]}没有可用的已知赛果")
    if window == "reference":
        months = defaultdict(list)
        for row in rows:
            months[fold_cutoff(row["kickoff_utc"], "monthly")].append(row)
        folds = sorted(months.items())
    else:
        folds = _folds(rows)
    # Keep all cutoffs with the same earned-goal fit on the same worker.
    return [list(batch) for _, batch in groupby(folds, key=lambda f: f[0].strftime("%Y-%m"))]


def _fold(replay, parameters, cutoff, fixtures):
    before = replay.used_after_cutoff
    data, targets, earned = replay.prepared(cutoff, fixtures)
    if [r["match_id"] for r in targets] != [r["match_id"] for r in fixtures]:
        raise ValueError("回放的比赛身份无法逐场配对")
    rows = [
        dict(
            match_id=r["match_id"],
            league=r["league"],
            kickoff_utc=r["kickoff_utc"].isoformat(),
            cutoff_utc=cutoff.isoformat(),
            home_id=r["home_id"],
            away_id=r["away_id"],
            actual={
                k: r.get(k) for k in ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
            },
            probabilities=[],
        )
        for r in fixtures
    ]
    iterations, seconds = [], []
    for width in WIDTHS:
        started = perf_counter()
        model = fit(
            data, cutoff, parameters, level_sd=width, on_strength_iterations=iterations.append
        )
        seconds.append(perf_counter() - started)
        for row, target in zip(rows, targets, strict=True):
            grid = model.predict_score_matrix(target)
            row["probabilities"].append(_market_probs(grid, model.half_share(target["league"])))

    # Membership and the unknown-team flag depend only on the visible history.
    unseen = fallbacks = 0
    for row in rows:
        if any(row[key] not in model.team_index for key in ("home_id", "away_id")):
            unseen += 1
            fallbacks += row["league"] in model.group_strengths
    leagues = sum(competition_kind(name) == "league" for name in model.team_groups.values())
    stats = dict(
        cutoff_utc=cutoff.isoformat(),
        n=len(rows),
        training_matches=model.training_rows,
        earned_sides=earned.counts,
        iterations=iterations,
        league_teams=leagues,
        other_teams=len(model.team_groups) - leagues,
        unseen_matches=unseen,
        group_fallback_matches=fallbacks,
        used_after_cutoff=replay.used_after_cutoff - before,
    )
    LOG.info(
        "截点 %s，训练 %d 场，预测 %d 场，步数 %s",
        cutoff,
        model.training_rows,
        len(rows),
        iterations,
    )
    return rows, stats, seconds


def _month(corpus, parameters, job):
    replay = Replay(corpus)
    return [_fold(replay, parameters, cutoff, rows) for cutoff, rows in job]


def _start_worker(database, parameters):
    global _worker_args
    logging.basicConfig(level=logging.INFO)
    _worker_args = load_corpus(database), parameters


def _worker_jobs(window, start, stop):
    return _jobs(_worker_args[0], window, start, stop)


def _worker(job):
    return _month(*_worker_args, job)


@contextmanager
def _runner(database, parameters, workers, periods):
    if workers == 1:
        corpus = load_corpus(database)

        def serial(window):
            for job in _jobs(corpus, window, *periods[window]):
                yield _month(corpus, parameters, job)

        yield serial
        return

    # Each process opens its own immutable copy once. Only fixture identities
    # and outcomes cross the process boundary, never a database connection.
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_start_worker,
        initargs=(database, parameters),
    ) as pool:
        schedules = {
            key: pool.submit(_worker_jobs, key, *bounds) for key, bounds in periods.items()
        }

        def parallel(window):
            # map keeps calendar order, including when workers finish out of order.
            return pool.map(_worker, schedules.pop(window).result())

        yield parallel


@dataclass
class _Score:
    league: str
    season: str
    week: object
    losses: dict


def _team_scores(row, dates, kickoff, actual, teams):
    league = row["league"]
    for side, win in (("home", "h"), ("away", "a")):
        team = row[side + "_id"]
        up = _moved(dates, LOWER.get(league), team, kickoff)
        down = _moved(dates, HIGHER.get(league), team, kickoff)
        if not (up or down or league == "英超"):
            continue
        wins = [p["had"][win] for p in row["probabilities"]]
        points = [3 * w + p["had"]["d"] for w, p in zip(wins, row["probabilities"], strict=True)]
        entry = (actual == win, 3 if actual == win else int(actual == "d"), wins, points)
        if up:
            teams["升上来的队"].append(entry)
        if down:
            teams["降下来的队"].append(entry)
        if league == "英超":
            teams["升上英超的队" if up else "英超别的队"].append(entry)
            if up:
                teams["升上英超 " + season_for(kickoff, league)].append(entry)


def _score(row, dates, teams):
    kickoff = utc(row["kickoff_utc"])
    actual = evaluation.actual_buckets(row)
    _team_scores(row, dates, kickoff, actual["had"], teams)
    losses = {}
    for pool, choice in actual.items():
        if all(p[pool] is not None for p in row["probabilities"]):
            losses[pool] = tuple(
                -math.log(max(1e-15, p[pool][choice])) for p in row["probabilities"]
            )
    week = kickoff.date() - timedelta(days=kickoff.weekday())
    return _Score(row["league"], season_for(kickoff, row["league"]), week, losses)


def _paired(rows):
    # Use the same paired match denominators and UTC-week resampling as T142.
    by_pool = {key: [(r.week, r.losses[key]) for r in rows if key in r.losses] for key in POOLS}
    return [
        dict(
            level_sd=width,
            **{
                pool: evaluation._paired(
                    (
                        (week, {"model": (loss[i],), "off": (loss[0],)})
                        for week, loss in observations
                    ),
                    "off",
                    intervals=True,
                )
                for pool, observations in by_pool.items()
            },
        )
        for i, width in enumerate(WIDTHS)
    ]


def _scopes(scores, jc):
    return {
        "全部": _paired(scores),
        "竞彩会开的赛事": _paired([r for r in scores if r.league in jc]),
        "英超": _paired([r for r in scores if r.league == "英超"]),
        "欧冠": _paired([r for r in scores if r.league == "欧冠"]),
        "五大联赛": _paired([r for r in scores if r.league in BIG_FIVE]),
        "欧罗巴加欧协联": _paired([r for r in scores if r.league in {"欧罗巴", "欧协联"}]),
        "国家队赛事": _paired([r for r in scores if competition_kind(r.league) == "national"]),
        "中超": _paired([r for r in scores if r.league == "中超"]),
        "欧预赛": _paired([r for r in scores if r.league == "欧预赛"]),
    }


def _team_summary(teams, seasons):
    result = {}
    for group in (*TEAM_GROUPS, *("升上英超 " + s for s in seasons)):
        rows = teams.get(group, [])
        n = len(rows)
        won = 100 * sum(r[0] for r in rows) / n if n else None
        actual = sum(r[1] for r in rows) / n if n else None
        result[group] = []
        for i, width in enumerate(WIDTHS):
            points = math.fsum(r[3][i] for r in rows) / n if n else None
            result[group].append(
                dict(
                    level_sd=width,
                    n=n,
                    wins_per_100=100 * math.fsum(r[2][i] for r in rows) / n if n else None,
                    actual_wins_per_100=won,
                    points=points,
                    actual_points=actual,
                    bias=points - actual if n else None,
                )
            )
    return result


def _group_counts(folds):
    latest = max(folds, key=lambda r: r["cutoff_utc"])
    return dict(
        n=sum(r["n"] for r in folds),
        folds=len(folds),
        last_cutoff_utc=latest["cutoff_utc"],
        league_teams=latest["league_teams"],
        other_teams=latest["other_teams"],
        unseen_matches=sum(r["unseen_matches"] for r in folds),
        group_fallback_matches=sum(r["group_fallback_matches"] for r in folds),
    )


def _trial(database, parameters, end, jc, dates, stage, workers, fixture):
    selection, holdout, reference = map(utc, (SELECTION_START, HOLDOUT_START, REFERENCE_START))
    periods = {
        "selection": (selection, holdout),
        "holdout": (holdout, end),
        "reference": (reference, selection),
    }
    scopes, groups, folds, timings = {}, {}, [], []
    teams, epl = defaultdict(list), defaultdict(list)
    totals = [0.0] * len(WIDTHS)
    with (
        _runner(database, parameters, workers, periods) as run_jobs,
        (stage / PREDICTIONS).open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=3) as output,
    ):
        for window in periods:
            scores, measurements = [], []
            LOG.info("开始%s", WINDOWS[window])
            for month in run_jobs(window):
                for rows, stats, times in month:
                    measurements.append(dict(window=window, **stats))
                    timings.append(
                        dict(window=window, cutoff_utc=stats["cutoff_utc"], seconds=times)
                    )
                    batch = []
                    for row in rows:
                        score = _score(row, dates, teams)
                        batch.append(score)
                        if score.league == "英超":
                            epl[score.season].append(score)
                        probabilities = row.pop("probabilities")
                        for width, probs in zip(WIDTHS, probabilities, strict=True):
                            output.write(
                                _json(
                                    dict(
                                        **row,
                                        window=window,
                                        level_sd=width,
                                        probabilities=probs,
                                        fixture=fixture,
                                        bet_allowed=False,
                                    )
                                )
                            )
                    scores.extend(batch)
                    if window == "selection":
                        # As in Replay.losses, sum within each fold before accumulating.
                        for i in range(len(WIDTHS)):
                            totals[i] += math.fsum(r.losses["crs"][i] for r in batch)
            if window == "selection":
                losses = [v / len(scores) for v in totals]
                chosen = _choose(losses)
            if window == "holdout":
                recent = _team_summary(teams, sorted(epl))
            folds.extend(measurements)
            groups[window] = _group_counts(measurements)
            scopes[window] = _scopes(scores, jc)
    groups["all"] = _group_counts(folds)
    candidates = [
        dict(
            level_sd=w,
            selection_crs_loss=losses[i],
            max_iterations=max(row["iterations"][i] for row in folds),
        )
        for i, w in enumerate(WIDTHS)
    ]
    return dict(
        windows={
            k: dict(start_utc=a.isoformat(), end_utc=b.isoformat()) for k, (a, b) in periods.items()
        },
        used_after_cutoff=sum(r["used_after_cutoff"] for r in folds),
        selection=dict(
            level_sd=chosen,
            candidates=candidates,
            tolerance=TOLERANCE,
            at_boundary=chosen == WIDTHS[-1],
            note="顶到边" if chosen == WIDTHS[-1] else "数据说没用" if not chosen else "未顶到边",
        ),
        bootstrap=evaluation.BOOTSTRAP,
        scopes=scopes,
        premier_seasons={s: _paired(epl[s]) for s in sorted(epl)},
        team_groups={"all": _team_summary(teams, sorted(epl)), "selection_holdout": recent},
        grouping=groups,
        folds=folds,
    ), timings


def _number(number, digits=4):
    return "—" if number is None else f"{number:.{digits}f}"


def _cell(value):
    if not value["n"]:
        return "0 / —"
    interval = value["interval"]
    bounds = "—" if interval is None else f"[{interval[0]:+.6f}, {interval[1]:+.6f}]"
    return f"{value['n']} / {value['difference']:+.6f} {bounds}"


def _report(doc):
    choice = doc["selection"]
    lines = [
        "# 联赛水平分层测量" + ("（合成夹具）" if doc["fixture"] else "（离线回放）"),
        "",
        f"数据库 SHA-256 `{doc['database_sha256']}`  ",
        f"截点 `{doc['as_of_utc']}`  ",
        f"参数文件 SHA-256 `{doc['params_sha256']}`  ",
        f"程序提交 `{doc['code_commit']}`  ",
        f"使用截点之后数据 {doc['used_after_cutoff']} 行。",
        "",
        "T142 使用保守时钟下的技术数据和按月拟合的应得进球，不带伤停。只在选参窗口选宽度。",
        "选参和留出按周，参考块按月。各窗口含起点、不含终点。",
        *[
            f"- {WINDOWS[k]} 从 {v['start_utc']} 到 {v['end_utc']}"
            for k, v in doc["windows"].items()
        ],
        "",
        "## 表一　每场对数损失与不开时的差",
        "",
        "每格为场数 / 当前档减不开的损失差 [95% 区间]。负数表示损失降低。"
        "按 UTC 周整块重抽样 2,000 次，种子 3301。少于两周不报区间，半全场只计两边都能评分的比赛。",
        "",
        "| 窗口 | 范围 | 宽度 | 胜平负 | 比分 | 总进球 | 半全场 |",
        "| --- | --- | ---: | --- | --- | --- | --- |",
    ]
    for k, scopes in doc["scopes"].items():
        for name, items in scopes.items():
            for item in items:
                fields = " | ".join(_cell(item[p]) for p in POOLS)
                lines.append(f"| {WINDOWS[k]} | {name} | {item['level_sd']:g} | {fields} |")
    lines.extend(
        [
            "",
            "### 英超按赛季拆分",
            "",
            "每格按胜平负、比分、总进球、半全场的顺序列出四项。",
            "",
            "| 赛季 | " + " | ".join(f"宽度 {w:g}" for w in WIDTHS) + " |",
            "| --- |" + " --- |" * len(WIDTHS),
        ]
    )
    for season, items in doc["premier_seasons"].items():
        values = ["<br>".join(POOLS[p] + " " + _cell(item[p]) for p in POOLS) for item in items]
        lines.append(f"| {season} | " + " | ".join(values) + " |")
    lines.extend(
        [
            "",
            "按周重抽样的区间没算进「一整季都一样」的差别，这几行的区间看着窄，其实没那么准。",
            "",
            "## 表二　升降级球队",
            "",
            "查全库开球前 365 天在相邻级别的比赛。主客各算一次，分差为预测场均分减实际场均分。",
        ]
    )
    for key, label in (("all", "三块合计"), ("selection_holdout", "选参窗口和留出窗口")):
        lines.extend(
            [
                "",
                "### " + label,
                "",
                "| 分组 | 宽度 | 队次 | 每百场算赢 | 每百场真赢 | 场均预测分 | 场均实得分 | 分差 |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for group, items in doc["team_groups"][key].items():
            for item in items:
                fields = ("wins_per_100", "actual_wins_per_100", "points", "actual_points", "bias")
                values = " | ".join(_number(item[f]) for f in fields)
                lines.append(f"| {group} | {item['level_sd']:g} | {item['n']} | {values} |")
    lines.extend(
        [
            "",
            "## 表三　分组概况",
            "",
            "球队数取窗口最后一折，场数按各折累加，两队均未见时只计一场。每折见 summary.json。",
            "",
            "| 窗口 | 折数 | 场数 | 国内联赛组 | 最多赛事组 | 有未见球队 | 用上组水平 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for key, line in doc["grouping"].items():
        lines.append(
            f"| {WINDOWS.get(key, '合计')} | {line['folds']} | {line['n']} | "
            f"{line['league_teams']} | "
            f"{line['other_teams']} | {line['unseen_matches']} | {line['group_fallback_matches']} |"
        )
    lines.extend(
        [
            "",
            "## 表四　宽度选择和求解步数",
            "",
            f"选参窗口比分 31 档损失距最小值小于 {TOLERANCE} 时取最小宽度。"
            f"选中 {choice['level_sd']:g}（{choice['note']}）。",
            "",
            "| 宽度 | 选参窗口比分每场损失 | 全部折最多步数 |",
            "| ---: | ---: | ---: |",
        ]
    )
    for row in choice["candidates"]:
        lines.append(
            f"| {row['level_sd']:g} | {row['selection_crs_loss']:.9f} | {row['max_iterations']} |"
        )
    return "\n".join(lines) + "\n"


def _static(database):
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("须使用完整的静态 SQLite 数据库副本")
    return _digest(database)


def run(database, out, *, as_of, params_file=DEFAULT_PARAMS, fixture=False, workers=1):
    started = perf_counter()
    database = Path(database).resolve(strict=True)
    out = Path(out).absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("测量输出目录已存在，禁止覆盖")
    if workers < 1:
        raise ValueError("并行份数须为正数")
    end = utc(as_of)
    if end <= utc(HOLDOUT_START):
        raise ValueError("留出窗口须非空")
    parameters, params_sha = _load_parameters(params_file)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True
    )
    sha = _static(database)
    LOG.info("T236 读取静态副本 %s", sha)
    jc, dates = _history(database)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix="level-trial-") as tmp:
        stage = Path(tmp) / "complete"
        stage.mkdir()
        result, times = _trial(database, parameters, end, jc, dates, stage, workers, fixture)
        if _static(database) != sha:
            raise ValueError("测量期间 SQLite 副本发生变化")
        doc = dict(
            schema_version=1,
            fixture=fixture,
            database_sha256=sha,
            as_of_utc=end.isoformat(),
            params_sha256=params_sha,
            parameters=asdict(parameters),
            code_commit=commit.stdout.strip() or "unknown",
            **result,
        )
        (stage / "summary.json").write_bytes(_json(doc))
        (stage / "README.md").write_text(_report(doc), encoding="utf-8", newline="\n")
        names = ["README.md", "summary.json", PREDICTIONS]
        (stage / "SHA256SUMS").write_text(
            "".join(f"{_digest(stage / name)}  {name}\n" for name in names),
            encoding="utf-8",
            newline="\n",
        )
        (stage / "timing.json").write_bytes(
            _json(
                dict(
                    fits=times,
                    widths=WIDTHS,
                    mean_fit_seconds=[
                        math.fsum(r["seconds"][i] for r in times) / len(times)
                        for i in range(len(WIDTHS))
                    ],
                    total_seconds=perf_counter() - started,
                )
            )
        )
        if out.exists() or out.is_symlink():
            raise FileExistsError("测量输出目录已存在，禁止覆盖")
        stage.rename(out)
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--params-file", type=Path, default=DEFAULT_PARAMS)
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--workers", type=int, default=1, help="按月分配给并行进程，默认单进程")
    args = parser.parse_args(argv)
    run(
        args.db,
        args.out,
        as_of=args.as_of,
        params_file=args.params_file,
        fixture=args.fixture,
        workers=args.workers,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
