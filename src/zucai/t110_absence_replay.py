"""Run the preregistered T110 experiment on an authenticated offline bundle."""

import argparse
import hashlib
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai import t110_absence_analysis as analysis

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = "docs/experiments/T110-absence-protocol.md"
PINS = "docs/experiments/T110-absence-inputs.json"
PROTOCOL_COMMIT = "507de88a10221b8058f372f93678651b360bba6c"
START = datetime(2024, 7, 1, tzinfo=UTC)
SPLIT = datetime(2025, 7, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
LEAGUES = ("英超", "西甲", "意甲", "德甲", "法甲", "荷甲")
REQUIRED = (
    "zucai.db",
    "feed_manifest.json",
    "state/apif_fixture_index.jsonl",
    "state/stats_rows_manifest.json",
    "state/audit/injuries_ingest_audit.csv",
)
PROBABILITY_FIELDS = ("match_id", "league", "season", "kickoff_utc", "actual", "probabilities")
STATUSES = ("both_listed", "one_side", "fixture_absent", "unusable", "not_joined")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_file(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def json_lines(path, records):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in records:
            json.dump(row, stream, ensure_ascii=False, allow_nan=False, default=_json_time)
            stream.write("\n")


def _json_time(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"unexpected replay value {type(value)}")


def _utc(value):
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError("match or protocol time has no timezone")
    return moment.astimezone(UTC)


def _season_start(value):
    text = str(value)
    if re.fullmatch(r"20[0-9]{2}", text):
        return int(text)
    if re.fullmatch(r"[0-9]{4}", text) and int(text[2:]) == (int(text[:2]) + 1) % 100:
        return 2000 + int(text[:2])
    raise ValueError(f"unknown backtest season {value!r}")


def _protocol_evidence(started, review_url):
    if not re.fullmatch(
        r"https://github\.com/qw5563680/FOOTBALL/pull/[1-9][0-9]*#[A-Za-z0-9-]+",
        review_url,
    ):
        raise ValueError("supply the owner's designated review comment permalink")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args])

    committed = _utc(git("show", "-s", "--format=%cI", PROTOCOL_COMMIT).decode().strip())
    if not END <= committed < started:
        raise ValueError("first replay must start after the preregistered protocol commit")
    for key in (PROTOCOL, PINS):
        if git("show", f"{PROTOCOL_COMMIT}:{key}") != (ROOT / key).read_bytes():
            raise ValueError(f"preregistration differs from the committed version: {key}")
    return {
        "protocol_commit": PROTOCOL_COMMIT,
        "protocol_committed_utc": committed.isoformat(),
        "protocol_sha256": digest(ROOT / PROTOCOL),
        "pin_sha256": digest(ROOT / PINS),
        "protocol_review_url": review_url,
        "replay_started_utc": started.isoformat(),
    }


def verify_bundle(root, *, pins=None):
    """Check the reviewer's offline handoff and original archive metadata."""
    root = Path(root).resolve()
    manifest_path = root / "t110-bundle.json"
    document = json.loads(manifest_path.read_bytes())
    files = document["files_sha256"]
    commit = document["archive_commit"]
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise ValueError("bundle must identify the full source archive commit")
    if not isinstance(files, dict) or not set(REQUIRED) <= files.keys():
        raise ValueError("bundle omits required offline inputs")
    for relative, expected in files.items():
        name = Path(relative)
        path = root / name
        if (
            name.is_absolute()
            or ".." in name.parts
            or not path.resolve().is_relative_to(root)
            or any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root))
            or digest(path) != expected
        ):
            raise ValueError(f"offline bundle hash mismatch: {relative}")
    if any((root / f"zucai.db{suffix}").exists() for suffix in ("-wal", "-journal", "-shm")):
        raise ValueError("bundle SQLite must be checkpointed and closed")
    feed = json.loads((root / "feed_manifest.json").read_bytes())
    for key in REQUIRED[2:]:
        if feed["files"][key] != files[key]:
            raise ValueError(f"bundle file differs from its feed manifest: {key}")
    if pins is not None:
        if (
            commit != pins["archive_commit"]
            or files["feed_manifest.json"] != pins["feed_manifest_sha256"]
        ):
            raise ValueError("bundle differs from the preregistered data snapshot")
        for key in REQUIRED[2:]:
            if files[key] != pins["archive_paths"][key]:
                raise ValueError(f"bundle differs from preregistered input: {key}")
        stats = json.loads((root / "state/stats_rows_manifest.json").read_bytes())
        if not all(item in stats["row_shards"] for item in pins["row_shards"]):
            raise ValueError("preregistered injury shards are missing")
    return {
        "archive_commit": commit,
        "bundle_sha256": digest(manifest_path),
        "database_sha256": files["zucai.db"],
    }


def sanitize_predictions(raw, destination, database, league):
    """Build records from an allowlist. Always remove the original train dump."""
    rows, seen = [], set()
    try:
        with raw.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["evaluation"] != "backtest":
                    continue
                match_id = row["match_id"]
                match = database.execute(
                    "SELECT league, kickoff_utc FROM matches WHERE match_id=?", (match_id,)
                ).fetchone()
                actual, p = row["actual"], row["probabilities"]
                if (
                    match is None
                    or match[0] != league
                    or match_id in seen
                    or type(actual) is not int
                    or actual not in (0, 1, 2)
                    or len(p) != 3
                    or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in p)
                    or not math.isclose(sum(p), 1, abs_tol=1e-8, rel_tol=0)
                ):
                    raise ValueError(f"invalid or duplicate team-model prediction: {match_id}")
                seen.add(match_id)
                kickoff = _utc(match[1])
                if START <= kickoff < END:
                    rows.append(
                        dict(
                            match_id=match_id,
                            league=league,
                            season=_season_start(row["season"]),
                            kickoff_utc=kickoff,
                            actual=actual,
                            probabilities=p,
                        )
                    )
        json_lines(destination, rows)
    finally:
        raw.unlink(missing_ok=True)
    return rows


def train_predictions(database, out, *, expected_params_sha):
    params = ROOT / "data/model/params.json"
    if digest(params) != expected_params_sha:
        raise ValueError("team-model parameters differ from the preregistered file")
    sources = json.loads(params.read_bytes())["leagues"]
    predictions = []
    with TemporaryDirectory(prefix="t110-model-") as temporary:
        work = Path(temporary)
        # The official command may open its working database read/write.
        working_db = work / "zucai.db"
        shutil.copyfile(database, working_db)
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            for league in LEAGUES:
                raw = work / f"{league}.raw.jsonl"
                name = f"{league}.team.jsonl"
                command = [
                    sys.executable,
                    "-m",
                    "zucai.cli",
                    "train",
                    "--league",
                    league,
                    "--source",
                    ",".join(sources[league]["sources"]),
                    "--since",
                    START.isoformat(),
                    "--as-of",
                    END.isoformat(),
                    "--db",
                    str(working_db),
                    "--params-file",
                    str(params),
                    "--output",
                    str(work / f"{league}.pkl"),
                    "--predictions-out",
                    str(raw),
                ]
                try:
                    subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
                    predictions.extend(sanitize_predictions(raw, out / name, db, league))
                finally:
                    raw.unlink(missing_ok=True)
    return predictions


def coverage(rows):
    decisions = defaultdict(Counter)
    total = Counter()

    def report(counts):
        n, matched = counts["n"], counts["matched"]
        both = counts["both_listed"]
        return {
            "n": n,
            "matched": matched,
            "both_listed": both,
            "match_rate": matched / n if n else None,
            "both_rate": both / n if n else None,
            "both_of_matched": both / matched if matched else None,
            **{status: counts[status] for status in STATUSES if status != "both_listed"},
        }

    for row in rows:
        values = {
            "n": 1,
            "matched": int(row["joined"]),
            row["main_status"]: 1,
        }
        total.update(values)
        decisions[row["league"], row["provider_season"]].update(values)
    return {
        "total": report(total),
        "by_league_season": [
            {"league": league, "season": season, **report(counts)}
            for (league, season), counts in sorted(decisions.items())
        ],
    }


def scoring_rows(rows, basis, *, sensitivity=False):
    output = []
    for row in rows:
        counts = row[basis]
        if any(n is None for n in counts) and not (
            sensitivity and row[f"{basis}_status"] == "one_side"
        ):
            continue
        home, away = counts
        output.append(
            {
                **{field: row[field] for field in PROBABILITY_FIELDS},
                "season": row["provider_season"],
                "d": min(5, max(-5, (away or 0) - (home or 0))),
            }
        )
    return output


def _split(rows):
    return (
        [r for r in rows if START <= r["kickoff_utc"] < SPLIT],
        [r for r in rows if SPLIT <= r["kickoff_utc"] < END],
    )


def _pre_vs_final(rows, beta, supplement):
    pre = {r["match_id"]: r for r in scoring_rows(rows, "strict")}
    after = {r["match_id"]: r for r in scoring_rows(rows, "final")}
    shared = sorted(pre.keys() & after.keys())
    pre_rows, after_rows = [pre[key] for key in shared], [after[key] for key in shared]
    pre_score = analysis.summarize(pre_rows, beta)
    final_score = analysis.summarize(after_rows, beta)
    n = len(shared)
    has_supplement = any(
        row.get("final_from_supplement") and row["match_id"] in shared for row in rows
    )
    comparison = (
        "回放高估未检验"
        if not supplement or not has_supplement or n < 100
        else "回放高估"
        if pre_score["delta"] - final_score["delta"] > 0.005
        else "未达高估阈值"
    )
    return dict(
        n=n,
        equal_d_rate=sum(pre[k]["d"] == after[k]["d"] for k in shared) / n if n else None,
        pre=pre_score,
        final=final_score,
        conclusion=comparison,
    )


def replay(rows, out, *, supplement):
    report = {"coverage": coverage(rows)}
    json_file(out / "coverage.json", report["coverage"])
    all_rows = report["coverage"]["total"]
    if not all_rows["n"] or all_rows["matched"] * 5 < all_rows["n"] * 4:
        return dict(report, conclusion="样本不足，未评估", reason="index_coverage_below_80_percent")
    selection, holdout = _split(scoring_rows(rows, "main"))
    report["selection_n"], report["holdout_n"] = len(selection), len(holdout)
    if min(len(selection), len(holdout)) < 800:
        return dict(
            report, conclusion="样本不足，未评估", reason="fewer_than_800_two_sided_matches"
        )
    beta = analysis.select_beta(selection)
    json_file(
        out / "selection.json",
        {
            "beta": beta,
            "selection_n": len(selection),
            "selected_utc": datetime.now(UTC).isoformat(),
        },
    )
    report["beta"] = beta
    report["selection"] = analysis.summarize(selection, beta)
    report["holdout"] = analysis.evaluate_holdout(selection, holdout, beta)
    report["holdout"]["gates"]["two_sided_sample_minimum"] = True
    report["conclusion"] = "回放过关" if all(report["holdout"]["gates"].values()) else "回放未过"
    select_sens, test_sens = _split(scoring_rows(rows, "main", sensitivity=True))
    report["sensitivity"] = {
        "selection": analysis.summarize(select_sens, beta),
        "holdout": analysis.summarize(test_sens, beta),
    }
    report["strict"] = analysis.summarize(scoring_rows(rows, "strict"), beta)
    report["pre_vs_final"] = _pre_vs_final(rows, beta, supplement)
    report["holdout_groups"] = analysis.group_summaries(holdout, beta)
    report["example_home_change_pp"] = (
        analysis.adjust((0.45, 0.30, 0.25), beta, 1)[0] - 0.45
    ) * 100
    json_lines(
        out / "paired-matches.jsonl",
        (
            dict(
                row,
                segment=segment,
                candidate_probabilities=analysis.adjust(row["probabilities"], beta, row["d"]),
            )
            for segment, subset in (("selection", selection), ("holdout", holdout))
            for row in subset
        ),
    )
    return report


def _short(value):
    return "—" if value is None else f"{value:.6f}"


def _percentage(value):
    return "—" if value is None else f"{value:.2%}"


def write_report(out, report):
    lines = ["# T110 球队模型＋缺阵历史回放", "", f"**{report['conclusion']}**"]
    beta = report.get("beta")
    if beta is None:
        lines.append("样本门槛未满足，未选参数，未计算候选检验结果。")
    else:
        lines.append(
            f"以主胜 45%、平 30%、客胜 25% 为例，客队多一人缺阵时，"
            f"主胜概率变化 {report['example_home_change_pp']:+.3f} 个百分点。"
        )
        if report["conclusion"] == "回放过关" and (
            report["pre_vs_final"]["conclusion"] == "回放高估未检验"
        ):
            lines.append("回填名单含赛后条目，高估幅度未检验。")
    lines.extend(
        [
            "名单有开球后才确定的项目，两队均有名单的比赛也只是部分样本。",
            "",
            "## 固定输入",
            "",
            f"- 数据分支 {report['inputs']['archive_commit']}",
            f"- 协议 {report['protocol']['protocol_commit']}，"
            f"提交于 {report['protocol']['protocol_committed_utc']}",
            f"- 回放开始 {report['protocol']['replay_started_utc']}",
            f"- 协议审查 {report['protocol']['protocol_review_url']}",
            "",
            "## 对上率",
            "",
            "| 联赛 | 接口赛季 | 正式比赛 | 对上 | 对上率 | 两队都有名单 | 占全部 | 占对上 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in [
        {"league": "合计", "season": "—", **report["coverage"]["total"]},
        *report["coverage"]["by_league_season"],
    ]:
        lines.append(
            f"| {row['league']} | {row['season']} | {row['n']} | {row['matched']} | "
            f"{_percentage(row['match_rate'])} | {row['both_listed']} | "
            f"{_percentage(row['both_rate'])} | {_percentage(row['both_of_matched'])} |"
        )
    lines += ["", "## 四道闸", ""]
    if beta is None:
        if report["reason"] == "index_coverage_below_80_percent":
            lines.append("- 逐场预测与接口索引的对上率低于 80%，按协议停止。")
        else:
            lines.append("- 至少一段两队都有名单的场数低于 800 场，按协议停止。")
        if "selection_n" in report:
            lines.append(f"- 选参 {report['selection_n']} 场，检验 {report['holdout_n']} 场。")
        lines.append("- 后续三道闸和附加分析尚未评估。")
    else:
        holdout = report["holdout"]
        lines.extend(
            [
                f"- 两队都已列出：选参 {report['selection_n']} 场，检验 {report['holdout_n']} 场。",
                f"- β = {beta:.2f}，检验段候选减正式差值 {_short(holdout['delta'])}。",
                f"- 95% 区间 {holdout['ci']}，覆盖 {holdout['ci_weeks']} 个 UTC 周。",
                f"- 真实差值严格胜过 {holdout['placebo_wins']} / {holdout['placebo_n']} 次安慰剂。",
                f"- 安慰剂 2.5%、50%、97.5% 分位 {holdout['placebo_quantiles']}。",
            ]
        )
        for key, label in (
            ("two_sided_sample_minimum", "两段样本各至少 800 场"),
            ("nonzero_beta", "β 大于 0"),
            ("ci_upper_negative", "95% 区间上界小于 0"),
            ("placebo_pass", "至少胜过 190 次安慰剂"),
        ):
            marker = "通过" if holdout["gates"][key] else "未通过"
            lines.append(f"- {label}，{marker}。")
        lines.extend(
            [
                "",
                "## 附加分析",
                "",
                "| 口径 | 场数 | 候选减正式 Log Loss |",
                "| --- | ---: | ---: |",
            ]
        )
        diagnostics = [
            ("仅双侧 · 选参", report["selection"]),
            ("仅双侧 · 检验", holdout),
            ("单侧补零 · 选参", report["sensitivity"]["selection"]),
            ("单侧补零 · 检验", report["sensitivity"]["holdout"]),
            ("严格赛前", report["strict"]),
            ("前后对照 · 赛前", report["pre_vs_final"]["pre"]),
            ("前后对照 · 赛后", report["pre_vs_final"]["final"]),
            *((f"检验联赛 {k}", r) for k, r in report["holdout_groups"]["league"].items()),
            *((f"检验缺阵差 {k}", r) for k, r in report["holdout_groups"]["abs_d"].items()),
        ]
        lines.extend(f"| {name} | {r['n']} | {_short(r['delta'])} |" for name, r in diagnostics)
        comparison = report["pre_vs_final"]
        lines += [
            "",
            f"前后对照 {comparison['n']} 场，d 相等比例 {_percentage(comparison['equal_d_rate'])}。"
            f"**{comparison['conclusion']}**。",
        ]
    lines += [
        "",
        "完整计算留在 result.json，逐场结果及缺失口径见同一输出目录的 JSONL 和 SHA256SUMS。",
        "",
    ]
    with (out / "README.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines))


def main(argv=None):
    from zucai.t110_absence_pages import build_samples

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="reviewer's offline bundle")
    parser.add_argument("--supplement", type=Path, help="separately sealed 2026 final lists")
    parser.add_argument("--out", type=Path, required=True, help="new directory outside inputs")
    parser.add_argument("--protocol-review-url", required=True)
    args = parser.parse_args(argv)
    bundle, out = args.bundle.resolve(), args.out.resolve()
    supplement = args.supplement.resolve() if args.supplement else None
    if out.exists() or any(out.is_relative_to(path) for path in (bundle, supplement) if path):
        parser.error("--out must be a new directory outside each input bundle")

    protocol = _protocol_evidence(datetime.now(UTC), args.protocol_review_url)
    pins = json.loads((ROOT / PINS).read_bytes())
    inputs = verify_bundle(bundle, pins=pins)
    extra = verify_bundle(supplement) if supplement else None
    if extra and extra["archive_commit"] == inputs["archive_commit"]:
        parser.error("--supplement must come from a separately pinned archive")
    out.mkdir(parents=True)
    json_file(out / "run.json", {"protocol": protocol, "inputs": inputs, "supplement": extra})
    predictions = train_predictions(
        bundle / "zucai.db", out, expected_params_sha=pins["params_sha256"]
    )
    rows = build_samples(
        bundle / "zucai.db",
        bundle,
        predictions,
        supplemental_root=supplement,
        supplemental_db_path=supplement / "zucai.db" if supplement else None,
        supplemental_after=_utc(protocol["protocol_committed_utc"]),
    )
    result = {
        "protocol": protocol,
        "inputs": inputs,
        "supplement": extra,
        **replay(rows, out, supplement=supplement is not None),
    }
    json_lines(out / "page-coverage.jsonl", rows)
    json_file(out / "result.json", result)
    write_report(out, result)
    paths = sorted(path for path in out.iterdir() if path.is_file())
    (out / "SHA256SUMS").write_text(
        "".join(f"{digest(path)}  {path.name}\n" for path in paths), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
